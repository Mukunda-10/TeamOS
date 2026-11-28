"""Isolated tests for rate-limit accounting; not evidence of MySQL lock behavior."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base
from app.models.rate_limit import RateLimitCounter
from app.services import rate_limiting


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch) -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(rate_limiting, "SessionLocal", factory)
    monkeypatch.setattr(settings, "auth_rate_limit_hash_key", "unit-test-key-" + "x" * 40)
    monkeypatch.setattr(settings, "login_email_ip_limit", 2)
    monkeypatch.setattr(settings, "login_ip_limit", 10)
    try:
        yield factory
    finally:
        engine.dispose()


def test_failed_attempts_count_and_success_resets(sessions, monkeypatch):
    with rate_limiting.begin_login("Person@Example.com", "127.0.0.1") as attempt:
        attempt.failed()
    with rate_limiting.begin_login("person@example.com", "127.0.0.1") as attempt:
        attempt.succeeded()
    with rate_limiting.begin_login("PERSON@example.com", "127.0.0.1") as attempt:
        attempt.failed()
    with sessions() as db:
        assert db.scalar(select(RateLimitCounter.failure_count).where(
            RateLimitCounter.scope == "login_email_ip"
        )) == 1
    with rate_limiting.begin_login("person@example.com", "127.0.0.1") as attempt:
        attempt.failed()
    with pytest.raises(HTTPException) as blocked:
        with rate_limiting.begin_login("person@example.com", "127.0.0.1"):
            pass
    assert blocked.value.status_code == 429
    assert int(blocked.value.headers["Retry-After"]) > 0

    # New fixed window clears the prior failure count before evaluating limits.
    start = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=15)
    end = start + timedelta(minutes=15)
    monkeypatch.setattr(rate_limiting, "_window", lambda now: (start, end, 900))
    with rate_limiting.begin_login("person@example.com", "127.0.0.1") as attempt:
        attempt.succeeded()
    with sessions() as db:
        assert db.scalar(select(RateLimitCounter.failure_count).where(
            RateLimitCounter.scope == "login_email_ip"
        )) == 0


def test_expired_window_resets_failure_count(sessions, monkeypatch):
    with rate_limiting.begin_login("person@example.com", "127.0.0.1") as attempt:
        attempt.failed()
    old = datetime.now(timezone.utc) - timedelta(minutes=30)
    start = old.replace(tzinfo=None)
    end = start + timedelta(minutes=15)
    monkeypatch.setattr(rate_limiting, "_window", lambda now: (start, end, 60))
    with rate_limiting.begin_login("person@example.com", "127.0.0.1") as attempt:
        attempt.failed()
    with sessions() as db:
        rows = db.scalars(select(RateLimitCounter).where(RateLimitCounter.scope == "login_email_ip")).all()
        assert len(rows) == 1 and rows[0].failure_count == 1 and rows[0].window_start == start


def test_identifiers_are_hmac_hashed_and_proxy_is_trusted_only_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "auth_rate_limit_hash_key", "h" * 48)
    assert rate_limiting._key("login", "person@example.com") != b"person@example.com".ljust(32, b"\0")
    monkeypatch.setattr(settings, "trusted_proxy_ips", "10.0.0.5")
    assert rate_limiting.client_ip("203.0.113.4", "198.51.100.7") == "203.0.113.4"
    assert rate_limiting.client_ip("10.0.0.5", "198.51.100.7, 192.0.2.8") == "192.0.2.8"
