"""Task API schemas."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20000)
    status: str = "todo"
    priority: str = "normal"
    project_id: UUID | None = None
    team_id: UUID | None = None
    assignee_membership_id: UUID | None = None
    due_at: datetime | None = None
    inherit_project_access: bool = True
    inherit_team_access: bool = False


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20000)
    status: str | None = None
    priority: str | None = None
    project_id: UUID | None = None
    team_id: UUID | None = None
    assignee_membership_id: UUID | None = None
    due_at: datetime | None = None
    inherit_project_access: bool | None = None
    inherit_team_access: bool | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    title: str
    description: str | None
    status: str
    priority: str
    project_id: UUID | None
    team_id: UUID | None
    inherit_project_access: bool
    inherit_team_access: bool
    created_by_membership_id: UUID
    assignee_membership_id: UUID | None
    # Effective for the current requester; this is response metadata, not stored.
    can_manage: bool = False
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskMemberAdd(BaseModel):
    organization_membership_id: UUID
    permissions: set[str] = Field(default_factory=lambda: {"tasks.read"})


class TaskMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    task_id: UUID
    organization_membership_id: UUID
    status: str
    created_at: datetime
