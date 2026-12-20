from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import as_utc, utcnow
from app.models.entities import (
    ApplicationStatus,
    ApplicationTarget,
    CandidateProfile,
    ExternalJob,
    JobSource,
    JobStatus,
    MatchRun,
    ResumeVersion,
    WorkerHeartbeat,
)
from app.services import queue_service


def summary(db: Session, org_id: int) -> dict:
    now = utcnow()
    imported_jobs = _count(db, ExternalJob.id, ExternalJob.organization_id == org_id)
    active_jobs = _count(db, ExternalJob.id, ExternalJob.organization_id == org_id, ExternalJob.status == JobStatus.active)
    candidates = _count(db, CandidateProfile.id, CandidateProfile.organization_id == org_id, CandidateProfile.is_archived.is_(False))
    tailored_resumes = _count(
        db, ResumeVersion.id, ResumeVersion.match_run.has(MatchRun.organization_id == org_id)
    )
    approved_resumes = _count(
        db,
        ResumeVersion.id,
        ResumeVersion.match_run.has(MatchRun.organization_id == org_id),
        ResumeVersion.approved.is_(True),
    )
    pending_review = _count(
        db,
        ResumeVersion.id,
        ResumeVersion.match_run.has(MatchRun.organization_id == org_id),
        ResumeVersion.approved.is_(False),
    )
    application_targets = _count(db, ApplicationTarget.id, ApplicationTarget.organization_id == org_id)
    submitted = _count(
        db,
        ApplicationTarget.id,
        ApplicationTarget.organization_id == org_id,
        ApplicationTarget.status == ApplicationStatus.submitted,
    )
    failed = _count(
        db,
        ApplicationTarget.id,
        ApplicationTarget.organization_id == org_id,
        ApplicationTarget.status.in_([ApplicationStatus.failed, ApplicationStatus.needs_manual_action]),
    )
    sources = _count(db, JobSource.id, JobSource.organization_id == org_id)
    sources_due = _count(
        db,
        JobSource.id,
        JobSource.organization_id == org_id,
        JobSource.is_active.is_(True),
        JobSource.next_sync_at <= now,
    )
    avg_score = db.scalar(
        select(func.avg(MatchRun.score)).where(MatchRun.organization_id == org_id, MatchRun.score.is_not(None))
    )

    recent_matches = list(
        db.scalars(
            select(MatchRun)
            .where(MatchRun.organization_id == org_id)
            .options(
                selectinload(MatchRun.candidate_profile),
                selectinload(MatchRun.external_job),
                selectinload(MatchRun.resume_version),
            )
            .order_by(MatchRun.created_at.desc())
            .limit(5)
        ).all()
    )
    recent_applications = list(
        db.scalars(
            select(ApplicationTarget)
            .where(ApplicationTarget.organization_id == org_id)
            .options(
                selectinload(ApplicationTarget.external_job),
                selectinload(ApplicationTarget.events),
                selectinload(ApplicationTarget.match_run).selectinload(MatchRun.candidate_profile),
                selectinload(ApplicationTarget.match_run).selectinload(MatchRun.resume_version),
            )
            .order_by(ApplicationTarget.created_at.desc())
            .limit(5)
        ).all()
    )
    heartbeats = []
    for beat in db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc())).all():
        last_seen = as_utc(beat.last_seen_at)
        stale = last_seen is None or (now - last_seen) > timedelta(minutes=10)
        heartbeats.append(
            {
                "worker_name": beat.worker_name,
                "kind": beat.kind,
                "last_seen_at": last_seen.isoformat() if last_seen else None,
                "stale": stale,
                "details": beat.details or {},
            }
        )
    return {
        "imported_jobs": imported_jobs,
        "active_jobs": active_jobs,
        "candidates": candidates,
        "tailored_resumes": tailored_resumes,
        "approved_resumes": approved_resumes,
        "application_targets": application_targets,
        "submitted_applications": submitted,
        "pending_review": pending_review,
        "failed_applications": failed,
        "avg_score": round(float(avg_score or 0), 1),
        "sources": sources,
        "sources_due": sources_due,
        "recent_matches": recent_matches,
        "recent_applications": recent_applications,
        "worker_heartbeats": heartbeats,
        "queue": queue_service.queue_counts(db),
    }


def _count(db: Session, column, *conditions) -> int:
    return int(db.scalar(select(func.count(column)).where(*conditions)) or 0)
