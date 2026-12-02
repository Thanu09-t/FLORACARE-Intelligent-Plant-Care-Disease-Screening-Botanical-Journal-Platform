"""SQLAlchemy ORM models for Plant Growth Tracker and Digital Journal."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utc_now


class GrowthMeasurement(Base):
    """Quantitative height, leaf count, flowering, and health log for an owned plant."""

    __tablename__ = "growth_measurements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    photo_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("plant_images.id", ondelete="SET NULL"), nullable=True
    )
    measured_at: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    leaf_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flowering_status: Mapped[str] = mapped_column(String(30), nullable=False, default="none")
    new_growth_observed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    health_status: Mapped[str] = mapped_column(String(30), nullable=False, default="healthy")
    observation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class JournalEntry(Base):
    """Chronological gardening journal entry tied to a user and optional plant."""

    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plant_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="SET NULL"), index=True, nullable=True
    )
    entry_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False, default="daily_note")
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
