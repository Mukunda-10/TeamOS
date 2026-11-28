"""Real-MySQL concurrency tests; SQLite does not validate these lock semantics."""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.rate_limit import RateLimitCounter
from app.services.rate_limiting import _key, admit_registration, begin_login
from app.api.v1.router import api_router

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_parallel_failed_attempts_cannot_exceed_limit_or_bypass() -> None:
    email = f"concurrency-{uuid4().hex}@example.com"
    ip = "203.0.113.91"
    keys = [_key("login_ip", ip), _key("login_email_ip", email, ip)]
    allowed = 0
    blocked = 0

    def attempt() -> str:
        try:
            with begin_login(email, ip) as lease:
                lease.failed()
            return "failed"
        except HTTPException as exc:
            assert exc.status_code == 429
            assert int(exc.headers["Retry-After"]) > 0
            return "blocked"

    try:
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(attempt) for _ in range(20)]
            for future in as_completed(futures):
                result = future.result()
                allowed += result == "failed"
                blocked += result == "blocked"
        assert allowed == settings.login_email_ip_limit
        assert blocked == 20 - settings.login_email_ip_limit
        with SessionLocal() as db:
            count = db.scalar(select(RateLimitCounter.failure_count).where(
                RateLimitCounter.bucket_hash == keys[1]
            ))
        assert count == settings.login_email_ip_limit
    finally:
        with SessionLocal() as db:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket_hash.in_(keys)))
            db.commit()


def test_mysql_parallel_success_reset_and_failure_are_serialized() -> None:
    email = f"reset-race-{uuid4().hex}@example.com"
    ip = "203.0.113.92"
    keys = [_key("login_ip", ip), _key("login_email_ip", email, ip)]

    def fail() -> None:
        with begin_login(email, ip) as lease:
            lease.failed()

    def succeed() -> None:
        with begin_login(email, ip) as lease:
            lease.succeeded()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(fail), pool.submit(succeed)]
            for future in as_completed(futures):
                future.result()
        with SessionLocal() as db:
            counts = db.scalars(select(RateLimitCounter.failure_count).where(
                RateLimitCounter.bucket_hash.in_(keys)
            )).all()
        assert len(counts) == 2
        # Either serialization order is valid: failure then successful reset => 0;
        # successful reset then failure => 1. No lost/update-race corruption.
        assert all(count in {0, 1} for count in counts)
    finally:
        with SessionLocal() as db:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket_hash.in_(keys)))
            db.commit()


def test_mysql_login_429_is_shared_between_separate_fastapi_instances(monkeypatch) -> None:
    email = f"shared-api-{uuid4().hex}@example.com"
    ip = "198.51.100.101"
    keys = [_key("login_ip", ip), _key("login_email_ip", email, ip)]
    apps = [FastAPI(), FastAPI()]
    for api in apps:
        api.include_router(api_router)
    try:
        for index in range(settings.login_email_ip_limit):
            with TestClient(apps[index % 2], client=(ip, 50100 + index)) as client:
                response = client.post("/api/v1/auth/login", json={"email": email, "password": "bad-password"})
            assert response.status_code == 401
        with TestClient(apps[1], client=(ip, 50200)) as client:
            blocked = client.post("/api/v1/auth/login", json={"email": email, "password": "bad-password"})
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) > 0
    finally:
        with SessionLocal() as db:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket_hash.in_(keys)))
            db.commit()


def test_login_fails_closed_when_rate_limit_storage_unavailable(monkeypatch) -> None:
    import app.services.rate_limiting as limiter

    def unavailable():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(limiter, "SessionLocal", unavailable)
    api = FastAPI()
    api.include_router(api_router)
    with TestClient(api, client=("198.51.100.102", 50300)) as client:
        response = client.post("/api/v1/auth/login", json={
            "email": f"failclosed-{uuid4().hex}@example.com", "password": "bad-password"
        })
    assert response.status_code == 503
    assert "database unavailable" not in response.text


def test_mysql_parallel_registration_attempts_are_bounded() -> None:
    ip = f"198.51.100.{uuid4().int % 200 + 1}"
    key = _key("registration_ip", ip)
    allowed = 0
    blocked = 0

    def attempt() -> str:
        with SessionLocal() as db:
            try:
                admit_registration(db, ip)
                return "allowed"
            except HTTPException as exc:
                assert exc.status_code == 429
                assert int(exc.headers["Retry-After"]) > 0
                return "blocked"

    try:
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(attempt) for _ in range(20)]
            for future in as_completed(futures):
                if future.result() == "allowed":
                    allowed += 1
                else:
                    blocked += 1
        assert allowed == settings.registration_ip_limit
        assert blocked == 20 - settings.registration_ip_limit
    finally:
        with SessionLocal() as db:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket_hash == key))
            db.commit()
