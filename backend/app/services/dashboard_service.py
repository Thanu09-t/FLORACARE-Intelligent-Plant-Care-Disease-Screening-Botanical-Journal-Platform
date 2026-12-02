"""Dashboard statistics and activity aggregation strictly scoped to current user."""

from datetime import timedelta

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import ensure_utc, utc_now
from app.models.plant import CareTask, Plant, PlantHealthReport
from app.models.user import User
from app.schemas.user import DashboardOverviewResponse, DashboardStats
from app.services.plant_doctor_service import list_user_diagnosis_scans
from app.services.plant_service import (
    serialize_care_task,
    serialize_health_report,
    serialize_plant_summary,
)
from app.services.recurrence import classify_task_state, effective_due_utc
from app.services.user_service import serialize_user
from app.services.weather_service import get_weather_summary


async def build_dashboard_overview(db: AsyncSession, user: User) -> DashboardOverviewResponse:
    """Compute real database metrics, upcoming/completed tasks, reports, and weather."""
    serialized_user = serialize_user(user)
    checks = [
        bool(serialized_user.full_name),
        bool(serialized_user.email),
        bool(serialized_user.profile.location),
        bool(serialized_user.profile.gardening_experience),
        bool(serialized_user.profile.avatar_url),
    ]
    completion_pct = int((sum(checks) / len(checks)) * 100)

    plants = list(
        (
            await db.scalars(
                select(Plant)
                .where(Plant.user_id == user.id)
                .order_by(desc(Plant.created_at))
            )
        ).all()
    )
    plant_names = {p.id: p.name for p in plants}

    total_plants = len(plants)
    healthy_plants = sum(1 for p in plants if p.health_status == "healthy")
    attention_plants = sum(
        1 for p in plants if p.health_status in ("needs_attention", "critical")
    )

    now = utc_now()
    week_start = now - timedelta(days=7)

    all_tasks = list(
        (
            await db.scalars(
                select(CareTask).where(CareTask.user_id == user.id)
            )
        ).all()
    )

    upcoming_raw = sorted(
        [t for t in all_tasks if t.completed_at is None],
        key=lambda t: effective_due_utc(t.due_at, t.snoozed_until),
    )
    completed_raw = sorted(
        [t for t in all_tasks if t.completed_at is not None],
        key=lambda t: ensure_utc(t.completed_at),
        reverse=True,
    )

    watering_due_plant_ids = set()
    due_this_week_pending = []
    overdue_raw: list[CareTask] = []
    tasks_by_plant: dict[int, list[CareTask]] = {}
    for task in upcoming_raw:
        tasks_by_plant.setdefault(task.plant_id, []).append(task)
        bucket, is_overdue, _ld, _lt, eff = classify_task_state(
            due_at=task.due_at,
            snoozed_until=task.snoozed_until,
            completed_at=None,
            task_timezone=task.task_timezone or serialized_user.profile.timezone,
            now_utc=now,
        )
        if is_overdue:
            overdue_raw.append(task)
        if task.task_type == "watering" and bucket in ("overdue", "today"):
            watering_due_plant_ids.add(task.plant_id)
        if bucket in ("overdue", "today") and eff >= week_start:
            due_this_week_pending.append(task)

    completed_this_week = [
        t for t in completed_raw if ensure_utc(t.completed_at) >= week_start
    ]
    weekly_total = len(completed_this_week) + len(due_this_week_pending)
    weekly_pct = (
        round((len(completed_this_week) / weekly_total) * 100) if weekly_total > 0 else 0
    )

    reports_raw = list(
        (
            await db.scalars(
                select(PlantHealthReport)
                .where(PlantHealthReport.user_id == user.id)
                .order_by(desc(PlantHealthReport.created_at))
                .limit(5)
            )
        ).all()
    )
    recent_diagnoses = (await list_user_diagnosis_scans(db, user.id))[:5]
    recent_plants = [
        serialize_plant_summary(p, tasks_by_plant.get(p.id, [])) for p in plants[:4]
    ]

    weather = await get_weather_summary(serialized_user.profile.location)

    return DashboardOverviewResponse(
        user=serialized_user,
        profile_completion_pct=completion_pct,
        stats=DashboardStats(
            total_plants=total_plants,
            healthy_plants=healthy_plants,
            attention_plants=attention_plants,
            plants_needing_watering=len(watering_due_plant_ids),
            overdue_tasks_count=len(overdue_raw),
            weekly_care_completion_pct=weekly_pct,
            weekly_tasks_total=weekly_total,
            weekly_tasks_completed=len(completed_this_week),
        ),
        upcoming_activities=[
            serialize_care_task(t, plant_names.get(t.plant_id, "Plant"), now_utc=now)
            for t in upcoming_raw[:8]
        ],
        overdue_reminders=[
            serialize_care_task(t, plant_names.get(t.plant_id, "Plant"), now_utc=now)
            for t in overdue_raw[:6]
        ],
        recent_completed_tasks=[
            serialize_care_task(t, plant_names.get(t.plant_id, "Plant"), now_utc=now)
            for t in completed_raw[:6]
        ],
        recent_plants=recent_plants,
        recent_diagnoses=recent_diagnoses,
        recent_health_reports=[
            serialize_health_report(r, plant_names.get(r.plant_id, "Plant"))
            for r in reports_raw
        ],
        weather=weather,
    )
