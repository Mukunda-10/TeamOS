"""Meeting and meeting-note endpoints."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.meetings import MeetingCreate, MeetingNoteResponse, MeetingNoteWrite, MeetingParticipantResponse, MeetingResponse, MeetingUpdate
from app.schemas.ai import RagIndexResponse
from app.services.authorization import require_permission
from app.services.meetings import create_meeting, get_meeting_notes, list_meeting_participants, list_meetings, respond_to_meeting, set_meeting_notes, update_meeting
from app.services.chroma_vector_store import get_vector_store
from app.services.rag_indexing import index_meeting_note

router = APIRouter(prefix="/organizations/{organization_id}/meetings", tags=["meetings"])


def _actor(permission: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
        return require_permission(db, user, organization_id, permission)
    return check


@router.post("", response_model=MeetingResponse, status_code=201)
def create(organization_id: UUID, payload: MeetingCreate,
           actor: OrganizationMembership = Depends(_actor("meetings.manage")), db: Session = Depends(get_db)):
    try:
        return create_meeting(db, organization_id, actor, payload.model_dump())
    except LookupError as exc:
        raise HTTPException(404, f"Referenced {exc.args[0]} not found or inaccessible.") from None
    except ValueError:
        raise HTTPException(422, "Invalid meeting participants or schedule.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Meeting could not be created.") from None


@router.get("", response_model=list[MeetingResponse])
def list_all(organization_id: UUID, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
             actor: OrganizationMembership = Depends(_actor("meetings.read")), db: Session = Depends(get_db)):
    return list_meetings(db, organization_id, actor.id, limit, offset)


@router.get("/{meeting_id}/participants", response_model=list[MeetingParticipantResponse])
def participants(organization_id: UUID, meeting_id: UUID,
                 actor: OrganizationMembership = Depends(_actor("meetings.read")), db: Session = Depends(get_db)):
    try:
        return list_meeting_participants(db, organization_id, meeting_id, actor.id)
    except LookupError:
        raise HTTPException(404, "Meeting not found.") from None


@router.patch("/{meeting_id}", response_model=MeetingResponse)
def update(organization_id: UUID, meeting_id: UUID, payload: MeetingUpdate,
           actor: OrganizationMembership = Depends(_actor("meetings.manage")), db: Session = Depends(get_db)):
    try:
        return update_meeting(db, organization_id, actor, meeting_id, payload.model_dump(exclude_unset=True))
    except LookupError:
        raise HTTPException(404, "Meeting not found.") from None
    except ValueError:
        raise HTTPException(422, "Invalid meeting status or schedule.") from None


@router.put("/{meeting_id}/participation")
def respond(organization_id: UUID, meeting_id: UUID, response: str,
            actor: OrganizationMembership = Depends(_actor("meetings.read")), db: Session = Depends(get_db)):
    try:
        row = respond_to_meeting(db, organization_id, meeting_id, actor.id, response)
        return {"meeting_id": str(meeting_id), "status": row.status}
    except ValueError:
        raise HTTPException(422, "Response must be accepted or declined.") from None
    except LookupError:
        raise HTTPException(404, "Meeting invitation not found.") from None


@router.put("/{meeting_id}/notes", response_model=MeetingNoteResponse)
def write_notes(organization_id: UUID, meeting_id: UUID, payload: MeetingNoteWrite,
                actor: OrganizationMembership = Depends(_actor("meetings.manage")), db: Session = Depends(get_db)):
    try:
        return set_meeting_notes(db, organization_id, actor, meeting_id, payload.body,
                                 payload.inherit_participant_access)
    except LookupError:
        raise HTTPException(404, "Meeting not found or not managed by the current member.") from None


@router.get("/{meeting_id}/notes", response_model=MeetingNoteResponse)
def read_notes(organization_id: UUID, meeting_id: UUID,
               actor: OrganizationMembership = Depends(_actor("meetings.read")), db: Session = Depends(get_db)):
    note = get_meeting_notes(db, organization_id, meeting_id, actor.id)
    if note is None:
        raise HTTPException(404, "Meeting notes not found.")
    return note


@router.post("/{meeting_id}/notes/index", response_model=RagIndexResponse)
def index_notes(organization_id: UUID, meeting_id: UUID,
                actor: OrganizationMembership = Depends(_actor("meetings.read")),
                db: Session = Depends(get_db)):
    try:
        count = index_meeting_note(db, organization_id, actor, meeting_id, get_vector_store())
    except LookupError:
        raise HTTPException(404, "Meeting notes not found or inaccessible.") from None
    except Exception:
        raise HTTPException(503, "Meeting note indexing is temporarily unavailable.") from None
    note = get_meeting_notes(db, organization_id, meeting_id, actor.id)
    if note is None:
        raise HTTPException(404, "Meeting notes not found or inaccessible.")
    return RagIndexResponse(source_type="meeting_note", source_id=note.id, indexed_chunks=count)
