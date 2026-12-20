# AutoJob

**Created, written, and maintained by [Anish Kumar](https://github.com/Anish17-Shanu).**

AutoJob is a self-hosted, multi-tenant job-search operations workspace. It imports real job postings from official board APIs, aggregators, RSS/Atom feeds, and any public posting URL, scores fit against a candidate profile, generates ATS-safe tailored resumes and cover letters, and runs the application workflow end to end.

Everything is deterministic. There are **no LLM calls, no external AI services, and no scraping of pages that forbid it**. Matching uses a documented skill taxonomy and weighted scoring; tailoring only reorders and selects text that already exists in the candidate's resume.

---

## Contents

- [Features](#features)
- [Supported job sources](#supported-job-sources)
- [Architecture](#architecture)
- [Quick start with Docker Compose](#quick-start-with-docker-compose)
- [Local development](#local-development)
- [First workflow](#first-workflow)
- [Configuration](#configuration)
- [Production checklist](#production-checklist)
- [Kubernetes](#kubernetes)
- [Tests and quality checks](#tests-and-quality-checks)
- [API overview](#api-overview)
- [Security model](#security-model)
- [Design limits](#design-limits)

---

## Features

**Job intake**
- 13 provider adapters for public board APIs and job aggregators, plus RSS/Atom and any-URL import.
- Manual job entry for portals that block automated fetching (Naukri, LinkedIn, Indeed); paste the posting text and URL and AutoJob treats it like any other job.
- Structured data extraction from JSON-LD (`JobPosting`) or OpenGraph metadata for arbitrary posting URLs.
- SSRF-safe URL fetching, per-source sync intervals, scheduled background sync, deduplication by fingerprint, and manual sync/test-connection previews.
- Encrypted provider credentials at rest (Fernet + HKDF, keyed from `SECRET_KEY` or `ENCRYPTION_KEY`).

**Candidate profiling**
- Multiple candidate profiles per workspace, including skills, experience, target role, preferred locations, and remote preference.
- Resume upload and text extraction for PDF, DOCX, TXT, and Markdown, with a preview endpoint before saving.

**Deterministic matching**
- Weighted scoring: required skills 50, preferred skills 15, title alignment 15, experience 10, location 10.
- Transparent `score_breakdown` with per-component ratios, weights, points, and human-readable detail.
- Filtering by score, approval state, candidate, and free text.

**Tailoring and documents**
- ATS-safe resume tailoring that reorders existing bullets to surface relevant evidence; it never invents experience.
- PDF (reportlab) and DOCX (python-docx) resumes, deterministic cover letters, fit summaries, matched/missing skill lists, and per-match change summaries.
- Resume approval workflow with revoke, re-tailor, and download actions.

**Application pipeline**
- Direct API submission only where a documented public API exists (Greenhouse Job Board API, with a board API key configured).
- Automatic email submission when a posting explicitly publishes an application email and SMTP is configured. The worker sends the tailored resume and cover letter with the candidate's address in `Reply-To`.
- Assisted apply packets (ZIP with resume, cover letter, and instructions) for every other provider, including Naukri, LinkedIn, Indeed, and other logged-in portals.
- DB-backed queue with retries, exponential backoff, stale-job recovery, worker heartbeats, and separate worker/scheduler processes.
- Submission timeline, confirmation codes, manual mark-submitted flow, withdraw with queue cancellation, and target retry.

**Operations**
- Organization isolation on every query; roles `admin`, `recruiter`, and `hiring_manager`.
- JWT access tokens (15 minutes) with rotating refresh cookies, scrypt password hashing, login lockout, and rate limits.
- Audit trail, dashboard metrics, Prometheus `/metrics`, structured JSON logs, request IDs, health/readiness probes, and graceful shutdown.
- Responsive React UI audited at 320/360/390/1440 px: no horizontal overflow, 24 px minimum hit targets, 16 px inputs.

---

## Supported job sources

| Provider | Import | Automatic submission | Notes |
| --- | --- | --- | --- |
| Greenhouse | Yes | Yes | Direct submission needs a board API key; postings with custom required questions fall back to the assisted packet. |
| Lever | Yes | Assisted packet | Public postings API by company slug. |
| Ashby | Yes | Assisted packet | Public job board API by organization slug. |
| Workable | Yes | Assisted packet | Public account subdomain feed. |
| Recruitee | Yes | Assisted packet | Public career site by company subdomain. |
| SmartRecruiters | Yes | Assisted packet | Public postings by company identifier. |
| Remotive | Yes | Assisted packet | Public remote-jobs feed. |
| Adzuna | Yes | Assisted packet | Requires app id/key; supports country selection. |
| USAJOBS | Yes | Assisted packet | Requires API key and a request email in the User-Agent. |
| Arbeitnow | Yes | Assisted packet | Public feed. |
| Jobicy | Yes | Assisted packet | Public remote-jobs feed. |
| Remote OK | Yes | Assisted packet | Public feed; attribution required by the provider. |
| RSS / Atom | Yes | Assisted packet | Any public feed URL. |
| Any posting URL | Yes | Assisted packet | JSON-LD or OpenGraph import with SSRF protection. |
| Manual paste | Yes | Assisted packet or email | Add any posting by pasting its title, company, description, URL, and application email. |

AutoJob never bypasses CAPTCHAs, bot protection, or site terms. Where no documented submission API exists and the posting does not publish an application email, it prepares a complete packet and records the submission you perform.

**Email auto-apply:** when a description explicitly says something like "send your resume to careers@company.com", preparation upgrades the target to email mode. The detection is conservative and only accepts addresses that appear in an application instruction. Configure SMTP once and the worker sends the tailored resume and cover letter automatically after you approve the target. Portals that require a logged-in account (Naukri, LinkedIn, Indeed, Workday, etc.) remain assisted by design.

---

## Architecture

```
Browser (React 19 + Vite)
        |
        |  HTTPS, same origin
        v
nginx (static SPA + /api reverse proxy)
        |
        v
FastAPI API ──────────────► PostgreSQL
        │                       ▲
        │  DB-backed queue      │
        ▼                       │
Worker process ─────────────────┘
Scheduler process ── enqueues due source syncs and maintenance
        │
        └── local/S3-less file storage for resumes and packets
```

- The API, worker, and scheduler are separate processes built from the same image (`app.api`, `app.worker.runner`, `app.scheduler.runner`).
- Queue state lives in the database (`queue_jobs`), so workers can scale independently without an extra broker. Claims use row locking with skip-locked semantics on PostgreSQL.
- Resumes and generated packets are stored under `STORAGE_DIR` and served only through authenticated org-scoped endpoints.
- Migrations are Alembic-managed and run before rollout (`alembic upgrade head`).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for request flows, data model, and failure handling.

---

## Quick start with Docker Compose

Requirements: Docker Engine 24+ with Compose v2.

```bash
git clone <your-repo-url> autojob
cd autojob
cp .env.example .env
# Edit .env and set SECRET_KEY, INTERNAL_API_KEY, POSTGRES_PASSWORD.
docker compose up --build -d
```

Services:

| Service | Purpose | Port |
| --- | --- | --- |
| `web` | nginx serving the SPA and proxying `/api` | `8080` |
| `api` | FastAPI application | `127.0.0.1:8000` |
| `migrate` | one-shot Alembic upgrade before API start | – |
| `worker` | queue worker for sync, matches, and submission | – |
| `scheduler` | enqueues due source syncs and maintenance | – |
| `postgres` | PostgreSQL 16 | internal only |

Open <http://localhost:8080> and choose **Create workspace**. Sign-up can be closed later with `ALLOW_REGISTRATION=false`.

Operational commands:

```bash
docker compose ps
docker compose logs -f api worker scheduler
docker compose exec api alembic current
docker compose exec api python -m app.worker.runner   # only if you disabled the worker service
docker compose down                 # keep data
docker compose down -v              # delete database and files
```

Smoke test against a running stack:

```bash
./scripts/smoke-test.sh http://localhost:8000 you@example.com 'your-password'
```

---

## Local development

Requirements: Python 3.13, Node.js 22+, and (optionally) PostgreSQL 16. SQLite works for local development and tests.

Windows:

```powershell
.\scripts\start-local.ps1
```

Linux / macOS:

```bash
./scripts/start-local.sh
```

Manual setup:

```bash
cp .env.example backend/.env       # edit secrets and DATABASE_URL
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

In separate terminals, from `backend/` with the venv active:

```bash
python -m app.worker.runner
python -m app.scheduler.runner
```

Frontend:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
```

API documentation is available at <http://localhost:8000/docs> unless `ENVIRONMENT=production`.

To create a demo admin instead of registering, set `SEED_DEMO=true` and configure `DEMO_ADMIN_EMAIL` / `DEMO_ADMIN_PASSWORD` before the first API start.

---

## First workflow

1. **Create a workspace** on the sign-in screen (first account becomes the organization admin).
2. **Add a candidate** with target role, skills, years of experience, and a resume (paste text or upload PDF/DOCX/TXT/MD).
3. **Connect a source** (for example Remotive, or a Greenhouse board token) and run **Test connection**, then **Sync now**. For Naukri, LinkedIn, Indeed, or any portal that blocks fetching, use **Paste a job** on the Jobs page.
4. **Review imported jobs**, filter by provider/location/remote, and select the roles to score.
5. **Score selected jobs** against the candidate. Inspect the weighted breakdown.
6. **Approve** a match, then **tailor** it. Preview and download the PDF/DOCX resume and cover letter.
7. **Prepare the application.** Direct-API targets and targets with a published application email can be queued for the worker; assisted targets produce a ZIP packet.
8. **Complete the employer's form**, then **Mark submitted** with an optional confirmation code. The timeline records every step.

---

## Configuration

All settings are environment variables (see [.env.example](.env.example)). The most important:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Set `production` to enable strict validation and disable docs. |
| `SECRET_KEY` | dev value | JWT signing and credential-encryption key material. Required ≥ 32 random chars in production. |
| `INTERNAL_API_KEY` | dev value | Shared key for internal worker endpoints. Required ≥ 24 chars in production. |
| `ENCRYPTION_KEY` | derived | Optional Fernet key; when absent, derived from `SECRET_KEY`. |
| `DATABASE_URL` | `sqlite:///./autojob.db` | Use `postgresql+psycopg2://...` in production. |
| `APP_BASE_URL` | `http://localhost:8080` | Public URL; drives secure-cookie defaults. |
| `CORS_ORIGINS` | localhost origins | Comma-separated allowed origins. No `*` in production. |
| `ALLOWED_HOSTS` | `*` | Comma-separated hostnames for TrustedHostMiddleware. Required in production. |
| `COOKIE_SECURE` | auto | Force `Secure` cookies on/off; auto is true in production or on HTTPS. |
| `ALLOW_REGISTRATION` | `true` | Disable public workspace creation after onboarding. |
| `SEED_DEMO` | `false` | Create a demo admin only when the database has no users. |
| `STORAGE_DIR` | `./data` | Resume and packet storage. Mount a persistent volume. |
| `MAX_UPLOAD_MB` | `10` | Resume upload limit. |
| `SMTP_HOST` | empty | Enables email auto-apply when set together with `SMTP_FROM` or `SMTP_USERNAME`. |
| `SMTP_PORT` | `587` | SMTP port (587 for STARTTLS, 465 for implicit TLS). |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | empty | SMTP login credentials. |
| `SMTP_FROM` | empty | Sender address; defaults to `SMTP_USERNAME`. Use a verified domain identity. |
| `SMTP_STARTTLS` / `SMTP_SSL` | `true` / `false` | Encryption mode; set `SMTP_SSL=true` for port 465 and disable STARTTLS. |
| `ACCESS_TOKEN_MINUTES` | `15` | Access-token lifetime. |
| `REFRESH_TOKEN_DAYS` | `30` | Refresh-cookie lifetime. |
| `WORKER_POLL_SECONDS` | `3` | Queue polling interval. |
| `SCHEDULER_POLL_SECONDS` | `30` | Source-scheduling interval. |
| `QUEUE_MAX_ATTEMPTS` | `5` | Retry limit before a job is dead-lettered. |
| `LOGIN_MAX_FAILURES` | `5` | Failed logins before temporary lockout. |

Generate secrets:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## Production checklist

- [ ] `ENVIRONMENT=production`, `DEBUG=false`.
- [ ] Random `SECRET_KEY` (≥ 32 chars) and `INTERNAL_API_KEY` (≥ 24 chars); unique `POSTGRES_PASSWORD`.
- [ ] PostgreSQL with backups and a connection pool sized for your replica count.
- [ ] TLS terminates at a proxy/ingress; `APP_BASE_URL` and `CORS_ORIGINS` use the public HTTPS origin.
- [ ] `ALLOWED_HOSTS` lists only public hostnames.
- [ ] `ALLOW_REGISTRATION=false` after the first workspace is created.
- [ ] `SEED_DEMO=false`.
- [ ] `STORAGE_DIR` on persistent, backed-up storage.
- [ ] SMTP configured with SPF/DKIM-aligned sender domain if email auto-apply is enabled; otherwise leave `SMTP_HOST` empty.
- [ ] Run `alembic upgrade head` before starting new API/worker versions.
- [ ] Put `/metrics` on an internal scrape path; it is not exposed through the SPA proxy.
- [ ] Set container memory/CPU limits and keep the worker and scheduler at one replica per queue unless you have verified storage semantics.
- [ ] Rotate provider credentials and the internal API key on a schedule.

The API refuses to start in production when secrets or host settings are unsafe (see `Settings.validate_production`).

---

## Kubernetes

Manifests live in [`infra/k8s`](infra/k8s) and are wired through Kustomize.

```bash
# 1. Build and push images, then update the image names/tags in kustomization.yaml
docker build -t ghcr.io/<owner>/autojob-api:2.0.0 ./backend
docker build -t ghcr.io/<owner>/autojob-web:2.0.0 ./frontend
docker push ghcr.io/<owner>/autojob-api:2.0.0
docker push ghcr.io/<owner>/autojob-web:2.0.0

# 2. Create the namespace and the secret (never commit real secrets)
kubectl apply -f infra/k8s/namespace.yaml
kubectl -n autojob create secret generic autojob-secrets \
  --from-literal=SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  --from-literal=INTERNAL_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  --from-literal=POSTGRES_PASSWORD='<strong-db-password>' \
  --from-literal=DATABASE_URL='postgresql+psycopg2://autojob:<strong-db-password>@autojob-postgres:5432/autojob'

# 3. Apply everything, then wait for migrations and rollout
kubectl apply -k infra/k8s
kubectl -n autojob wait --for=condition=complete job/autojob-migrate --timeout=300s
kubectl -n autojob rollout status deploy/autojob-api
kubectl -n autojob rollout status deploy/autojob-worker
kubectl -n autojob rollout status deploy/autojob-scheduler
kubectl -n autojob rollout status deploy/autojob-web
```

Notes:

- Update `APP_BASE_URL`, `CORS_ORIGINS`, `ALLOWED_HOSTS`, and the ingress host before applying `configmap.yaml` / `ingress.yaml`.
- `autojob-data` requires a `ReadWriteMany` storage class for multiple API replicas; otherwise run one API replica with a `ReadWriteOnce` volume.
- The migration Job is immutable. Delete it (`kubectl -n autojob delete job autojob-migrate`) before re-applying after an image change.
- Pods run as non-root with dropped capabilities; API/worker/scheduler use read-only root filesystems.
- The API readiness probe verifies that the schema exists, so pods stay out of service until migrations finish.
- Configure your ingress controller for TLS. The example uses `autojob.example.com` and a `autojob-tls` secret, with cert-manager marked as a comment.

---

## Tests and quality checks

```bash
cd backend
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
ruff check app tests migrations
pytest -q
```

The suite covers authentication, org isolation, matching, tailoring, PDF/DOCX output, queue retries and stale recovery, URL import safety, and the full application lifecycle including the withdraw-cancels-queue regression.

Frontend build:

```bash
cd frontend
npm ci
npm run build
```

CI runs backend lint/tests, the frontend production build, and both container images on every push and pull request. Pushing a `v*` tag publishes images to GHCR.

---

## API overview

Base path: `/api/v1`. Interactive docs: `/docs` (non-production) or `/openapi.json`.

| Area | Endpoints |
| --- | --- |
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`; `GET /auth/me`; `PATCH /auth/profile`; `POST /auth/password` |
| Users | `GET/POST /users`; `PATCH /users/{id}` (admin) |
| Dashboard | `GET /dashboard` |
| Candidates | CRUD under `/candidates`; resume upload/preview/download under `/candidates/{id}/resume` |
| Sources | `GET /sources/providers`; CRUD under `/sources`; `POST /sources/{id}/preview`, `/sync` |
| Jobs | `GET /jobs`, `/jobs/providers`; `POST /jobs/import`; `PATCH /jobs/{id}/status`; `DELETE /jobs/{id}` |
| Matches | `POST /matches/generate`; `GET /matches`; `POST /matches/{id}/tailor`, `/approve`; resume and cover-letter PDF/DOCX downloads |
| Applications | `POST /applications/prepare`, `/queue`; `GET /applications`; packet download; `mark-submitted`, `withdraw`, `retry` |
| Audit | `GET /audit` (admin) |
| Ops | `GET /health`, `/ready`, `/metrics` (not under `/api/v1`) |

Authentication uses `Authorization: Bearer <access_token>`. Refresh tokens are httpOnly cookies scoped to `/api/v1/auth`.

---

## Security model

- **Isolation:** every service query filters by `organization_id` from the authenticated user; cross-tenant access tests are part of the suite.
- **Credentials:** scrypt password hashes; provider secrets encrypted with Fernet using a key derived from `SECRET_KEY` via HKDF; secrets never serialized back to clients.
- **Sessions:** short-lived access tokens, rotating refresh cookies, `SameSite=Lax`, `Secure` in production, path-scoped cookies.
- **Abuse controls:** in-process sliding-window rate limits on login/register/import plus account lockout after repeated failures.
- **Network:** TrustedHost and CORS allowlists, SSRF protection on URL import (scheme, DNS resolution, private ranges), and configurable public-API base URLs.
- **Headers:** CSP, HSTS (HTTPS), nosniff, frame denial, referrer policy, permissions policy at both nginx and the API.
- **Auditability:** login, source, candidate, match, approval, and application events are recorded with actor and metadata.

---

## Design limits

- **No LLM anywhere:** matching and tailoring are deterministic, which means summaries are template-driven and tailoring only rearranges existing resume text.
- **Direct submission is intentionally narrow:** only providers with a documented public submission API are automated, plus postings that explicitly publish an application email. Every other provider uses an assisted packet. Naukri, LinkedIn, and Indeed require account login and prohibit automated access, so they are assisted-only.
- **Email auto-apply uses your SMTP identity:** messages are sent from `SMTP_FROM` with the candidate in `Reply-To`. Use a domain you control with SPF/DKIM, and review the detected address shown on the application card before sending.
- **Email detection is conservative but not infallible:** only explicit "send your resume to..." instructions are accepted. If an address is wrong, use the packet path instead.
- **File storage is local:** the API and worker share `STORAGE_DIR`. Multi-node deployments need a ReadWriteMany volume; S3-compatible storage is not built in.
- **Rate limits and login lockout are in-process:** running many API replicas multiplies the effective limits. Put a shared limiter (Redis/ingress) in front if that matters to you.
- **Aggregator terms apply:** respect each provider's attribution and usage requirements (for example Remote OK).
- **SQLite is for development and tests:** production should use PostgreSQL.

---

Created and maintained by **Anish Kumar** — [github.com/Anish17-Shanu](https://github.com/Anish17-Shanu).
