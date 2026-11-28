"""Cookie delivery and safe clearing for refresh and CSRF tokens."""

from datetime import datetime, timezone

from starlette.responses import Response

from app.core.config import settings


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    expires_at: datetime,
) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    max_age = max(0, int((expires_at - now).total_seconds()))
    common = {
        "max_age": max_age,
        "path": settings.auth_cookie_path,
        "domain": settings.auth_cookie_domain or None,
        "secure": settings.auth_cookie_secure,
        "samesite": settings.auth_cookie_samesite,
    }
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        **common,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        **common,
    )
    response.set_cookie(
        key=settings.websocket_access_cookie_name,
        value=access_token,
        httponly=True,
        max_age=min(max_age, settings.access_token_minutes * 60),
        path="/api/v1/ws",
        domain=settings.auth_cookie_domain or None,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
    )


def clear_auth_cookies(response: Response) -> None:
    common = {
        "path": settings.auth_cookie_path,
        "domain": settings.auth_cookie_domain or None,
        "secure": settings.auth_cookie_secure,
        "samesite": settings.auth_cookie_samesite,
    }
    response.delete_cookie(key=settings.refresh_cookie_name, httponly=True, **common)
    response.delete_cookie(key=settings.csrf_cookie_name, httponly=False, **common)
    response.delete_cookie(key=settings.websocket_access_cookie_name, httponly=True,
        path="/api/v1/ws", domain=settings.auth_cookie_domain or None,
        secure=settings.auth_cookie_secure, samesite=settings.auth_cookie_samesite)
