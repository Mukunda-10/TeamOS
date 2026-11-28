"""Tenant-scoped team and team-member operations."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import AuditEvent, Organization, OrganizationMembership, Permission
from app.models.team import Team, TeamMembership, TeamMemberPermission
from app.models.user import User, UserStatus
from app.services.organizations import _now
from app.services.resource_permissions import (grant_resource_permissions, has_organization_membership_permission,
    has_resource_permission, replace_resource_permissions)

TEAM_OPERATIONS = {"teams.read", "teams.manage"}


def _team_membership(db: Session, organization_id: UUID, team_id: UUID, member_id: UUID):
    return db.scalar(select(TeamMembership).where(TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id, TeamMembership.organization_membership_id == member_id,
        TeamMembership.status == "active"))


def can_access_team(db: Session, organization_id: UUID, team_id: UUID,
                    member_id: UUID, operation: str) -> bool:
    if not has_organization_membership_permission(db, organization_id, member_id, operation):
        return False
    team = db.scalar(select(Team.id).where(Team.organization_id == organization_id,
        Team.id == team_id, Team.status == "active", Team.deleted_at.is_(None)))
    if team is None:
        return False
    # Absence of a resource membership inherits read-only organization access.
    # Existing rows are explicit: removed rows or missing grants stay denied.
    row = db.scalar(select(TeamMembership).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id,
        TeamMembership.organization_membership_id == member_id))
    if row is None:
        return operation == "teams.read"
    return row.status == "active" and has_resource_permission(db, TeamMemberPermission,
        "team_membership_id", organization_id, row.id, operation)


def create_team(db: Session, organization_id: UUID, actor: OrganizationMembership,
                name: str, description: str | None) -> Team:
    team = Team(organization_id=organization_id, name=name.strip(),
                description=description.strip() if description else None,
                status="active", created_by_membership_id=actor.id)
    db.add(team)
    db.flush()
    member = TeamMembership(organization_id=organization_id, team_id=team.id,
        organization_membership_id=actor.id, status="active")
    db.add(member)
    db.flush()
    grant_resource_permissions(db, TeamMemberPermission, "team_membership_id", organization_id,
        member.id, TEAM_OPERATIONS)
    db.add(AuditEvent(organization_id=organization_id, actor_membership_id=actor.id,
        action="team.created", target_type="team", target_id=team.id, details={}))
    db.commit()
    db.refresh(team)
    return team


def list_teams(db: Session, organization_id: UUID, search: str | None,
               member_id: UUID, limit: int, offset: int) -> list[Team]:
    if not has_organization_membership_permission(db, organization_id, member_id, "teams.read"):
        return []
    any_resource_decision = select(TeamMembership.id).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == Team.id,
        TeamMembership.organization_membership_id == member_id).exists()
    explicit_read = select(TeamMembership.id).where(TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == Team.id, TeamMembership.organization_membership_id == member_id,
        TeamMembership.status == "active", select(TeamMemberPermission.permission_id).join(
        Permission, Permission.id == TeamMemberPermission.permission_id).where(
        TeamMemberPermission.organization_id == organization_id,
        TeamMemberPermission.team_membership_id == TeamMembership.id,
        Permission.permission_key == "teams.read").exists()).exists()
    stmt = select(Team).where(Team.organization_id == organization_id,
        Team.status == "active", Team.deleted_at.is_(None),
        (~any_resource_decision | explicit_read))
    if search:
        stmt = stmt.where(Team.name.ilike(f"%{search.strip()}%"))
    return list(db.scalars(stmt.order_by(Team.name).limit(limit).offset(offset)))


def get_team(db: Session, organization_id: UUID, team_id: UUID, member_id: UUID) -> Team | None:
    if not can_access_team(db, organization_id, team_id, member_id, "teams.read"):
        return None
    return db.scalar(select(Team).where(Team.organization_id == organization_id,
        Team.id == team_id, Team.deleted_at.is_(None)))


def update_team(db: Session, organization_id: UUID, actor: OrganizationMembership,
                team_id: UUID, *, name: str | None, description: str | None,
                status: str | None) -> Team:
    team = db.scalar(select(Team).where(Team.organization_id == organization_id,
        Team.id == team_id, Team.deleted_at.is_(None)).with_for_update())
    if team is None:
        raise LookupError
    if not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise PermissionError
    if name is not None:
        team.name = name.strip()
    if description is not None:
        team.description = description.strip() or None
    if status is not None:
        if status not in {"active", "archived"}:
            raise ValueError
        team.status = status
        team.deleted_at = _now() if status == "archived" else None
    db.add(AuditEvent(organization_id=organization_id, actor_membership_id=actor.id,
        action="team.updated", target_type="team", target_id=team.id, details={}))
    db.commit()
    db.refresh(team)
    return team


def add_team_member(db: Session, organization_id: UUID, actor: OrganizationMembership,
                    team_id: UUID, organization_membership_id: UUID, is_lead: bool,
                    permissions: set[str] | None = None) -> TeamMembership:
    permissions = permissions or {"teams.read"}
    if not permissions or not permissions <= TEAM_OPERATIONS:
        raise ValueError
    team = db.scalar(select(Team).where(Team.organization_id == organization_id,
        Team.id == team_id, Team.deleted_at.is_(None)).with_for_update())
    actor_membership = _team_membership(db, organization_id, team_id, actor.id)
    if team is None or actor_membership is None or not has_resource_permission(db,
            TeamMemberPermission, "team_membership_id", organization_id, actor_membership.id, "teams.manage"):
        raise PermissionError
    if is_lead and "teams.manage" not in permissions:
        raise ValueError
    if any(not has_resource_permission(db, TeamMemberPermission, "team_membership_id",
            organization_id, actor_membership.id, key) for key in permissions):
        raise PermissionError
    org_member = db.scalar(select(OrganizationMembership).join(
        User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.id == organization_membership_id,
        OrganizationMembership.status == "active",
        User.status == UserStatus.ACTIVE.value))
    if team is None or org_member is None:
        raise LookupError
    member = db.scalar(select(TeamMembership).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id,
        TeamMembership.organization_membership_id == organization_membership_id).with_for_update())
    if member is None:
        member = TeamMembership(organization_id=organization_id, team_id=team_id,
                               organization_membership_id=organization_membership_id, status="active")
        db.add(member)
        db.flush()
    elif member.status != "active":
        member.status, member.deleted_at = "active", None
    db.flush()
    replace_resource_permissions(db, TeamMemberPermission, "team_membership_id", organization_id,
        member.id, permissions)
    if is_lead:
        team.lead_membership_id = organization_membership_id
        db.flush()
    db.add(AuditEvent(organization_id=organization_id, actor_membership_id=actor.id,
        action="team.member.added", target_type="team_membership", target_id=member.id, details={}))
    db.commit()
    db.refresh(member)
    return member


def list_team_members(db: Session, organization_id: UUID, team_id: UUID) -> list[TeamMembership]:
    if db.scalar(select(Team.id).where(Team.organization_id == organization_id,
            Team.id == team_id, Team.deleted_at.is_(None))) is None:
        raise LookupError
    return list(db.scalars(select(TeamMembership).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id,
        TeamMembership.status == "active").order_by(TeamMembership.created_at)))


def remove_team_member(db: Session, organization_id: UUID, actor: OrganizationMembership,
                       team_id: UUID, organization_membership_id: UUID) -> None:
    team = db.scalar(select(Team).where(Team.organization_id == organization_id,
        Team.id == team_id).with_for_update())
    if team is None or not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise PermissionError
    member = db.scalar(select(TeamMembership).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id,
        TeamMembership.organization_membership_id == organization_membership_id).with_for_update())
    if team is None or member is None:
        raise LookupError
    if team.lead_membership_id == organization_membership_id:
        team.lead_membership_id = None
    member.status, member.deleted_at = "removed", _now()
    db.add(AuditEvent(organization_id=organization_id, actor_membership_id=actor.id,
        action="team.member.removed", target_type="team_membership", target_id=member.id, details={}))
    db.commit()


def assign_team_lead(db: Session, organization_id: UUID, actor: OrganizationMembership,
                     team_id: UUID, organization_membership_id: UUID) -> Team:
    team = db.scalar(select(Team).where(Team.organization_id == organization_id,
        Team.id == team_id, Team.deleted_at.is_(None)).with_for_update())
    if team is None or not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise PermissionError
    membership = db.scalar(select(TeamMembership).where(
        TeamMembership.organization_id == organization_id,
        TeamMembership.team_id == team_id,
        TeamMembership.organization_membership_id == organization_membership_id,
        TeamMembership.status == "active"))
    if team is None or membership is None:
        raise LookupError
    team.lead_membership_id = organization_membership_id
    db.add(AuditEvent(organization_id=organization_id, actor_membership_id=actor.id,
        action="team.lead.assigned", target_type="team", target_id=team.id,
        details={"membership_id": str(organization_membership_id)}))
    db.commit()
    db.refresh(team)
    return team
