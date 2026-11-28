"""Aggregate-only organization analytics; no row-level private content is returned."""
from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models.document import Document
from app.models.meeting import Meeting
from app.models.organization import OrganizationMembership
from app.models.project import Project
from app.models.task import Task
from app.models.team import Team


def organization_overview(db: Session, organization_id: UUID) -> dict:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    task_statuses = {status: count for status, count in db.execute(
        select(Task.status, func.count(Task.id)).where(Task.organization_id == organization_id,
            Task.deleted_at.is_(None)).group_by(Task.status))}
    return {
        "organization_id": organization_id,
        "active_members": db.scalar(select(func.count(OrganizationMembership.id)).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.status == "active")) or 0,
        "active_teams": db.scalar(select(func.count(Team.id)).where(
            Team.organization_id == organization_id, Team.status == "active", Team.deleted_at.is_(None))) or 0,
        "active_projects": db.scalar(select(func.count(Project.id)).where(
            Project.organization_id == organization_id, Project.status == "active", Project.deleted_at.is_(None))) or 0,
        "tasks_by_status": task_statuses,
        "upcoming_meetings": db.scalar(select(func.count(Meeting.id)).where(
            Meeting.organization_id == organization_id, Meeting.status == "scheduled",
            Meeting.starts_at >= now, Meeting.deleted_at.is_(None))) or 0,
        "active_documents": db.scalar(select(func.count(Document.id)).where(
            Document.organization_id == organization_id, Document.status == "active",
            Document.deleted_at.is_(None))) or 0,
        "as_of": now,
    }
