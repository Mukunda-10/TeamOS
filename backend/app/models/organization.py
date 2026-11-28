"""Organization, membership, role, invitation, and audit models."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, Computed, DateTime, ForeignKeyConstraint, Index, JSON, String, UniqueConstraint, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        UniqueConstraint("id", name="uq_organizations_id"),
        CheckConstraint("status IN ('provisioning','active','suspended','closed')", name="ck_organizations_status"),
        ForeignKeyConstraint(["id", "owner_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], name="fk_organizations_owner_membership", ondelete="RESTRICT", use_alter=True),
        Index("ix_organizations_status", "status"),
        UniqueConstraint("join_code", name="uq_organizations_join_code"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    join_code: Mapped[str] = mapped_column(String(15), nullable=False)
    allow_join_requests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))
    owner_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="provisioning", server_default="provisioning")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("permission_key", name="uq_permissions_key"),)
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    permission_key: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class OrganizationRole(Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_roles_org_id"),
        UniqueConstraint("organization_id", "name", name="uq_roles_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        Index("ix_roles_organization", "organization_id"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_org_memberships_org_id"),
        UniqueConstraint("organization_id", "user_id", name="uq_org_memberships_org_user"),
        CheckConstraint("status IN ('active','suspended','removed')", name="ck_org_memberships_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "role_id"], ["roles.organization_id", "roles.id"], ondelete="RESTRICT"),
        Index("ix_org_memberships_org_status", "organization_id", "status"),
        Index("ix_org_memberships_user_status", "user_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    user_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    role_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    joined_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "role_id"], ["roles.organization_id", "roles.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="RESTRICT"),
        Index("ix_role_permissions_permission", "permission_id"),
    )
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    role_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    permission_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class OrganizationInvitation(Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_organization_invitations_token"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "role_id"], ["roles.organization_id", "roles.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "invited_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        Index("ix_invitations_org_email_status", "organization_id", "normalized_email", "status"),
        # InnoDB created this support index while adding the composite role FK;
        # retain its real name because MySQL refuses to drop an FK-support index.
        Index("organization_id_2", "organization_id", "role_id"),
        Index("ix_invitations_expiry", "organization_id", "expires_at", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    normalized_email: Mapped[str] = mapped_column(String(320), nullable=False)
    role_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    token_hash: Mapped[bytes] = mapped_column(mysql.BINARY(32), nullable=False)
    invited_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    expires_at: Mapped[datetime] = mapped_column(_dt(), nullable=False)
    accepted_by_user_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class OrganizationJoinRequest(Base):
    __tablename__ = "organization_join_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected','cancelled')", name="ck_join_requests_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="RESTRICT"),
        UniqueConstraint("organization_id", "pending_user_id", name="uq_join_requests_pending_user"),
        Index("ix_join_requests_org_status_requested", "organization_id", "status", "requested_at"),
        Index("ix_join_requests_user_status_requested", "user_id", "status", "requested_at"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    user_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    pending_user_id: Mapped[object | None] = mapped_column(
        UUIDBinary(), Computed("CASE WHEN status = 'pending' THEN user_id ELSE NULL END", persisted=True), nullable=True,
    )
    requested_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    reviewed_by: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_audit_events_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "actor_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_audit_org_created", "organization_id", "created_at"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    actor_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    target_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
