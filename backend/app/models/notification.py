"""Recipient-scoped notifications; target IDs remain polymorphic and permission checked."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import DateTime, ForeignKeyConstraint, Index, JSON, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_notifications_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "recipient_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "actor_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_notifications_recipient_created", "organization_id", "recipient_membership_id", "created_at"),
        Index("ix_notifications_recipient_unread", "organization_id", "recipient_membership_id", "read_at"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    recipient_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    actor_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    notification_type: Mapped[str] = mapped_column(String(120), nullable=False)
    target_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
