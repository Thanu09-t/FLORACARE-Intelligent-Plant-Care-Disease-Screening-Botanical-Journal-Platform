"""REST endpoints for Module 1: Guided Plant Rescue Mode playbooks, saved plans, and schedule creation."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.modules import (
    ConvertRescueRemindersResult,
    RescuePlanCreateRequest,
    RescuePlanResponse,
    RescuePlanUpdateRequest,
    RescuePlaybookResponse,
)
from app.services.rescue_service import (
    convert_rescue_plan_to_reminders,
    create_rescue_plan,
    get_rescue_playbook,
    list_rescue_playbooks,
    list_user_rescue_plans,
    update_rescue_plan,
)

router = APIRouter(prefix="/rescue", tags=["rescue"])


@router.get(
    "/playbooks",
    response_model=list[RescuePlaybookResponse],
    summary="List guided Plant Rescue Mode playbooks",
)
async def read_rescue_playbooks() -> list[RescuePlaybookResponse]:
    """Return structured recovery playbooks covering common plant distress problems."""
    return list_rescue_playbooks()


@router.get(
    "/playbooks/{problem_key}",
    response_model=RescuePlaybookResponse,
    summary="Fetch a single guided Plant Rescue Mode playbook",
)
async def read_rescue_playbook(problem_key: str) -> RescuePlaybookResponse:
    """Return causes, immediate steps, recovery plan, and uncertainty disclaimers."""
    return get_rescue_playbook(problem_key)


@router.get(
    "/plans",
    response_model=list[RescuePlanResponse],
    summary="List current user's saved rescue plans",
)
async def list_my_rescue_plans(
    plant_id: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RescuePlanResponse]:
    """Return Plant Rescue Mode plans strictly owned by the authenticated user."""
    return await list_user_rescue_plans(db, user.id, plant_id=plant_id)


@router.post(
    "/plans",
    response_model=RescuePlanResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Start a rescue plan for an owned plant",
)
async def start_my_rescue_plan(
    payload: RescuePlanCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RescuePlanResponse:
    """Attach a guided rescue plan to a user-owned plant and optional AI scan."""
    return await create_rescue_plan(db, user, payload)


@router.patch(
    "/plans/{plan_id}",
    response_model=RescuePlanResponse,
    dependencies=[Depends(require_csrf)],
    summary="Update step progress, status, or observations on a rescue plan",
)
async def edit_my_rescue_plan(
    plan_id: int,
    payload: RescuePlanUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RescuePlanResponse:
    """Save checklist progress, resolution state, or notes on an owned rescue plan."""
    return await update_rescue_plan(db, user, plan_id, payload)


@router.post(
    "/plans/{plan_id}/convert-reminders",
    response_model=ConvertRescueRemindersResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Convert a rescue plan's follow-up schedule into recurring Care Calendar tasks",
)
async def create_reminders_from_rescue_plan(
    plan_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConvertRescueRemindersResult:
    """Generate recurring care reminders from the rescue playbook for the owned plant."""
    return await convert_rescue_plan_to_reminders(db, user, plan_id)
