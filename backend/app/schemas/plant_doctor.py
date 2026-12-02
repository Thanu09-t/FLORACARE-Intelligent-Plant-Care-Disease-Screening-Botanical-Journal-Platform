"""Pydantic schemas for AI Plant Doctor readiness, quality, diagnosis history, and follow-ups."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OutcomeStatus = Literal[
    "diagnosed",
    "uncertain",
    "unsuitable_image",
    "model_not_trained",
]
SymptomTrend = Literal["improving", "stable", "worsening"]


class ImageQualitySummary(BaseModel):
    is_suitable: bool
    width: int
    height: int
    blur_score: float
    mean_brightness: float
    contrast_std: float
    foliage_ratio: float
    issues: list[str]
    feedback: list[str]


class AlternativeDiagnosis(BaseModel):
    raw_label: str
    plant: str | None = None
    problem: str
    category: str
    confidence: float


class DiagnosisFollowUpResponse(BaseModel):
    id: int
    scan_id: int
    plant_id: int | None = None
    image_url: str | None = None
    symptom_status: str
    notes: str
    created_at: datetime


class DiagnosisObservationRequest(BaseModel):
    observation_notes: str | None = Field(default=None, max_length=2000)


class PlantDoctorStatusResponse(BaseModel):
    model_loaded: bool
    model_version: str
    backbone: str
    num_classes: int
    classes: list[str]
    confidence_threshold: float
    temperature: float
    evaluation_metrics: dict | None = None


class DiagnosisScanResponse(BaseModel):
    id: int
    plant_id: int | None = None
    plant_name: str | None = None
    image_url: str
    outcome_status: OutcomeStatus
    model_version: str
    identified_plant: str | None = None
    predicted_label: str | None = None
    most_likely_problem: str
    disease_category: str
    calibrated_confidence: float | None = None
    quality: ImageQualitySummary
    alternatives: list[AlternativeDiagnosis]
    uncertainty_reasons: list[str]
    symptoms: list[str]
    possible_causes: list[str]
    recommended_solutions: list[str]
    preventive_measures: list[str]
    when_to_seek_expert: str
    plain_summary: str
    observation_notes: str | None = None
    follow_ups: list[DiagnosisFollowUpResponse] = []
    created_at: datetime
