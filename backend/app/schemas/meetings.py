"""Meeting and meeting-note schemas."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=10000)
    starts_at: datetime
    ends_at: datetime
    project_id: UUID | None = None
    team_id: UUID | None = None
    participant_membership_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def ordered_time(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Meeting end must be after its start")
        return self


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=10000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: str | None = None


class MeetingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    title: str
    description: str | None
    status: str
    starts_at: datetime
    ends_at: datetime
    project_id: UUID | None
    team_id: UUID | None
    created_by_membership_id: UUID
    created_at: datetime


class MeetingParticipantResponse(BaseModel):
    organization_membership_id: UUID
    full_name: str
    status: str
    participant_role: str
    is_current_user: bool


class MeetingNoteWrite(BaseModel):
    body: str = Field(min_length=1, max_length=500000)
    inherit_participant_access: bool = False


class MeetingNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    meeting_id: UUID
    body: str
    inherit_participant_access: bool
    acl_version: int
    updated_by_membership_id: UUID
    updated_at: datetime
