"""Personal notifications and membership-filtered activity feed."""
from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.meeting import Meeting, MeetingNote
from app.models.messaging import Conversation
from app.models.notification import Notification
from app.models.organization import AuditEvent, OrganizationMembership
from app.models.project import Project
from app.models.task import Task
from app.models.team import Team
from app.services.documents import get_document
from app.services.meetings import get_meeting_notes, is_participant as meeting_participant
from app.services.messaging import is_participant as conversation_participant
from app.services.projects import project_access
from app.services.tasks import get_task
from app.services.teams import can_access_team
from app.services.organizations import _now


def add_notification(db: Session, org_id: UUID, recipient_id: UUID, actor_id: UUID | None,
                     kind: str, target_type: str, target_id: UUID | None,
                     payload: dict | None = None) -> Notification:
    row = Notification(organization_id=org_id, recipient_membership_id=recipient_id,
        actor_membership_id=actor_id, notification_type=kind, target_type=target_type,
        target_id=target_id, payload=payload or {})
    db.add(row)
    return row


def list_notifications(db: Session, org_id: UUID, member_id: UUID,
                       unread_only: bool, limit: int, offset: int) -> list[Notification]:
    stmt = select(Notification).where(Notification.organization_id == org_id,
        Notification.recipient_membership_id == member_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return list(db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit).offset(offset)))


def mark_notification_read(db: Session, org_id: UUID, member_id: UUID,
                           notification_id: UUID) -> Notification | None:
    row = db.scalar(select(Notification).where(Notification.organization_id == org_id,
        Notification.recipient_membership_id == member_id, Notification.id == notification_id).with_for_update())
    if row is None:
        return None
    if row.read_at is None:
        row.read_at = _now()
        db.commit()
        db.refresh(row)
    return row


def _can_view_event(db: Session, org_id: UUID, member: OrganizationMembership,
                    event: AuditEvent) -> bool:
    if event.target_type in {"organization", "membership", "team"}:
        if event.target_type == "team" and event.target_id:
            return can_access_team(db, org_id, event.target_id, member.id, "teams.read")
        return True
    if not event.target_id:
        return False
    if event.target_type == "project":
        return project_access(db, org_id, event.target_id, member.id)
    if event.target_type == "task":
        return get_task(db, org_id, event.target_id, member.id) is not None
    if event.target_type == "conversation":
        return conversation_participant(db, org_id, event.target_id, member.id)
    if event.target_type == "meeting":
        return meeting_participant(db, org_id, event.target_id, member.id)
    if event.target_type == "meeting_note":
        return get_meeting_notes(db, org_id, event.target_id, member.id) is not None
    if event.target_type == "document":
        return get_document(db, org_id, event.target_id, member.id, "documents.read") is not None
    return False


def list_activity(db: Session, org_id: UUID, member: OrganizationMembership,
                  limit: int, offset: int) -> list[AuditEvent]:
    candidates = list(db.scalars(select(AuditEvent).where(AuditEvent.organization_id == org_id)
        .order_by(AuditEvent.created_at.desc()).limit(min(500, (limit + offset) * 4))))
    visible = [event for event in candidates if _can_view_event(db, org_id, member, event)]
    return visible[offset:offset + limit]
