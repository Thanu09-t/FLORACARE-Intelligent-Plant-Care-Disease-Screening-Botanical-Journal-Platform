"""Deduplicated notification dispatch, preferences, push subscriptions, and APScheduler checks."""

from datetime import timedelta

from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import ensure_utc, utc_now
from app.models.notification import Notification, PushSubscription
from app.models.plant import CareTask, Plant
from app.models.user import User, UserProfile
from app.schemas.notification import (
    NotificationCheckSummary,
    NotificationListResponse,
    NotificationPreferencesRequest,
    NotificationResponse,
    PushSubscriptionRequest,
    PushSubscriptionStatusResponse,
)
from app.services.email_service import send_care_notification_email
from app.services.recurrence import effective_due_utc, get_zone


def serialize_notification(item: Notification) -> NotificationResponse:
    channels = [c.strip() for c in (item.channels or "in_app").split(",") if c.strip()]
    return NotificationResponse(
        id=item.id,
        plant_id=item.plant_id,
        care_task_id=item.care_task_id,
        kind=item.kind,
        title=item.title,
        message=item.message,
        channels=channels,
        is_read=item.is_read,
        read_at=item.read_at,
        created_at=item.created_at,
    )


async def _create_deduplicated_notification(
    db: AsyncSession,
    *,
    user: User,
    profile: UserProfile,
    plant: Plant,
    task: CareTask,
    dedupe_key: str,
    kind: str,
    title: str,
    message: str,
    has_push_sub: bool,
) -> Notification | None:
    """Insert notification only if dedupe_key does not already exist."""
    existing = await db.scalar(
        select(Notification).where(Notification.dedupe_key == dedupe_key)
    )
    if existing is not None:
        return None

    channels = ["in_app"]
    if profile.notify_browser:
        channels.append("browser")
    if profile.notify_push and has_push_sub:
        channels.append("push")
    if profile.notify_email:
        channels.append("email")

    notif = Notification(
        user_id=user.id,
        plant_id=plant.id,
        care_task_id=task.id,
        dedupe_key=dedupe_key,
        kind=kind,
        title=title,
        message=message,
        channels=",".join(channels),
    )
    try:
        async with db.begin_nested():
            db.add(notif)
            await db.flush()
    except IntegrityError:
        return None

    if profile.notify_email:
        send_care_notification_email(user.email, title, message)

    return notif


async def run_reminder_notification_sweep(
    db: AsyncSession,
    *,
    now_utc=None,
    user_id_filter: int | None = None,
) -> NotificationCheckSummary:
    """Scan incomplete care tasks and emit deduplicated due/overdue notifications.

    Safe across restarts, missed schedules, snoozes, and timezone differences.
    Strictly routes notifications only to the task/plant owner.
    """
    ref_now = ensure_utc(now_utc) if now_utc else utc_now()

    stmt = (
        select(CareTask, Plant, User, UserProfile)
        .join(Plant, CareTask.plant_id == Plant.id)
        .join(User, CareTask.user_id == User.id)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(
            CareTask.completed_at.is_(None),
            CareTask.user_id == Plant.user_id,
            User.is_active.is_(True),
        )
    )
    if user_id_filter is not None:
        stmt = stmt.where(CareTask.user_id == user_id_filter)

    rows = (await db.execute(stmt)).all()
    if not rows:
        return NotificationCheckSummary(
            checked_tasks=0,
            notifications_created=0,
            overdue_alerts_created=0,
        )

    push_user_ids = set(
        (await db.scalars(select(PushSubscription.user_id).distinct())).all()
    )

    due_created = 0
    overdue_created = 0

    for task, plant, user, profile in rows:
        if profile is None:
            profile = UserProfile(user_id=user.id)

        if not profile.notify_care_reminders:
            continue

        eff_due = effective_due_utc(task.due_at, task.snoozed_until)
        if eff_due > ref_now:
            continue

        tz = get_zone(task.task_timezone or profile.timezone)
        eff_local = eff_due.astimezone(tz)
        now_local = ref_now.astimezone(tz)
        has_push = user.id in push_user_ids

        # 1. Due reminder notification (deduplicated per exact scheduled trigger timestamp)
        activity_names = {
            "watering": "watering",
            "fertilizing": "fertilizing",
            "pruning": "pruning",
            "repotting": "repotting",
            "leaf_cleaning": "leaf cleaning",
            "pest_inspection": "pest inspection",
            "inspection": "plant inspection",
            "soil_inspection": "soil inspection",
            "sunlight_check": "sunlight check",
            "seasonal_maintenance": "seasonal maintenance",
        }
        activity_label = activity_names.get(
            (task.task_type or "").lower(),
            (task.task_type or "plant care").replace("_", " "),
        )
        due_key = f"due:{task.id}:{eff_due.strftime('%Y%m%d%H%M')}"
        due_notif = await _create_deduplicated_notification(
            db,
            user=user,
            profile=profile,
            plant=plant,
            task=task,
            dedupe_key=due_key,
            kind="due_today",
            title=f"Care Reminder: {plant.name}",
            message=f"It's time to check your {plant.name}. Your {activity_label} reminder is due today! ({eff_local.strftime('%b %d at %H:%M %Z')})",
            has_push_sub=has_push,
        )
        if due_notif is not None:
            task.last_notified_at = ref_now
            due_created += 1

        # 2. Overdue alert if missed by > 2 hours or past local calendar day (once per local day)
        is_significantly_overdue = (
            eff_local.date() < now_local.date()
            or (ref_now - eff_due) >= timedelta(hours=2)
        )
        if is_significantly_overdue:
            overdue_key = f"overdue:{task.id}:{now_local.strftime('%Y-%m-%d')}"
            overdue_notif = await _create_deduplicated_notification(
                db,
                user=user,
                profile=profile,
                plant=plant,
                task=task,
                dedupe_key=overdue_key,
                kind="overdue",
                title=f"Overdue Care Alert: {plant.name}",
                message=f"{task.title} is overdue (due {eff_local.strftime('%b %d, %H:%M %Z')}). Complete, snooze, or reschedule.",
                has_push_sub=has_push,
            )
            if overdue_notif is not None:
                task.overdue_notified_at = ref_now
                overdue_created += 1

    await db.commit()
    return NotificationCheckSummary(
        checked_tasks=len(rows),
        notifications_created=due_created,
        overdue_alerts_created=overdue_created,
    )


async def list_user_notifications(
    db: AsyncSession, user_id: int, *, unread_only: bool = False
) -> NotificationListResponse:
    """List in-website notifications belonging strictly to user_id."""
    unread_count = (
        await db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
    ) or 0

    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(desc(Notification.created_at)).limit(40)

    items = list((await db.scalars(stmt)).all())
    return NotificationListResponse(
        unread_count=int(unread_count),
        items=[serialize_notification(i) for i in items],
    )


async def mark_notification_read(
    db: AsyncSession, user_id: int, notification_id: int
) -> NotificationResponse | None:
    """Mark a single user-owned notification as read."""
    item = await db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if item is None:
        return None
    if not item.is_read:
        item.is_read = True
        item.read_at = utc_now()
        await db.commit()
        await db.refresh(item)
    return serialize_notification(item)


async def mark_all_notifications_read(db: AsyncSession, user_id: int) -> int:
    """Mark all unread notifications for user_id as read."""
    now = utc_now()
    result = await db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    return int(result.rowcount or 0)


async def update_notification_preferences(
    db: AsyncSession, user: User, payload: NotificationPreferencesRequest
) -> UserProfile:
    """Persist notification channels and IANA timezone on user's profile."""
    if user.profile is None:
        user.profile = UserProfile(user_id=user.id)

    profile = user.profile
    profile.timezone = payload.timezone
    profile.notify_browser = payload.notify_browser
    profile.notify_push = payload.notify_push
    profile.notify_email = payload.notify_email
    profile.notify_care_reminders = payload.notify_care_reminders
    profile.notify_weather_alerts = payload.notify_weather_alerts

    await db.commit()
    await db.refresh(profile)
    return profile


async def save_push_subscription(
    db: AsyncSession,
    user: User,
    payload: PushSubscriptionRequest,
    user_agent: str | None = None,
) -> PushSubscriptionStatusResponse:
    """Store or update an optional Web Push subscription for user."""
    existing = await db.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint)
    )
    if existing is None:
        sub = PushSubscription(
            user_id=user.id,
            endpoint=payload.endpoint,
            p256dh=payload.p256dh,
            auth=payload.auth,
            user_agent=(user_agent or "")[:255] or None,
        )
        db.add(sub)
    else:
        existing.user_id = user.id
        existing.p256dh = payload.p256dh
        existing.auth = payload.auth
        existing.user_agent = (user_agent or "")[:255] or None

    if user.profile is None:
        user.profile = UserProfile(user_id=user.id)
    user.profile.notify_push = True

    await db.commit()
    return await get_push_subscription_status(db, user.id)


async def remove_push_subscription(
    db: AsyncSession, user: User, endpoint: str | None = None
) -> PushSubscriptionStatusResponse:
    """Delete push subscription(s) belonging to user."""
    stmt = select(PushSubscription).where(PushSubscription.user_id == user.id)
    if endpoint:
        stmt = stmt.where(PushSubscription.endpoint == endpoint)
    subs = list((await db.scalars(stmt)).all())
    for s in subs:
        await db.delete(s)
    if user.profile and (not endpoint or len(subs) > 0):
        remaining = (
            await db.scalar(
                select(func.count(PushSubscription.id)).where(
                    PushSubscription.user_id == user.id
                )
            )
        ) or 0
        if remaining == 0:
            user.profile.notify_push = False
    await db.commit()
    return await get_push_subscription_status(db, user.id)


async def get_push_subscription_status(
    db: AsyncSession, user_id: int
) -> PushSubscriptionStatusResponse:
    settings = get_settings()
    count = (
        await db.scalar(
            select(func.count(PushSubscription.id)).where(
                PushSubscription.user_id == user_id
            )
        )
    ) or 0
    vapid_configured = bool(getattr(settings, "vapid_public_key", ""))
    return PushSubscriptionStatusResponse(
        subscribed=count > 0,
        subscription_count=int(count),
        vapid_configured=vapid_configured,
        message=(
            "Push subscription saved. Web Push delivery activates when VAPID keys are configured; browser and in-app alerts remain active."
            if count > 0 and not vapid_configured
            else "Push notifications configured."
            if count > 0
            else "No browser push subscription registered yet."
        ),
    )
