"""Pydantic schemas for user profile, dashboard summary, and notification settings."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.plant import (
    CareTaskResponse,
    HealthReportResponse,
    PlantSummaryResponse,
    WeatherSummaryResponse,
    validate_iana_timezone,
)
from app.schemas.plant_doctor import DiagnosisScanResponse

GardeningExperience = Literal["beginner", "intermediate", "advanced", "horticulturist"]
PreferredLanguage = Literal["en", "es", "fr", "de", "hi"]


class UserProfileData(BaseModel):
    avatar_url: str | None = None
    location: str | None = None
    gardening_experience: GardeningExperience = "beginner"
    preferred_language: PreferredLanguage = "en"
    timezone: str = "UTC"
    notify_browser: bool = True
    notify_push: bool = False
    notify_email: bool = False
    notify_care_reminders: bool = True
    notify_weather_alerts: bool = True
    updated_at: datetime


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    is_active: bool
    terms_accepted: bool
    created_at: datetime
    profile: UserProfileData


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    location: str | None = Field(default=None, max_length=120)
    gardening_experience: GardeningExperience = "beginner"
    preferred_language: PreferredLanguage = "en"
    timezone: str = Field(default="UTC", max_length=64)
    notify_browser: bool = True
    notify_push: bool = False
    notify_email: bool = False
    notify_care_reminders: bool = True
    notify_weather_alerts: bool = True

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        return validate_iana_timezone(value)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("location")
    @classmethod
    def _clean_location(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None


class DashboardStats(BaseModel):
    total_plants: int
    healthy_plants: int
    attention_plants: int
    plants_needing_watering: int
    overdue_tasks_count: int = 0
    weekly_care_completion_pct: int
    weekly_tasks_total: int
    weekly_tasks_completed: int


class DashboardOverviewResponse(BaseModel):
    user: UserResponse
    profile_completion_pct: int
    stats: DashboardStats
    upcoming_activities: list[CareTaskResponse]
    overdue_reminders: list[CareTaskResponse] = []
    recent_completed_tasks: list[CareTaskResponse]
    recent_plants: list[PlantSummaryResponse] = []
    recent_diagnoses: list[DiagnosisScanResponse] = []
    recent_health_reports: list[HealthReportResponse]
    weather: WeatherSummaryResponse
