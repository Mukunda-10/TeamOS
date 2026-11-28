"""Opt-in real-MySQL integration for session creation, rotation, reuse, and logout."""

import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession, RefreshTokenHistory
from app.models.user import User
from app.services.sessions import hash_refresh_token

pytestmark = pytest.mark.skipif(
    os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1",
    reason="set TEAMOS_MYSQL_INTEGRATION=1 to use the configured MySQL database",
)

ORIGIN = "http://localhost:5173"


def test_mysql_auth_session_lifecycle() -> None:
    unique = uuid4().hex
    email = f"phase2b2-test-{unique}@example.com"
    marker_name = f"TeamOS auth integration test {unique}"
    password = f"integration-only-{unique}-password"
    source_ip = f"198.51.100.{uuid4().int % 250 + 1}"
    normalized_email = email.casefold()
    user_id: UUID | None = None

    with SessionLocal() as db:
        assert db.scalar(select(User.id).where(User.normalized_email == normalized_email)) is None

    try:
        with TestClient(app, client=(source_ip, 52432)) as client:
            registered = client.post(
                "/api/v1/auth/register",
                json={"full_name": marker_name, "email": email, "password": password},
            )
            assert registered.status_code == 201, registered.text
            user_id = UUID(registered.json()["id"])

            login = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            )
            assert login.status_code == 200, login.text
            assert "password_hash" not in login.json()["user"]
            assert "access_token" not in login.headers.get("set-cookie", "")
            first_refresh = client.cookies.get(settings.refresh_cookie_name)
            first_csrf = client.cookies.get(settings.csrf_cookie_name)
            assert first_refresh and first_csrf

            with SessionLocal() as db:
                user = db.get(User, user_id)
                session = db.scalar(select(AuthSession).where(AuthSession.user_id == user_id))
                assert user is not None and user.full_name == marker_name
                assert session is not None
                first_session_id = session.id
                assert session.current_refresh_hash == hash_refresh_token(first_refresh)
                assert session.current_refresh_hash != first_refresh.encode()
                assert session.csrf_token_hash.hex() != first_csrf

            refreshed = client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ORIGIN, settings.csrf_header_name: first_csrf},
            )
            assert refreshed.status_code == 200, refreshed.text
            second_refresh = client.cookies.get(settings.refresh_cookie_name)
            second_csrf = client.cookies.get(settings.csrf_cookie_name)
            assert second_refresh and second_csrf and second_refresh != first_refresh

            with SessionLocal() as db:
                session = db.get(AuthSession, first_session_id)
                history = db.scalar(
                    select(RefreshTokenHistory).where(
                        RefreshTokenHistory.auth_session_id == first_session_id
                    )
                )
                assert session is not None and session.current_refresh_hash == hash_refresh_token(second_refresh)
                assert history is not None and history.token_hash == hash_refresh_token(first_refresh)

            replay = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": ORIGIN,
                    settings.csrf_header_name: second_csrf,
                    "Cookie": (
                        f"{settings.refresh_cookie_name}={first_refresh}; "
                        f"{settings.csrf_cookie_name}={second_csrf}"
                    ),
                },
            )
            assert replay.status_code == 401
            with SessionLocal() as db:
                session = db.get(AuthSession, first_session_id)
                assert session is not None
                assert session.revoked_at is not None and session.revoke_reason == "reuse"

            # A separate new login remains possible; logout revokes only that session.
            second_login = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            )
            assert second_login.status_code == 200
            logout_refresh = client.cookies.get(settings.refresh_cookie_name)
            logout_csrf = client.cookies.get(settings.csrf_cookie_name)
            assert logout_refresh and logout_csrf
            logout = client.post(
                "/api/v1/auth/logout",
                headers={"Origin": ORIGIN, settings.csrf_header_name: logout_csrf},
            )
            assert logout.status_code == 200

            rejected = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": ORIGIN,
                    settings.csrf_header_name: logout_csrf,
                    "Cookie": (
                        f"{settings.refresh_cookie_name}={logout_refresh}; "
                        f"{settings.csrf_cookie_name}={logout_csrf}"
                    ),
                },
            )
            assert rejected.status_code == 401
    finally:
        if user_id is not None:
            with SessionLocal() as db:
                user = db.get(User, user_id)
                if user is not None and user.email == email and user.full_name == marker_name:
                    sessions = db.scalars(
                        select(AuthSession).where(AuthSession.user_id == user_id)
                    ).all()
                    for session in sessions:
                        db.delete(session)
                    db.flush()
                    db.delete(user)
                    db.commit()
