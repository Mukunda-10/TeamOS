"""Conversation and message schemas."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    kind: str
    name: str | None = Field(default=None, max_length=160)
    is_private: bool = True
    participant_membership_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    kind: str
    name: str | None
    is_private: bool
    created_by_membership_id: UUID
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    conversation_id: UUID
    author_membership_id: UUID
    body: str
    created_at: datetime
    updated_at: datetime
    edited_at: datetime | None


class ConversationMemberResponse(BaseModel):
    organization_membership_id: UUID
    full_name: str
    is_current_user: bool
