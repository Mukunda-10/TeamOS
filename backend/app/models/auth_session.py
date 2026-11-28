"""Revocable refresh-token sessions and consumed-token history."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.user import CurrentTimestamp6, UTCDateTime, UUIDBinary

Hash32 = LargeBinary(32).with_variant(mysql.BINARY(32), "mysql")


class AuthSession(Base):
    """One refresh-token family/device session; the primary key is JWT `sid`."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        UniqueConstraint("current_refresh_hash", name="uq_auth_sessions_current_refresh_hash"),
        Index("ix_auth_sessions_user_revoked", "user_id", "revoked_at"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    current_refresh_hash: Mapped[bytes] = mapped_column(Hash32, nullable=False)
    csrf_token_hash: Mapped[bytes] = mapped_column(Hash32, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        server_default=CurrentTimestamp6(),
    )
    last_used_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        server_default=CurrentTimestamp6(),
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)


class RefreshTokenHistory(Base):
    """Hash-only history used to detect reuse of rotated refresh tokens."""

    __tablename__ = "refresh_token_history"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_refresh_token_history_token_hash"),
        Index("ix_refresh_token_history_session_consumed", "auth_session_id", "consumed_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    auth_session_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("auth_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[bytes] = mapped_column(Hash32, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    consumed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
