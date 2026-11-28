"""Public authentication-related routes available before login is implemented."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.config import settings
from app.core.database import get_db
from app.schemas.auth import (
    AccessTokenResponse,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    UserRegistrationRequest,
    UserResponse,
)
from app.services.auth_cookies import clear_auth_cookies, set_auth_cookies
from app.services.authentication import InvalidCredentials, authenticate_user
from app.services.csrf import CsrfValidationError, require_allowed_origin, require_csrf_pair
from app.services.jwt_tokens import (
    TokenConfigurationError,
    access_token_lifetime_seconds,
    create_access_token,
    validate_signing_configuration,
)
from app.services.registration import (
    DuplicateEmailError,
    RegistrationStorageError,
    register_user,
)
from app.services.sessions import (
    InvalidRefreshToken,
    RefreshTokenReuseDetected,
    SessionCsrfMismatch,
    SessionStorageError,
    revoke_session,
    rotate_refresh_token,
)
from app.services.rate_limiting import (
    RateLimitStorageError, admit_registration, begin_login, client_ip,
)
from app.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["authentication"])


def _unauthorized(detail: str = "Invalid or expired credentials.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
    )


def _csrf_for_request(request: Request) -> str:
    try:
        require_allowed_origin(request.headers.get("origin"))
        return require_csrf_pair(
            request.cookies.get(settings.csrf_cookie_name),
            request.headers.get(settings.csrf_header_name),
        )
    except CsrfValidationError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin or CSRF validation failed.",
        ) from None


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "An account with this email already exists."},
    },
)
def register(
    request: UserRegistrationRequest,
    http_request: Request,
    db: Session = Depends(get_db),
) -> UserResponse:
    try:
        ip = client_ip(http_request.client.host if http_request.client else None,
                       http_request.headers.get("x-forwarded-for"))
        admit_registration(db, ip)
        user = register_user(db, request)
    except DuplicateEmailError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None
    except RegistrationStorageError:
        logger.error("User registration could not be completed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register user.",
        ) from None
    except RateLimitStorageError:
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.") from None
    return UserResponse.model_validate(user)


@router.post("/login", response_model=LoginResponse)
def login(
    request: LoginRequest,
    response: Response,
    http_request: Request,
    db: Session = Depends(get_db),
) -> LoginResponse:
    ip = client_ip(http_request.client.host if http_request.client else None,
                   http_request.headers.get("x-forwarded-for"))
    limiter = begin_login(str(request.email), ip)
    try:
        with limiter:
            try:
                validate_signing_configuration()
                user, session, refresh_token, csrf_token = authenticate_user(db, request)
            except InvalidCredentials:
                limiter.failed()
                raise
            limiter.succeeded()
            access_token = create_access_token(user.id, session.id)
    except InvalidCredentials:
        raise _unauthorized("Invalid email or password.") from None
    except TokenConfigurationError:
        logger.error("JWT signing configuration is unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None
    except SessionStorageError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None
    except RateLimitStorageError:
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.") from None
    except SQLAlchemyError as exc:
        logger.error("Credential lookup failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None

    set_auth_cookies(response, access_token, refresh_token, csrf_token, session.expires_at)
    return LoginResponse(
        access_token=access_token,
        expires_in=access_token_lifetime_seconds(),
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=AccessTokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AccessTokenResponse:
    csrf_token = _csrf_for_request(request)
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        clear_auth_cookies(response)
        raise _unauthorized()

    try:
        validate_signing_configuration()
        session, next_refresh, next_csrf = rotate_refresh_token(db, raw_refresh, csrf_token)
        access_token = create_access_token(session.user_id, session.id)
    except (InvalidRefreshToken, RefreshTokenReuseDetected):
        clear_auth_cookies(response)
        raise _unauthorized() from None
    except SessionCsrfMismatch:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin or CSRF validation failed.",
        ) from None
    except (SessionStorageError, TokenConfigurationError):
        logger.error("Refresh operation could not be completed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None

    set_auth_cookies(response, access_token, next_refresh, next_csrf, session.expires_at)
    return AccessTokenResponse(
        access_token=access_token,
        expires_in=access_token_lifetime_seconds(),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    csrf_token = _csrf_for_request(request)
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    try:
        revoke_session(db, raw_refresh, csrf_token)
    except SessionCsrfMismatch:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin or CSRF validation failed.",
        ) from None
    except SessionStorageError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None
    clear_auth_cookies(response)
    return LogoutResponse()


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_active_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
