"""Tenant-scoped projects and project membership grants."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_projects_org_id"),
        UniqueConstraint("organization_id", "name", name="uq_projects_org_name"),
        CheckConstraint("status IN ('active','archived')", name="ck_projects_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_projects_org_status", "organization_id", "status"),
        Index("ix_projects_org_team", "organization_id", "team_id"),
        # Match the FK-support index MySQL creates for the composite creator FK.
        Index("organization_id", "organization_id", "created_by_membership_id").ddl_if(dialect="mysql"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    team_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_project_memberships_org_id"),
        UniqueConstraint("organization_id", "project_id", "organization_membership_id", name="uq_project_memberships_project_member"),
        CheckConstraint("status IN ('active','removed')", name="ck_project_memberships_status"),
        ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_project_memberships_org_member", "organization_id", "organization_membership_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    project_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class ProjectMemberPermission(Base):
    __tablename__ = "project_member_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "project_membership_id"],
            ["project_memberships.organization_id", "project_memberships.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="RESTRICT"),
        Index("ix_project_member_permissions_permission", "permission_id"),
    )
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    project_membership_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    permission_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
