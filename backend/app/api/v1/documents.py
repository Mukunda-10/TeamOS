"""Document metadata/content API with role and resource grant checks."""
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from urllib.parse import quote
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.documents import (DocumentContentResponse, DocumentCreate, DocumentGrantCreate,
    DocumentGrantListItem, DocumentGrantResponse, DocumentResponse, DocumentUpdate)
from app.schemas.ai import RagIndexResponse
from app.services.authorization import require_permission
from app.services.document_storage import DocumentStorageError
from app.services.documents import (add_document_grant, archive_document, create_document,
    get_document, list_document_grants, list_documents, read_content, revoke_document_grant, update_document)
from app.services.rag_indexing import index_document
from app.services.chroma_vector_store import get_vector_store
from app.core.config import settings
from app.services.document_extraction import InvalidDocument
from app.services.document_uploads import upload_document
from app.services.document_storage import get_document_store
from app.models.document import Document

router = APIRouter(prefix="/organizations/{organization_id}/documents", tags=["documents"])


def _actor(permission: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
        return require_permission(db, user, organization_id, permission)
    return check


@router.post("", response_model=DocumentResponse, status_code=201)
def create(organization_id: UUID, payload: DocumentCreate,
           actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    try:
        return create_document(db, organization_id, actor, payload.model_dump())
    except LookupError as exc:
        raise HTTPException(404, f"Referenced {exc.args[0]} not found or inaccessible.") from None
    except ValueError:
        raise HTTPException(413, "Document content exceeds the supported size.") from None
    except DocumentStorageError:
        raise HTTPException(503, "Document storage is unavailable.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Document could not be created.") from None


@router.post("/upload", response_model=DocumentResponse, status_code=201)
async def upload(organization_id: UUID, file: UploadFile = File(...),
                 description: str | None = Form(default=None, max_length=5000),
                 project_id: UUID | None = Form(default=None), team_id: UUID | None = Form(default=None),
                 actor: OrganizationMembership = Depends(_actor("documents.manage")),
                 db: Session = Depends(get_db)):
    try:
        content = await file.read(settings.document_max_upload_bytes + 1)
        if len(content) > settings.document_max_upload_bytes:
            raise HTTPException(413, "The uploaded file exceeds the configured size limit.")
        return upload_document(db, organization_id, actor, file.filename or "", content,
            description, project_id, team_id, vector_store=get_vector_store())
    except InvalidDocument as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError as exc:
        raise HTTPException(404, f"Referenced {exc.args[0]} not found or inaccessible.") from None
    except DocumentStorageError:
        raise HTTPException(503, "Document storage is unavailable.") from None
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise HTTPException(503, "Document upload or processing is temporarily unavailable.") from None
    finally:
        await file.close()


@router.get("", response_model=list[DocumentResponse])
def list_all(organization_id: UUID, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
             search: str | None = Query(default=None, max_length=200),
             actor: OrganizationMembership = Depends(_actor("documents.read")), db: Session = Depends(get_db)):
    return list_documents(db, organization_id, actor.id, limit, offset, search)


@router.get("/{document_id}", response_model=DocumentResponse)
def detail(organization_id: UUID, document_id: UUID,
           actor: OrganizationMembership = Depends(_actor("documents.read")), db: Session = Depends(get_db)):
    document = get_document(db, organization_id, document_id, actor.id, "documents.read")
    if document is None:
        raise HTTPException(404, "Document not found.")
    return document


@router.get("/{document_id}/content", response_model=DocumentContentResponse)
def content(organization_id: UUID, document_id: UUID,
            actor: OrganizationMembership = Depends(_actor("documents.read")), db: Session = Depends(get_db)):
    try:
        result = read_content(db, organization_id, document_id, actor.id)
    except DocumentStorageError:
        raise HTTPException(503, "Document storage is unavailable.") from None
    if result is None:
        raise HTTPException(404, "Document not found.")
    document, body = result
    return DocumentContentResponse(id=document.id, content_version=document.content_version, content=body)


@router.get("/{document_id}/download")
def download(organization_id: UUID, document_id: UUID,
             actor: OrganizationMembership = Depends(_actor("documents.read")), db: Session = Depends(get_db)):
    document = get_document(db, organization_id, document_id, actor.id, "documents.read")
    if document is None or not document.file_storage_key or not document.original_filename:
        raise HTTPException(404, "Document file not found.")
    try:
        content = get_document_store().get_file(document.file_storage_key)
    except DocumentStorageError:
        raise HTTPException(503, "Document storage is unavailable.") from None
    return Response(content=content, media_type=document.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename, safe='')}",
                 "X-Content-Type-Options": "nosniff"})


@router.get("/{document_id}/grants", response_model=list[DocumentGrantListItem])
def grants(organization_id: UUID, document_id: UUID,
          actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    try:
        return list_document_grants(db, organization_id, actor, document_id)
    except LookupError:
        raise HTTPException(404, "Document owner or document not found.") from None


@router.post("/{document_id}/index", response_model=RagIndexResponse)
def index(organization_id: UUID, document_id: UUID,
          actor: OrganizationMembership = Depends(_actor("documents.read")),
          db: Session = Depends(get_db)):
    try:
        count = index_document(db, organization_id, actor, document_id, get_vector_store())
    except LookupError:
        raise HTTPException(404, "Document not found or inaccessible.") from None
    except Exception:
        raise HTTPException(503, "Document indexing is temporarily unavailable.") from None
    document = db.scalar(select(Document).where(Document.organization_id == organization_id,
        Document.id == document_id))
    if document is not None:
        document.processing_status = "ready"
        db.commit()
    return RagIndexResponse(source_type="document", source_id=document_id, indexed_chunks=count)


@router.patch("/{document_id}", response_model=DocumentResponse)
def update(organization_id: UUID, document_id: UUID, payload: DocumentUpdate,
           actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    try:
        return update_document(db, organization_id, actor, document_id, payload.model_dump(exclude_unset=True))
    except LookupError:
        raise HTTPException(404, "Document not found or write grant missing.") from None
    except ValueError:
        raise HTTPException(413, "Document content exceeds the supported size.") from None
    except DocumentStorageError:
        raise HTTPException(503, "Document storage is unavailable.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Document update could not be completed.") from None


@router.post("/{document_id}/grants", response_model=DocumentGrantResponse, status_code=201)
def grant(organization_id: UUID, document_id: UUID, payload: DocumentGrantCreate,
          actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    audience = {"organization_membership_id": payload.organization_membership_id,
                "team_id": payload.team_id, "project_id": payload.project_id}
    try:
        return add_document_grant(db, organization_id, actor, document_id, audience, payload.permissions)
    except LookupError as exc:
        raise HTTPException(404, f"Document owner or grant target ({exc.args[0]}) not found.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A matching grant already exists.") from None


@router.delete("/{document_id}/grants/{grant_id}", status_code=204)
def revoke(organization_id: UUID, document_id: UUID, grant_id: UUID,
           actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    try:
        revoke_document_grant(db, organization_id, actor, document_id, grant_id)
    except LookupError:
        raise HTTPException(404, "Document owner or grant not found.") from None
    return Response(status_code=204)


@router.delete("/{document_id}", status_code=204)
def archive(organization_id: UUID, document_id: UUID,
            actor: OrganizationMembership = Depends(_actor("documents.manage")), db: Session = Depends(get_db)):
    try:
        archive_document(db, organization_id, actor, document_id)
    except LookupError:
        raise HTTPException(404, "Document owner or write grant not found.") from None
    return Response(status_code=204)
