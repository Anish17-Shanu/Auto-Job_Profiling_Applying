import logging
import os
import signal
import socket
import time

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import configure_logging
from app.models.entities import QueueJob
from app.providers.base import ProviderAuthError, ProviderConfigError
from app.services import queue_service
from app.services.errors import AppError
from app.worker.handlers import handle

logger = logging.getLogger("autojob.worker")
_stopping = False


def _request_stop(_signum, _frame) -> None:
    global _stopping
    _stopping = True


def worker_name() -> str:
    return (settings.worker_id or f"{socket.gethostname()}-{os.getpid()}")[:100]


def process_one(name: str) -> bool:
    claim_db = SessionLocal()
    try:
        job = queue_service.claim_next(claim_db, name)
        if job is None:
            return False
        job_id, job_type, payload = job.id, job.job_type, dict(job.payload or {})
    finally:
        claim_db.close()

    detached = QueueJob(id=job_id, job_type=job_type, payload=payload)
    db = SessionLocal()
    try:
        result = handle(db, detached)
    except Exception as exc:  # noqa: BLE001 - worker must survive any handler error
        db.rollback()
        retryable = not isinstance(exc, (ValueError, TypeError, ProviderConfigError, ProviderAuthError, AppError))
        outcome = queue_service.mark_failed(db, job_id, f"{type(exc).__name__}: {exc}", retryable=retryable)
        logger.warning(
            "queue.job.failed",
            extra={"event": "queue_job_failed", "job_id": job_id, "status": outcome},
            exc_info=True,
        )
    else:
        queue_service.mark_done(db, job_id, result)
        logger.info("queue.job.done", extra={"event": "queue_job_done", "job_id": job_id})
    finally:
        db.close()
    return True


def main() -> None:
    configure_logging("DEBUG" if settings.debug else "INFO")
    name = worker_name()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _request_stop)
        except (ValueError, OSError):
            pass
    with SessionLocal() as db:
        recovered = queue_service.recover_stale(db)
        queue_service.heartbeat(db, name, "worker", {"event": "startup", "recovered": recovered})
    logger.info(
        "worker.started",
        extra={"event": "worker_started", "status": "started", "path": name},
    )
    last_heartbeat = 0.0
    last_recovery = time.monotonic()
    while not _stopping:
        did_work = process_one(name)
        now = time.monotonic()
        if now - last_heartbeat >= 30:
            with SessionLocal() as db:
                queue_service.heartbeat(db, name, "worker", {"poll_seconds": settings.worker_poll_seconds})
            last_heartbeat = now
        if now - last_recovery >= 120:
            with SessionLocal() as db:
                queue_service.recover_stale(db)
            last_recovery = now
        if not did_work:
            time.sleep(max(settings.worker_poll_seconds, 1))
    logger.info("worker.stopped", extra={"event": "worker_stopped", "status": "stopped", "path": name})


if __name__ == "__main__":
    main()
