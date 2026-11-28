"""Versioned document and meeting-note embedding/index lifecycle."""
import logging
from uuid import UUID

from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.document import Document, RagChunk
from app.models.meeting import MeetingNote
from app.models.organization import Organization, OrganizationMembership
from app.models.user import User, UserStatus
from app.services.document_storage import DocumentContentStore, DocumentStorageError, get_document_store
from app.services.documents import get_document
from app.services.meetings import get_meeting_notes
from app.services.authorization import has_permission
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)
CHUNKING_VERSION = "recursive-v1"


def split_source(text: str) -> list[str]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120,
        add_start_index=False, separators=["\n\n", "\n", ". ", " ", ""])
    return [part for part in splitter.split_text(text) if part.strip()]


def index_document(db: Session, organization_id: UUID, member: OrganizationMembership,
                   document_id: UUID, vector_store: VectorStore,
                   content_store: DocumentContentStore | None = None) -> int:
    document = get_document(db, organization_id, document_id, member.id, "documents.read")
    if document is None:
        raise LookupError("document")
    try:
        text = (content_store or get_document_store()).get(document.storage_key)
    except DocumentStorageError:
        raise RuntimeError("Document content is unavailable for indexing.") from None
    return _index(db, organization_id, "document", document.id, document.id, None,
        document.content_version, document.acl_version, text, member.id, vector_store)


def index_meeting_note(db: Session, organization_id: UUID, member: OrganizationMembership,
                       meeting_id: UUID, vector_store: VectorStore) -> int:
    note = get_meeting_notes(db, organization_id, meeting_id, member.id)
    if note is None:
        raise LookupError("meeting note")
    return _index(db, organization_id, "meeting_note", note.id, None, note.id,
        note.content_version, note.acl_version, note.body, member.id, vector_store)


def _index(db: Session, organization_id: UUID, source_type: str, source_id: UUID,
           document_id: UUID | None, meeting_note_id: UUID | None, content_version: int,
           acl_version: int, source_text: str, requester_membership_id: UUID,
           vector_store: VectorStore) -> int:
    chunks = split_source(source_text)
    if len(chunks) > 5000:
        raise ValueError("Source exceeds the supported chunk count.")
    keys = [f"{CHUNKING_VERSION}:{index}" for index in range(len(chunks))]
    rows: list[RagChunk] = []
    with db.no_autoflush:
        existing = {row.chunk_key: row for row in db.scalars(select(RagChunk).where(
            RagChunk.organization_id == organization_id, RagChunk.source_type == source_type,
            RagChunk.source_id == source_id, RagChunk.content_version == content_version,
            RagChunk.chunk_key.in_(keys) if keys else False).with_for_update())}
    for key, chunk in zip(keys, chunks):
        row = existing.get(key)
        if row is None:
            row = RagChunk(organization_id=organization_id, source_type=source_type,
                source_id=source_id, document_id=document_id, meeting_note_id=meeting_note_id,
                chunk_key=key, content_version=content_version, source_acl_version=acl_version,
                permission_metadata={"chunking": CHUNKING_VERSION, "source_type": source_type,
                    "source_acl_version": acl_version}, vector_ref="pending",
                index_status="pending")
            db.add(row)
        else:
            row.source_acl_version = acl_version
            row.permission_metadata = {"chunking": CHUNKING_VERSION, "source_type": source_type,
                "source_acl_version": acl_version}
            row.index_status = "pending"
        rows.append(row)
    if not rows:
        # Empty sources intentionally have no eligible vectors.
        old_refs = list(db.scalars(select(RagChunk.vector_ref).where(
            RagChunk.organization_id == organization_id, RagChunk.source_type == source_type,
            RagChunk.source_id == source_id, RagChunk.vector_ref != "pending")))
        db.execute(update(RagChunk).where(RagChunk.organization_id == organization_id,
            RagChunk.source_type == source_type, RagChunk.source_id == source_id,
            RagChunk.index_status != "stale").values(index_status="stale"))
        db.commit()
        _delete_vectors(vector_store, old_refs)
        return 0
    db.flush()
    db.commit()  # pending rows are never query eligible if embedding/indexing fails

    inserted: list[str] = []
    try:
        for row, chunk in zip(rows, chunks):
            ref = vector_store.upsert(row.id, organization_id, source_id, content_version,
                acl_version, chunk, {"chunking": CHUNKING_VERSION, "source_type": source_type,
                    "source_acl_version": acl_version})
            row.vector_ref = ref
            inserted.append(ref)
        db.commit()
    except Exception as exc:
        db.rollback()
        db.execute(update(RagChunk).where(RagChunk.organization_id == organization_id,
            RagChunk.source_type == source_type, RagChunk.source_id == source_id,
            RagChunk.content_version == content_version).values(index_status="failed"))
        db.commit()
        _delete_vectors(vector_store, inserted)
        logger.warning("RAG indexing failed for a source version")
        raise RuntimeError("Source could not be indexed.") from None

    if not _source_version_is_current(db, organization_id, source_type, source_id,
                                      content_version, acl_version, requester_membership_id):
        db.execute(update(RagChunk).where(RagChunk.organization_id == organization_id,
            RagChunk.source_type == source_type, RagChunk.source_id == source_id,
            RagChunk.content_version == content_version).values(index_status="stale"))
        db.commit()
        _delete_vectors(vector_store, inserted)
        return 0

    current_ids = [row.id for row in rows]
    old_refs = list(db.scalars(select(RagChunk.vector_ref).where(
        RagChunk.organization_id == organization_id, RagChunk.source_type == source_type,
        RagChunk.source_id == source_id, RagChunk.id.notin_(current_ids),
        RagChunk.vector_ref != "pending")))
    db.execute(update(RagChunk).where(RagChunk.organization_id == organization_id,
        RagChunk.source_type == source_type, RagChunk.source_id == source_id,
        RagChunk.content_version == content_version, RagChunk.chunk_key.in_(keys)
    ).values(index_status="indexed"))
    db.execute(update(RagChunk).where(RagChunk.organization_id == organization_id,
        RagChunk.source_type == source_type, RagChunk.source_id == source_id,
        RagChunk.id.notin_(current_ids), RagChunk.index_status != "stale"
    ).values(index_status="stale"))
    db.commit()
    _delete_vectors(vector_store, old_refs)
    return len(rows)


def _source_version_is_current(db: Session, organization_id: UUID, source_type: str,
                               source_id: UUID, content_version: int,
                               acl_version: int, requester_membership_id: UUID) -> bool:
    member = db.scalar(select(OrganizationMembership).join(User,
        User.id == OrganizationMembership.user_id).join(Organization,
        Organization.id == OrganizationMembership.organization_id).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.id == requester_membership_id,
            OrganizationMembership.status == "active", User.status == UserStatus.ACTIVE.value,
            Organization.status == "active", Organization.deleted_at.is_(None)))
    permission_key = "documents.read" if source_type == "document" else "meetings.read"
    if member is None or not has_permission(db, member, permission_key):
        return False
    if source_type == "document":
        source = get_document(db, organization_id, source_id, requester_membership_id, permission_key)
    else:
        note_row = db.scalar(select(MeetingNote).where(MeetingNote.organization_id == organization_id,
            MeetingNote.id == source_id, MeetingNote.deleted_at.is_(None)))
        source = get_meeting_notes(db, organization_id, note_row.meeting_id,
            requester_membership_id) if note_row else None
    return bool(source and source.content_version == content_version and source.acl_version == acl_version)


def _delete_vectors(vector_store: VectorStore, refs: list[str]) -> None:
    for ref in set(refs):
        if ref and ref != "pending":
            try:
                vector_store.delete(ref)
            except Exception:
                # Stale relational status keeps these vectors ineligible; cleanup can be retried.
                logger.warning("Stale RAG vector cleanup failed")
