import logging
import signal
import socket
import time
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal, utcnow
from app.core.logging import configure_logging
from app.models.entities import JobSource, JobType
from app.services import queue_service

logger = logging.getLogger("autojob.scheduler")
_stopping = False


def _request_stop(_signum, _frame) -> None:
    global _stopping
    _stopping = True


def scheduler_name() -> str:
    return f"scheduler-{settings.worker_id or socket.gethostname()}"[:100]


def enqueue_due_sources() -> int:
    now = utcnow()
    with SessionLocal() as db:
        sources = list(
            db.scalars(
                select(JobSource)
                .where(
                    JobSource.is_active.is_(True),
                    JobSource.supports_ingestion.is_(True),
                    JobSource.next_sync_at.is_not(None),
                    JobSource.next_sync_at <= now,
                )
                .order_by(JobSource.next_sync_at.asc())
                .limit(25)
            ).all()
        )
        for source in sources:
            queue_service.enqueue(
                db,
                job_type=JobType.source_sync,
                payload={"source_id": source.id, "organization_id": source.organization_id},
                dedupe_key=f"source-sync:{source.id}",
                revive=True,
            )
            source.next_sync_at = now + timedelta(minutes=max(source.sync_interval_minutes, 15))
        if sources:
            db.commit()
        return len(sources)


def enqueue_maintenance() -> None:
    bucket = int(utcnow().timestamp() // 900)
    with SessionLocal() as db:
        queue_service.enqueue(
            db,
            job_type=JobType.maintenance,
            payload={},
            dedupe_key=f"maintenance:{bucket}",
        )


def main() -> None:
    configure_logging("DEBUG" if settings.debug else "INFO")
    name = scheduler_name()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _request_stop)
        except (ValueError, OSError):
            pass
    logger.info("scheduler.started", extra={"event": "scheduler_started", "path": name})
    while not _stopping:
        try:
            enqueued = enqueue_due_sources()
            enqueue_maintenance()
            with SessionLocal() as db:
                queue_service.heartbeat(db, name, "scheduler", {"due_sources": enqueued})
            if enqueued:
                logger.info(
                    "scheduler.enqueued_sources",
                    extra={"event": "scheduler_enqueued", "status": "ok", "job_id": enqueued},
                )
        except Exception:  # noqa: BLE001 - scheduler must keep polling
            logger.exception("scheduler.tick_failed", extra={"event": "scheduler_tick_failed"})
        time.sleep(max(settings.scheduler_poll_seconds, 5))
    logger.info("scheduler.stopped", extra={"event": "scheduler_stopped", "path": name})


if __name__ == "__main__":
    main()
