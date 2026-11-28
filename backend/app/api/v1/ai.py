"""Organization-scoped AI Copilot API."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.config import settings
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.ai import AIQueryRequest, AIQueryResponse
from app.services.ai import AIProviderUnavailable, query_copilot
from app.services.authorization import require_permission
from app.services.chroma_vector_store import get_vector_store

router = APIRouter(prefix="/organizations/{organization_id}/ai", tags=["ai"])


@router.post("/query", response_model=AIQueryResponse)
def query(organization_id: UUID, payload: AIQueryRequest,
          user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    # Baseline org membership is mandatory; retrieval independently enforces the
    # documents.read / meetings.read role permission and source-level ACL.
    require_permission(db, user, organization_id, "organization.read")
    try:
        result = query_copilot(db, user, organization_id, payload.question,
            get_vector_store(), limit=payload.limit)
    except AIProviderUnavailable:
        raise HTTPException(503, "The local AI provider is unavailable.") from None
    except Exception:
        # Keep SQL, storage, Ollama and Chroma details out of the response.
        raise HTTPException(503, "AI retrieval is temporarily unavailable.") from None
    return {"answer": result.answer, "sources": [
        {"source_type": source.source_type, "source_id": source.source_id}
        for source in result.sources
    ]}
