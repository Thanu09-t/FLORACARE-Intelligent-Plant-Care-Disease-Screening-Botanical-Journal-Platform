"""Protected REST endpoints for Module 4: Authenticated Gardening Community."""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.modules import (
    CommunityCommentCreateRequest,
    CommunityCommentResponse,
    CommunityPostResponse,
    CommunityPostUpdateRequest,
)
from app.services.community_service import (
    add_comment,
    create_post,
    delete_comment,
    delete_post,
    list_posts,
    resolve_post_image_path,
    toggle_vote,
    update_post,
)

router = APIRouter(prefix="/community", tags=["community"])


@router.get(
    "/posts",
    response_model=list[CommunityPostResponse],
    summary="List authenticated community discussions and tips",
)
async def read_community_posts(
    topic: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=120),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CommunityPostResponse]:
    """Return community posts, replies, and viewer vote states to authenticated gardeners."""
    return await list_posts(db, user.id, topic=topic, search=q)


@router.post(
    "/posts",
    response_model=CommunityPostResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Publish a community question, care tip, recovery story, or pest help post",
)
async def publish_community_post(
    topic: str = Form(default="question"),
    plant_species: str | None = Form(default=None),
    title: str = Form(...),
    body: str = Form(...),
    image: UploadFile | None = File(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityPostResponse:
    """Create a new community post with optional EXIF-stripped plant photograph."""
    return await create_post(
        db,
        user,
        topic=topic,
        plant_species=plant_species,
        title=title,
        body=body,
        image=image,
    )


@router.patch(
    "/posts/{post_id}",
    response_model=CommunityPostResponse,
    dependencies=[Depends(require_csrf)],
    summary="Edit your own community post",
)
async def edit_community_post(
    post_id: int,
    payload: CommunityPostUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityPostResponse:
    """Allow authors to update their own community discussions."""
    return await update_post(db, user, post_id, payload)


@router.delete(
    "/posts/{post_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete your own community post",
)
async def remove_community_post(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a community post (author-only) and remove any attached image."""
    await delete_post(db, user, post_id)
    return MessageResponse(message="Community post deleted.")


@router.post(
    "/posts/{post_id}/vote",
    response_model=CommunityPostResponse,
    dependencies=[Depends(require_csrf)],
    summary="Toggle helpful vote on a community post",
)
async def vote_community_post(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityPostResponse:
    """Toggle the authenticated user's helpful vote on a post."""
    return await toggle_vote(db, user, post_id)


@router.post(
    "/posts/{post_id}/comments",
    response_model=CommunityCommentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Post a reply to a community discussion",
)
async def reply_community_post(
    post_id: int,
    payload: CommunityCommentCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityCommentResponse:
    """Attach an authenticated comment to a community post."""
    return await add_comment(db, user, post_id, payload)


@router.delete(
    "/posts/{post_id}/comments/{comment_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete your own comment on a community post",
)
async def remove_community_comment(
    post_id: int,
    comment_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a comment authored by the current user."""
    await delete_comment(db, user, post_id, comment_id)
    return MessageResponse(message="Comment deleted.")


@router.get(
    "/posts/{post_id}/image",
    summary="Serve a sanitized community post image to authenticated users",
)
async def download_community_post_image(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Serve stored community post WebP photograph cleanly."""
    _ = user
    file_path = await resolve_post_image_path(db, post_id)
    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )
