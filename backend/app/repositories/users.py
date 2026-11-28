"""Persistence operations for global user identities."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


def get_by_normalized_email(db: Session, normalized_email: str) -> User | None:
    return db.scalar(select(User).where(User.normalized_email == normalized_email))


def add_user(db: Session, user: User) -> None:
    db.add(user)
    db.flush()
