"""Shared fixed-window authentication rate-limit counters."""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, LargeBinary, PrimaryKeyConstraint, String, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RateLimitCounter(Base):
    __tablename__ = "auth_rate_limit_counters"
    __table_args__ = (
        PrimaryKeyConstraint("bucket_hash", name="pk_auth_rate_limit_counters"),
        Index("ix_auth_rate_limit_expiry", "expires_at"),
    )

    bucket_hash: Mapped[bytes] = mapped_column(LargeBinary(32).with_variant(mysql.BINARY(32), "mysql"))
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=False)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=False)
