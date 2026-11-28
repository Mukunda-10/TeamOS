"""Organization-level aggregate analytics."""
from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.services.authorization import require_permission
from app.services.analytics import organization_overview

router = APIRouter(prefix="/organizations/{organization_id}/analytics", tags=["analytics"])


@router.get("/overview")
def overview(organization_id: UUID, user: User = Depends(get_current_active_user),
             db: Session = Depends(get_db)):
    require_permission(db, user, organization_id, "analytics.read")
    return organization_overview(db, organization_id)
