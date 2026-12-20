from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import User
from app.schemas.domain import DashboardSummary
from app.services import dashboard_service

router = APIRouter()


@router.get("", response_model=DashboardSummary)
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> DashboardSummary:
    return DashboardSummary(**dashboard_service.summary(db, user.organization_id))
