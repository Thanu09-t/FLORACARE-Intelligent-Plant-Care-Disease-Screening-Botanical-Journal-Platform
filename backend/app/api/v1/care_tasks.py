"""Protected REST endpoints for care reminders: list, edit, snooze, reschedule, complete."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.plant import (
    CareTaskRescheduleRequest,
    CareTaskResponse,
    CareTaskSnoozeRequest,
    CareTaskUpdateRequest,
)
from app.services.plant_service import (
    complete_care_task,
    delete_care_task,
    list_user_care_tasks,
    reschedule_care_task,
    snooze_care_task,
    update_care_task,
)

router = APIRouter(prefix="/care-tasks", tags=["care-tasks"])


@router.get("", response_model=list[CareTaskResponse], summary="List user's care tasks")
async def list_my_care_tasks(
    status: Literal["all", "today", "upcoming", "overdue", "completed"] = Query(default="all"),
    plant_id: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CareTaskResponse]:
    """Return tasks owned by the current user, classified into today/upcoming/overdue/completed."""
    return await list_user_care_tasks(
        db, user.id, status_filter=status, plant_id=plant_id
    )


@router.patch(
    "/{task_id}",
    response_model=CareTaskResponse,
    dependencies=[Depends(require_csrf)],
    summary="Edit a care reminder",
)
async def edit_my_care_task(
    task_id: int,
    payload: CareTaskUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CareTaskResponse:
    """Update activity type, title, date/time, timezone, notes, or recurrence rule."""
    return await update_care_task(db, user, task_id, payload)


@router.post(
    "/{task_id}/snooze",
    response_model=CareTaskResponse,
    dependencies=[Depends(require_csrf)],
    summary="Snooze a care reminder",
)
async def snooze_my_care_task(
    task_id: int,
    payload: CareTaskSnoozeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CareTaskResponse:
    """Postpone a reminder temporarily while preserving its base recurrence cadence."""
    return await snooze_care_task(db, user, task_id, payload)


@router.post(
    "/{task_id}/reschedule",
    response_model=CareTaskResponse,
    dependencies=[Depends(require_csrf)],
    summary="Reschedule a care reminder to a new date/time",
)
async def reschedule_my_care_task(
    task_id: int,
    payload: CareTaskRescheduleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CareTaskResponse:
    """Move a reminder to a new due timestamp and clear any prior snooze."""
    return await reschedule_care_task(db, user, task_id, payload)


@router.post(
    "/{task_id}/complete",
    response_model=CareTaskResponse,
    dependencies=[Depends(require_csrf)],
    summary="Mark a care task completed and calculate next occurrence",
)
async def complete_my_care_task(
    task_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CareTaskResponse:
    """Complete a task and schedule its next recurring occurrence if applicable."""
    return await complete_care_task(db, user, task_id)


@router.delete(
    "/{task_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete a care task",
)
async def remove_my_care_task(
    task_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Remove an owned care task."""
    await delete_care_task(db, user, task_id)
    return MessageResponse(message="Care task removed.")
