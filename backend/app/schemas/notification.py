"""Pydantic schemas for in-website, browser, email, and push notifications."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

NotificationKind = Literal["due_today", "overdue", "upcoming", "adaptive", "system"]


class NotificationResponse(BaseModel):
    id: int
    plant_id: int | None = None
    care_task_id: int | None = None
    kind: str
    title: str
    message: str
    channels: list[str]
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    unread_count: int
    items: list[NotificationResponse]


class NotificationCheckSummary(BaseModel):
    checked_tasks: int
    notifications_created: int
    overdue_alerts_created: int


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(..., min_length=10, max_length=512)
    p256dh: str | None = Field(default=None, max_length=255)
    auth: str | None = Field(default=None, max_length=255)


class PushSubscriptionStatusResponse(BaseModel):
    subscribed: bool
    subscription_count: int
    vapid_configured: bool
    message: str


class NotificationPreferencesRequest(BaseModel):
    timezone: str = Field(default="UTC", max_length=64)
    notify_browser: bool = True
    notify_push: bool = False
    notify_email: bool = False
    notify_care_reminders: bool = True
    notify_weather_alerts: bool = True

    @field_validator("timezone")
    @classmethod
    def _validate_tz(cls, value: str) -> str:
        cleaned = value.strip() or "UTC"
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unsupported IANA timezone: {cleaned}") from exc
        return cleaned
