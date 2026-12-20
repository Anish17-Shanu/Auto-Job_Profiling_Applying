from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, validate_password_strength
from app.models.entities import User, UserRole
from app.schemas.auth import UserCreateRequest, UserUpdateRequest
from app.services import audit
from app.services.errors import ConflictError, NotFoundError, ValidationError


def list_users(db: Session, org_id: int) -> list[User]:
    return list(db.scalars(select(User).where(User.organization_id == org_id).order_by(User.created_at.asc())).all())


def create_user(db: Session, org_id: int, actor: User, payload: UserCreateRequest) -> User:
    email = str(payload.email).strip().lower()
    problems = validate_password_strength(payload.password, email)
    if problems:
        raise ValidationError(" ".join(problems))
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ConflictError("An account with that email already exists.")
    user = User(
        organization_id=org_id,
        full_name=payload.full_name.strip(),
        email=email,
        role=payload.role,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    audit.record(db, organization_id=org_id, user_id=actor.id, action="user.created", entity_type="user", metadata={"role": payload.role.value})
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, org_id: int, actor: User, user_id: int, payload: UserUpdateRequest) -> User:
    user = db.scalar(select(User).where(User.id == user_id, User.organization_id == org_id))
    if user is None:
        raise NotFoundError("User not found.")
    removing_admin = (
        user.role == UserRole.admin
        and ((payload.role is not None and payload.role != UserRole.admin) or payload.is_active is False)
    )
    if removing_admin and _active_admin_count(db, org_id) <= 1:
        raise ValidationError("At least one active administrator is required.")
    if user.id == actor.id and payload.is_active is False:
        raise ValidationError("You cannot deactivate your own account.")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    audit.record(db, organization_id=org_id, user_id=actor.id, action="user.updated", entity_type="user", entity_id=user.id)
    db.commit()
    db.refresh(user)
    return user


def _active_admin_count(db: Session, org_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.organization_id == org_id,
                User.role == UserRole.admin,
                User.is_active.is_(True),
            )
        )
        or 0
    )
