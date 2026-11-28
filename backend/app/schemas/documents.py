"""Document metadata, content and grant API schemas."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class DocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    content: str = Field(min_length=1, max_length=1_000_000)
    project_id: UUID | None = None
    team_id: UUID | None = None
    inherit_project_access: bool = False


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    content: str | None = Field(default=None, min_length=1, max_length=1_000_000)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    title: str
    original_filename: str | None = None
    file_extension: str | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    has_original_file: bool
    processing_status: str
    description: str | None
    status: str
    owner_membership_id: UUID
    project_id: UUID | None
    team_id: UUID | None
    inherit_project_access: bool
    content_version: int
    acl_version: int
    created_at: datetime
    updated_at: datetime


class DocumentContentResponse(BaseModel):
    id: UUID
    content_version: int
    content: str


class DocumentGrantListItem(BaseModel):
    id: UUID
    organization_membership_id: UUID | None
    team_id: UUID | None
    project_id: UUID | None
    status: str
    permissions: list[str]


class DocumentGrantCreate(BaseModel):
    organization_membership_id: UUID | None = None
    team_id: UUID | None = None
    project_id: UUID | None = None
    permissions: set[str] = Field(default_factory=lambda: {"documents.read"})

    @model_validator(mode="after")
    def one_audience(self):
        if sum(v is not None for v in (self.organization_membership_id, self.team_id, self.project_id)) != 1:
            raise ValueError("Exactly one grant audience is required")
        if not self.permissions or not self.permissions <= {"documents.read", "documents.write"}:
            raise ValueError("Unsupported grant permission")
        return self


class DocumentGrantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    document_id: UUID
    organization_membership_id: UUID | None
    team_id: UUID | None
    project_id: UUID | None
    status: str
    created_by_membership_id: UUID
    created_at: datetime
