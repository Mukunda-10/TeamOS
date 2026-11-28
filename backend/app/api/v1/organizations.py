"""Organization, membership, RBAC and invitation APIs."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.config import settings
from app.core.database import get_db
from app.models.organization import Organization, OrganizationMembership, OrganizationRole
from app.models.user import User
from app.schemas.organizations import (
    InvitationAccept, InvitationCreate, InvitationResponse, MembershipResponse,
    MembershipRoleUpdate, MembershipStatusUpdate, OrganizationCreate,
    OrganizationLookupResponse, OrganizationResponse, OrganizationUpdate, OwnerTransferRequest,
    JoinRequestByCode, JoinRequestDecisionResponse, JoinRequestResponse,
    JoinRequestSubmissionResponse, MyJoinRequestResponse, OrganizationMemberDirectoryItem,
    JoinSettingsResponse,
)
from app.services.rate_limiting import (RateLimitStorageError, admit_shared_attempts, client_ip)
from app.services.authorization import has_permission, require_permission
from app.services.organizations import (
    accept_invitation, create_invitation, create_organization, list_members,
    list_invitations, list_user_organizations, resend_invitation, revoke_invitation,
    assign_member_role, set_membership_status, suspend_organization, transfer_owner,
    approve_join_request, cancel_join_request, get_organization_by_code,
    list_join_requests, list_my_join_requests, regenerate_organization_code,
    reject_join_request, submit_join_request,
    list_active_member_directory,
    _audit,
)
from app.services.invitation_delivery import get_invitation_provider

router = APIRouter(prefix="/organizations", tags=["organizations"])


def permission_dependency(permission: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user),
              db: Session = Depends(get_db)) -> OrganizationMembership:
        return require_permission(db, user, organization_id, permission)
    return check


def _rate_limit(request: Request, db: Session, limits: list[tuple[str, str, int]]) -> None:
    peer = request.client.host if request.client else None
    ip = client_ip(peer, request.headers.get("x-forwarded-for"))
    try:
        admit_shared_attempts(db, [(scope, identifier or ip, maximum) for scope, identifier, maximum in limits])
    except RateLimitStorageError:
        raise HTTPException(503, "Organization discovery is temporarily unavailable.") from None


@router.get("/lookup/{organization_code}", response_model=OrganizationLookupResponse)
def lookup_organization(organization_code: str, request: Request,
                        db: Session = Depends(get_db)) -> OrganizationLookupResponse:
    _rate_limit(request, db, [("org_lookup_ip", "", settings.organization_lookup_ip_limit)])
    organization = get_organization_by_code(db, organization_code)
    if organization is None:
        raise HTTPException(404, "Organization is unavailable.")
    return OrganizationLookupResponse(name=organization.name, organization_code=organization.join_code)


@router.get("/join-requests/mine", response_model=list[MyJoinRequestResponse])
def my_join_requests(user: User = Depends(get_current_active_user),
                     db: Session = Depends(get_db)) -> list[MyJoinRequestResponse]:
    return [MyJoinRequestResponse(
        id=row.id, status=row.status, requested_at=row.requested_at, reviewed_at=row.reviewed_at,
        organization_name=organization.name, organization_code=organization.join_code,
    ) for row, organization in list_my_join_requests(db, user)]


@router.delete("/join-requests/{request_id}", status_code=204)
def cancel_my_join_request(request_id: UUID, user: User = Depends(get_current_active_user),
                           db: Session = Depends(get_db)) -> None:
    try:
        cancel_join_request(db, user, request_id)
    except LookupError:
        raise HTTPException(404, "Pending join request not found.") from None


@router.post("/join-requests", response_model=JoinRequestSubmissionResponse, status_code=201)
def request_by_code(payload: JoinRequestByCode, request: Request,
                    user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> JoinRequestSubmissionResponse:
    _rate_limit(request, db, [
        ("org_join_ip", "", settings.organization_join_request_ip_limit),
        ("org_join_user", str(user.id), settings.organization_join_request_user_limit),
    ])
    organization = get_organization_by_code(db, payload.organization_code)
    if organization is None:
        raise HTTPException(404, "Organization is unavailable.")
    try:
        row = submit_join_request(db, user, organization.id)
    except LookupError:
        raise HTTPException(404, "Organization is unavailable.") from None
    except FileExistsError:
        raise HTTPException(409, "A join request cannot be submitted for this organization.") from None
    return JoinRequestSubmissionResponse(id=row.id, status=row.status, requested_at=row.requested_at,
        organization_name=organization.name, organization_code=organization.join_code)


@router.post("/{organization_id}/join-requests", response_model=JoinRequestSubmissionResponse, status_code=201)
def request_by_id(organization_id: UUID, request: Request,
                  user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> JoinRequestSubmissionResponse:
    _rate_limit(request, db, [
        ("org_join_ip", "", settings.organization_join_request_ip_limit),
        ("org_join_user", str(user.id), settings.organization_join_request_user_limit),
    ])
    try:
        row = submit_join_request(db, user, organization_id)
    except LookupError:
        raise HTTPException(404, "Organization is unavailable.") from None
    except FileExistsError:
        raise HTTPException(409, "A join request cannot be submitted for this organization.") from None
    organization = db.get(Organization, organization_id)
    return JoinRequestSubmissionResponse(id=row.id, status=row.status, requested_at=row.requested_at,
        organization_name=organization.name, organization_code=organization.join_code)


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create(payload: OrganizationCreate, user: User = Depends(get_current_active_user),
           db: Session = Depends(get_db)):
    try:
        return create_organization(db, user, payload.name)
    except PermissionError:
        raise HTTPException(403, "Active account required.") from None


@router.get("", response_model=list[OrganizationResponse])
def list_mine(user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    return list_user_organizations(db, user)


@router.get("/{organization_id}", response_model=OrganizationResponse)
def detail(organization_id: UUID, membership: OrganizationMembership = Depends(permission_dependency("organization.read")),
           db: Session = Depends(get_db)):
    return db.get(Organization, membership.organization_id)


@router.patch("/{organization_id}", response_model=OrganizationResponse)
def update(organization_id: UUID, payload: OrganizationUpdate,
           membership: OrganizationMembership = Depends(permission_dependency("organization.update")),
           db: Session = Depends(get_db)):
    org = db.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
    if org is None:
        raise HTTPException(404, "Organization not found.")
    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.allow_join_requests is not None and payload.allow_join_requests != org.allow_join_requests:
        org.allow_join_requests = payload.allow_join_requests
        _audit(db, membership.organization_id, membership.id,
               "organization.join_requests.setting_changed", "organization", org.id,
               {"allow_join_requests": payload.allow_join_requests})
    db.commit()
    db.refresh(org)
    return org


@router.get("/{organization_id}/join-settings", response_model=JoinSettingsResponse)
def join_settings(organization_id: UUID,
                  actor: OrganizationMembership = Depends(permission_dependency("organization.read")),
                  db: Session = Depends(get_db)) -> JoinSettingsResponse:
    organization = db.get(Organization, organization_id)
    if organization is None or organization.status != "active" or organization.deleted_at is not None:
        raise HTTPException(404, "Organization not found.")
    return JoinSettingsResponse(
        organization_id=organization.id, organization_name=organization.name,
        organization_code=organization.join_code, allow_join_requests=organization.allow_join_requests,
        can_manage=has_permission(db, actor, "organization.update"),
        can_review=has_permission(db, actor, "organization.members.manage"),
    )


@router.post("/{organization_id}/join-code/regenerate", response_model=OrganizationResponse)
def regenerate_join_code(organization_id: UUID,
                         actor: OrganizationMembership = Depends(permission_dependency("organization.update")),
                         db: Session = Depends(get_db)):
    try:
        return regenerate_organization_code(db, actor)
    except LookupError:
        raise HTTPException(404, "Organization not found.") from None


@router.get("/{organization_id}/join-requests", response_model=list[JoinRequestResponse])
def organization_join_requests(organization_id: UUID,
                               request_status: Literal["pending", "approved", "rejected", "cancelled"] | None = Query(default=None, alias="status"),
                               _actor: OrganizationMembership = Depends(permission_dependency("organization.members.manage")),
                               db: Session = Depends(get_db)) -> list[JoinRequestResponse]:
    return [JoinRequestResponse(
        id=row.id, organization_id=row.organization_id, status=row.status,
        requested_at=row.requested_at, applicant_name=applicant.full_name,
        applicant_email=applicant.email, reviewed_at=row.reviewed_at,
    ) for row, applicant in list_join_requests(db, organization_id, request_status)]


@router.post("/{organization_id}/join-requests/{request_id}/approve", response_model=JoinRequestDecisionResponse)
def approve_request(organization_id: UUID, request_id: UUID,
                    actor: OrganizationMembership = Depends(permission_dependency("organization.members.manage")),
                    db: Session = Depends(get_db)) -> JoinRequestDecisionResponse:
    try:
        approve_join_request(db, actor, request_id)
    except LookupError:
        raise HTTPException(404, "Pending join request not found.") from None
    except FileExistsError:
        raise HTTPException(409, "The applicant already has an active membership.") from None
    return JoinRequestDecisionResponse(status="approved")


@router.post("/{organization_id}/join-requests/{request_id}/reject", response_model=JoinRequestDecisionResponse)
def reject_request(organization_id: UUID, request_id: UUID,
                   actor: OrganizationMembership = Depends(permission_dependency("organization.members.manage")),
                   db: Session = Depends(get_db)) -> JoinRequestDecisionResponse:
    try:
        reject_join_request(db, actor, request_id)
    except LookupError:
        raise HTTPException(404, "Pending join request not found.") from None
    return JoinRequestDecisionResponse(status="rejected")


@router.delete("/{organization_id}/join-requests/{request_id}", status_code=204)
def cancel_request(organization_id: UUID, request_id: UUID,
                   user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> None:
    try:
        cancel_join_request(db, user, request_id, organization_id)
    except LookupError:
        raise HTTPException(404, "Pending join request not found.") from None


@router.post("/{organization_id}/deactivate", status_code=204)
def deactivate(organization_id: UUID,
               actor: OrganizationMembership = Depends(permission_dependency("organization.close")),
               db: Session = Depends(get_db)):
    suspend_organization(db, actor)


@router.get("/{organization_id}/members", response_model=list[MembershipResponse])
def members(organization_id: UUID,
            _membership: OrganizationMembership = Depends(permission_dependency("organization.members.read")),
            db: Session = Depends(get_db)):
    return list_members(db, organization_id)


@router.get("/{organization_id}/members/directory", response_model=list[OrganizationMemberDirectoryItem])
def member_directory(organization_id: UUID,
                     limit: int = Query(default=100, ge=1, le=100),
                     offset: int = Query(default=0, ge=0),
                     _membership: OrganizationMembership = Depends(permission_dependency("organization.read")),
                     db: Session = Depends(get_db)) -> list[OrganizationMemberDirectoryItem]:
    return [OrganizationMemberDirectoryItem(**row, is_current_user=row["membership_id"] == _membership.id) for row in
            list_active_member_directory(db, organization_id, limit, offset)]


@router.patch("/{organization_id}/members/{membership_id}", response_model=MembershipResponse)
def update_membership(organization_id: UUID, membership_id: UUID, payload: MembershipStatusUpdate,
                      actor: OrganizationMembership = Depends(permission_dependency("organization.members.manage")),
                      db: Session = Depends(get_db)):
    try:
        member = set_membership_status(db, actor, membership_id, payload.status)
    except LookupError:
        raise HTTPException(404, "Membership not found.") from None
    except PermissionError:
        raise HTTPException(409, "Transfer ownership or use another administrator before changing this membership.") from None
    return member


@router.patch("/{organization_id}/members/{membership_id}/role", response_model=MembershipResponse)
def update_member_role(organization_id: UUID, membership_id: UUID, payload: MembershipRoleUpdate,
                       actor: OrganizationMembership = Depends(permission_dependency("organization.roles.assign")),
                       db: Session = Depends(get_db)):
    try:
        return assign_member_role(db, actor, membership_id, payload.role_id)
    except LookupError:
        raise HTTPException(404, "Membership or role not found.")
    except PermissionError:
        raise HTTPException(403, "Role assignment is not permitted.") from None


@router.post("/{organization_id}/transfer-ownership", status_code=204)
def transfer(organization_id: UUID, payload: OwnerTransferRequest,
             actor: OrganizationMembership = Depends(permission_dependency("organization.owner.transfer")),
             db: Session = Depends(get_db)):
    try:
        transfer_owner(db, actor, payload.membership_id)
    except PermissionError:
        raise HTTPException(403, "Owner transfer is not permitted.") from None


@router.post("/{organization_id}/invitations", response_model=InvitationResponse, status_code=201)
def invite(organization_id: UUID, payload: InvitationCreate,
           actor: OrganizationMembership = Depends(permission_dependency("organization.members.invite")),
           db: Session = Depends(get_db)):
    try:
        provider = get_invitation_provider(settings.app_env)
    except RuntimeError:
        raise HTTPException(503, "Invitation email delivery is not configured.") from None
    try:
        invitation, raw_token = create_invitation(db, actor, payload.email, payload.role_id)
    except ValueError:
        raise HTTPException(422, "Invalid invitation role.") from None
    except FileExistsError:
        raise HTTPException(409, "An active membership or invitation already exists.") from None
    if settings.app_env.lower() not in {"production", "prod"}:
        provider.send_invitation(payload.email,
            f"{settings.cors_origin_list[0]}/accept-invitation?token={raw_token}")
    return InvitationResponse(id=invitation.id, status=invitation.status,
        expires_at=invitation.expires_at,
        development_token=raw_token if settings.app_env.lower() not in {"production", "prod"} else None)


@router.get("/{organization_id}/invitations", response_model=list[InvitationResponse])
def invitations(organization_id: UUID,
                _actor: OrganizationMembership = Depends(permission_dependency("organization.members.read")),
                db: Session = Depends(get_db)):
    return [InvitationResponse(id=row.id, status=row.status, expires_at=row.expires_at)
            for row in list_invitations(db, organization_id)]


@router.post("/{organization_id}/invitations/{invitation_id}/resend", response_model=InvitationResponse)
def resend(organization_id: UUID, invitation_id: UUID,
           actor: OrganizationMembership = Depends(permission_dependency("organization.members.invite")),
           db: Session = Depends(get_db)):
    try:
        provider = get_invitation_provider(settings.app_env)
    except RuntimeError:
        raise HTTPException(503, "Invitation email delivery is not configured.") from None
    try:
        row, token = resend_invitation(db, actor, invitation_id)
    except LookupError:
        raise HTTPException(404, "Invitation not found or expired.") from None
    if settings.app_env.lower() not in {"production", "prod"}:
        provider.send_invitation(row.email, f"{settings.cors_origin_list[0]}/accept-invitation?token={token}")
    return InvitationResponse(id=row.id, status=row.status, expires_at=row.expires_at,
        development_token=token if settings.app_env.lower() not in {"production", "prod"} else None)


@router.delete("/{organization_id}/invitations/{invitation_id}", status_code=204)
def revoke(organization_id: UUID, invitation_id: UUID,
           actor: OrganizationMembership = Depends(permission_dependency("organization.members.invite")),
           db: Session = Depends(get_db)):
    try:
        revoke_invitation(db, actor, invitation_id)
    except LookupError:
        raise HTTPException(404, "Invitation not found.") from None


@router.post("/invitations/accept", response_model=MembershipResponse)
def accept(payload: InvitationAccept, user: User = Depends(get_current_active_user),
           db: Session = Depends(get_db)):
    try:
        return accept_invitation(db, user, payload.token)
    except LookupError:
        raise HTTPException(410, "Invitation is invalid or expired.") from None
    except PermissionError:
        raise HTTPException(403, "Invitation is not valid for this account.") from None
    except FileExistsError:
        raise HTTPException(409, "Membership is already active.") from None
