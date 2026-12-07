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


_SUNLIGHT_LABELS = {
    "full_sun": "full sun (6+ hrs direct light)",
    "partial_sun": "partial sunlight (3–5 hrs sun)",
    "bright_indirect": "bright indirect light",
    "partial_shade": "filtered or partial shade",
    "low_light": "low to medium indoor light",
    "shade": "cool / full shade",
}


def _plant_breed_label(plant: Plant) -> str:
    if plant.species and plant.species.strip():
        return f" ({plant.species.strip()})"
    return f" ({plant.category.capitalize()})"


def _build_essential_task_copy(task: CareTask, plant: Plant, eff_local) -> tuple[str, str]:
    breed_str = _plant_breed_label(plant)
    loc_str = f" at {plant.location_detail}" if plant.location_detail else ""
    time_str = eff_local.strftime("%b %d at %H:%M %Z")
    t_type = (task.task_type or "").lower()
    note_hint = (task.notes or "").strip()

    if t_type == "watering":
        guidance = note_hint or plant.watering_preference or "Check top 3–5 cm of soil before watering."
        title = f"Water Need: {plant.name}"
        message = (
            f"It's time to check your {plant.name}{breed_str}. "
            f"Your watering reminder is due today (every {plant.watering_frequency_days}d{loc_str}). "
            f"{guidance} ({time_str})"
        )
        return title, message

    if t_type == "sunlight_check":
        sun_desc = _SUNLIGHT_LABELS.get(plant.sunlight, (plant.sunlight or "indirect light").replace("_", " "))
        guidance = note_hint or f"Confirm {sun_desc} exposure and rotate pot for balanced foliage growth."
        title = f"Sunlight Need: {plant.name}"
        message = (
            f"It's time to check your {plant.name}{breed_str}. "
            f"Your sunlight reminder is due today ({plant.environment}{loc_str} · {sun_desc}). "
            f"{guidance} ({time_str})"
        )
        return title, message

    activity_titles = {
        "fertilizing": ("Fertilizing Need", "fertilizing", "Feed lightly after checking moist soil; avoid over-fertilizing stressed roots."),
        "pruning": ("Pruning Need", "pruning", "Trim yellowed or dead tips using clean wiped shears."),
        "repotting": ("Repotting Check", "repotting", "Inspect drainage holes and check whether roots are circling tightly."),
        "leaf_cleaning": ("Leaf Cleaning Need", "leaf cleaning", "Gently wipe leaf dust with a damp cloth so foliage absorbs light cleanly."),
        "pest_inspection": ("Pest Check Alert", "pest inspection", "Inspect leaf undersides and stems for spider mites, aphids, or webbing."),
        "soil_inspection": ("Soil Health Check", "soil inspection", "Test moisture 3–5 cm deep and confirm potting mix drains freely."),
        "misting": ("Humidity Care", "misting / humidity care", "Check ambient dryness around moisture-loving leaves."),
        "seasonal_maintenance": ("Seasonal Care Review", "seasonal maintenance", "Adjust watering and window distance for seasonal light and warmth."),
        "inspection": ("Leaf Health Check", "plant inspection", "Inspect leaves and soil surface for changes."),
    }
    prefix, label, default_hint = activity_titles.get(
        t_type,
        ("Plant Care Reminder", (task.custom_label or t_type or "plant care").replace("_", " "), "Check your plant's condition and follow care notes."),
    )
    guidance = note_hint or default_hint
    title = f"{prefix}: {plant.name}"
    message = (
        f"It's time to check your {plant.name}{breed_str}. "
        f"Your {label} reminder is due today{loc_str}! {guidance} ({time_str})"
    )
    return title, message


async def _create_deduplicated_notification(
    db: AsyncSession,
    *,
    user: User,
    profile: UserProfile,
    plant: Plant,
    task: CareTask | None,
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
        care_task_id=task.id if task else None,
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
    plant_stmt = (
        select(Plant, User, UserProfile)
        .join(User, Plant.user_id == User.id)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(User.is_active.is_(True))
    )
    if user_id_filter is not None:
        plant_stmt = plant_stmt.where(Plant.user_id == user_id_filter)
    plant_rows = (await db.execute(plant_stmt)).all()

    if not rows and not plant_rows:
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
    active_watering_due_plant_ids: set[int] = set()

    for task, plant, user, profile in rows:
        if profile is None:
            profile = UserProfile(user_id=user.id)

        if not profile.notify_care_reminders:
            continue

        eff_due = effective_due_utc(task.due_at, task.snoozed_until)
        if eff_due > ref_now:
            continue

        if (task.task_type or "").lower() == "watering":
            active_watering_due_plant_ids.add(plant.id)

        tz = get_zone(task.task_timezone or profile.timezone)
        eff_local = eff_due.astimezone(tz)
        now_local = ref_now.astimezone(tz)
        has_push = user.id in push_user_ids

        # 1. Due reminder notification (deduplicated per exact scheduled trigger timestamp)
        due_title, due_message = _build_essential_task_copy(task, plant, eff_local)
        due_key = f"due:{task.id}:{eff_due.strftime('%Y%m%d%H%M')}"
        due_notif = await _create_deduplicated_notification(
            db,
            user=user,
            profile=profile,
            plant=plant,
            task=task,
            dedupe_key=due_key,
            kind="due_today",
            title=due_title,
            message=due_message,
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
            breed_str = _plant_breed_label(plant)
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
                message=f"{task.title} for {plant.name}{breed_str} is overdue (due {eff_local.strftime('%b %d, %H:%M %Z')}). Check topsoil/foliage and complete, snooze, or reschedule.",
                has_push_sub=has_push,
            )
            if overdue_notif is not None:
                task.overdue_notified_at = ref_now
                overdue_created += 1

    # 3. Proactive breed-watering fallback & weather-aware sunlight/hydration alerts
    if plant_rows:
        from app.services.weather_service import get_weather_summary

        weather_by_loc: dict[str, object] = {}
        for plant, user, profile in plant_rows:
            if profile is None:
                profile = UserProfile(user_id=user.id)
            if not profile.notify_care_reminders and not profile.notify_weather_alerts:
                continue

            tz = get_zone(profile.timezone or "UTC")
            now_local = ref_now.astimezone(tz)
            day_key = now_local.strftime("%Y-%m-%d")
            has_push = user.id in push_user_ids
            breed_str = _plant_breed_label(plant)

            # Fallback breed watering alert if last_watered_at elapsed beyond breed cadence without an active due watering task
            if (
                profile.notify_care_reminders
                and plant.last_watered_at is not None
                and plant.id not in active_watering_due_plant_ids
            ):
                next_est = ensure_utc(plant.last_watered_at) + timedelta(days=max(1, plant.watering_frequency_days))
                if next_est <= ref_now:
                    fb_notif = await _create_deduplicated_notification(
                        db,
                        user=user,
                        profile=profile,
                        plant=plant,
                        task=None,
                        dedupe_key=f"breed-water:{plant.id}:{day_key}",
                        kind="due_today",
                        title=f"Watering Need: {plant.name}",
                        message=(
                            f"It's time to check your {plant.name}{breed_str}. "
                            f"Your {plant.watering_frequency_days}-day watering cadence since last watered is due today—feel the top 3–5 cm of soil before watering."
                        ),
                        has_push_sub=has_push,
                    )
                    if fb_notif is not None:
                        due_created += 1

            # Weather-driven sunlight / hydration / cold alerts when location is set
            loc_clean = (profile.location or "").strip()
            if profile.notify_weather_alerts and loc_clean:
                loc_cache_key = loc_clean.lower()
                if loc_cache_key not in weather_by_loc:
                    try:
                        weather_by_loc[loc_cache_key] = await get_weather_summary(loc_clean)
                    except Exception:
                        weather_by_loc[loc_cache_key] = None
                weather = weather_by_loc.get(loc_cache_key)
                if weather is not None and getattr(weather, "status", None) == "live":
                    temp_c = weather.temperature_c
                    humidity = weather.humidity_pct
                    rain_prob = weather.rain_probability_pct or 0
                    precip = weather.precipitation_mm or 0.0
                    species_txt = f"{plant.name} {plant.species or ''}".lower()

                    if temp_c is not None and temp_c >= 31.0 and (
                        plant.environment == "outdoor" or plant.sunlight == "full_sun"
                    ):
                        w_notif = await _create_deduplicated_notification(
                            db,
                            user=user,
                            profile=profile,
                            plant=plant,
                            task=None,
                            dedupe_key=f"weather-heat:{plant.id}:{day_key}",
                            kind="adaptive",
                            title=f"Sunlight & Heat Alert: {plant.name}",
                            message=(
                                f"High heat ({temp_c}°C) in {weather.location} — shield {plant.name}{breed_str} from intense midday sun and check soil moisture earlier."
                            ),
                            has_push_sub=has_push,
                        )
                        if w_notif is not None:
                            due_created += 1
                    elif plant.environment == "outdoor" and (rain_prob >= 65 or precip >= 2.0):
                        w_notif = await _create_deduplicated_notification(
                            db,
                            user=user,
                            profile=profile,
                            plant=plant,
                            task=None,
                            dedupe_key=f"weather-rain:{plant.id}:{day_key}",
                            kind="adaptive",
                            title=f"Rain & Drainage Alert: {plant.name}",
                            message=(
                                f"Rain expected ({rain_prob}% chance) in {weather.location} — hold outdoor watering for {plant.name}{breed_str} and keep pot drainage clear."
                            ),
                            has_push_sub=has_push,
                        )
                        if w_notif is not None:
                            due_created += 1
                    elif plant.environment == "outdoor" and temp_c is not None and temp_c <= 5.0:
                        w_notif = await _create_deduplicated_notification(
                            db,
                            user=user,
                            profile=profile,
                            plant=plant,
                            task=None,
                            dedupe_key=f"weather-cold:{plant.id}:{day_key}",
                            kind="adaptive",
                            title=f"Cold Protection Alert: {plant.name}",
                            message=(
                                f"Low temperature ({temp_c}°C) in {weather.location} — protect outdoor {plant.name}{breed_str} from cold drafts and reduce watering."
                            ),
                            has_push_sub=has_push,
                        )
                        if w_notif is not None:
                            due_created += 1
                    elif humidity is not None and humidity <= 38 and (
                        plant.category == "fern"
                        or any(k in species_txt for k in ("fern", "calathea", "maranta", "orchid", "peace lily"))
                    ):
                        w_notif = await _create_deduplicated_notification(
                            db,
                            user=user,
                            profile=profile,
                            plant=plant,
                            task=None,
                            dedupe_key=f"weather-dry:{plant.id}:{day_key}",
                            kind="adaptive",
                            title=f"Humidity & Essential Care: {plant.name}",
                            message=(
                                f"Dry air ({humidity}% humidity) in {weather.location} — check leaf tips on {plant.name}{breed_str} and maintain nearby humidity."
                            ),
                            has_push_sub=has_push,
                        )
                        if w_notif is not None:
                            due_created += 1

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
