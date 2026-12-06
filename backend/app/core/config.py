"""Application configuration loaded via Pydantic Settings."""

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
IS_VERCEL = (
    os.environ.get("VERCEL", "").strip().lower() in {"1", "true"}
    or bool(os.environ.get("VERCEL_ENV"))
    or bool(os.environ.get("VERCEL_REGION"))
)
DEFAULT_WRITABLE_DIR = (
    Path("/tmp/floracare_data") if IS_VERCEL else (PROJECT_ROOT / "backend" / "data")
)
DEFAULT_SQLITE_PATH = (DEFAULT_WRITABLE_DIR / "floracare.db").as_posix()


class Settings(BaseSettings):
    """Typed environment settings supporting SQLite locally and PostgreSQL in production."""

    app_name: str = "FLORACARE"
    app_env: str = "production" if IS_VERCEL else "development"
    app_debug: bool = not IS_VERCEL
    api_v1_prefix: str = "/api/v1"

    # Security & Cookies
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    session_cookie_name: str = "floracare_session"
    csrf_cookie_name: str = "floracare_csrf"
    cookie_secure: bool = IS_VERCEL
    session_expire_hours: int = 24
    remember_me_days: int = 30
    reset_token_expire_minutes: int = 15
    max_avatar_bytes: int = 5 * 1024 * 1024
    max_plant_image_bytes: int = 8 * 1024 * 1024
    max_diagnosis_image_bytes: int = 10 * 1024 * 1024

    database_url: str = f"sqlite+aiosqlite:///{DEFAULT_SQLITE_PATH}"
    cors_origins: str = (
        "http://127.0.0.1:8000,http://localhost:8000,http://[::1]:8000,"
        "http://127.0.0.1:5500,http://localhost:5500,"
        "http://127.0.0.1:5501,http://localhost:5501,"
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:4173,http://localhost:4173,"
        "http://127.0.0.1:3000,http://localhost:3000"
    )

    weather_api_provider: str = "open-meteo"
    weather_api_key: str = ""

    ai_model_path: str = "ai/models/checkpoints/plant_disease_model.pt"
    ai_class_map_path: str = "ai/models/checkpoints/class_indices.json"

    scheduler_enabled: bool = not IS_VERCEL
    scheduler_timezone: str = "UTC"

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if IS_VERCEL and self.database_url.startswith("sqlite"):
            for env_name in (
                "DATABASE_URL",
                "POSTGRES_URL",
                "POSTGRES_PRISMA_URL",
                "POSTGRES_URL_NON_POOLING",
                "STORAGE_DATABASE_URL",
                "STORAGE_POSTGRES_URL",
                "NEON_DATABASE_URL",
                "NEON_POSTGRES_URL",
                "DATABASE_URL_UNPOOLED",
            ):
                candidate = os.environ.get(env_name, "").strip().strip("'\"")
                if candidate:
                    self.database_url = candidate
                    break
        if self.app_env.lower() == "production" and not self.secret_key.strip():
            raise ValueError("SECRET_KEY must be explicitly set in production.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins and include dynamic Vercel hosts if present."""
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        for env_key in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
            host = os.environ.get(env_key, "").strip().removeprefix("https://").removeprefix("http://")
            if host:
                candidate = f"https://{host}"
                if candidate not in origins:
                    origins.append(candidate)
        return origins

    @property
    def avatar_upload_dir(self) -> Path:
        """Directory storing sanitized user avatar uploads."""
        path = DEFAULT_WRITABLE_DIR / "uploads" / "avatars"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def plant_upload_dir(self) -> Path:
        """Directory storing sanitized private plant photographs."""
        path = DEFAULT_WRITABLE_DIR / "uploads" / "plants"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def diagnosis_upload_dir(self) -> Path:
        """Directory storing sanitized private AI Plant Doctor scan images."""
        path = DEFAULT_WRITABLE_DIR / "uploads" / "diagnoses"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def community_upload_dir(self) -> Path:
        """Directory storing sanitized community post images."""
        path = DEFAULT_WRITABLE_DIR / "uploads" / "community"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def dev_mail_outbox_path(self) -> Path:
        """Local development outbox log for password reset verification."""
        path = DEFAULT_WRITABLE_DIR / "dev_mail_outbox.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
