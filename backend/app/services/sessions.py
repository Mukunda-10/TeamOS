"""Opaque refresh-token session creation, rotation, reuse detection, and revocation."""

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.auth_session import AuthSession, RefreshTokenHistory
from app.models.user import User, UserStatus
from app.services.csrf import hash_csrf_token, new_csrf_token

logger = logging.getLogger(__name__)


class InvalidRefreshToken(Exception):
    """Raised for an unknown, expired, revoked, or inactive-user refresh session."""


class RefreshTokenReuseDetected(Exception):
    """Raised after revoking a session whose rotated token was presented again."""


class SessionCsrfMismatch(Exception):
    """Raised when a matching double-submit token is not the session's current token."""


class SessionStorageError(Exception):
    """Raised when session persistence fails without exposing database details."""


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_refresh_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def _new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def create_session(db: Session, user: User) -> tuple[AuthSession, str, str]:
    now = utc_now_naive()
    refresh_token = _new_refresh_token()
    csrf_token = new_csrf_token()
    session = AuthSession(
        user_id=user.id,
        current_refresh_hash=hash_refresh_token(refresh_token),
        csrf_token_hash=hash_csrf_token(csrf_token),
        last_used_at=now,
        expires_at=now + timedelta(days=settings.refresh_token_days),
    )
    try:
        db.add(session)
        db.commit()
        db.refresh(session)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Authentication session creation failed (%s)", type(exc).__name__)
        raise SessionStorageError from None
    return session, refresh_token, csrf_token


def rotate_refresh_token(
    db: Session,
    raw_token: str,
    csrf_token: str,
) -> tuple[AuthSession, str, str]:
    old_hash = hash_refresh_token(raw_token)
    try:
        session = db.scalar(
            select(AuthSession)
            .where(AuthSession.current_refresh_hash == old_hash)
            .with_for_update()
        )
        if session is None:
            history = db.scalar(
                select(RefreshTokenHistory)
                .where(RefreshTokenHistory.token_hash == old_hash)
                .with_for_update()
            )
            if history is not None:
                prior_session = db.scalar(
                    select(AuthSession)
                    .where(AuthSession.id == history.auth_session_id)
                    .with_for_update()
                )
                if prior_session is not None and prior_session.revoked_at is None:
                    prior_session.revoked_at = utc_now_naive()
                    prior_session.revoke_reason = "reuse"
                    db.commit()
                    raise RefreshTokenReuseDetected
            db.rollback()
            raise InvalidRefreshToken

        now = utc_now_naive()
        if session.revoked_at is not None:
            db.rollback()
            raise InvalidRefreshToken
        if session.expires_at <= now:
            session.revoked_at = now
            session.revoke_reason = "expired"
            db.commit()
            raise InvalidRefreshToken

        user = db.get(User, session.user_id)
        if user is None or user.status != UserStatus.ACTIVE.value:
            session.revoked_at = now
            session.revoke_reason = "account_inactive"
            db.commit()
            raise InvalidRefreshToken

        submitted_csrf_hash = hash_csrf_token(csrf_token)
        if not hmac.compare_digest(session.csrf_token_hash, submitted_csrf_hash):
            db.rollback()
            raise SessionCsrfMismatch

        new_refresh = _new_refresh_token()
        new_csrf = new_csrf_token()
        db.add(
            RefreshTokenHistory(
                auth_session_id=session.id,
                token_hash=old_hash,
                issued_at=session.last_used_at,
                consumed_at=now,
            )
        )
        session.current_refresh_hash = hash_refresh_token(new_refresh)
        session.csrf_token_hash = hash_csrf_token(new_csrf)
        session.last_used_at = now
        db.commit()
        db.refresh(session)
        return session, new_refresh, new_csrf
    except (InvalidRefreshToken, RefreshTokenReuseDetected, SessionCsrfMismatch):
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Refresh-token operation failed (%s)", type(exc).__name__)
        raise SessionStorageError from None


def revoke_session(
    db: Session,
    raw_token: str | None,
    csrf_token: str,
) -> None:
    if not raw_token:
        return

    token_hash = hash_refresh_token(raw_token)
    try:
        session = db.scalar(
            select(AuthSession)
            .where(AuthSession.current_refresh_hash == token_hash)
            .with_for_update()
        )
        if session is not None:
            if not hmac.compare_digest(session.csrf_token_hash, hash_csrf_token(csrf_token)):
                db.rollback()
                raise SessionCsrfMismatch
            if session.revoked_at is None:
                session.revoked_at = utc_now_naive()
                session.revoke_reason = "logout"
                db.commit()
            else:
                db.rollback()
            return

        history = db.scalar(
            select(RefreshTokenHistory)
            .where(RefreshTokenHistory.token_hash == token_hash)
            .with_for_update()
        )
        if history is not None:
            prior_session = db.scalar(
                select(AuthSession)
                .where(AuthSession.id == history.auth_session_id)
                .with_for_update()
            )
            if prior_session is not None and prior_session.revoked_at is None:
                prior_session.revoked_at = utc_now_naive()
                prior_session.revoke_reason = "reuse"
                db.commit()
                return
        db.rollback()
    except SessionCsrfMismatch:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Session revocation failed (%s)", type(exc).__name__)
        raise SessionStorageError from None
