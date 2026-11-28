"""Meetings and notes with participant-specific authorization."""
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.meeting import Meeting, MeetingNote, MeetingParticipant
from app.models.document import RagChunk
from app.models.organization import AuditEvent, OrganizationMembership
from app.models.project import ProjectMembership
from app.models.team import TeamMembership
from app.models.user import User, UserStatus
from app.services.organizations import _now


def is_participant(db: Session, org_id: UUID, meeting_id: UUID, member_id: UUID) -> bool:
    return db.scalar(select(MeetingParticipant.id).where(MeetingParticipant.organization_id == org_id,
        MeetingParticipant.meeting_id == meeting_id, MeetingParticipant.organization_membership_id == member_id,
        MeetingParticipant.status == "accepted")) is not None


def create_meeting(db: Session, org_id: UUID, actor: OrganizationMembership, fields: dict) -> Meeting:
    participants = set(fields.pop("participant_membership_ids", [])) | {actor.id}
    if len(participants) > 100:
        raise ValueError
    if fields.get("project_id") and db.scalar(select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id, ProjectMembership.project_id == fields["project_id"],
        ProjectMembership.organization_membership_id == actor.id, ProjectMembership.status == "active")) is None:
        raise LookupError("project")
    if fields.get("team_id") and db.scalar(select(TeamMembership.id).where(
        TeamMembership.organization_id == org_id, TeamMembership.team_id == fields["team_id"],
        TeamMembership.organization_membership_id == actor.id, TeamMembership.status == "active")) is None:
        raise LookupError("team")
    active = set(db.scalars(select(OrganizationMembership.id).join(User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == org_id, OrganizationMembership.id.in_(participants),
        OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value)))
    if active != participants:
        raise LookupError("member")
    meeting = Meeting(organization_id=org_id, created_by_membership_id=actor.id,
        status="scheduled", **fields)
    db.add(meeting)
    db.flush()
    db.add_all([MeetingParticipant(organization_id=org_id, meeting_id=meeting.id,
        organization_membership_id=member_id,
        status="accepted" if member_id == actor.id else "invited",
        participant_role="organizer" if member_id == actor.id else "attendee") for member_id in participants])
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="meeting.created", target_type="meeting", target_id=meeting.id, details={}))
    from app.services.notifications import add_notification
    for member_id in participants - {actor.id}:
        add_notification(db, org_id, member_id, actor.id, "meeting.invitation", "meeting", meeting.id,
                         {"title": meeting.title})
    db.commit()
    db.refresh(meeting)
    return meeting


def list_meetings(db: Session, org_id: UUID, member_id: UUID, limit: int, offset: int) -> list[Meeting]:
    return list(db.scalars(select(Meeting).join(MeetingParticipant,
        (MeetingParticipant.organization_id == Meeting.organization_id) &
        (MeetingParticipant.meeting_id == Meeting.id)).where(Meeting.organization_id == org_id,
        MeetingParticipant.organization_membership_id == member_id,
        MeetingParticipant.status.in_(["accepted", "invited"]), Meeting.deleted_at.is_(None)
    ).order_by(Meeting.starts_at).limit(limit).offset(offset)))


def list_meeting_participants(db: Session, org_id: UUID, meeting_id: UUID,
                              member_id: UUID) -> list[dict]:
    allowed = db.scalar(select(MeetingParticipant.id).where(
        MeetingParticipant.organization_id == org_id,
        MeetingParticipant.meeting_id == meeting_id,
        MeetingParticipant.organization_membership_id == member_id,
        MeetingParticipant.status.in_(["accepted", "invited"])))
    if allowed is None:
        raise LookupError
    rows = db.execute(select(MeetingParticipant.organization_membership_id, User.full_name,
        MeetingParticipant.status, MeetingParticipant.participant_role)
        .join(OrganizationMembership, OrganizationMembership.id == MeetingParticipant.organization_membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(MeetingParticipant.organization_id == org_id,
            MeetingParticipant.meeting_id == meeting_id,
            MeetingParticipant.status.in_(["accepted", "invited", "declined"]),
            OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value)
        .order_by(OrganizationMembership.id)).all()
    return [{"organization_membership_id": row[0], "full_name": row[1],
        "status": row[2], "participant_role": row[3], "is_current_user": row[0] == member_id} for row in rows]


def update_meeting(db: Session, org_id: UUID, actor: OrganizationMembership,
                   meeting_id: UUID, fields: dict) -> Meeting:
    meeting = db.scalar(select(Meeting).where(Meeting.organization_id == org_id,
        Meeting.id == meeting_id, Meeting.deleted_at.is_(None)).with_for_update())
    if meeting is None or meeting.created_by_membership_id != actor.id:
        raise LookupError
    for key, value in fields.items():
        if value is not None:
            if key == "status" and value not in {"scheduled", "cancelled", "completed"}:
                raise ValueError
            setattr(meeting, key, value.strip() or None if key in {"title", "description"} and value else value)
    if meeting.ends_at <= meeting.starts_at:
        raise ValueError
    meeting.updated_at = _now()
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="meeting.updated", target_type="meeting", target_id=meeting_id, details={}))
    db.commit()
    db.refresh(meeting)
    return meeting


def respond_to_meeting(db: Session, org_id: UUID, meeting_id: UUID,
                       member_id: UUID, response: str) -> MeetingParticipant:
    if response not in {"accepted", "declined"}:
        raise ValueError
    participant = db.scalar(select(MeetingParticipant).where(
        MeetingParticipant.organization_id == org_id, MeetingParticipant.meeting_id == meeting_id,
        MeetingParticipant.organization_membership_id == member_id).with_for_update())
    if participant is None or participant.status not in {"invited", "accepted"}:
        raise LookupError
    prior_status = participant.status
    participant.status = response
    if prior_status != response:
        note = db.scalar(select(MeetingNote).where(MeetingNote.organization_id == org_id,
            MeetingNote.meeting_id == meeting_id, MeetingNote.deleted_at.is_(None)).with_for_update())
        if note is not None:
            note.acl_version += 1
            db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
                RagChunk.source_type == "meeting_note", RagChunk.source_id == note.id
            ).values(index_status="stale"))
    db.commit()
    db.refresh(participant)
    return participant


def set_meeting_notes(db: Session, org_id: UUID, actor: OrganizationMembership,
                      meeting_id: UUID, body: str, inherit: bool) -> MeetingNote:
    meeting = db.scalar(select(Meeting).where(Meeting.organization_id == org_id,
        Meeting.id == meeting_id, Meeting.deleted_at.is_(None)).with_for_update())
    if meeting is None or meeting.created_by_membership_id != actor.id:
        raise LookupError
    note = db.scalar(select(MeetingNote).where(MeetingNote.organization_id == org_id,
        MeetingNote.meeting_id == meeting_id).with_for_update())
    if note is None:
        note = MeetingNote(organization_id=org_id, meeting_id=meeting_id, body=body,
            inherit_participant_access=inherit, updated_by_membership_id=actor.id)
        db.add(note)
        db.flush()
    else:
        if note.body != body:
            note.content_version += 1
        note.body = body
        note.updated_by_membership_id = actor.id
        if note.inherit_participant_access != inherit:
            note.acl_version += 1
            note.inherit_participant_access = inherit
        else:
            note.acl_version += 1
    db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
        RagChunk.source_type == "meeting_note", RagChunk.source_id == note.id,
        RagChunk.index_status != "stale").values(index_status="stale"))
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="meeting.notes.updated", target_type="meeting_note", target_id=note.id, details={}))
    db.commit()
    db.refresh(note)
    return note


def get_meeting_notes(db: Session, org_id: UUID, meeting_id: UUID,
                      member_id: UUID) -> MeetingNote | None:
    meeting = db.scalar(select(Meeting).where(Meeting.organization_id == org_id,
        Meeting.id == meeting_id, Meeting.deleted_at.is_(None)))
    if meeting is None:
        return None
    note = db.scalar(select(MeetingNote).where(MeetingNote.organization_id == org_id,
        MeetingNote.meeting_id == meeting_id, MeetingNote.deleted_at.is_(None)))
    if note is None:
        return None
    if meeting.created_by_membership_id == member_id:
        return note
    if note.inherit_participant_access and is_participant(db, org_id, meeting_id, member_id):
        return note
    return None
