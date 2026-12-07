"""Pydantic schemas for Rescue Mode, Care Intelligence, Plant Library, Growth, Journal, and Community."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.plant import CareTaskResponse, WeatherSummaryResponse

RescueProblemKey = Literal[
    "overwatering_underwatering",
    "root_rot",
    "yellowing_leaves",
    "brown_leaf_tips",
    "sunburn",
    "nutrient_deficiencies",
    "pest_infestations",
    "fungal_infections",
]
FloweringStatus = Literal["none", "budding", "flowering", "fruiting"]
JournalEntryType = Literal[
    "daily_note",
    "growth_observation",
    "problem_encountered",
    "successful_treatment",
    "experience",
]
CommunityTopic = Literal[
    "question",
    "care_tip",
    "recovery_story",
    "plant_swap",
    "pest_help",
]


# --------------------------------------------------------------------------
# Module 1: Plant Rescue Mode
# --------------------------------------------------------------------------
class RescueFollowUpTemplate(BaseModel):
    task_type: str
    title: str
    days_ahead: int
    recurrence_unit: str
    recurrence_interval: int
    rationale: str


class RescuePlaybookResponse(BaseModel):
    problem_key: RescueProblemKey
    title: str
    summary: str
    possible_causes: list[str]
    immediate_steps: list[str]
    short_term_plan: list[str]
    long_term_prevention: list[str]
    follow_up_schedule: list[RescueFollowUpTemplate]
    uncertainty_disclaimer: str


class RescuePlanCreateRequest(BaseModel):
    plant_id: int
    problem_key: RescueProblemKey
    linked_scan_id: int | None = None
    observations: str | None = Field(default=None, max_length=2000)


class RescuePlanUpdateRequest(BaseModel):
    status: Literal["active", "resolved"] | None = None
    completed_steps: list[int] | None = None
    observations: str | None = Field(default=None, max_length=2000)


class RescuePlanResponse(BaseModel):
    id: int
    plant_id: int
    plant_name: str
    linked_scan_id: int | None = None
    problem_key: str
    playbook: RescuePlaybookResponse
    status: str
    completed_steps: list[int]
    observations: str | None = None
    reminders_created_count: int
    created_at: datetime
    updated_at: datetime


class ConvertRescueRemindersResult(BaseModel):
    plan: RescuePlanResponse
    created_tasks: list[CareTaskResponse]


# --------------------------------------------------------------------------
# Module 2: Personalized Care Intelligence & Plant Library
# --------------------------------------------------------------------------
class PersonalizedCareRecommendationResponse(BaseModel):
    plant_id: int
    plant_name: str
    species: str | None = None
    watering_decision: Literal[
        "check_soil_first",
        "delay_due_to_rain_or_moisture",
        "water_soon",
        "urgent_heat_check",
    ]
    headline: str
    suggested_interval_days: int
    rationale: list[str]
    care_actions: list[str]
    seasonal_guidance: str
    weather: WeatherSummaryResponse
    inputs_considered: dict[str, str]


class PlantLibraryEntryResponse(BaseModel):
    slug: str
    common_name: str
    scientific_name: str
    aliases: list[str] = []
    category: str
    default_environment: str | None = None
    photo_url: str
    description: str
    sunlight_requirements: str
    sunlight_code: str
    watering_needs: str
    recommended_watering_days: int
    soil_requirements: str
    temperature_preferences: str
    fertilizer_recommendations: str
    common_diseases: list[str]
    propagation_methods: list[str]
    pet_safe: bool
    pet_safety_summary: str
    pet_safety_source: str


# --------------------------------------------------------------------------
# Module 3: Growth Tracker & Digital Journal
# --------------------------------------------------------------------------
class GrowthMeasurementCreateRequest(BaseModel):
    measured_at: date
    height_cm: float | None = Field(default=None, ge=0.0, le=1500.0)
    leaf_count: int | None = Field(default=None, ge=0, le=10000)
    flowering_status: FloweringStatus = "none"
    new_growth_observed: bool = False
    health_status: Literal["healthy", "needs_attention", "critical"] = "healthy"
    observation_notes: str | None = Field(default=None, max_length=1500)
    photo_id: int | None = None


class GrowthMeasurementResponse(BaseModel):
    id: int
    plant_id: int
    plant_name: str
    photo_id: int | None = None
    photo_url: str | None = None
    measured_at: date
    height_cm: float | None = None
    leaf_count: int | None = None
    flowering_status: str
    new_growth_observed: bool
    health_status: str
    observation_notes: str | None = None
    created_at: datetime


class JournalEntryCreateRequest(BaseModel):
    plant_id: int | None = None
    entry_date: date
    entry_type: JournalEntryType = "daily_note"
    title: str = Field(..., min_length=2, max_length=160)
    content: str = Field(..., min_length=3, max_length=4000)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str) -> str:
        return " ".join(v.strip().split())


class JournalEntryUpdateRequest(BaseModel):
    entry_type: JournalEntryType | None = None
    title: str | None = Field(default=None, min_length=2, max_length=160)
    content: str | None = Field(default=None, min_length=3, max_length=4000)


class JournalEntryResponse(BaseModel):
    id: int
    plant_id: int | None = None
    plant_name: str | None = None
    entry_date: date
    entry_type: str
    title: str
    content: str
    created_at: datetime
    updated_at: datetime


class GrowthOverviewResponse(BaseModel):
    plant_id: int
    plant_name: str
    measurements: list[GrowthMeasurementResponse]
    before_photo_url: str | None = None
    before_photo_date: str | None = None
    after_photo_url: str | None = None
    after_photo_date: str | None = None
    care_completion_series: list[dict]
    health_observations: list[dict]


# --------------------------------------------------------------------------
# Module 4: Community & Knowledge Centre
# --------------------------------------------------------------------------
class CommunityCommentCreateRequest(BaseModel):
    body: str = Field(..., min_length=2, max_length=2000)


class CommunityCommentResponse(BaseModel):
    id: int
    post_id: int
    author_id: int
    author_name: str
    author_avatar_url: str | None = None
    is_owner: bool
    body: str
    created_at: datetime


class CommunityPostCreateRequest(BaseModel):
    topic: CommunityTopic = "question"
    plant_species: str | None = Field(default=None, max_length=120)
    title: str = Field(..., min_length=3, max_length=180)
    body: str = Field(..., min_length=5, max_length=5000)


class CommunityPostUpdateRequest(BaseModel):
    topic: CommunityTopic | None = None
    plant_species: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, min_length=3, max_length=180)
    body: str | None = Field(default=None, min_length=5, max_length=5000)


class CommunityPostResponse(BaseModel):
    id: int
    author_id: int
    author_name: str
    author_avatar_url: str | None = None
    is_owner: bool
    topic: str
    plant_species: str | None = None
    title: str
    body: str
    image_url: str | None = None
    helpful_count: int
    viewer_has_voted: bool
    comments_count: int
    comments: list[CommunityCommentResponse] = []
    created_at: datetime
    updated_at: datetime


class KnowledgeGuideResponse(BaseModel):
    slug: str
    category: str
    title: str
    summary: str
    key_points: list[str]
    source_note: str
