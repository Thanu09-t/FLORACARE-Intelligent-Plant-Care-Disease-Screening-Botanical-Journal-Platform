"""Service layer for Module 4: Authenticated Gardening Community discussions, photos, votes, and comments."""

from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.community import CommunityComment, CommunityPost, CommunityVote
from app.models.user import User
from app.schemas.modules import (
    CommunityCommentCreateRequest,
    CommunityCommentResponse,
    CommunityPostResponse,
    CommunityPostUpdateRequest,
)
from app.utils.images import (
    remove_stored_webp,
    resolve_stored_webp,
    sanitize_and_save_webp,
)

VALID_TOPICS = {"question", "care_tip", "recovery_story", "plant_swap", "pest_help"}


def _avatar_url(author: User | None, api_prefix: str) -> str | None:
    if author and author.profile and author.profile.avatar_filename:
        return f"{api_prefix}/users/avatars/{author.profile.avatar_filename}"
    return None


def _serialize_comment(
    comment: CommunityComment,
    authors: dict[int, User],
    viewer_id: int,
    api_prefix: str,
) -> CommunityCommentResponse:
    author = authors.get(comment.user_id)
    return CommunityCommentResponse(
        id=comment.id,
        post_id=comment.post_id,
        author_id=comment.user_id,
        author_name=author.full_name if author else "Gardener",
        author_avatar_url=_avatar_url(author, api_prefix),
        is_owner=comment.user_id == viewer_id,
        body=comment.body,
        created_at=comment.created_at,
    )


def _serialize_post(
    post: CommunityPost,
    authors: dict[int, User],
    viewer_id: int,
    voted_post_ids: set[int],
    api_prefix: str,
) -> CommunityPostResponse:
    author = authors.get(post.user_id)
    serialized_comments = [
        _serialize_comment(c, authors, viewer_id, api_prefix)
        for c in (post.comments or [])
    ]
    return CommunityPostResponse(
        id=post.id,
        author_id=post.user_id,
        author_name=author.full_name if author else "Gardener",
        author_avatar_url=_avatar_url(author, api_prefix),
        is_owner=post.user_id == viewer_id,
        topic=post.topic,
        plant_species=post.plant_species,
        title=post.title,
        body=post.body,
        image_url=(
            f"{api_prefix}/community/posts/{post.id}/image"
            if post.image_filename
            else None
        ),
        helpful_count=post.helpful_count,
        viewer_has_voted=post.id in voted_post_ids,
        comments_count=len(serialized_comments),
        comments=serialized_comments,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


async def _load_authors_and_votes(
    db: AsyncSession, posts: list[CommunityPost], viewer_id: int
) -> tuple[dict[int, User], set[int]]:
    author_ids: set[int] = set()
    post_ids: list[int] = []
    for p in posts:
        post_ids.append(p.id)
        author_ids.add(p.user_id)
        for c in p.comments or []:
            author_ids.add(c.user_id)

    authors: dict[int, User] = {}
    if author_ids:
        users = (await db.scalars(select(User).where(User.id.in_(author_ids)))).all()
        authors = {u.id: u for u in users}

    voted_ids: set[int] = set()
    if post_ids:
        rows = (
            await db.scalars(
                select(CommunityVote.post_id).where(
                    CommunityVote.user_id == viewer_id,
                    CommunityVote.post_id.in_(post_ids),
                )
            )
        ).all()
        voted_ids = set(rows)

    return authors, voted_ids


async def list_posts(
    db: AsyncSession,
    viewer_id: int,
    *,
    topic: str | None = None,
    search: str | None = None,
) -> list[CommunityPostResponse]:
    """List community discussions ordered newest-first with topic and keyword filtering."""
    settings = get_settings()
    stmt = select(CommunityPost)
    if topic and topic != "all":
        stmt = stmt.where(CommunityPost.topic == topic)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                CommunityPost.title.ilike(pattern),
                CommunityPost.body.ilike(pattern),
                CommunityPost.plant_species.ilike(pattern),
            )
        )

    posts = list(
        (await db.scalars(stmt.order_by(desc(CommunityPost.created_at)).limit(50))).all()
    )
    authors, voted_ids = await _load_authors_and_votes(db, posts, viewer_id)
    return [
        _serialize_post(post, authors, viewer_id, voted_ids, settings.api_v1_prefix)
        for post in posts
    ]


async def create_post(
    db: AsyncSession,
    user: User,
    *,
    topic: str,
    plant_species: str | None,
    title: str,
    body: str,
    image: UploadFile | None = None,
) -> CommunityPostResponse:
    """Create a new authenticated community post with an optional sanitized photo."""
    if topic not in VALID_TOPICS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid community topic.",
        )
    clean_title = " ".join(title.strip().split())
    clean_body = body.strip()
    if len(clean_title) < 3 or len(clean_title) > 180:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Post title must be between 3 and 180 characters.",
        )
    if len(clean_body) < 5 or len(clean_body) > 5000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Post body must be between 5 and 5000 characters.",
        )

    settings = get_settings()
    stored_filename: str | None = None
    if image is not None and image.filename:
        stored_filename = await sanitize_and_save_webp(
            image,
            upload_dir=settings.community_upload_dir,
            max_bytes=settings.max_plant_image_bytes,
            max_size=(1400, 1400),
            square_crop=False,
        )

    post = CommunityPost(
        user_id=user.id,
        topic=topic,
        plant_species=(plant_species or "").strip()[:120] or None,
        title=clean_title,
        body=clean_body,
        image_filename=stored_filename,
        helpful_count=0,
    )
    db.add(post)
    await db.commit()
    await db.refresh(post)
    authors, voted_ids = await _load_authors_and_votes(db, [post], user.id)
    return _serialize_post(post, authors, user.id, voted_ids, settings.api_v1_prefix)


async def update_post(
    db: AsyncSession,
    user: User,
    post_id: int,
    payload: CommunityPostUpdateRequest,
) -> CommunityPostResponse:
    """Edit an authored community post (author-only)."""
    settings = get_settings()
    post = await db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community post not found."
        )
    if post.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit your own community posts.",
        )

    updates = payload.model_dump(exclude_unset=True)
    for field, val in updates.items():
        if field == "title" and isinstance(val, str):
            val = " ".join(val.strip().split())
        elif field == "body" and isinstance(val, str):
            val = val.strip()
        elif field == "plant_species" and isinstance(val, str):
            val = val.strip()[:120] or None
        setattr(post, field, val)

    await db.commit()
    await db.refresh(post)
    authors, voted_ids = await _load_authors_and_votes(db, [post], user.id)
    return _serialize_post(post, authors, user.id, voted_ids, settings.api_v1_prefix)


async def delete_post(db: AsyncSession, user: User, post_id: int) -> None:
    """Delete an authored community post and its photo (author-only)."""
    settings = get_settings()
    post = await db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community post not found."
        )
    if post.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own community posts.",
        )
    fname = post.image_filename
    await db.delete(post)
    await db.commit()
    remove_stored_webp(fname, settings.community_upload_dir)


async def add_comment(
    db: AsyncSession,
    user: User,
    post_id: int,
    payload: CommunityCommentCreateRequest,
) -> CommunityCommentResponse:
    """Reply to an existing community post."""
    settings = get_settings()
    post = await db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community post not found."
        )

    comment = CommunityComment(
        post_id=post.id,
        user_id=user.id,
        body=payload.body.strip(),
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return _serialize_comment(comment, {user.id: user}, user.id, settings.api_v1_prefix)


async def delete_comment(
    db: AsyncSession, user: User, post_id: int, comment_id: int
) -> None:
    """Delete one's own reply on a community post."""
    comment = await db.scalar(
        select(CommunityComment).where(
            CommunityComment.id == comment_id,
            CommunityComment.post_id == post_id,
        )
    )
    if comment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found."
        )
    if comment.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own comments.",
        )
    await db.delete(comment)
    await db.commit()


async def toggle_vote(
    db: AsyncSession, user: User, post_id: int
) -> CommunityPostResponse:
    """Toggle a user's helpful vote on a community post and recalculate total count."""
    settings = get_settings()
    post = await db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community post not found."
        )

    existing = await db.scalar(
        select(CommunityVote).where(
            CommunityVote.post_id == post.id,
            CommunityVote.user_id == user.id,
        )
    )
    if existing is not None:
        await db.delete(existing)
    else:
        db.add(CommunityVote(post_id=post.id, user_id=user.id))

    await db.flush()
    post.helpful_count = int(
        (
            await db.scalar(
                select(func.count(CommunityVote.id)).where(
                    CommunityVote.post_id == post.id
                )
            )
        )
        or 0
    )
    await db.commit()
    await db.refresh(post)
    authors, voted_ids = await _load_authors_and_votes(db, [post], user.id)
    return _serialize_post(post, authors, user.id, voted_ids, settings.api_v1_prefix)


async def resolve_post_image_path(db: AsyncSession, post_id: int) -> Path:
    """Resolve stored WebP photo attached to a community post."""
    settings = get_settings()
    post = await db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post is None or not post.image_filename:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community image not found."
        )
    path = resolve_stored_webp(post.image_filename, settings.community_upload_dir)
    if path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Community image not found."
        )
    return path
