"""SQLAlchemy ORM models for persisted AI Plant Doctor scans and follow-up logs."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now


class DiagnosisScan(Base):
    """Persisted AI Plant Doctor analysis record strictly owned by an authenticated user."""

    __tablename__ = "diagnosis_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plant_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="SET NULL"), index=True, nullable=True
    )
    image_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    outcome_status: Mapped[str] = mapped_column(String(32), nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    identified_plant: Mapped[str | None] = mapped_column(String(160), nullable=True)
    predicted_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    most_likely_problem: Mapped[str] = mapped_column(String(180), nullable=False)
    disease_category: Mapped[str] = mapped_column(String(50), nullable=False)
    calibrated_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_json: Mapped[str] = mapped_column(Text, nullable=False)
    alternatives_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    report_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    observation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, default=utc_now
    )

    follow_ups: Mapped[list["DiagnosisFollowUp"]] = relationship(
        back_populates="scan",
        cascade="all, delete-orphan",
        order_by="DiagnosisFollowUp.created_at",
        lazy="selectin",
    )


class DiagnosisFollowUp(Base):
    """Chronological follow-up observations and photographs attached to a diagnosis scan."""

    __tablename__ = "diagnosis_follow_ups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("diagnosis_scans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plant_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="SET NULL"), index=True, nullable=True
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    image_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    symptom_status: Mapped[str] = mapped_column(String(30), nullable=False, default="stable")
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, default=utc_now
    )

    scan: Mapped["DiagnosisScan"] = relationship(back_populates="follow_ups")
