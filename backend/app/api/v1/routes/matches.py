import re

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.engine.rendering import render_cover_letter_docx, render_cover_letter_pdf
from app.models.entities import User
from app.schemas.common import MessageResponse, Page
from app.schemas.domain import (
    MatchGenerationRequest,
    MatchRunRead,
    ResumeApprovalRequest,
)
from app.services import match_service, storage
from app.services.errors import NotFoundError

router = APIRouter()


def _filename(value: str, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")[:80] or "application"
    return f"{stem}{suffix}"


@router.post("/generate", response_model=list[MatchRunRead])
def generate_matches(
    payload: MatchGenerationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MatchRunRead]:
    matches = match_service.generate_matches(
        db,
        user.organization_id,
        user.id,
        payload.candidate_profile_id,
        payload.external_job_ids,
        tailor_limit=payload.tailor_limit,
    )
    return [MatchRunRead.model_validate(match) for match in matches]


@router.get("", response_model=Page[MatchRunRead])
def list_matches(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    candidate_id: int | None = None,
    approval_status: str | None = Query(default=None, pattern="^(pending|approved|rejected)$"),
    min_score: float | None = Query(default=None, ge=0, le=100),
    query: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Page[MatchRunRead]:
    matches, total = match_service.list_matches(
        db,
        user.organization_id,
        candidate_id=candidate_id,
        approval_status=approval_status,
        min_score=min_score,
        query=query,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page[MatchRunRead](
        items=[MatchRunRead.model_validate(match) for match in matches],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )


@router.get("/{match_id}", response_model=MatchRunRead)
def get_match(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MatchRunRead:
    return MatchRunRead.model_validate(match_service.get_match(db, user.organization_id, match_id))


@router.post("/{match_id}/tailor", response_model=MatchRunRead)
def tailor_match(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MatchRunRead:
    match = match_service.tailor_match(db, user.organization_id, user.id, match_id, force=True)
    return MatchRunRead.model_validate(match)


@router.post("/{match_id}/approve", response_model=MatchRunRead)
def approve_match(
    match_id: int,
    payload: ResumeApprovalRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MatchRunRead:
    match = match_service.approve_resume(db, user.organization_id, user.id, match_id, payload.approved)
    return MatchRunRead.model_validate(match)


@router.delete("/{match_id}", response_model=MessageResponse)
def delete_match(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    match_service.delete_match(db, user.organization_id, user.id, match_id)
    return MessageResponse(message="Match deleted.")


@router.get("/{match_id}/resume/pdf")
def resume_pdf(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    match = match_service.get_match(db, user.organization_id, match_id)
    resume = match.resume_version
    path = storage.resolve(resume.pdf_path) if resume else None
    if path is None:
        raise NotFoundError("Generate the tailored resume first.")
    name = _filename(f"{match.candidate_profile.full_name}-{match.external_job.company}-resume", ".pdf")
    return FileResponse(path, filename=name, media_type="application/pdf")


@router.get("/{match_id}/resume/docx")
def resume_docx(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    match = match_service.get_match(db, user.organization_id, match_id)
    resume = match.resume_version
    path = storage.resolve(resume.docx_path) if resume else None
    if path is None:
        raise NotFoundError("Generate the tailored resume first.")
    name = _filename(f"{match.candidate_profile.full_name}-{match.external_job.company}-resume", ".docx")
    return FileResponse(
        path,
        filename=name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.get("/{match_id}/cover-letter/pdf")
def cover_letter_pdf(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    match = match_service.get_match(db, user.organization_id, match_id)
    resume = match.resume_version
    if resume is None:
        raise NotFoundError("Generate the tailored resume first.")
    data = render_cover_letter_pdf(resume.cover_letter, match.candidate_profile.full_name)
    name = _filename(f"{match.candidate_profile.full_name}-{match.external_job.company}-cover-letter", ".pdf")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/{match_id}/cover-letter/docx")
def cover_letter_docx(
    match_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    match = match_service.get_match(db, user.organization_id, match_id)
    resume = match.resume_version
    if resume is None:
        raise NotFoundError("Generate the tailored resume first.")
    data = render_cover_letter_docx(resume.cover_letter)
    name = _filename(f"{match.candidate_profile.full_name}-{match.external_job.company}-cover-letter", ".docx")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
