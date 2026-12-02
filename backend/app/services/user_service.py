"""User profile management and avatar sanitization."""

from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.user import User, UserProfile
from app.schemas.user import ProfileUpdateRequest, UserProfileData, UserResponse
from app.utils.images import (
    remove_stored_webp,
    resolve_stored_webp,
    sanitize_and_save_webp,
)


def serialize_user(user: User) -> UserResponse:
    """Serialize a User ORM object and its profile safely without secret fields."""
    settings = get_settings()
    profile = user.profile
    if profile is None:
        profile = UserProfile(user_id=user.id)

    avatar_url = (
        f"{settings.api_v1_prefix}/users/avatars/{profile.avatar_filename}"
        if profile.avatar_filename
        else None
    )

    return UserResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        terms_accepted=user.terms_accepted,
        created_at=user.created_at,
        profile=UserProfileData(
            avatar_url=avatar_url,
            location=profile.location,
            gardening_experience=profile.gardening_experience,
            preferred_language=profile.preferred_language,
            timezone=profile.timezone or "UTC",
            notify_browser=profile.notify_browser,
            notify_push=profile.notify_push,
            notify_email=profile.notify_email,
            notify_care_reminders=profile.notify_care_reminders,
            notify_weather_alerts=profile.notify_weather_alerts,
            updated_at=profile.updated_at or user.updated_at,
        ),
    )


async def update_user_profile(
    db: AsyncSession, user: User, payload: ProfileUpdateRequest
) -> User:
    """Update user account and botanical preferences safely."""
    if payload.email != user.email:
        duplicate = await db.scalar(
            select(User).where(User.email == payload.email, User.id != user.id)
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another account already uses this email address.",
            )
        user.email = payload.email

    user.full_name = payload.full_name

    if user.profile is None:
        user.profile = UserProfile(user_id=user.id)

    profile = user.profile
    profile.location = payload.location
    profile.gardening_experience = payload.gardening_experience
    profile.preferred_language = payload.preferred_language
    profile.timezone = payload.timezone
    profile.notify_browser = payload.notify_browser
    profile.notify_push = payload.notify_push
    profile.notify_email = payload.notify_email
    profile.notify_care_reminders = payload.notify_care_reminders
    profile.notify_weather_alerts = payload.notify_weather_alerts

    await db.commit()
    await db.refresh(user)
    return user


async def save_user_avatar(db: AsyncSession, user: User, file: UploadFile) -> User:
    """Validate, EXIF-strip, crop, and store a user profile photograph as WebP."""
    settings = get_settings()
    new_filename = await sanitize_and_save_webp(
        file,
        upload_dir=settings.avatar_upload_dir,
        max_bytes=settings.max_avatar_bytes,
        max_size=(512, 512),
        square_crop=True,
    )

    if user.profile is None:
        user.profile = UserProfile(user_id=user.id)

    old_filename = user.profile.avatar_filename
    user.profile.avatar_filename = new_filename
    await db.commit()
    await db.refresh(user)

    if old_filename and old_filename != new_filename:
        remove_stored_webp(old_filename, settings.avatar_upload_dir)

    return user


async def delete_user_avatar(db: AsyncSession, user: User) -> User:
    """Remove the stored profile photograph if present."""
    settings = get_settings()
    if user.profile and user.profile.avatar_filename:
        old_filename = user.profile.avatar_filename
        user.profile.avatar_filename = None
        await db.commit()
        await db.refresh(user)
        remove_stored_webp(old_filename, settings.avatar_upload_dir)
    return user


def resolve_avatar_file_path(filename: str) -> Path:
    """Resolve an avatar filename strictly inside the upload directory."""
    settings = get_settings()
    target = resolve_stored_webp(filename, settings.avatar_upload_dir)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found.")
    return target
