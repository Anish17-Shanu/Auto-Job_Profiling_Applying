import json
from datetime import timedelta
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.crypto import get_cipher
from app.core.database import utcnow
from app.models.entities import JobSource
from app.providers.base import ProviderError
from app.providers.registry import get_provider, provider_descriptors
from app.schemas.domain import JobSourceCreate, JobSourceUpdate
from app.services import audit
from app.services.errors import ConflictError, NotFoundError, ValidationError


def list_sources(db: Session, org_id: int) -> list[JobSource]:
    return list(db.scalars(select(JobSource).where(JobSource.organization_id == org_id).order_by(JobSource.created_at.desc())).all())


def get_source(db: Session, org_id: int, source_id: int) -> JobSource:
    source = db.scalar(select(JobSource).where(JobSource.id == source_id, JobSource.organization_id == org_id))
    if source is None:
        raise NotFoundError("Job source not found.")
    return source


def descriptors() -> list[dict[str, Any]]:
    return [descriptor.model_dump() for descriptor in provider_descriptors()]


def _clean_config(config: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in (config or {}).items():
        if not isinstance(key, str) or not key.strip():
            continue
        text = str(value or "").strip()
        if text:
            cleaned[key.strip()[:60]] = text[:2000]
    return cleaned


def _clean_credentials(credentials: dict[str, str]) -> dict[str, str]:
    return {
        key.strip()[:60]: str(value or "").strip()[:4000]
        for key, value in (credentials or {}).items()
        if str(value or "").strip()
    }


def _encrypt(credentials: dict[str, str]) -> str | None:
    if not credentials:
        return None
    payload = json.dumps(credentials, separators=(",", ":"))
    return get_cipher().encrypt_json(payload)


def load_credentials(source: JobSource) -> dict[str, str]:
    if not source.credentials_encrypted:
        return {}
    try:
        raw = get_cipher().decrypt_json(source.credentials_encrypted)
        data = json.loads(raw)
    except (ValueError, InvalidToken, json.JSONDecodeError) as exc:
        raise ValidationError("Stored credentials cannot be read. Re-enter them for this source.") from exc
    return {str(key): str(value) for key, value in data.items()} if isinstance(data, dict) else {}


def create_source(db: Session, org_id: int, user_id: int, payload: JobSourceCreate) -> JobSource:
    provider = get_provider(payload.provider)
    config = _clean_config(payload.config)
    credentials = _clean_credentials(payload.credentials)
    try:
        provider.validate(config, credentials)
    except ProviderError as exc:
        raise ValidationError(str(exc)) from exc
    source = JobSource(
        organization_id=org_id,
        provider=provider.spec.key,
        label=payload.label.strip(),
        config=config,
        credentials_encrypted=_encrypt(credentials),
        supports_ingestion=provider.spec.supports_ingestion,
        supports_direct_apply=provider.spec.supports_direct_apply,
        sync_interval_minutes=payload.sync_interval_minutes,
        next_sync_at=utcnow() + timedelta(minutes=payload.sync_interval_minutes),
    )
    db.add(source)
    audit.record(db, organization_id=org_id, user_id=user_id, action="source.created", entity_type="job_source", metadata={"provider": source.provider})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("A source with that provider and label already exists.") from exc
    db.refresh(source)
    return source


def update_source(db: Session, org_id: int, user_id: int, source_id: int, payload: JobSourceUpdate) -> JobSource:
    source = get_source(db, org_id, source_id)
    provider = get_provider(source.provider)
    config = _clean_config(payload.config) if payload.config is not None else dict(source.config or {})
    credentials = load_credentials(source)
    if payload.credentials is not None:
        credentials = {**credentials, **_clean_credentials(payload.credentials)}
    try:
        provider.validate(config, credentials)
    except ProviderError as exc:
        raise ValidationError(str(exc)) from exc
    if payload.label is not None:
        source.label = payload.label.strip()
    source.config = config
    if payload.credentials is not None:
        source.credentials_encrypted = _encrypt(credentials)
    if payload.sync_interval_minutes is not None:
        source.sync_interval_minutes = payload.sync_interval_minutes
        source.next_sync_at = utcnow() + timedelta(minutes=payload.sync_interval_minutes)
    if payload.is_active is not None:
        source.is_active = payload.is_active
        source.next_sync_at = utcnow() if payload.is_active else None
    audit.record(db, organization_id=org_id, user_id=user_id, action="source.updated", entity_type="job_source", entity_id=source.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Another source already uses that label.") from exc
    db.refresh(source)
    return source


def delete_source(db: Session, org_id: int, user_id: int, source_id: int) -> None:
    source = get_source(db, org_id, source_id)
    audit.record(db, organization_id=org_id, user_id=user_id, action="source.deleted", entity_type="job_source", entity_id=source.id, metadata={"label": source.label})
    db.delete(source)
    db.commit()


def preview_source(db: Session, org_id: int, source_id: int) -> dict[str, Any]:
    source = get_source(db, org_id, source_id)
    provider = get_provider(source.provider)
    credentials = load_credentials(source)
    jobs = provider.fetch(source.config or {}, credentials, limit=3)
    return {
        "count": len(jobs),
        "sample": [{"title": job.title, "company": job.company, "location": job.location} for job in jobs[:3]],
    }
