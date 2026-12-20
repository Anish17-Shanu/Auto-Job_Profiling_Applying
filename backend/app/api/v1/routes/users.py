from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.entities import User
from app.schemas.auth import UserCreateRequest, UserRead, UserUpdateRequest
from app.services import user_service

router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("", response_model=list[UserRead])
def list_users(user: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[User]:
    return user_service.list_users(db, user.organization_id)


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    return user_service.create_user(db, user.organization_id, user, payload)


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    return user_service.update_user(db, user.organization_id, user, user_id, payload)
