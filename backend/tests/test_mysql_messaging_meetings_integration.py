"""Live MySQL coverage for private conversations, meetings and notes ACL."""
import os
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from app.core.database import SessionLocal
from app.core.config import settings
from app.main import app, create_app
from app.models.auth_session import AuthSession
from app.models.meeting import Meeting, MeetingNote, MeetingParticipant
from app.models.messaging import (Conversation, ConversationMembership, Message,
    WebSocketOutboxAcknowledgement, WebSocketOutboxConsumer, WebSocketOutboxEvent)
from app.models.organization import AuditEvent, Organization, OrganizationInvitation, OrganizationMembership, OrganizationRole, RolePermission
from app.models.user import User
from app.models.notification import Notification
from app.services.jwt_tokens import create_access_token
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.sessions import create_session
from app.api.v1.websockets import (_acknowledge_event, _cleanup_expired_events,
    _poll_events, _touch_consumer)

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_private_messages_meetings_and_note_permissions() -> None:
    suffix = uuid4().hex
    emails = [f"mm-owner-{suffix}@example.com", f"mm-employee-{suffix}@example.com",
              f"mm-outsider-{suffix}@example.com"]
    user_ids: list = []
    org_ids: list = []
    try:
        with SessionLocal() as db:
            users = [User(full_name=f"Meeting Message {i}", email=email, normalized_email=email,
                password_hash=None, status="active") for i, email in enumerate(emails)]
            db.add_all(users)
            db.commit()
            user_ids = [u.id for u in users]
            org = create_organization(db, users[0], f"MM Org {suffix}")
            org_ids.append(org.id)
            org_id = org.id
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id, OrganizationMembership.user_id == user_ids[0]))
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Employee"))
            _, token1 = create_invitation(db, owner, emails[1], employee_role.id)
            _, token2 = create_invitation(db, owner, emails[2], employee_role.id)
            employee = accept_invitation(db, users[1], token1)
            outsider = accept_invitation(db, users[2], token2)
            memberships = [owner.id, employee.id, outsider.id]
            access = {}
            for user in users:
                session, *_ = create_session(db, user)
                access[user.id] = create_access_token(user.id, session.id)
        owner_headers = {"Authorization": f"Bearer {access[user_ids[0]]}"}
        employee_headers = {"Authorization": f"Bearer {access[user_ids[1]]}"}
        outsider_headers = {"Authorization": f"Bearer {access[user_ids[2]]}"}

        with TestClient(app) as client, TestClient(create_app()) as second_instance:
            # Owner-created private direct conversation is visible to its member only.
            direct = client.post(f"/api/v1/organizations/{org_id}/conversations", headers=owner_headers,
                json={"kind": "direct", "participant_membership_ids": [str(memberships[1])]})
            assert direct.status_code == 201, direct.text
            conversation_id = direct.json()["id"]
            member_list = client.get(f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/members",
                headers=employee_headers)
            assert member_list.status_code == 200
            assert {row["full_name"] for row in member_list.json()} == {"Meeting Message 0", "Meeting Message 1"}
            assert sum(row["is_current_user"] for row in member_list.json()) == 1
            member_denied = client.get(f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/members",
                headers=outsider_headers)
            assert member_denied.status_code == 404
            sent = client.post(f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/messages",
                headers=owner_headers, json={"body": "Private update"})
            assert sent.status_code == 201, sent.text
            read = client.get(f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/messages",
                headers=employee_headers)
            assert read.status_code == 200 and read.json()[0]["body"] == "Private update"
            denied = client.get(f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/messages",
                headers=outsider_headers)
            assert denied.status_code == 404
            # Even an organization owner with the baseline role cannot add themselves to a private DM
            # they did not create and do not belong to.
            employee_direct = client.post(f"/api/v1/organizations/{org_id}/conversations", headers=employee_headers,
                json={"kind": "direct", "participant_membership_ids": [str(memberships[2])]})
            assert employee_direct.status_code == 201, employee_direct.text
            employee_conversation_id = employee_direct.json()["id"]
            owner_denied = client.get(f"/api/v1/organizations/{org_id}/conversations/{employee_direct.json()['id']}/messages",
                headers=owner_headers)
            assert owner_denied.status_code == 404
            add_denied = client.post(f"/api/v1/organizations/{org_id}/conversations/{employee_direct.json()['id']}/members",
                headers=owner_headers, params={"membership_id": str(memberships[0])})
            assert add_denied.status_code == 404

            # Browser-style WebSocket auth uses the path-scoped HttpOnly access cookie,
            # and actions are persisted and sent only to current conversation members.
            client.cookies.set(settings.websocket_access_cookie_name, owner_headers["Authorization"].split()[-1],
                               path="/api/v1/ws")
            second_instance.cookies.set(settings.websocket_access_cookie_name,
                employee_headers["Authorization"].split()[-1], path="/api/v1/ws")
            with client.websocket_connect(
                f"/api/v1/ws/organizations/{org_id}/conversations/{conversation_id}",
                headers={"Origin": settings.cors_origin_list[0]},
            ) as socket, second_instance.websocket_connect(
                f"/api/v1/ws/organizations/{org_id}/conversations/{conversation_id}",
                headers={"Origin": settings.cors_origin_list[0]},
            ) as remote_socket:
                socket.send_json({"type": "message", "body": "WebSocket update"})
                event = socket.receive_json()
                remote_event = remote_socket.receive_json()
                assert event["type"] == "message" and event["body"] == "WebSocket update"
                assert remote_event["type"] == "message" and remote_event["body"] == "WebSocket update"

            # Reconnect after a clean disconnect; committed REST messages are delivered
            # through the same outbox to the newly subscribed instance.
            with second_instance.websocket_connect(
                f"/api/v1/ws/organizations/{org_id}/conversations/{conversation_id}",
                headers={"Origin": settings.cors_origin_list[0]},
            ) as reconnected:
                reconnect_send = client.post(
                    f"/api/v1/organizations/{org_id}/conversations/{conversation_id}/messages",
                    headers=owner_headers, json={"body": "Reconnect delivery"})
                assert reconnect_send.status_code == 201
                assert reconnected.receive_json()["body"] == "Reconnect delivery"

            # A transaction that holds an allocated outbox ID for longer than the
            # old ten-second overlap must still be discovered after it commits.
            first_message_id = UUID(sent.json()["id"])
            delayed_session = SessionLocal()
            try:
                delayed = WebSocketOutboxEvent(organization_id=org_id,
                    conversation_id=UUID(conversation_id), message_id=first_message_id,
                    expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7))
                delayed_session.add(delayed)
                delayed_session.flush()
                delayed_event_id = delayed.id
                # A different conversation avoids contending with the valid
                # per-conversation send lock held by the delayed transaction.
                later = client.post(
                    f"/api/v1/organizations/{org_id}/conversations/{employee_conversation_id}/messages",
                    headers=employee_headers, json={"body": "Committed after delayed outbox allocation"})
                assert later.status_code == 201
                with SessionLocal() as db:
                    later_event_id = db.scalar(select(WebSocketOutboxEvent.id).where(
                        WebSocketOutboxEvent.message_id == UUID(later.json()["id"])))
                assert later_event_id > delayed_event_id
                time.sleep(11)
                delayed_session.commit()
            finally:
                delayed_session.close()
            consumer_id = f"delay-test-{suffix}"
            replacement_consumer_id = f"restart-test-{suffix}"
            _touch_consumer(consumer_id)
            _touch_consumer(replacement_consumer_id)
            pending = _poll_events(consumer_id)
            assert any(event[0] == delayed_event_id for event in pending)
            # Simulate interruption before ack: a replacement instance has a
            # separate acknowledgement namespace and independently sees it.
            assert any(event[0] == delayed_event_id for event in _poll_events(replacement_consumer_id))
            _acknowledge_event(consumer_id, delayed_event_id)
            _acknowledge_event(consumer_id, delayed_event_id)
            assert all(event[0] != delayed_event_id for event in _poll_events(consumer_id))
            assert any(event[0] == delayed_event_id for event in _poll_events(replacement_consumer_id))
            _acknowledge_event(replacement_consumer_id, delayed_event_id)
            assert all(event[0] != delayed_event_id for event in _poll_events(replacement_consumer_id))

            # Expired cleanup waits for every currently leased consumer to ack.
            expired = WebSocketOutboxEvent(organization_id=org_id,
                conversation_id=UUID(conversation_id), message_id=first_message_id,
                expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1))
            with SessionLocal() as db:
                db.add(expired)
                db.commit()
                expired_event_id = expired.id
                active_consumers = list(db.scalars(select(WebSocketOutboxConsumer.consumer_id)))
            cleanup_consumer = f"cleanup-test-{suffix}"
            _touch_consumer(cleanup_consumer)
            active_consumers.append(cleanup_consumer)
            for active_id in set(active_consumers):
                if active_id != cleanup_consumer:
                    _acknowledge_event(active_id, expired_event_id)
            assert _cleanup_expired_events() == 0
            _acknowledge_event(cleanup_consumer, expired_event_id)
            assert _cleanup_expired_events() >= 1
            with SessionLocal() as db:
                assert db.get(WebSocketOutboxEvent, expired_event_id) is None

            meeting = client.post(f"/api/v1/organizations/{org_id}/meetings", headers=owner_headers,
                json={"title": "Planning", "starts_at": "2030-01-01T10:00:00Z",
                      "ends_at": "2030-01-01T10:30:00Z", "participant_membership_ids": [str(memberships[1])]})
            assert meeting.status_code == 201, meeting.text
            meeting_id = meeting.json()["id"]
            attendee_list = client.get(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/participants",
                headers=employee_headers)
            assert attendee_list.status_code == 200
            assert {row["full_name"] for row in attendee_list.json()} == {"Meeting Message 0", "Meeting Message 1"}
            assert sum(row["is_current_user"] for row in attendee_list.json()) == 1
            assert next(row for row in attendee_list.json() if row["is_current_user"])["participant_role"] == "attendee"
            attendee_denied = client.get(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/participants",
                headers=outsider_headers)
            assert attendee_denied.status_code == 404
            accepted = client.put(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/participation",
                headers=employee_headers, params={"response": "accepted"})
            assert accepted.status_code == 200
            note = client.put(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/notes",
                headers=owner_headers, json={"body": "Confidential notes", "inherit_participant_access": False})
            assert note.status_code == 200
            note_denied = client.get(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/notes",
                headers=employee_headers)
            assert note_denied.status_code == 404
            note_shared = client.put(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/notes",
                headers=owner_headers, json={"body": "Shared notes", "inherit_participant_access": True})
            assert note_shared.status_code == 200 and note_shared.json()["acl_version"] > note.json()["acl_version"]
            note_read = client.get(f"/api/v1/organizations/{org_id}/meetings/{meeting_id}/notes",
                headers=employee_headers)
            assert note_read.status_code == 200 and note_read.json()["body"] == "Shared notes"
            no_manage = client.post(f"/api/v1/organizations/{org_id}/meetings", headers=employee_headers,
                json={"title": "Denied", "starts_at": "2030-01-01T10:00:00Z", "ends_at": "2030-01-01T10:30:00Z"})
            assert no_manage.status_code == 403
    finally:
        with SessionLocal() as db:
            db.execute(update(Organization).where(Organization.id.in_(org_ids)).values(owner_membership_id=None))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(org_ids)))
            db.execute(delete(Notification).where(Notification.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(org_ids)))
            db.execute(delete(WebSocketOutboxEvent).where(WebSocketOutboxEvent.organization_id.in_(org_ids)))
            db.execute(delete(WebSocketOutboxAcknowledgement).where(
                WebSocketOutboxAcknowledgement.event_id.in_(select(WebSocketOutboxEvent.id).where(
                    WebSocketOutboxEvent.organization_id.in_(org_ids)))))
            db.execute(delete(WebSocketOutboxConsumer).where(
                WebSocketOutboxConsumer.consumer_id.in_(
                    [f"delay-test-{suffix}", f"restart-test-{suffix}", f"cleanup-test-{suffix}"])))
            db.execute(delete(Message).where(Message.organization_id.in_(org_ids)))
            db.execute(delete(ConversationMembership).where(ConversationMembership.organization_id.in_(org_ids)))
            db.execute(delete(Conversation).where(Conversation.organization_id.in_(org_ids)))
            db.execute(delete(MeetingNote).where(MeetingNote.organization_id.in_(org_ids)))
            db.execute(delete(MeetingParticipant).where(MeetingParticipant.organization_id.in_(org_ids)))
            db.execute(delete(Meeting).where(Meeting.organization_id.in_(org_ids)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(org_ids)))
            db.execute(delete(Organization).where(Organization.id.in_(org_ids)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
            db.commit()
