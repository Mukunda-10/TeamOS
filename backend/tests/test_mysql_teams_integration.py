"""Real MySQL coverage for team tenancy, authorization, leads and concurrency."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession
from app.models.organization import (
    AuditEvent, Organization, OrganizationMembership, OrganizationRole,
    OrganizationInvitation, RolePermission,
)
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.services.jwt_tokens import create_access_token
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.sessions import create_session
from app.services.teams import add_team_member

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_team_crud_membership_lead_and_tenant_isolation() -> None:
    suffix = uuid4().hex
    emails = [f"team-owner-{suffix}@example.com", f"team-member-{suffix}@example.com",
              f"team-other-{suffix}@example.com"]
    users: list = []
    orgs: list = []
    org_id = None
    member_id = None
    try:
        with SessionLocal() as db:
            people = [User(full_name=f"Team Test {i}", email=email, normalized_email=email,
                           password_hash=None, status="active") for i, email in enumerate(emails)]
            db.add_all(people)
            db.commit()
            users = [p.id for p in people]
            org = create_organization(db, people[0], f"Team Org {suffix}")
            org_id = org.id
            orgs.append(org_id)
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org.id,
                OrganizationMembership.user_id == users[0]))
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org.id, OrganizationRole.name == "Employee"))
            invite, token = create_invitation(db, owner, emails[1], employee_role.id)
            member = accept_invitation(db, people[1], token)
            member_id = member.id
            owner_session, *_ = create_session(db, people[0])
            member_session, *_ = create_session(db, people[1])
            owner_jwt = create_access_token(people[0].id, owner_session.id)
            member_jwt = create_access_token(people[1].id, member_session.id)

        with TestClient(app) as client:
            created = client.post(f"/api/v1/organizations/{org_id}/teams",
                json={"name": "Platform", "description": "Core team"},
                headers={"Authorization": f"Bearer {owner_jwt}"})
            assert created.status_code == 201, created.text
            team_id = created.json()["id"]
            default_list = client.get(f"/api/v1/organizations/{org_id}/teams",
                headers={"Authorization": f"Bearer {member_jwt}"})
            assert default_list.status_code == 200 and team_id in {row["id"] for row in default_list.json()}
            default_detail = client.get(f"/api/v1/organizations/{org_id}/teams/{team_id}",
                headers={"Authorization": f"Bearer {member_jwt}"})
            assert default_detail.status_code == 200
            default_write = client.patch(f"/api/v1/organizations/{org_id}/teams/{team_id}",
                json={"name": "Unauthorized team edit"},
                headers={"Authorization": f"Bearer {member_jwt}"})
            assert default_write.status_code == 403
            added = client.post(f"/api/v1/organizations/{org_id}/teams/{team_id}/members",
                json={"organization_membership_id": str(member_id), "is_lead": True,
                      "permissions": ["teams.read", "teams.manage"]},
                headers={"Authorization": f"Bearer {owner_jwt}"})
            assert added.status_code == 201, added.text
            assert created.json()["lead_membership_id"] is None
            lead = client.put(f"/api/v1/organizations/{org_id}/teams/{team_id}/lead/{member_id}",
                headers={"Authorization": f"Bearer {owner_jwt}"})
            assert lead.status_code == 200 and lead.json()["lead_membership_id"] == str(member_id)
            listed = client.get(f"/api/v1/organizations/{org_id}/teams?search=plat&limit=10&offset=0",
                headers={"Authorization": f"Bearer {member_jwt}"})
            assert listed.status_code == 200 and len(listed.json()) == 1
            denied = client.post(f"/api/v1/organizations/{org_id}/teams",
                json={"name": "Forbidden"},
                headers={"Authorization": f"Bearer {member_jwt}"})
            assert denied.status_code == 403

        # Repeated concurrent add requests serialize on the team row and cannot
        # create duplicate team-membership associations.
        with SessionLocal() as db:
            actor_id = db.scalar(select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == users[0]))
        def add_again():
            with SessionLocal() as db:
                actor = db.get(OrganizationMembership, actor_id)
                return add_team_member(db, org_id, actor, UUID(team_id), member_id, False).id
        from uuid import UUID
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: add_again(), range(6)))
        assert len(set(results)) == 1
        with TestClient(app) as client:
            archived = client.patch(f"/api/v1/organizations/{org_id}/teams/{team_id}",
                json={"status": "archived"},
                headers={"Authorization": f"Bearer {owner_jwt}"})
            assert archived.status_code == 200 and archived.json()["status"] == "archived"

        with SessionLocal() as db:
            other_org = create_organization(db, db.get(User, users[2]), f"Other Team Org {suffix}")
            orgs.append(other_org.id)
            other_member = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == other_org.id,
                OrganizationMembership.user_id == users[2]))
            # A team in one tenant cannot be linked to the other tenant's member.
            db.add(TeamMembership(organization_id=org_id, team_id=UUID(team_id),
                organization_membership_id=other_member.id, status="active"))
            from sqlalchemy.exc import IntegrityError
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        with SessionLocal() as db:
            db.execute(update(Organization).where(Organization.id.in_(orgs)).values(owner_membership_id=None))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(orgs)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(orgs)))
            db.execute(update(Team).where(Team.organization_id.in_(orgs)).values(lead_membership_id=None))
            db.execute(delete(TeamMembership).where(TeamMembership.organization_id.in_(orgs)))
            db.execute(delete(Team).where(Team.organization_id.in_(orgs)))
            db.execute(delete(RolePermission).where(RolePermission.organization_id.in_(orgs)))
            db.execute(delete(OrganizationMembership).where(OrganizationMembership.organization_id.in_(orgs)))
            db.execute(delete(OrganizationRole).where(OrganizationRole.organization_id.in_(orgs)))
            db.execute(delete(Organization).where(Organization.id.in_(orgs)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(users)))
            db.execute(delete(User).where(User.id.in_(users)))
            db.commit()
