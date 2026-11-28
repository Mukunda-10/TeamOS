"""Credential verification and server-side login session creation."""

import secrets

from sqlalchemy.orm import Session

from app.models.auth_session import AuthSession
from app.models.user import User, UserStatus
from app.repositories import users as user_repository
from app.schemas.auth import LoginRequest
from app.services.passwords import hash_password, verify_password
from app.services.sessions import create_session
from app.services.registration import normalize_email


class InvalidCredentials(Exception):
    """Raised with one generic outcome for unknown, invalid, or inactive accounts."""


# A process-local random dummy hash keeps unknown-account login attempts on the
# same Argon2 verification path without embedding or persisting a fallback secret.
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def authenticate_user(
    db: Session,
    request: LoginRequest,
) -> tuple[User, AuthSession, str, str]:
    user = user_repository.get_by_normalized_email(db, normalize_email(str(request.email)))
    candidate_hash = (
        user.password_hash
        if user is not None and user.password_hash is not None
        else _DUMMY_PASSWORD_HASH
    )
    password_valid = verify_password(request.password.get_secret_value(), candidate_hash)
    if (
        user is None
        or not password_valid
        or user.status != UserStatus.ACTIVE.value
    ):
        raise InvalidCredentials

    session, refresh_token, csrf_token = create_session(db, user)
    return user, session, refresh_token, csrf_token
