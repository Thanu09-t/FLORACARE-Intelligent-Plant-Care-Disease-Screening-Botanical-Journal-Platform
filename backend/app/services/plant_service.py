"""User-isolated My Garden CRUD, plant photos, care tasks, and health reports."""

from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import asc, case, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import ensure_utc, utc_now
from app.models.diagnosis import DiagnosisScan
from app.models.plant import CareTask, Plant, PlantHealthReport, PlantImage
from app.models.user import User
from app.schemas.plant import (
    CareTaskCreateRequest,
    CareTaskRescheduleRequest,
    CareTaskResponse,
    CareTaskSnoozeRequest,
    CareTaskUpdateRequest,
    HealthReportCreateRequest,
    HealthReportResponse,
    PlantCreateRequest,
    PlantDetailResponse,
    PlantImageResponse,
    PlantSummaryResponse,
    PlantUpdateRequest,
    ScheduleEstimateResponse,
)
from app.services.recurrence import (
    calculate_next_due_at,
    classify_task_state,
    compute_legacy_recurrence_days,
    effective_due_utc,
    get_zone,
)
from app.utils.images import (
    remove_stored_webp,
    resolve_stored_webp,
    sanitize_and_save_webp,
)


def _image_url(plant_id: int, image_id: int) -> str:
    settings = get_settings()
    return f"{settings.api_v1_prefix}/plants/{plant_id}/images/{image_id}/file"


def serialize_image(img: PlantImage) -> PlantImageResponse:
    return PlantImageResponse(
        id=img.id,
        plant_id=img.plant_id,
        url=_image_url(img.plant_id, img.id),
        image_type=img.image_type,
        is_primary=img.is_primary,
        caption=img.caption,
        taken_at=img.taken_at,
        created_at=img.created_at,
    )


def serialize_care_task(
    task: CareTask, plant_name: str, *, now_utc: datetime | None = None
) -> CareTaskResponse:
    tz_name = task.task_timezone or "UTC"
    bucket, is_overdue, local_date_str, local_time_str, eff_utc = classify_task_state(
        due_at=task.due_at,
        snoozed_until=task.snoozed_until,
        completed_at=task.completed_at,
        task_timezone=tz_name,
        now_utc=now_utc,
    )
    return CareTaskResponse(
        id=task.id,
        plant_id=task.plant_id,
        plant_name=plant_name,
        task_type=task.task_type,
        custom_label=task.custom_label,
        title=task.title,
        notes=task.notes,
        due_at=ensure_utc(task.due_at),
        snoozed_until=ensure_utc(task.snoozed_until) if task.snoozed_until else None,
        effective_due_at=eff_utc,
        recurrence_unit=task.recurrence_unit or "none",
        recurrence_interval=task.recurrence_interval or 1,
        recurrence_days=task.recurrence_days,
        task_timezone=tz_name,
        local_due_date=local_date_str,
        local_due_time=local_time_str,
        bucket=bucket,
        is_overdue=is_overdue,
        is_adaptive=bool(task.is_adaptive),
        condition_note=task.condition_note,
        completed_at=ensure_utc(task.completed_at) if task.completed_at else None,
        created_at=ensure_utc(task.created_at),
    )


def serialize_health_report(report: PlantHealthReport, plant_name: str) -> HealthReportResponse:
    return HealthReportResponse(
        id=report.id,
        plant_id=report.plant_id,
        plant_name=plant_name,
        status=report.status,
        summary=report.summary,
        details=report.details,
        source=report.source,
        confidence=report.confidence,
        created_at=report.created_at,
    )


def estimate_initial_watering_plan(
    *,
    name: str = "Plant",
    species: str | None = None,
    category: str = "foliage",
    environment: str = "indoor",
    sunlight: str = "bright_indirect",
    soil_type: str | None = None,
    pot_size: str = "medium",
    location_detail: str | None = None,
    watering_style: str | None = None,
    last_watered_at: datetime | None = None,
) -> ScheduleEstimateResponse:
    """Compute a conservative initial watering interval & care note from plant attributes."""
    from app.services.schedule_intelligence import suggest_schedules_for_plant

    preview_plant = Plant(
        user_id=0,
        name=name,
        species=species,
        category=category,
        environment=environment,
        sunlight=sunlight,
        soil_type=soil_type,
        pot_size=pot_size,
        location_detail=location_detail,
        watering_preference="Moderate",
        watering_frequency_days=7,
    )
    suggestions = suggest_schedules_for_plant(preview_plant)
    watering_item = next((s for s in suggestions if s.task_type == "watering"), None)
    if watering_item:
        if watering_item.recurrence_unit == "weekly":
            freq_days = watering_item.recurrence_interval * 7
        elif watering_item.recurrence_unit == "daily":
            freq_days = watering_item.recurrence_interval
        elif watering_item.recurrence_unit == "monthly":
            freq_days = watering_item.recurrence_interval * 30
        else:
            freq_days = watering_item.recurrence_interval
    else:
        freq_days = 7

    style_note = ""
    if watering_style == "frequent":
        freq_days = max(2, round(freq_days * 0.78))
        style_note = " Adjusted slightly closer based on your frequent watering note (guard against soggy roots)."
    elif watering_style == "occasional":
        freq_days = min(30, round(freq_days * 1.22))
        style_note = " Adjusted slightly wider based on occasional watering preference."
    elif watering_style == "moderate":
        style_note = " Balanced for moderate watering cadence."
    elif watering_style == "not_sure":
        style_note = " Please confirm or fine-tune this suggested interval once you inspect soil moisture."

    freq_days = max(1, min(90, freq_days))
    pref_label_prefix = {
        "frequent": "Frequently watered — ",
        "moderate": "Moderately watered — ",
        "occasional": "Occasionally watered — ",
    }.get(watering_style or "", "")
    pref_text = (
        f"{pref_label_prefix}Every ~{freq_days} days — check top 3–5 cm of soil before watering"
        if freq_days >= 4
        else f"{pref_label_prefix}Every ~{freq_days} days — keep top soil lightly moist without soggy standing water"
    )[:120]
    basis = (
        (watering_item.rationale + style_note).strip()
        if watering_item and watering_item.rationale
        else (
            f"Estimated from {category.replace('_', ' ')} plant category, {environment} placement, "
            f"{sunlight.replace('_', ' ')} light, and {pot_size} pot size.{style_note}"
        )
    )

    anchor = ensure_utc(last_watered_at) if last_watered_at else utc_now()
    suggested_next = anchor + timedelta(days=freq_days)
    if last_watered_at is not None and suggested_next < utc_now():
        suggested_next = utc_now()

    needs_confirm = (not species or not species.strip()) or watering_style == "not_sure"

    return ScheduleEstimateResponse(
        recommended_frequency_days=freq_days,
        watering_preference=pref_text,
        watering_instructions=(
            watering_item.rationale
            if watering_item and watering_item.rationale
            else "Check topsoil moisture 3–5 cm deep before watering and empty saucer runoff."
        ),
        soil_check_notice=(
            "Suggested estimate — because actual soil moisture is unknown, always test the top 3–5 cm of soil before watering."
        ),
        confidence_basis=basis,
        suggested_next_watering_at=suggested_next,
        needs_confirmation=needs_confirm,
    )


def serialize_plant_summary(
    plant: Plant,
    upcoming_tasks: list[CareTask],
    *,
    latest_diagnosis: str | None = None,
    latest_diagnosis_status: str | None = None,
) -> PlantSummaryResponse:
    primary_img = next((img for img in plant.images if img.is_primary), None)
    if primary_img is None and plant.images:
        primary_img = plant.images[0]

    ordered_tasks = sorted(
        upcoming_tasks,
        key=lambda t: effective_due_utc(t.due_at, t.snoozed_until),
    )
    next_task = serialize_care_task(ordered_tasks[0], plant.name) if ordered_tasks else None
    next_watering_raw = next((t for t in ordered_tasks if t.task_type == "watering"), None)
    next_watering_task = (
        serialize_care_task(next_watering_raw, plant.name) if next_watering_raw else None
    )
    suggested_next = (
        next_watering_raw.due_at
        if next_watering_raw is not None
        else (
            (plant.last_watered_at or plant.created_at)
            + timedelta(days=max(1, plant.watering_frequency_days))
        )
    )
    soil_notice = (
        f"Latest soil note: {plant.soil_moisture_note} — always confirm the top 3–5 cm before watering."
        if plant.soil_moisture_note
        else "Estimated schedule — check the top 3–5 cm of soil before watering when soil moisture is unknown."
    )
    needs_watering = any(
        t.task_type == "watering"
        and classify_task_state(
            due_at=t.due_at,
            snoozed_until=t.snoozed_until,
            completed_at=t.completed_at,
            task_timezone=t.task_timezone or "UTC",
        )[0]
        in ("overdue", "today")
        for t in ordered_tasks
    )

    return PlantSummaryResponse(
        id=plant.id,
        name=plant.name,
        species=plant.species,
        category=plant.category,
        environment=plant.environment,
        acquired_date=plant.acquired_date,
        location_detail=plant.location_detail,
        sunlight=plant.sunlight,
        soil_type=plant.soil_type,
        watering_preference=plant.watering_preference,
        watering_frequency_days=plant.watering_frequency_days,
        pot_size=plant.pot_size,
        last_watered_at=plant.last_watered_at,
        soil_moisture_note=plant.soil_moisture_note,
        health_status=plant.health_status,
        notes=plant.notes,
        primary_image_url=_image_url(plant.id, primary_img.id) if primary_img else None,
        next_due_task=next_task,
        next_watering_task=next_watering_task,
        suggested_next_watering_at=suggested_next,
        upcoming_tasks_count=len(ordered_tasks),
        upcoming_activities=[serialize_care_task(t, plant.name) for t in ordered_tasks[:3]],
        latest_diagnosis=latest_diagnosis,
        latest_diagnosis_status=latest_diagnosis_status,
        soil_check_notice=soil_notice,
        needs_watering=needs_watering,
        created_at=plant.created_at,
        updated_at=plant.updated_at,
    )


async def get_owned_plant(db: AsyncSession, user_id: int, plant_id: int) -> Plant:
    """Fetch a plant strictly owned by user_id, or raise 404."""
    plant = await db.scalar(
        select(Plant).where(Plant.id == plant_id, Plant.user_id == user_id)
    )
    if plant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")
    return plant


async def list_user_plants(
    db: AsyncSession,
    user_id: int,
    *,
    q: str | None = None,
    category: str | None = None,
    environment: str | None = None,
    sort: str = "name_asc",
) -> list[PlantSummaryResponse]:
    """List plants belonging exclusively to user_id with search, filters, and sort."""
    stmt = select(Plant).where(Plant.user_id == user_id)

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Plant.name.ilike(pattern),
                Plant.species.ilike(pattern),
                Plant.location_detail.ilike(pattern),
                Plant.category.ilike(pattern),
            )
        )

    if category and category != "all":
        stmt = stmt.where(Plant.category == category)

    if environment and environment != "all":
        stmt = stmt.where(Plant.environment == environment)

    if sort == "name_desc":
        stmt = stmt.order_by(desc(Plant.name))
    elif sort == "health":
        severity = case(
            (Plant.health_status == "critical", 0),
            (Plant.health_status == "needs_attention", 1),
            else_=2,
        )
        stmt = stmt.order_by(asc(severity), asc(Plant.name))
    elif sort == "newest":
        stmt = stmt.order_by(desc(Plant.created_at))
    else:
        stmt = stmt.order_by(asc(Plant.name))

    plants = list((await db.scalars(stmt)).all())
    if not plants:
        return []

    plant_ids = [p.id for p in plants]
    tasks = list(
        (
            await db.scalars(
                select(CareTask).where(
                    CareTask.user_id == user_id,
                    CareTask.plant_id.in_(plant_ids),
                    CareTask.completed_at.is_(None),
                )
            )
        ).all()
    )
    tasks_by_plant: dict[int, list[CareTask]] = {}
    for task in tasks:
        tasks_by_plant.setdefault(task.plant_id, []).append(task)

    latest_diag_by_plant: dict[int, tuple[str, str | None, datetime]] = {}
    reports = list(
        (
            await db.scalars(
                select(PlantHealthReport)
                .where(
                    PlantHealthReport.user_id == user_id,
                    PlantHealthReport.plant_id.in_(plant_ids),
                )
                .order_by(desc(PlantHealthReport.created_at))
            )
        ).all()
    )
    for rep in reports:
        if rep.plant_id not in latest_diag_by_plant:
            latest_diag_by_plant[rep.plant_id] = (
                rep.summary,
                rep.status,
                ensure_utc(rep.created_at),
            )

    scans = list(
        (
            await db.scalars(
                select(DiagnosisScan)
                .where(
                    DiagnosisScan.user_id == user_id,
                    DiagnosisScan.plant_id.in_(plant_ids),
                )
                .order_by(desc(DiagnosisScan.created_at))
            )
        ).all()
    )
    for sc in scans:
        if sc.plant_id is None:
            continue
        sc_time = ensure_utc(sc.created_at)
        existing = latest_diag_by_plant.get(sc.plant_id)
        if existing is None or sc_time > existing[2]:
            latest_diag_by_plant[sc.plant_id] = (
                sc.most_likely_problem,
                sc.outcome_status,
                sc_time,
            )

    return [
        serialize_plant_summary(
            plant,
            tasks_by_plant.get(plant.id, []),
            latest_diagnosis=(
                latest_diag_by_plant[plant.id][0] if plant.id in latest_diag_by_plant else None
            ),
            latest_diagnosis_status=(
                latest_diag_by_plant[plant.id][1] if plant.id in latest_diag_by_plant else None
            ),
        )
        for plant in plants
    ]


async def get_plant_detail(
    db: AsyncSession, user_id: int, plant_id: int
) -> PlantDetailResponse:
    """Return full plant profile including images, reminders, activities, and reports."""
    plant = await get_owned_plant(db, user_id, plant_id)

    tasks = list(
        (
            await db.scalars(
                select(CareTask).where(
                    CareTask.user_id == user_id, CareTask.plant_id == plant.id
                )
            )
        ).all()
    )
    upcoming = sorted(
        [t for t in tasks if t.completed_at is None],
        key=lambda t: effective_due_utc(t.due_at, t.snoozed_until),
    )
    previous = sorted(
        [t for t in tasks if t.completed_at is not None],
        key=lambda t: ensure_utc(t.completed_at),
        reverse=True,
    )

    reports = list(
        (
            await db.scalars(
                select(PlantHealthReport)
                .where(
                    PlantHealthReport.user_id == user_id,
                    PlantHealthReport.plant_id == plant.id,
                )
                .order_by(desc(PlantHealthReport.created_at))
            )
        ).all()
    )

    latest_scan = await db.scalar(
        select(DiagnosisScan)
        .where(DiagnosisScan.user_id == user_id, DiagnosisScan.plant_id == plant.id)
        .order_by(desc(DiagnosisScan.created_at))
        .limit(1)
    )
    latest_diag_text: str | None = reports[0].summary if reports else None
    latest_diag_status: str | None = reports[0].status if reports else None
    if latest_scan is not None:
        if not reports or ensure_utc(latest_scan.created_at) >= ensure_utc(reports[0].created_at):
            latest_diag_text = latest_scan.most_likely_problem
            latest_diag_status = latest_scan.outcome_status

    summary = serialize_plant_summary(
        plant,
        upcoming,
        latest_diagnosis=latest_diag_text,
        latest_diagnosis_status=latest_diag_status,
    )
    return PlantDetailResponse(
        **summary.model_dump(),
        images=[serialize_image(img) for img in plant.images],
        upcoming_reminders=[serialize_care_task(t, plant.name) for t in upcoming],
        previous_activities=[serialize_care_task(t, plant.name) for t in previous],
        diagnosis_history=[serialize_health_report(r, plant.name) for r in reports],
    )


async def create_plant(
    db: AsyncSession, user: User, payload: PlantCreateRequest
) -> PlantDetailResponse:
    """Create a plant and its initial recurring watering reminder."""
    user_tz = (user.profile.timezone if user.profile else "UTC") or "UTC"
    last_watered = ensure_utc(payload.last_watered_at) if payload.last_watered_at else None
    estimated = estimate_initial_watering_plan(
        name=payload.name,
        species=payload.species,
        category=payload.category,
        environment=payload.environment,
        sunlight=payload.sunlight,
        soil_type=payload.soil_type,
        pot_size=payload.pot_size,
        location_detail=payload.location_detail,
        watering_style=payload.watering_style,
        last_watered_at=last_watered,
    )
    resolved_freq = payload.watering_frequency_days or estimated.recommended_frequency_days
    resolved_pref = (
        payload.watering_preference.strip()
        if payload.watering_preference and len(payload.watering_preference.strip()) >= 2
        else estimated.watering_preference
    )

    plant = Plant(
        user_id=user.id,
        name=payload.name,
        species=payload.species,
        category=payload.category,
        environment=payload.environment,
        acquired_date=payload.acquired_date or date.today(),
        location_detail=payload.location_detail,
        sunlight=payload.sunlight,
        soil_type=payload.soil_type,
        watering_preference=resolved_pref,
        watering_frequency_days=resolved_freq,
        pot_size=payload.pot_size,
        last_watered_at=last_watered,
        soil_moisture_note=payload.soil_moisture_note,
        health_status=payload.health_status,
        notes=payload.notes,
    )
    db.add(plant)
    await db.flush()

    initial_anchor = last_watered or utc_now()
    initial_due = initial_anchor + timedelta(days=resolved_freq)
    if last_watered is not None and initial_due <= utc_now():
        initial_due = utc_now()

    initial_watering = CareTask(
        plant_id=plant.id,
        user_id=user.id,
        task_type="watering",
        title=f"Water {plant.name}",
        notes=f"{estimated.watering_instructions} ({estimated.soil_check_notice})",
        due_at=initial_due,
        recurrence_unit="custom_days",
        recurrence_interval=resolved_freq,
        recurrence_days=resolved_freq,
        task_timezone=user_tz,
    )
    db.add(initial_watering)
    await db.commit()
    return await get_plant_detail(db, user.id, plant.id)


async def update_plant(
    db: AsyncSession, user: User, plant_id: int, payload: PlantUpdateRequest
) -> PlantDetailResponse:
    """Update editable details of an owned plant."""
    plant = await get_owned_plant(db, user.id, plant_id)
    updates = payload.model_dump(exclude_unset=True)
    watering_style = updates.pop("watering_style", None)
    if watering_style and "watering_preference" not in updates:
        style_labels = {
            "frequent": "Frequently watered — keep top soil lightly moist",
            "moderate": "Moderately watered — water when top 3–5 cm feel dry",
            "occasional": "Occasionally watered — allow deep dry-down between soakings",
            "not_sure": "Estimated cadence — check top 3–5 cm of soil before watering",
        }
        updates["watering_preference"] = style_labels.get(watering_style, plant.watering_preference)

    for field, value in updates.items():
        if field == "last_watered_at" and value is not None:
            value = ensure_utc(value)
        setattr(plant, field, value)

    if "watering_frequency_days" in updates:
        pending_watering = list(
            (
                await db.scalars(
                    select(CareTask).where(
                        CareTask.user_id == user.id,
                        CareTask.plant_id == plant.id,
                        CareTask.task_type == "watering",
                        CareTask.completed_at.is_(None),
                    )
                )
            ).all()
        )
        for task in pending_watering:
            task.recurrence_unit = "custom_days"
            task.recurrence_interval = plant.watering_frequency_days
            task.recurrence_days = plant.watering_frequency_days

    await db.commit()
    return await get_plant_detail(db, user.id, plant.id)


async def delete_plant(db: AsyncSession, user: User, plant_id: int) -> None:
    """Delete an owned plant and remove all stored photographs from disk."""
    settings = get_settings()
    plant = await get_owned_plant(db, user.id, plant_id)
    filenames = [img.filename for img in plant.images]

    await db.delete(plant)
    await db.commit()

    for fname in filenames:
        remove_stored_webp(fname, settings.plant_upload_dir)


async def add_plant_image(
    db: AsyncSession,
    user: User,
    plant_id: int,
    file: UploadFile,
    *,
    image_type: str = "growth",
    is_primary: bool = False,
    caption: str | None = None,
    taken_at: date | None = None,
) -> PlantImageResponse:
    """Validate, EXIF-strip, store, and attach a photo to an owned plant."""
    settings = get_settings()
    plant = await get_owned_plant(db, user.id, plant_id)

    clean_type = "cover" if image_type == "cover" else "growth"
    make_primary = bool(is_primary or clean_type == "cover" or not plant.images)

    filename = await sanitize_and_save_webp(
        file,
        upload_dir=settings.plant_upload_dir,
        max_bytes=settings.max_plant_image_bytes,
        max_size=(1400, 1400),
        square_crop=False,
    )

    if make_primary:
        for existing_img in plant.images:
            existing_img.is_primary = False

    new_img = PlantImage(
        plant_id=plant.id,
        user_id=user.id,
        filename=filename,
        image_type=clean_type,
        is_primary=make_primary,
        caption=(caption or "").strip()[:240] or None,
        taken_at=taken_at,
    )
    db.add(new_img)
    await db.commit()
    await db.refresh(new_img)
    return serialize_image(new_img)


async def delete_plant_image(
    db: AsyncSession, user: User, plant_id: int, image_id: int
) -> None:
    """Delete an owned plant photograph and promote a fallback primary if needed."""
    settings = get_settings()
    await get_owned_plant(db, user.id, plant_id)

    image = await db.scalar(
        select(PlantImage).where(
            PlantImage.id == image_id,
            PlantImage.plant_id == plant_id,
            PlantImage.user_id == user.id,
        )
    )
    if image is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")

    was_primary = image.is_primary
    filename = image.filename
    await db.delete(image)
    await db.flush()

    if was_primary:
        fallback = await db.scalar(
            select(PlantImage)
            .where(PlantImage.plant_id == plant_id, PlantImage.user_id == user.id)
            .order_by(desc(PlantImage.created_at))
        )
        if fallback is not None:
            fallback.is_primary = True

    await db.commit()
    remove_stored_webp(filename, settings.plant_upload_dir)


async def resolve_owned_plant_image_path(
    db: AsyncSession, user_id: int, plant_id: int, image_id: int
) -> Path:
    """Authorize ownership before serving any private plant image file."""
    settings = get_settings()
    image = await db.scalar(
        select(PlantImage).where(
            PlantImage.id == image_id,
            PlantImage.plant_id == plant_id,
            PlantImage.user_id == user_id,
        )
    )
    if image is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")

    path = resolve_stored_webp(image.filename, settings.plant_upload_dir)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")
    return path


async def _get_owned_care_task_pair(
    db: AsyncSession, user_id: int, task_id: int
) -> tuple[CareTask, str]:
    row = (
        await db.execute(
            select(CareTask, Plant.name)
            .join(Plant, CareTask.plant_id == Plant.id)
            .where(
                CareTask.id == task_id,
                CareTask.user_id == user_id,
                Plant.user_id == user_id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Care task not found.")
    return row[0], row[1]


async def create_care_task(
    db: AsyncSession, user: User, plant_id: int, payload: CareTaskCreateRequest
) -> CareTaskResponse:
    """Schedule a new care reminder/activity on an owned plant with timezone awareness."""
    plant = await get_owned_plant(db, user.id, plant_id)
    tz_name = (
        payload.task_timezone
        or (user.profile.timezone if user.profile else "UTC")
        or "UTC"
    )
    due_utc = ensure_utc(payload.due_at)
    if payload.due_at.tzinfo is None:
        # Interpret naive timestamp in the user's selected timezone
        tz = get_zone(tz_name)
        due_utc = payload.due_at.replace(tzinfo=tz).astimezone(ensure_utc(utc_now()).tzinfo)

    rec_unit = payload.recurrence_unit or "none"
    rec_interval = payload.recurrence_interval or 1

    task = CareTask(
        plant_id=plant.id,
        user_id=user.id,
        task_type=payload.task_type,
        custom_label=payload.custom_label,
        title=payload.title,
        notes=(payload.notes or "").strip() or None,
        due_at=due_utc,
        recurrence_unit=rec_unit,
        recurrence_interval=rec_interval,
        recurrence_days=compute_legacy_recurrence_days(rec_unit, rec_interval),
        task_timezone=tz_name,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return serialize_care_task(task, plant.name)


async def update_care_task(
    db: AsyncSession, user: User, task_id: int, payload: CareTaskUpdateRequest
) -> CareTaskResponse:
    """Edit fields or recurrence rules on an owned care reminder."""
    task, plant_name = await _get_owned_care_task_pair(db, user.id, task_id)
    updates = payload.model_dump(exclude_unset=True)

    for field, value in updates.items():
        if field == "due_at" and value is not None:
            tz_name = updates.get("task_timezone") or task.task_timezone or "UTC"
            if value.tzinfo is None:
                value = value.replace(tzinfo=get_zone(tz_name)).astimezone(ensure_utc(utc_now()).tzinfo)
            else:
                value = ensure_utc(value)
            task.due_at = value
            task.snoozed_until = None
        else:
            setattr(task, field, value)

    if "recurrence_unit" in updates or "recurrence_interval" in updates:
        task.recurrence_days = compute_legacy_recurrence_days(
            task.recurrence_unit, task.recurrence_interval
        )

    if task.task_type != "custom":
        task.custom_label = None

    await db.commit()
    await db.refresh(task)
    return serialize_care_task(task, plant_name)


async def snooze_care_task(
    db: AsyncSession, user: User, task_id: int, payload: CareTaskSnoozeRequest
) -> CareTaskResponse:
    """Snooze a reminder forward without breaking its base recurrence schedule."""
    task, plant_name = await _get_owned_care_task_pair(db, user.id, task_id)
    if task.completed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Completed tasks cannot be snoozed.",
        )

    now = utc_now()
    current_eff = effective_due_utc(task.due_at, task.snoozed_until)

    if payload.snooze_until is not None:
        target = ensure_utc(payload.snooze_until)
        if target <= now:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Snooze target time must be in the future.",
            )
    elif payload.days is not None:
        target = max(current_eff, now) + timedelta(days=payload.days)
    elif payload.minutes is not None:
        target = now + timedelta(minutes=payload.minutes)
    else:
        target = max(current_eff, now) + timedelta(days=1)

    task.snoozed_until = target
    await db.commit()
    await db.refresh(task)
    return serialize_care_task(task, plant_name)


async def reschedule_care_task(
    db: AsyncSession, user: User, task_id: int, payload: CareTaskRescheduleRequest
) -> CareTaskResponse:
    """Move a reminder to a new date/time and optional timezone."""
    task, plant_name = await _get_owned_care_task_pair(db, user.id, task_id)
    tz_name = payload.task_timezone or task.task_timezone or "UTC"
    due_utc = (
        payload.due_at.replace(tzinfo=get_zone(tz_name)).astimezone(ensure_utc(utc_now()).tzinfo)
        if payload.due_at.tzinfo is None
        else ensure_utc(payload.due_at)
    )

    task.due_at = due_utc
    task.snoozed_until = None
    task.task_timezone = tz_name
    if payload.condition_note:
        task.is_adaptive = True
        task.condition_note = payload.condition_note.strip()[:240]

    await db.commit()
    await db.refresh(task)
    return serialize_care_task(task, plant_name)


async def list_user_care_tasks(
    db: AsyncSession,
    user_id: int,
    *,
    status_filter: str = "all",
    plant_id: int | None = None,
) -> list[CareTaskResponse]:
    """List care tasks strictly owned by user_id across today/upcoming/overdue/completed."""
    stmt = (
        select(CareTask, Plant.name)
        .join(Plant, CareTask.plant_id == Plant.id)
        .where(CareTask.user_id == user_id, Plant.user_id == user_id)
    )
    if plant_id is not None:
        stmt = stmt.where(CareTask.plant_id == plant_id)

    rows = (await db.execute(stmt)).all()
    now = utc_now()
    serialized = [
        serialize_care_task(task, plant_name, now_utc=now)
        for task, plant_name in rows
    ]

    if status_filter in ("today", "upcoming", "overdue", "completed"):
        serialized = [t for t in serialized if t.bucket == status_filter]

    if status_filter == "completed":
        serialized.sort(
            key=lambda t: t.completed_at or t.created_at,
            reverse=True,
        )
    else:
        bucket_rank = {"overdue": 0, "today": 1, "upcoming": 2, "completed": 3}
        serialized.sort(key=lambda t: (bucket_rank.get(t.bucket, 9), t.effective_due_at))

    return serialized


async def complete_care_task(
    db: AsyncSession, user: User, task_id: int
) -> CareTaskResponse:
    """Mark a care task completed and compute the next timezone-aware due date."""
    task, plant_name = await _get_owned_care_task_pair(db, user.id, task_id)

    if task.completed_at is None:
        now = utc_now()
        task.completed_at = now
        if task.task_type == "watering":
            plant = await db.scalar(
                select(Plant).where(
                    Plant.id == task.plant_id, Plant.user_id == user.id
                )
            )
            if plant is not None:
                plant.last_watered_at = now

        unit = task.recurrence_unit or ("custom_days" if task.recurrence_days else "none")
        interval = task.recurrence_interval or (task.recurrence_days or 1)
        next_due = calculate_next_due_at(
            due_at=task.due_at,
            recurrence_unit=unit,
            recurrence_interval=interval,
            task_timezone=task.task_timezone or "UTC",
            completed_at=now,
        )
        if next_due is not None:
            next_task = CareTask(
                plant_id=task.plant_id,
                user_id=user.id,
                task_type=task.task_type,
                custom_label=task.custom_label,
                title=task.title,
                notes=task.notes,
                due_at=next_due,
                recurrence_unit=unit,
                recurrence_interval=interval,
                recurrence_days=compute_legacy_recurrence_days(unit, interval),
                task_timezone=task.task_timezone or "UTC",
                is_adaptive=task.is_adaptive,
            )
            db.add(next_task)

        await db.commit()
        await db.refresh(task)

    return serialize_care_task(task, plant_name)


async def delete_care_task(db: AsyncSession, user: User, task_id: int) -> None:
    """Delete an owned care task."""
    task = await db.scalar(
        select(CareTask).where(CareTask.id == task_id, CareTask.user_id == user.id)
    )
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Care task not found.")
    await db.delete(task)
    await db.commit()


async def create_health_report(
    db: AsyncSession, user: User, plant_id: int, payload: HealthReportCreateRequest
) -> HealthReportResponse:
    """Record a manual plant health observation and update plant health_status."""
    plant = await get_owned_plant(db, user.id, plant_id)
    report = PlantHealthReport(
        plant_id=plant.id,
        user_id=user.id,
        status=payload.status,
        summary=payload.summary.strip(),
        details=(payload.details or "").strip() or None,
        source="manual_note",
    )
    plant.health_status = payload.status
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return serialize_health_report(report, plant.name)
