"""SQLAlchemy ORM model for guided Plant Rescue Mode recovery plans."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utc_now


class RescuePlan(Base):
    """Persisted recovery plan tracking progress, notes, and scheduled follow-ups."""

    __tablename__ = "rescue_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    linked_scan_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("diagnosis_scans.id", ondelete="SET NULL"), nullable=True
    )
    problem_key: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    completed_steps_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminders_created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
