"""Organization and membership transport schemas."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    allow_join_requests: bool | None = None

    @model_validator(mode="after")
    def require_an_update(self) -> "OrganizationUpdate":
        if self.name is None and self.allow_join_requests is None:
            raise ValueError("At least one organization field must be updated")
        return self


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    status: str
    owner_membership_id: UUID | None
    created_at: datetime
    join_code: str
    allow_join_requests: bool


class OrganizationLookupResponse(BaseModel):
    name: str
    organization_code: str


class JoinRequestByCode(BaseModel):
    organization_code: str = Field(min_length=15, max_length=15)


class JoinRequestResponse(BaseModel):
    id: UUID
    organization_id: UUID
    status: Literal["pending", "approved", "rejected", "cancelled"]
    requested_at: datetime
    applicant_name: str
    applicant_email: str
    reviewed_at: datetime | None


class MyJoinRequestResponse(BaseModel):
    id: UUID
    status: Literal["pending", "approved", "rejected", "cancelled"]
    requested_at: datetime
    reviewed_at: datetime | None
    organization_name: str
    organization_code: str


class JoinRequestSubmissionResponse(BaseModel):
    id: UUID
    status: Literal["pending", "approved", "rejected", "cancelled"]
    requested_at: datetime
    organization_name: str
    organization_code: str


class JoinRequestDecisionResponse(BaseModel):
    status: Literal["approved", "rejected"]


class JoinSettingsResponse(BaseModel):
    organization_id: UUID
    organization_name: str
    organization_code: str
    allow_join_requests: bool
    can_manage: bool
    can_review: bool


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    user_id: UUID
    role_id: UUID
    status: str
    joined_at: datetime | None


class OrganizationMemberDirectoryItem(BaseModel):
    organization_id: UUID
    membership_id: UUID
    user_name: str
    role: str
    membership_status: Literal["active"]
    is_current_user: bool = False


class MembershipStatusUpdate(BaseModel):
    status: Literal["active", "suspended", "removed"]


class MembershipRoleUpdate(BaseModel):
    role_id: UUID


class OwnerTransferRequest(BaseModel):
    membership_id: UUID


class InvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role_id: UUID


class InvitationResponse(BaseModel):
    id: UUID
    status: str
    expires_at: datetime
    development_token: str | None = None


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)
