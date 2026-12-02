"""Protected REST endpoints for in-website, browser, email, and push notifications."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.notification import (
    NotificationCheckSummary,
    NotificationListResponse,
    NotificationPreferencesRequest,
    NotificationResponse,
    PushSubscriptionRequest,
    PushSubscriptionStatusResponse,
)
from app.schemas.user import UserResponse
from app.services.notification_service import (
    get_push_subscription_status,
    list_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    remove_push_subscription,
    run_reminder_notification_sweep,
    save_push_subscription,
    update_notification_preferences,
)
from app.services.user_service import serialize_user

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse, summary="List user notifications")
async def get_my_notifications(
    unread_only: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationListResponse:
    """Return deduplicated notifications belonging strictly to the current user."""
    return await list_user_notifications(db, user.id, unread_only=unread_only)


@router.post(
    "/check-now",
    response_model=NotificationCheckSummary,
    dependencies=[Depends(require_csrf)],
    summary="Check current user's due and overdue reminders now",
)
async def check_my_reminders_now(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationCheckSummary:
    """Run the reminder & overdue check immediately for the current user."""
    return await run_reminder_notification_sweep(db, user_id_filter=user.id)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    dependencies=[Depends(require_csrf)],
    summary="Mark a notification as read",
)
async def read_notification(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    """Mark a single notification owned by the current user as read."""
    item = await mark_notification_read(db, user.id, notification_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found."
        )
    return item


@router.post(
    "/read-all",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Mark all unread notifications as read",
)
async def read_all_notifications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Mark all unread notifications for the current user as read."""
    count = await mark_all_notifications_read(db, user.id)
    return MessageResponse(message=f"Marked {count} notification(s) as read.")


@router.patch(
    "/preferences",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf)],
    summary="Update timezone and notification preferences",
)
async def patch_notification_preferences(
    payload: NotificationPreferencesRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Persist timezone and notification channel preferences."""
    await update_notification_preferences(db, user, payload)
    await db.refresh(user)
    return serialize_user(user)


@router.get(
    "/push-subscriptions",
    response_model=PushSubscriptionStatusResponse,
    summary="Inspect Web Push subscription status",
)
async def read_push_subscription_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PushSubscriptionStatusResponse:
    """Return whether current user has registered push subscriptions."""
    return await get_push_subscription_status(db, user.id)


@router.post(
    "/push-subscriptions",
    response_model=PushSubscriptionStatusResponse,
    dependencies=[Depends(require_csrf)],
    summary="Register optional Web Push subscription",
)
async def register_push(
    payload: PushSubscriptionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PushSubscriptionStatusResponse:
    """Save an optional browser push subscription for the authenticated user."""
    return await save_push_subscription(
        db, user, payload, user_agent=request.headers.get("user-agent")
    )


@router.delete(
    "/push-subscriptions",
    response_model=PushSubscriptionStatusResponse,
    dependencies=[Depends(require_csrf)],
    summary="Remove Web Push subscription",
)
async def unregister_push(
    endpoint: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PushSubscriptionStatusResponse:
    """Unregister Web Push subscription(s) for the current user."""
    return await remove_push_subscription(db, user, endpoint=endpoint)
