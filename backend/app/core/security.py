"""Security primitives: Argon2id password hashing, CSPRNG tokens, and CSRF checks."""

import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_password_hasher = PasswordHasher()
_DUMMY_HASH: str | None = None


def _get_dummy_hash() -> str:
    """Lazily compute dummy Argon2id hash instead of burning 64MB RAM at import time."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _password_hasher.hash("FloraCare_Timing_Placeholder_2026!")
    return _DUMMY_HASH


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes returned by SQLite back to UTC-aware datetimes."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash safely."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password() -> None:
    """Run dummy Argon2id verification to reduce user-enumeration timing signals."""
    verify_password("not-a-real-password", _get_dummy_hash())


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2id parameters should be upgraded."""
    return _password_hasher.check_needs_rehash(password_hash)


def generate_opaque_token() -> str:
    """Generate a high-entropy CSPRNG opaque token for sessions or resets."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """Hash a high-entropy token using SHA-256 before database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a CSPRNG token for double-submit CSRF validation."""
    return secrets.token_urlsafe(32)


def _extract_origin(url_value: str) -> str:
    parsed = urlparse(url_value)
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}".lower()


def verify_csrf(request: Request) -> None:
    """Enforce Origin/Referer allowlist + Double-Submit CSRF header validation."""
    settings = get_settings()
    allowed_origins = {origin.lower() for origin in settings.cors_origins_list}
    request_origin = f"{request.url.scheme}://{request.url.netloc}".lower()
    allowed_origins.add(request_origin)

    # Support TLS-terminating reverse proxies (e.g., Vercel) preserving forwarded host/proto
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    forwarded_host = (
        (request.headers.get("x-forwarded-host") or request.headers.get("host") or "")
        .split(",")[0]
        .strip()
        .lower()
    )
    if forwarded_host:
        if forwarded_proto in {"http", "https"}:
            allowed_origins.add(f"{forwarded_proto}://{forwarded_host}")
        allowed_origins.add(f"https://{forwarded_host}")

    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate_origin = _extract_origin(origin) if origin else (_extract_origin(referer) if referer else "")

    if candidate_origin and candidate_origin not in allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request origin is not permitted.",
        )

    cookie_csrf = request.cookies.get(settings.csrf_cookie_name)
    header_csrf = request.headers.get("x-csrf-token")
    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
