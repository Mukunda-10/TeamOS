"""MySQL shared, row-locked fixed-window rate ledger for authentication."""

import hashlib
import hmac
import ipaddress
import logging
import random
import time
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.rate_limit import RateLimitCounter
from app.services.registration import normalize_email

logger = logging.getLogger(__name__)
MAX_DEADLOCK_RETRIES = 3


class RateLimitStorageError(Exception):
    """Rate limiting failed closed because its shared ledger was unavailable."""


def client_ip(peer_ip: str | None, forwarded_for: str | None = None) -> str:
    """Use forwarded-for only when the immediate peer is explicitly trusted."""
    peer = peer_ip or "unknown"
    if peer in settings.trusted_proxy_ip_list and forwarded_for:
        chain = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        chain.append(peer)
        while len(chain) > 1 and chain[-1] in settings.trusted_proxy_ip_list:
            chain.pop()
        peer = chain[-1]
    try:
        return ipaddress.ip_address(peer).compressed
    except ValueError:
        return "unknown"


def _key(scope: str, *identifiers: str) -> bytes:
    secret = settings.auth_rate_limit_hash_key
    if not secret:
        # Development can use the configured JWT key; production requires the
        # independent stable hash key so key rotation cannot reset the ledger.
        secret = settings.jwt_signing_keys.get(settings.jwt_active_key_id, "")
    if len(secret.encode("utf-8")) < 32:
        raise RateLimitStorageError("rate-limit hash key is unavailable")
    message = "\0".join((scope, *identifiers)).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()


def _window(now: datetime) -> tuple[datetime, datetime, int]:
    seconds = settings.auth_rate_limit_window_minutes * 60
    epoch = int(now.timestamp())
    start = datetime.fromtimestamp(epoch // seconds * seconds, timezone.utc).replace(tzinfo=None)
    end = start + timedelta(seconds=seconds)
    return start, end, max(1, int((end - now.replace(tzinfo=None)).total_seconds()))


class LoginAttempt(AbstractContextManager["LoginAttempt"]):
    """Holds sorted MySQL row locks through verification and outcome recording."""

    def __init__(self, email: str, ip: str, session_factory=None) -> None:
        normalized = normalize_email(email)
        self.rows = sorted([
            (_key("login_ip", ip), "login_ip", settings.login_ip_limit),
            (_key("login_email_ip", normalized, ip), "login_email_ip", settings.login_email_ip_limit),
        ], key=lambda row: row[0])
        self.db: Session | None = None
        self.session_factory = session_factory or SessionLocal
        self.locked: list[RateLimitCounter] = []
        self.window_start: datetime | None = None
        self.window_end: datetime | None = None

    def __enter__(self) -> "LoginAttempt":
        now = datetime.now(timezone.utc)
        self.window_start, self.window_end, retry_after = _window(now)
        for attempt in range(MAX_DEADLOCK_RETRIES):
            try:
                self.db = self.session_factory()
                # Opportunistic bounded cleanup uses the indexed expiry column.
                self.db.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < now.replace(tzinfo=None)))
                table = RateLimitCounter.__table__
                for key, scope, _limit in self.rows:
                    values = dict(
                        bucket_hash=key, scope=scope, window_start=self.window_start,
                        failure_count=0, attempt_count=0, expires_at=self.window_end,
                    )
                    if self.db.get_bind().dialect.name == "mysql":
                        stmt = mysql_insert(table).values(**values).on_duplicate_key_update(bucket_hash=table.c.bucket_hash)
                    else:
                        stmt = sqlite_insert(table).values(**values).on_conflict_do_nothing(index_elements=[table.c.bucket_hash])
                    self.db.execute(stmt)
                self.db.flush()
                self.locked = []
                for key, _scope, _limit in self.rows:
                    row = self.db.scalar(select(RateLimitCounter).where(
                        RateLimitCounter.bucket_hash == key
                    ).with_for_update())
                    if row is None:
                        raise SQLAlchemyError("rate ledger row missing")
                    if row.window_start != self.window_start:
                        row.window_start = self.window_start
                        row.failure_count = 0
                        row.attempt_count = 0
                    row.expires_at = self.window_end
                    self.locked.append(row)
                for (_, _scope, limit), row in zip(self.rows, self.locked):
                    if row.failure_count >= limit:
                        self.db.rollback()
                        self.db.close()
                        self.db = None
                        raise HTTPException(429, "Too many attempts. Try again later.",
                                            headers={"Retry-After": str(retry_after)})
                return self
            except HTTPException:
                raise
            except OperationalError as exc:
                self.db.rollback()
                self.db.close()
                self.db = None
                if _is_deadlock(exc) and attempt + 1 < MAX_DEADLOCK_RETRIES:
                    time.sleep((0.015 * (2 ** attempt)) + random.uniform(0, 0.015))
                    continue
                logger.error("Authentication rate ledger unavailable (%s)", type(exc).__name__)
                raise RateLimitStorageError from None
            except Exception as exc:
                if self.db is not None:
                    self.db.rollback()
                    self.db.close()
                    self.db = None
                logger.error("Authentication rate ledger unavailable (%s)", type(exc).__name__)
                raise RateLimitStorageError from None
        raise RateLimitStorageError

    def failed(self) -> None:
        self._finish(success=False)

    def succeeded(self) -> None:
        self._finish(success=True)

    def _finish(self, success: bool) -> None:
        if self.db is None:
            raise RateLimitStorageError
        try:
            for (_key_bytes, _scope, _limit), row in zip(self.rows, self.locked):
                row.failure_count = 0 if success else row.failure_count + 1
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            logger.error("Authentication rate ledger write failed (%s)", type(exc).__name__)
            raise RateLimitStorageError from None
        finally:
            self.db.close()
            self.db = None

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self.db is not None:
            self.db.rollback()
            self.db.close()
            self.db = None
        return False


def _is_deadlock(exc: OperationalError) -> bool:
    code = getattr(exc.orig, "args", (None,))[0]
    return code in {1205, 1213}


def begin_login(email: str, ip: str, session_factory=None) -> LoginAttempt:
    return LoginAttempt(email, ip, session_factory)


def admit_registration(db: Session, ip: str) -> None:
    key = _key("registration_ip", ip)
    now = datetime.now(timezone.utc)
    start, end, retry_after = _window(now)
    table = RateLimitCounter.__table__
    for attempt in range(MAX_DEADLOCK_RETRIES):
        try:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < now.replace(tzinfo=None)))
            values = dict(bucket_hash=key, scope="registration_ip", window_start=start,
                          failure_count=0, attempt_count=1, expires_at=end)
            if db.get_bind().dialect.name == "mysql":
                stmt = mysql_insert(table).values(**values).on_duplicate_key_update(
                    attempt_count=table.c.attempt_count + 1, expires_at=end)
            else:
                stmt = sqlite_insert(table).values(**values).on_conflict_do_update(
                    index_elements=[table.c.bucket_hash],
                    set_={"attempt_count": table.c.attempt_count + 1, "expires_at": end})
            db.execute(stmt)
            db.flush()
            row = db.scalar(select(RateLimitCounter).where(
                RateLimitCounter.bucket_hash == key).with_for_update())
            if row is None:
                raise SQLAlchemyError("rate ledger row missing")
            if row.window_start != start:
                row.window_start, row.attempt_count = start, 1
            if row.attempt_count > settings.registration_ip_limit:
                db.rollback()
                raise HTTPException(429, "Too many attempts. Try again later.",
                                    headers={"Retry-After": str(retry_after)})
            db.commit()
            return
        except HTTPException:
            raise
        except OperationalError as exc:
            db.rollback()
            if _is_deadlock(exc) and attempt + 1 < MAX_DEADLOCK_RETRIES:
                time.sleep((0.015 * (2 ** attempt)) + random.uniform(0, 0.015))
                continue
            logger.error("Registration rate ledger unavailable (%s)", type(exc).__name__)
            raise RateLimitStorageError from None


def admit_shared_attempts(db: Session, limits: list[tuple[str, str, int]]) -> None:
    """Atomically increment one or more shared, HMAC-keyed MySQL buckets.

    `identifier` values (such as client IPs or user UUIDs) are never persisted;
    only the keyed digest is stored. Lock ordering is stable across requests.
    """
    now = datetime.now(timezone.utc)
    start, end, retry_after = _window(now)
    keyed = sorted(((_key(scope, identifier), scope, limit) for scope, identifier, limit in limits), key=lambda item: item[0])
    if not keyed:
        return
    table = RateLimitCounter.__table__
    for attempt in range(MAX_DEADLOCK_RETRIES):
        try:
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < now.replace(tzinfo=None)))
            for key, scope, _limit in keyed:
                values = dict(bucket_hash=key, scope=scope, window_start=start,
                              failure_count=0, attempt_count=1, expires_at=end)
                if db.get_bind().dialect.name == "mysql":
                    statement = mysql_insert(table).values(**values).on_duplicate_key_update(
                        attempt_count=table.c.attempt_count + 1, expires_at=end,
                    )
                else:
                    statement = sqlite_insert(table).values(**values).on_conflict_do_update(
                        index_elements=[table.c.bucket_hash],
                        set_={"attempt_count": table.c.attempt_count + 1, "expires_at": end},
                    )
                db.execute(statement)
            db.flush()
            rows = []
            for key, _scope, _limit in keyed:
                row = db.scalar(select(RateLimitCounter).where(
                    RateLimitCounter.bucket_hash == key).with_for_update())
                if row is None:
                    raise SQLAlchemyError("rate ledger row missing")
                if row.window_start != start:
                    row.window_start, row.attempt_count = start, 1
                row.expires_at = end
                rows.append(row)
            exceeded = any(row.attempt_count > limit for (_, _, limit), row in zip(keyed, rows))
            if exceeded:
                db.rollback()
                raise HTTPException(429, "Too many attempts. Try again later.",
                                    headers={"Retry-After": str(retry_after)})
            db.commit()
            return
        except HTTPException:
            raise
        except OperationalError as exc:
            db.rollback()
            if _is_deadlock(exc) and attempt + 1 < MAX_DEADLOCK_RETRIES:
                time.sleep((0.015 * (2 ** attempt)) + random.uniform(0, 0.015))
                continue
            logger.error("Organization request rate ledger unavailable (%s)", type(exc).__name__)
            raise RateLimitStorageError from None
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error("Organization request rate ledger unavailable (%s)", type(exc).__name__)
            raise RateLimitStorageError from None
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error("Registration rate ledger unavailable (%s)", type(exc).__name__)
            raise RateLimitStorageError from None
