"""Authentication, session lifecycle, and password reset business logic."""

from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    ensure_utc,
    generate_opaque_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    utc_now,
    verify_dummy_password,
    verify_password,
)
from app.models.user import PasswordResetToken, User, UserProfile, UserSession
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.email_service import send_password_reset_email


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    """Register a new user with Argon2id hashing and duplicate-email protection."""
    existing = await db.scalar(select(User).where(func.lower(User.email) == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    now = utc_now()
    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        terms_accepted=True,
        terms_accepted_at=now,
        is_active=True,
    )
    user.profile = UserProfile()

    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        ) from exc
    await db.refresh(user, attribute_names=["profile"])
    return user


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> User:
    """Validate email and password, upgrading hashes if parameters evolve."""
    user = await db.scalar(select(User).where(func.lower(User.email) == payload.email))
    if user is None:
        verify_dummy_password()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        await db.commit()
        await db.refresh(user)

    return user


async def create_user_session(
    db: AsyncSession,
    user: User,
    *,
    remember_me: bool = False,
    user_agent: str | None = None,
) -> tuple[str, UserSession]:
    """Create a server-side session record and return (raw_token, session)."""
    settings = get_settings()
    raw_token = generate_opaque_token()
    now = utc_now()
    delta = (
        timedelta(days=settings.remember_me_days)
        if remember_me
        else timedelta(hours=settings.session_expire_hours)
    )

    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        remember_me=remember_me,
        user_agent=(user_agent or "")[:255] or None,
        created_at=now,
        expires_at=now + delta,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    await db.refresh(user, attribute_names=["profile"])
    return raw_token, session


async def resolve_session_user(
    db: AsyncSession, raw_token: str | None
) -> tuple[User, UserSession] | None:
    """Validate an opaque session cookie token against active DB sessions."""
    if not raw_token:
        return None

    token_digest = hash_token(raw_token)
    session = await db.scalar(
        select(UserSession).where(UserSession.token_hash == token_digest)
    )
    if session is None or session.revoked_at is not None:
        return None

    if ensure_utc(session.expires_at) <= utc_now():
        return None

    user = await db.scalar(select(User).where(User.id == session.user_id))
    if user is None or not user.is_active:
        return None

    return user, session


async def revoke_session(db: AsyncSession, session: UserSession) -> None:
    """Revoke a specific user session on logout."""
    session.revoked_at = utc_now()
    await db.commit()


async def initiate_password_reset(db: AsyncSession, email: str) -> None:
    """Create a one-time reset token if email exists without exposing account presence."""
    user = await db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.is_active:
        return

    settings = get_settings()
    now = utc_now()

    # Invalidate prior unused reset tokens for this user
    await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )

    raw_token = generate_opaque_token()
    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        created_at=now,
        expires_at=now + timedelta(minutes=settings.reset_token_expire_minutes),
    )
    db.add(reset_record)
    await db.commit()

    send_password_reset_email(user.email, raw_token)


async def reset_user_password(db: AsyncSession, raw_token: str, new_password: str) -> None:
    """Consume a valid reset token, update Argon2id password, and revoke active sessions."""
    now = utc_now()
    token_digest = hash_token(raw_token)
    reset_record = await db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_digest)
    )

    if (
        reset_record is None
        or reset_record.used_at is not None
        or ensure_utc(reset_record.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token is invalid or has expired.",
        )

    user = await db.scalar(select(User).where(User.id == reset_record.user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to reset password for this account.",
        )

    user.password_hash = hash_password(new_password)
    reset_record.used_at = now

    # Revoke all active sessions so old tokens cannot be reused after password change
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()
