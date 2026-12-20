from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import AuditEvent, User
from app.schemas.common import Page
from app.schemas.domain import AuditEventRead

router = APIRouter()


@router.get("", response_model=Page[AuditEventRead])
def list_audit_events(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    action: str | None = Query(default=None, max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
) -> Page[AuditEventRead]:
    stmt = select(AuditEvent).where(AuditEvent.organization_id == user.organization_id)
    count_stmt = select(func.count(AuditEvent.id)).where(AuditEvent.organization_id == user.organization_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
        count_stmt = count_stmt.where(AuditEvent.action == action)
    total = int(db.scalar(count_stmt) or 0)
    events = db.scalars(
        stmt.order_by(AuditEvent.created_at.desc()).limit(page_size).offset((page - 1) * page_size)
    ).all()
    return Page[AuditEventRead](
        items=[AuditEventRead.model_validate(event) for event in events],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )
