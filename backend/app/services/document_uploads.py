"""Upload orchestration: validate, store original, save extracted text, then index."""
from pathlib import PurePath
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document
from app.models.organization import OrganizationMembership
from app.services.document_extraction import InvalidDocument, validate_and_extract
from app.services.document_storage import DocumentContentStore, DocumentStorageError, get_document_store
from app.services.documents import create_document
from app.services.rag_indexing import index_document
from app.services.vector_store import VectorStore


def upload_document(db: Session, organization_id: UUID, actor: OrganizationMembership,
                    filename: str, content: bytes, description: str | None = None,
                    project_id: UUID | None = None, team_id: UUID | None = None,
                    store: DocumentContentStore | None = None,
                    vector_store: VectorStore | None = None) -> Document:
    store = store or get_document_store()
    safe_name, mime_type, extracted = validate_and_extract(
        filename, content, settings.document_max_upload_bytes)
    extension = PurePath(safe_name).suffix.lower()
    original_key = store.put_file(content, extension)
    try:
        document = create_document(db, organization_id, actor, {
            "title": PurePath(safe_name).stem[:300] or safe_name,
            "description": description,
            "content": extracted,
            "project_id": project_id,
            "team_id": team_id,
            "inherit_project_access": False,
        }, store)
        document.original_filename = safe_name
        document.file_extension = extension
        document.mime_type = mime_type
        document.file_size_bytes = len(content)
        document.file_storage_key = original_key
        document.processing_status = "uploaded"
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        try:
            store.delete_file(original_key)
        except DocumentStorageError:
            pass
        raise

    try:
        document.processing_status = "processing"
        db.commit()
        if vector_store is None:
            raise RuntimeError("Vector provider unavailable")
        count = index_document(db, organization_id, actor, document.id, vector_store, store)
        if count < 1:
            raise RuntimeError("No indexable document chunks")
        document = db.scalar(select(Document).where(Document.organization_id == organization_id,
            Document.id == document.id))
        document.processing_status = "ready"
    except Exception:
        db.rollback()
        document = db.scalar(select(Document).where(Document.organization_id == organization_id,
            Document.id == document.id))
        if document is not None:
            document.processing_status = "failed"
    if document is not None:
        db.commit()
        db.refresh(document)
    return document
