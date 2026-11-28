"""Live-ACL RAG candidate filtering and source hydration."""
from dataclasses import dataclass
from uuid import UUID
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.document import Document, RagChunk
from app.models.meeting import Meeting, MeetingNote
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.services.authorization import require_permission
from app.services.document_storage import DocumentContentStore, DocumentStorageError, get_document_store
from app.services.documents import get_document
from app.services.authorization import has_permission
from app.services.meetings import get_meeting_notes
from app.services.vector_store import VectorStore
from app.services.rag_indexing import CHUNKING_VERSION, split_source


@dataclass(frozen=True)
class RetrievedSource:
    chunk_id: UUID
    source_type: str
    source_id: UUID
    content: str
    score: float


def retrieve_authorized_sources(db: Session, user: User, organization_id: UUID,
                                query: str, vector_store: VectorStore,
                                limit: int = 8,
                                document_store: DocumentContentStore | None = None) -> list[RetrievedSource]:
    """Search vector IDs, then revalidate every source/version before hydration."""
    membership = require_permission(db, user, organization_id, "organization.read")
    allowed: set[UUID] = set()
    if _has_role_permission(db, membership, "documents.read"):
        offset = 0
        while True:
            page = list(db.scalars(select(Document).where(Document.organization_id == organization_id,
                Document.status == "active", Document.deleted_at.is_(None)).order_by(Document.id)
                .limit(500).offset(offset)))
            if not page:
                break
            allowed.update(document.id for document in page if get_document(
                db, organization_id, document.id, membership.id, "documents.read") is not None)
            offset += len(page)
            if len(page) < 500:
                break
    if _has_role_permission(db, membership, "meetings.read"):
        note_ids = db.scalars(select(MeetingNote.meeting_id).join(Meeting,
            (Meeting.organization_id == MeetingNote.organization_id) &
            (Meeting.id == MeetingNote.meeting_id)).where(
                MeetingNote.organization_id == organization_id, MeetingNote.deleted_at.is_(None),
                Meeting.deleted_at.is_(None)))
        for meeting_id in note_ids:
            note = get_meeting_notes(db, organization_id, meeting_id, membership.id)
            if note is not None:
                allowed.add(note.id)
    if not allowed:
        return []
    candidates = vector_store.search(query, organization_id, allowed, max(1, min(limit, 50)))
    # End the pre-search read snapshot. ACL/version checks below must see commits
    # made while the vector provider was searching.
    db.commit()
    membership = require_permission(db, user, organization_id, "organization.read")
    may_read_documents = has_permission(db, membership, "documents.read")
    may_read_notes = has_permission(db, membership, "meetings.read")
    hydrated: list[RetrievedSource] = []
    store = document_store or get_document_store()
    source_content: dict[UUID, tuple[str, str]] = {}
    source_chunks: dict[UUID, list[str]] = {}
    for candidate in candidates:
        chunk = db.scalar(select(RagChunk).where(RagChunk.organization_id == organization_id,
            RagChunk.id == candidate.chunk_id, RagChunk.index_status == "indexed"))
        if chunk is None or chunk.source_id not in allowed:
            continue
        if chunk.source_type == "document":
            if not may_read_documents:
                continue
            document = get_document(db, organization_id, chunk.source_id, membership.id, "documents.read")
            if (document is None or chunk.document_id != document.id
                    or chunk.content_version != document.content_version
                    or chunk.source_acl_version != document.acl_version):
                continue
            cached = source_content.get(document.id)
            if cached is None:
                try:
                    source_text = store.get(document.storage_key)
                except DocumentStorageError:
                    continue
                cached = ("document", source_text)
                source_content[document.id] = cached
        elif chunk.source_type == "meeting_note":
            if not may_read_notes:
                continue
            note_row = db.scalar(select(MeetingNote).where(MeetingNote.organization_id == organization_id,
                MeetingNote.id == chunk.source_id, MeetingNote.deleted_at.is_(None)))
            note = get_meeting_notes(db, organization_id, note_row.meeting_id, membership.id) if note_row else None
            if (note is None or chunk.meeting_note_id != note.id or chunk.source_id != note.id
                    or chunk.content_version != note.content_version
                    or chunk.source_acl_version != note.acl_version):
                continue
            cached = source_content.get(note.id)
            if cached is None:
                cached = ("meeting_note", note.body)
                source_content[note.id] = cached
        else:
            continue
        if not chunk.chunk_key.startswith(f"{CHUNKING_VERSION}:"):
            continue
        try:
            index = int(chunk.chunk_key.split(":", 1)[1])
        except ValueError:
            continue
        split = source_chunks.get(chunk.source_id)
        if split is None:
            split = split_source(cached[1])
            source_chunks[chunk.source_id] = split
        if index < 0 or index >= len(split):
            continue
        content = split[index]
        hydrated.append(RetrievedSource(chunk.id, chunk.source_type, chunk.source_id,
                                        content, candidate.score))
    return hydrated


def _has_role_permission(db: Session, membership: OrganizationMembership, key: str) -> bool:
    from app.services.authorization import has_permission
    return has_permission(db, membership, key)
