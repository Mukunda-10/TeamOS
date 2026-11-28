"""Project API schemas."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    team_id: UUID | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    status: str | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    name: str
    description: str | None
    status: str
    team_id: UUID | None
    created_by_membership_id: UUID
    created_at: datetime
    updated_at: datetime


class ProjectMemberCreate(BaseModel):
    organization_membership_id: UUID
    permissions: set[str] = Field(default_factory=lambda: {"projects.read"})


class ProjectMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    project_id: UUID
    organization_membership_id: UUID
    status: str
    created_at: datetime
