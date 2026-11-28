"""Origin and session-bound double-submit CSRF protection."""

import hashlib
import hmac
import secrets

from app.core.config import settings


class CsrfValidationError(Exception):
    """Raised when request origin or CSRF proof is invalid."""


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def hash_csrf_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def require_allowed_origin(origin: str | None) -> None:
    if origin is None or origin not in settings.cors_origin_list:
        raise CsrfValidationError


def require_csrf_pair(cookie_token: str | None, header_token: str | None) -> str:
    if not cookie_token or not header_token:
        raise CsrfValidationError
    if not hmac.compare_digest(cookie_token, header_token):
        raise CsrfValidationError
    return cookie_token
