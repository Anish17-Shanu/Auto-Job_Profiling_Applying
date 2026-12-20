from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.engine.skills import normalize_candidate_skills
from app.models.entities import CandidateProfile, MatchRun, ResumeVersion
from app.schemas.domain import CandidateProfileCreate, CandidateProfileUpdate
from app.services import audit, storage
from app.services.errors import ConflictError, NotFoundError, ValidationError
from app.services.resume_parser import ResumeParseError, extract_text, summarize_resume


def list_candidates(
    db: Session,
    org_id: int,
    *,
    query: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CandidateProfile], int]:
    stmt = select(CandidateProfile).where(CandidateProfile.organization_id == org_id)
    count_stmt = select(func.count(CandidateProfile.id)).where(CandidateProfile.organization_id == org_id)
    if not include_archived:
        stmt = stmt.where(CandidateProfile.is_archived.is_(False))
        count_stmt = count_stmt.where(CandidateProfile.is_archived.is_(False))
    if query:
        like = f"%{query.strip()[:100]}%"
        condition = (
            CandidateProfile.full_name.ilike(like)
            | CandidateProfile.target_role.ilike(like)
            | CandidateProfile.email.ilike(like)
        )
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(stmt.order_by(CandidateProfile.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return rows, total


def get_candidate(db: Session, org_id: int, candidate_id: int) -> CandidateProfile:
    candidate = db.scalar(
        select(CandidateProfile).where(CandidateProfile.id == candidate_id, CandidateProfile.organization_id == org_id)
    )
    if candidate is None:
        raise NotFoundError("Candidate profile not found.")
    return candidate


def create_candidate(db: Session, org_id: int, user_id: int, payload: CandidateProfileCreate) -> CandidateProfile:
    data = payload.model_dump()
    data["email"] = str(payload.email).strip().lower()
    data["skills"] = normalize_candidate_skills(payload.skills)
    candidate = CandidateProfile(organization_id=org_id, created_by_id=user_id, **data)
    db.add(candidate)
    audit.record(db, organization_id=org_id, user_id=user_id, action="candidate.created", entity_type="candidate", metadata={"target_role": candidate.target_role})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("A candidate with that email already exists in this workspace.") from exc
    db.refresh(candidate)
    return candidate


def update_candidate(
    db: Session, org_id: int, user_id: int, candidate_id: int, payload: CandidateProfileUpdate
) -> CandidateProfile:
    candidate = get_candidate(db, org_id, candidate_id)
    data = payload.model_dump(exclude_unset=True)
    if "email" in data and data["email"] is not None:
        data["email"] = str(data["email"]).strip().lower()
    if "skills" in data and data["skills"] is not None:
        data["skills"] = normalize_candidate_skills(data["skills"])
    for key, value in data.items():
        setattr(candidate, key, value)
    audit.record(db, organization_id=org_id, user_id=user_id, action="candidate.updated", entity_type="candidate", entity_id=candidate.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Another candidate already uses that email.") from exc
    db.refresh(candidate)
    return candidate


def archive_candidate(db: Session, org_id: int, user_id: int, candidate_id: int, archived: bool) -> CandidateProfile:
    candidate = get_candidate(db, org_id, candidate_id)
    candidate.is_archived = archived
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="candidate.archived" if archived else "candidate.restored",
        entity_type="candidate",
        entity_id=candidate.id,
    )
    db.commit()
    db.refresh(candidate)
    return candidate


def delete_candidate(db: Session, org_id: int, user_id: int, candidate_id: int) -> None:
    candidate = get_candidate(db, org_id, candidate_id)
    resumes = db.scalars(
        select(ResumeVersion)
        .join(MatchRun, ResumeVersion.match_run_id == MatchRun.id)
        .where(MatchRun.candidate_profile_id == candidate.id)
    ).all()
    for resume in resumes:
        storage.remove(resume.pdf_path)
        storage.remove(resume.docx_path)
    storage.remove(candidate.resume_file_path)
    audit.record(db, organization_id=org_id, user_id=user_id, action="candidate.deleted", entity_type="candidate", entity_id=candidate.id)
    db.delete(candidate)
    db.commit()


def upload_resume(
    db: Session,
    org_id: int,
    user_id: int,
    candidate_id: int,
    *,
    filename: str,
    data: bytes,
    replace_text: bool = True,
) -> tuple[CandidateProfile, dict]:
    candidate = get_candidate(db, org_id, candidate_id)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValidationError(f"Resume files must be {settings.max_upload_mb} MB or smaller.")
    try:
        text = extract_text(filename, data)
    except ResumeParseError as exc:
        raise ValidationError(str(exc)) from exc
    summary = summarize_resume(text)
    storage.remove(candidate.resume_file_path)
    candidate.resume_file_path = storage.store_bytes(org_id, "candidate-resumes", f"candidate-{candidate.id}-{filename}", data)
    if replace_text:
        candidate.resume_text = text
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="candidate.resume_uploaded",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"filename": filename[:200]},
    )
    db.commit()
    db.refresh(candidate)
    return candidate, summary


def delete_resume_file(db: Session, org_id: int, user_id: int, candidate_id: int) -> CandidateProfile:
    candidate = get_candidate(db, org_id, candidate_id)
    storage.remove(candidate.resume_file_path)
    candidate.resume_file_path = None
    audit.record(db, organization_id=org_id, user_id=user_id, action="candidate.resume_removed", entity_type="candidate", entity_id=candidate.id)
    db.commit()
    db.refresh(candidate)
    return candidate


def preview_resume(filename: str, data: bytes) -> dict:
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValidationError(f"Resume files must be {settings.max_upload_mb} MB or smaller.")
    try:
        text = extract_text(filename, data)
    except ResumeParseError as exc:
        raise ValidationError(str(exc)) from exc
    return summarize_resume(text)
