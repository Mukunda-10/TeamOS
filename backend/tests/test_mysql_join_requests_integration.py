"""Real MySQL tests for organization code discovery and join-request security."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.config import settings
from app.main import app
from app.models.auth_session import AuthSession
from app.models.notification import Notification
from app.models.organization import (
    AuditEvent, Organization, OrganizationJoinRequest, OrganizationMembership,
    OrganizationRole, OrganizationInvitation, RolePermission,
)
from app.models.rate_limit import RateLimitCounter
from app.models.user import User
from app.services.jwt_tokens import create_access_token
from app.services.organizations import approve_join_request, create_organization, submit_join_request
from app.services.rate_limiting import _key
from app.services.sessions import create_session

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_join_request_lifecycle_authorization_and_approval_race(monkeypatch) -> None:
    suffix = uuid4().hex
    emails = [f"join-{label}-{suffix}@example.test" for label in ("owner", "admin", "applicant", "racer", "reject", "outsider")]
    users: list = []
    org_ids: list = []
    request_ids: list = []
    ip = f"198.51.100.{(int(suffix[:2], 16) % 200) + 1}"
    ip_keys = [_key("org_join_ip", ip), _key("org_lookup_ip", ip)]
    user_keys: list[bytes] = []
    previous_user_limit = settings.organization_join_request_user_limit
    previous_ip_limit = settings.organization_join_request_ip_limit
    settings.organization_join_request_user_limit = 20
    settings.organization_join_request_ip_limit = 100
    try:
        with SessionLocal() as db:
            people = [User(full_name=f"Join {label.title()} {suffix[:6]}", email=email,
                           normalized_email=email, password_hash=None, status="active")
                      for label, email in zip(("owner", "admin", "applicant", "racer", "reject", "outsider"), emails)]
            db.add_all(people); db.commit()
            users = [person.id for person in people]
            owner, admin, applicant, racer, reject_user, outsider = [db.get(User, user_id) for user_id in users]
            organization = create_organization(db, owner, f"Join tests {suffix}")
            other_org = create_organization(db, outsider, f"Join other {suffix}")
            org_ids = [organization.id, other_org.id]
            roles = {row.name: row for row in db.scalars(select(OrganizationRole).where(
                OrganizationRole.organization_id == organization.id))}
            admin_membership = OrganizationMembership(organization_id=organization.id, user_id=admin.id,
                role_id=roles["Admin"].id, status="active")
            db.add(admin_membership); db.commit()
            admin_membership_id = admin_membership.id
            owner_id, admin_id, applicant_id, racer_id, reject_id, outsider_id = users
            organization_id, other_organization_id = organization.id, other_org.id
            join_code, other_code = organization.join_code, other_org.join_code
            owner_session, _, _ = create_session(db, owner)
            admin_session, _, _ = create_session(db, admin)
            applicant_session, _, _ = create_session(db, applicant)
            racer_session, _, _ = create_session(db, racer)
            reject_session, _, _ = create_session(db, reject_user)
            outsider_session, _, _ = create_session(db, outsider)
            tokens = {"owner": create_access_token(owner.id, owner_session.id),
                      "admin": create_access_token(admin.id, admin_session.id),
                      "applicant": create_access_token(applicant.id, applicant_session.id),
                      "racer": create_access_token(racer.id, racer_session.id),
                      "reject": create_access_token(reject_user.id, reject_session.id),
                      "outsider": create_access_token(outsider.id, outsider_session.id)}
            # Every authenticated submit attempt increments a per-user bucket,
            # including owner/member conflicts and the outsider's submissions.
            for person in people:
                user_keys.append(_key("org_join_user", str(person.id)))

        client = TestClient(app, client=(ip, 50123))
        auth = lambda key: {"Authorization": f"Bearer {tokens[key]}"}
        found = client.get(f"/api/v1/organizations/lookup/{join_code}")
        assert found.status_code == 200
        assert set(found.json()) == {"name", "organization_code"}
        assert "id" not in found.json() and "members" not in found.json()
        assert client.get("/api/v1/organizations/lookup/TM-000000000000").status_code == 404

        # Database uniqueness is authoritative, and new organizations get codes.
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Organization).where(Organization.join_code.is_(None))) == 0
            second_code = db.get(Organization, other_organization_id).join_code
            assert join_code != second_code
            db.get(Organization, other_organization_id).join_code = join_code
            with pytest.raises(IntegrityError): db.commit()
            db.rollback()

        submitted = client.post("/api/v1/organizations/join-requests", json={"organization_code": join_code}, headers=auth("applicant"))
        assert submitted.status_code == 201, submitted.text
        applicant_request_id = submitted.json()["id"]
        request_ids.append(applicant_request_id)
        with SessionLocal() as db:
            assert db.scalar(select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == applicant_id)) is None
            assert db.scalar(select(func.count()).select_from(Notification).where(
                Notification.organization_id == organization_id,
                Notification.notification_type == "organization.join_request.created")) == 2

        assert client.post("/api/v1/organizations/join-requests", json={"organization_code": join_code}, headers=auth("applicant")).status_code == 409
        assert client.post("/api/v1/organizations/join-requests", json={"organization_code": join_code}, headers=auth("owner")).status_code == 409
        # Applicants are not organization members until approval. Membership
        # lookup deliberately returns 404 to hide organization existence.
        assert client.get(f"/api/v1/organizations/{organization_id}/join-requests", headers=auth("applicant")).status_code == 404
        assert client.post(f"/api/v1/organizations/{organization_id}/join-requests/{applicant_request_id}/approve", headers=auth("applicant")).status_code == 404
        assert client.get(f"/api/v1/organizations/{organization_id}/join-requests", headers=auth("outsider")).status_code == 404
        owner_list = client.get(f"/api/v1/organizations/{organization_id}/join-requests", headers=auth("owner"))
        assert owner_list.status_code == 200 and owner_list.json()[0]["id"] == applicant_request_id
        pending = client.get(f"/api/v1/organizations/{organization_id}/join-requests?status=pending", headers=auth("admin"))
        assert pending.status_code == 200 and pending.json()[0]["applicant_email"] == emails[2]
        # The built-in Admin role has organization.members.manage in the existing catalog.
        approved = client.post(f"/api/v1/organizations/{organization_id}/join-requests/{applicant_request_id}/approve", headers=auth("admin"))
        assert approved.status_code == 200 and approved.json()["status"] == "approved"
        with SessionLocal() as db:
            member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == applicant_id))
            assert member.status == "active"
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == organization_id, OrganizationRole.name == "Employee"))
            assert member.role_id == employee_role.id
            assert db.scalar(select(func.count()).select_from(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == applicant_id)) == 1
        assert client.get("/api/v1/organizations/join-requests/mine", headers=auth("applicant")).json()[0]["status"] == "approved"
        # Once active, the applicant is an Employee: organization visibility is
        # established, but the role still cannot review other requests.
        assert client.get(f"/api/v1/organizations/{organization_id}/join-requests",
                          headers=auth("applicant")).status_code == 403

        # Concurrent approvals serialize on the organization and request rows.
        with SessionLocal() as db:
            actor = db.get(OrganizationMembership, admin_membership_id)
            racer_row = db.get(User, racer_id)
            race_request = submit_join_request(db, racer_row, organization_id)
            race_request_id = race_request.id
            request_ids.append(race_request_id)
        def approve_once():
            with SessionLocal() as db:
                actor = db.get(OrganizationMembership, admin_membership_id)
                try:
                    approve_join_request(db, actor, race_request_id)
                    return "approved"
                except LookupError:
                    db.rollback()
                    return "already_reviewed"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: approve_once(), range(2)))
        assert results.count("approved") == 1
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == racer_id)) == 1

        rejected = client.post("/api/v1/organizations/join-requests", json={"organization_code": join_code}, headers=auth("reject"))
        assert rejected.status_code == 201, rejected.text
        reject_request_id = rejected.json()["id"]
        request_ids.append(reject_request_id)
        assert client.post(f"/api/v1/organizations/{organization_id}/join-requests/{reject_request_id}/reject", headers=auth("owner")).status_code == 200
        with SessionLocal() as db:
            assert db.scalar(select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == reject_id)) is None
        assert client.delete(f"/api/v1/organizations/join-requests/{reject_request_id}", headers=auth("outsider")).status_code == 404

        cancel_response = client.post("/api/v1/organizations/join-requests", json={"organization_code": other_code}, headers=auth("reject"))
        assert cancel_response.status_code == 201
        cancel_id = cancel_response.json()["id"]
        request_ids.append(cancel_id)
        assert client.delete(f"/api/v1/organizations/join-requests/{cancel_id}", headers=auth("reject")).status_code == 204
        mine = client.get("/api/v1/organizations/join-requests/mine", headers=auth("reject"))
        assert any(row["id"] == cancel_id and row["status"] == "cancelled" for row in mine.json())
        resubmitted = client.post("/api/v1/organizations/join-requests", json={"organization_code": other_code}, headers=auth("reject"))
        assert resubmitted.status_code == 201 and resubmitted.json()["id"] != cancel_id
        request_ids.append(resubmitted.json()["id"])

        # Tenant scoping and owner-only setting/code rotation.
        foreign_id = resubmitted.json()["id"]
        assert client.post(f"/api/v1/organizations/{organization_id}/join-requests/{foreign_id}/approve", headers=auth("owner")).status_code == 404
        admin_settings = client.get(f"/api/v1/organizations/{organization_id}/join-settings", headers=auth("admin"))
        assert admin_settings.status_code == 200 and admin_settings.json()["can_manage"] is True
        employee_settings = client.get(f"/api/v1/organizations/{organization_id}/join-settings", headers=auth("applicant"))
        assert employee_settings.status_code == 200 and employee_settings.json()["can_manage"] is False
        old_code = admin_settings.json()["organization_code"]
        rotated = client.post(f"/api/v1/organizations/{organization_id}/join-code/regenerate", headers=auth("admin"))
        assert rotated.status_code == 200
        with SessionLocal() as db:
            new_code = db.get(Organization, organization_id).join_code
        assert new_code != old_code
        assert client.get(f"/api/v1/organizations/lookup/{old_code}").status_code == 404
        pending_before_disable = client.post("/api/v1/organizations/join-requests", json={"organization_code": new_code}, headers=auth("outsider"))
        assert pending_before_disable.status_code == 201
        pending_id = pending_before_disable.json()["id"]
        request_ids.append(pending_id)
        assert client.patch(f"/api/v1/organizations/{organization_id}", json={"allow_join_requests": False}, headers=auth("admin")).status_code == 200
        blocked = client.post("/api/v1/organizations/join-requests", json={"organization_code": new_code}, headers=auth("outsider"))
        assert blocked.status_code == 404
        with SessionLocal() as db:
            assert db.get(OrganizationJoinRequest, pending_id).status == "pending"

        # Verify Retry-After and per-user throttling with real ledger rows.
        settings.organization_join_request_user_limit = 1
        limited_user = User(full_name=f"Limited {suffix[:6]}", email=f"limit-{suffix}@example.test",
                            normalized_email=f"limit-{suffix}@example.test", password_hash=None, status="active")
        with SessionLocal() as db:
            db.add(limited_user); db.commit(); limited_user_id = limited_user.id
            users.append(limited_user_id)
            user_keys.append(_key("org_join_user", str(limited_user_id)))
            limited_session, _, _ = create_session(db, limited_user)
            limited_token = create_access_token(limited_user.id, limited_session.id)
        limited_headers = {"Authorization": f"Bearer {limited_token}"}
        assert client.post("/api/v1/organizations/join-requests", json={"organization_code": other_code}, headers=limited_headers).status_code == 201
        throttled = client.post("/api/v1/organizations/join-requests", json={"organization_code": other_code}, headers=limited_headers)
        assert throttled.status_code == 429 and int(throttled.headers["Retry-After"]) > 0
    finally:
        settings.organization_join_request_user_limit = previous_user_limit
        settings.organization_join_request_ip_limit = previous_ip_limit
        with SessionLocal() as db:
            db.execute(delete(Notification).where(Notification.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationJoinRequest).where(OrganizationJoinRequest.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(org_ids)))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(org_ids)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(org_ids)))
            db.execute(update(Organization).where(Organization.id.in_(org_ids)).values(owner_membership_id=None))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(org_ids)))
            db.execute(delete(Organization).where(Organization.id.in_(org_ids)))
            if users:
                db.execute(delete(AuthSession).where(AuthSession.user_id.in_(users)))
                db.execute(delete(User).where(User.id.in_(users)))
            for key in set(ip_keys + user_keys):
                db.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket_hash == key))
            db.commit()
            # Assert the finally block removed every fixture category; this
            # guards the shared development database against test residue.
            assert db.scalar(select(func.count()).select_from(OrganizationJoinRequest).where(
                OrganizationJoinRequest.organization_id.in_(org_ids))) == 0
            assert db.scalar(select(func.count()).select_from(AuthSession).where(
                AuthSession.user_id.in_(users))) == 0
            assert db.scalar(select(func.count()).select_from(User).where(User.id.in_(users))) == 0
            assert db.scalar(select(func.count()).select_from(Organization).where(
                Organization.id.in_(org_ids))) == 0
            assert db.scalar(select(func.count()).select_from(RateLimitCounter).where(
                RateLimitCounter.bucket_hash.in_(set(ip_keys + user_keys)))) == 0
