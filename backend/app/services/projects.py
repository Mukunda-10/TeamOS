"""Project operations with explicit member grants and tenant-safe lookups."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import AuditEvent, OrganizationMembership, Permission
from app.models.project import Project, ProjectMembership, ProjectMemberPermission
from app.models.team import Team
from app.models.user import User, UserStatus
from app.services.organizations import _now
from app.services.resource_permissions import (grant_resource_permissions, has_organization_membership_permission,
    has_resource_permission, replace_resource_permissions)

PROJECT_OPERATIONS = {"projects.read", "projects.manage"}


def _project_membership(db: Session, org_id: UUID, project_id: UUID, membership_id: UUID):
    return db.scalar(select(ProjectMembership).where(ProjectMembership.organization_id == org_id,
        ProjectMembership.project_id == project_id,
        ProjectMembership.organization_membership_id == membership_id,
        ProjectMembership.status == "active"))


def project_access(db: Session, org_id: UUID, project_id: UUID, membership_id: UUID,
                   operation: str = "projects.read") -> bool:
    if not has_organization_membership_permission(db, org_id, membership_id, operation):
        return False
    project = db.scalar(select(Project).where(Project.organization_id == org_id,
        Project.id == project_id, Project.status == "active", Project.deleted_at.is_(None)))
    if project is None:
        return False
    # No resource row means the organization baseline read permission applies.
    # Any existing row is an explicit decision: removed or grant-revoked rows
    # must not fall through to the organization default.
    member = db.scalar(select(ProjectMembership).where(
        ProjectMembership.organization_id == org_id,
        ProjectMembership.project_id == project_id,
        ProjectMembership.organization_membership_id == membership_id))
    if member is None:
        return operation == "projects.read"
    return member.status == "active" and has_resource_permission(db,
        ProjectMemberPermission, "project_membership_id", org_id, member.id, operation)


def create_project(db: Session, org_id: UUID, actor: OrganizationMembership, name: str,
                   description: str | None, team_id: UUID | None) -> Project:
    if team_id is not None and db.scalar(select(Team.id).where(Team.organization_id == org_id,
            Team.id == team_id, Team.status == "active", Team.deleted_at.is_(None))) is None:
        raise LookupError("team")
    project = Project(organization_id=org_id, name=name.strip(),
        description=description.strip() if description else None, team_id=team_id,
        created_by_membership_id=actor.id, status="active")
    db.add(project)
    db.flush()
    db.add(ProjectMembership(organization_id=org_id, project_id=project.id,
                             organization_membership_id=actor.id, status="active"))
    db.flush()
    member = _project_membership(db, org_id, project.id, actor.id)
    grant_resource_permissions(db, ProjectMemberPermission, "project_membership_id", org_id,
        member.id, PROJECT_OPERATIONS)
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="project.created", target_type="project", target_id=project.id, details={}))
    db.commit()
    db.refresh(project)
    return project


def get_project(db: Session, org_id: UUID, project_id: UUID, membership_id: UUID) -> Project | None:
    if not project_access(db, org_id, project_id, membership_id):
        return None
    return db.scalar(select(Project).where(Project.organization_id == org_id,
        Project.id == project_id, Project.deleted_at.is_(None)))


def list_projects(db: Session, org_id: UUID, member_id: UUID, search: str | None,
                  limit: int, offset: int) -> list[Project]:
    if not has_organization_membership_permission(db, org_id, member_id, "projects.read"):
        return []
    any_resource_decision = select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id,
        ProjectMembership.project_id == Project.id,
        ProjectMembership.organization_membership_id == member_id,
    ).exists()
    explicit_read = select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id,
        ProjectMembership.project_id == Project.id,
        ProjectMembership.organization_membership_id == member_id,
        ProjectMembership.status == "active",
        select(ProjectMemberPermission.permission_id).join(
        Permission, Permission.id == ProjectMemberPermission.permission_id).where(
            ProjectMemberPermission.organization_id == org_id,
            ProjectMemberPermission.project_membership_id == ProjectMembership.id,
            Permission.permission_key == "projects.read").exists()
    ).exists()
    stmt = select(Project).where(Project.organization_id == org_id,
        (~any_resource_decision | explicit_read),
        Project.status == "active", Project.deleted_at.is_(None))
    if search:
        stmt = stmt.where(Project.name.ilike(f"%{search.strip()}%"))
    return list(db.scalars(stmt.order_by(Project.name).limit(limit).offset(offset)))


def add_project_member(db: Session, org_id: UUID, actor: OrganizationMembership,
                       project_id: UUID, target_id: UUID,
                       permissions: set[str] | None = None) -> ProjectMembership:
    permissions = permissions or {"projects.read"}
    if not permissions or not permissions <= PROJECT_OPERATIONS:
        raise ValueError
    project = db.scalar(select(Project).where(Project.organization_id == org_id,
        Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    actor_membership = _project_membership(db, org_id, project_id, actor.id)
    if project is None or actor_membership is None or not has_resource_permission(db,
            ProjectMemberPermission, "project_membership_id", org_id, actor_membership.id, "projects.manage"):
        raise PermissionError
    if any(not has_resource_permission(db, ProjectMemberPermission, "project_membership_id",
            org_id, actor_membership.id, key) for key in permissions):
        raise PermissionError
    target = db.scalar(select(OrganizationMembership).join(User, User.id == OrganizationMembership.user_id).where(OrganizationMembership.organization_id == org_id,
        OrganizationMembership.id == target_id, OrganizationMembership.status == "active",
        User.status == UserStatus.ACTIVE.value).with_for_update())
    if project is None or target is None:
        raise LookupError
    row = db.scalar(select(ProjectMembership).where(ProjectMembership.organization_id == org_id,
        ProjectMembership.project_id == project_id,
        ProjectMembership.organization_membership_id == target_id).with_for_update())
    if row is None:
        row = ProjectMembership(organization_id=org_id, project_id=project_id,
            organization_membership_id=target_id, status="active")
        db.add(row)
    else:
        row.status, row.deleted_at = "active", None
    db.flush()
    replace_resource_permissions(db, ProjectMemberPermission, "project_membership_id", org_id,
        row.id, permissions)
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="project.member.added", target_type="project", target_id=project_id,
        details={"membership_id": str(target_id)}))
    db.commit()
    db.refresh(row)
    return row


def remove_project_member(db: Session, org_id: UUID, actor: OrganizationMembership,
                          project_id: UUID, target_id: UUID) -> None:
    project = db.scalar(select(Project).where(Project.organization_id == org_id,
        Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if project is None:
        raise LookupError("project")
    actor_link = _project_membership(db, org_id, project_id, actor.id)
    if actor_link is None or not has_resource_permission(db, ProjectMemberPermission,
            "project_membership_id", org_id, actor_link.id, "projects.manage"):
        raise PermissionError
    target = _project_membership(db, org_id, project_id, target_id)
    if target is None:
        raise LookupError("membership")
    if target_id == project.created_by_membership_id:
        raise ValueError("creator")
    target.status, target.deleted_at = "removed", _now()
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="project.member.removed", target_type="project", target_id=project_id,
        details={"membership_id": str(target_id)}))
    db.commit()


def update_project(db: Session, org_id: UUID, actor: OrganizationMembership,
                   project_id: UUID, **changes) -> Project:
    project = db.scalar(select(Project).where(Project.organization_id == org_id,
        Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if project is None:
        raise LookupError
    if not project_access(db, org_id, project_id, actor.id, "projects.manage"):
        raise PermissionError
    for key, value in changes.items():
        if value is not None:
            if key in {"name", "description"} and isinstance(value, str):
                value = value.strip() or None
            if key == "status":
                if value not in {"active", "archived"}:
                    raise ValueError
                project.deleted_at = _now() if value == "archived" else None
            setattr(project, key, value)
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="project.updated", target_type="project", target_id=project.id, details={}))
    db.commit()
    db.refresh(project)
    return project
