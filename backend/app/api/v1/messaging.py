"""Organization-scoped messaging APIs."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.messaging import ConversationCreate, ConversationMemberResponse, ConversationResponse, MessageCreate, MessageResponse
from app.services.authorization import require_permission
from app.services.messaging import add_conversation_member, create_conversation, list_conversation_members, list_conversations, list_messages, send_message

router = APIRouter(prefix="/organizations/{organization_id}/conversations", tags=["messaging"])


def _actor(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    return require_permission(db, user, organization_id, "messages.use")


@router.post("", response_model=ConversationResponse, status_code=201)
def create(organization_id: UUID, payload: ConversationCreate,
           actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    try:
        return create_conversation(db, organization_id, actor, payload.kind, payload.name,
                                   payload.is_private, payload.participant_membership_ids)
    except ValueError:
        raise HTTPException(422, "Unsupported conversation type or participant count.") from None
    except LookupError:
        raise HTTPException(404, "A participant is not an active member of this organization.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conversation could not be created.") from None


@router.get("", response_model=list[ConversationResponse])
def list_all(organization_id: UUID, actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    return list_conversations(db, organization_id, actor.id)


@router.get("/{conversation_id}/members", response_model=list[ConversationMemberResponse])
def members(organization_id: UUID, conversation_id: UUID,
            actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    try:
        return list_conversation_members(db, organization_id, conversation_id, actor.id)
    except LookupError:
        raise HTTPException(404, "Conversation not found.") from None


@router.post("/{conversation_id}/members", status_code=201)
def add_member(organization_id: UUID, conversation_id: UUID, membership_id: UUID,
               actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    try:
        row = add_conversation_member(db, organization_id, actor, conversation_id, membership_id)
        return {"id": str(row.id), "conversation_id": str(row.conversation_id),
                "organization_membership_id": str(row.organization_membership_id), "status": row.status}
    except LookupError:
        raise HTTPException(404, "Conversation, creator, or active member not found.") from None


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def messages(organization_id: UUID, conversation_id: UUID,
             limit: int = Query(50, ge=1, le=100), before: UUID | None = None,
             actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    try:
        return list_messages(db, organization_id, conversation_id, actor.id, limit, before)
    except LookupError:
        raise HTTPException(404, "Conversation or message cursor not found.") from None


@router.post("/{conversation_id}/messages", response_model=MessageResponse, status_code=201)
def send(organization_id: UUID, conversation_id: UUID, payload: MessageCreate,
         actor: OrganizationMembership = Depends(_actor), db: Session = Depends(get_db)):
    try:
        return send_message(db, organization_id, conversation_id, actor, payload.body)
    except LookupError:
        raise HTTPException(404, "Conversation not found.") from None
