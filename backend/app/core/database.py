"""SQLAlchemy 2.0 async engine, session factory, and schema initialization.

Designed for seamless portability between local SQLite (aiosqlite)
and managed PostgreSQL (asyncpg).
"""

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from weakref import WeakKeyDictionary

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import IS_VERCEL, get_settings

settings = get_settings()


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy ORM models."""


def normalize_async_database_url(raw_url: str) -> tuple[str, dict]:
    """Normalize PostgreSQL URLs (Neon/Supabase/Vercel Postgres) for asyncpg compatibility."""
    url = raw_url.strip().strip("'\"")
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    connect_args: dict = {}
    if url.startswith("sqlite"):
        return url, {"timeout": 15}

    parsed = urlparse(url)
    filtered_query: list[tuple[str, str]] = []
    disable_stmt_cache = IS_VERCEL or "-pooler" in (parsed.hostname or "") or "pooler." in (parsed.hostname or "")
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        lowered = key.lower()
        val_lower = value.lower()
        if lowered == "sslmode":
            if val_lower in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
            elif val_lower in {"prefer", "allow"}:
                connect_args["ssl"] = val_lower
            elif val_lower == "no-verify":
                connect_args["ssl"] = "require"
            elif val_lower == "disable":
                connect_args["ssl"] = False
        elif lowered in {
            "channel_binding",
            "pgbouncer",
            "supa",
            "connect_timeout",
            "sslrootcert",
            "sslcert",
            "sslkey",
            "sslcrl",
        }:
            # asyncpg does not accept libpq/PgBouncer URL query parameters directly
            if lowered == "pgbouncer" and val_lower == "true":
                disable_stmt_cache = True
            continue
        else:
            filtered_query.append((key, value))

    if disable_stmt_cache:
        # Prevents asyncpg DuplicatePreparedStatementError on Neon/Supabase transaction poolers
        connect_args["statement_cache_size"] = 0

    if IS_VERCEL and "timeout" not in connect_args:
        # Fail fast within Vercel's serverless timeout instead of waiting 60s default
        connect_args["timeout"] = 6

    clean_url = urlunparse(parsed._replace(query=urlencode(filtered_query)))
    return clean_url, connect_args


def _build_engine():
    db_url, connect_args = normalize_async_database_url(settings.database_url)
    is_sqlite = db_url.startswith("sqlite")

    if is_sqlite and ":///" in db_url:
        raw_path = db_url.split(":///", maxsplit=1)[1]
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)

    engine_kwargs: dict = {
        "echo": False,
        "future": True,
        "connect_args": connect_args,
    }
    if not is_sqlite:
        engine_kwargs["pool_pre_ping"] = True
    if IS_VERCEL:
        engine_kwargs["poolclass"] = NullPool

    created_engine = create_async_engine(db_url, **engine_kwargs)

    if is_sqlite:
        @event.listens_for(created_engine.sync_engine, "connect")
        def _configure_sqlite(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return created_engine


engine = _build_engine()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

_schema_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()
_schema_initialized = False


def _get_schema_lock() -> asyncio.Lock:
    """Return an asyncio.Lock bound cleanly to the currently running event loop."""
    loop = asyncio.get_running_loop()
    lock = _schema_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _schema_locks[loop] = lock
    return lock

# Additive column migrations to keep existing SQLite/PostgreSQL databases compatible
_COLUMN_MIGRATIONS: list[tuple[str, str, str]] = [
    ("user_profiles", "timezone", "VARCHAR(64) NOT NULL DEFAULT 'UTC'"),
    ("user_profiles", "notify_push", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("care_tasks", "custom_label", "VARCHAR(80)"),
    ("care_tasks", "recurrence_unit", "VARCHAR(20) NOT NULL DEFAULT 'none'"),
    ("care_tasks", "recurrence_interval", "INTEGER NOT NULL DEFAULT 1"),
    ("care_tasks", "task_timezone", "VARCHAR(64) NOT NULL DEFAULT 'UTC'"),
    ("care_tasks", "snoozed_until", "TIMESTAMP"),
    ("care_tasks", "is_adaptive", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("care_tasks", "condition_note", "VARCHAR(240)"),
    ("care_tasks", "last_notified_at", "TIMESTAMP"),
    ("care_tasks", "overdue_notified_at", "TIMESTAMP"),
    ("plants", "pot_size", "VARCHAR(24) NOT NULL DEFAULT 'medium'"),
    ("plants", "last_watered_at", "TIMESTAMP"),
    ("plants", "soil_moisture_note", "VARCHAR(200)"),
    ("diagnosis_scans", "observation_notes", "TEXT"),
]


async def _ensure_additive_columns(conn) -> None:
    dialect = conn.dialect.name
    for table_name, col_name, col_ddl in _COLUMN_MIGRATIONS:
        if dialect == "sqlite":
            result = await conn.execute(text(f"PRAGMA table_info({table_name})"))
            existing = {row[1] for row in result.fetchall()}
            if col_name not in existing:
                await conn.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}")
                )
        else:
            result = await conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = :table_name"
                ),
                {"table_name": table_name},
            )
            existing = {row[0] for row in result.fetchall()}
            if col_name not in existing:
                await conn.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {col_ddl}")
                )


async def init_db() -> None:
    """Create database tables and apply additive column migrations safely."""
    global _schema_initialized
    import app.models  # noqa: F401 - ensures all ORM models register on Base.metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_additive_columns(conn)
    _schema_initialized = True


async def ensure_db_initialized() -> None:
    """Idempotent DB initializer safe for serverless adapters across event loops."""
    if _schema_initialized:
        return
    async with _get_schema_lock():
        if not _schema_initialized:
            await init_db()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session per request."""
    await ensure_db_initialized()
    async with AsyncSessionLocal() as session:
        yield session


async def check_database_connection() -> tuple[bool, str]:
    """Execute a lightweight query to verify database connectivity."""
    dialect = engine.dialect.name
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True, dialect
    except Exception:
        return False, dialect
