"""FLORACARE FastAPI Application Entrypoint."""

import logging
import sys
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from urllib.parse import quote

# Ensure repo root and backend/ are on sys.path when imported as backend.app.main:app
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = Path(__file__).resolve().parents[2]
for _path_entry in (str(_ROOT_DIR), str(_BACKEND_DIR)):
    if _path_entry not in sys.path:
        sys.path.insert(0, _path_entry)

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router  # noqa: E402
from app.core.config import PROJECT_ROOT, get_settings  # noqa: E402
from app.core.database import engine, ensure_db_initialized, get_db  # noqa: E402
from app.services.auth_service import resolve_session_user  # noqa: E402
from app.services.scheduler import scheduler_manager  # noqa: E402

FRONTEND_DIR = PROJECT_ROOT / "frontend"

PROTECTED_PAGES = (
    "dashboard.html",
    "profile.html",
    "my-garden.html",
    "plant-profile.html",
    "care-calendar.html",
    "diagnosis-history.html",
    "rescue.html",
    "growth-journal.html",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schema, start scheduler, run missed-task sweep, and dispose cleanly."""
    logger = logging.getLogger("floracare")
    try:
        await ensure_db_initialized()
    except Exception:
        logger.exception("Database initialization during startup deferred until first database request.")
    scheduler_manager.start()
    try:
        await scheduler_manager.run_startup_sweep()
    except Exception:
        logger.exception("Startup reminder sweep deferred.")
    try:
        yield
    finally:
        scheduler_manager.shutdown()
        await engine.dispose()


async def _serve_protected_page(
    page_filename: str,
    request: Request,
    db: AsyncSession,
):
    """Enforce server-side session verification before returning protected HTML pages."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    resolved = await resolve_session_user(db, raw_token)
    if resolved is None:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(
            url=f"/pages/login.html?next={quote(target, safe='/?=&')}",
            status_code=303,
            headers={"Cache-Control": "private, no-store"},
        )

    page_path = FRONTEND_DIR / "pages" / page_filename
    return FileResponse(
        path=page_path,
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=f"{settings.app_name} API",
        description="Backend REST API for the FLORACARE botanical intelligence platform.",
        version="0.3.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Accept"],
        expose_headers=["X-CSRF-Token"],
    )

    logger = logging.getLogger("floracare")

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled application error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Something went wrong. Please try again in a moment."},
        )

    application.include_router(api_router, prefix=settings.api_v1_prefix)

    for page_name in PROTECTED_PAGES:
        route_path = f"/pages/{page_name}"

        async def _protected_endpoint(
            request: Request,
            _page_name: str = page_name,
        ):
            raw_token = request.cookies.get(settings.session_cookie_name)
            if not raw_token:
                target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
                return RedirectResponse(
                    url=f"/pages/login.html?next={quote(target, safe='/?=&')}",
                    status_code=303,
                    headers={"Cache-Control": "private, no-store"},
                )
            db_provider = request.app.dependency_overrides.get(get_db, get_db)
            async with aclosing(db_provider()) as db_gen:
                db = await anext(db_gen)
                return await _serve_protected_page(_page_name, request, db)

        application.add_api_route(
            route_path,
            _protected_endpoint,
            methods=["GET"],
            include_in_schema=False,
        )

    if FRONTEND_DIR.exists():
        application.mount(
            "/",
            StaticFiles(directory=str(FRONTEND_DIR), html=True),
            name="frontend",
        )

    return application


app = create_app()
