"""Add leased per-instance acknowledgements for the WebSocket outbox.

Revision ID: 0f6a1d2c4b90
Revises: fd0bce83dde2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "0f6a1d2c4b90"
down_revision: Union[str, None] = "fd0bce83dde2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "websocket_outbox_consumers",
        sa.Column("consumer_id", sa.String(length=64), nullable=False),
        sa.Column("last_seen_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"),
                  server_default=sa.text("CURRENT_TIMESTAMP(6)"), nullable=False),
        sa.PrimaryKeyConstraint("consumer_id"),
    )
    op.create_index("ix_ws_outbox_consumer_seen", "websocket_outbox_consumers",
                    ["last_seen_at"], unique=False)
    op.create_table(
        "websocket_outbox_acknowledgements",
        sa.Column("consumer_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
                  nullable=False),
        sa.Column("acked_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"),
                  server_default=sa.text("CURRENT_TIMESTAMP(6)"), nullable=False),
        sa.ForeignKeyConstraint(["consumer_id"], ["websocket_outbox_consumers.consumer_id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["websocket_outbox_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("consumer_id", "event_id"),
    )
    op.create_index("ix_ws_outbox_ack_event", "websocket_outbox_acknowledgements",
                    ["event_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ws_outbox_ack_event", table_name="websocket_outbox_acknowledgements")
    op.drop_table("websocket_outbox_acknowledgements")
    op.drop_index("ix_ws_outbox_consumer_seen", table_name="websocket_outbox_consumers")
    op.drop_table("websocket_outbox_consumers")
