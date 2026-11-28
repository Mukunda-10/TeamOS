"""Document content lifecycle and live resource-grant authorization."""
import logging
from uuid import UUID
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from app.models.document import Document, DocumentGrant, DocumentGrantPermission, RagChunk
from app.models.organization import AuditEvent, OrganizationMembership, Permission
from app.models.project import Project, ProjectMembership
from app.models.team import Team, TeamMembership
from app.services.document_storage import DocumentContentStore, DocumentStorageError, get_document_store
from app.services.organizations import _now

logger = logging.getLogger(__name__)


def _has_grant_permission(db: Session, org_id: UUID, document_id: UUID,
                          member_id: UUID, permission: str,
                          current_read: bool = False) -> bool:
    direct = select(DocumentGrant.id).join(DocumentGrantPermission,
        (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
        (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
        Permission.id == DocumentGrantPermission.permission_id).where(
        DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
        DocumentGrant.organization_membership_id == member_id, DocumentGrant.status == "active",
        Permission.permission_key == permission).exists()
    team = select(DocumentGrant.id).join(DocumentGrantPermission,
        (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
        (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
        Permission.id == DocumentGrantPermission.permission_id).join(TeamMembership,
        (TeamMembership.organization_id == DocumentGrant.organization_id) &
        (TeamMembership.team_id == DocumentGrant.team_id)).join(Team, Team.id == TeamMembership.team_id).where(
        DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
        DocumentGrant.status == "active", TeamMembership.organization_membership_id == member_id,
        TeamMembership.status == "active", Team.status == "active", Team.deleted_at.is_(None),
        Permission.permission_key == permission).exists()
    project = select(DocumentGrant.id).join(DocumentGrantPermission,
        (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
        (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
        Permission.id == DocumentGrantPermission.permission_id).join(ProjectMembership,
        (ProjectMembership.organization_id == DocumentGrant.organization_id) &
        (ProjectMembership.project_id == DocumentGrant.project_id)).where(
        DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
        DocumentGrant.status == "active", ProjectMembership.organization_membership_id == member_id,
        ProjectMembership.status == "active", Permission.permission_key == permission).exists()
    if current_read:
        # Mutations call this after locking the document row. Use locking reads
        # for the grant check too: under MySQL REPEATABLE READ, the session may
        # already have a snapshot from authentication/member lookup before it
        # waited for a concurrent revocation to commit. A plain SELECT could
        # then authorize using the revoked grant from that old snapshot.
        grant_checks = (
            select(DocumentGrant.id).join(DocumentGrantPermission,
                (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
                (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
                Permission.id == DocumentGrantPermission.permission_id).where(
                DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
                DocumentGrant.organization_membership_id == member_id,
                DocumentGrant.status == "active", Permission.permission_key == permission),
            select(DocumentGrant.id).join(DocumentGrantPermission,
                (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
                (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
                Permission.id == DocumentGrantPermission.permission_id).join(TeamMembership,
                (TeamMembership.organization_id == DocumentGrant.organization_id) &
                (TeamMembership.team_id == DocumentGrant.team_id)).join(Team, Team.id == TeamMembership.team_id).where(
                DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
                DocumentGrant.status == "active", TeamMembership.organization_membership_id == member_id,
                TeamMembership.status == "active", Team.status == "active", Team.deleted_at.is_(None),
                Permission.permission_key == permission),
            select(DocumentGrant.id).join(DocumentGrantPermission,
                (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
                (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).join(Permission,
                Permission.id == DocumentGrantPermission.permission_id).join(ProjectMembership,
                (ProjectMembership.organization_id == DocumentGrant.organization_id) &
                (ProjectMembership.project_id == DocumentGrant.project_id)).where(
                DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
                DocumentGrant.status == "active", ProjectMembership.organization_membership_id == member_id,
                ProjectMembership.status == "active", Permission.permission_key == permission),
        )
        if any(db.scalar(query.limit(1).with_for_update()) is not None for query in grant_checks):
            return True
    elif db.scalar(select(direct | team | project)):
        return True
    if permission == "documents.read":
        inherited = select(ProjectMembership.id).join(Document, Document.project_id == ProjectMembership.project_id).join(
            Project, Project.id == Document.project_id).where(
            Document.organization_id == org_id, Document.id == document_id, Document.inherit_project_access.is_(True),
            ProjectMembership.organization_id == org_id, ProjectMembership.organization_membership_id == member_id,
            ProjectMembership.status == "active",
            Project.status == "active", Project.deleted_at.is_(None)).exists()
        return bool(db.scalar(select(inherited)))
    return False


def get_document(db: Session, org_id: UUID, document_id: UUID,
                 member_id: UUID, permission: str = "documents.read") -> Document | None:
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id, Document.status == "active", Document.deleted_at.is_(None)))
    if document is None or not _has_grant_permission(db, org_id, document_id, member_id, permission):
        return None
    return document


def list_documents(db: Session, org_id: UUID, member_id: UUID, limit: int, offset: int,
                   query: str | None = None) -> list[Document]:
    statement = select(Document).where(Document.organization_id == org_id,
        Document.status == "active", Document.deleted_at.is_(None))
    if query and query.strip():
        term = f"%{query.strip()[:200]}%"
        statement = statement.where(or_(Document.title.like(term), Document.description.like(term),
                                        Document.original_filename.like(term)))
    rows = list(db.scalars(statement.order_by(Document.updated_at.desc()).limit(limit * 5).offset(offset)))
    return [row for row in rows if _has_grant_permission(db, org_id, row.id, member_id, "documents.read")][:limit]


def list_document_grants(db: Session, org_id: UUID, actor: OrganizationMembership,
                         document_id: UUID) -> list[dict]:
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id, Document.status == "active"))
    if document is None or document.owner_membership_id != actor.id:
        raise LookupError
    rows = db.execute(select(DocumentGrant, Permission.permission_key).outerjoin(
        DocumentGrantPermission, (DocumentGrantPermission.organization_id == DocumentGrant.organization_id) &
        (DocumentGrantPermission.document_grant_id == DocumentGrant.id)).outerjoin(
        Permission, Permission.id == DocumentGrantPermission.permission_id).where(
        DocumentGrant.organization_id == org_id, DocumentGrant.document_id == document_id,
        DocumentGrant.status == "active").order_by(DocumentGrant.created_at)).all()
    result: dict[UUID, dict] = {}
    for grant, key in rows:
        result.setdefault(grant.id, {"id": grant.id, "organization_membership_id": grant.organization_membership_id,
            "team_id": grant.team_id, "project_id": grant.project_id, "status": grant.status, "permissions": []})
        if key:
            result[grant.id]["permissions"].append(key)
    return list(result.values())


def _grant(db: Session, document: Document, actor_id: UUID, audience: dict,
           permissions: set[str]) -> DocumentGrant:
    grant = DocumentGrant(organization_id=document.organization_id, document_id=document.id,
        organization_membership_id=audience.get("organization_membership_id"), team_id=audience.get("team_id"),
        project_id=audience.get("project_id"), status="active", created_by_membership_id=actor_id)
    db.add(grant)
    db.flush()
    permission_rows = list(db.scalars(select(Permission).where(Permission.permission_key.in_(permissions))))
    if len(permission_rows) != len(permissions):
        raise LookupError("permission")
    db.add_all([DocumentGrantPermission(organization_id=document.organization_id,
        document_grant_id=grant.id, permission_id=row.id) for row in permission_rows])
    return grant


def create_document(db: Session, org_id: UUID, actor: OrganizationMembership, fields: dict,
                    store: DocumentContentStore | None = None) -> Document:
    store = store or get_document_store()
    content = fields.pop("content")
    if len(content.encode("utf-8")) > 2_000_000:
        raise ValueError
    project_id, team_id = fields.get("project_id"), fields.get("team_id")
    if project_id is not None and db.scalar(select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id, ProjectMembership.project_id == project_id,
        ProjectMembership.organization_membership_id == actor.id, ProjectMembership.status == "active")) is None:
        raise LookupError("project")
    if team_id is not None and db.scalar(select(TeamMembership.id).where(
        TeamMembership.organization_id == org_id, TeamMembership.team_id == team_id,
        TeamMembership.organization_membership_id == actor.id, TeamMembership.status == "active")) is None:
        raise LookupError("team")
    key = store.put(content)
    document = Document(organization_id=org_id, owner_membership_id=actor.id,
        status="active", processing_status="uploaded", storage_key=key,
        content_version=1, acl_version=1, **fields)
    try:
        db.add(document)
        db.flush()
        _grant(db, document, actor.id, {"organization_membership_id": actor.id},
               {"documents.read", "documents.write"})
        db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
            action="document.created", target_type="document", target_id=document.id, details={}))
        db.commit()
        db.refresh(document)
        return document
    except Exception:
        db.rollback()
        try:
            store.delete(key)
        except DocumentStorageError:
            logger.error("Failed to clean up document content after a database failure")
        raise


def read_content(db: Session, org_id: UUID, document_id: UUID, member_id: UUID,
                 store: DocumentContentStore | None = None) -> tuple[Document, str] | None:
    document = get_document(db, org_id, document_id, member_id, "documents.read")
    if document is None:
        return None
    try:
        return document, (store or get_document_store()).get(document.storage_key)
    except DocumentStorageError:
        raise


def update_document(db: Session, org_id: UUID, actor: OrganizationMembership,
                    document_id: UUID, fields: dict,
                    store: DocumentContentStore | None = None) -> Document:
    store = store or get_document_store()
    # Serialize writes with grant revocation and recheck after taking the same
    # document lock used by grant mutations.
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id, Document.status == "active", Document.deleted_at.is_(None)
    ).with_for_update())
    if document is None or not _has_grant_permission(
            db, org_id, document_id, actor.id, "documents.write", current_read=True):
        db.rollback()
        raise LookupError
    new_key = None
    if "content" in fields and fields["content"] is not None:
        if len(fields["content"].encode("utf-8")) > 2_000_000:
            raise ValueError
        new_key = store.put(fields.pop("content"))
    old_key = document.storage_key
    for key, value in fields.items():
        if value is not None or key == "description":
            setattr(document, key, value.strip() or None if isinstance(value, str) else value)
    if new_key:
        document.storage_key = new_key
        document.content_version += 1
    document.updated_at = _now()
    if new_key:
        db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
            RagChunk.source_type == "document", RagChunk.source_id == document.id,
            RagChunk.index_status != "stale").values(index_status="stale"))
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="document.updated", target_type="document", target_id=document.id,
        details={"content_changed": bool(new_key)}))
    try:
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        if new_key:
            try:
                store.delete(new_key)
            except DocumentStorageError:
                logger.error("Failed to clean up uncommitted document content")
        raise
    if new_key:
        try:
            store.delete(old_key)
        except DocumentStorageError:
            logger.error("Old immutable document version could not be removed")
    return document


def add_document_grant(db: Session, org_id: UUID, actor: OrganizationMembership,
                       document_id: UUID, audience: dict, permissions: set[str]) -> DocumentGrant:
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id, Document.status == "active").with_for_update())
    if document is None or document.owner_membership_id != actor.id:
        raise LookupError
    target_member = audience.get("organization_membership_id")
    if target_member and db.scalar(select(OrganizationMembership.id).where(
        OrganizationMembership.organization_id == org_id, OrganizationMembership.id == target_member,
        OrganizationMembership.status == "active")) is None:
        raise LookupError("member")
    if audience.get("team_id") and db.scalar(select(TeamMembership.id).where(
        TeamMembership.organization_id == org_id, TeamMembership.team_id == audience["team_id"],
        TeamMembership.organization_membership_id == actor.id, TeamMembership.status == "active")) is None:
        raise LookupError("team")
    if audience.get("project_id") and db.scalar(select(ProjectMembership.id).where(
        ProjectMembership.organization_id == org_id, ProjectMembership.project_id == audience["project_id"],
        ProjectMembership.organization_membership_id == actor.id, ProjectMembership.status == "active")) is None:
        raise LookupError("project")
    grant = _grant(db, document, actor.id, audience, permissions)
    document.acl_version += 1
    db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
        RagChunk.source_type == "document", RagChunk.source_id == document.id).values(index_status="stale"))
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="document.grant.created", target_type="document", target_id=document.id,
        details={"grant_id": str(grant.id), "permissions": sorted(permissions)}))
    target_member = audience.get("organization_membership_id")
    if target_member and target_member != actor.id:
        from app.services.notifications import add_notification
        add_notification(db, org_id, target_member, actor.id, "document.shared", "document", document.id,
                         {"title": document.title})
    db.commit()
    db.refresh(grant)
    return grant


def revoke_document_grant(db: Session, org_id: UUID, actor: OrganizationMembership,
                          document_id: UUID, grant_id: UUID) -> None:
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id).with_for_update())
    grant = db.scalar(select(DocumentGrant).where(DocumentGrant.organization_id == org_id,
        DocumentGrant.document_id == document_id, DocumentGrant.id == grant_id).with_for_update())
    if document is None or grant is None or document.owner_membership_id != actor.id:
        raise LookupError
    grant.status, grant.revoked_at = "revoked", _now()
    document.acl_version += 1
    db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
        RagChunk.source_type == "document", RagChunk.source_id == document.id).values(index_status="stale"))
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="document.grant.revoked", target_type="document", target_id=document.id,
        details={"grant_id": str(grant.id)}))
    db.commit()


def archive_document(db: Session, org_id: UUID, actor: OrganizationMembership,
                     document_id: UUID, store: DocumentContentStore | None = None) -> None:
    store = store or get_document_store()
    document = db.scalar(select(Document).where(Document.organization_id == org_id,
        Document.id == document_id, Document.status == "active", Document.deleted_at.is_(None)
    ).with_for_update())
    if (document is None or document.owner_membership_id != actor.id
            or not _has_grant_permission(db, org_id, document_id, actor.id,
                                         "documents.write", current_read=True)):
        db.rollback()
        raise LookupError
    key = document.storage_key
    file_key = document.file_storage_key
    vector_refs = list(db.scalars(select(RagChunk.vector_ref).where(
        RagChunk.organization_id == org_id, RagChunk.source_type == "document",
        RagChunk.source_id == document_id, RagChunk.vector_ref != "pending")))
    document.status, document.deleted_at = "archived", _now()
    document.acl_version += 1
    db.execute(DocumentGrant.__table__.update().where(DocumentGrant.organization_id == org_id,
        DocumentGrant.document_id == document_id).values(status="revoked", revoked_at=_now()))
    db.execute(RagChunk.__table__.update().where(RagChunk.organization_id == org_id,
        RagChunk.source_type == "document", RagChunk.source_id == document_id).values(index_status="stale"))
    db.add(AuditEvent(organization_id=org_id, actor_membership_id=actor.id,
        action="document.archived", target_type="document", target_id=document_id, details={}))
    db.commit()
    try:
        from app.services.chroma_vector_store import get_vector_store
        vector_store = get_vector_store()
        for vector_ref in set(vector_refs):
            vector_store.delete(vector_ref)
    except Exception:
        # Archive and ACL revocation are committed; stale relational state still
        # prevents retrieval if best-effort physical vector deletion fails.
        logger.error("Archived document vector cleanup is pending")
    try:
        store.delete(key)
    except DocumentStorageError:
        logger.error("Archived document content cleanup is pending")
    if file_key:
        try:
            store.delete_file(file_key)
        except DocumentStorageError:
            logger.error("Archived original document cleanup is pending")
