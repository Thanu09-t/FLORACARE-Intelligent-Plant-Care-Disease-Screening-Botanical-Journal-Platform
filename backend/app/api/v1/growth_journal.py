"""Protected REST endpoints for Module 3: Plant Growth Tracker and Digital Journal."""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.modules import (
    GrowthMeasurementCreateRequest,
    GrowthMeasurementResponse,
    GrowthOverviewResponse,
    JournalEntryCreateRequest,
    JournalEntryResponse,
    JournalEntryUpdateRequest,
)
from app.services.growth_journal_service import (
    build_growth_overview,
    create_growth_measurement,
    create_journal_entry,
    delete_growth_measurement,
    delete_journal_entry,
    list_growth_measurements,
    list_journal_entries,
    update_journal_entry,
)

router = APIRouter(prefix="/growth-journal", tags=["growth-journal"])


@router.get(
    "/plants/{plant_id}/overview",
    response_model=GrowthOverviewResponse,
    summary="Fetch growth timeline, chart series, and before/after photos for an owned plant",
)
async def read_plant_growth_overview(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GrowthOverviewResponse:
    """Aggregate growth measurements, before/after comparison photos, care completion, and health logs."""
    return await build_growth_overview(db, user.id, plant_id)


@router.get(
    "/plants/{plant_id}/measurements",
    response_model=list[GrowthMeasurementResponse],
    summary="List chronological growth measurements for an owned plant",
)
async def list_plant_measurements(
    plant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[GrowthMeasurementResponse]:
    """Return growth measurements strictly owned by the authenticated user."""
    return await list_growth_measurements(db, user.id, plant_id)


@router.post(
    "/plants/{plant_id}/measurements",
    response_model=GrowthMeasurementResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Log a new growth measurement for an owned plant",
)
async def add_plant_measurement(
    plant_id: int,
    payload: GrowthMeasurementCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GrowthMeasurementResponse:
    """Persist plant height, leaf count, flowering state, growth flag, and notes."""
    return await create_growth_measurement(db, user, plant_id, payload)


@router.delete(
    "/measurements/{measurement_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete an owned growth measurement",
)
async def remove_plant_measurement(
    measurement_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a saved growth measurement strictly belonging to the current user."""
    await delete_growth_measurement(db, user.id, measurement_id)
    return MessageResponse(message="Growth measurement deleted.")


@router.get(
    "/journal",
    response_model=list[JournalEntryResponse],
    summary="Browse chronological Digital Journal entries with calendar and plant filters",
)
async def read_my_journal_entries(
    plant_id: int | None = Query(default=None),
    entry_type: str | None = Query(default=None, max_length=40),
    month: str | None = Query(default=None, max_length=7),
    entry_date: date | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JournalEntryResponse]:
    """Return personal gardening journal entries owned by the authenticated user."""
    return await list_journal_entries(
        db,
        user.id,
        plant_id=plant_id,
        entry_type=entry_type,
        month=month,
        entry_date=entry_date,
    )


@router.post(
    "/journal",
    response_model=JournalEntryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Create a Digital Journal entry",
)
async def write_journal_entry(
    payload: JournalEntryCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JournalEntryResponse:
    """Save a daily note, growth observation, problem log, treatment outcome, or reflection."""
    return await create_journal_entry(db, user, payload)


@router.patch(
    "/journal/{entry_id}",
    response_model=JournalEntryResponse,
    dependencies=[Depends(require_csrf)],
    summary="Edit an owned Digital Journal entry",
)
async def edit_journal_entry(
    entry_id: int,
    payload: JournalEntryUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JournalEntryResponse:
    """Modify an owned journal entry."""
    return await update_journal_entry(db, user.id, entry_id, payload)


@router.delete(
    "/journal/{entry_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete an owned Digital Journal entry",
)
async def remove_journal_entry(
    entry_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an owned journal entry."""
    await delete_journal_entry(db, user.id, entry_id)
    return MessageResponse(message="Journal entry deleted.")
