"""Recipient-only notifications and resource-filtered organization activity."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user
from app.core.database import get_db
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.notifications import ActivityResponse, NotificationResponse
from app.services.authorization import require_permission
from app.services.notifications import list_activity, list_notifications, mark_notification_read

router = APIRouter(prefix="/organizations/{organization_id}", tags=["notifications", "activity"])


def _actor(permission: str):
    def check(organization_id: UUID, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
        return require_permission(db, user, organization_id, permission)
    return check


@router.get("/notifications", response_model=list[NotificationResponse])
def notifications(organization_id: UUID, unread_only: bool = False,
                  limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                  actor: OrganizationMembership = Depends(_actor("notifications.read")), db: Session = Depends(get_db)):
    return list_notifications(db, organization_id, actor.id, unread_only, limit, offset)


@router.patch("/notifications/{notification_id}/read", response_model=NotificationResponse)
def read(organization_id: UUID, notification_id: UUID,
         actor: OrganizationMembership = Depends(_actor("notifications.read")), db: Session = Depends(get_db)):
    row = mark_notification_read(db, organization_id, actor.id, notification_id)
    if row is None:
        raise HTTPException(404, "Notification not found.")
    return row


@router.get("/activity", response_model=list[ActivityResponse])
def activity(organization_id: UUID, limit: int = Query(50, ge=1, le=100),
             offset: int = Query(0, ge=0),
             actor: OrganizationMembership = Depends(_actor("activity.read")), db: Session = Depends(get_db)):
    return list_activity(db, organization_id, actor, limit, offset)
