from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import CandidateProfile, User
from app.schemas.common import MessageResponse, Page
from app.schemas.domain import (
    CandidateProfileCreate,
    CandidateProfileRead,
    CandidateProfileUpdate,
    ResumeUploadResponse,
)
from app.services import candidate_service, storage
from app.services.errors import NotFoundError, ValidationError

router = APIRouter()


async def _read_upload(file: UploadFile) -> bytes:
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ValidationError(f"Resume files must be {settings.max_upload_mb} MB or smaller.")
    return data


@router.get("", response_model=Page[CandidateProfileRead])
def list_candidates(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    query: str | None = Query(default=None, max_length=120),
    include_archived: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Page[CandidateProfileRead]:
    items, total = candidate_service.list_candidates(
        db,
        user.organization_id,
        query=query,
        include_archived=include_archived,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page[CandidateProfileRead](
        items=[CandidateProfileRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )


@router.post("", response_model=CandidateProfileRead, status_code=status.HTTP_201_CREATED)
def create_candidate(
    payload: CandidateProfileCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CandidateProfile:
    return candidate_service.create_candidate(db, user.organization_id, user.id, payload)


@router.post("/resume-preview")
async def preview_resume(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
) -> dict:
    data = await _read_upload(file)
    return candidate_service.preview_resume(file.filename or "resume.pdf", data)


@router.get("/{candidate_id}", response_model=CandidateProfileRead)
def get_candidate(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CandidateProfile:
    return candidate_service.get_candidate(db, user.organization_id, candidate_id)


@router.patch("/{candidate_id}", response_model=CandidateProfileRead)
def update_candidate(
    candidate_id: int,
    payload: CandidateProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CandidateProfile:
    return candidate_service.update_candidate(db, user.organization_id, user.id, candidate_id, payload)


@router.delete("/{candidate_id}", response_model=MessageResponse)
def delete_candidate(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    candidate_service.delete_candidate(db, user.organization_id, user.id, candidate_id)
    return MessageResponse(message="Candidate deleted.")


@router.post("/{candidate_id}/resume", response_model=ResumeUploadResponse)
async def upload_resume(
    candidate_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeUploadResponse:
    data = await _read_upload(file)
    candidate, parsed = candidate_service.upload_resume(
        db,
        user.organization_id,
        user.id,
        candidate_id,
        filename=file.filename or "resume.pdf",
        data=data,
    )
    return ResumeUploadResponse(candidate=CandidateProfileRead.model_validate(candidate), parsed=parsed)


@router.delete("/{candidate_id}/resume", response_model=MessageResponse)
def delete_resume_file(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    candidate_service.delete_resume_file(db, user.organization_id, user.id, candidate_id)
    return MessageResponse(message="Original resume file removed.")


@router.get("/{candidate_id}/resume/file")
def download_resume_file(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    candidate = candidate_service.get_candidate(db, user.organization_id, candidate_id)
    path = storage.resolve(candidate.resume_file_path)
    if path is None:
        raise NotFoundError("No original resume file is stored for this candidate.")
    media_types = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain", ".md": "text/markdown"}
    return FileResponse(path, filename=path.name, media_type=media_types.get(path.suffix.lower(), "application/octet-stream"))
