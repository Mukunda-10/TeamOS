"""Add shared authentication rate-limit ledger."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "c12a4e8f96d1"
down_revision: Union[str, None] = "9ddfae552ae3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auth_rate_limit_counters",
        sa.Column("bucket_hash", mysql.BINARY(32), nullable=False),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("window_start", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("bucket_hash", name="pk_auth_rate_limit_counters"),
    )
    op.create_index("ix_auth_rate_limit_expiry", "auth_rate_limit_counters", ["expires_at"])


def downgrade() -> None:
    # Destructive to throttle history. Only use on an empty/disposable deployment.
    op.drop_index("ix_auth_rate_limit_expiry", table_name="auth_rate_limit_counters")
    op.drop_table("auth_rate_limit_counters")
