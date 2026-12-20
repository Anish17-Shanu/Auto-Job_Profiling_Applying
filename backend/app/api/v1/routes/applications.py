from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import ApplicationTarget, User
from app.schemas.common import MessageResponse, Page
from app.schemas.domain import (
    ApplicationMarkSubmittedRequest,
    ApplicationQueueRequest,
    ApplicationSubmitRequest,
    ApplicationTargetRead,
)
from app.services import application_service

router = APIRouter()


@router.post("/prepare", response_model=list[ApplicationTargetRead])
def prepare_applications(
    payload: ApplicationQueueRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApplicationTargetRead]:
    targets = application_service.prepare_targets(db, user.organization_id, user.id, payload.match_run_ids)
    return [ApplicationTargetRead.model_validate(target) for target in targets]


@router.post("/queue", response_model=list[ApplicationTargetRead])
def queue_applications(
    payload: ApplicationSubmitRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApplicationTargetRead]:
    targets = application_service.queue_targets(db, user.organization_id, user.id, payload.application_target_ids)
    return [ApplicationTargetRead.model_validate(target) for target in targets]


@router.get("", response_model=Page[ApplicationTargetRead])
def list_applications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    candidate_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Page[ApplicationTargetRead]:
    targets, total = application_service.list_targets(
        db,
        user.organization_id,
        status=status_filter,
        candidate_id=candidate_id,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page[ApplicationTargetRead](
        items=[ApplicationTargetRead.model_validate(target) for target in targets],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )


@router.get("/{target_id}", response_model=ApplicationTargetRead)
def get_application(
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationTargetRead:
    target: ApplicationTarget = application_service.get_target(db, user.organization_id, target_id)
    return ApplicationTargetRead.model_validate(target)


@router.post("/{target_id}/mark-submitted", response_model=ApplicationTargetRead)
def mark_submitted(
    target_id: int,
    payload: ApplicationMarkSubmittedRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationTargetRead:
    target = application_service.mark_submitted(
        db,
        user.organization_id,
        user.id,
        target_id,
        payload.confirmation_code,
        payload.note,
    )
    return ApplicationTargetRead.model_validate(target)


@router.post("/{target_id}/withdraw", response_model=ApplicationTargetRead)
def withdraw(
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationTargetRead:
    target = application_service.withdraw(db, user.organization_id, user.id, target_id)
    return ApplicationTargetRead.model_validate(target)


@router.post("/{target_id}/retry", response_model=ApplicationTargetRead)
def retry(
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationTargetRead:
    targets = application_service.queue_targets(db, user.organization_id, user.id, [target_id])
    return ApplicationTargetRead.model_validate(targets[0])


@router.get("/{target_id}/packet")
def download_packet(
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    filename, data = application_service.packet_zip(db, user.organization_id, target_id)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/{target_id}", response_model=MessageResponse)
def withdraw_delete(
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    application_service.withdraw(db, user.organization_id, user.id, target_id)
    return MessageResponse(message="Application withdrawn.")
