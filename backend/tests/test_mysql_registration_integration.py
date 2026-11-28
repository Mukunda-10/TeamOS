"""Opt-in MySQL integration test using a unique, precisely cleaned-up test user."""

import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.main import app
from app.models.user import User
from app.services.passwords import verify_password
from app.services.registration import normalize_email

pytestmark = pytest.mark.skipif(
    os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1",
    reason="set TEAMOS_MYSQL_INTEGRATION=1 to use the configured MySQL database",
)


def test_registration_round_trip_against_mysql() -> None:
    unique = uuid4().hex
    email = f"phase2b1-test-{unique}@example.com"
    normalized_email = normalize_email(email)
    marker_name = f"TeamOS integration test {unique}"
    password = f"test-only-{unique}-password"
    source_ip = f"198.51.100.{uuid4().int % 250 + 1}"

    with SessionLocal() as db:
        assert db.scalar(select(User.id).where(User.normalized_email == normalized_email)) is None

    try:
        with TestClient(app, client=(source_ip, 52431)) as client:
            response = client.post(
                "/api/v1/auth/register",
                json={"full_name": marker_name, "email": email, "password": password},
            )
            assert response.status_code == 201, response.text
            body = response.json()
            user_id = UUID(body["id"])
            assert body["full_name"] == marker_name
            assert body["status"] == "active"
            assert "password" not in body and "password_hash" not in body

            with SessionLocal() as db:
                user = db.get(User, user_id)
                assert user is not None
                assert user.password_hash is not None
                assert verify_password(password, user.password_hash)

            duplicate = client.post(
                "/api/v1/auth/register",
                json={"full_name": marker_name, "email": email.upper(), "password": password},
            )
            assert duplicate.status_code == 409
    finally:
        # Remove only the exact, uniquely marked row created by this test.
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.normalized_email == normalized_email))
            if user is not None and user.full_name == marker_name:
                db.delete(user)
                db.commit()
