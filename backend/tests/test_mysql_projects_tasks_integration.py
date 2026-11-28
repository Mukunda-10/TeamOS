"""Real MySQL coverage for project/task membership, authorization and tenant constraints."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession
from app.models.organization import (AuditEvent, Organization, OrganizationInvitation,
    OrganizationMembership, OrganizationRole, RolePermission)
from app.models.project import Project, ProjectMembership
from app.models.task import Task, TaskMembership
from app.models.team import Team
from app.models.user import User
from app.models.notification import Notification
from app.services.jwt_tokens import create_access_token
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.projects import add_project_member
from app.services.sessions import create_session

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_project_task_resource_authorization_and_tenant_isolation() -> None:
    suffix = uuid4().hex
    emails = [f"pt-owner-{suffix}@example.com", f"pt-member-{suffix}@example.com",
              f"pt-outsider-{suffix}@example.com", f"pt-manager-{suffix}@example.com",
              f"pt-admin-{suffix}@example.com", f"pt-suspended-{suffix}@example.com"]
    user_ids: list = []
    org_ids: list = []
    try:
        with SessionLocal() as db:
            people = [User(full_name=f"Project Task {i}", email=email, normalized_email=email,
                password_hash=None, status="active") for i, email in enumerate(emails)]
            db.add_all(people)
            db.commit()
            user_ids = [p.id for p in people]
            org = create_organization(db, people[0], f"Project Task Org {suffix}")
            org_ids.append(org.id)
            org_id = org.id
            owner_membership = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user_ids[0]))
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Employee"))
            manager_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Manager"))
            admin_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Admin"))
            suspended_member = OrganizationMembership(organization_id=org_id, user_id=user_ids[5],
                role_id=employee_role.id, status="suspended")
            db.add(suspended_member)
            db.commit()
            suspended_membership_id = suspended_member.id
            _, token = create_invitation(db, owner_membership, emails[1], employee_role.id)
            employee_membership = accept_invitation(db, people[1], token)
            _, manager_token = create_invitation(db, owner_membership, emails[3], manager_role.id)
            manager_membership = accept_invitation(db, people[3], manager_token)
            _, admin_token = create_invitation(db, owner_membership, emails[4], admin_role.id)
            admin_membership = accept_invitation(db, people[4], admin_token)
            employee_membership_id = employee_membership.id
            manager_membership_id = manager_membership.id
            admin_membership_id = admin_membership.id
            owner_membership_id = owner_membership.id
            owner_session, *_ = create_session(db, people[0])
            employee_session, *_ = create_session(db, people[1])
            manager_session, *_ = create_session(db, people[3])
            admin_session, *_ = create_session(db, people[4])
            owner_jwt = create_access_token(people[0].id, owner_session.id)
            employee_jwt = create_access_token(people[1].id, employee_session.id)
            manager_jwt = create_access_token(people[3].id, manager_session.id)
            admin_jwt = create_access_token(people[4].id, admin_session.id)

        headers_owner = {"Authorization": f"Bearer {owner_jwt}"}
        headers_employee = {"Authorization": f"Bearer {employee_jwt}"}
        headers_manager = {"Authorization": f"Bearer {manager_jwt}"}
        headers_admin = {"Authorization": f"Bearer {admin_jwt}"}
        with TestClient(app) as client:
            created = client.post(f"/api/v1/organizations/{org_id}/projects",
                json={"name": "Launch"}, headers=headers_owner)
            assert created.status_code == 201, created.text
            project_id = UUID(created.json()["id"])
            # No ProjectMembership row means organization-scoped read access,
            # never write access.
            employee_default_project = client.get(
                f"/api/v1/organizations/{org_id}/projects/{project_id}", headers=headers_employee)
            assert employee_default_project.status_code == 200
            employee_default_project_edit = client.patch(
                f"/api/v1/organizations/{org_id}/projects/{project_id}",
                json={"name": "Unauthorized edit"}, headers=headers_employee)
            assert employee_default_project_edit.status_code == 403
            added = client.post(f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(employee_membership_id)}, headers=headers_owner)
            assert added.status_code == 201, added.text
            admin_default_project_read = client.get(
                f"/api/v1/organizations/{org_id}/projects/{project_id}", headers=headers_admin)
            assert admin_default_project_read.status_code == 200
            manager_added = client.post(f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(manager_membership_id)}, headers=headers_owner)
            assert manager_added.status_code == 201, manager_added.text
            admin_added = client.post(f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(admin_membership_id)}, headers=headers_owner)
            assert admin_added.status_code == 201, admin_added.text
            denied_manager_escalation = client.post(
                f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(employee_membership_id),
                      "permissions": ["projects.read", "projects.manage"]}, headers=headers_manager)
            assert denied_manager_escalation.status_code == 403
            denied_admin_escalation = client.post(
                f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(employee_membership_id),
                      "permissions": ["projects.read", "projects.manage"]}, headers=headers_admin)
            assert denied_admin_escalation.status_code == 403
            for target_id in (manager_membership_id, admin_membership_id):
                elevated = client.post(f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                    json={"organization_membership_id": str(target_id),
                          "permissions": ["projects.read", "projects.manage"]}, headers=headers_owner)
                assert elevated.status_code == 201, elevated.text
            manager_can_delegate = client.post(
                f"/api/v1/organizations/{org_id}/projects/{project_id}/members",
                json={"organization_membership_id": str(employee_membership_id),
                      "permissions": ["projects.read", "projects.manage"]}, headers=headers_manager)
            assert manager_can_delegate.status_code == 201, manager_can_delegate.text
            # A resource-level manage grant never bypasses the employee role's org-level denial.
            employee_cannot_manage = client.patch(f"/api/v1/organizations/{org_id}/projects/{project_id}",
                json={"name": "Escalation attempt"}, headers=headers_employee)
            assert employee_cannot_manage.status_code == 403
            admin_reads_explicitly_shared = client.get(
                f"/api/v1/organizations/{org_id}/projects/{project_id}", headers=headers_admin)
            assert admin_reads_explicitly_shared.status_code == 200
            employee_projects = client.get(f"/api/v1/organizations/{org_id}/projects", headers=headers_employee)
            assert employee_projects.status_code == 200
            assert [row["id"] for row in employee_projects.json()] == [str(project_id)]
            employee_teams = client.get(f"/api/v1/organizations/{org_id}/teams", headers=headers_employee)
            assert employee_teams.status_code == 200

            directory_owner = client.get(f"/api/v1/organizations/{org_id}/members/directory", headers=headers_owner)
            directory_employee = client.get(f"/api/v1/organizations/{org_id}/members/directory", headers=headers_employee)
            assert directory_owner.status_code == directory_employee.status_code == 200
            assert [{key: value for key, value in row.items() if key != "is_current_user"}
                    for row in directory_owner.json()] == [
                        {key: value for key, value in row.items() if key != "is_current_user"}
                        for row in directory_employee.json()]
            assert all(set(row) == {"organization_id", "membership_id", "user_name", "role", "membership_status", "is_current_user"}
                       and row["membership_status"] == "active" for row in directory_owner.json())
            assert [row["membership_id"] for row in directory_owner.json() if row["is_current_user"]] == [str(owner_membership_id)]
            assert [row["membership_id"] for row in directory_employee.json() if row["is_current_user"]] == [str(employee_membership_id)]
            directory_ids = {row["membership_id"] for row in directory_owner.json()}
            assert str(employee_membership_id) in directory_ids
            assert str(suspended_membership_id) not in directory_ids

            task_response = client.post(f"/api/v1/organizations/{org_id}/tasks", headers=headers_owner,
                json={"title": "Prepare launch", "project_id": str(project_id),
                      "assignee_membership_id": str(employee_membership_id)})
            assert task_response.status_code == 201, task_response.text
            assert task_response.json()["can_manage"] is True
            task_id = UUID(task_response.json()["id"])
            manager_task_read = client.put(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}/members/{manager_membership_id}",
                json={"organization_membership_id": str(manager_membership_id),
                      "permissions": ["tasks.read"]}, headers=headers_owner)
            assert manager_task_read.status_code == 200
            manager_task_update_denied = client.patch(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                json={"status": "in_progress"}, headers=headers_manager)
            assert manager_task_update_denied.status_code == 403
            manager_task_manage = client.put(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}/members/{manager_membership_id}",
                json={"organization_membership_id": str(manager_membership_id),
                      "permissions": ["tasks.read", "tasks.manage"]}, headers=headers_owner)
            assert manager_task_manage.status_code == 200
            manager_task_update = client.patch(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                json={"status": "in_progress"}, headers=headers_manager)
            assert manager_task_update.status_code == 200
            # A delegated task-level manage right cannot overcome an employee role denial.
            employee_task_manage = client.put(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}/members/{employee_membership_id}",
                json={"organization_membership_id": str(employee_membership_id),
                      "permissions": ["tasks.read", "tasks.manage"]}, headers=headers_manager)
            assert employee_task_manage.status_code == 200
            employee_update_denied = client.patch(
                f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                json={"status": "completed"}, headers=headers_employee)
            assert employee_update_denied.status_code == 403
            assert employee_update_denied.json()["detail"] == "Permission denied."
            # Employee can read the task through its explicit task-member grant.
            employee_task = client.get(f"/api/v1/organizations/{org_id}/tasks/{task_id}", headers=headers_employee)
            assert employee_task.status_code == 200 and employee_task.json()["can_manage"] is False
            employee_task_list = client.get(f"/api/v1/organizations/{org_id}/tasks", headers=headers_employee)
            assert employee_task_list.status_code == 200
            listed_task = next(row for row in employee_task_list.json() if row["id"] == str(task_id))
            assert listed_task["can_manage"] is False
            owner_task = client.get(f"/api/v1/organizations/{org_id}/tasks/{task_id}", headers=headers_owner)
            assert owner_task.status_code == 200 and owner_task.json()["can_manage"] is True
            # The project grant alone does not imply access to a task when inheritance is disabled.
            task2 = client.post(f"/api/v1/organizations/{org_id}/tasks", headers=headers_owner,
                json={"title": "Owner only", "project_id": str(project_id)})
            assert task2.status_code == 201
            assert task2.json()["inherit_project_access"] is True
            inherited_task = client.get(f"/api/v1/organizations/{org_id}/tasks/{task2.json()['id']}", headers=headers_employee)
            assert inherited_task.status_code == 200
            inherited_task_list = client.get(f"/api/v1/organizations/{org_id}/tasks?project_id={project_id}", headers=headers_employee)
            assert inherited_task_list.status_code == 200 and task2.json()["id"] in {row["id"] for row in inherited_task_list.json()}
            restricted_task = client.post(f"/api/v1/organizations/{org_id}/tasks", headers=headers_owner,
                json={"title": "Explicitly restricted", "project_id": str(project_id),
                      "inherit_project_access": False})
            assert restricted_task.status_code == 201
            assert client.get(f"/api/v1/organizations/{org_id}/tasks/{restricted_task.json()['id']}",
                headers=headers_employee).status_code == 404
            enabled_task = client.patch(f"/api/v1/organizations/{org_id}/tasks/{restricted_task.json()['id']}",
                json={"inherit_project_access": True}, headers=headers_owner)
            assert enabled_task.status_code == 200 and enabled_task.json()["inherit_project_access"] is True
            assert client.get(f"/api/v1/organizations/{org_id}/tasks/{restricted_task.json()['id']}",
                headers=headers_employee).status_code == 200
            disabled_task = client.patch(f"/api/v1/organizations/{org_id}/tasks/{restricted_task.json()['id']}",
                json={"inherit_project_access": False}, headers=headers_owner)
            assert disabled_task.status_code == 200 and disabled_task.json()["inherit_project_access"] is False
            assert client.get(f"/api/v1/organizations/{org_id}/tasks/{restricted_task.json()['id']}",
                headers=headers_employee).status_code == 404
            # A task-level removed membership explicitly blocks project
            # inheritance, even while project access remains active.
            task3 = client.post(f"/api/v1/organizations/{org_id}/tasks", headers=headers_owner,
                json={"title": "Revoked task", "project_id": str(project_id)})
            assert task3.status_code == 201
            task3_id = task3.json()["id"]
            task_grant = client.put(f"/api/v1/organizations/{org_id}/tasks/{task3_id}/members/{employee_membership_id}",
                json={"organization_membership_id": str(employee_membership_id), "permissions": ["tasks.read"]},
                headers=headers_owner)
            assert task_grant.status_code == 200
            assert client.delete(f"/api/v1/organizations/{org_id}/tasks/{task3_id}/members/{employee_membership_id}",
                headers=headers_owner).status_code == 204
            assert client.get(f"/api/v1/organizations/{org_id}/tasks/{task3_id}", headers=headers_employee).status_code == 404
            # An employee cannot mutate tasks even when assigned to one.
            denied_update = client.patch(f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                json={"status": "completed"}, headers=headers_employee)
            assert denied_update.status_code == 403
            completed = client.patch(f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                json={"status": "completed"}, headers=headers_owner)
            assert completed.status_code == 200 and completed.json()["status"] == "completed"
            assert completed.json()["can_manage"] is True
            revoked_project = client.delete(
                f"/api/v1/organizations/{org_id}/projects/{project_id}/members/{employee_membership_id}",
                headers=headers_owner)
            assert revoked_project.status_code == 204
            assert client.get(f"/api/v1/organizations/{org_id}/projects/{project_id}",
                headers=headers_employee).status_code == 404
            # Direct task membership remains a separate resource grant.
            assert client.get(f"/api/v1/organizations/{org_id}/tasks/{task_id}",
                headers=headers_employee).status_code == 200

        with SessionLocal() as db:
            other_org = create_organization(db, db.get(User, user_ids[2]), f"PT Other Org {suffix}")
            org_ids.append(other_org.id)
            other_org_id = other_org.id
            other_member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == other_org_id,
                OrganizationMembership.user_id == user_ids[2]))
            other_member_id = other_member.id
            other_session, *_ = create_session(db, db.get(User, user_ids[2]))
            other_jwt = create_access_token(user_ids[2], other_session.id)
            with pytest.raises(IntegrityError):
                db.add(Task(organization_id=other_org_id, title="cross tenant", status="todo", priority="normal",
                    project_id=project_id, created_by_membership_id=other_member_id))
                db.commit()
            db.rollback()
        # Locking the project row serializes concurrent grants and the unique key is the final guard.
        with SessionLocal() as db:
            project_member = db.scalar(select(ProjectMembership).where(
                ProjectMembership.organization_id == org_id,
                ProjectMembership.project_id == project_id,
                ProjectMembership.organization_membership_id == employee_membership_id))
            assert project_member is not None
        def grant_again():
            with SessionLocal() as db:
                actor = db.get(OrganizationMembership, owner_membership_id)
                return add_project_member(db, org_id, actor, project_id, employee_membership_id).id
        with ThreadPoolExecutor(max_workers=5) as pool:
            assert len(set(pool.map(lambda _: grant_again(), range(5)))) == 1
        with TestClient(app) as client:
            cross_org = client.get(f"/api/v1/organizations/{org_id}/projects", headers={
                "Authorization": f"Bearer {other_jwt}"})
            assert cross_org.status_code == 404
            for resource in ("teams", "tasks", "members/directory"):
                response = client.get(f"/api/v1/organizations/{org_id}/{resource}", headers={
                    "Authorization": f"Bearer {other_jwt}"})
                assert response.status_code == 404
    finally:
        with SessionLocal() as db:
            db.execute(update(Organization).where(Organization.id.in_(org_ids)).values(owner_membership_id=None))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(org_ids)))
            db.execute(delete(Notification).where(Notification.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(org_ids)))
            db.execute(delete(TaskMembership).where(TaskMembership.organization_id.in_(org_ids)))
            db.execute(delete(Task).where(Task.organization_id.in_(org_ids)))
            db.execute(delete(ProjectMembership).where(ProjectMembership.organization_id.in_(org_ids)))
            db.execute(delete(Project).where(Project.organization_id.in_(org_ids)))
            db.execute(delete(Team).where(Team.organization_id.in_(org_ids)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(org_ids)))
            db.execute(delete(Organization).where(Organization.id.in_(org_ids)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
            db.commit()
