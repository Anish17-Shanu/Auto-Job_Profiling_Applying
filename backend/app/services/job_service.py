from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import CandidateProfile, ExternalJob, JobStatus, MatchRun
from app.services.errors import NotFoundError


def search_jobs(
    db: Session,
    org_id: int,
    *,
    query: str | None = None,
    provider: str | None = None,
    source_id: int | None = None,
    remote_only: bool = False,
    status: str | None = None,
    candidate_id: int | None = None,
    sort: str = "recent",
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[tuple[ExternalJob, MatchRun | None]], int]:
    stmt = select(ExternalJob, MatchRun).outerjoin(
        MatchRun,
        (MatchRun.external_job_id == ExternalJob.id)
        & (MatchRun.organization_id == org_id)
        & (MatchRun.candidate_profile_id == (candidate_id or -1)),
    ).where(ExternalJob.organization_id == org_id)
    count_stmt = select(func.count(ExternalJob.id)).where(ExternalJob.organization_id == org_id)

    if query:
        like = f"%{query.strip()[:120]}%"
        condition = or_(
            ExternalJob.title.ilike(like),
            ExternalJob.company.ilike(like),
            ExternalJob.location.ilike(like),
            ExternalJob.description.ilike(like),
        )
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    if provider:
        stmt = stmt.where(ExternalJob.provider == provider)
        count_stmt = count_stmt.where(ExternalJob.provider == provider)
    if source_id:
        stmt = stmt.where(ExternalJob.source_id == source_id)
        count_stmt = count_stmt.where(ExternalJob.source_id == source_id)
    if remote_only:
        stmt = stmt.where(ExternalJob.is_remote.is_(True))
        count_stmt = count_stmt.where(ExternalJob.is_remote.is_(True))
    if status:
        job_status = JobStatus(status)
        stmt = stmt.where(ExternalJob.status == job_status)
        count_stmt = count_stmt.where(ExternalJob.status == job_status)

    if sort == "score" and candidate_id:
        order = (MatchRun.score.desc().nullslast(), ExternalJob.last_seen_at.desc())
    elif sort == "title":
        order = (ExternalJob.title.asc(), ExternalJob.company.asc())
    elif sort == "company":
        order = (ExternalJob.company.asc(), ExternalJob.title.asc())
    else:
        order = (ExternalJob.posted_at.desc().nullslast(), ExternalJob.last_seen_at.desc())

    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(*order).limit(limit).offset(offset)).all()
    return [(job, match) for job, match in rows], total


def get_job(db: Session, org_id: int, job_id: int) -> ExternalJob:
    job = db.scalar(select(ExternalJob).where(ExternalJob.id == job_id, ExternalJob.organization_id == org_id))
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def providers_in_use(db: Session, org_id: int) -> list[dict]:
    rows = db.execute(
        select(ExternalJob.provider, func.count(ExternalJob.id))
        .where(ExternalJob.organization_id == org_id)
        .group_by(ExternalJob.provider)
        .order_by(func.count(ExternalJob.id).desc())
    ).all()
    return [{"provider": provider, "count": int(total)} for provider, total in rows]


def candidate_score(db: Session, org_id: int, candidate_id: int, job_id: int) -> MatchRun | None:
    return db.scalar(
        select(MatchRun).where(
            MatchRun.organization_id == org_id,
            MatchRun.candidate_profile_id == candidate_id,
            MatchRun.external_job_id == job_id,
        )
    )


def mark_job_status(db: Session, org_id: int, job_id: int, status: JobStatus) -> ExternalJob:
    job = get_job(db, org_id, job_id)
    job.status = status
    db.commit()
    db.refresh(job)
    return job


def delete_job(db: Session, org_id: int, job_id: int) -> None:
    job = get_job(db, org_id, job_id)
    db.delete(job)
    db.commit()


def top_candidates_for_job(db: Session, org_id: int, job_id: int, limit: int = 5) -> list[tuple[CandidateProfile, MatchRun]]:
    rows = db.execute(
        select(CandidateProfile, MatchRun)
        .join(MatchRun, MatchRun.candidate_profile_id == CandidateProfile.id)
        .where(MatchRun.organization_id == org_id, MatchRun.external_job_id == job_id)
        .order_by(MatchRun.score.desc().nullslast())
        .limit(limit)
    ).all()
    return [(candidate, match) for candidate, match in rows]
