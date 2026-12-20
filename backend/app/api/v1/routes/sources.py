from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import JobType, User
from app.providers.base import ProviderError
from app.schemas.common import MessageResponse, PortalProviderDescriptor
from app.schemas.domain import JobSourceCreate, JobSourceRead, JobSourceUpdate
from app.services import queue_service, source_service
from app.services.errors import ValidationError

router = APIRouter()


@router.get("/providers", response_model=list[PortalProviderDescriptor])
def providers(user: User = Depends(get_current_user)) -> list[PortalProviderDescriptor]:
    return [PortalProviderDescriptor(**item) for item in source_service.descriptors()]


@router.get("", response_model=list[JobSourceRead])
def list_sources(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[JobSourceRead]:
    return [JobSourceRead.model_validate(item) for item in source_service.list_sources(db, user.organization_id)]


@router.post("", response_model=JobSourceRead, status_code=status.HTTP_201_CREATED)
def create_source(
    payload: JobSourceCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobSourceRead:
    source = source_service.create_source(db, user.organization_id, user.id, payload)
    return JobSourceRead.model_validate(source)


@router.patch("/{source_id}", response_model=JobSourceRead)
def update_source(
    source_id: int,
    payload: JobSourceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobSourceRead:
    source = source_service.update_source(db, user.organization_id, user.id, source_id, payload)
    return JobSourceRead.model_validate(source)


@router.delete("/{source_id}", response_model=MessageResponse)
def delete_source(
    source_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    source_service.delete_source(db, user.organization_id, user.id, source_id)
    return MessageResponse(message="Source deleted. Imported jobs were kept.")


@router.post("/{source_id}/preview")
def preview_source(
    source_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return source_service.preview_source(db, user.organization_id, source_id)
    except ProviderError as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/{source_id}/sync")
def sync_source(
    source_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    source = source_service.get_source(db, user.organization_id, source_id)
    if not source.is_active:
        raise ValidationError("Activate this source before syncing.")
    job = queue_service.enqueue(
        db,
        job_type=JobType.source_sync,
        payload={"source_id": source.id, "organization_id": source.organization_id},
        dedupe_key=f"source-sync:{source.id}",
        revive=True,
    )
    source.last_sync_status = "queued"
    db.commit()
    return {"queued": True, "queue_job_id": job.id, "status": job.status.value}
