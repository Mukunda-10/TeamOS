"""Add original file metadata and ingestion status for uploaded documents."""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "b3a81d5e90c2"
down_revision: Union[str, None] = "6d2b94f8c1a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("original_filename", sa.String(255), nullable=True))
    op.add_column("documents", sa.Column("file_extension", sa.String(12), nullable=True))
    op.add_column("documents", sa.Column("mime_type", sa.String(100), nullable=True))
    op.add_column("documents", sa.Column("file_size_bytes", sa.BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=True))
    op.add_column("documents", sa.Column("file_storage_key", sa.String(1024), nullable=True))
    op.add_column("documents", sa.Column("processing_status", sa.String(24), nullable=False, server_default="ready"))
    op.create_check_constraint("ck_documents_processing_status", "documents",
        "processing_status IN ('uploaded','processing','ready','failed')")


def downgrade() -> None:
    # Removing these columns after uploads would orphan original files and lose
    # their names, sizes, detected types and processing state. Refuse that rollback.
    if context.is_offline_mode():
        raise RuntimeError("Document upload downgrade requires an online data-safety check.")
    uploaded_count = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM documents WHERE file_storage_key IS NOT NULL"
    )).scalar_one()
    if uploaded_count:
        raise RuntimeError("Cannot downgrade: uploaded document metadata exists.")
    op.drop_constraint("ck_documents_processing_status", "documents", type_="check")
    op.drop_column("documents", "processing_status")
    op.drop_column("documents", "file_storage_key")
    op.drop_column("documents", "file_size_bytes")
    op.drop_column("documents", "mime_type")
    op.drop_column("documents", "file_extension")
    op.drop_column("documents", "original_filename")
