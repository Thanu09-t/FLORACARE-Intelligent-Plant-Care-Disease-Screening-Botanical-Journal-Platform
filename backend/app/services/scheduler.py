"""APScheduler lifecycle wrapper executing periodic reminder & overdue sweeps."""

import logging
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.services.notification_service import run_reminder_notification_sweep

logger = logging.getLogger("floracare.scheduler")

try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger
except ImportError:  # pragma: no cover
    AsyncIOScheduler = None
    IntervalTrigger = None


async def _scheduled_reminder_job() -> None:
    """Periodic APScheduler task checking due and overdue care tasks."""
    try:
        async with AsyncSessionLocal() as session:
            summary = await run_reminder_notification_sweep(session)
            if summary.notifications_created or summary.overdue_alerts_created:
                logger.info(
                    "APScheduler sweep: %s due, %s overdue alerts created",
                    summary.notifications_created,
                    summary.overdue_alerts_created,
                )
    except Exception:
        logger.exception("APScheduler reminder sweep encountered an error.")


@dataclass
class SchedulerManager:
    """Manages startup, missed-task recovery sweep, and shutdown for APScheduler."""

    scheduler: object | None = None
    backend_name: str = "apscheduler"

    def start(self) -> None:
        """Start APScheduler with coalescing interval trigger for reminder checks."""
        settings = get_settings()
        if not settings.scheduler_enabled:
            self.backend_name = "disabled"
            return

        if AsyncIOScheduler is None or IntervalTrigger is None:
            self.backend_name = "apscheduler (not installed)"
            return

        if self.scheduler is None:
            self.scheduler = AsyncIOScheduler(timezone=settings.scheduler_timezone)

        if not self.scheduler.running:
            self.scheduler.add_job(
                _scheduled_reminder_job,
                trigger=IntervalTrigger(seconds=60),
                id="floracare_reminder_sweep",
                replace_existing=True,
                coalesce=True,
                misfire_grace_time=3600,
                max_instances=1,
            )
            self.scheduler.start()
            self.backend_name = "apscheduler"

    async def run_startup_sweep(self) -> None:
        """Run an immediate sweep on application startup to recover missed tasks."""
        settings = get_settings()
        if not settings.scheduler_enabled:
            return
        await _scheduled_reminder_job()

    def shutdown(self) -> None:
        """Gracefully stop the scheduler on application exit."""
        if self.scheduler is not None and getattr(self.scheduler, "running", False):
            self.scheduler.shutdown(wait=False)

    def status(self) -> dict[str, object]:
        """Return honest scheduler readiness telemetry."""
        settings = get_settings()
        running = bool(self.scheduler is not None and getattr(self.scheduler, "running", False))
        return {
            "enabled": settings.scheduler_enabled,
            "running": running,
            "backend": self.backend_name,
        }


scheduler_manager = SchedulerManager()
