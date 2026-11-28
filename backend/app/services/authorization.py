"""Central organization membership and role permission checks."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization, OrganizationMembership, Permission, RolePermission
from app.models.user import User, UserStatus


def membership_for(db: Session, user: User, organization_id: UUID) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == "active",
            Organization.status == "active",
            Organization.deleted_at.is_(None),
            User.status == UserStatus.ACTIVE.value,
        )
    )
    if membership is None:
        raise HTTPException(404, "Organization not found.")
    return membership


def has_permission(db: Session, membership: OrganizationMembership, permission_key: str) -> bool:
    return db.scalar(
        select(Permission.id)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.organization_id == membership.organization_id,
            RolePermission.role_id == membership.role_id,
            Permission.permission_key == permission_key,
        )
    ) is not None


def require_permission(db: Session, user: User, organization_id: UUID, permission_key: str) -> OrganizationMembership:
    membership = membership_for(db, user, organization_id)
    if not has_permission(db, membership, permission_key):
        raise HTTPException(403, "Permission denied.")
    return membership
