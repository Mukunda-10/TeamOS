"""Live MySQL coverage for document content and grants."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession
from app.models.document import Document, DocumentGrant, DocumentGrantPermission, RagChunk
from app.models.organization import (AuditEvent, Organization, OrganizationInvitation,
    OrganizationMembership, OrganizationRole, RolePermission)
from app.models.project import Project, ProjectMembership
from app.models.task import Task, TaskMembership
from app.models.user import User
from app.models.notification import Notification
from app.services.document_storage import get_document_store
from app.services.documents import get_document, revoke_document_grant, update_document
from app.services.jwt_tokens import create_access_token
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.projects import add_project_member, create_project
from app.services.rag import retrieve_authorized_sources
from app.services.rag_indexing import index_document
from app.services.sessions import create_session
from app.services.vector_store import VectorCandidate

pytestmark = pytest.mark.skipif(os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1", reason="opt-in MySQL integration")


def test_mysql_document_grants_revocation_content_versions_and_tenant_isolation() -> None:
    suffix = uuid4().hex
    emails = [f"doc-owner-{suffix}@example.com", f"doc-member-{suffix}@example.com",
              f"doc-outsider-{suffix}@example.com", f"doc-writer-{suffix}@example.com"]
    user_ids: list = []
    org_ids: list = []
    storage_keys: set[str] = set()
    store = get_document_store()
    try:
        with SessionLocal() as db:
            users = [User(full_name=f"Document Test {i}", email=email, normalized_email=email,
                password_hash=None, status="active") for i, email in enumerate(emails)]
            db.add_all(users)
            db.commit()
            user_ids = [user.id for user in users]
            org = create_organization(db, users[0], f"Document Org {suffix}")
            org_ids.append(org.id)
            org_id = org.id
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id, OrganizationMembership.user_id == user_ids[0]))
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Employee"))
            manager_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == org_id, OrganizationRole.name == "Manager"))
            _, token = create_invitation(db, owner, emails[1], employee_role.id)
            _, outsider_token = create_invitation(db, owner, emails[2], employee_role.id)
            _, writer_token = create_invitation(db, owner, emails[3], manager_role.id)
            employee = accept_invitation(db, users[1], token)
            accept_invitation(db, users[2], outsider_token)
            writer = accept_invitation(db, users[3], writer_token)
            owner_id, employee_id = owner.id, employee.id
            writer_id = writer.id
            access = {}
            for user in users:
                session, *_ = create_session(db, user)
                access[user.id] = create_access_token(user.id, session.id)
        owner_headers = {"Authorization": f"Bearer {access[user_ids[0]]}"}
        employee_headers = {"Authorization": f"Bearer {access[user_ids[1]]}"}
        outsider_headers = {"Authorization": f"Bearer {access[user_ids[2]]}"}
        writer_headers = {"Authorization": f"Bearer {access[user_ids[3]]}"}

        with TestClient(app) as client:
            created = client.post(f"/api/v1/organizations/{org_id}/documents", headers=owner_headers,
                json={"title": "Runbook", "content": "Version one"})
            assert created.status_code == 201, created.text
            document_id = UUID(created.json()["id"])
            with SessionLocal() as db:
                storage_keys.add(db.scalar(select(Document.storage_key).where(Document.id == document_id)))
            denied = client.get(f"/api/v1/organizations/{org_id}/documents/{document_id}/content",
                headers=employee_headers)
            assert denied.status_code == 404
            grant = client.post(f"/api/v1/organizations/{org_id}/documents/{document_id}/grants",
                headers=owner_headers, json={"organization_membership_id": str(employee_id),
                                             "permissions": ["documents.read"]})
            assert grant.status_code == 201, grant.text
            readable = client.get(f"/api/v1/organizations/{org_id}/documents/{document_id}/content",
                headers=employee_headers)
            assert readable.status_code == 200 and readable.json()["content"] == "Version one"
            inaccessible = client.get(f"/api/v1/organizations/{org_id}/documents/{document_id}",
                headers=outsider_headers)
            assert inaccessible.status_code == 404
            employee_write = client.patch(f"/api/v1/organizations/{org_id}/documents/{document_id}",
                headers=employee_headers, json={"content": "malicious write"})
            assert employee_write.status_code == 403
            updated = client.patch(f"/api/v1/organizations/{org_id}/documents/{document_id}",
                headers=owner_headers, json={"content": "Version two"})
            assert updated.status_code == 200 and updated.json()["content_version"] == 2
            with SessionLocal() as db:
                storage_keys.add(db.scalar(select(Document.storage_key).where(Document.id == document_id)))
                owner_member = db.get(OrganizationMembership, owner_id)
                class CandidateIndex:
                    def __init__(self):
                        self.chunk_ids = []
                    def upsert(self, chunk_id, organization_id, source_id, content_version,
                               acl_version, text, permission_metadata):
                        self.chunk_ids.append(chunk_id)
                        return f"test-vector-{chunk_id}"
                    def delete(self, vector_ref):
                        pass
                    def search(self, query, organization_id, source_ids, limit):
                        return [VectorCandidate(chunk_id=chunk_id, score=0.91)
                                for chunk_id in self.chunk_ids[:limit]]
                candidate_index = CandidateIndex()
                assert index_document(db, org_id, owner_member, document_id,
                    candidate_index, store) == 1
                chunk_id = candidate_index.chunk_ids[0]
                employee_user = db.get(User, user_ids[1])
                outsider_user = db.get(User, user_ids[2])
                blocked = retrieve_authorized_sources(db, outsider_user, org_id, "confidential",
                    candidate_index, document_store=store)
                assert blocked == []
                allowed = retrieve_authorized_sources(db, employee_user, org_id, "runbook",
                    candidate_index, document_store=store)
                assert len(allowed) == 1 and allowed[0].content == "Version two"
            revoked = client.delete(f"/api/v1/organizations/{org_id}/documents/{document_id}/grants/{grant.json()['id']}",
                headers=owner_headers)
            assert revoked.status_code == 204
            excluded = client.get(f"/api/v1/organizations/{org_id}/documents/{document_id}/content",
                headers=employee_headers)
            assert excluded.status_code == 404
            with SessionLocal() as db:
                assert db.scalar(select(RagChunk.index_status).where(RagChunk.source_id == document_id)) == "stale"

            # A non-owner Manager has organization-level document management
            # baseline plus an explicit write grant. Race revoking that resource
            # grant with an authenticated write.
            write_grant = client.post(f"/api/v1/organizations/{org_id}/documents/{document_id}/grants",
                headers=owner_headers, json={"organization_membership_id": str(writer_id),
                                             "permissions": ["documents.read", "documents.write"]})
            assert write_grant.status_code == 201, write_grant.text
            write_grant_id = UUID(write_grant.json()["id"])
            assert client.get(f"/api/v1/organizations/{org_id}/documents/{document_id}/content",
                              headers=writer_headers).status_code == 200
            with SessionLocal() as db:
                owner_member = db.get(OrganizationMembership, owner_id)
                writer_write_grant = db.scalar(select(DocumentGrant).where(
                    DocumentGrant.organization_id == org_id,
                    DocumentGrant.document_id == document_id,
                    DocumentGrant.organization_membership_id == writer_id,
                    DocumentGrant.status == "active"))
                assert writer_write_grant is not None and writer_write_grant.id == write_grant_id
                rag_status_before_race = db.scalar(select(RagChunk.index_status).where(
                    RagChunk.organization_id == org_id, RagChunk.source_id == document_id))
            revoke_ready, allow_revoke_commit = Event(), Event()

            def revoke_writer_grant():
                with SessionLocal() as revoke_db:
                    commit = revoke_db.commit
                    def pause_before_commit():
                        revoke_ready.set()
                        if not allow_revoke_commit.wait(10):
                            raise TimeoutError("test did not release the document lock")
                        commit()
                    revoke_db.commit = pause_before_commit
                    revoke_document_grant(revoke_db, org_id, owner_member,
                        document_id, write_grant_id)
                return True

            writer_started = Event()
            def race_document_write():
                if not revoke_ready.wait(10):
                    return "revocation did not reach commit"
                writer_started.set()
                with SessionLocal() as write_db:
                    # API authorization reads membership/role before update_document
                    # locks the resource, matching the MySQL transaction sequence.
                    from app.services.authorization import require_permission
                    actor = require_permission(write_db, write_db.get(User, user_ids[3]),
                                               org_id, "documents.manage")
                    try:
                        update_document(write_db, org_id, actor, document_id,
                            {"content": "Unauthorized post-revocation replacement"}, store)
                    except LookupError:
                        return "denied"
                    return "written"

            with ThreadPoolExecutor(max_workers=2) as pool:
                revoke_future = pool.submit(revoke_writer_grant)
                assert revoke_ready.wait(10)
                writer_future = pool.submit(race_document_write)
                assert writer_started.wait(5)
                time.sleep(0.2)  # allow the competing SELECT ... FOR UPDATE to block
                allow_revoke_commit.set()
                assert revoke_future.result(timeout=10) is True
                assert writer_future.result(timeout=10) == "denied"
            with SessionLocal() as db:
                current = db.scalar(select(Document).where(
                    Document.organization_id == org_id, Document.id == document_id))
                assert current.content_version == 2
                assert store.get(current.storage_key) == "Version two"
                assert get_document(db, org_id, document_id, owner_id, "documents.read") is not None
                assert get_document(db, org_id, document_id, writer_id, "documents.read") is None
                assert db.scalar(select(RagChunk.index_status).where(
                    RagChunk.organization_id == org_id, RagChunk.source_id == document_id)) == rag_status_before_race

            # Project inheritance is explicit on the document and requires project membership.
            with SessionLocal() as db:
                owner_membership = db.get(OrganizationMembership, owner_id)
                project = create_project(db, org_id, owner_membership, f"Shared {suffix}", None, None)
                project_id = project.id
                add_project_member(db, org_id, owner_membership, project_id, employee_id)
            inherited = client.post(f"/api/v1/organizations/{org_id}/documents", headers=owner_headers,
                json={"title": "Project handbook", "content": "Shared by explicit project inheritance",
                      "project_id": str(project_id), "inherit_project_access": True})
            assert inherited.status_code == 201, inherited.text
            inherited_id = UUID(inherited.json()["id"])
            with SessionLocal() as db:
                inherited_key = db.scalar(select(Document.storage_key).where(Document.id == inherited_id))
                storage_keys.add(inherited_key)
                other_org = create_organization(db, db.get(User, user_ids[2]), f"Other Document Org {suffix}")
                org_ids.append(other_org.id)
                other_member = db.scalar(select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == other_org.id,
                    OrganizationMembership.user_id == user_ids[2]))
                other_member_id = other_member.id
                with pytest.raises(IntegrityError):
                    db.add(Document(organization_id=other_org.id, title="cross tenant", status="active",
                        owner_membership_id=other_member_id, project_id=project_id,
                        storage_key=f"invalid-{suffix}.txt"))
                    db.commit()
                db.rollback()
            inherited_read = client.get(f"/api/v1/organizations/{org_id}/documents/{inherited_id}/content",
                headers=employee_headers)
            assert inherited_read.status_code == 200
            archived = client.delete(f"/api/v1/organizations/{org_id}/documents/{inherited_id}", headers=owner_headers)
            assert archived.status_code == 204
            assert not (store.root / inherited_key).exists()
    finally:
        for key in storage_keys:
            try:
                store.delete(key)
            except Exception:
                pass
        with SessionLocal() as db:
            db.execute(update(Organization).where(Organization.id.in_(org_ids)).values(owner_membership_id=None))
            db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(org_ids)))
            db.execute(delete(Notification).where(Notification.organization_id.in_(org_ids)))
            db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id.in_(org_ids)))
            db.execute(delete(RagChunk).where(RagChunk.organization_id.in_(org_ids)))
            db.execute(delete(DocumentGrantPermission).where(DocumentGrantPermission.organization_id.in_(org_ids)))
            db.execute(delete(DocumentGrant).where(DocumentGrant.organization_id.in_(org_ids)))
            db.execute(delete(Document).where(Document.organization_id.in_(org_ids)))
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
