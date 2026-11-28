"""Live MySQL verification for personal notifications and safe aggregate/activity APIs."""
import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession
from app.models.meeting import Meeting, MeetingNote, MeetingParticipant
from app.models.messaging import Conversation, ConversationMembership, Message, WebSocketOutboxEvent
from app.models.notification import Notification
from app.models.organization import AuditEvent, Organization, OrganizationInvitation, OrganizationMembership, OrganizationRole, RolePermission
from app.models.project import Project, ProjectMembership
from app.models.task import Task, TaskMembership
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.services.jwt_tokens import create_access_token
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.projects import add_project_member, create_project
from app.services.sessions import create_session
from app.services.tasks import create_task
from app.services.messaging import create_conversation, send_message

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_notification_recipient_scope_analytics_rbac_and_private_activity() -> None:
    suffix = uuid4().hex
    emails = [f"na-owner-{suffix}@example.com", f"na-member-{suffix}@example.com",
              f"na-other-{suffix}@example.com"]
    user_ids: list = []
    org_ids: list = []
    try:
        with SessionLocal() as db:
            people = [User(full_name=f"Notification Test {i}", email=email, normalized_email=email,
                password_hash=None, status="active") for i, email in enumerate(emails)]
            db.add_all(people)
            db.commit()
            user_ids = [person.id for person in people]
            org = create_organization(db, people[0], f"Notification Org {suffix}")
            org_ids.append(org.id)
            org_id = org.id
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id, OrganizationMembership.user_id == user_ids[0]))
            role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Employee"))
            memberships = [owner.id]
            for i in (1, 2):
                _, token = create_invitation(db, owner, emails[i], role.id)
                memberships.append(accept_invitation(db, people[i], token).id)
            owner_id, member_id, outsider_id = memberships
            project = create_project(db, org_id, owner, f"Notification project {suffix}", None, None)
            add_project_member(db, org_id, owner, project.id, member_id)
            create_task(db, org_id, owner, {"title": "Assigned task", "project_id": project.id,
                "assignee_membership_id": member_id, "status": "todo", "priority": "normal",
                "team_id": None, "due_at": None, "description": None,
                "inherit_project_access": False, "inherit_team_access": False})
            private = create_conversation(db, org_id, db.get(OrganizationMembership, member_id),
                "direct", None, True, [outsider_id])
            send_message(db, org_id, private.id, db.get(OrganizationMembership, member_id), "Private message")
            private_id = private.id
            tokens = {}
            for person in people:
                session, *_ = create_session(db, person)
                tokens[person.id] = create_access_token(person.id, session.id)
        headers = [{"Authorization": f"Bearer {tokens[user_id]}"} for user_id in user_ids]

        with TestClient(app) as client:
            employee_notifications = client.get(f"/api/v1/organizations/{org_id}/notifications",
                headers=headers[1])
            assert employee_notifications.status_code == 200
            notices = employee_notifications.json()
            assert any(row["notification_type"] == "task.assigned" for row in notices)
            outsider_notifications = client.get(f"/api/v1/organizations/{org_id}/notifications",
                headers=headers[2])
            assert outsider_notifications.status_code == 200
            assert any(row["notification_type"] == "message.new" for row in outsider_notifications.json())
            private_ids = [row["id"] for row in outsider_notifications.json()
                           if row["notification_type"] == "message.new"]
            assert private_ids
            # A different member cannot read or mark another member's notification.
            steal = client.patch(f"/api/v1/organizations/{org_id}/notifications/{private_ids[0]}/read",
                headers=headers[1])
            assert steal.status_code == 404
            marked = client.patch(f"/api/v1/organizations/{org_id}/notifications/{private_ids[0]}/read",
                headers=headers[2])
            assert marked.status_code == 200 and marked.json()["read_at"] is not None
            employee_analytics = client.get(f"/api/v1/organizations/{org_id}/analytics/overview",
                headers=headers[1])
            assert employee_analytics.status_code == 403
            owner_analytics = client.get(f"/api/v1/organizations/{org_id}/analytics/overview",
                headers=headers[0])
            assert owner_analytics.status_code == 200
            assert owner_analytics.json()["active_projects"] == 1
            assert owner_analytics.json()["tasks_by_status"]["todo"] == 1
            # Owner sees aggregate counts but no activity entries for another member's private DM.
            owner_activity = client.get(f"/api/v1/organizations/{org_id}/activity", headers=headers[0])
            assert owner_activity.status_code == 200
            assert all(row["target_id"] != str(private_id) for row in owner_activity.json())
            member_activity = client.get(f"/api/v1/organizations/{org_id}/activity", headers=headers[1])
            assert member_activity.status_code == 200
            assert any(row["target_id"] == str(private_id) for row in member_activity.json())
    finally:
        with SessionLocal() as db:
            db.execute(update(Organization).where(Organization.id.in_(org_ids)).values(owner_membership_id=None))
            db.execute(delete(Notification).where(Notification.organization_id.in_(org_ids)))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(org_ids)))
            db.execute(delete(WebSocketOutboxEvent).where(WebSocketOutboxEvent.organization_id.in_(org_ids)))
            db.execute(delete(Message).where(Message.organization_id.in_(org_ids)))
            db.execute(delete(ConversationMembership).where(ConversationMembership.organization_id.in_(org_ids)))
            db.execute(delete(Conversation).where(Conversation.organization_id.in_(org_ids)))
            db.execute(delete(TaskMembership).where(TaskMembership.organization_id.in_(org_ids)))
            db.execute(delete(Task).where(Task.organization_id.in_(org_ids)))
            db.execute(delete(ProjectMembership).where(ProjectMembership.organization_id.in_(org_ids)))
            db.execute(delete(Project).where(Project.organization_id.in_(org_ids)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(org_ids)))
            db.execute(delete(Organization).where(Organization.id.in_(org_ids)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
            db.commit()
