import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="autojob-tests-"))
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
        "STORAGE_DIR": str(_TMP / "storage"),
        "COOKIE_SECURE": "false",
        "ALLOWED_HOSTS": "testserver,localhost",
        "CORS_ORIGINS": "http://localhost:5173",
        "SEED_DEMO": "false",
        "METRICS_ENABLED": "true",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

PASSWORD = "StrongPassw0rd!"


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client(_database):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _register(client: TestClient, organization: str, email: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": organization,
            "full_name": "Test Admin",
            "email": email,
            "password": PASSWORD,
            "industry": "Technology",
        },
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    body = me.json()
    return {"token": token, "headers": headers, "organization": body["organization"], "user": body}


@pytest.fixture(scope="session")
def admin(client) -> dict:
    return _register(client, "Acme Careers", "admin@acmejobs.com")


@pytest.fixture(scope="session")
def other_admin(client) -> dict:
    return _register(client, "Globex Talent", "admin@globexjobs.com")


@pytest.fixture(scope="session")
def candidate(client, admin) -> dict:
    response = client.post(
        "/api/v1/candidates",
        headers=admin["headers"],
        json={
            "full_name": "Anish Kumar",
            "email": "anish@example.com",
            "phone": "+1 555 0100",
            "location": "Bengaluru, India",
            "headline": "Backend Engineer",
            "years_experience": 4,
            "target_role": "Backend Engineer",
            "remote_preference": "any",
            "preferred_locations": ["Bengaluru", "Remote"],
            "skills": ["Python", "FastAPI", "SQL", "Docker", "AWS"],
            "summary": "Backend engineer with four years building Python APIs, SQL data pipelines, and Docker deployments.",
            "resume_text": (
                "Anish Kumar\n"
                "Backend Engineer\n"
                "Experience\n"
                "- Built Python and FastAPI services backed by PostgreSQL and Redis.\n"
                "- Automated Docker deployments and CI pipelines.\n"
                "Skills: Python, FastAPI, SQL, Docker, AWS, Git\n"
            ),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def seed_job(
    db,
    organization_id: int,
    *,
    title: str,
    company: str = "Acme",
    provider: str = "lever",
    apply_url: str = "https://jobs.lever.co/acme/123",
    external_job_id: str = "123",
    source_id: int | None = None,
    description: str | None = None,
    required_skills: list[str] | None = None,
) -> int:
    from app.models.entities import ExternalJob
    from app.providers.base import fingerprint, make_job

    normalized = make_job(
        provider=provider,
        source_label=provider.title(),
        external_job_id=external_job_id,
        title=title,
        company=company,
        location="Remote",
        employment_type="Full-time",
        description=description
        or f"{title} role. Requires Python, FastAPI, SQL and Docker. Four years of backend experience preferred.",
        apply_url=apply_url,
        is_remote=True,
    )
    job = ExternalJob(
        organization_id=organization_id,
        source_id=source_id,
        provider=provider,
        source_label=provider.title(),
        external_job_id=normalized.external_job_id,
        fingerprint=fingerprint(normalized.company, normalized.title, normalized.location, normalized.employment_type),
        title=normalized.title,
        company=normalized.company,
        location=normalized.location,
        employment_type=normalized.employment_type,
        description=normalized.description,
        apply_url=normalized.apply_url,
        is_remote=True,
        required_skills=required_skills if required_skills is not None else ["Python", "FastAPI", "SQL"],
        preferred_skills=["Docker"],
        raw_payload={"seeded": True},
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job.id


def create_match(client: TestClient, admin: dict, candidate_id: int, job_id: int) -> dict:
    response = client.post(
        "/api/v1/matches/generate",
        headers=admin["headers"],
        json={"candidate_profile_id": candidate_id, "external_job_ids": [job_id], "tailor_limit": 1},
    )
    assert response.status_code == 200, response.text
    matches = [item for item in response.json() if item["external_job_id"] == job_id]
    assert matches, response.text
    return matches[0]
