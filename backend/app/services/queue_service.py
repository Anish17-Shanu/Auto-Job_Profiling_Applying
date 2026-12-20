from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.models.entities import JobType, QueueJob, QueueStatus, WorkerHeartbeat

MAX_BACKOFF_SECONDS = 3600


def enqueue(
    db: Session,
    *,
    job_type: JobType,
    payload: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
    run_after: datetime | None = None,
    max_attempts: int | None = None,
    revive: bool = False,
) -> QueueJob:
    payload = payload or {}
    max_attempts = max_attempts or settings.queue_max_attempts
    if dedupe_key:
        existing = db.scalar(select(QueueJob).where(QueueJob.dedupe_key == dedupe_key))
        if existing is not None:
            if existing.status in {QueueStatus.pending, QueueStatus.running}:
                return existing
            if existing.status == QueueStatus.done and not revive:
                return existing
            existing.status = QueueStatus.pending
            existing.payload = payload
            existing.attempts = 0
            existing.max_attempts = max_attempts
            existing.run_after = run_after or utcnow()
            existing.locked_at = None
            existing.locked_by = None
            existing.last_error = None
            db.commit()
            return existing
    job = QueueJob(
        job_type=job_type,
        dedupe_key=dedupe_key,
        payload=payload,
        max_attempts=max_attempts,
        run_after=run_after or utcnow(),
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(QueueJob).where(QueueJob.dedupe_key == dedupe_key)) if dedupe_key else None
        if existing is None:
            raise
        return existing
    db.refresh(job)
    return job


def claim_next(db: Session, worker_id: str) -> QueueJob | None:
    now = utcnow()
    stmt = (
        select(QueueJob)
        .where(QueueJob.status == QueueStatus.pending, QueueJob.run_after <= now)
        .order_by(QueueJob.run_after, QueueJob.id)
        .limit(1)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalar(stmt)
    if job is None:
        return None
    job.status = QueueStatus.running
    job.locked_at = now
    job.locked_by = worker_id[:100]
    job.attempts += 1
    db.commit()
    db.refresh(job)
    return job


def mark_done(db: Session, job_id: int, result: dict[str, Any] | None = None) -> None:
    job = db.get(QueueJob, job_id)
    if job is None:
        return
    job.status = QueueStatus.done
    if result:
        job.payload = {**(job.payload or {}), "result": result}
    job.last_error = None
    job.locked_at = None
    job.locked_by = None
    db.commit()


def mark_failed(db: Session, job_id: int, error: str, *, retryable: bool = True) -> str:
    job = db.get(QueueJob, job_id)
    if job is None:
        return "missing"
    job.last_error = (error or "Unknown error")[:2000]
    job.locked_at = None
    job.locked_by = None
    if retryable and job.attempts < job.max_attempts:
        delay = min(30 * (2 ** max(job.attempts - 1, 0)), MAX_BACKOFF_SECONDS)
        job.status = QueueStatus.pending
        job.run_after = utcnow() + timedelta(seconds=delay)
        db.commit()
        return "retry"
    job.status = QueueStatus.dead
    db.commit()
    return "dead"


def recover_stale(db: Session) -> int:
    cutoff = utcnow() - timedelta(minutes=settings.worker_stale_minutes)
    stale = db.scalars(select(QueueJob).where(QueueJob.status == QueueStatus.running, QueueJob.locked_at < cutoff)).all()
    for job in stale:
        job.locked_at = None
        job.locked_by = None
        job.last_error = "Recovered after a worker stopped responding."
        if job.attempts >= job.max_attempts:
            job.status = QueueStatus.dead
        else:
            job.status = QueueStatus.pending
            job.run_after = utcnow()
    if stale:
        db.commit()
    return len(stale)


def heartbeat(db: Session, worker_name: str, kind: str = "worker", details: dict[str, Any] | None = None) -> None:
    now = utcnow()
    result = db.execute(
        update(WorkerHeartbeat)
        .where(WorkerHeartbeat.worker_name == worker_name)
        .values(last_seen_at=now, kind=kind, details=details or {})
    )
    if result.rowcount == 0:
        db.add(WorkerHeartbeat(worker_name=worker_name, kind=kind, last_seen_at=now, details=details or {}))
    db.commit()


def queue_counts(db: Session) -> dict[str, int]:
    counts = {status.value: 0 for status in QueueStatus}
    rows = db.execute(select(QueueJob.status, func.count(QueueJob.id)).group_by(QueueJob.status)).all()
    for status, total in rows:
        key = status.value if hasattr(status, "value") else str(status)
        counts[key] = int(total)
    return counts


def requeue(db: Session, job_id: int) -> QueueJob | None:
    job = db.get(QueueJob, job_id)
    if job is None:
        return None
    if job.status in {QueueStatus.pending, QueueStatus.running}:
        return job
    job.status = QueueStatus.pending
    job.attempts = 0
    job.run_after = utcnow()
    job.last_error = None
    db.commit()
    db.refresh(job)
    return job


def cancel(db: Session, dedupe_key: str, reason: str = "Cancelled.") -> bool:
    """Cancel a pending job. The caller owns the commit."""
    job = db.scalar(select(QueueJob).where(QueueJob.dedupe_key == dedupe_key))
    if job is None or job.status != QueueStatus.pending:
        return False
    job.status = QueueStatus.done
    job.last_error = reason[:2000]
    job.locked_at = None
    job.locked_by = None
    return True


def parse_after(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed
