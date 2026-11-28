"""JWT access-token creation and validation using configured HS256 key rotation."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import PyJWTError

from app.core.config import settings


class TokenConfigurationError(Exception):
    """Raised when signing-key configuration is missing or inconsistent."""


class InvalidAccessToken(Exception):
    """Raised for malformed, expired, incorrectly signed, or wrong-type tokens."""


@dataclass(frozen=True)
class AccessClaims:
    user_id: UUID
    session_id: UUID


def access_token_lifetime_seconds() -> int:
    return settings.access_token_minutes * 60


def _active_signing_key() -> tuple[str, str]:
    key_id = settings.jwt_active_key_id
    key = settings.jwt_signing_keys.get(key_id)
    if not key or len(key.encode("utf-8")) < 32:
        raise TokenConfigurationError("JWT signing key configuration is unavailable")
    return key_id, key


def validate_signing_configuration() -> None:
    """Fail before creating or rotating a session if JWT signing is unavailable."""
    _active_signing_key()


def create_access_token(user_id: UUID, session_id: UUID) -> str:
    key_id, key = _active_signing_key()
    issued_at = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.access_token_minutes),
        "jti": str(uuid4()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "typ": "access",
    }
    return jwt.encode(
        payload,
        key,
        algorithm=settings.jwt_algorithm,
        headers={"kid": key_id},
    )


def decode_access_token(token: str) -> AccessClaims:
    try:
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        if not isinstance(key_id, str):
            raise InvalidAccessToken
        key = settings.jwt_signing_keys.get(key_id)
        if key is None:
            raise InvalidAccessToken
        claims = jwt.decode(
            token,
            key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["sub", "sid", "iat", "exp", "jti", "iss", "aud", "typ"],
            },
        )
        if claims.get("typ") != "access":
            raise InvalidAccessToken
        return AccessClaims(
            user_id=UUID(claims["sub"]),
            session_id=UUID(claims["sid"]),
        )
    except (PyJWTError, ValueError, TypeError, KeyError):
        raise InvalidAccessToken from None
