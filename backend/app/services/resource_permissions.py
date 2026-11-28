"""Explicit operation grants for team, project, and task memberships.

Organization role permissions remain an independent mandatory gate. These rows
can narrow access, but can never authorize an operation the role denies.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationRole,
    Permission,
    RolePermission,
)
from app.models.user import User, UserStatus


def has_organization_membership_permission(db: Session, organization_id,
                                           membership_id, permission_key: str) -> bool:
    """Check the live organization role baseline for an active membership."""
    return db.scalar(
        select(OrganizationMembership.id)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .join(OrganizationRole, (OrganizationRole.organization_id == OrganizationMembership.organization_id)
              & (OrganizationRole.id == OrganizationMembership.role_id))
        .join(RolePermission, (RolePermission.organization_id == OrganizationRole.organization_id)
              & (RolePermission.role_id == OrganizationRole.id))
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.id == membership_id,
            OrganizationMembership.status == "active",
            Organization.status == "active",
            Organization.deleted_at.is_(None),
            User.status == UserStatus.ACTIVE.value,
            Permission.permission_key == permission_key,
        )
        .limit(1)
    ) is not None


def has_resource_permission(db: Session, grant_model, membership_field: str,
                            organization_id, membership_id, permission_key: str) -> bool:
    member_column = getattr(grant_model, membership_field)
    return db.scalar(select(grant_model.permission_id).join(
        Permission, Permission.id == grant_model.permission_id).where(
            grant_model.organization_id == organization_id,
            member_column == membership_id,
            Permission.permission_key == permission_key,
        ).limit(1)) is not None


def grant_resource_permissions(db: Session, grant_model, membership_field: str,
                               organization_id, resource_membership_id,
                               permission_keys: set[str]) -> None:
    if not permission_keys:
        return
    rows = {permission.permission_key: permission for permission in db.scalars(
        select(Permission).where(Permission.permission_key.in_(permission_keys))
    )}
    if set(rows) != permission_keys:
        raise LookupError("permission")
    for key in sorted(permission_keys):
        db.add(grant_model(organization_id=organization_id,
            **{membership_field: resource_membership_id}, permission_id=rows[key].id))


def replace_resource_permissions(db: Session, grant_model, membership_field: str,
                                 organization_id, resource_membership_id,
                                 permission_keys: set[str]) -> None:
    member_column = getattr(grant_model, membership_field)
    db.query(grant_model).filter(
        grant_model.organization_id == organization_id,
        member_column == resource_membership_id,
    ).delete(synchronize_session=False)
    grant_resource_permissions(db, grant_model, membership_field, organization_id,
                               resource_membership_id, permission_keys)
