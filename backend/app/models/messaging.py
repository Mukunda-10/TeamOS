"""Private conversations, memberships and messages."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_conversations_org_id"),
        CheckConstraint("kind IN ('channel','direct')", name="ck_conversations_kind"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_conversations_org_kind_private", "organization_id", "kind", "is_private"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class ConversationMembership(Base):
    __tablename__ = "conversation_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_conversation_memberships_org_id"),
        UniqueConstraint("organization_id", "conversation_id", "organization_membership_id", name="uq_conversation_memberships_conversation_member"),
        CheckConstraint("status IN ('active','removed')", name="ck_conversation_memberships_status"),
        ForeignKeyConstraint(["organization_id", "conversation_id"], ["conversations.organization_id", "conversations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_conversation_memberships_org_member", "organization_id", "organization_membership_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    conversation_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_messages_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "conversation_id"], ["conversations.organization_id", "conversations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "author_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_messages_org_conversation_created", "organization_id", "conversation_id", "created_at"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    conversation_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    author_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    edited_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class WebSocketOutboxEvent(Base):
    """Durable message event to fan out across API instances via MySQL polling."""
    __tablename__ = "websocket_outbox_events"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "message_id"],
            ["messages.organization_id", "messages.id"], ondelete="RESTRICT"),
        Index("ix_ws_outbox_expiry", "expires_at"),
        Index("ix_ws_outbox_conversation_id", "organization_id", "conversation_id", "id"),
          # MySQL created this FK-supporting index implicitly; declare it so
          # Alembic's metadata matches the live schema without a migration.
          Index("organization_id_2", "organization_id", "message_id").ddl_if(dialect="mysql"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
                                    primary_key=True, autoincrement=True)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    conversation_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    message_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, default="message.created",
                                             server_default="message.created")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    expires_at: Mapped[datetime] = mapped_column(_dt(), nullable=False)


class WebSocketOutboxConsumer(Base):
    """Leased API instance identity for durable outbox acknowledgements."""
    __tablename__ = "websocket_outbox_consumers"
    __table_args__ = (Index("ix_ws_outbox_consumer_seen", "last_seen_at"),)
    consumer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(_dt(), nullable=False,
        server_default=CurrentTimestamp6())


class WebSocketOutboxAcknowledgement(Base):
    """Per-consumer acknowledgement; duplicate acknowledgements are idempotent."""
    __tablename__ = "websocket_outbox_acknowledgements"
    __table_args__ = (
        ForeignKeyConstraint(["consumer_id"], ["websocket_outbox_consumers.consumer_id"],
            ondelete="CASCADE"),
        ForeignKeyConstraint(["event_id"], ["websocket_outbox_events.id"], ondelete="CASCADE"),
        Index("ix_ws_outbox_ack_event", "event_id"),
    )
    consumer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
        primary_key=True)
    acked_at: Mapped[datetime] = mapped_column(_dt(), nullable=False,
        server_default=CurrentTimestamp6())
