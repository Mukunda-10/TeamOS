"""Organization-scoped team API."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.team import Team
from app.models.user import User
from app.schemas.teams import TeamCreate, TeamMemberAdd, TeamMemberResponse, TeamResponse, TeamUpdate
from app.services.authorization import require_permission
from app.services.teams import (
    add_team_member, assign_team_lead, can_access_team, create_team, get_team, list_team_members,
    list_teams, remove_team_member, update_team,
)

router = APIRouter(prefix="/organizations/{organization_id}/teams", tags=["teams"])


def permission_dependency(permission: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user),
              db: Session = Depends(get_db)) -> OrganizationMembership:
        return require_permission(db, user, organization_id, permission)
    return check


@router.post("", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create(organization_id: UUID, payload: TeamCreate,
           actor: OrganizationMembership = Depends(permission_dependency("teams.manage")),
           db: Session = Depends(get_db)):
    try:
        return create_team(db, organization_id, actor, payload.name, payload.description)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A team with this name already exists.") from None


@router.get("", response_model=list[TeamResponse])
def list_all(organization_id: UUID, search: str | None = None,
             limit: int = Query(default=50, ge=1, le=100),
             offset: int = Query(default=0, ge=0),
             actor: OrganizationMembership = Depends(permission_dependency("teams.read")),
             db: Session = Depends(get_db)):
    return list_teams(db, organization_id, search, actor.id, limit, offset)


@router.get("/{team_id}", response_model=TeamResponse)
def detail(organization_id: UUID, team_id: UUID,
           actor: OrganizationMembership = Depends(permission_dependency("teams.read")),
           db: Session = Depends(get_db)):
    team = get_team(db, organization_id, team_id, actor.id)
    if team is None:
        raise HTTPException(404, "Team not found.")
    return team


@router.patch("/{team_id}", response_model=TeamResponse)
def update(organization_id: UUID, team_id: UUID, payload: TeamUpdate,
           actor: OrganizationMembership = Depends(permission_dependency("teams.manage")),
           db: Session = Depends(get_db)):
    if not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise HTTPException(404, "Team not found.")
    try:
        return update_team(db, organization_id, actor, team_id,
            name=payload.name, description=payload.description, status=payload.status)
    except LookupError:
        raise HTTPException(404, "Team not found.") from None
    except ValueError:
        raise HTTPException(422, "Unsupported team status.") from None
    except PermissionError:
        raise HTTPException(403, "Team-level membership or permission is required.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A team with this name already exists.") from None


@router.get("/{team_id}/members", response_model=list[TeamMemberResponse])
def members(organization_id: UUID, team_id: UUID,
            actor: OrganizationMembership = Depends(permission_dependency("teams.read")),
            db: Session = Depends(get_db)):
    if not can_access_team(db, organization_id, team_id, actor.id, "teams.read"):
        raise HTTPException(404, "Team not found.")
    try:
        return list_team_members(db, organization_id, team_id)
    except LookupError:
        raise HTTPException(404, "Team not found.") from None


@router.post("/{team_id}/members", response_model=TeamMemberResponse, status_code=201)
def add_member(organization_id: UUID, team_id: UUID, payload: TeamMemberAdd,
               actor: OrganizationMembership = Depends(permission_dependency("teams.manage")),
               db: Session = Depends(get_db)):
    try:
        return add_team_member(db, organization_id, actor, team_id,
                               payload.organization_membership_id, payload.is_lead, payload.permissions)
    except LookupError:
        raise HTTPException(404, "Team or active organization member not found.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Team membership could not be added.") from None
    except PermissionError:
        raise HTTPException(403, "Team-level membership or permission is required.") from None
    except ValueError:
        raise HTTPException(422, "Requested team permission grant is invalid.") from None


@router.delete("/{team_id}/members/{organization_membership_id}", status_code=204)
def remove_member(organization_id: UUID, team_id: UUID, organization_membership_id: UUID,
                  actor: OrganizationMembership = Depends(permission_dependency("teams.manage")),
                  db: Session = Depends(get_db)):
    if not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise HTTPException(404, "Team not found.")
    try:
        remove_team_member(db, organization_id, actor, team_id, organization_membership_id)
    except LookupError:
        raise HTTPException(404, "Team membership not found.") from None
    except PermissionError:
        raise HTTPException(403, "Team-level membership or permission is required.") from None


@router.put("/{team_id}/lead/{organization_membership_id}", response_model=TeamResponse)
def set_lead(organization_id: UUID, team_id: UUID, organization_membership_id: UUID,
             actor: OrganizationMembership = Depends(permission_dependency("teams.manage")),
             db: Session = Depends(get_db)):
    if not can_access_team(db, organization_id, team_id, actor.id, "teams.manage"):
        raise HTTPException(404, "Team not found.")
    try:
        return assign_team_lead(db, organization_id, actor, team_id, organization_membership_id)
    except LookupError:
        raise HTTPException(404, "Active team membership not found.") from None
    except PermissionError:
        raise HTTPException(403, "Team-level membership or permission is required.") from None
