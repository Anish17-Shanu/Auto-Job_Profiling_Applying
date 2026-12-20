from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.rate_limit import import_limit
from app.models.entities import ExternalJob, MatchRun, User
from app.schemas.common import MessageResponse
from app.schemas.domain import (
    ExternalJobRead,
    ExternalJobSummary,
    ImportUrlRequest,
    ImportUrlResponse,
    JobSearchResponse,
    JobStatusUpdate,
    ManualJobCreate,
)
from app.services import ingestion_service, job_service

router = APIRouter()


def _summary(job: ExternalJob, match: MatchRun | None) -> ExternalJobSummary:
    item = ExternalJobSummary.model_validate(job)
    if match is not None:
        item.score = match.score
        item.score_breakdown = match.score_breakdown
    return item


@router.get("", response_model=JobSearchResponse)
def search_jobs(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    query: str | None = Query(default=None, max_length=160),
    provider: str | None = Query(default=None, max_length=50),
    source_id: int | None = None,
    remote_only: bool = False,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(active|closed)$"),
    sort: str = Query(default="recent", pattern="^(recent|score|title|company)$"),
    candidate_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> JobSearchResponse:
    rows, total = job_service.search_jobs(
        db,
        user.organization_id,
        query=query,
        provider=provider,
        source_id=source_id,
        remote_only=remote_only,
        status=status_filter,
        candidate_id=candidate_id,
        sort=sort,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return JobSearchResponse(
        items=[_summary(job, match) for job, match in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )


@router.get("/providers")
def providers_in_use(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return job_service.providers_in_use(db, user.organization_id)


@router.post("/import", response_model=ImportUrlResponse, dependencies=[Depends(import_limit)])
def import_url(
    payload: ImportUrlRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ImportUrlResponse:
    job, deduplicated = ingestion_service.import_url(db, user.organization_id, user.id, payload.url, payload.label)
    return ImportUrlResponse(
        job=ExternalJobRead.model_validate(job),
        deduplicated=deduplicated,
        provider=job.provider,
    )


@router.post("/manual", response_model=ImportUrlResponse, dependencies=[Depends(import_limit)])
def create_manual_job(
    payload: ManualJobCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ImportUrlResponse:
    job, deduplicated = ingestion_service.create_manual_job(
        db,
        user.organization_id,
        user.id,
        title=payload.title,
        company=payload.company,
        location=payload.location,
        employment_type=payload.employment_type,
        description=payload.description,
        apply_url=payload.apply_url,
        is_remote=payload.is_remote,
    )
    return ImportUrlResponse(
        job=ExternalJobRead.model_validate(job),
        deduplicated=deduplicated,
        provider=job.provider,
    )


@router.get("/{job_id}", response_model=ExternalJobRead)
def get_job(
    job_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExternalJobRead:
    job = job_service.get_job(db, user.organization_id, job_id)
    return ExternalJobRead.model_validate(job)


@router.patch("/{job_id}/status", response_model=ExternalJobRead)
def update_job_status(
    job_id: int,
    payload: JobStatusUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExternalJobRead:
    job = job_service.mark_job_status(db, user.organization_id, job_id, payload.status)
    return ExternalJobRead.model_validate(job)


@router.delete("/{job_id}", response_model=MessageResponse, status_code=status.HTTP_200_OK)
def delete_job(
    job_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    job_service.delete_job(db, user.organization_id, job_id)
    return MessageResponse(message="Job deleted.")
