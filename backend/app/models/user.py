"""Global user identity persistence model."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects import mysql
from sqlalchemy.dialects.mysql import BINARY
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.types import LargeBinary, TypeDecorator

from app.core.database import Base


class UUIDBinary(TypeDecorator[UUID]):
    """Store Python UUIDs as the schema's 16-byte binary identifier."""

    impl = LargeBinary(16)
    cache_ok = True

    def load_dialect_impl(self, dialect: Any):
        if dialect.name == "mysql":
            return dialect.type_descriptor(BINARY(16))
        return dialect.type_descriptor(LargeBinary(16))

    def process_bind_param(self, value: UUID | None, dialect: Any) -> bytes | None:
        if value is None:
            return None
        if not isinstance(value, UUID):
            value = UUID(str(value))
        return value.bytes

    def process_result_value(self, value: bytes | None, dialect: Any) -> UUID | None:
        if value is None:
            return None
        return UUID(bytes=bytes(value))


UTCDateTime = DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class CurrentTimestamp6(FunctionElement):
    """Compile to a portable UTC timestamp default at MySQL microsecond precision."""

    type = DateTime()
    inherit_cache = True


@compiles(CurrentTimestamp6, "mysql")
def _compile_mysql_timestamp(element, compiler, **kwargs):
    return "CURRENT_TIMESTAMP(6)"


@compiles(CurrentTimestamp6)
def _compile_generic_timestamp(element, compiler, **kwargs):
    return "CURRENT_TIMESTAMP"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    DEACTIVATED = "deactivated"


class User(Base):
    """A global person account, independent of organization membership."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("normalized_email", name="uq_users_normalized_email"),
        CheckConstraint(
            "status IN ('pending', 'active', 'deactivated')",
            name="ck_users_status",
        ),
        Index("ix_users_status", "status"),
        Index("ix_users_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    normalized_email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=UserStatus.ACTIVE.value,
        server_default=UserStatus.ACTIVE.value,
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        server_default=CurrentTimestamp6(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        server_default=CurrentTimestamp6(),
        onupdate=_utc_now_naive,
    )
