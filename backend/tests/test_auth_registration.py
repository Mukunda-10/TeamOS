"""Registration API and Argon2id unit/integration tests using isolated SQLite."""

from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.user import User
from app.repositories import users as user_repository
from app.services.passwords import hash_password, verify_password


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
def client(test_sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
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


def registration_payload(**overrides: str) -> dict[str, str]:
    payload = {
        "full_name": "  Alex Morgan  ",
        "email": "Alex@example.com",
        "password": "correct-horse-battery-staple",
    }
    payload.update(overrides)
    return payload


def test_successful_registration(client: TestClient, test_sessions: sessionmaker[Session]) -> None:
    response = client.post("/api/v1/auth/register", json=registration_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["full_name"] == "Alex Morgan"
    assert body["email"] == "Alex@example.com"
    assert body["status"] == "active"
    assert UUID(body["id"])
    assert body["created_at"] and body["updated_at"]
    assert "password" not in body
    assert "password_hash" not in body

    with test_sessions() as db:
        stored_user = db.scalar(select(User).where(User.normalized_email == "alex@example.com"))
    assert stored_user is not None
    assert stored_user.password_hash != registration_payload()["password"]
    assert stored_user.password_hash.startswith("$argon2id$")


def test_duplicate_email_is_case_insensitive_and_returns_409(client: TestClient) -> None:
    first = client.post("/api/v1/auth/register", json=registration_payload())
    duplicate = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email="alex@EXAMPLE.com"),
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "An account with this email already exists."}


def test_invalid_email_returns_422(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email="not-an-email"),
    )
    assert response.status_code == 422
    assert "not-an-email" not in response.text


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_password_length_validation_does_not_echo_password(
    client: TestClient,
    password: str,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=registration_payload(password=password),
    )
    assert response.status_code == 422
    assert f'"input":"{password}"' not in response.text


def test_password_hashing_and_verification() -> None:
    password = "correct-horse-battery-staple"
    encoded_hash = hash_password(password)

    assert encoded_hash != password
    assert encoded_hash.startswith("$argon2id$")
    assert verify_password(password, encoded_hash)
    assert not verify_password("a-different-password", encoded_hash)


def test_database_integrity_failure_returns_generic_error(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_insert(db: Session, user: User) -> None:
        raise IntegrityError("INSERT INTO users", {"password_hash": "must-not-leak"}, RuntimeError("db detail"))

    monkeypatch.setattr(user_repository, "add_user", fail_insert)
    response = client.post("/api/v1/auth/register", json=registration_payload())

    assert response.status_code == 500
    assert response.json() == {"detail": "Unable to register user."}
    assert "db detail" not in response.text
    assert "must-not-leak" not in response.text


def test_registration_rate_limit_returns_429_with_retry_after(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "registration_ip_limit", 1)
    first = client.post("/api/v1/auth/register", json=registration_payload())
    second = client.post("/api/v1/auth/register", json=registration_payload(email="second@example.com"))
    assert first.status_code == 201
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) > 0
