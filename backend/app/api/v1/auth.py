"""Authentication REST endpoints: CSRF, register, login, logout, session, and reset."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, get_current_user, require_csrf
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import generate_csrf_token
from app.models.user import User, UserSession
from app.schemas.auth import (
    CsrfTokenResponse,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.schemas.user import UserResponse
from app.services.auth_service import (
    authenticate_user,
    create_user_session,
    initiate_password_reset,
    register_user,
    reset_user_password,
    revoke_session,
)
from app.services.user_service import serialize_user

router = APIRouter(prefix="/auth", tags=["authentication"])


def _cookie_is_secure(request: Request) -> bool:
    """Use Secure cookies on HTTPS origins while preserving plain-HTTP local dev cookies."""
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip().lower()
    return proto == "https"


def _set_csrf_cookie(response: Response, request: Request, csrf_token: str) -> None:
    settings = get_settings()
    response.headers["X-CSRF-Token"] = csrf_token
    response.headers["Cache-Control"] = "private, no-store"
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=_cookie_is_secure(request),
        path="/",
    )


def _set_session_cookie(
    response: Response, request: Request, raw_token: str, *, remember_me: bool
) -> None:
    settings = get_settings()
    max_age = settings.remember_me_days * 86400 if remember_me else None
    response.headers["Cache-Control"] = "private, no-store"
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=_cookie_is_secure(request),
        path="/",
    )


@router.get("/csrf", response_model=CsrfTokenResponse, summary="Issue CSRF cookie & token")
async def get_csrf_token(request: Request, response: Response) -> CsrfTokenResponse:
    """Ensure the browser receives a double-submit CSRF cookie."""
    settings = get_settings()
    existing = request.cookies.get(settings.csrf_cookie_name)
    token = existing or generate_csrf_token()
    _set_csrf_cookie(response, request, token)
    return CsrfTokenResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Register a new user account",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Create a user + default profile and open an HttpOnly authenticated session."""
    user = await register_user(db, payload)
    raw_token, _session = await create_user_session(
        db,
        user,
        remember_me=False,
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, request, raw_token, remember_me=False)
    _set_csrf_cookie(response, request, generate_csrf_token())
    return serialize_user(user)


@router.post(
    "/login",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf)],
    summary="Authenticate user and issue HttpOnly session cookie",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Verify credentials and set an HttpOnly cookie (persistent if remember_me)."""
    user = await authenticate_user(db, payload)
    raw_token, _session = await create_user_session(
        db,
        user,
        remember_me=payload.remember_me,
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, request, raw_token, remember_me=payload.remember_me)
    _set_csrf_cookie(response, request, generate_csrf_token())
    return serialize_user(user)


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Revoke active session and clear session cookie",
)
async def logout(
    request: Request,
    response: Response,
    session_pair: tuple[User, UserSession] = Depends(get_current_session),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Invalidate the current server-side session and clear cookies."""
    _user, session = session_pair
    await revoke_session(db, session)

    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        samesite="lax",
        secure=_cookie_is_secure(request),
        httponly=True,
    )
    _set_csrf_cookie(response, request, generate_csrf_token())
    return MessageResponse(message="You have been signed out.")


@router.get("/me", response_model=UserResponse, summary="Get authenticated user")
async def read_current_user(
    response: Response,
    user: User = Depends(get_current_user),
) -> UserResponse:
    """Return the currently authenticated user profile."""
    response.headers["Cache-Control"] = "private, no-store"
    return serialize_user(user)


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Initiate password reset flow",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Trigger password reset instructions without leaking email existence."""
    await initiate_password_reset(db, payload.email)
    return MessageResponse(
        message="If an account matches that email, password reset instructions have been prepared."
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Complete password reset using one-time token",
)
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Validate one-time token, update password hash, and revoke prior sessions."""
    await reset_user_password(db, payload.token, payload.new_password)
    return MessageResponse(message="Password updated successfully. Please sign in.")
