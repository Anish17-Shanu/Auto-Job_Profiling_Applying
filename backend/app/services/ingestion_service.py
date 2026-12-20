from datetime import timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.engine.skills import extract_job_skills
from app.models.entities import ExternalJob, JobSource, JobStatus
from app.providers.base import NormalizedJob, ProviderError, fingerprint, make_job
from app.providers.registry import get_provider
from app.providers.url_import import import_job_url
from app.services import audit
from app.services.errors import ValidationError
from app.services.source_service import load_credentials


def _upsert_job(db: Session, org_id: int, job: NormalizedJob, *, source_id: int | None) -> tuple[ExternalJob, bool]:
    digest = fingerprint(job.company, job.title, job.location, job.employment_type)
    existing = db.scalar(
        select(ExternalJob).where(ExternalJob.organization_id == org_id, ExternalJob.fingerprint == digest)
    )
    now = utcnow()
    if existing is not None:
        existing.last_seen_at = now
        existing.status = JobStatus.active
        if source_id is not None and existing.source_id is None:
            existing.source_id = source_id
        if len(job.description) > len(existing.description or ""):
            existing.description = job.description
            skills = extract_job_skills(job.description, job.title)
            existing.required_skills = skills.required
            existing.preferred_skills = skills.preferred
        if job.apply_url and not existing.apply_url:
            existing.apply_url = job.apply_url
        existing.compensation = existing.compensation or job.compensation
        existing.posted_at = existing.posted_at or job.posted_at
        if job.raw_payload:
            existing.raw_payload = {**(existing.raw_payload or {}), **job.raw_payload}
        return existing, True

    skills = extract_job_skills(job.description, job.title)
    created = ExternalJob(
        organization_id=org_id,
        source_id=source_id,
        provider=job.provider,
        source_label=job.source_label,
        external_job_id=job.external_job_id,
        fingerprint=digest,
        title=job.title,
        company=job.company,
        location=job.location,
        employment_type=job.employment_type,
        description=job.description,
        apply_url=job.apply_url,
        compensation=job.compensation,
        is_remote=job.is_remote,
        posted_at=job.posted_at,
        required_skills=skills.required,
        preferred_skills=skills.preferred,
        raw_payload=job.raw_payload,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(created)
    return created, False


def sync_source(db: Session, source: JobSource, *, limit: int = 120) -> dict[str, Any]:
    provider = get_provider(source.provider)
    credentials = load_credentials(source)
    started = utcnow()
    source.last_sync_status = "running"
    db.commit()
    try:
        jobs = provider.fetch(source.config or {}, credentials, limit=limit)
        created = 0
        updated = 0
        for job in jobs:
            _job, existed = _upsert_job(db, source.organization_id, job, source_id=source.id)
            if existed:
                updated += 1
            else:
                created += 1
        source.last_synced_at = utcnow()
        source.last_sync_status = "success"
        source.last_error = None
        source.next_sync_at = utcnow() + timedelta(minutes=max(source.sync_interval_minutes, 15))
        audit.record(
            db,
            organization_id=source.organization_id,
            user_id=None,
            action="source.synced",
            entity_type="job_source",
            entity_id=source.id,
            metadata={"created": created, "updated": updated, "fetched": len(jobs)},
        )
        db.commit()
        return {"fetched": len(jobs), "created": created, "updated": updated, "duration_ms": int((utcnow() - started).total_seconds() * 1000)}
    except ProviderError as exc:
        db.rollback()
        source = db.get(JobSource, source.id)
        if source is not None:
            source.last_sync_status = "failed"
            source.last_error = str(exc)[:2000]
            source.last_synced_at = utcnow()
            source.next_sync_at = utcnow() + timedelta(minutes=min(max(source.sync_interval_minutes, 15), 60))
            db.commit()
        raise


def import_url(db: Session, org_id: int, user_id: int, url: str, label: str | None = None) -> tuple[ExternalJob, bool]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValidationError("Enter a full http or https job posting URL.")
    try:
        job = import_job_url(url)
    except ProviderError as exc:
        raise ValidationError(str(exc)) from exc
    if label:
        job = make_job(
            provider=job.provider,
            source_label=label.strip()[:180],
            external_job_id=job.external_job_id,
            title=job.title,
            company=job.company,
            location=job.location,
            employment_type=job.employment_type,
            description=job.description,
            apply_url=job.apply_url or url,
            compensation=job.compensation,
            is_remote=job.is_remote,
            posted_at=job.posted_at,
            raw_payload=job.raw_payload,
        )
    record, existed = _upsert_job(db, org_id, job, source_id=None)
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="job.imported_url",
        entity_type="external_job",
        entity_id=record.id if record.id else None,
        metadata={"url": url[:500], "deduplicated": existed},
    )
    db.commit()
    db.refresh(record)
    return record, existed


def create_manual_job(
    db: Session,
    org_id: int,
    user_id: int,
    *,
    title: str,
    company: str,
    location: str | None,
    employment_type: str | None,
    description: str,
    apply_url: str | None,
    is_remote: bool,
) -> tuple[ExternalJob, bool]:
    normalized = make_job(
        provider="manual",
        source_label="Manual entry",
        external_job_id=None,
        title=title,
        company=company,
        location=location,
        employment_type=employment_type,
        description=description,
        apply_url=apply_url,
        is_remote=is_remote,
        raw_payload={"manual": True},
    )
    record, existed = _upsert_job(db, org_id, normalized, source_id=None)
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="job.manual_updated" if existed else "job.manual_created",
        entity_type="external_job",
        entity_id=record.id if record.id else None,
        metadata={"title": normalized.title[:200], "company": normalized.company[:200]},
    )
    db.commit()
    db.refresh(record)
    return record, existed
