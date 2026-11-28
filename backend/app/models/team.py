"""Tenant-scoped teams and team membership."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_teams_org_id"),
        UniqueConstraint("organization_id", "name", name="uq_teams_org_name"),
        CheckConstraint("status IN ('active','archived')", name="ck_teams_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"],
                             ["organization_memberships.organization_id", "organization_memberships.id"],
                             ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "id", "lead_membership_id"],
                             ["team_memberships.organization_id", "team_memberships.team_id",
                              "team_memberships.organization_membership_id"],
                             name="fk_teams_eligible_lead", ondelete="RESTRICT", use_alter=True),
        Index("ix_teams_org_status", "organization_id", "status"),
        # MySQL creates this support index automatically for the composite creator FK.
        Index("organization_id", "organization_id", "created_by_membership_id").ddl_if(dialect="mysql"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    lead_membership_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class TeamMembership(Base):
    __tablename__ = "team_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_team_memberships_org_id"),
        UniqueConstraint("organization_id", "team_id", "organization_membership_id",
                         name="uq_team_memberships_team_member"),
        CheckConstraint("status IN ('active','removed')", name="ck_team_memberships_status"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"],
                             ["organization_memberships.organization_id", "organization_memberships.id"],
                             ondelete="RESTRICT"),
        Index("ix_team_memberships_org_member_status", "organization_id", "organization_membership_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    team_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class TeamMemberPermission(Base):
    __tablename__ = "team_member_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "team_membership_id"],
            ["team_memberships.organization_id", "team_memberships.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="RESTRICT"),
        Index("ix_team_member_permissions_permission", "permission_id"),
    )
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    team_membership_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    permission_id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
