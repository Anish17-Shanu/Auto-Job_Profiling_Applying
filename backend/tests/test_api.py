import io
import zipfile

import httpx
from sqlalchemy import delete, select

from app.core.config import Settings
from app.models.entities import QueueJob, QueueStatus
from app.providers import apply as apply_module
from app.services import application_service, email_apply
from app.worker.runner import process_one

from .conftest import create_match, seed_job


def test_blank_optional_settings_are_none():
    config = Settings(COOKIE_SECURE="", COOKIE_DOMAIN="  ", ENCRYPTION_KEY="")
    assert config.cookie_secure is None
    assert config.cookie_domain is None
    assert config.encryption_key is None


def test_health_readiness_and_security_headers(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["storage"] is True

    assert client.get("/metrics").status_code == 200
    assert b"autojob_http_requests_total" in client.get("/metrics").content

    headers = response.headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert headers["X-Request-ID"]

    assert client.get("/health", headers={"host": "unknown.example"}).status_code == 200
    assert client.get("/api/v1/auth/me", headers={"host": "unknown.example"}).status_code == 400


def test_register_login_refresh_and_profile(client, admin):
    me = client.get("/api/v1/auth/me", headers=admin["headers"])
    assert me.status_code == 200
    assert me.json()["organization"]["name"] == "Acme Careers"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@acmejobs.com", "password": "StrongPassw0rd!"},
    )
    assert login.status_code == 200
    assert login.json()["access_token"]

    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    profile = client.patch(
        "/api/v1/auth/profile",
        headers=admin["headers"],
        json={"full_name": "Anish Kumar", "organization_name": "Acme Careers", "industry": "Software"},
    )
    assert profile.status_code == 200
    assert profile.json()["full_name"] == "Anish Kumar"


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/v1/dashboard").status_code == 401
    assert client.get("/api/v1/candidates").status_code == 401


def test_tenant_isolation(client, admin, other_admin, candidate):
    response = client.get(f"/api/v1/candidates/{candidate['id']}", headers=other_admin["headers"])
    assert response.status_code == 404

    listing = client.get("/api/v1/candidates", headers=other_admin["headers"])
    assert listing.status_code == 200
    assert listing.json()["total"] == 0


def test_candidate_resume_upload_and_preview(client, admin, candidate):
    resume = (
        b"Anish Kumar\nSenior Backend Engineer\n"
        b"Skills: Python, FastAPI, PostgreSQL, Docker, AWS, Kubernetes\n"
        b"Experience: 6 years building APIs with Python and SQL.\n"
    )
    preview = client.post(
        "/api/v1/candidates/resume-preview",
        headers=admin["headers"],
        files={"file": ("resume.txt", resume, "text/plain")},
    )
    assert preview.status_code == 200, preview.text
    assert "fastapi" in [skill.lower() for skill in preview.json()["skills"]]

    upload = client.post(
        f"/api/v1/candidates/{candidate['id']}/resume",
        headers=admin["headers"],
        files={"file": ("resume.txt", resume, "text/plain")},
    )
    assert upload.status_code == 200, upload.text
    body = upload.json()
    assert body["candidate"]["has_resume_file"] is True
    assert body["parsed"]["years_experience"] >= 6

    download = client.get(f"/api/v1/candidates/{candidate['id']}/resume/file", headers=admin["headers"])
    assert download.status_code == 200
    assert download.content == resume


def test_source_descriptors_and_lifecycle(client, admin):
    providers = client.get("/api/v1/sources/providers", headers=admin["headers"])
    assert providers.status_code == 200
    keys = {item["provider"] for item in providers.json()}
    assert {"greenhouse", "lever", "remotive", "rss"} <= keys

    created = client.post(
        "/api/v1/sources",
        headers=admin["headers"],
        json={
            "provider": "remotive",
            "label": "Remotive feed",
            "config": {"category": "software-dev"},
            "sync_interval_minutes": 360,
        },
    )
    assert created.status_code == 201, created.text
    source = created.json()
    assert source["supports_ingestion"] is True

    patched = client.patch(
        f"/api/v1/sources/{source['id']}",
        headers=admin["headers"],
        json={"label": "Remotive software jobs"},
    )
    assert patched.status_code == 200
    assert patched.json()["label"] == "Remotive software jobs"

    deleted = client.delete(f"/api/v1/sources/{source['id']}", headers=admin["headers"])
    assert deleted.status_code == 200


def test_source_validation_rejects_incomplete_config(client, admin):
    response = client.post(
        "/api/v1/sources",
        headers=admin["headers"],
        json={"provider": "greenhouse", "label": "Broken board", "config": {}},
    )
    assert response.status_code == 422
    assert "board token" in response.json()["detail"].lower()


def test_job_url_import_rejects_private_hosts(client, admin):
    response = client.post(
        "/api/v1/jobs/import",
        headers=admin["headers"],
        json={"url": "http://127.0.0.1/internal"},
    )
    assert response.status_code in {400, 422}
    detail = response.json()["detail"].lower()
    assert "public" in detail or "location" in detail or "internal" in detail


def test_job_search_and_status(client, admin, db):
    job_id = seed_job(db, admin["organization"]["id"], title="Searchable Data Engineer")
    response = client.get("/api/v1/jobs", headers=admin["headers"], params={"query": "Searchable"})
    assert response.status_code == 200
    assert any(item["id"] == job_id for item in response.json()["items"])

    closed = client.patch(f"/api/v1/jobs/{job_id}/status", headers=admin["headers"], json={"status": "closed"})
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"

    bad = client.patch(f"/api/v1/jobs/{job_id}/status", headers=admin["headers"], json={"status": "nope"})
    assert bad.status_code == 422


def test_match_generation_approval_and_document_downloads(client, admin, candidate, db):
    job_id = seed_job(db, admin["organization"]["id"], title="Platform Backend Engineer", external_job_id="m-1")
    match = create_match(client, admin, candidate["id"], job_id)
    assert match["score"] is not None and match["score"] > 50
    assert match["resume_version"]["has_pdf"] is True
    assert match["resume_version"]["has_docx"] is True

    pdf = client.get(f"/api/v1/matches/{match['id']}/resume/pdf", headers=admin["headers"])
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")

    docx = client.get(f"/api/v1/matches/{match['id']}/resume/docx", headers=admin["headers"])
    assert docx.status_code == 200
    assert docx.content.startswith(b"PK")

    cover_pdf = client.get(f"/api/v1/matches/{match['id']}/cover-letter/pdf", headers=admin["headers"])
    assert cover_pdf.status_code == 200
    assert cover_pdf.content.startswith(b"%PDF-")

    approval = client.post(
        f"/api/v1/matches/{match['id']}/approve",
        headers=admin["headers"],
        json={"approved": True},
    )
    assert approval.status_code == 200
    assert approval.json()["approval_status"] == "approved"

    unapproved_list = client.get(
        "/api/v1/matches",
        headers=admin["headers"],
        params={"approval_status": "pending", "candidate_id": candidate["id"]},
    )
    assert unapproved_list.status_code == 200

    listed = client.get(
        "/api/v1/matches",
        headers=admin["headers"],
        params={"approval_status": "approved", "query": "Platform"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1


def test_assisted_application_packet_and_mark_submitted(client, admin, candidate, db):
    job_id = seed_job(
        db,
        admin["organization"]["id"],
        title="Assisted Support Engineer",
        provider="lever",
        apply_url="https://jobs.lever.co/acme/support-engineer",
        external_job_id="lever-42",
    )
    match = create_match(client, admin, candidate["id"], job_id)
    client.post(f"/api/v1/matches/{match['id']}/approve", headers=admin["headers"], json={"approved": True})

    prepared = client.post(
        "/api/v1/applications/prepare",
        headers=admin["headers"],
        json={"match_run_ids": [match["id"]]},
    )
    assert prepared.status_code == 200, prepared.text
    target = prepared.json()[0]
    assert target["apply_mode"] == "assisted"
    assert target["adapter"] == "lever"

    queue_attempt = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert queue_attempt.status_code == 422

    packet = client.get(f"/api/v1/applications/{target['id']}/packet", headers=admin["headers"])
    assert packet.status_code == 200
    with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
        names = set(archive.namelist())
    assert {"resume-tailored.pdf", "resume-tailored.docx", "cover-letter.pdf", "application.json", "READ-ME.txt"} <= names

    submitted = client.post(
        f"/api/v1/applications/{target['id']}/mark-submitted",
        headers=admin["headers"],
        json={"confirmation_code": "MANUAL-778", "note": "Submitted on the Lever page."},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "submitted"
    assert submitted.json()["confirmation_code"] == "MANUAL-778"

    timeline = client.get(f"/api/v1/applications/{target['id']}", headers=admin["headers"]).json()
    statuses = [event["status"] for event in timeline["events"]]
    assert "ready" in statuses and "submitted" in statuses


def test_manual_job_creation_and_deduplication(client, admin):
    payload = {
        "title": "Manual Naukri Backend Engineer",
        "company": "Acme Manual",
        "location": "Bengaluru, India",
        "employment_type": "Full-time",
        "apply_url": "https://www.naukri.com/job-listings-manual",
        "description": "Backend Engineer. Requires Python, FastAPI, SQL and Docker. Send your resume to careers@acme.com.",
        "is_remote": False,
    }
    created = client.post("/api/v1/jobs/manual", headers=admin["headers"], json=payload)
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["deduplicated"] is False
    assert body["provider"] == "manual"
    job = body["job"]
    assert job["source_label"] == "Manual entry"
    assert {"Python", "FastAPI"} <= set(job["required_skills"])

    duplicate = client.post("/api/v1/jobs/manual", headers=admin["headers"], json=payload)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["deduplicated"] is True
    assert duplicate.json()["job"]["id"] == job["id"]


def test_greenhouse_direct_submission_via_worker(client, admin, candidate, db, monkeypatch):
    source = client.post(
        "/api/v1/sources",
        headers=admin["headers"],
        json={
            "provider": "greenhouse",
            "label": "Greenhouse Acme",
            "config": {"board_token": "acme"},
            "credentials": {"api_key": "board-key"},
        },
    )
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]

    job_id = seed_job(
        db,
        admin["organization"]["id"],
        title="Direct Apply Backend Engineer",
        provider="greenhouse",
        apply_url="https://boards.greenhouse.io/acme/jobs/9001",
        external_job_id="9001",
        source_id=source_id,
    )
    match = create_match(client, admin, candidate["id"], job_id)
    client.post(f"/api/v1/matches/{match['id']}/approve", headers=admin["headers"], json={"approved": True})

    prepared = client.post(
        "/api/v1/applications/prepare",
        headers=admin["headers"],
        json={"match_run_ids": [match["id"]]},
    )
    assert prepared.status_code == 200, prepared.text
    target = prepared.json()[0]
    assert target["apply_mode"] == "direct_api"

    db.execute(delete(QueueJob).where(QueueJob.status.in_([QueueStatus.pending, QueueStatus.running])))
    db.commit()

    queued = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()[0]["status"] == "queued"

    calls: list[dict] = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            calls.append({"url": url, **kwargs})
            return httpx.Response(200, json={"id": 42})

    monkeypatch.setattr(apply_module.httpx, "Client", FakeClient)
    monkeypatch.setattr(apply_module.settings, "greenhouse_api_base", "http://ats.local")

    assert process_one("test-worker") is True

    submitted = client.get(f"/api/v1/applications/{target['id']}", headers=admin["headers"])
    assert submitted.status_code == 200
    body = submitted.json()
    assert body["status"] == "submitted"
    assert body["confirmation_code"] == "42"

    assert len(calls) == 1
    assert calls[0]["url"] == "http://ats.local/v1/boards/acme/jobs/9001"
    assert calls[0]["auth"] == ("board-key", "")
    assert "resume" in calls[0]["files"]


def test_email_application_queue_and_worker(client, admin, candidate, db, monkeypatch):
    job_id = seed_job(
        db,
        admin["organization"]["id"],
        title="Email Apply Backend Engineer",
        provider="naukri",
        apply_url="https://www.naukri.com/job-listings-email-apply",
        external_job_id="naukri-1",
        description=(
            "Backend Engineer role. Requires Python, FastAPI, SQL and Docker. "
            "Interested candidates can send their resumes to careers@acme.com."
        ),
    )
    match = create_match(client, admin, candidate["id"], job_id)
    client.post(f"/api/v1/matches/{match['id']}/approve", headers=admin["headers"], json={"approved": True})

    prepared = client.post(
        "/api/v1/applications/prepare",
        headers=admin["headers"],
        json={"match_run_ids": [match["id"]]},
    )
    assert prepared.status_code == 200, prepared.text
    target = prepared.json()[0]
    assert target["apply_mode"] == "email_smtp"
    assert target["adapter"] == "email"
    assert target["apply_email"] == "careers@acme.com"

    monkeypatch.setattr(application_service.settings, "smtp_host", "")
    monkeypatch.setattr(application_service.settings, "smtp_from", "")
    unconfigured = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert unconfigured.status_code == 422
    assert "SMTP" in unconfigured.json()["detail"]

    monkeypatch.setattr(application_service.settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(application_service.settings, "smtp_from", "jobs@autojob.test")

    calls: list[dict] = []

    def fake_send(**kwargs):
        calls.append(kwargs)
        return email_apply.EmailOutcome(True, "<msg-1@autojob.test>", "sent")

    monkeypatch.setattr(application_service, "send_application_email", fake_send)

    db.execute(delete(QueueJob).where(QueueJob.status.in_([QueueStatus.pending, QueueStatus.running])))
    db.commit()

    queued = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()[0]["status"] == "queued"

    assert process_one("test-worker") is True

    body = client.get(f"/api/v1/applications/{target['id']}", headers=admin["headers"]).json()
    assert body["status"] == "submitted"
    assert body["confirmation_code"] == "<msg-1@autojob.test>"
    assert len(calls) == 1
    assert calls[0]["to_email"] == "careers@acme.com"
    assert calls[0]["resume_bytes"].startswith(b"%PDF")
    assert "Email Apply Backend Engineer" in calls[0]["job_title"]


def test_withdraw_queued_direct_application_cancels_submission(client, admin, candidate, db, monkeypatch):
    source = client.post(
        "/api/v1/sources",
        headers=admin["headers"],
        json={
            "provider": "greenhouse",
            "label": "Greenhouse Withdraw",
            "config": {"board_token": "withdraw"},
            "credentials": {"api_key": "board-key-w"},
        },
    )
    assert source.status_code == 201, source.text
    job_id = seed_job(
        db,
        admin["organization"]["id"],
        title="Withdrawable Engineer",
        provider="greenhouse",
        apply_url="https://boards.greenhouse.io/withdraw/jobs/9003",
        external_job_id="9003",
        source_id=source.json()["id"],
    )
    match = create_match(client, admin, candidate["id"], job_id)
    client.post(f"/api/v1/matches/{match['id']}/approve", headers=admin["headers"], json={"approved": True})
    target = client.post(
        "/api/v1/applications/prepare",
        headers=admin["headers"],
        json={"match_run_ids": [match["id"]]},
    ).json()[0]

    db.execute(delete(QueueJob).where(QueueJob.status.in_([QueueStatus.pending, QueueStatus.running])))
    db.commit()

    queued = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert queued.status_code == 200, queued.text

    withdrawn = client.post(f"/api/v1/applications/{target['id']}/withdraw", headers=admin["headers"])
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "withdrawn"

    job = db.scalar(select(QueueJob).where(QueueJob.dedupe_key == f"application:{admin['organization']['id']}:{target['id']}"))
    assert job is not None
    assert job.status == QueueStatus.done
    assert "withdrawn" in (job.last_error or "").lower()

    calls: list[dict] = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            calls.append({"url": url, **kwargs})
            return httpx.Response(200, json={"id": 43})

    monkeypatch.setattr(apply_module.httpx, "Client", FakeClient)
    monkeypatch.setattr(apply_module.settings, "greenhouse_api_base", "http://ats.local")

    assert process_one("test-worker") is False
    assert calls == []

    body = client.get(f"/api/v1/applications/{target['id']}", headers=admin["headers"]).json()
    assert body["status"] == "withdrawn"

    requeue_attempt = client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )
    assert requeue_attempt.status_code == 422


def test_greenhouse_direct_failure_requires_manual_action(monkeypatch, db, admin, candidate, client):
    source = client.post(
        "/api/v1/sources",
        headers=admin["headers"],
        json={
            "provider": "greenhouse",
            "label": "Greenhouse Globex",
            "config": {"board_token": "globex"},
            "credentials": {"api_key": "board-key-2"},
        },
    )
    assert source.status_code == 201, source.text
    job_id = seed_job(
        db,
        admin["organization"]["id"],
        title="Custom Questions Engineer",
        provider="greenhouse",
        apply_url="https://boards.greenhouse.io/globex/jobs/9002",
        external_job_id="9002",
        source_id=source.json()["id"],
    )
    match = create_match(client, admin, candidate["id"], job_id)
    client.post(f"/api/v1/matches/{match['id']}/approve", headers=admin["headers"], json={"approved": True})
    target = client.post(
        "/api/v1/applications/prepare",
        headers=admin["headers"],
        json={"match_run_ids": [match["id"]]},
    ).json()[0]

    db.execute(delete(QueueJob).where(QueueJob.status.in_([QueueStatus.pending, QueueStatus.running])))
    db.commit()

    client.post(
        "/api/v1/applications/queue",
        headers=admin["headers"],
        json={"application_target_ids": [target["id"]]},
    )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            return httpx.Response(400, json={"error": "custom questions required"})

    monkeypatch.setattr(apply_module.httpx, "Client", FakeClient)

    assert process_one("test-worker") is True

    body = client.get(f"/api/v1/applications/{target['id']}", headers=admin["headers"]).json()
    assert body["status"] == "needs_manual_action"
    assert "custom questions" in body["error_message"].lower()


def test_dashboard_and_audit(client, admin, candidate):
    dashboard = client.get("/api/v1/dashboard", headers=admin["headers"])
    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["candidates"] >= 1
    assert "queue" in body and "worker_heartbeats" in body

    audit = client.get("/api/v1/audit", headers=admin["headers"])
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert "matches.generated" in actions


def test_admin_user_management(client, admin):
    created = client.post(
        "/api/v1/users",
        headers=admin["headers"],
        json={
            "full_name": "Recruiter One",
            "email": "recruiter@acmejobs.com",
            "password": "RecruiterPass1!",
            "role": "recruiter",
        },
    )
    assert created.status_code == 201, created.text

    listing = client.get("/api/v1/users", headers=admin["headers"])
    assert listing.status_code == 200
    assert any(item["email"] == "recruiter@acmejobs.com" for item in listing.json())

    deactivate = client.patch(
        f"/api/v1/users/{created.json()['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["is_active"] is False
