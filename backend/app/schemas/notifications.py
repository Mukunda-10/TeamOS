"""Notifications and activity response schemas."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    recipient_membership_id: UUID
    actor_membership_id: UUID | None
    notification_type: str
    target_type: str
    target_id: UUID | None
    payload: dict
    read_at: datetime | None
    created_at: datetime


class ActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    actor_membership_id: UUID | None
    action: str
    target_type: str
    target_id: UUID | None
    details: dict
    created_at: datetime
