"""Task operations; task and project membership grants are checked per request."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import AuditEvent, OrganizationMembership, Permission
from app.models.project import Project, ProjectMembership, ProjectMemberPermission
from app.models.task import Task, TaskMembership, TaskMemberPermission
from app.models.team import Team, TeamMembership, TeamMemberPermission
from app.models.user import User, UserStatus
from app.services.projects import project_access
from app.services.resource_permissions import (grant_resource_permissions, has_organization_membership_permission,
    has_resource_permission, replace_resource_permissions)
from app.services.teams import can_access_team

STATUSES = {"todo", "in_progress", "blocked", "completed", "cancelled"}
PRIORITIES = {"low", "normal", "high", "urgent"}


def can_access_task(db: Session, task: Task, member_id: UUID) -> bool:
    task_membership = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == task.organization_id,
        TaskMembership.task_id == task.id, TaskMembership.organization_membership_id == member_id))
    if task_membership is not None:
        # An explicit task row takes precedence over inherited project/team
        # visibility, including a removed row or a revoked tasks.read grant.
        return (task_membership.status == "active"
            and has_organization_membership_permission(db, task.organization_id, member_id, "tasks.read")
            and has_resource_permission(db, TaskMemberPermission,
                "task_membership_id", task.organization_id, task_membership.id, "tasks.read"))
    if task.project_id is not None and task.inherit_project_access:
        if project_access(db, task.organization_id, task.project_id, member_id, "projects.read"):
            return True
    if task.team_id is not None and task.inherit_team_access:
        if can_access_team(db, task.organization_id, task.team_id, member_id, "teams.read"):
            return True
    return False


def get_task(db: Session, org_id: UUID, task_id: UUID, member_id: UUID) -> Task | None:
    task = db.scalar(select(Task).where(Task.organization_id == org_id, Task.id == task_id,
        Task.deleted_at.is_(None)))
    return task if task and can_access_task(db, task, member_id) else None


def list_tasks(db: Session, org_id: UUID, member_id: UUID, status: str | None,
               project_id: UUID | None, limit: int, offset: int) -> list[Task]:
    if not has_organization_membership_permission(db, org_id, member_id, "tasks.read"):
        return []
    stmt = select(Task).where(Task.organization_id == org_id, Task.deleted_at.is_(None))
    direct_read = select(TaskMembership.id).where(TaskMembership.organization_id == org_id,
            TaskMembership.task_id == Task.id, TaskMembership.organization_membership_id == member_id,
            TaskMembership.status == "active",
            select(TaskMemberPermission.permission_id).join(Permission,
                Permission.id == TaskMemberPermission.permission_id).where(
                TaskMemberPermission.organization_id == org_id,
                TaskMemberPermission.task_membership_id == TaskMembership.id,
                Permission.permission_key == "tasks.read").exists()).exists()
    task_decision_exists = select(TaskMembership.id).where(
        TaskMembership.organization_id == org_id, TaskMembership.task_id == Task.id,
        TaskMembership.organization_membership_id == member_id).exists()
    project_any_decision = select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id, ProjectMembership.project_id == Project.id,
        ProjectMembership.organization_membership_id == member_id).exists()
    project_explicit_read = select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id, ProjectMembership.project_id == Project.id,
        ProjectMembership.organization_membership_id == member_id, ProjectMembership.status == "active",
        select(ProjectMemberPermission.permission_id).join(Permission,
            Permission.id == ProjectMemberPermission.permission_id).where(
            ProjectMemberPermission.organization_id == org_id,
            ProjectMemberPermission.project_membership_id == ProjectMembership.id,
            Permission.permission_key == "projects.read").exists()).exists()
    project_read = select(Project.id).where(
        Project.organization_id == org_id, Project.id == Task.project_id,
        Project.status == "active", Project.deleted_at.is_(None),
        (~project_any_decision | project_explicit_read)).exists()
    team_any_decision = select(TeamMembership.id).where(
        TeamMembership.organization_id == org_id, TeamMembership.team_id == Team.id,
        TeamMembership.organization_membership_id == member_id).exists()
    team_explicit_read = select(TeamMembership.id).where(
        TeamMembership.organization_id == org_id, TeamMembership.team_id == Team.id,
        TeamMembership.organization_membership_id == member_id, TeamMembership.status == "active",
        select(TeamMemberPermission.permission_id).join(Permission,
            Permission.id == TeamMemberPermission.permission_id).where(
            TeamMemberPermission.organization_id == org_id,
            TeamMemberPermission.team_membership_id == TeamMembership.id,
            Permission.permission_key == "teams.read").exists()).exists()
    team_read = select(Team.id).where(
        Team.organization_id == org_id, Team.id == Task.team_id,
        Team.status == "active", Team.deleted_at.is_(None),
        (~team_any_decision | team_explicit_read)).exists()
    can_read_projects = has_organization_membership_permission(db, org_id, member_id, "projects.read")
    can_read_teams = has_organization_membership_permission(db, org_id, member_id, "teams.read")
    stmt = stmt.where(
        direct_read |
        ((~task_decision_exists) & Task.project_id.is_not(None) & Task.inherit_project_access.is_(True)
         & project_read if can_read_projects else False) |
        ((~task_decision_exists) & Task.team_id.is_not(None) & Task.inherit_team_access.is_(True)
         & team_read if can_read_teams else False)
    )
    if status:
        stmt = stmt.where(Task.status == status)
    if project_id:
        stmt = stmt.where(Task.project_id == project_id)
    return list(db.scalars(stmt.order_by(Task.due_at.is_(None), Task.due_at, Task.created_at.desc()).limit(limit).offset(offset)))


def create_task(db: Session, org_id: UUID, actor: OrganizationMembership, fields: dict) -> Task:
    project_id = fields.get("project_id")
    if project_id is not None:
        project = db.scalar(select(Project).where(Project.organization_id == org_id,
            Project.id == project_id, Project.status == "active", Project.deleted_at.is_(None)).with_for_update())
        if project is None:
            raise LookupError("project")
        if not project_access(db, org_id, project_id, actor.id, "projects.manage"):
            raise PermissionError
    if fields.get("team_id") is not None:
        if db.scalar(select(Team.id).where(Team.organization_id == org_id,
                Team.id == fields["team_id"], Team.status == "active", Team.deleted_at.is_(None)).with_for_update()) is None:
            raise LookupError("team")
    if fields.get("team_id") is not None and not can_access_team(db, org_id,
            fields["team_id"], actor.id, "teams.manage"):
        raise PermissionError
    assignee_id = fields.get("assignee_membership_id")
    if assignee_id is not None and db.scalar(select(OrganizationMembership.id).join(
        User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == org_id, OrganizationMembership.id == assignee_id,
        OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value)) is None:
        raise LookupError("assignee")
    task = Task(organization_id=org_id, created_by_membership_id=actor.id, **fields)
    if task.status not in STATUSES or task.priority not in PRIORITIES:
        raise ValueError
    db.add(task)
    db.flush()
    grants = {actor.id}
    if assignee_id is not None:
        grants.add(assignee_id)
    for member_id in grants:
        member = TaskMembership(organization_id=org_id, task_id=task.id,
            organization_membership_id=member_id, status="active")
        db.add(member)
        db.flush()
        grant_resource_permissions(db, TaskMemberPermission, "task_membership_id", org_id,
            member.id, {"tasks.read", "tasks.manage"} if member_id == actor.id else {"tasks.read"})
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="task.created", target_type="task", target_id=task.id, details={}))
    if assignee_id is not None and assignee_id != actor.id:
        from app.services.notifications import add_notification
        add_notification(db, org_id, assignee_id, actor.id, "task.assigned", "task", task.id,
                         {"title": task.title})
    db.commit()
    db.refresh(task)
    return task


def update_task(db: Session, org_id: UUID, actor: OrganizationMembership,
                task_id: UUID, changes: dict) -> Task:
    task = db.scalar(select(Task).where(Task.organization_id == org_id,
        Task.id == task_id, Task.deleted_at.is_(None)).with_for_update())
    if task is None:
        raise LookupError
    if not can_access_task_operation(db, task, actor.id, "tasks.manage"):
        raise PermissionError
    previous_assignee_id = task.assignee_membership_id
    new_project = changes.get("project_id", task.project_id)
    if new_project is not None:
        project = db.scalar(select(Project).where(Project.organization_id == org_id,
            Project.id == new_project, Project.status == "active", Project.deleted_at.is_(None)).with_for_update())
        if project is None:
            raise LookupError("project")
        # Assigning a task requires project access at both the old and new locations.
        if not project_access(db, org_id, new_project, actor.id, "projects.manage"):
            raise PermissionError
    assignee_id = changes.get("assignee_membership_id", task.assignee_membership_id)
    new_team = changes.get("team_id", task.team_id)
    if new_team is not None:
        if db.scalar(select(Team.id).where(Team.organization_id == org_id, Team.id == new_team,
                Team.status == "active", Team.deleted_at.is_(None)).with_for_update()) is None:
            raise LookupError("team")
        if not can_access_team(db, org_id, new_team, actor.id, "teams.manage"):
            raise PermissionError
    if assignee_id is not None and db.scalar(select(OrganizationMembership.id).join(
        User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == org_id, OrganizationMembership.id == assignee_id,
        OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value)) is None:
        raise LookupError("assignee")
    for key, value in changes.items():
        if value is not None or key in {"project_id", "team_id", "assignee_membership_id", "due_at"}:
            setattr(task, key, value.strip() or None if key in {"title", "description"} and value else value)
    if task.status not in STATUSES or task.priority not in PRIORITIES:
        raise ValueError
    if assignee_id is not None:
        existing = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == org_id,
            TaskMembership.task_id == task_id, TaskMembership.organization_membership_id == assignee_id).with_for_update())
        if existing is None:
            existing = TaskMembership(organization_id=org_id, task_id=task_id,
                organization_membership_id=assignee_id, status="active")
            db.add(existing)
            db.flush()
            grant_resource_permissions(db, TaskMemberPermission, "task_membership_id", org_id,
                existing.id, {"tasks.read"})
        else:
            existing.status, existing.deleted_at = "active", None
        if assignee_id != previous_assignee_id and assignee_id != actor.id:
            from app.services.notifications import add_notification
            add_notification(db, org_id, assignee_id, actor.id, "task.assigned", "task", task.id,
                             {"title": task.title})
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="task.updated", target_type="task", target_id=task.id, details={}))
    db.commit()
    db.refresh(task)
    return task


def add_task_member(db: Session, org_id: UUID, actor: OrganizationMembership,
                    task_id: UUID, target_id: UUID, permissions: set[str]) -> TaskMembership:
    task = db.scalar(select(Task).where(Task.organization_id == org_id, Task.id == task_id,
        Task.deleted_at.is_(None)).with_for_update())
    if task is None:
        raise LookupError("task")
    if not can_access_task_operation(db, task, actor.id, "tasks.manage"):
        raise PermissionError
    allowed = {"tasks.read", "tasks.manage"}
    if not permissions or not permissions <= allowed:
        raise ValueError
    actor_link = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == org_id,
        TaskMembership.task_id == task_id, TaskMembership.organization_membership_id == actor.id,
        TaskMembership.status == "active"))
    if any(not has_resource_permission(db, TaskMemberPermission, "task_membership_id",
            org_id, actor_link.id, key) for key in permissions):
        raise PermissionError
    target = db.scalar(select(OrganizationMembership).join(User, User.id == OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id == org_id, OrganizationMembership.id == target_id,
        OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value).with_for_update())
    if target is None:
        raise LookupError("member")
    member = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == org_id,
        TaskMembership.task_id == task_id, TaskMembership.organization_membership_id == target_id).with_for_update())
    if member is None:
        member = TaskMembership(organization_id=org_id, task_id=task_id,
            organization_membership_id=target_id, status="active")
        db.add(member)
        db.flush()
    else:
        member.status, member.deleted_at = "active", None
    replace_resource_permissions(db, TaskMemberPermission, "task_membership_id", org_id,
        member.id, permissions)
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="task.member.permissions.updated", target_type="task", target_id=task_id,
        details={"membership_id": str(target_id), "permissions": sorted(permissions)}))
    db.commit()
    db.refresh(member)
    return member


def remove_task_member(db: Session, org_id: UUID, actor: OrganizationMembership,
                       task_id: UUID, target_id: UUID) -> None:
    task = db.scalar(select(Task).where(Task.organization_id == org_id, Task.id == task_id,
        Task.deleted_at.is_(None)).with_for_update())
    if task is None:
        raise LookupError("task")
    if not can_access_task_operation(db, task, actor.id, "tasks.manage"):
        raise PermissionError
    member = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == org_id,
        TaskMembership.task_id == task_id, TaskMembership.organization_membership_id == target_id,
        TaskMembership.status == "active").with_for_update())
    if member is None:
        raise LookupError("member")
    if target_id == task.created_by_membership_id:
        raise ValueError("creator")
    from app.services.organizations import _now
    member.status, member.deleted_at = "removed", _now()
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="task.member.removed", target_type="task", target_id=task_id,
        details={"membership_id": str(target_id)}))
    db.commit()


def delete_task(db: Session, org_id: UUID, actor: OrganizationMembership, task_id: UUID) -> None:
    task = db.scalar(select(Task).where(Task.organization_id == org_id,
        Task.id == task_id, Task.deleted_at.is_(None)).with_for_update())
    if task is None:
        raise LookupError
    if not can_access_task_operation(db, task, actor.id, "tasks.manage"):
        raise PermissionError
    from app.services.organizations import _now
    task.deleted_at = _now()
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="task.deleted", target_type="task", target_id=task.id, details={}))
    db.commit()


def can_access_task_operation(db: Session, task: Task, member_id: UUID, operation: str) -> bool:
    member = db.scalar(select(TaskMembership).where(TaskMembership.organization_id == task.organization_id,
        TaskMembership.task_id == task.id, TaskMembership.organization_membership_id == member_id,
        TaskMembership.status == "active"))
    return member is not None and has_resource_permission(db, TaskMemberPermission,
        "task_membership_id", task.organization_id, member.id, operation)
