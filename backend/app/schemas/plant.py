"""Pydantic schemas for My Garden, plant profiles, care reminders, and weather summary."""

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

PlantCategory = Literal[
    "indoor_plant",
    "outdoor_plant",
    "foliage",
    "flowering",
    "succulent",
    "cactus",
    "herb",
    "vegetable",
    "fruit",
    "fern",
    "tree",
    "climbing",
    "other",
]
PlantEnvironment = Literal["indoor", "outdoor"]
PotSize = Literal["small", "medium", "large"]
SunlightCondition = Literal[
    "full_sun",
    "partial_sun",
    "bright_indirect",
    "low_light",
    "partial_shade",
    "shade",
]
WateringStyle = Literal["frequent", "moderate", "occasional", "not_sure"]
HealthStatus = Literal["healthy", "needs_attention", "critical"]

CareTaskType = Literal[
    "watering",
    "fertilizing",
    "pruning",
    "repotting",
    "soil_inspection",
    "pest_inspection",
    "leaf_cleaning",
    "sunlight_check",
    "seasonal_maintenance",
    "custom",
    "misting",
    "inspection",
]

RecurrenceUnit = Literal["none", "daily", "weekly", "monthly", "custom_days"]

PlantConditionType = Literal[
    "soil_still_wet",
    "wilting_dry",
    "pest_spotted",
    "yellowing_leaves",
    "dormant_winter",
    "active_growth",
]


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.strip().split())
    return cleaned or None


def validate_iana_timezone(value: str) -> str:
    cleaned = value.strip() or "UTC"
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
    return cleaned


def validate_due_year(value: datetime) -> datetime:
    if value.year < 2020 or value.year > 2100:
        raise ValueError("Reminder date must be between years 2020 and 2100.")
    return value


def _validate_recurrence_bounds(unit: str, interval: int) -> None:
    if unit == "daily" and not (1 <= interval <= 90):
        raise ValueError("Daily recurrence interval must be between 1 and 90 days.")
    if unit == "weekly" and not (1 <= interval <= 52):
        raise ValueError("Weekly recurrence interval must be between 1 and 52 weeks.")
    if unit == "monthly" and not (1 <= interval <= 24):
        raise ValueError("Monthly recurrence interval must be between 1 and 24 months.")
    if unit == "custom_days" and not (1 <= interval <= 365):
        raise ValueError("Custom recurrence interval must be between 1 and 365 days.")


class PlantCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    species: str | None = Field(default=None, max_length=160)
    category: PlantCategory = "foliage"
    environment: PlantEnvironment = "indoor"
    acquired_date: date | None = None
    location_detail: str | None = Field(default=None, max_length=120)
    sunlight: SunlightCondition = "bright_indirect"
    soil_type: str | None = Field(default=None, max_length=120)
    pot_size: PotSize = "medium"
    last_watered_at: datetime | None = None
    soil_moisture_note: str | None = Field(default=None, max_length=200)
    watering_style: WateringStyle | None = None
    watering_preference: str | None = Field(default=None, max_length=120)
    watering_frequency_days: int | None = Field(default=None, ge=1, le=90)
    health_status: HealthStatus = "healthy"
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Plant name must be at least 2 characters.")
        return cleaned

    @field_validator("species", "location_detail", "soil_type")
    @classmethod
    def _clean_short_fields(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ScheduleEstimateResponse(BaseModel):
    recommended_frequency_days: int
    watering_preference: str
    watering_instructions: str
    soil_check_notice: str
    confidence_basis: str
    suggested_next_watering_at: datetime | None = None
    needs_confirmation: bool = False


class PlantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    species: str | None = Field(default=None, max_length=160)
    category: PlantCategory | None = None
    environment: PlantEnvironment | None = None
    acquired_date: date | None = None
    location_detail: str | None = Field(default=None, max_length=120)
    sunlight: SunlightCondition | None = None
    soil_type: str | None = Field(default=None, max_length=120)
    pot_size: PotSize | None = None
    last_watered_at: datetime | None = None
    soil_moisture_note: str | None = Field(default=None, max_length=200)
    watering_style: WateringStyle | None = None
    watering_preference: str | None = Field(default=None, min_length=2, max_length=120)
    watering_frequency_days: int | None = Field(default=None, ge=1, le=90)
    health_status: HealthStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Plant name must be at least 2 characters.")
        return cleaned

    @field_validator("species", "location_detail", "soil_type")
    @classmethod
    def _clean_short_fields(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PlantImageResponse(BaseModel):
    id: int
    plant_id: int
    url: str
    image_type: str
    is_primary: bool
    caption: str | None = None
    taken_at: date | None = None
    created_at: datetime


class CareTaskCreateRequest(BaseModel):
    task_type: CareTaskType = "watering"
    custom_label: str | None = Field(default=None, max_length=80)
    title: str = Field(..., min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    due_at: datetime
    recurrence_unit: RecurrenceUnit | None = None
    recurrence_interval: int = Field(default=1, ge=1, le=365)
    recurrence_days: int | None = Field(default=None, ge=1, le=365)
    task_timezone: str | None = Field(default=None, max_length=64)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Task title must be at least 2 characters.")
        return cleaned

    @field_validator("custom_label")
    @classmethod
    def _clean_custom(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("due_at")
    @classmethod
    def _check_due_year(cls, value: datetime) -> datetime:
        return validate_due_year(value)

    @field_validator("task_timezone")
    @classmethod
    def _check_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_iana_timezone(value)

    @model_validator(mode="after")
    def _normalize_recurrence(self) -> "CareTaskCreateRequest":
        if self.recurrence_unit is None:
            if self.recurrence_days is not None:
                self.recurrence_unit = "custom_days"
                self.recurrence_interval = self.recurrence_days
            else:
                self.recurrence_unit = "none"
                self.recurrence_interval = 1

        if self.recurrence_unit != "none":
            _validate_recurrence_bounds(self.recurrence_unit, self.recurrence_interval)

        if self.task_type == "custom" and not self.custom_label:
            self.custom_label = self.title[:80]
        return self


class CareTaskUpdateRequest(BaseModel):
    task_type: CareTaskType | None = None
    custom_label: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    due_at: datetime | None = None
    recurrence_unit: RecurrenceUnit | None = None
    recurrence_interval: int | None = Field(default=None, ge=1, le=365)
    task_timezone: str | None = Field(default=None, max_length=64)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Task title must be at least 2 characters.")
        return cleaned

    @field_validator("custom_label")
    @classmethod
    def _clean_custom(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("due_at")
    @classmethod
    def _check_due_year(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return validate_due_year(value)

    @field_validator("task_timezone")
    @classmethod
    def _check_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_iana_timezone(value)

    @model_validator(mode="after")
    def _validate_partial_recurrence(self) -> "CareTaskUpdateRequest":
        if self.recurrence_unit and self.recurrence_unit != "none":
            interval = self.recurrence_interval or 1
            _validate_recurrence_bounds(self.recurrence_unit, interval)
        return self


class CareTaskSnoozeRequest(BaseModel):
    minutes: int | None = Field(default=None, ge=15, le=43200)
    days: int | None = Field(default=None, ge=1, le=90)
    snooze_until: datetime | None = None


class CareTaskRescheduleRequest(BaseModel):
    due_at: datetime
    task_timezone: str | None = Field(default=None, max_length=64)
    condition_note: str | None = Field(default=None, max_length=240)

    @field_validator("due_at")
    @classmethod
    def _check_due_year(cls, value: datetime) -> datetime:
        return validate_due_year(value)

    @field_validator("task_timezone")
    @classmethod
    def _check_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_iana_timezone(value)


class CareTaskResponse(BaseModel):
    id: int
    plant_id: int
    plant_name: str
    task_type: str
    custom_label: str | None = None
    title: str
    notes: str | None = None
    due_at: datetime
    snoozed_until: datetime | None = None
    effective_due_at: datetime
    recurrence_unit: str
    recurrence_interval: int
    recurrence_days: int | None = None
    task_timezone: str
    local_due_date: str
    local_due_time: str
    bucket: Literal["overdue", "today", "upcoming", "completed"]
    is_overdue: bool
    is_adaptive: bool
    condition_note: str | None = None
    completed_at: datetime | None = None
    created_at: datetime


class SuggestedScheduleItem(BaseModel):
    task_type: CareTaskType
    title: str
    recurrence_unit: RecurrenceUnit
    recurrence_interval: int
    recommended_first_due_at: datetime
    rationale: str


class ScheduleOverrideItem(BaseModel):
    task_type: CareTaskType
    recurrence_unit: RecurrenceUnit | None = None
    recurrence_interval: int | None = Field(default=None, ge=1, le=365)
    first_due_at: datetime | None = None


class ApplySuggestedSchedulesRequest(BaseModel):
    task_types: list[CareTaskType] | None = None
    task_timezone: str | None = Field(default=None, max_length=64)
    overrides: list[ScheduleOverrideItem] | None = None

    @field_validator("task_timezone")
    @classmethod
    def _check_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_iana_timezone(value)


class PlantConditionAdaptRequest(BaseModel):
    condition: PlantConditionType
    notes: str | None = Field(default=None, max_length=400)


class ConditionAdaptationResult(BaseModel):
    plant_id: int
    condition: str
    summary: str
    updated_tasks: list[CareTaskResponse]
    created_tasks: list[CareTaskResponse]


class HealthReportCreateRequest(BaseModel):
    status: HealthStatus
    summary: str = Field(..., min_length=3, max_length=240)
    details: str | None = Field(default=None, max_length=1500)


class HealthReportResponse(BaseModel):
    id: int
    plant_id: int
    plant_name: str
    status: str
    summary: str
    details: str | None = None
    source: str
    confidence: float | None = None
    created_at: datetime


class PlantSummaryResponse(BaseModel):
    id: int
    name: str
    species: str | None = None
    category: str
    environment: str
    acquired_date: date | None = None
    location_detail: str | None = None
    sunlight: str
    soil_type: str | None = None
    pot_size: str = "medium"
    last_watered_at: datetime | None = None
    soil_moisture_note: str | None = None
    watering_preference: str
    watering_frequency_days: int
    health_status: str
    notes: str | None = None
    primary_image_url: str | None = None
    next_due_task: CareTaskResponse | None = None
    next_watering_task: CareTaskResponse | None = None
    suggested_next_watering_at: datetime | None = None
    upcoming_tasks_count: int = 0
    upcoming_activities: list[CareTaskResponse] = []
    latest_diagnosis: str | None = None
    latest_diagnosis_status: str | None = None
    soil_check_notice: str = (
        "Estimated schedule — check the top 3–5 cm of soil before watering when soil moisture is unknown."
    )
    needs_watering: bool
    created_at: datetime
    updated_at: datetime


class PlantDetailResponse(PlantSummaryResponse):
    images: list[PlantImageResponse]
    upcoming_reminders: list[CareTaskResponse]
    previous_activities: list[CareTaskResponse]
    diagnosis_history: list[HealthReportResponse]


class WeatherForecastDay(BaseModel):
    date: str
    temp_min_c: float
    temp_max_c: float
    rain_probability_pct: int
    precipitation_mm: float
    condition: str


class WeatherSummaryResponse(BaseModel):
    status: Literal["live", "location_unset", "unavailable"]
    location: str | None = None
    temperature_c: float | None = None
    humidity_pct: int | None = None
    rain_probability_pct: int | None = None
    precipitation_mm: float | None = None
    condition: str | None = None
    advice: str
    recommendations: list[str] = []
    forecast_days: list[WeatherForecastDay] = []
