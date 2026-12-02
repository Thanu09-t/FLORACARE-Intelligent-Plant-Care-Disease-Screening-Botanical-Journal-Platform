"""Services for Module 3: Plant Growth Tracker, Digital Journal, and PDF Plant History Reports."""

import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException, status
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.diagnosis import DiagnosisScan
from app.models.journal import GrowthMeasurement, JournalEntry
from app.models.plant import CareTask, Plant, PlantHealthReport, PlantImage
from app.models.rescue import RescuePlan
from app.models.user import User
from app.schemas.modules import (
    GrowthMeasurementCreateRequest,
    GrowthMeasurementResponse,
    GrowthOverviewResponse,
    JournalEntryCreateRequest,
    JournalEntryResponse,
    JournalEntryUpdateRequest,
)
from app.services.plant_service import get_owned_plant


def _pdf_safe(text: str | None) -> str:
    """Transliterate common Unicode punctuation to Latin-1-safe text for core PDF fonts."""
    if not text:
        return ""
    cleaned = (
        str(text)
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2022", "*")
        .replace("\u00b0", " deg ")
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _serialize_measurement(
    row: GrowthMeasurement, plant_name: str, api_prefix: str
) -> GrowthMeasurementResponse:
    photo_url = (
        f"{api_prefix}/plants/{row.plant_id}/images/{row.photo_id}"
        if row.photo_id is not None
        else None
    )
    return GrowthMeasurementResponse(
        id=row.id,
        plant_id=row.plant_id,
        plant_name=plant_name,
        photo_id=row.photo_id,
        photo_url=photo_url,
        measured_at=row.measured_at,
        height_cm=row.height_cm,
        leaf_count=row.leaf_count,
        flowering_status=row.flowering_status,
        new_growth_observed=row.new_growth_observed,
        health_status=row.health_status,
        observation_notes=row.observation_notes,
        created_at=row.created_at,
    )


def _serialize_journal(
    entry: JournalEntry, plant_name: str | None = None
) -> JournalEntryResponse:
    return JournalEntryResponse(
        id=entry.id,
        plant_id=entry.plant_id,
        plant_name=plant_name,
        entry_date=entry.entry_date,
        entry_type=entry.entry_type,
        title=entry.title,
        content=entry.content,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


async def list_growth_measurements(
    db: AsyncSession, user_id: int, plant_id: int
) -> list[GrowthMeasurementResponse]:
    """List chronological growth measurements strictly owned by user_id."""
    plant = await get_owned_plant(db, user_id, plant_id)
    settings = get_settings()
    rows = (
        await db.scalars(
            select(GrowthMeasurement)
            .where(
                GrowthMeasurement.user_id == user_id,
                GrowthMeasurement.plant_id == plant_id,
            )
            .order_by(asc(GrowthMeasurement.measured_at), asc(GrowthMeasurement.created_at))
        )
    ).all()
    return [
        _serialize_measurement(row, plant.name, settings.api_v1_prefix) for row in rows
    ]


async def create_growth_measurement(
    db: AsyncSession,
    user: User,
    plant_id: int,
    payload: GrowthMeasurementCreateRequest,
) -> GrowthMeasurementResponse:
    """Record a quantitative growth entry for an owned plant."""
    plant = await get_owned_plant(db, user.id, plant_id)
    settings = get_settings()

    if payload.photo_id is not None:
        img = await db.scalar(
            select(PlantImage).where(
                PlantImage.id == payload.photo_id,
                PlantImage.plant_id == plant.id,
                PlantImage.user_id == user.id,
            )
        )
        if img is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked plant photograph not found.",
            )

    if (
        payload.height_cm is None
        and payload.leaf_count is None
        and not payload.observation_notes
        and payload.photo_id is None
        and not payload.new_growth_observed
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide at least a height, leaf count, growth observation, photo, or note.",
        )

    measurement = GrowthMeasurement(
        user_id=user.id,
        plant_id=plant.id,
        photo_id=payload.photo_id,
        measured_at=payload.measured_at,
        height_cm=payload.height_cm,
        leaf_count=payload.leaf_count,
        flowering_status=payload.flowering_status,
        new_growth_observed=payload.new_growth_observed,
        health_status=payload.health_status,
        observation_notes=(payload.observation_notes or "").strip() or None,
    )
    db.add(measurement)

    mapped_plant_health = (
        "needs_attention"
        if payload.health_status in ("needs_attention", "critical")
        else "healthy"
    )
    if mapped_plant_health == "needs_attention":
        plant.health_status = "needs_attention"

    if payload.health_status != "healthy" or measurement.observation_notes:
        db.add(
            PlantHealthReport(
                plant_id=plant.id,
                user_id=user.id,
                status=mapped_plant_health,
                summary=f"Growth check ({payload.health_status.replace('_', ' ')})",
                details=measurement.observation_notes,
                source="manual",
            )
        )

    await db.commit()
    await db.refresh(measurement)
    return _serialize_measurement(measurement, plant.name, settings.api_v1_prefix)


async def delete_growth_measurement(
    db: AsyncSession, user_id: int, measurement_id: int
) -> None:
    """Delete an owned growth measurement."""
    row = await db.scalar(
        select(GrowthMeasurement).where(
            GrowthMeasurement.id == measurement_id,
            GrowthMeasurement.user_id == user_id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Growth measurement not found."
        )
    await db.delete(row)
    await db.commit()


def _build_weekly_care_series(tasks: list[CareTask]) -> list[dict]:
    """Compute a 6-week chronological care activity completion series."""
    today = datetime.now(timezone.utc).date()
    current_monday = today - timedelta(days=today.weekday())
    weeks: list[dict] = []

    for offset in range(5, -1, -1):
        wk_start = current_monday - timedelta(days=offset * 7)
        wk_end = wk_start + timedelta(days=6)
        completed = 0
        scheduled = 0

        for task in tasks:
            comp_date = task.completed_at.date() if task.completed_at else None
            due_date = (task.snoozed_until or task.due_at).date()
            if comp_date and wk_start <= comp_date <= wk_end:
                completed += 1
                scheduled += 1
            elif task.completed_at is None and wk_start <= due_date <= wk_end:
                scheduled += 1

        pct = round((completed / scheduled) * 100) if scheduled > 0 else 0
        weeks.append(
            {
                "week_start": wk_start.isoformat(),
                "week_label": wk_start.strftime("%b %d"),
                "completed": completed,
                "scheduled": scheduled,
                "completion_pct": pct,
            }
        )
    return weeks


async def build_growth_overview(
    db: AsyncSession, user_id: int, plant_id: int
) -> GrowthOverviewResponse:
    """Aggregate measurements, before/after comparison photos, care completion, and health history."""
    plant = await get_owned_plant(db, user_id, plant_id)
    settings = get_settings()
    prefix = settings.api_v1_prefix

    measurements = await list_growth_measurements(db, user_id, plant_id)

    photo_entries: list[tuple[str, str]] = []
    seen_photo_ids: set[int] = set()
    for m in measurements:
        if m.photo_id is not None and m.photo_url and m.photo_id not in seen_photo_ids:
            seen_photo_ids.add(m.photo_id)
            photo_entries.append((m.measured_at.isoformat(), m.photo_url))

    for img in sorted(plant.images, key=lambda x: x.created_at):
        if img.id not in seen_photo_ids:
            seen_photo_ids.add(img.id)
            photo_entries.append(
                (img.created_at.date().isoformat(), f"{prefix}/plants/{plant.id}/images/{img.id}")
            )

    before_url = photo_entries[0][1] if photo_entries else None
    before_date = photo_entries[0][0] if photo_entries else None
    after_url = photo_entries[-1][1] if len(photo_entries) >= 2 else before_url
    after_date = photo_entries[-1][0] if len(photo_entries) >= 2 else before_date

    tasks = list(
        (
            await db.scalars(
                select(CareTask).where(
                    CareTask.user_id == user_id, CareTask.plant_id == plant.id
                )
            )
        ).all()
    )
    care_series = _build_weekly_care_series(tasks)

    reports = (
        await db.scalars(
            select(PlantHealthReport)
            .where(
                PlantHealthReport.user_id == user_id,
                PlantHealthReport.plant_id == plant.id,
            )
            .order_by(asc(PlantHealthReport.created_at))
        )
    ).all()
    scans = (
        await db.scalars(
            select(DiagnosisScan)
            .where(
                DiagnosisScan.user_id == user_id,
                DiagnosisScan.plant_id == plant.id,
            )
            .order_by(asc(DiagnosisScan.created_at))
        )
    ).all()

    health_obs: list[dict] = [
        {
            "date": r.created_at.date().isoformat(),
            "source": r.source,
            "status": r.status,
            "summary": r.summary,
            "details": r.details,
        }
        for r in reports
    ]
    for s in scans:
        health_obs.append(
            {
                "date": s.created_at.date().isoformat(),
                "source": "ai_scan",
                "status": "healthy" if s.disease_category == "healthy" else "needs_attention",
                "summary": s.most_likely_problem,
                "details": (
                    f"AI confidence: {round(s.calibrated_confidence * 100)}%"
                    if s.calibrated_confidence is not None
                    else s.outcome_status.replace("_", " ")
                ),
            }
        )
    health_obs.sort(key=lambda item: item["date"], reverse=True)

    return GrowthOverviewResponse(
        plant_id=plant.id,
        plant_name=plant.name,
        measurements=measurements,
        before_photo_url=before_url,
        before_photo_date=before_date,
        after_photo_url=after_url,
        after_photo_date=after_date,
        care_completion_series=care_series,
        health_observations=health_obs[:25],
    )


async def list_journal_entries(
    db: AsyncSession,
    user_id: int,
    *,
    plant_id: int | None = None,
    entry_type: str | None = None,
    month: str | None = None,
    entry_date: date | None = None,
) -> list[JournalEntryResponse]:
    """List gardening journal entries strictly owned by user_id with calendar filters."""
    stmt = (
        select(JournalEntry, Plant.name)
        .outerjoin(Plant, JournalEntry.plant_id == Plant.id)
        .where(JournalEntry.user_id == user_id)
    )
    if plant_id is not None:
        stmt = stmt.where(JournalEntry.plant_id == plant_id)
    if entry_type:
        stmt = stmt.where(JournalEntry.entry_type == entry_type)
    if entry_date is not None:
        stmt = stmt.where(JournalEntry.entry_date == entry_date)
    elif month:
        if not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Month filter must use YYYY-MM format.",
            )
        year, mon = map(int, month.split("-"))
        if not 1 <= mon <= 12:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid month number.",
            )
        first_day = date(year, mon, 1)
        last_day = date(year, mon, monthrange(year, mon)[1])
        stmt = stmt.where(
            JournalEntry.entry_date >= first_day, JournalEntry.entry_date <= last_day
        )

    rows = (
        await db.execute(
            stmt.order_by(desc(JournalEntry.entry_date), desc(JournalEntry.created_at)).limit(
                100
            )
        )
    ).all()
    return [_serialize_journal(entry, plant_name) for entry, plant_name in rows]


async def create_journal_entry(
    db: AsyncSession, user: User, payload: JournalEntryCreateRequest
) -> JournalEntryResponse:
    """Create a chronological digital journal entry for the authenticated user."""
    plant_name: str | None = None
    if payload.plant_id is not None:
        plant = await get_owned_plant(db, user.id, payload.plant_id)
        plant_name = plant.name

    entry = JournalEntry(
        user_id=user.id,
        plant_id=payload.plant_id,
        entry_date=payload.entry_date,
        entry_type=payload.entry_type,
        title=payload.title,
        content=payload.content.strip(),
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return _serialize_journal(entry, plant_name)


async def update_journal_entry(
    db: AsyncSession,
    user_id: int,
    entry_id: int,
    payload: JournalEntryUpdateRequest,
) -> JournalEntryResponse:
    """Edit an owned digital journal entry."""
    row = (
        await db.execute(
            select(JournalEntry, Plant.name)
            .outerjoin(Plant, JournalEntry.plant_id == Plant.id)
            .where(JournalEntry.id == entry_id, JournalEntry.user_id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Journal entry not found."
        )
    entry, plant_name = row
    updates = payload.model_dump(exclude_unset=True)
    for field, val in updates.items():
        if field == "content" and isinstance(val, str):
            val = val.strip()
        if field == "title" and isinstance(val, str):
            val = " ".join(val.strip().split())
        setattr(entry, field, val)
    await db.commit()
    await db.refresh(entry)
    return _serialize_journal(entry, plant_name)


async def delete_journal_entry(
    db: AsyncSession, user_id: int, entry_id: int
) -> None:
    """Delete an owned digital journal entry."""
    entry = await db.scalar(
        select(JournalEntry).where(
            JournalEntry.id == entry_id, JournalEntry.user_id == user_id
        )
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Journal entry not found."
        )
    await db.delete(entry)
    await db.commit()


async def generate_plant_history_pdf(
    db: AsyncSession, user: User, plant_id: int
) -> tuple[bytes, str]:
    """Generate a downloadable PDF plant history report strictly for an owned plant."""
    plant = await get_owned_plant(db, user.id, plant_id)
    overview = await build_growth_overview(db, user.id, plant_id)
    journals = await list_journal_entries(db, user.id, plant_id=plant_id)
    rescue_plans = (
        await db.scalars(
            select(RescuePlan)
            .where(RescuePlan.user_id == user.id, RescuePlan.plant_id == plant.id)
            .order_by(desc(RescuePlan.created_at))
        )
    ).all()
    scans = (
        await db.scalars(
            select(DiagnosisScan)
            .where(DiagnosisScan.user_id == user.id, DiagnosisScan.plant_id == plant.id)
            .order_by(desc(DiagnosisScan.created_at))
        )
    ).all()
    tasks = (
        await db.scalars(
            select(CareTask)
            .where(CareTask.user_id == user.id, CareTask.plant_id == plant.id)
            .order_by(desc(CareTask.due_at))
        )
    ).all()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Botanical header band (#183D32)
    pdf.set_fill_color(24, 61, 50)
    pdf.rect(0, 0, 210, 34, style="F")
    pdf.set_text_color(255, 253, 247)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(14, 10)
    pdf.cell(0, 9, _pdf_safe(f"FLORACARE Plant History - {plant.name}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_x(14)
    pdf.cell(
        0,
        6,
        _pdf_safe(
            f"Species: {plant.species} | Caregiver: {user.full_name} | Generated: {date.today().isoformat()}"
        ),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    pdf.set_text_color(40, 51, 45)
    pdf.set_y(42)

    def section_heading(title: str) -> None:
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(24, 61, 50)
        pdf.cell(0, 8, _pdf_safe(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_draw_color(168, 185, 160)
        pdf.line(14, pdf.get_y(), 196, pdf.get_y())
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(40, 51, 45)

    section_heading("1. Specimen Profile")
    profile_lines = [
        f"Category: {plant.category.title()} | Environment: {plant.environment.title()} | Location: {plant.location_detail or 'Not set'}",
        f"Sunlight: {plant.sunlight.replace('_', ' ').title()} | Soil: {plant.soil_type or 'Standard blend'} | Pot Size: {plant.pot_size}",
        f"Watering Preference: {plant.watering_preference or 'Balanced'} (Baseline interval: {plant.watering_frequency_days} days)",
        f"Current Health Status: {plant.health_status.replace('_', ' ').title()} | Last Watered: {plant.last_watered_at.date().isoformat() if plant.last_watered_at else 'Not logged'}",
    ]
    if plant.notes:
        profile_lines.append(f"Notes: {plant.notes}")
    for line in profile_lines:
        pdf.multi_cell(0, 5.5, _pdf_safe(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    section_heading(f"2. Growth Tracker ({len(overview.measurements)} Logged Measurements)")
    if overview.measurements:
        for m in overview.measurements[-15:]:
            metrics = []
            if m.height_cm is not None:
                metrics.append(f"{m.height_cm} cm")
            if m.leaf_count is not None:
                metrics.append(f"{m.leaf_count} leaves")
            if m.new_growth_observed:
                metrics.append("new growth")
            metrics.append(f"bloom: {m.flowering_status}")
            row_txt = f"- {m.measured_at.isoformat()} [{m.health_status.replace('_', ' ')}]: " + ", ".join(metrics)
            if m.observation_notes:
                row_txt += f" - {m.observation_notes}"
            pdf.multi_cell(0, 5.5, _pdf_safe(row_txt), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.multi_cell(0, 5.5, "No quantitative growth measurements logged yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    completed_tasks = [t for t in tasks if t.completed_at is not None]
    pending_tasks = [t for t in tasks if t.completed_at is None]
    section_heading("3. Care Activity & Rescue Summary")
    pdf.multi_cell(
        0,
        5.5,
        _pdf_safe(
            f"Total Completed Tasks: {len(completed_tasks)} | Active Scheduled Reminders: {len(pending_tasks)} | Rescue Plans: {len(rescue_plans)}"
        ),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    for plan in rescue_plans[:5]:
        pdf.multi_cell(
            0,
            5.5,
            _pdf_safe(
                f"- Rescue Plan [{plan.status.upper()}]: {plan.problem_title} (Logged {plan.created_at.date().isoformat()})"
            ),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
    pdf.ln(3)

    section_heading(f"4. AI Plant Doctor & Health Timeline ({len(scans)} AI Scans)")
    if scans:
        for s in scans[:10]:
            conf = (
                f"{round(s.calibrated_confidence * 100)}% confidence"
                if s.calibrated_confidence is not None
                else s.outcome_status.replace("_", " ")
            )
            line = f"- {s.created_at.date().isoformat()}: {s.most_likely_problem} ({conf})"
            if s.observation_notes:
                line += f" | User Note: {s.observation_notes}"
            pdf.multi_cell(0, 5.5, _pdf_safe(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.multi_cell(0, 5.5, "No AI Plant Doctor scans linked to this plant yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    section_heading(f"5. Digital Journal Entries ({len(journals)})")
    if journals:
        for j in journals[:12]:
            pdf.set_font("Helvetica", "B", 10)
            pdf.multi_cell(
                0,
                5.5,
                _pdf_safe(f"{j.entry_date.isoformat()} [{j.entry_type.replace('_', ' ')}] - {j.title}"),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.set_font("Helvetica", "", 9.5)
            pdf.multi_cell(0, 5, _pdf_safe(j.content), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(1.5)
    else:
        pdf.multi_cell(0, 5.5, "No journal entries linked to this plant yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", plant.name.lower()).strip("-") or f"plant-{plant.id}"
    return bytes(pdf.output()), f"floracare-{slug}-history.pdf"
