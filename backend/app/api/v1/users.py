"""Protected user profile and avatar management endpoints."""

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.user import ProfileUpdateRequest, UserResponse
from app.services.user_service import (
    delete_user_avatar,
    resolve_avatar_file_path,
    save_user_avatar,
    serialize_user,
    update_user_profile,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse, summary="Fetch current user profile")
async def get_my_profile(user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's profile and preferences."""
    return serialize_user(user)


@router.patch(
    "/me",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf)],
    summary="Update current user profile and preferences",
)
async def update_my_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Persist updates to account name, email, location, experience, language, and alerts."""
    updated = await update_user_profile(db, user, payload)
    return serialize_user(updated)


@router.post(
    "/me/avatar",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf)],
    summary="Upload or replace profile photograph",
)
async def upload_my_avatar(
    avatar: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Validate, resize, EXIF-strip, and save the user's profile photograph."""
    updated = await save_user_avatar(db, user, avatar)
    return serialize_user(updated)


@router.delete(
    "/me/avatar",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf)],
    summary="Remove profile photograph",
)
async def remove_my_avatar(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Remove the user's stored profile photograph."""
    updated = await delete_user_avatar(db, user)
    return serialize_user(updated)


@router.get("/avatars/{filename}", summary="Serve sanitized user avatar image")
async def get_avatar_image(filename: str) -> FileResponse:
    """Serve stored WebP avatar images with path-traversal protection."""
    file_path = resolve_avatar_file_path(filename)
    return FileResponse(path=file_path, media_type="image/webp")
