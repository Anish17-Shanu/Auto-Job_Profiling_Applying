from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import utcnow
from app.engine.matching import MatchResult, compute_match
from app.engine.rendering import render_resume_docx, render_resume_pdf
from app.engine.tailoring import build_tailored_resume
from app.models.entities import (
    ApplicationTarget,
    ApprovalStatus,
    CandidateProfile,
    ExternalJob,
    JobStatus,
    MatchRun,
    MatchStatus,
    ResumeVersion,
)
from app.services import audit, storage
from app.services.errors import NotFoundError, ValidationError


def _compute(candidate: CandidateProfile, job: ExternalJob) -> MatchResult:
    return compute_match(
        job_title=job.title,
        job_description=job.description or "",
        job_location=job.location or "",
        job_is_remote=bool(job.is_remote),
        required_skills=list(job.required_skills or []),
        preferred_skills=list(job.preferred_skills or []),
        candidate_target_role=candidate.target_role,
        candidate_skills=list(candidate.skills or []),
        candidate_years=candidate.years_experience,
        candidate_location=candidate.location,
        candidate_preferred_locations=list(candidate.preferred_locations or []),
        candidate_remote_preference=candidate.remote_preference.value if hasattr(candidate.remote_preference, "value") else str(candidate.remote_preference),
    )


def _get_candidate(db: Session, org_id: int, candidate_id: int) -> CandidateProfile:
    candidate = db.scalar(
        select(CandidateProfile).where(
            CandidateProfile.id == candidate_id,
            CandidateProfile.organization_id == org_id,
            CandidateProfile.is_archived.is_(False),
        )
    )
    if candidate is None:
        raise NotFoundError("Candidate profile not found.")
    return candidate


def _get_job(db: Session, org_id: int, job_id: int) -> ExternalJob:
    job = db.scalar(select(ExternalJob).where(ExternalJob.id == job_id, ExternalJob.organization_id == org_id))
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def get_match(db: Session, org_id: int, match_id: int) -> MatchRun:
    match = db.scalar(
        select(MatchRun)
        .where(MatchRun.id == match_id, MatchRun.organization_id == org_id)
        .options(
            selectinload(MatchRun.candidate_profile),
            selectinload(MatchRun.external_job),
            selectinload(MatchRun.resume_version),
            selectinload(MatchRun.application_target).selectinload(ApplicationTarget.events),
        )
    )
    if match is None:
        raise NotFoundError("Match not found.")
    return match


def list_matches(
    db: Session,
    org_id: int,
    *,
    candidate_id: int | None = None,
    approval_status: str | None = None,
    min_score: float | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[MatchRun], int]:
    stmt = select(MatchRun).where(MatchRun.organization_id == org_id)
    count_stmt = select(func.count(MatchRun.id)).where(MatchRun.organization_id == org_id)
    if candidate_id:
        stmt = stmt.where(MatchRun.candidate_profile_id == candidate_id)
        count_stmt = count_stmt.where(MatchRun.candidate_profile_id == candidate_id)
    if approval_status:
        try:
            approval = ApprovalStatus(approval_status)
        except ValueError as exc:
            raise ValidationError("Unknown approval status filter.") from exc
        stmt = stmt.where(MatchRun.approval_status == approval)
        count_stmt = count_stmt.where(MatchRun.approval_status == approval)
    if min_score is not None:
        stmt = stmt.where(MatchRun.score >= min_score)
        count_stmt = count_stmt.where(MatchRun.score >= min_score)
    if query:
        like = f"%{query.strip()[:100]}%"
        stmt = stmt.join(ExternalJob, MatchRun.external_job_id == ExternalJob.id).where(
            ExternalJob.title.ilike(like) | ExternalJob.company.ilike(like)
        )
        count_stmt = count_stmt.join(ExternalJob, MatchRun.external_job_id == ExternalJob.id).where(
            ExternalJob.title.ilike(like) | ExternalJob.company.ilike(like)
        )
    total = int(db.scalar(count_stmt) or 0)
    matches = list(
        db.scalars(
            stmt.options(
                selectinload(MatchRun.candidate_profile),
                selectinload(MatchRun.external_job),
                selectinload(MatchRun.resume_version),
            )
            .order_by(MatchRun.score.desc().nullslast(), MatchRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return matches, total


def generate_matches(
    db: Session,
    org_id: int,
    user_id: int,
    candidate_id: int,
    job_ids: list[int] | None = None,
    *,
    tailor_limit: int = 6,
) -> list[MatchRun]:
    candidate = _get_candidate(db, org_id, candidate_id)
    stmt = select(ExternalJob).where(ExternalJob.organization_id == org_id, ExternalJob.status == JobStatus.active)
    if job_ids:
        stmt = stmt.where(ExternalJob.id.in_(job_ids[:300]))
    else:
        stmt = stmt.order_by(ExternalJob.posted_at.desc().nullslast(), ExternalJob.id.desc()).limit(300)
    jobs = list(db.scalars(stmt).all())
    if not jobs:
        raise ValidationError("No imported jobs are available to match. Sync a source or import a job URL first.")

    touched: list[MatchRun] = []
    for job in jobs:
        result = _compute(candidate, job)
        match = db.scalar(
            select(MatchRun).where(
                MatchRun.organization_id == org_id,
                MatchRun.candidate_profile_id == candidate.id,
                MatchRun.external_job_id == job.id,
            )
        )
        if match is None:
            match = MatchRun(
                organization_id=org_id,
                candidate_profile_id=candidate.id,
                external_job_id=job.id,
            )
            db.add(match)
        match.status = MatchStatus.completed
        match.score = result.score
        match.score_breakdown = result.breakdown
        match.stage_results = {"matching": "completed", "tailoring": "pending"}
        match.error_message = None
        match.completed_at = utcnow()
        touched.append(match)
    db.flush()

    ranked = sorted(touched, key=lambda item: item.score or 0, reverse=True)
    for match in ranked[: max(tailor_limit, 0)]:
        if match.resume_version is None:
            _tailor(db, candidate, match)
    if tailor_limit > 0:
        for match in ranked[: max(tailor_limit, 0)]:
            if match.resume_version is not None:
                match.stage_results = {**(match.stage_results or {}), "tailoring": "completed"}
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="matches.generated",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"jobs": len(jobs), "tailored": min(tailor_limit, len(ranked))},
    )
    db.commit()
    ids = [match.id for match in ranked[: max(tailor_limit, 60)]]
    return list(
        db.scalars(
            select(MatchRun)
            .where(MatchRun.id.in_(ids))
            .options(
                selectinload(MatchRun.candidate_profile),
                selectinload(MatchRun.external_job),
                selectinload(MatchRun.resume_version),
            )
            .order_by(MatchRun.score.desc())
        ).all()
    )


def tailor_match(db: Session, org_id: int, user_id: int, match_id: int, *, force: bool = True) -> MatchRun:
    match = get_match(db, org_id, match_id)
    if match.candidate_profile.is_archived:
        raise ValidationError("That candidate profile is archived.")
    if match.resume_version is not None and not force:
        return match
    candidate = match.candidate_profile
    if not (candidate.resume_text or "").strip() and not (candidate.summary or "").strip():
        raise ValidationError("Add a resume or professional summary before tailoring.")
    _tailor(db, candidate, match)
    match.stage_results = {**(match.stage_results or {}), "tailoring": "completed"}
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="matches.tailored",
        entity_type="match",
        entity_id=match.id,
    )
    db.commit()
    return get_match(db, org_id, match_id)


def _tailor(db: Session, candidate: CandidateProfile, match: MatchRun) -> ResumeVersion:
    job = match.external_job or db.get(ExternalJob, match.external_job_id)
    if job is None:
        raise NotFoundError("Job not found for this match.")
    result = _compute(candidate, job)
    tailored = build_tailored_resume(candidate, job, result)
    pdf_bytes = render_resume_pdf(tailored)
    docx_bytes = render_resume_docx(tailored)

    existing = match.resume_version
    if existing is None:
        existing = db.scalar(select(ResumeVersion).where(ResumeVersion.match_run_id == match.id))
    if existing is not None:
        storage.remove(existing.pdf_path)
        storage.remove(existing.docx_path)

    pdf_path = storage.store_bytes(match.organization_id, "resumes", f"match-{match.id}-resume.pdf", pdf_bytes)
    docx_path = storage.store_bytes(match.organization_id, "resumes", f"match-{match.id}-resume.docx", docx_bytes)

    if existing is None:
        existing = ResumeVersion(match_run_id=match.id, candidate_profile_id=candidate.id)
        db.add(existing)
        match.resume_version = existing
    existing.tailored_resume = tailored.plain_text()
    existing.cover_letter = tailored.cover_letter
    existing.fit_summary = tailored.fit_summary
    existing.change_summary = tailored.change_summary
    existing.matched_skills = tailored.matched_skills
    existing.missing_skills = tailored.missing_skills
    existing.pdf_path = pdf_path
    existing.docx_path = docx_path
    existing.approved = False
    existing.approved_at = None
    existing.approved_by_id = None
    match.approval_status = ApprovalStatus.pending
    db.flush()
    return existing


def approve_resume(db: Session, org_id: int, user_id: int, match_id: int, approved: bool) -> MatchRun:
    match = get_match(db, org_id, match_id)
    resume = match.resume_version
    if resume is None:
        raise ValidationError("Generate the tailored resume before approving it.")
    resume.approved = approved
    resume.approved_at = utcnow() if approved else None
    resume.approved_by_id = user_id if approved else None
    match.approval_status = ApprovalStatus.approved if approved else ApprovalStatus.rejected
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="resume.approved" if approved else "resume.rejected",
        entity_type="match",
        entity_id=match.id,
    )
    db.commit()
    return get_match(db, org_id, match_id)


def delete_match(db: Session, org_id: int, user_id: int, match_id: int) -> None:
    match = get_match(db, org_id, match_id)
    if match.application_target is not None and match.application_target.status.value in {"submitted", "submitting"}:
        raise ValidationError("Submitted applications cannot be deleted.")
    if match.resume_version is not None:
        storage.remove(match.resume_version.pdf_path)
        storage.remove(match.resume_version.docx_path)
    audit.record(db, organization_id=org_id, user_id=user_id, action="match.deleted", entity_type="match", entity_id=match.id)
    db.delete(match)
    db.commit()


def stats(db: Session, org_id: int) -> dict[str, Any]:
    avg = db.scalar(select(func.avg(MatchRun.score)).where(MatchRun.organization_id == org_id, MatchRun.score.is_not(None)))
    return {"avg_score": round(float(avg or 0), 1)}
