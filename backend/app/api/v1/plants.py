"""Protected REST endpoints for My Garden, plant profiles, images, and care tasks."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.modules import PersonalizedCareRecommendationResponse
from app.schemas.plant import (
    ApplySuggestedSchedulesRequest,
    CareTaskCreateRequest,
    CareTaskResponse,
    ConditionAdaptationResult,
    HealthReportCreateRequest,
    HealthReportResponse,
    PlantConditionAdaptRequest,
    PlantCreateRequest,
    PlantDetailResponse,
    PlantImageResponse,
    PlantSummaryResponse,
    PlantUpdateRequest,
    ScheduleEstimateResponse,
    SuggestedScheduleItem,
)
from app.services.care_intelligence import compute_personalized_care
from app.services.growth_journal_service import generate_plant_history_pdf
from app.services.plant_service import (
    add_plant_image,
    create_care_task,
    create_health_report,
    create_plant,
    delete_plant,
    delete_plant_image,
    estimate_initial_watering_plan,
    get_owned_plant,
    get_plant_detail,
    list_user_plants,
    resolve_owned_plant_image_path,
    serialize_care_task,
    update_plant,
)
from app.services.schedule_intelligence import (
    adapt_schedules_for_condition,
    apply_suggested_schedules,
    suggest_schedules_for_plant,
)

router = APIRouter(prefix="/plants", tags=["plants"])


@router.get("", response_model=list[PlantSummaryResponse], summary="List current user's plants")
async def list_my_plants(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=40),
    environment: str | None = Query(default=None, max_length=20),
    sort: Literal["name_asc", "name_desc", "health", "newest"] = Query(default="name_asc"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PlantSummaryResponse]:
    """Return plants owned strictly by the authenticated user."""
    return await list_user_plants(
        db,
        user.id,
        q=q,
        category=category,
        environment=environment,
        sort=sort,
    )


@router.post(
    "",
    response_model=PlantDetailResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Add a new plant to My Garden",
)
async def create_my_plant(
    payload: PlantCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlantDetailResponse:
    """Create a user-owned plant and schedule its initial watering reminder."""
    return await create_plant(db, user, payload)


@router.get(
    "/estimate-schedule",
    response_model=ScheduleEstimateResponse,
    summary="Preview adaptive initial watering schedule from plant conditions",
)
async def estimate_schedule_preview(
    name: str = Query(default="Plant", max_length=120),
    species: str | None = Query(default=None, max_length=160),
    category: str = Query(default="foliage", max_length=40),
    environment: str = Query(default="indoor", max_length=20),
    sunlight: str = Query(default="bright_indirect", max_length=40),
    soil_type: str | None = Query(default=None, max_length=120),
    pot_size: str = Query(default="medium", max_length=20),
    watering_style: str | None = Query(default=None, max_length=24),
    last_watered_at: str | None = Query(default=None, max_length=40),
    _user: User = Depends(get_current_user),
) -> ScheduleEstimateResponse:
    """Preview an estimated watering interval and soil-check notice from species and conditions."""
    from datetime import datetime as _dt

    parsed_last_watered = None
    if last_watered_at and last_watered_at.strip():
        try:
            raw_val = last_watered_at.strip()
            if len(raw_val) == 10:
                parsed_last_watered = _dt.fromisoformat(f"{raw_val}T09:00:00+00:00")
            else:
                parsed_last_watered = _dt.fromisoformat(raw_val.replace("Z", "+00:00"))
        except ValueError:
            parsed_last_watered = None

    return estimate_initial_watering_plan(
        name=name,
        species=species,
        category=category,
        environment=environment,
        sunlight=sunlight,
        soil_type=soil_type,
        pot_size=pot_size,
        watering_style=watering_style,
        last_watered_at=parsed_last_watered,
    )


@router.get(
    "/{plant_id}",
    response_model=PlantDetailResponse,
    summary="Get full profile for an owned plant",
)
async def read_my_plant(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlantDetailResponse:
    """Return detailed plant profile, images, reminders, activities, and health reports."""
    return await get_plant_detail(db, user.id, plant_id)


@router.patch(
    "/{plant_id}",
    response_model=PlantDetailResponse,
    dependencies=[Depends(require_csrf)],
    summary="Update details for an owned plant",
)
async def update_my_plant(
    plant_id: int,
    payload: PlantUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlantDetailResponse:
    """Update fields on a plant owned by the current user."""
    return await update_plant(db, user, plant_id, payload)


@router.delete(
    "/{plant_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete an owned plant",
)
async def delete_my_plant(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Remove a plant and all associated photographs and tasks."""
    await delete_plant(db, user, plant_id)
    return MessageResponse(message="Plant removed from your garden.")


@router.post(
    "/{plant_id}/images",
    response_model=PlantImageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Upload cover or growth photograph for an owned plant",
)
async def upload_plant_photo(
    plant_id: int,
    image: UploadFile = File(...),
    image_type: Literal["cover", "growth"] = Form("growth"),
    is_primary: bool = Form(False),
    caption: str | None = Form(None),
    taken_at: date | None = Form(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlantImageResponse:
    """Validate, EXIF-strip, and attach a photograph to an owned plant."""
    return await add_plant_image(
        db,
        user,
        plant_id,
        image,
        image_type=image_type,
        is_primary=is_primary,
        caption=caption,
        taken_at=taken_at,
    )


@router.delete(
    "/{plant_id}/images/{image_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete an owned plant photograph",
)
async def remove_plant_photo(
    plant_id: int,
    image_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an image belonging to an owned plant."""
    await delete_plant_image(db, user, plant_id, image_id)
    return MessageResponse(message="Photograph deleted.")


@router.get(
    "/{plant_id}/images/{image_id}/file",
    summary="Serve a private plant photograph strictly to its owner",
)
async def download_plant_photo(
    plant_id: int,
    image_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Serve private plant photographs after verifying user ownership."""
    file_path = await resolve_owned_plant_image_path(db, user.id, plant_id, image_id)
    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post(
    "/{plant_id}/care-tasks",
    response_model=CareTaskResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Add a care reminder or scheduled activity to an owned plant",
)
async def add_plant_care_task(
    plant_id: int,
    payload: CareTaskCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CareTaskResponse:
    """Create a scheduled care task for an owned plant."""
    return await create_care_task(db, user, plant_id, payload)


@router.post(
    "/{plant_id}/health-reports",
    response_model=HealthReportResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Log a health observation for an owned plant",
)
async def add_plant_health_report(
    plant_id: int,
    payload: HealthReportCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HealthReportResponse:
    """Record a manual botanical health status observation and update plant health."""
    return await create_health_report(db, user, plant_id, payload)


@router.get(
    "/{plant_id}/suggested-schedules",
    response_model=list[SuggestedScheduleItem],
    summary="Generate intelligent care schedule suggestions for an owned plant",
)
async def get_plant_suggested_schedules(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SuggestedScheduleItem]:
    """Compute species, sunlight, soil, and environment-tailored care recommendations."""
    plant = await get_owned_plant(db, user.id, plant_id)
    tz_name = (user.profile.timezone if user.profile else "UTC") or "UTC"
    return suggest_schedules_for_plant(plant, user_timezone=tz_name)


@router.post(
    "/{plant_id}/apply-suggested-schedules",
    response_model=list[CareTaskResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Apply intelligent care schedule suggestions to an owned plant",
)
async def apply_plant_suggested_schedules(
    plant_id: int,
    payload: ApplySuggestedSchedulesRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CareTaskResponse]:
    """Persist selected recommended schedules on an owned plant without duplicates."""
    plant = await get_owned_plant(db, user.id, plant_id)
    created = await apply_suggested_schedules(
        db,
        user,
        plant,
        task_types=payload.task_types,
        task_timezone=payload.task_timezone,
        overrides=payload.overrides,
    )
    return [serialize_care_task(t, plant.name) for t in created]


@router.post(
    "/{plant_id}/adapt-schedules",
    response_model=ConditionAdaptationResult,
    dependencies=[Depends(require_csrf)],
    summary="Adapt reminders based on plant conditions or grower observations",
)
async def adapt_plant_schedules(
    plant_id: int,
    payload: PlantConditionAdaptRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConditionAdaptationResult:
    """Adjust watering, pest, or seasonal reminders when plant condition changes."""
    plant = await get_owned_plant(db, user.id, plant_id)
    return await adapt_schedules_for_condition(
        db,
        user,
        plant,
        condition=payload.condition,
        notes=payload.notes,
        serialize_fn=serialize_care_task,
    )


@router.get(
    "/{plant_id}/care-recommendations",
    response_model=PersonalizedCareRecommendationResponse,
    summary="Compute contextual care and watering recommendations for an owned plant",
)
async def get_plant_care_recommendations(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PersonalizedCareRecommendationResponse:
    """Factor species, environment, soil, pot size, history, and live weather into care guidance."""
    plant = await get_owned_plant(db, user.id, plant_id)
    return await compute_personalized_care(db, user, plant)


@router.get(
    "/{plant_id}/report.pdf",
    summary="Download a PDF plant history report for an owned plant",
)
async def download_plant_history_pdf(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Compile plant profile, growth logs, care tasks, AI scans, and journal entries into a PDF."""
    pdf_bytes, filename = await generate_plant_history_pdf(db, user, plant_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )
