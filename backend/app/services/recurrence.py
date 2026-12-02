"""Timezone-aware due-date classification and recurrence math."""

import calendar
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.security import ensure_utc, utc_now


def get_zone(tz_name: str | None) -> ZoneInfo:
    """Resolve an IANA timezone safely, falling back to UTC."""
    try:
        return ZoneInfo((tz_name or "UTC").strip() or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def effective_due_utc(due_at: datetime, snoozed_until: datetime | None) -> datetime:
    """Return the active trigger timestamp considering any active snooze."""
    due_utc = ensure_utc(due_at)
    if snoozed_until is None:
        return due_utc
    snooze_utc = ensure_utc(snoozed_until)
    return snooze_utc if snooze_utc > due_utc else due_utc


def classify_task_state(
    *,
    due_at: datetime,
    snoozed_until: datetime | None,
    completed_at: datetime | None,
    task_timezone: str,
    now_utc: datetime | None = None,
) -> tuple[str, bool, str, str, datetime]:
    """Classify a task into overdue | today | upcoming | completed in its local timezone.

    Returns (bucket, is_overdue, local_due_date, local_due_time, effective_due).
    """
    tz = get_zone(task_timezone)
    eff_utc = effective_due_utc(due_at, snoozed_until)
    eff_local = eff_utc.astimezone(tz)
    local_date_str = eff_local.strftime("%Y-%m-%d")
    local_time_str = eff_local.strftime("%H:%M")

    if completed_at is not None:
        return "completed", False, local_date_str, local_time_str, eff_utc

    ref_utc = ensure_utc(now_utc) if now_utc else utc_now()
    ref_local = ref_utc.astimezone(tz)

    if eff_utc < ref_utc:
        return "overdue", True, local_date_str, local_time_str, eff_utc
    if eff_local.date() == ref_local.date():
        return "today", False, local_date_str, local_time_str, eff_utc
    return "upcoming", False, local_date_str, local_time_str, eff_utc


def calculate_next_due_at(
    *,
    due_at: datetime,
    recurrence_unit: str,
    recurrence_interval: int,
    task_timezone: str,
    completed_at: datetime | None = None,
) -> datetime | None:
    """Compute the next UTC due timestamp from completion time while preserving local wall time."""
    if not recurrence_unit or recurrence_unit == "none":
        return None

    interval = max(1, int(recurrence_interval or 1))
    tz = get_zone(task_timezone)
    due_local = ensure_utc(due_at).astimezone(tz)
    anchor_local = ensure_utc(completed_at or utc_now()).astimezone(tz)

    base_date = anchor_local.date()
    preferred_time = due_local.timetz().replace(tzinfo=None)

    if recurrence_unit in ("daily", "custom_days"):
        next_date = base_date + timedelta(days=interval)
    elif recurrence_unit == "weekly":
        next_date = base_date + timedelta(weeks=interval)
    elif recurrence_unit == "monthly":
        total_months = (base_date.month - 1) + interval
        target_year = base_date.year + (total_months // 12)
        target_month = (total_months % 12) + 1
        max_day = calendar.monthrange(target_year, target_month)[1]
        next_date = base_date.replace(
            year=target_year,
            month=target_month,
            day=min(base_date.day, max_day),
        )
    else:
        return None

    next_local = datetime.combine(next_date, preferred_time, tzinfo=tz)
    return next_local.astimezone(timezone.utc)


def compute_legacy_recurrence_days(unit: str, interval: int) -> int | None:
    """Keep integer recurrence_days populated for compatibility and adaptive interval scaling."""
    if unit == "none":
        return None
    val = max(1, int(interval or 1))
    if unit in ("daily", "custom_days"):
        return val
    if unit == "weekly":
        return val * 7
    if unit == "monthly":
        return val * 30
    return None
