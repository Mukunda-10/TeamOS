"""Task endpoints; explicit task or opt-in project inheritance controls visibility."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.tasks import TaskCreate, TaskMemberAdd, TaskMemberResponse, TaskResponse, TaskUpdate
from app.services.authorization import require_permission
from app.services.resource_permissions import has_organization_membership_permission
from app.services.tasks import (add_task_member, create_task, delete_task, get_task,
    list_tasks, remove_task_member, update_task, STATUSES, can_access_task_operation)

router = APIRouter(prefix="/organizations/{organization_id}/tasks", tags=["tasks"])


def _permission(key: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
        return require_permission(db, user, organization_id, key)
    return check


def _task_response(db: Session, actor: OrganizationMembership, task) -> TaskResponse:
    response = TaskResponse.model_validate(task)
    response.can_manage = (
        has_organization_membership_permission(db, actor.organization_id, actor.id, "tasks.manage")
        and can_access_task_operation(db, task, actor.id, "tasks.manage")
    )
    return response


@router.post("", response_model=TaskResponse, status_code=201)
def create(organization_id: UUID, payload: TaskCreate,
           actor: OrganizationMembership = Depends(_permission("tasks.manage")), db: Session = Depends(get_db)):
    try:
        task = create_task(db, organization_id, actor, payload.model_dump())
        return _task_response(db, actor, task)
    except PermissionError:
        raise HTTPException(403, "Project membership is required to create a task in that project.") from None
    except LookupError as exc:
        raise HTTPException(404, f"Referenced {exc.args[0]} not found in this organization.") from None
    except ValueError:
        raise HTTPException(422, "Unsupported task status or priority.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Task could not be created.") from None


@router.get("", response_model=list[TaskResponse])
def list_all(organization_id: UUID, status: str | None = None, project_id: UUID | None = None,
             limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
             actor: OrganizationMembership = Depends(_permission("tasks.read")), db: Session = Depends(get_db)):
    if status is not None and status not in STATUSES:
        raise HTTPException(422, "Unsupported task status.")
    return [_task_response(db, actor, task) for task in
            list_tasks(db, organization_id, actor.id, status, project_id, limit, offset)]


@router.get("/{task_id}", response_model=TaskResponse)
def detail(organization_id: UUID, task_id: UUID,
           actor: OrganizationMembership = Depends(_permission("tasks.read")), db: Session = Depends(get_db)):
    task = get_task(db, organization_id, task_id, actor.id)
    if task is None:
        raise HTTPException(404, "Task not found.")
    return _task_response(db, actor, task)


@router.patch("/{task_id}", response_model=TaskResponse)
def update(organization_id: UUID, task_id: UUID, payload: TaskUpdate,
           actor: OrganizationMembership = Depends(_permission("tasks.manage")), db: Session = Depends(get_db)):
    if get_task(db, organization_id, task_id, actor.id) is None:
        raise HTTPException(404, "Task not found.")
    try:
        task = update_task(db, organization_id, actor, task_id, payload.model_dump(exclude_unset=True))
        return _task_response(db, actor, task)
    except PermissionError:
        raise HTTPException(403, "Resource-level membership and operation permission are required.") from None
    except LookupError as exc:
        raise HTTPException(404, f"Referenced {exc.args[0] if exc.args else 'task'} not found.") from None
    except ValueError:
        raise HTTPException(422, "Unsupported task status or priority.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Task could not be updated.") from None


@router.put("/{task_id}/members/{organization_membership_id}", response_model=TaskMemberResponse)
def grant_member(organization_id: UUID, task_id: UUID, organization_membership_id: UUID,
                 payload: TaskMemberAdd,
                 actor: OrganizationMembership = Depends(_permission("tasks.manage")),
                 db: Session = Depends(get_db)):
    if payload.organization_membership_id != organization_membership_id:
        raise HTTPException(422, "Membership ID in path and body must match.")
    try:
        return add_task_member(db, organization_id, actor, task_id,
            organization_membership_id, payload.permissions)
    except LookupError:
        raise HTTPException(404, "Task or active organization member not found.") from None
    except PermissionError:
        raise HTTPException(403, "Task-level membership or permission is required.") from None
    except ValueError:
        raise HTTPException(422, "Requested task permission grant is invalid.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Task membership could not be updated.") from None


@router.delete("/{task_id}/members/{organization_membership_id}", status_code=204)
def revoke_member(organization_id: UUID, task_id: UUID, organization_membership_id: UUID,
                  actor: OrganizationMembership = Depends(_permission("tasks.manage")),
                  db: Session = Depends(get_db)):
    try:
        remove_task_member(db, organization_id, actor, task_id, organization_membership_id)
    except LookupError:
        raise HTTPException(404, "Task or task membership not found.") from None
    except PermissionError:
        raise HTTPException(403, "Task-level membership or permission is required.") from None
    except ValueError:
        raise HTTPException(409, "The task creator cannot be removed from the task.") from None
    return Response(status_code=204)


@router.delete("/{task_id}", status_code=204)
def remove(organization_id: UUID, task_id: UUID,
           actor: OrganizationMembership = Depends(_permission("tasks.manage")), db: Session = Depends(get_db)):
    if get_task(db, organization_id, task_id, actor.id) is None:
        raise HTTPException(404, "Task not found.")
    try:
        delete_task(db, organization_id, actor, task_id)
    except PermissionError:
        raise HTTPException(403, "Resource-level membership and operation permission are required.") from None
    return Response(status_code=204)
