"""Default project-associated tasks to project-member read visibility.

Revision ID: 6d2b94f8c1a7
Revises: 3f9a71c2e6d4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "6d2b94f8c1a7"
down_revision: Union[str, None] = "3f9a71c2e6d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "tasks", "inherit_project_access",
        existing_type=sa.Boolean(), existing_nullable=False,
        server_default=sa.text("1"),
    )


def downgrade() -> None:
    op.alter_column(
        "tasks", "inherit_project_access",
        existing_type=sa.Boolean(), existing_nullable=False,
        server_default=sa.text("0"),
    )
