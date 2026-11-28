"""Project endpoints; org RBAC and project membership are both mandatory."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.projects import ProjectCreate, ProjectMemberCreate, ProjectMemberResponse, ProjectResponse, ProjectUpdate
from app.services.authorization import require_permission
from app.services.projects import (add_project_member, create_project, get_project,
    list_projects, remove_project_member, update_project)

router = APIRouter(prefix="/organizations/{organization_id}/projects", tags=["projects"])


def _permission(key: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
        return require_permission(db, user, organization_id, key)
    return check


@router.post("", response_model=ProjectResponse, status_code=201)
def create(organization_id: UUID, payload: ProjectCreate,
           actor: OrganizationMembership = Depends(_permission("projects.manage")), db: Session = Depends(get_db)):
    try:
        return create_project(db, organization_id, actor, payload.name, payload.description, payload.team_id)
    except LookupError:
        raise HTTPException(404, "Team not found in this organization.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A project with this name already exists.") from None


@router.get("", response_model=list[ProjectResponse])
def list_all(organization_id: UUID, search: str | None = None,
             limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
             actor: OrganizationMembership = Depends(_permission("projects.read")), db: Session = Depends(get_db)):
    return list_projects(db, organization_id, actor.id, search, limit, offset)


@router.get("/{project_id}", response_model=ProjectResponse)
def detail(organization_id: UUID, project_id: UUID,
           actor: OrganizationMembership = Depends(_permission("projects.read")), db: Session = Depends(get_db)):
    project = get_project(db, organization_id, project_id, actor.id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


@router.post("/{project_id}/members", response_model=ProjectMemberResponse, status_code=201)
def add_member(organization_id: UUID, project_id: UUID, payload: ProjectMemberCreate,
               actor: OrganizationMembership = Depends(_permission("projects.manage")), db: Session = Depends(get_db)):
    if get_project(db, organization_id, project_id, actor.id) is None:
        raise HTTPException(404, "Project not found.")
    try:
        return add_project_member(db, organization_id, actor, project_id,
            payload.organization_membership_id, payload.permissions)
    except LookupError:
        raise HTTPException(404, "Project or active organization member not found.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Project membership could not be added.") from None
    except PermissionError:
        raise HTTPException(403, "Project-level membership or permission is required.") from None
    except ValueError:
        raise HTTPException(422, "Requested project permission grant is invalid.") from None


@router.delete("/{project_id}/members/{organization_membership_id}", status_code=204)
def remove_member(organization_id: UUID, project_id: UUID, organization_membership_id: UUID,
                  actor: OrganizationMembership = Depends(_permission("projects.manage")),
                  db: Session = Depends(get_db)):
    try:
        remove_project_member(db, organization_id, actor, project_id, organization_membership_id)
    except LookupError:
        raise HTTPException(404, "Project or project membership not found.") from None
    except PermissionError:
        raise HTTPException(403, "Project-level membership or permission is required.") from None
    except ValueError:
        raise HTTPException(409, "The project creator cannot be removed from the project.") from None


@router.patch("/{project_id}", response_model=ProjectResponse)
def update(organization_id: UUID, project_id: UUID, payload: ProjectUpdate,
           actor: OrganizationMembership = Depends(_permission("projects.manage")), db: Session = Depends(get_db)):
    if get_project(db, organization_id, project_id, actor.id) is None:
        raise HTTPException(404, "Project not found.")
    try:
        return update_project(db, organization_id, actor, project_id, **payload.model_dump(exclude_unset=True))
    except LookupError:
        raise HTTPException(404, "Project not found.") from None
    except ValueError:
        raise HTTPException(422, "Unsupported project status.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A project with this name already exists.") from None
    except PermissionError:
        raise HTTPException(403, "Project-level membership or permission is required.") from None
