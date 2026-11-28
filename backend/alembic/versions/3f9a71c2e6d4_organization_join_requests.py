"""Add shareable organization codes and join requests."""
from __future__ import annotations

import secrets
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "3f9a71c2e6d4"
down_revision: Union[str, None] = "0f6a1d2c4b90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _new_code(used: set[str]) -> str:
    for _ in range(100):
        code = "TM-" + "".join(secrets.choice(_ALPHABET) for _ in range(12))
        if code not in used:
            used.add(code)
            return code
    raise RuntimeError("Could not generate a unique organization code during migration")


def upgrade() -> None:
    op.add_column("organizations", sa.Column("join_code", sa.String(length=15), nullable=True))
    op.add_column("organizations", sa.Column("allow_join_requests", sa.Boolean(), server_default=sa.text("1"), nullable=False))

    connection = op.get_bind()
    used: set[str] = set()
    organization_ids = connection.execute(sa.text("SELECT id FROM organizations ORDER BY id")).scalars()
    for organization_id in organization_ids:
        code = _new_code(used)
        connection.execute(
            sa.text("UPDATE organizations SET join_code = :code WHERE id = :organization_id"),
            {"code": code, "organization_id": organization_id},
        )
    op.alter_column("organizations", "join_code", existing_type=sa.String(length=15), nullable=False)
    op.create_unique_constraint("uq_organizations_join_code", "organizations", ["join_code"])

    op.create_table(
        "organization_join_requests",
        sa.Column("id", mysql.BINARY(length=16), nullable=False),
        sa.Column("organization_id", mysql.BINARY(length=16), nullable=False),
        sa.Column("user_id", mysql.BINARY(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column(
            "pending_user_id", mysql.BINARY(length=16),
            sa.Computed("CASE WHEN status = 'pending' THEN user_id ELSE NULL END", persisted=True),
            nullable=True,
        ),
        sa.Column("requested_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"),
                  server_default=sa.text("CURRENT_TIMESTAMP(6)"), nullable=False),
        sa.Column("reviewed_by", mysql.BINARY(length=16), nullable=True),
        sa.Column("reviewed_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=True),
        sa.CheckConstraint("status IN ('pending','approved','rejected','cancelled')", name="ck_join_requests_status"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "pending_user_id", name="uq_join_requests_pending_user"),
    )
    op.create_index("ix_join_requests_org_status_requested", "organization_join_requests",
                    ["organization_id", "status", "requested_at"])
    op.create_index("ix_join_requests_user_status_requested", "organization_join_requests",
                    ["user_id", "status", "requested_at"])


def downgrade() -> None:
    op.drop_index("ix_join_requests_user_status_requested", table_name="organization_join_requests")
    op.drop_index("ix_join_requests_org_status_requested", table_name="organization_join_requests")
    op.drop_table("organization_join_requests")
    op.drop_constraint("uq_organizations_join_code", "organizations", type_="unique")
    op.drop_column("organizations", "allow_join_requests")
    op.drop_column("organizations", "join_code")
