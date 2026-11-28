"""Tenant-scoped tasks and explicit task membership grants."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_tasks_org_id"),
        CheckConstraint("status IN ('todo','in_progress','blocked','completed','cancelled')", name="ck_tasks_status"),
        CheckConstraint("priority IN ('low','normal','high','urgent')", name="ck_tasks_priority"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "assignee_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_tasks_org_project_status", "organization_id", "project_id", "status"),
        Index("ix_tasks_org_team_status", "organization_id", "team_id", "status"),
        Index("ix_tasks_org_assignee_status", "organization_id", "assignee_membership_id", "status"),
        Index("ix_tasks_org_due", "organization_id", "due_at"),
        # Match MySQL's FK-support index for the composite creator FK.
        Index("organization_id_2", "organization_id", "created_by_membership_id").ddl_if(dialect="mysql"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="todo", server_default="todo")
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="normal", server_default="normal")
    project_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    team_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    inherit_project_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    inherit_team_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    assignee_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class TaskMembership(Base):
    __tablename__ = "task_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_task_memberships_org_id"),
        UniqueConstraint("organization_id", "task_id", "organization_membership_id", name="uq_task_memberships_task_member"),
        CheckConstraint("status IN ('active','removed')", name="ck_task_memberships_status"),
        ForeignKeyConstraint(["organization_id", "task_id"], ["tasks.organization_id", "tasks.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_task_memberships_org_member", "organization_id", "organization_membership_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    task_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class TaskMemberPermission(Base):
    __tablename__ = "task_member_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "task_membership_id"],
            ["task_memberships.organization_id", "task_memberships.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="RESTRICT"),
        Index("ix_task_member_permissions_permission", "permission_id"),
    )
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    task_membership_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    permission_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
