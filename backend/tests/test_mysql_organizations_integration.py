"""Real MySQL checks for owner onboarding, RBAC, invitations and tenant FKs."""
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from uuid import UUID
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.main import app
from app.models.organization import (
    AuditEvent, Organization, OrganizationInvitation, OrganizationMembership,
    OrganizationRole, Permission, RolePermission,
)
from app.models.user import User
from app.services.authorization import membership_for, require_permission
from app.services.organizations import (
    accept_invitation, create_invitation, create_organization, set_membership_status,
    transfer_owner,
)
from app.services.sessions import create_session
from app.services.jwt_tokens import create_access_token
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_organization_owner_rbac_invitation_tenant_fk_and_concurrency() -> None:
    unique = uuid4().hex
    owner_email = f"org-owner-{unique}@example.com"
    member_email = f"org-member-{unique}@example.com"
    stranger_email = f"org-stranger-{unique}@example.com"
    orgs: list = []
    users: list = []
    invitations: list = []

    with SessionLocal() as db:
        owner = User(full_name="Test Owner", email=owner_email, normalized_email=owner_email,
                     password_hash=None, status="active")
        member = User(full_name="Test Member", email=member_email, normalized_email=member_email,
                      password_hash=None, status="active")
        stranger = User(full_name="Test Stranger", email=stranger_email, normalized_email=stranger_email,
                        password_hash=None, status="active")
        db.add_all([owner, member, stranger])
        db.commit()
        owner_id, member_id, stranger_id = owner.id, member.id, stranger.id
        users = [owner_id, member_id, stranger_id]

    try:
        with SessionLocal() as db:
            owner_user = db.get(User, owner_id)
            org = create_organization(db, owner_user, f"Org {unique}")
            org_id = org.id
            orgs.append(org_id)
            owner_member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id))
            roles = {r.name: r for r in db.scalars(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id))}
            assert org.status == "active" and org.owner_membership_id == owner_member.id
            assert set(roles) == {"Owner", "Admin", "Manager", "Employee"}
            owner_role_id = owner_member.role_id
            employee_role_id = roles["Employee"].id
            assert require_permission(db, owner_user, org_id, "organization.members.invite").id == owner_member.id

        with SessionLocal() as db:
            owner_user = db.get(User, owner_id)
            owner_session, _rt, _csrf = create_session(db, owner_user)
            owner_token = create_access_token(owner_user.id, owner_session.id)
        with TestClient(app) as client:
            created_response = client.post("/api/v1/organizations",
                json={"name": f"API Org {unique}"},
                headers={"Authorization": f"Bearer {owner_token}"})
        assert created_response.status_code == 201, created_response.text
        api_org_id = UUID(created_response.json()["id"])
        orgs.append(api_org_id)
        assert created_response.json()["status"] == "active"
        with SessionLocal() as db:
            api_org = db.get(Organization, api_org_id)
            api_owner = db.get(OrganizationMembership, api_org.owner_membership_id)
            assert api_owner.user_id == owner_id and api_owner.status == "active"

            invite, raw_token = create_invitation(db, owner_member, member_email, employee_role_id)
            invitations.append(invite.id)
            assert len(invite.token_hash) == 32 and raw_token.encode() not in invite.token_hash
            assert invite.expires_at > invite.created_at

        with SessionLocal() as db:
            invited_user = db.get(User, member_id)
            member = accept_invitation(db, invited_user, raw_token)
            assert member.status == "active" and member.role_id == employee_role_id
            owner_member_id = db.scalar(select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id))
            member_session, _rt, _csrf = create_session(db, invited_user)
            member_token = create_access_token(invited_user.id, member_session.id)
        with TestClient(app) as client:
            denied = client.patch(
                f"/api/v1/organizations/{org_id}/members/{owner_member_id}/role",
                json={"role_id": str(employee_role_id)},
                headers={"Authorization": f"Bearer {member_token}"},
            )
            assert denied.status_code == 403

        with SessionLocal() as db:
            owner_member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id))
            expired_invite, expired_token = create_invitation(
                db, owner_member, stranger_email, employee_role_id)
            invitations.append(expired_invite.id)
            expired_invite.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
            db.commit()
            stranger_user = db.get(User, stranger_id)
            with pytest.raises(LookupError):
                accept_invitation(db, stranger_user, expired_token)

        with SessionLocal() as db:
            member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == member_id))
            member.status = "suspended"
            db.commit()
            owner_member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id))
            concurrent_invite, concurrent_token = create_invitation(
                db, owner_member, member_email, employee_role_id)
            invitations.append(concurrent_invite.id)
        def accept_race():
            with SessionLocal() as db:
                invited = db.get(User, member_id)
                try:
                    return accept_invitation(db, invited, concurrent_token).id
                except LookupError:
                    return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            accept_results = list(pool.map(lambda _: accept_race(), range(2)))
        assert sum(value is not None for value in accept_results) == 1

        with SessionLocal() as db:
            stranger = db.get(User, stranger_id)
            with pytest.raises(Exception):
                membership_for(db, stranger, org_id)
            employee = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == member_id))
            with pytest.raises(Exception):
                require_permission(db, stranger, org_id, "organization.members.manage")
            # Cross-organization role references fail at the composite FK.
            other = create_organization(db, stranger, f"Other {unique}")
            orgs.append(other.id)
            other_role = db.scalar(select(OrganizationRole.id).where(
                OrganizationRole.organization_id == other.id,
                OrganizationRole.name == "Employee"))
            invalid = OrganizationMembership(organization_id=org_id, user_id=stranger_id,
                                             role_id=other_role, status="active")
            db.add(invalid)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

        # Multiple API instances share MySQL state; organization-row locking
        # allows only one active invitation for the same address.
        with SessionLocal() as db:
            owner_member_id = db.scalar(select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id))
        def invite_attempt():
            with SessionLocal() as db:
                actor = db.get(OrganizationMembership, owner_member_id)
                try:
                    row, token = create_invitation(db, actor, f"race-{unique}@example.com", employee_role_id)
                    return (row.id, token)
                except FileExistsError:
                    return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: invite_attempt(), range(8)))
        created = [x for x in results if x]
        assert len(created) == 1
        invitations.append(created[0][0])

        # An owner cannot be removed until a transfer leaves a different owner.
        with SessionLocal() as db:
            actor = db.get(OrganizationMembership, owner_member_id)
            member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == member_id))
            with pytest.raises(PermissionError):
                set_membership_status(db, actor, actor.id, "removed")
            transfer_owner(db, actor, member.id)
            assert db.scalar(select(Organization.owner_membership_id).where(
                Organization.id == org_id)) == member.id
            with pytest.raises(PermissionError):
                transfer_owner(db, member, member.id)

        # Endpoints derive access from the authenticated membership, never a
        # client-supplied organization ID alone.
        with SessionLocal() as db:
            outsider = db.get(User, stranger_id)
            outsider_session, _rt, _csrf = create_session(db, outsider)
            outsider_token = create_access_token(outsider.id, outsider_session.id)
        with TestClient(app) as client:
            own_orgs = client.get("/api/v1/organizations",
                headers={"Authorization": f"Bearer {outsider_token}"})
            assert own_orgs.status_code == 200
            assert all(row["id"] != str(org_id) for row in own_orgs.json())
            forbidden = client.get(f"/api/v1/organizations/{org_id}",
                headers={"Authorization": f"Bearer {outsider_token}"})
            assert forbidden.status_code == 404
    finally:
        with SessionLocal() as db:
            # Clean only uniquely marked test organizations/users and their children.
            db.execute(update(Organization).where(Organization.id.in_(orgs)).values(owner_membership_id=None))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(orgs)))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(orgs)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(orgs)))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(orgs)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(orgs)))
            db.execute(delete(Organization).where(Organization.id.in_(orgs)))
            from app.models.auth_session import AuthSession
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(users)))
            db.execute(delete(User).where(User.id.in_(users)))
            db.commit()
