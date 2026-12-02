"""SQLAlchemy ORM models for user-owned plants, images, care tasks, and health reports."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now


class Plant(Base):
    """A botanical specimen belonging strictly to a single authenticated user."""

    __tablename__ = "plants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    species: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="foliage")
    environment: Mapped[str] = mapped_column(String(20), nullable=False, default="indoor")
    acquired_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    location_detail: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sunlight: Mapped[str] = mapped_column(String(40), nullable=False, default="bright_indirect")
    soil_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pot_size: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    last_watered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    soil_moisture_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    watering_preference: Mapped[str] = mapped_column(String(120), nullable=False, default="moderate")
    watering_frequency_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    health_status: Mapped[str] = mapped_column(String(30), nullable=False, default="healthy")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    images: Mapped[list["PlantImage"]] = relationship(
        back_populates="plant",
        cascade="all, delete-orphan",
        order_by="desc(PlantImage.is_primary), desc(PlantImage.created_at)",
        lazy="selectin",
    )
    care_tasks: Mapped[list["CareTask"]] = relationship(
        back_populates="plant",
        cascade="all, delete-orphan",
        order_by="CareTask.due_at",
    )
    health_reports: Mapped[list["PlantHealthReport"]] = relationship(
        back_populates="plant",
        cascade="all, delete-orphan",
        order_by="desc(PlantHealthReport.created_at)",
    )


class PlantImage(Base):
    """Profile and growth photographs associated with a user's plant."""

    __tablename__ = "plant_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    image_type: Mapped[str] = mapped_column(String(20), nullable=False, default="growth")
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    caption: Mapped[str | None] = mapped_column(String(240), nullable=True)
    taken_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    plant: Mapped["Plant"] = relationship(back_populates="images")


class CareTask(Base):
    """Scheduled or completed care activity with timezone-aware recurrence rules."""

    __tablename__ = "care_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    task_type: Mapped[str] = mapped_column(String(40), nullable=False, default="watering")
    custom_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recurrence_unit: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    recurrence_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    recurrence_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    task_timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    is_adaptive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    condition_note: Mapped[str | None] = mapped_column(String(240), nullable=True)
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    overdue_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    plant: Mapped["Plant"] = relationship(back_populates="care_tasks")


class PlantHealthReport(Base):
    """Recorded plant health assessments and future AI Plant Doctor reports."""

    __tablename__ = "plant_health_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="healthy")
    summary: Mapped[str] = mapped_column(String(240), nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="manual_note")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    plant: Mapped["Plant"] = relationship(back_populates="health_reports")
