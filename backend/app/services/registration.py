"""User registration orchestration and email normalization."""

import logging

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.user import User, UserStatus
from app.repositories import users as user_repository
from app.schemas.auth import UserRegistrationRequest
from app.services.passwords import hash_password

logger = logging.getLogger(__name__)


class DuplicateEmailError(Exception):
    """Raised when a normalized email is already registered."""


class RegistrationStorageError(Exception):
    """Raised when registration persistence fails without exposing DB details."""


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def register_user(db: Session, request: UserRegistrationRequest) -> User:
    normalized_email = normalize_email(str(request.email))
    if user_repository.get_by_normalized_email(db, normalized_email) is not None:
        raise DuplicateEmailError

    user = User(
        full_name=request.full_name,
        email=str(request.email),
        normalized_email=normalized_email,
        password_hash=hash_password(request.password.get_secret_value()),
        status=UserStatus.ACTIVE.value,
    )

    try:
        user_repository.add_user(db, user)
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        # Handles the concurrent-insert race without returning database internals.
        if user_repository.get_by_normalized_email(db, normalized_email) is not None:
            raise DuplicateEmailError from None
        logger.error("User registration failed due to a database integrity constraint")
        raise RegistrationStorageError from None
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("User registration database operation failed (%s)", type(exc).__name__)
        raise RegistrationStorageError from None

    return user
