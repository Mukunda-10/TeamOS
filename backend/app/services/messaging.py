"""Private channel/direct conversation operations."""
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.messaging import Conversation, ConversationMembership, Message, WebSocketOutboxEvent
from app.models.organization import AuditEvent, OrganizationMembership
from app.models.user import User, UserStatus
from app.services.organizations import _now
from datetime import timedelta


def is_participant(db: Session, org_id: UUID, conversation_id: UUID, member_id: UUID) -> bool:
    return db.scalar(select(ConversationMembership.id).where(
        ConversationMembership.organization_id == org_id,
        ConversationMembership.conversation_id == conversation_id,
        ConversationMembership.organization_membership_id == member_id,
        ConversationMembership.status == "active")) is not None


def create_conversation(db: Session, org_id: UUID, actor: OrganizationMembership,
                        kind: str, name: str | None, is_private: bool,
                        participants: list[UUID]) -> Conversation:
    if kind not in {"channel", "direct"} or (kind == "direct" and not is_private):
        raise ValueError
    conversation = Conversation(organization_id=org_id, kind=kind,
        name=name.strip() if name else None, is_private=is_private,
        created_by_membership_id=actor.id)
    db.add(conversation)
    db.flush()
    all_ids = set(participants) | {actor.id}
    if len(all_ids) > 100:
        raise ValueError
    active = set(db.scalars(select(OrganizationMembership.id).join(User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == org_id,
        OrganizationMembership.id.in_(all_ids), OrganizationMembership.status == "active",
        User.status == UserStatus.ACTIVE.value)))
    if active != all_ids:
        raise LookupError
    db.add_all([ConversationMembership(organization_id=org_id, conversation_id=conversation.id,
        organization_membership_id=member_id, status="active") for member_id in all_ids])
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="conversation.created", target_type="conversation", target_id=conversation.id,
        details={"kind": kind, "private": is_private}))
    db.commit()
    db.refresh(conversation)
    return conversation


def list_conversations(db: Session, org_id: UUID, member_id: UUID) -> list[Conversation]:
    return list(db.scalars(select(Conversation).join(ConversationMembership,
        (ConversationMembership.organization_id == Conversation.organization_id) &
        (ConversationMembership.conversation_id == Conversation.id)).where(
        Conversation.organization_id == org_id, ConversationMembership.organization_membership_id == member_id,
        ConversationMembership.status == "active", Conversation.deleted_at.is_(None)
    ).order_by(Conversation.updated_at.desc())))


def list_conversation_members(db: Session, org_id: UUID, conversation_id: UUID,
                              member_id: UUID) -> list[dict]:
    if not is_participant(db, org_id, conversation_id, member_id):
        raise LookupError
    rows = db.execute(select(ConversationMembership.organization_membership_id, User.full_name)
        .join(OrganizationMembership, OrganizationMembership.id == ConversationMembership.organization_membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(ConversationMembership.organization_id == org_id,
            ConversationMembership.conversation_id == conversation_id,
            ConversationMembership.status == "active",
            OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value)
        .order_by(User.full_name)).all()
    return [{"organization_membership_id": row[0], "full_name": row[1],
        "is_current_user": row[0] == member_id} for row in rows]


def list_messages(db: Session, org_id: UUID, conversation_id: UUID, member_id: UUID,
                  limit: int, before: UUID | None = None) -> list[Message]:
    if not is_participant(db, org_id, conversation_id, member_id):
        raise LookupError
    stmt = select(Message).where(Message.organization_id == org_id,
        Message.conversation_id == conversation_id, Message.deleted_at.is_(None))
    if before is not None:
        cursor = db.scalar(select(Message.created_at).where(Message.organization_id == org_id,
            Message.id == before, Message.conversation_id == conversation_id))
        if cursor is None:
            raise LookupError
        stmt = stmt.where(Message.created_at < cursor)
    return list(db.scalars(stmt.order_by(Message.created_at.desc()).limit(limit)))


def send_message(db: Session, org_id: UUID, conversation_id: UUID,
                 actor: OrganizationMembership, body: str) -> Message:
    conversation = db.scalar(select(Conversation).where(Conversation.organization_id == org_id,
        Conversation.id == conversation_id, Conversation.deleted_at.is_(None)).with_for_update())
    if conversation is None or not is_participant(db, org_id, conversation_id, actor.id):
        raise LookupError
    message = Message(organization_id=org_id, conversation_id=conversation_id,
        author_membership_id=actor.id, body=body.strip())
    db.add(message)
    db.flush()
    db.add(WebSocketOutboxEvent(organization_id=org_id, conversation_id=conversation_id,
        message_id=message.id, expires_at=_now() + timedelta(days=7)))
    conversation.updated_at = _now()
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="message.created", target_type="conversation", target_id=conversation_id, details={}))
    from app.services.notifications import add_notification
    recipients = db.scalars(select(ConversationMembership.organization_membership_id).where(
        ConversationMembership.organization_id == org_id,
        ConversationMembership.conversation_id == conversation_id,
        ConversationMembership.status == "active",
        ConversationMembership.organization_membership_id != actor.id))
    for recipient_id in recipients:
        add_notification(db, org_id, recipient_id, actor.id, "message.new", "conversation", conversation_id)
    db.commit()
    db.refresh(message)
    return message


def add_conversation_member(db: Session, org_id: UUID, actor: OrganizationMembership,
                            conversation_id: UUID, target_id: UUID) -> ConversationMembership:
    conversation = db.scalar(select(Conversation).where(Conversation.organization_id == org_id,
        Conversation.id == conversation_id, Conversation.deleted_at.is_(None)).with_for_update())
    if conversation is None or conversation.created_by_membership_id != actor.id:
        raise LookupError
    target = db.scalar(select(OrganizationMembership).join(User, User.id == OrganizationMembership.user_id).where(OrganizationMembership.organization_id == org_id,
        OrganizationMembership.id == target_id, OrganizationMembership.status == "active",
        User.status == UserStatus.ACTIVE.value))
    if target is None:
        raise LookupError
    row = db.scalar(select(ConversationMembership).where(
        ConversationMembership.organization_id == org_id,
        ConversationMembership.conversation_id == conversation_id,
        ConversationMembership.organization_membership_id == target_id).with_for_update())
    if row is None:
        row = ConversationMembership(organization_id=org_id, conversation_id=conversation_id,
            organization_membership_id=target_id, status="active")
        db.add(row)
    else:
        row.status, row.deleted_at = "active", None
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="conversation.member.added", target_type="conversation", target_id=conversation_id,
        details={"membership_id": str(target_id)}))
    db.commit()
    db.refresh(row)
    return row
