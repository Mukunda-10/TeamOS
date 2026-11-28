"""Meetings, participants and restricted meeting notes."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.user import CurrentTimestamp6, UUIDBinary


def _dt():
    return DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class Meeting(Base):
    __tablename__ = "meetings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_meetings_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "team_id"], ["teams.organization_id", "teams.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "created_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_meetings_org_start_status", "organization_id", "starts_at", "status"),
        Index("ix_meetings_org_project", "organization_id", "project_id"),
        Index("ix_meetings_org_team", "organization_id", "team_id"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="scheduled", server_default="scheduled")
    starts_at: Mapped[datetime] = mapped_column(_dt(), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(_dt(), nullable=False)
    project_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    team_id: Mapped[object | None] = mapped_column(UUIDBinary(), nullable=True)
    created_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)


class MeetingParticipant(Base):
    __tablename__ = "meeting_participants"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_meeting_participants_org_id"),
        UniqueConstraint("organization_id", "meeting_id", "organization_membership_id", name="uq_meeting_participants_meeting_member"),
        ForeignKeyConstraint(["organization_id", "meeting_id"], ["meetings.organization_id", "meetings.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "organization_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_meeting_participants_org_member", "organization_id", "organization_membership_id", "status"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    meeting_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    organization_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="invited", server_default="invited")
    participant_role: Mapped[str] = mapped_column(String(24), nullable=False, default="attendee", server_default="attendee")
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())


class MeetingNote(Base):
    __tablename__ = "meeting_notes"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_meeting_notes_org_id"),
        UniqueConstraint("organization_id", "meeting_id", name="uq_meeting_notes_org_meeting"),
        ForeignKeyConstraint(["organization_id", "meeting_id"], ["meetings.organization_id", "meetings.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["organization_id", "updated_by_membership_id"], ["organization_memberships.organization_id", "organization_memberships.id"], ondelete="RESTRICT"),
        Index("ix_meeting_notes_org_updated", "organization_id", "updated_at"),
    )
    id: Mapped[object] = mapped_column(UUIDBinary(), primary_key=True, default=uuid4)
    organization_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    meeting_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    body: Mapped[str] = mapped_column(Text().with_variant(mysql.MEDIUMTEXT(), "mysql"), nullable=False)
    inherit_participant_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    content_version: Mapped[int] = mapped_column(BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"), nullable=False, default=1, server_default="1")
    acl_version: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), nullable=False, default=1, server_default="1")
    updated_by_membership_id: Mapped[object] = mapped_column(UUIDBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    updated_at: Mapped[datetime] = mapped_column(_dt(), nullable=False, server_default=CurrentTimestamp6())
    deleted_at: Mapped[datetime | None] = mapped_column(_dt(), nullable=True)
