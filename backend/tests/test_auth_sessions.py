"""Login, JWT, cookie, CSRF, and refresh-session behavior."""

import hashlib
import secrets
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.core.config import settings
from app.core.config import Settings
from app.core.database import Base, get_db
from app.main import app
from app.models.auth_session import AuthSession, RefreshTokenHistory
from app.models.user import User, UserStatus
from app.services.jwt_tokens import InvalidAccessToken, decode_access_token
from app.services.sessions import hash_refresh_token

ORIGIN = "http://localhost:5173"
PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def test_sessions() -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(
    test_sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    key_id = "test-key"
    monkeypatch.setattr(settings, "jwt_active_key_id", key_id)
    monkeypatch.setattr(settings, "jwt_signing_keys", {key_id: secrets.token_urlsafe(48)})

    def override_get_db() -> Generator[Session, None, None]:
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    import app.services.rate_limiting as rate_limiting
    monkeypatch.setattr(rate_limiting, "SessionLocal", test_sessions)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def register(client: TestClient, email: str = "active@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Alex Morgan",
            "email": email,
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def login(client: TestClient, email: str = "active@example.com"):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
    )


def csrf_headers(client: TestClient) -> dict[str, str]:
    return {
        "Origin": ORIGIN,
        settings.csrf_header_name: client.cookies.get(settings.csrf_cookie_name),
    }


def test_successful_login_returns_access_token_and_only_refresh_cookies(
    client: TestClient,
) -> None:
    body = register(client)
    response = login(client)

    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["expires_in"] == 900
    assert payload["user"]["id"] == body["id"]
    assert "password" not in payload["user"]
    assert "password_hash" not in payload["user"]
    assert "access_token" not in response.headers.get("set-cookie", "")

    cookies = response.headers.get_list("set-cookie")
    refresh_cookie = next(cookie for cookie in cookies if settings.refresh_cookie_name in cookie)
    csrf_cookie = next(cookie for cookie in cookies if settings.csrf_cookie_name in cookie)
    assert "httponly" in refresh_cookie.lower()
    assert "httponly" not in csrf_cookie.lower()
    assert "samesite=lax" in refresh_cookie.lower()

    claims = decode_access_token(payload["access_token"])
    assert str(claims.user_id) == body["id"]
    assert str(claims.session_id)


def test_invalid_credentials_are_generic(client: TestClient) -> None:
    register(client)
    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"email": "active@example.com", "password": "wrong-password"},
    )
    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password"},
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "Invalid email or password."}


@pytest.mark.parametrize("account_status", [UserStatus.PENDING.value, UserStatus.DEACTIVATED.value])
def test_non_active_accounts_cannot_log_in(
    client: TestClient,
    test_sessions: sessionmaker[Session],
    account_status: str,
) -> None:
    user_data = register(client)
    with test_sessions() as db:
        user = db.get(User, UUID(user_data["id"]))
        assert user is not None
        user.status = account_status
        db.commit()

    response = login(client)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}


def test_me_requires_auth_and_returns_safe_active_user(client: TestClient) -> None:
    register(client)
    assert client.get("/api/v1/auth/me").status_code == 401

    token_response = login(client)
    token = token_response.json()["access_token"]
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "active@example.com"
    assert response.json()["status"] == "active"
    assert "password_hash" not in response.json()


def test_expired_and_invalid_signature_access_tokens_are_rejected(client: TestClient) -> None:
    user = register(client)
    token_payload = {
        "sub": user["id"],
        "sid": str(UUID(user["id"])),
        "iat": datetime.now(timezone.utc) - timedelta(minutes=20),
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        "jti": "expired-test-token",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "typ": "access",
    }
    key_id = settings.jwt_active_key_id
    key = settings.jwt_signing_keys[key_id]
    expired_token = jwt.encode(
        token_payload,
        key,
        algorithm=settings.jwt_algorithm,
        headers={"kid": key_id},
    )
    invalid_signature = jwt.encode(
        {**token_payload, "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        secrets.token_urlsafe(48),
        algorithm=settings.jwt_algorithm,
        headers={"kid": key_id},
    )

    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    ).status_code == 401
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {invalid_signature}"}
    ).status_code == 401
    with pytest.raises(InvalidAccessToken):
        decode_access_token(invalid_signature)


def test_retired_key_id_remains_valid_during_rotation_window(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = register(client)
    key_id = settings.jwt_active_key_id
    active_key = settings.jwt_signing_keys[key_id]
    retired_key_id = "retired-key"
    retired_key = secrets.token_urlsafe(48)
    monkeypatch.setattr(
        settings,
        "jwt_signing_keys",
        {key_id: active_key, retired_key_id: retired_key},
    )
    now = datetime.now(timezone.utc)
    old_key_token = jwt.encode(
        {
            "sub": user["id"],
            "sid": str(UUID(user["id"])),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "jti": "retired-key-rotation-test",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "typ": "access",
        },
        retired_key,
        algorithm=settings.jwt_algorithm,
        headers={"kid": retired_key_id},
    )

    assert str(decode_access_token(old_key_token).user_id) == user["id"]


def test_weak_jwt_signing_key_configuration_is_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(
            jwt_active_key_id="too-short",
            jwt_signing_keys={"too-short": "x" * 31},
        )


def test_unsupported_jwt_algorithm_configuration_is_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(jwt_algorithm="HS512")


def test_refresh_rotates_hashes_and_old_token_reuse_revokes_family(
    client: TestClient,
    test_sessions: sessionmaker[Session],
) -> None:
    register(client)
    assert login(client).status_code == 200
    old_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert old_refresh

    with test_sessions() as db:
        session = db.scalar(select(AuthSession))
        assert session is not None
        session_id = session.id
        assert session.current_refresh_hash == hash_refresh_token(old_refresh)
        assert session.current_refresh_hash != old_refresh.encode()
        assert session.expires_at - session.created_at <= timedelta(days=30, seconds=1)

    refresh_response = client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    assert refresh_response.status_code == 200
    new_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert new_refresh and new_refresh != old_refresh
    current_csrf = client.cookies.get(settings.csrf_cookie_name)
    assert current_csrf

    with test_sessions() as db:
        session = db.get(AuthSession, session_id)
        history = db.scalar(
            select(RefreshTokenHistory).where(
                RefreshTokenHistory.auth_session_id == session_id
            )
        )
        assert session is not None and session.current_refresh_hash == hash_refresh_token(new_refresh)
        assert history is not None and history.token_hash == hash_refresh_token(old_refresh)
        assert old_refresh.encode() not in (session.current_refresh_hash, history.token_hash)

    replay_headers = {
        "Origin": ORIGIN,
        settings.csrf_header_name: current_csrf,
        "Cookie": f"{settings.refresh_cookie_name}={old_refresh}; {settings.csrf_cookie_name}={current_csrf}",
    }
    replay = client.post("/api/v1/auth/refresh", headers=replay_headers)
    assert replay.status_code == 401

    with test_sessions() as db:
        session = db.get(AuthSession, session_id)
        assert session is not None
        assert session.revoked_at is not None
        assert session.revoke_reason == "reuse"


def test_logout_revokes_session_and_refresh_after_logout_fails(
    client: TestClient,
    test_sessions: sessionmaker[Session],
) -> None:
    user = register(client)
    login_response = login(client)
    access_token = login_response.json()["access_token"]
    refresh_token = client.cookies.get(settings.refresh_cookie_name)
    csrf_token = client.cookies.get(settings.csrf_cookie_name)
    assert refresh_token and csrf_token

    with test_sessions() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == UUID(user["id"])))
        assert session is not None
        session_id = session.id

    logout = client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    assert logout.status_code == 200
    assert logout.json() == {"status": "ok"}
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    ).status_code == 401

    with test_sessions() as db:
        session = db.get(AuthSession, session_id)
        assert session is not None
        assert session.revoked_at is not None and session.revoke_reason == "logout"

    expired_refresh = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": ORIGIN,
            settings.csrf_header_name: csrf_token,
            "Cookie": f"{settings.refresh_cookie_name}={refresh_token}; {settings.csrf_cookie_name}={csrf_token}",
        },
    )
    assert expired_refresh.status_code == 401


def test_refresh_and_logout_require_origin_and_csrf(client: TestClient) -> None:
    register(client)
    login(client)
    csrf_token = client.cookies.get(settings.csrf_cookie_name)
    assert csrf_token

    no_origin = client.post(
        "/api/v1/auth/refresh",
        headers={settings.csrf_header_name: csrf_token},
    )
    assert no_origin.status_code == 403

    wrong_csrf = client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ORIGIN, settings.csrf_header_name: "incorrect"},
    )
    assert wrong_csrf.status_code == 403

    wrong_origin = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "https://attacker.example", settings.csrf_header_name: csrf_token},
    )
    assert wrong_origin.status_code == 403
