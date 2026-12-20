import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.metrics import APPLICATION_SUBMIT_COUNT, PROVIDER_SYNC_COUNT
from app.models.entities import ApplicationTarget, ApplyMode, JobSource, JobType, QueueJob
from app.services import application_service, auth_service, queue_service
from app.services.application_service import RetryableSubmissionError
from app.services.ingestion_service import sync_source

logger = logging.getLogger("autojob.worker")


def handle(db: Session, job: QueueJob) -> dict[str, Any]:
    payload = job.payload or {}
    if job.job_type == JobType.source_sync:
        source_id = int(payload.get("source_id", 0))
        source = db.get(JobSource, source_id)
        if source is None:
            return {"skipped": "source-not-found"}
        try:
            result = sync_source(db, source)
        except Exception:
            PROVIDER_SYNC_COUNT.labels(provider=source.provider, status="failed").inc()
            raise
        PROVIDER_SYNC_COUNT.labels(provider=source.provider, status="success").inc()
        return result

    if job.job_type == JobType.application_submit:
        target_id = int(payload.get("target_id", 0))
        target = db.get(ApplicationTarget, target_id)
        adapter = "email" if target is not None and target.apply_mode == ApplyMode.email_smtp else "greenhouse"
        try:
            if adapter == "email":
                application_service.submit_target_email(db, target_id)
            else:
                application_service.submit_target_direct(db, target_id)
        except RetryableSubmissionError:
            APPLICATION_SUBMIT_COUNT.labels(adapter=adapter, status="retry").inc()
            raise
        except Exception:
            APPLICATION_SUBMIT_COUNT.labels(adapter=adapter, status="failed").inc()
            raise
        APPLICATION_SUBMIT_COUNT.labels(adapter=adapter, status="submitted").inc()
        return {"target_id": target_id, "adapter": adapter}

    if job.job_type == JobType.maintenance:
        recovered = queue_service.recover_stale(db)
        removed = auth_service.cleanup_expired_tokens(db)
        return {"stale_jobs_recovered": recovered, "expired_tokens_removed": removed}

    raise ValueError(f"Unsupported job type: {job.job_type}")
