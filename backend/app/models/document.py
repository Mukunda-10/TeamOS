"""Documents, explicit grants, and relational RAG chunk metadata."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Index, JSON, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_documents_org_id"),
        CheckConstraint("status IN ('active','archived')", name="ck_documents_status"),
        CheckConstraint("processing_status IN ('uploaded','processing','ready','failed')", name="ck_documents_processing_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "owner_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        Index("ix_documents_org_status", "organization_id", "status"),
        Index("ix_documents_org_project", "organization_id", "project_id"),
        Index("ix_documents_org_team", "organization_id", "team_id"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_extension: Mapped[str | None] = mapped_column(String(12), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=True)
    file_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(24), nullable=False, default="ready", server_default="ready")
    description: Mapped[str | None] = mapped_column(String(5000), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    owner_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    project_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    team_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    inherit_project_access: Mapped[bool] = mapped_column(Boolean().with_variant(mysql.TINYINT(1), "mysql"), nullable=False, default=False, server_default="0")
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_version: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=False, default=1, server_default="1")
    acl_version: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)

    @property
    def has_original_file(self) -> bool:
        return self.file_storage_key is not None and self.original_filename is not None


class DocumentGrant(Base):
    __tablename__ = "document_grants"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_document_grants_org_id"),
        UniqueConstraint("organization_id", "document_id", "organization_membership_id", name="uq_document_grants_user"),
        UniqueConstraint("organization_id", "document_id", "team_id", name="uq_document_grants_team"),
        UniqueConstraint("organization_id", "document_id", "project_id", name="uq_document_grants_project"),
        CheckConstraint("(organization_membership_id IS NOT NULL) + (team_id IS NOT NULL) + (project_id IS NOT NULL) = 1", name="ck_document_grants_one_audience"),
        CheckConstraint("status IN ('active','revoked')", name="ck_document_grants_status"),
        ForeignKeyConstraint(["organization_id", "document_id"], ["documents.organization_id", "documents.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_document_grants_org_document_status", "organization_id", "document_id", "status"),
        Index("ix_document_grants_org_user", "organization_id", "organization_membership_id", "status"),
        Index("ix_document_grants_org_team", "organization_id", "team_id", "status"),
        Index("ix_document_grants_org_project", "organization_id", "project_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    document_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    team_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    project_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    revoked_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class DocumentGrantPermission(Base):
    __tablename__ = "document_grant_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "document_grant_id"], ["document_grants.organization_id", "document_grants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="RESTRICT"),
        Index("ix_document_grant_permissions_permission", "permission_id"),
    )
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    document_grant_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    permission_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class RagChunk(Base):
    __tablename__ = "rag_chunks"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_rag_chunks_org_id"),
        UniqueConstraint("organization_id", "source_type", "source_id", "content_version", "chunk_key", name="uq_rag_chunks_source_version_key"),
        CheckConstraint("(document_id IS NOT NULL) + (meeting_note_id IS NOT NULL) = 1", name="ck_rag_chunks_one_source"),
        CheckConstraint("source_type IN ('document','meeting_note')", name="ck_rag_chunks_source_type"),
        CheckConstraint("(source_type='document' AND document_id IS NOT NULL AND meeting_note_id IS NULL AND source_id=document_id) OR (source_type='meeting_note' AND meeting_note_id IS NOT NULL AND document_id IS NULL AND source_id=meeting_note_id)", name="ck_rag_chunks_source_matches_id"),
        CheckConstraint("index_status IN ('pending','indexed','stale','failed')", name="ck_rag_chunks_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "document_id"], ["documents.organization_id", "documents.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "meeting_note_id"], ["meeting_notes.organization_id", "meeting_notes.id"], ondelete="RESTRICT"),
        Index("ix_rag_chunks_source_status", "organization_id", "source_type", "source_id", "index_status"),
        Index("ix_rag_chunks_org_status", "organization_id", "index_status"),
        # InnoDB creates these implicit indexes for the two optional composite FKs.
        Index("organization_id", "organization_id", "document_id").ddl_if(dialect="mysql"),
        Index("organization_id_2", "organization_id", "meeting_note_id").ddl_if(dialect="mysql"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    document_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    meeting_note_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    chunk_key: Mapped[str] = mapped_column(String(200), nullable=False)
    content_version: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=False)
    source_acl_version: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=False)
    permission_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    vector_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    index_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
