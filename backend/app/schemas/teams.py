"""Team API schemas."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    status: str | None = None


class TeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    name: str
    description: str | None
    status: str
    created_by_membership_id: UUID
    lead_membership_id: UUID | None
    created_at: datetime
    updated_at: datetime


class TeamMemberAdd(BaseModel):
    organization_membership_id: UUID
    is_lead: bool = False
    permissions: set[str] = Field(default_factory=lambda: {"teams.read"})


class TeamMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    team_id: UUID
    organization_membership_id: UUID
    status: str
    created_at: datetime
