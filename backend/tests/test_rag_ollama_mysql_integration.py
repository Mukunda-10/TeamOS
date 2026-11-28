"""Opt-in live TeamOS RAG test using real Ollama embeddings/chat and MySQL."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from langchain_ollama import OllamaEmbeddings
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, update

from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models.auth_session import AuthSession
from app.models.document import Document, DocumentGrant, DocumentGrantPermission, RagChunk
from app.models.notification import Notification
from app.models.organization import (
    AuditEvent,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationRole,
)
from app.models.user import User
from app.services.chroma_vector_store import ChromaVectorStore, get_vector_store
from app.services.document_storage import get_document_store
from app.services.documents import add_document_grant, revoke_document_grant
from app.services.organizations import accept_invitation, create_invitation, create_organization
from app.services.jwt_tokens import create_access_token
from app.services.sessions import create_session


pytestmark = [
    pytest.mark.ollama_mysql,
    pytest.mark.skipif(
        os.getenv("TEAMOS_MYSQL_INTEGRATION") != "1"
        or os.getenv("TEAMOS_RAG_OLLAMA_MYSQL") != "1",
        reason="set both TEAMOS_MYSQL_INTEGRATION=1 and TEAMOS_RAG_OLLAMA_MYSQL=1",
    ),
]


def _pdf_with_text(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(data))
        data.extend(f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref_offset = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii"))
    return bytes(data)


def test_real_ollama_chroma_mysql_rag_index_query_and_revocation() -> None:
    assert settings.ollama_embedding_model.split(":", 1)[0] == "embeddinggemma"
    embedding_client = OllamaEmbeddings(
        model=settings.ollama_embedding_model,
        base_url=settings.ollama_base_url,
    )
    embedding = embedding_client.embed_query("TeamOS real embedding dimension verification")
    assert len(embedding) == 768

    vector_store = get_vector_store()
    assert isinstance(vector_store, ChromaVectorStore)
    assert isinstance(vector_store._embeddings, OllamaEmbeddings)
    assert vector_store._embeddings.model == settings.ollama_embedding_model
    expected_collection = "teamos_rag_" + sha256(
        settings.ollama_embedding_model.encode("utf-8")
    ).hexdigest()[:12]
    assert vector_store._collection_name == expected_collection
    expected_path = Path(settings.chroma_persist_directory)
    if not expected_path.is_absolute():
        expected_path = Path(__file__).resolve().parents[1] / expected_path
    assert vector_store._path.resolve() == expected_path.resolve()
    print(f"Embedding model: {settings.ollama_embedding_model}; dimensions: {len(embedding)}")
    print(f"Chroma collection: {vector_store._collection_name}; persistence: {vector_store._path.resolve()}")
    print(f"Chat model: {settings.ollama_chat_model}")

    chat_model_before = settings.ollama_chat_model
    suffix = uuid4().hex
    owner_email = f"rag-live-owner-{suffix}@example.com"
    reader_email = f"rag-live-reader-{suffix}@example.com"
    organization_id = None
    organization_ids = []
    user_ids = []
    document_id = None
    grant_id = None
    content_store = get_document_store()
    created_storage_keys: set[str] = set()
    created_file_keys: set[str] = set()
    vector_refs: set[str] = set()

    try:
        with SessionLocal() as db:
            if not {"original_filename", "file_storage_key", "processing_status"} <= {
                column["name"] for column in inspect(db.bind).get_columns("documents")
            }:
                pytest.skip("apply additive document upload migration b3a81d5e90c2 before this test")
            users = [
                User(full_name="RAG Integration Owner", email=owner_email,
                     normalized_email=owner_email, password_hash=None, status="active"),
                User(full_name="RAG Integration Reader", email=reader_email,
                     normalized_email=reader_email, password_hash=None, status="active"),
            ]
            db.add_all(users)
            db.commit()
            user_ids = [user.id for user in users]
            organization = create_organization(db, users[0], f"Live RAG Integration {suffix}")
            organization_id = organization.id
            organization_ids.append(organization.id)
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_ids[0],
            ))
            employee_role = db.scalar(select(OrganizationRole).where(
                OrganizationRole.organization_id == organization_id,
                OrganizationRole.name == "Employee",
            ))
            _, invitation_token = create_invitation(db, owner, reader_email, employee_role.id)
            reader = accept_invitation(db, users[1], invitation_token)
            reader_membership_id = reader.id
            owner_session, _, _ = create_session(db, users[0])
            owner_access_token = create_access_token(users[0].id, owner_session.id)
            reader_session, _, _ = create_session(db, users[1])
            reader_access_token = create_access_token(users[1].id, reader_session.id)
            other_organization = create_organization(db, users[0], f"Other Live RAG Org {suffix}")
            organization_ids.append(other_organization.id)
            other_organization_id = other_organization.id
            pdf_text = ("The distinctive TeamOS integration code is SAPPHIRE-481. "
                "It identifies the approved response for the amber release. "
                "This sentence exists only in a temporary live RAG test document.")
            original_bytes = _pdf_with_text(pdf_text)

        with TestClient(app) as client:
            upload_response = client.post(
                f"/api/v1/organizations/{organization_id}/documents/upload",
                headers={"Authorization": f"Bearer {owner_access_token}"},
                # Deliberately claim a misleading type; server validation must use PDF bytes.
                files={"file": (f"rag-live-{suffix}.pdf", original_bytes, "text/plain")},
            )
            assert upload_response.status_code == 201, upload_response.text
            document_id = UUID(upload_response.json()["id"])

        with SessionLocal() as db:
            owner = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_ids[0],
            ))
            document = db.scalar(select(Document).where(
                Document.organization_id == organization_id, Document.id == document_id))
            assert document is not None
            document_id = document.id
            created_storage_keys.add(document.storage_key)
            assert document.processing_status == "ready"
            assert document.file_storage_key is not None
            created_file_keys.add(document.file_storage_key)
            assert document.file_size_bytes == len(original_bytes)
            assert document.file_extension == ".pdf"
            assert document.mime_type == "application/pdf"
            assert "SAPPHIRE-481" in content_store.get(document.storage_key)
            assert content_store.get_file(document.file_storage_key) == original_bytes
            with TestClient(app) as client:
                denied_before_grant = client.get(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}/download",
                    headers={"Authorization": f"Bearer {reader_access_token}"})
                assert denied_before_grant.status_code == 404

            grant = add_document_grant(db, organization_id, owner, document_id,
                {"organization_membership_id": reader_membership_id}, {"documents.read"})
            grant_id = grant.id

            with TestClient(app) as client:
                reindexed = client.post(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}/index",
                    headers={"Authorization": f"Bearer {owner_access_token}"})
                assert reindexed.status_code == 200, reindexed.text
                assert reindexed.json()["indexed_chunks"] > 0

            with TestClient(app) as client:
                owner_download = client.get(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}/download",
                    headers={"Authorization": f"Bearer {owner_access_token}"})
                reader_download = client.get(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}/download",
                    headers={"Authorization": f"Bearer {reader_access_token}"})
                assert owner_download.status_code == 200 and owner_download.content == original_bytes
                assert reader_download.status_code == 200 and reader_download.content == original_bytes
                cross_org_download = client.get(
                    f"/api/v1/organizations/{other_organization_id}/documents/{document_id}/download",
                    headers={"Authorization": f"Bearer {owner_access_token}"})
                cross_org_query = client.post(
                    f"/api/v1/organizations/{other_organization_id}/ai/query",
                    headers={"Authorization": f"Bearer {owner_access_token}"},
                    json={"question": "What is the distinctive integration code?"})
                assert cross_org_download.status_code == 404
                assert cross_org_query.status_code == 200
                assert cross_org_query.json()["sources"] == []
                assert "SAPPHIRE-481" not in cross_org_query.json()["answer"]

                answer = client.post(
                    f"/api/v1/organizations/{organization_id}/ai/query",
                    headers={"Authorization": f"Bearer {reader_access_token}"},
                    json={"question": "What is the distinctive integration code for the amber release?"})
                assert answer.status_code == 200, answer.text
                answer_body = answer.json()
                assert "SAPPHIRE-481" in answer_body["answer"]
                assert any(source["source_id"] == str(document_id) for source in answer_body["sources"])

                # The API indexed in a separate MySQL transaction; release this
                # session's REPEATABLE READ snapshot before asserting its rows.
                db.commit()
            chunks = list(db.scalars(select(RagChunk).where(
                RagChunk.organization_id == organization_id,
                RagChunk.source_type == "document",
                RagChunk.source_id == document_id,
                RagChunk.index_status == "indexed",
            )))
            assert len(chunks) > 0
            vector_refs.update(chunk.vector_ref for chunk in chunks if chunk.vector_ref != "pending")
            assert all(chunk.content_version == document.content_version for chunk in chunks)
            assert all(chunk.source_acl_version == document.acl_version for chunk in chunks)

            print(f"Indexed chunks: {len(chunks)}; retrieved source chunks: {len(answer_body['sources'])}")

            revoke_document_grant(db, organization_id, owner, document_id, grant_id)
            revoked_document = db.scalar(select(Document).where(
                Document.organization_id == organization_id,
                Document.id == document_id,
            ))
            assert revoked_document.acl_version > chunks[0].source_acl_version
            assert all(db.get(RagChunk, chunk.id).index_status == "stale" for chunk in chunks)

            # Keep the old physical Chroma vectors in place to prove that the
            # current MySQL ACL/version checks—not vector deletion—deny access.
            stale_candidates = vector_store.search(
                "SAPPHIRE-481 amber release", organization_id, {document_id}, limit=8
            )
            assert any(candidate.chunk_id == chunks[0].id for candidate in stale_candidates)
            with TestClient(app) as client:
                denied_download = client.get(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}/download",
                    headers={"Authorization": f"Bearer {reader_access_token}"})
                after_revoke = client.post(
                    f"/api/v1/organizations/{organization_id}/ai/query",
                    headers={"Authorization": f"Bearer {reader_access_token}"},
                    json={"question": "What is the distinctive integration code for the amber release?"})
                assert denied_download.status_code == 404
                assert after_revoke.status_code == 200
                assert after_revoke.json()["sources"] == []
                assert "SAPPHIRE-481" not in after_revoke.json()["answer"]
                archived = client.delete(
                    f"/api/v1/organizations/{organization_id}/documents/{document_id}",
                    headers={"Authorization": f"Bearer {owner_access_token}"})
                assert archived.status_code == 204
            assert not content_store._file_path(document.file_storage_key).exists()
            assert not content_store._path(document.storage_key).exists()
            assert vector_store.search("SAPPHIRE-481 amber release", organization_id,
                {document_id}, limit=8) == []
            assert settings.ollama_chat_model == chat_model_before
            print("Permission revocation denied content; archive removed originals and Chroma vectors.")
    finally:
        if organization_id is not None:
            try:
                with SessionLocal() as db:
                    rows = list(db.scalars(select(Document).where(
                        Document.organization_id == organization_id,
                        Document.original_filename == f"rag-live-{suffix}.pdf")))
                    for row in rows:
                        created_storage_keys.add(row.storage_key)
                        if row.file_storage_key:
                            created_file_keys.add(row.file_storage_key)
                        vector_refs.update(ref for ref in db.scalars(select(RagChunk.vector_ref).where(
                            RagChunk.organization_id == organization_id,
                            RagChunk.source_id == row.id,
                        )) if ref != "pending")
            except Exception:
                pass
        for vector_ref in vector_refs:
            try:
                vector_store.delete(vector_ref)
            except Exception:
                # The fixture is uniquely tagged; a failed vector cleanup is
                # safe for authorization but leaves an orphan test vector.
                pass
        for storage_key in created_storage_keys:
            try:
                content_store.delete(storage_key)
            except Exception:
                pass
        for file_key in created_file_keys:
            try:
                content_store.delete_file(file_key)
            except Exception:
                pass
        if organization_id is not None or user_ids:
            with SessionLocal() as db:
                if organization_ids:
                    db.execute(update(Organization).where(
                        Organization.id.in_(organization_ids)
                    ).values(owner_membership_id=None))
                    db.execute(delete(AuditEvent).where(AuditEvent.organization_id.in_(organization_ids)))
                    db.execute(delete(Notification).where(Notification.organization_id.in_(organization_ids)))
                    db.execute(delete(OrganizationInvitation).where(
                        OrganizationInvitation.organization_id.in_(organization_ids)
                    ))
                    db.execute(delete(RagChunk).where(RagChunk.organization_id.in_(organization_ids)))
                    db.execute(delete(DocumentGrantPermission).where(
                        DocumentGrantPermission.organization_id.in_(organization_ids)
                    ))
                    db.execute(delete(DocumentGrant).where(DocumentGrant.organization_id.in_(organization_ids)))
                    db.execute(delete(Document).where(Document.organization_id.in_(organization_ids)))
                    db.execute(delete(OrganizationMembership).where(
                        OrganizationMembership.organization_id.in_(organization_ids)
                    ))
                    db.execute(delete(OrganizationRole).where(
                        OrganizationRole.organization_id.in_(organization_ids)
                    ))
                    db.execute(delete(Organization).where(Organization.id.in_(organization_ids)))
                if user_ids:
                    db.execute(delete(AuthSession).where(AuthSession.user_id.in_(user_ids)))
                    db.execute(delete(User).where(User.id.in_(user_ids)))
                db.commit()
