import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import as_utc, utcnow
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from app.models.entities import Organization, RefreshToken, User, UserRole
from app.schemas.auth import RegisterRequest
from app.services import audit
from app.services.errors import AuthenticationError, AuthorizationError, ConflictError, ValidationError


@dataclass
class TokenBundle:
    user: User
    access_token: str
    refresh_token: str
    expires_in: int


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return (slug or "workspace")[:100]


def _unique_slug(db: Session, base: str) -> str:
    slug = _slugify(base)
    candidate = slug
    counter = 1
    while db.scalar(select(Organization.id).where(Organization.slug == candidate)) is not None:
        counter += 1
        candidate = f"{slug}-{counter}"[:120]
    return candidate


def _issue_tokens(db: Session, user: User, *, user_agent: str | None, ip_address: str | None) -> TokenBundle:
    access = create_access_token(user.id, user.organization_id, user.role.value)
    refresh, expires_at = create_refresh_token(user.id, user.organization_id, user.role.value)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh),
            expires_at=expires_at,
            user_agent=(user_agent or "")[:255] or None,
            ip_address=(ip_address or "")[:64] or None,
        )
    )
    return TokenBundle(user=user, access_token=access, refresh_token=refresh, expires_in=settings.access_token_minutes * 60)


def register(
    db: Session,
    payload: RegisterRequest,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> TokenBundle:
    if not settings.allow_registration:
        raise AuthorizationError("Self-service registration is disabled on this deployment.")
    email = str(payload.email).strip().lower()
    problems = validate_password_strength(payload.password, email)
    if problems:
        raise ValidationError(" ".join(problems))
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ConflictError("An account with that email already exists.")
    organization = Organization(
        name=payload.organization_name.strip(),
        slug=_unique_slug(db, payload.organization_name),
        industry=payload.industry.strip()[:120] or "Technology",
    )
    db.add(organization)
    db.flush()
    user = User(
        organization_id=organization.id,
        full_name=payload.full_name.strip(),
        email=email,
        role=UserRole.admin,
        password_hash=hash_password(payload.password),
        last_login_at=utcnow(),
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        organization_id=organization.id,
        user_id=user.id,
        action="auth.register",
        entity_type="organization",
        entity_id=organization.id,
    )
    bundle = _issue_tokens(db, user, user_agent=user_agent, ip_address=ip_address)
    db.commit()
    db.refresh(user)
    return bundle


def authenticate(
    db: Session,
    email: str,
    password: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> TokenBundle:
    normalized = (email or "").strip().lower()
    user = db.scalar(select(User).where(User.email == normalized))
    if user is None:
        raise AuthenticationError("Invalid email or password.")
    now = utcnow()
    locked_until = as_utc(user.locked_until)
    if locked_until and locked_until > now:
        raise AuthenticationError("This account is temporarily locked after repeated failed sign-ins. Try again later.")
    if not user.is_active:
        raise AuthenticationError("This account has been deactivated.")
    if not verify_password(password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_login_count = 0
        db.commit()
        raise AuthenticationError("Invalid email or password.")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    bundle = _issue_tokens(db, user, user_agent=user_agent, ip_address=ip_address)
    audit.record(db, organization_id=user.organization_id, user_id=user.id, action="auth.login")
    db.commit()
    db.refresh(user)
    return bundle


def rotate_refresh(
    db: Session,
    raw_token: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> TokenBundle:
    if not raw_token:
        raise AuthenticationError("A refresh token is required.")
    try:
        payload = decode_refresh_token(raw_token)
    except TokenError as exc:
        raise AuthenticationError("The session has expired. Sign in again.") from exc
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if stored is None:
        raise AuthenticationError("The session has expired. Sign in again.")
    now = utcnow()
    if stored.revoked_at is not None:
        # A revoked token was replayed: revoke every session for this user.
        for token in db.scalars(select(RefreshToken).where(RefreshToken.user_id == stored.user_id)).all():
            if token.revoked_at is None:
                token.revoked_at = now
        db.commit()
        raise AuthenticationError("This session was already used. Sign in again.")
    expires_at = as_utc(stored.expires_at)
    if expires_at is not None and expires_at <= now:
        stored.revoked_at = now
        db.commit()
        raise AuthenticationError("The session has expired. Sign in again.")
    user = db.get(User, int(payload.get("sub", 0)))
    if user is None or not user.is_active:
        raise AuthenticationError("This account is not available.")
    stored.revoked_at = now
    bundle = _issue_tokens(db, user, user_agent=user_agent, ip_address=ip_address)
    db.commit()
    db.refresh(user)
    return bundle


def revoke_refresh(db: Session, raw_token: str) -> None:
    if not raw_token:
        return
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        db.commit()


def revoke_all_sessions(db: Session, user_id: int) -> None:
    now = utcnow()
    for token in db.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))).all():
        token.revoked_at = now
    db.commit()


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    if not verify_password(current_password, user.password_hash):
        raise ValidationError("The current password is incorrect.")
    problems = validate_password_strength(new_password, user.email)
    if problems:
        raise ValidationError(" ".join(problems))
    if verify_password(new_password, user.password_hash):
        raise ValidationError("Choose a password that is different from the current one.")
    user.password_hash = hash_password(new_password)
    audit.record(db, organization_id=user.organization_id, user_id=user.id, action="auth.password_changed")
    db.commit()
    revoke_all_sessions(db, user.id)


def update_profile(db: Session, user: User, *, full_name: str, organization_name: str, industry: str) -> User:
    user.full_name = full_name.strip()
    organization = db.get(Organization, user.organization_id)
    if organization is not None:
        organization.name = organization_name.strip()
        organization.industry = industry.strip()
    audit.record(db, organization_id=user.organization_id, user_id=user.id, action="org.profile_updated")
    db.commit()
    db.refresh(user)
    return user


def cleanup_expired_tokens(db: Session) -> int:
    cutoff: datetime = utcnow() - timedelta(days=7)
    tokens = db.scalars(select(RefreshToken).where(RefreshToken.expires_at < cutoff)).all()
    for token in tokens:
        db.delete(token)
    if tokens:
        db.commit()
    return len(tokens)
