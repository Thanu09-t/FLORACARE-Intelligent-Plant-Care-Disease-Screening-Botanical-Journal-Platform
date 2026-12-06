"""System health and readiness endpoint."""

from fastapi import APIRouter

from app.core.config import IS_VERCEL, get_settings
from app.core.database import check_database_connection, engine, ensure_db_initialized
from app.schemas.health import DatabaseStatus, HealthResponse, SchedulerStatus
from app.services.scheduler import scheduler_manager

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Verify API, DB, and scheduler")
async def get_health() -> HealthResponse:
    """Return real connectivity status for FastAPI, SQLAlchemy database, and APScheduler."""
    settings = get_settings()
    try:
        await ensure_db_initialized()
        db_connected, dialect = await check_database_connection()
    except Exception:
        db_connected = False
        dialect = engine.dialect.name
    sched = scheduler_manager.status()

    overall_status = "ok" if db_connected else "degraded"
    return HealthResponse(
        status=overall_status,
        service=settings.app_name,
        environment=settings.app_env,
        database=DatabaseStatus(
            dialect=dialect,
            connected=db_connected,
            persistent=not (IS_VERCEL and dialect == "sqlite"),
        ),
        scheduler=SchedulerStatus(
            enabled=bool(sched["enabled"]),
            running=bool(sched["running"]),
            backend=str(sched["backend"]),
        ),
    )
