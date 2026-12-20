from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.crypto import get_cipher
from app.core.database import as_utc, utcnow
from app.models.entities import JobSource, JobType, QueueJob, QueueStatus
from app.providers.base import make_job
from app.scheduler.runner import enqueue_due_sources
from app.services import queue_service, storage
from app.services.ingestion_service import sync_source


def test_queue_deduplicates_and_revives(db):
    first = queue_service.enqueue(
        db, job_type=JobType.maintenance, payload={"n": 1}, dedupe_key="test:dedupe"
    )
    second = queue_service.enqueue(
        db, job_type=JobType.maintenance, payload={"n": 2}, dedupe_key="test:dedupe"
    )
    assert first.id == second.id
    assert second.payload == {"n": 1}

    claimed = queue_service.claim_next(db, "test-worker")
    assert claimed is not None
    assert claimed.status == QueueStatus.running
    assert claimed.attempts == 1

    outcome = queue_service.mark_failed(db, claimed.id, "boom", retryable=True)
    assert outcome == "retry"
    db.refresh(claimed)
    assert claimed.status == QueueStatus.pending
    assert as_utc(claimed.run_after) > utcnow() - timedelta(seconds=1)

    queue_service.mark_done(db, claimed.id, {"ok": True})
    revived = queue_service.enqueue(
        db,
        job_type=JobType.maintenance,
        payload={"n": 3},
        dedupe_key="test:dedupe",
        revive=True,
    )
    assert revived.id == first.id
    assert revived.status == QueueStatus.pending
    assert revived.payload == {"n": 3}

    queue_service.mark_done(db, revived.id, {"ok": True})
    db.refresh(revived)
    assert revived.status == QueueStatus.done


def test_queue_retries_then_dies(db):
    queue_service.enqueue(
        db, job_type=JobType.maintenance, payload={}, dedupe_key="test:dead", max_attempts=2
    )
    claimed = queue_service.claim_next(db, "test-worker")
    assert claimed is not None
    assert queue_service.mark_failed(db, claimed.id, "permanent", retryable=False) == "dead"

    job2 = queue_service.enqueue(
        db, job_type=JobType.maintenance, payload={}, dedupe_key="test:dead2", max_attempts=1
    )
    claimed2 = queue_service.claim_next(db, "test-worker")
    assert claimed2 is not None and claimed2.id == job2.id
    assert queue_service.mark_failed(db, claimed2.id, "retry once", retryable=True) == "dead"


def test_recover_stale_running_jobs(db):
    job = queue_service.enqueue(db, job_type=JobType.maintenance, payload={}, dedupe_key="test:stale")
    claimed = queue_service.claim_next(db, "test-worker")
    assert claimed is not None
    claimed.locked_at = utcnow() - timedelta(minutes=120)
    db.commit()

    recovered = queue_service.recover_stale(db)
    assert recovered >= 1
    db.refresh(job)
    assert job.status == QueueStatus.pending
    assert job.locked_by is None


def test_scheduler_enqueues_due_sources(db, admin):
    source = JobSource(
        organization_id=admin["organization"]["id"],
        provider="remotive",
        label="Due source",
        config={},
        supports_ingestion=True,
        sync_interval_minutes=60,
        next_sync_at=utcnow() - timedelta(minutes=5),
    )
    db.add(source)
    db.commit()

    enqueued = enqueue_due_sources()
    assert enqueued >= 1

    queued = db.scalar(select(QueueJob).where(QueueJob.dedupe_key == f"source-sync:{source.id}"))
    assert queued is not None
    assert queued.job_type == JobType.source_sync

    db.refresh(source)
    assert as_utc(source.next_sync_at) > utcnow()


def test_sync_source_imports_and_updates_jobs(db, admin, monkeypatch):
    source = JobSource(
        organization_id=admin["organization"]["id"],
        provider="remotive",
        label="Fake feed",
        config={},
        supports_ingestion=True,
    )
    db.add(source)
    db.commit()

    payloads = [
        make_job(
            provider="remotive",
            source_label="Fake feed",
            external_job_id="fake-1",
            title="Rust Systems Engineer",
            company="Ferris Labs",
            location="Remote",
            employment_type="Full-time",
            description="Requirements\n- Rust and Linux\n- Docker",
            apply_url="https://example.com/jobs/fake-1",
            is_remote=True,
        ),
        make_job(
            provider="remotive",
            source_label="Fake feed",
            external_job_id="fake-2",
            title="Data Analyst",
            company="Numbers Inc",
            location="Berlin",
            employment_type="Full-time",
            description="Requirements\n- SQL and Python\n- Power BI",
            apply_url="https://example.com/jobs/fake-2",
        ),
    ]

    class FakeProvider:
        def fetch(self, config, credentials, *, limit=50):
            return payloads

    monkeypatch.setattr("app.services.ingestion_service.get_provider", lambda key: FakeProvider())

    result = sync_source(db, source)
    assert result["fetched"] == 2
    assert result["created"] == 2

    result_second = sync_source(db, source)
    assert result_second["created"] == 0
    assert result_second["updated"] == 2

    db.refresh(source)
    assert source.last_sync_status == "success"
    assert source.last_synced_at is not None


def test_storage_blocks_path_traversal(tmp_path, monkeypatch):
    from app.core import config

    monkeypatch.setattr(config.settings, "storage_dir", str(tmp_path))
    relative = storage.store_bytes(1, "resumes", "../../evil.txt", b"data")
    resolved = storage.resolve(relative)
    assert resolved is not None
    assert resolved.is_file()
    assert tmp_path in resolved.parents

    assert storage.resolve("../../etc/passwd") is None


def test_credential_cipher_round_trip():
    cipher = get_cipher()
    token = cipher.encrypt_json('{"api_key": "secret"}')
    assert "secret" not in token
    assert cipher.decrypt_json(token) == '{"api_key": "secret"}'


def test_production_settings_reject_default_secrets():
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production")

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 40,
            INTERNAL_API_KEY="y" * 30,
            CORS_ORIGINS="http://localhost:8080",
            ALLOWED_HOSTS="*",
        )

    valid = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 40,
        INTERNAL_API_KEY="y" * 30,
        CORS_ORIGINS="https://jobs.example.com",
        ALLOWED_HOSTS="jobs.example.com",
        COOKIE_SECURE=None,
    )
    assert valid.is_production is True
    assert valid.secure_cookie is True


def test_login_lockout_after_repeated_failures(client):
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Lockout Labs",
            "full_name": "Lockout Admin",
            "email": "lockout@example.com",
            "password": "LockoutPass1!",
            "industry": "Security",
        },
    )
    assert registered.status_code == 201, registered.text

    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "lockout@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "lockout@example.com", "password": "LockoutPass1!"},
    )
    assert blocked.status_code == 401
    assert "locked" in blocked.json()["detail"].lower()
