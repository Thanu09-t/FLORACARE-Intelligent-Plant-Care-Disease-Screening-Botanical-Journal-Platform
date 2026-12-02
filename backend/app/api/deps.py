"""FastAPI dependencies for CSRF validation and session-authenticated routes."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import verify_csrf
from app.models.user import User, UserSession
from app.services.auth_service import resolve_session_user


def require_csrf(request: Request) -> None:
    """Enforce CSRF double-submit + origin validation on mutating routes."""
    verify_csrf(request)


async def get_optional_session(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> tuple[User, UserSession] | None:
    """Return (User, UserSession) if request carries a valid session cookie."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    return await resolve_session_user(db, raw_token)


async def get_current_session(
    resolved: tuple[User, UserSession] | None = Depends(get_optional_session),
) -> tuple[User, UserSession]:
    """Require an active authenticated session or raise 401 Unauthorized."""
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return resolved


async def get_current_user(
    session_pair: tuple[User, UserSession] = Depends(get_current_session),
) -> User:
    """Return the authenticated User instance."""
    user, _session = session_pair
    return user
