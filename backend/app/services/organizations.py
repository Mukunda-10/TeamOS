"""Atomic organization onboarding, built-in role seeding and membership lifecycle."""
from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.organization import (
    AuditEvent, Organization, OrganizationInvitation, OrganizationJoinRequest, OrganizationMembership,
    OrganizationRole, Permission, RolePermission,
)
from app.models.user import User, UserStatus
from app.services.registration import normalize_email

PERMISSIONS = {
    "organization.read": "Read organization metadata",
    "organization.update": "Update organization settings",
    "organization.close": "Suspend or close organization",
    "organization.members.read": "List members",
    "organization.members.invite": "Invite members",
    "organization.members.manage": "Suspend or remove members",
    "organization.roles.assign": "Assign member roles",
    "organization.owner.transfer": "Transfer ownership",
    "teams.manage": "Manage teams",
    "teams.read": "Read team metadata and memberships",
    "projects.manage": "Manage projects",
    "projects.read": "Read projects in the organization unless explicitly restricted",
    "tasks.manage": "Manage tasks",
    "tasks.read": "Read tasks through an explicit grant or accessible project inheritance",
    "messages.use": "Use authorized messaging resources",
    "meetings.read": "Read meetings in which the member participates",
    "meetings.manage": "Manage meetings",
    "documents.manage": "Manage authorized documents",
    "documents.read": "Read explicitly shared documents",
    "documents.write": "Edit explicitly shared document content or metadata",
    "notifications.read": "Read and manage personal notifications",
    "activity.read": "Read activity events available to the member",
    "analytics.read": "Read organization analytics",
}
ALL = set(PERMISSIONS)
ROLE_PERMISSIONS = {
    "Owner": ALL,
    "Admin": ALL - {"organization.close", "organization.owner.transfer"},
    "Manager": {"organization.read", "teams.manage", "projects.manage", "tasks.manage",
                "messages.use", "meetings.manage", "documents.manage"},
    "Employee": {"organization.read", "teams.read", "messages.use"},
}
ROLE_PERMISSIONS["Owner"].add("teams.read")
ROLE_PERMISSIONS["Admin"].add("teams.read")
ROLE_PERMISSIONS["Manager"].add("teams.read")
for _role in ("Owner", "Admin", "Manager", "Employee"):
    ROLE_PERMISSIONS[_role].update({"projects.read", "tasks.read", "meetings.read", "documents.read",
                                    "notifications.read", "activity.read"})
ROLE_NAMES = ("Owner", "Admin", "Manager", "Employee")
_ORG_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _audit(db: Session, org_id: UUID, actor_id: UUID | None, action: str,
           target_type: str, target_id: UUID | None, details: dict | None = None) -> None:
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor_id,
                      action=action, target_type=target_type, target_id=target_id,
                      details=details or {}))


def generate_organization_code() -> str:
    """Return a 60-bit public lookup code; the database enforces uniqueness."""
    return "TM-" + "".join(secrets.choice(_ORG_CODE_ALPHABET) for _ in range(12))


def normalize_organization_code(code: str) -> str:
    return code.strip().upper()


def create_organization(db: Session, user: User, name: str) -> Organization:
    if user.status != UserStatus.ACTIVE.value:
        raise PermissionError
    org = Organization(name=name.strip(), join_code=generate_organization_code(),
                       allow_join_requests=True, status="provisioning")
    try:
        db.add(org)
        db.flush()
        catalog: dict[str, Permission] = {}
        for key, description in PERMISSIONS.items():
            values = {"id": uuid4(), "permission_key": key, "description": description}
            table = Permission.__table__
            if db.get_bind().dialect.name == "mysql":
                stmt = mysql_insert(table).values(**values).on_duplicate_key_update(
                    permission_key=table.c.permission_key)
            else:
                stmt = sqlite_insert(table).values(**values).on_conflict_do_nothing(
                    index_elements=[table.c.permission_key])
            db.execute(stmt)
            permission = db.scalar(select(Permission).where(Permission.permission_key == key))
            catalog[key] = permission
        roles: dict[str, OrganizationRole] = {}
        for role_name in ROLE_NAMES:
            role = OrganizationRole(organization_id=org.id, name=role_name, is_system=True)
            db.add(role)
            db.flush()
            roles[role_name] = role
            db.add_all([
                RolePermission(organization_id=org.id, role_id=role.id, permission_id=catalog[key].id)
                for key in ROLE_PERMISSIONS[role_name]
            ])
        owner = OrganizationMembership(
            organization_id=org.id, user_id=user.id, role_id=roles["Owner"].id,
            status="active", joined_at=_now(),
        )
        db.add(owner)
        db.flush()
        org.owner_membership_id = owner.id
        org.status = "active"
        db.flush()
        _audit(db, org.id, owner.id, "organization.created", "organization", org.id)
        db.commit()
        db.refresh(org)
        return org
    except Exception:
        db.rollback()
        raise


def list_user_organizations(db: Session, user: User) -> list[Organization]:
    return list(db.scalars(
        select(Organization)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(OrganizationMembership.user_id == user.id, OrganizationMembership.status == "active",
               Organization.status == "active", Organization.deleted_at.is_(None))
        .order_by(Organization.name)
    ))


def get_organization_by_code(db: Session, code: str) -> Organization | None:
    normalized = normalize_organization_code(code)
    if not re.fullmatch(r"TM-[A-Z2-9]{12}", normalized):
        return None
    return db.scalar(select(Organization).where(
        Organization.join_code == normalized, Organization.status == "active",
        Organization.deleted_at.is_(None)))


def regenerate_organization_code(db: Session, actor: OrganizationMembership) -> Organization:
    organization = db.scalar(select(Organization).where(
        Organization.id == actor.organization_id).with_for_update())
    if organization is None or organization.status != "active" or organization.deleted_at is not None:
        raise LookupError
    # Keep the old code valid until the transaction commits. A database unique
    # constraint remains the final guard against concurrent generation.
    organization.join_code = generate_organization_code()
    _audit(db, actor.organization_id, actor.id, "organization.join_code.regenerated",
           "organization", organization.id, {"code_regenerated": True})
    db.commit()
    db.refresh(organization)
    return organization


def _create_or_activate_membership(db: Session, organization_id: UUID, user: User,
                                   role_id: UUID, now: datetime) -> OrganizationMembership:
    organization = db.scalar(select(Organization).where(
        Organization.id == organization_id).with_for_update())
    if organization is None or organization.status != "active" or organization.deleted_at is not None:
        raise LookupError
    membership = db.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user.id).with_for_update())
    if membership and membership.status == "active":
        raise FileExistsError
    if membership:
        membership.status = "active"
        membership.role_id = role_id
        membership.joined_at = membership.joined_at or now
        membership.deactivated_at = None
    else:
        membership = OrganizationMembership(organization_id=organization_id, user_id=user.id,
                                            role_id=role_id, status="active", joined_at=now)
        db.add(membership)
        db.flush()
    return membership


def _join_request_reviewers(db: Session, organization_id: UUID) -> list[OrganizationMembership]:
    from app.services.authorization import has_permission
    members = db.scalars(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.status == "active")).all()
    return [member for member in members if has_permission(db, member, "organization.members.manage")]


def submit_join_request(db: Session, user: User, organization_id: UUID) -> OrganizationJoinRequest:
    organization = db.scalar(select(Organization).where(
        Organization.id == organization_id).with_for_update())
    if (organization is None or organization.status != "active" or organization.deleted_at is not None
            or not organization.allow_join_requests or user.status != UserStatus.ACTIVE.value):
        raise LookupError
    active_member = db.scalar(select(OrganizationMembership.id).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.status == "active"))
    if active_member:
        raise FileExistsError
    pending = db.scalar(select(OrganizationJoinRequest).where(
        OrganizationJoinRequest.organization_id == organization_id,
        OrganizationJoinRequest.user_id == user.id,
        OrganizationJoinRequest.status == "pending").with_for_update())
    if pending:
        raise FileExistsError
    request = OrganizationJoinRequest(organization_id=organization_id, user_id=user.id, status="pending")
    db.add(request)
    db.flush()
    _audit(db, organization_id, None, "organization.join_request.submitted",
           "organization_join_request", request.id, {"applicant_user_id": str(user.id)})
    from app.services.notifications import add_notification
    for reviewer in _join_request_reviewers(db, organization_id):
        add_notification(db, organization_id, reviewer.id, None,
                         "organization.join_request.created", "organization_join_request",
                         request.id, {"status": "pending"})
    db.commit()
    db.refresh(request)
    return request


def list_join_requests(db: Session, organization_id: UUID,
                       request_status: str | None = None) -> list[tuple[OrganizationJoinRequest, User]]:
    statement = select(OrganizationJoinRequest, User).join(
        User, User.id == OrganizationJoinRequest.user_id).where(
        OrganizationJoinRequest.organization_id == organization_id)
    if request_status:
        statement = statement.where(OrganizationJoinRequest.status == request_status)
    return list(db.execute(statement.order_by(OrganizationJoinRequest.requested_at.desc())))


def list_my_join_requests(db: Session, user: User) -> list[tuple[OrganizationJoinRequest, Organization]]:
    statement = select(OrganizationJoinRequest, Organization).join(
        Organization, Organization.id == OrganizationJoinRequest.organization_id).where(
        OrganizationJoinRequest.user_id == user.id)
    return list(db.execute(statement.order_by(OrganizationJoinRequest.requested_at.desc())))


def approve_join_request(db: Session, actor: OrganizationMembership,
                         request_id: UUID) -> OrganizationMembership:
    # Organization first, then request, matching submission's lock order.
    organization = db.scalar(select(Organization).where(
        Organization.id == actor.organization_id).with_for_update())
    request = db.scalar(select(OrganizationJoinRequest).where(
        OrganizationJoinRequest.organization_id == actor.organization_id,
        OrganizationJoinRequest.id == request_id).with_for_update())
    if organization is None or request is None or request.status != "pending":
        raise LookupError
    user = db.get(User, request.user_id)
    if user is None or user.status != UserStatus.ACTIVE.value:
        raise LookupError
    employee_role = db.scalar(select(OrganizationRole).where(
        OrganizationRole.organization_id == actor.organization_id,
        OrganizationRole.name == "Employee"))
    if employee_role is None:
        raise LookupError
    now = _now()
    membership = _create_or_activate_membership(db, actor.organization_id, user, employee_role.id, now)
    request.status, request.reviewed_by, request.reviewed_at = "approved", actor.user_id, now
    from app.services.notifications import add_notification
    add_notification(db, actor.organization_id, membership.id, actor.id,
                     "organization.join_request.approved", "organization_join_request",
                     request.id, {"status": "approved"})
    _audit(db, actor.organization_id, actor.id, "organization.join_request.approved",
           "organization_join_request", request.id)
    db.commit()
    db.refresh(membership)
    return membership


def reject_join_request(db: Session, actor: OrganizationMembership, request_id: UUID) -> OrganizationJoinRequest:
    request = db.scalar(select(OrganizationJoinRequest).where(
        OrganizationJoinRequest.organization_id == actor.organization_id,
        OrganizationJoinRequest.id == request_id).with_for_update())
    if request is None or request.status != "pending":
        raise LookupError
    now = _now()
    request.status, request.reviewed_by, request.reviewed_at = "rejected", actor.user_id, now
    _audit(db, actor.organization_id, actor.id, "organization.join_request.rejected",
           "organization_join_request", request.id)
    # Applicants without membership rows cannot receive the current
    # membership-scoped notification model. Their own-status endpoint is used.
    db.commit()
    db.refresh(request)
    return request


def cancel_join_request(db: Session, user: User, request_id: UUID,
                        organization_id: UUID | None = None) -> OrganizationJoinRequest:
    statement = select(OrganizationJoinRequest).where(
        OrganizationJoinRequest.id == request_id,
        OrganizationJoinRequest.user_id == user.id)
    if organization_id is not None:
        statement = statement.where(OrganizationJoinRequest.organization_id == organization_id)
    request = db.scalar(statement.with_for_update())
    if request is None or request.status != "pending":
        raise LookupError
    request.status = "cancelled"
    _audit(db, request.organization_id, None, "organization.join_request.cancelled",
           "organization_join_request", request.id, {"applicant_user_id": str(user.id)})
    db.commit()
    db.refresh(request)
    return request


def suspend_organization(db: Session, actor: OrganizationMembership) -> None:
    organization = db.scalar(select(Organization).where(
        Organization.id == actor.organization_id).with_for_update())
    if organization is None:
        raise LookupError
    organization.status = "suspended"
    organization.deleted_at = _now()
    _audit(db, actor.organization_id, actor.id, "organization.suspended",
           "organization", organization.id)
    db.commit()


def list_members(db: Session, org_id: UUID) -> list[OrganizationMembership]:
    return list(db.scalars(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == org_id,
        OrganizationMembership.status != "removed",
    ).order_by(OrganizationMembership.created_at)))


def list_active_member_directory(db: Session, org_id: UUID, limit: int = 100,
                                 offset: int = 0) -> list[dict[str, object]]:
    """Return only display-safe fields for current organization members."""
    rows = db.execute(
        select(OrganizationMembership.id, User.full_name, OrganizationRole.name)
        .join(User, User.id == OrganizationMembership.user_id)
        .join(OrganizationRole, (OrganizationRole.organization_id == OrganizationMembership.organization_id)
              & (OrganizationRole.id == OrganizationMembership.role_id))
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.status == "active",
            User.status == UserStatus.ACTIVE.value,
            Organization.status == "active",
            Organization.deleted_at.is_(None),
        )
        .order_by(User.full_name, OrganizationMembership.id)
        .limit(limit).offset(offset)
    )
    return [
        {"organization_id": org_id, "membership_id": membership_id,
         "user_name": full_name, "role": role_name, "membership_status": "active"}
        for membership_id, full_name, role_name in rows
    ]


def set_membership_status(db: Session, actor: OrganizationMembership,
                          target_id: UUID, new_status: str) -> OrganizationMembership:
    target = db.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == actor.organization_id,
        OrganizationMembership.id == target_id).with_for_update())
    owner_id = db.scalar(select(Organization.owner_membership_id).where(
        Organization.id == actor.organization_id).with_for_update())
    if target is None:
        raise LookupError
    if target.id == actor.id and new_status != "active":
        raise PermissionError
    if target.id == owner_id:
        raise PermissionError
    target.status = new_status
    target.deactivated_at = _now() if new_status != "active" else None
    if new_status == "active" and target.joined_at is None:
        target.joined_at = _now()
    _audit(db, actor.organization_id, actor.id, f"membership.{new_status}", "membership", target.id)
    db.commit()
    db.refresh(target)
    return target


def assign_member_role(db: Session, actor: OrganizationMembership,
                       target_id: UUID, role_id: UUID) -> OrganizationMembership:
    target = db.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == actor.organization_id,
        OrganizationMembership.id == target_id).with_for_update())
    role = db.scalar(select(OrganizationRole).where(
        OrganizationRole.organization_id == actor.organization_id,
        OrganizationRole.id == role_id))
    actor_role = db.get(OrganizationRole, actor.role_id)
    owner_id = db.scalar(select(Organization.owner_membership_id).where(
        Organization.id == actor.organization_id))
    if target is None or role is None:
        raise LookupError
    if role.name == "Owner" or (role.name == "Admin" and actor_role.name != "Owner"):
        raise PermissionError
    if target.id == owner_id:
        raise PermissionError
    target.role_id = role.id
    _audit(db, actor.organization_id, actor.id, "membership.role.changed", "membership",
           target.id, {"role": role.name})
    db.commit()
    db.refresh(target)
    return target


def transfer_owner(db: Session, actor: OrganizationMembership, target_id: UUID) -> None:
    org = db.scalar(select(Organization).where(Organization.id == actor.organization_id).with_for_update())
    target = db.scalar(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == actor.organization_id,
        OrganizationMembership.id == target_id, OrganizationMembership.status == "active").with_for_update())
    roles = {role.name: role for role in db.scalars(select(OrganizationRole).where(
        OrganizationRole.organization_id == actor.organization_id))}
    if not org or org.owner_membership_id != actor.id or not target or target.id == actor.id or "Owner" not in roles or "Admin" not in roles:
        db.rollback()
        raise PermissionError
    org.owner_membership_id = target.id
    target.role_id = roles["Owner"].id
    actor.role_id = roles["Admin"].id
    _audit(db, actor.organization_id, actor.id, "organization.owner.transferred", "membership", target.id)
    db.commit()


def create_invitation(db: Session, actor: OrganizationMembership, email: str,
                      role_id: UUID) -> tuple[OrganizationInvitation, str]:
    normalized = normalize_email(email)
    # Serialize same-organization invitation creation to prevent concurrent
    # requests from creating duplicate active invitations for one address.
    db.scalar(select(Organization).where(
        Organization.id == actor.organization_id).with_for_update())
    role = db.scalar(select(OrganizationRole).where(
        OrganizationRole.organization_id == actor.organization_id,
        OrganizationRole.id == role_id))
    if role is None or role.name == "Owner":
        raise ValueError
    existing_member = db.scalar(select(OrganizationMembership.id).join(
        User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == actor.organization_id,
        User.normalized_email == normalized, OrganizationMembership.status == "active"))
    if existing_member:
        raise FileExistsError
    existing = db.scalar(select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == actor.organization_id,
        OrganizationInvitation.normalized_email == normalized,
        OrganizationInvitation.status == "pending",
        OrganizationInvitation.expires_at > _now()).with_for_update())
    if existing:
        raise FileExistsError
    raw = secrets.token_urlsafe(32)
    invitation = OrganizationInvitation(
        organization_id=actor.organization_id, email=email, normalized_email=normalized,
        role_id=role.id, token_hash=hashlib.sha256(raw.encode()).digest(),
        invited_by_membership_id=actor.id, expires_at=_now() + timedelta(days=7),
    )
    db.add(invitation)
    db.flush()
    _audit(db, actor.organization_id, actor.id, "organization.invitation.created",
           "invitation", invitation.id)
    db.commit()
    db.refresh(invitation)
    return invitation, raw


def list_invitations(db: Session, organization_id: UUID) -> list[OrganizationInvitation]:
    return list(db.scalars(select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.status == "pending",
        OrganizationInvitation.expires_at > _now(),
    ).order_by(OrganizationInvitation.created_at.desc())))


def revoke_invitation(db: Session, actor: OrganizationMembership, invitation_id: UUID) -> None:
    db.scalar(select(Organization).where(Organization.id == actor.organization_id).with_for_update())
    invitation = db.scalar(select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == actor.organization_id,
        OrganizationInvitation.id == invitation_id).with_for_update())
    if invitation is None or invitation.status != "pending":
        raise LookupError
    invitation.status = "revoked"
    _audit(db, actor.organization_id, actor.id, "organization.invitation.revoked",
           "invitation", invitation.id)
    db.commit()


def resend_invitation(db: Session, actor: OrganizationMembership,
                      invitation_id: UUID) -> tuple[OrganizationInvitation, str]:
    db.scalar(select(Organization).where(Organization.id == actor.organization_id).with_for_update())
    invitation = db.scalar(select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == actor.organization_id,
        OrganizationInvitation.id == invitation_id).with_for_update())
    if invitation is None or invitation.status != "pending" or invitation.expires_at <= _now():
        if invitation and invitation.status == "pending":
            invitation.status = "expired"
            db.commit()
        raise LookupError
    raw = secrets.token_urlsafe(32)
    invitation.token_hash = hashlib.sha256(raw.encode()).digest()
    invitation.expires_at = _now() + timedelta(days=7)
    _audit(db, actor.organization_id, actor.id, "organization.invitation.resent",
           "invitation", invitation.id)
    db.commit()
    db.refresh(invitation)
    return invitation, raw


def accept_invitation(db: Session, user: User, token: str) -> OrganizationMembership:
    invitation = db.scalar(select(OrganizationInvitation).where(
        OrganizationInvitation.token_hash == hashlib.sha256(token.encode()).digest()
    ).with_for_update())
    now = _now()
    if not invitation or invitation.status != "pending" or invitation.expires_at <= now:
        if invitation and invitation.status == "pending":
            invitation.status = "expired"
            db.commit()
        raise LookupError
    if user.status != UserStatus.ACTIVE.value or user.normalized_email != invitation.normalized_email:
        db.rollback()
        raise PermissionError
    try:
        member = _create_or_activate_membership(
            db, invitation.organization_id, user, invitation.role_id, now)
    except (FileExistsError, LookupError):
        db.rollback()
        raise
    invitation.status, invitation.accepted_at, invitation.accepted_by_user_id = "accepted", now, user.id
    _audit(db, invitation.organization_id, member.id, "organization.invitation.accepted",
           "invitation", invitation.id)
    db.commit()
    db.refresh(member)
    return member
