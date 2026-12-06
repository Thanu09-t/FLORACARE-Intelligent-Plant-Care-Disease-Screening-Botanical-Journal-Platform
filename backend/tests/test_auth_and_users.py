"""End-to-end tests for FLORACARE authentication, CSRF, profiles, and protected routes."""

import io
import re

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import create_app
from app.models.user import User, UserSession


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    """Provide a TestClient backed by an isolated temporary SQLite database and upload dir."""
    db_file = tmp_path / "test_auth.db"
    outbox_file = tmp_path / "dev_mail_outbox.log"
    avatar_dir = tmp_path / "avatars"
    avatar_dir.mkdir(parents=True, exist_ok=True)

    test_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file.as_posix()}",
        future=True,
    )
    TestingSessionLocal = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    import asyncio

    async def _create_tables():
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_tables())

    settings = get_settings()
    monkeypatch.setattr(type(settings), "avatar_upload_dir", property(lambda _self: avatar_dir))
    monkeypatch.setattr(type(settings), "dev_mail_outbox_path", property(lambda _self: outbox_file))

    test_app = create_app()

    async def _override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db

    with TestClient(test_app) as client:
        yield client, TestingSessionLocal, outbox_file

    asyncio.run(test_engine.dispose())


def _csrf_headers(client: TestClient) -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    token = res.json()["csrf_token"]
    return {"X-CSRF-Token": token}


def _register_sample_user(client: TestClient, email: str = "maya@example.com") -> dict:
    headers = _csrf_headers(client)
    res = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Maya Deshmukh",
            "email": email,
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_csrf_and_origin_protections(isolated_client):
    client, _session_factory, _outbox = isolated_client

    # Missing CSRF token must fail
    res = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": "nocsrf@example.com",
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 403

    # Disallowed Origin must fail even with valid CSRF token
    headers = _csrf_headers(client)
    headers["Origin"] = "https://untrusted-site.example"
    res_origin = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"email": "nocsrf@example.com", "password": "FloraUser2026!"},
    )
    assert res_origin.status_code == 403


def test_registration_validation_duplicate_email_and_password_hashing(isolated_client):
    client, session_factory, _outbox = isolated_client
    headers = _csrf_headers(client)

    # Terms not accepted
    bad_terms = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Maya Deshmukh",
            "email": "maya@example.com",
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": False,
        },
    )
    assert bad_terms.status_code == 422

    # Weak password
    weak_pw = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Maya Deshmukh",
            "email": "maya@example.com",
            "password": "weak",
            "confirm_password": "weak",
            "terms_accepted": True,
        },
    )
    assert weak_pw.status_code == 422

    # Valid registration
    user_data = _register_sample_user(client, email="Maya@Example.Com")
    assert user_data["email"] == "maya@example.com"
    assert "password" not in user_data
    assert "password_hash" not in user_data

    # Verify Argon2id hash stored in DB (never plaintext)
    import asyncio

    async def _check_hash():
        async with session_factory() as db:
            db_user = await db.scalar(select(User).where(User.email == "maya@example.com"))
            assert db_user is not None
            assert db_user.password_hash != "FloraUser2026!"
            assert db_user.password_hash.startswith("$argon2id$")

    asyncio.run(_check_hash())

    # Duplicate email prevention (case-insensitive)
    dup = client.post(
        "/api/v1/auth/register",
        headers=_csrf_headers(client),
        json={
            "full_name": "Another User",
            "email": "MAYA@example.com",
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": True,
        },
    )
    assert dup.status_code == 409


def test_protected_routes_login_remember_me_and_logout(isolated_client):
    client, session_factory, _outbox = isolated_client

    # Unauthenticated access to protected APIs and HTML pages is blocked/redirected
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/dashboard/overview").status_code == 401

    dash_unauth = client.get("/pages/dashboard.html", follow_redirects=False)
    assert dash_unauth.status_code == 303
    assert "/pages/login.html?next=/pages/dashboard.html" in dash_unauth.headers["location"]

    prof_unauth = client.get("/pages/profile.html", follow_redirects=False)
    assert prof_unauth.status_code == 303
    assert "/pages/login.html?next=/pages/profile.html" in prof_unauth.headers["location"]

    # Register then log out
    _register_sample_user(client, email="grower@example.com")
    assert client.get("/api/v1/dashboard/overview").status_code == 200
    assert client.get("/pages/dashboard.html", follow_redirects=False).status_code == 200
    assert client.get("/pages/profile.html", follow_redirects=False).status_code == 200

    logout_res = client.post("/api/v1/auth/logout", headers=_csrf_headers(client))
    assert logout_res.status_code == 200

    # Protected routes must reject immediately after logout
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/dashboard/overview").status_code == 401
    assert client.get("/pages/dashboard.html", follow_redirects=False).status_code == 303

    # Wrong password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "grower@example.com", "password": "WrongPassword1", "remember_me": False},
    )
    assert bad_login.status_code == 401

    # Valid login with remember_me=True creates persistent cookie and DB session flag
    good_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "grower@example.com", "password": "FloraUser2026!", "remember_me": True},
    )
    assert good_login.status_code == 200
    set_cookie_header = " ".join(good_login.headers.get_list("set-cookie"))
    assert "Max-Age=" in set_cookie_header
    assert "HttpOnly" in set_cookie_header

    import asyncio

    async def _check_remember():
        async with session_factory() as db:
            sessions = (await db.scalars(select(UserSession))).all()
            active = [s for s in sessions if s.revoked_at is None]
            assert len(active) == 1
            assert active[0].remember_me is True

    asyncio.run(_check_remember())


def test_forgot_and_reset_password_flow(isolated_client):
    client, _session_factory, outbox_file = isolated_client
    _register_sample_user(client, email="resetme@example.com")

    # Request reset — generic response without leaking token
    forgot_res = client.post(
        "/api/v1/auth/forgot-password",
        headers=_csrf_headers(client),
        json={"email": "resetme@example.com"},
    )
    assert forgot_res.status_code == 200
    assert "TOKEN=" not in forgot_res.text

    outbox_text = outbox_file.read_text(encoding="utf-8")
    match = re.search(r"TOKEN=([^\s|]+)", outbox_text)
    assert match is not None
    raw_token = match.group(1)

    # Complete password reset
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        headers=_csrf_headers(client),
        json={
            "token": raw_token,
            "new_password": "NewFloraPassword99!",
            "confirm_password": "NewFloraPassword99!",
        },
    )
    assert reset_res.status_code == 200

    # Prior session must have been revoked on password reset
    assert client.get("/api/v1/auth/me").status_code == 401

    # Token cannot be reused
    reuse_res = client.post(
        "/api/v1/auth/reset-password",
        headers=_csrf_headers(client),
        json={
            "token": raw_token,
            "new_password": "AnotherPassword99!",
            "confirm_password": "AnotherPassword99!",
        },
    )
    assert reuse_res.status_code == 400

    # Old password fails, new password succeeds
    old_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "resetme@example.com", "password": "FloraUser2026!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "resetme@example.com", "password": "NewFloraPassword99!"},
    )
    assert new_login.status_code == 200


def test_user_profile_update_and_avatar_upload(isolated_client):
    client, _session_factory, _outbox = isolated_client
    _register_sample_user(client, email="profile@example.com")

    patch_res = client.patch(
        "/api/v1/users/me",
        headers=_csrf_headers(client),
        json={
            "full_name": "Maya Botanical",
            "email": "profile@example.com",
            "location": "Pune, IN",
            "gardening_experience": "intermediate",
            "preferred_language": "hi",
            "notify_browser": True,
            "notify_email": True,
            "notify_care_reminders": True,
            "notify_weather_alerts": False,
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["full_name"] == "Maya Botanical"
    assert updated["profile"]["location"] == "Pune, IN"
    assert updated["profile"]["gardening_experience"] == "intermediate"
    assert updated["profile"]["preferred_language"] == "hi"
    assert updated["profile"]["notify_email"] is True
    assert updated["profile"]["notify_weather_alerts"] is False

    # Upload a valid PNG image and confirm conversion + serving
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(24, 61, 50)).save(buf, format="PNG")
    buf.seek(0)

    upload_res = client.post(
        "/api/v1/users/me/avatar",
        headers=_csrf_headers(client),
        files={"avatar": ("leaf_avatar.png", buf.getvalue(), "image/png")},
    )
    assert upload_res.status_code == 200
    avatar_url = upload_res.json()["profile"]["avatar_url"]
    assert avatar_url is not None

    fetch_avatar = client.get(avatar_url)
    assert fetch_avatar.status_code == 200
    assert fetch_avatar.headers["content-type"] == "image/webp"

    # Reject non-image uploads
    bad_upload = client.post(
        "/api/v1/users/me/avatar",
        headers=_csrf_headers(client),
        files={"avatar": ("script.txt", b"not an image", "text/plain")},
    )
    assert bad_upload.status_code == 400

    # Delete avatar
    del_res = client.delete("/api/v1/users/me/avatar", headers=_csrf_headers(client))
    assert del_res.status_code == 200
    assert del_res.json()["profile"]["avatar_url"] is None


def test_login_persistence_across_restart_validation_and_cache_headers(isolated_client):
    client, _session_factory, _outbox = isolated_client

    # Empty fields rejected cleanly with 422
    empty_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "", "password": ""},
    )
    assert empty_login.status_code == 422

    empty_reg = client.post(
        "/api/v1/auth/register",
        headers=_csrf_headers(client),
        json={
            "full_name": "",
            "email": "",
            "password": "",
            "confirm_password": "",
            "terms_accepted": False,
        },
    )
    assert empty_reg.status_code == 422

    # Register & verify private no-store cache headers + active /auth/me session
    csrf_hdr = _csrf_headers(client)
    reg_res = client.post(
        "/api/v1/auth/register",
        headers=csrf_hdr,
        json={
            "full_name": "Restart Persist User",
            "email": "Persist.User@Example.Com",
            "password": "FloraPersist2026!",
            "confirm_password": "FloraPersist2026!",
            "terms_accepted": True,
        },
    )
    assert reg_res.status_code == 201
    assert "no-store" in reg_res.headers.get("cache-control", "")

    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "persist.user@example.com"
    assert "no-store" in me_res.headers.get("cache-control", "")

    # Incorrect password returns exact friendly message
    bad_pw = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "persist.user@example.com", "password": "WrongPassword99!"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["detail"] == "Invalid email or password"

    # Case-insensitive email login succeeds and creates persistent session across app instance rebuild
    good_login = client.post(
        "/api/v1/auth/login",
        headers=_csrf_headers(client),
        json={"email": "PERSIST.USER@example.com", "password": "FloraPersist2026!", "remember_me": True},
    )
    assert good_login.status_code == 200
    saved_cookies = dict(client.cookies)

    restarted_app = create_app()
    restarted_app.dependency_overrides[get_db] = client.app.dependency_overrides[get_db]
    with TestClient(restarted_app, cookies=saved_cookies) as client2:
        assert client2.get("/api/v1/auth/me").status_code == 200
        assert client2.get("/pages/dashboard.html", follow_redirects=False).status_code == 200
        assert client2.get("/api/v1/dashboard/overview").status_code == 200
