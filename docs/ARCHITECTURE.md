# Architecture

## Runtime topology

| Process | Module | Responsibility |
| --- | --- | --- |
| API | `backend/app/main.py` | HTTP API, auth, static document downloads, dashboard, metrics |
| Worker | `backend/app/worker/runner.py` | Claims and executes queued jobs (source sync, match generation, direct submission) |
| Scheduler | `backend/app/scheduler/runner.py` | Enqueues due source syncs and periodic maintenance |
| Web | `frontend/` → nginx | Serves the React SPA and proxies `/api` to the API |

PostgreSQL is the system of record. Uploaded resumes and generated packets live in `STORAGE_DIR`, which the API and worker share. SQLite is supported for local development and tests.

```
client ── HTTPS ──► nginx ── /api/* ──► FastAPI ──► PostgreSQL
                      │                     │
                      └── SPA assets        └── STORAGE_DIR (resumes, packets)
                                            ▲
worker ◄── queue_jobs (DB-backed queue) ────┘
scheduler ── enqueue ──► queue_jobs
```

The API, worker, and scheduler are the same container image with different commands.

## Backend layering

```
backend/app/
├── api/            FastAPI routers, dependencies, auth guards
├── core/           settings, database, security, crypto, logging, metrics, rate limits
├── engine/         deterministic matching, skill taxonomy, tailoring, PDF/DOCX rendering
├── models/         SQLAlchemy 2.0 typed entities
├── providers/      provider adapters, HTTP fetch, apply adapters, URL import safety
├── scheduler/      due-source scheduling loop
├── schemas/        Pydantic request/response models
├── services/       domain logic: auth, candidates, jobs, matches, applications, queue, audit, storage
└── worker/         queue runner and job handlers
```

Routers perform authentication/authorization and validation, then delegate to services. Services own transactions and enforce organization isolation. Provider adapters normalize external payloads into `NormalizedJob`; the engine never performs network I/O.

## Request flow: import and score

1. `POST /api/v1/sources` stores a provider configuration. Credentials are encrypted before persistence.
2. `POST /api/v1/sources/{id}/sync` enqueues a `source_sync` job with a dedupe key. The scheduler also enqueues due active sources.
3. The worker claims the job, calls the provider adapter, normalizes postings, and upserts by fingerprint `(company, title, location, employment type)` per organization.
4. `POST /api/v1/matches/generate` loads the candidate profile and selected jobs, extracts required/preferred skills with the taxonomy, and computes weighted scores:
   - required skills 50,
   - preferred skills 15,
   - title alignment 15,
   - experience 10,
   - location 10.
5. Each component records `ratio_pct`, `weight`, `points`, and a human-readable detail. The result is stored as a match run with a score breakdown.

## Tailoring and documents

Tailoring is constrained to the candidate's existing text:

1. Split the base resume into bullet-like lines.
2. Score each line against the matched/missing skill sets and the job title.
3. Reorder and select lines, keeping original wording.
4. Produce a fit summary, matched/missing lists, and a deterministic cover letter.
5. Render PDF with reportlab and DOCX with python-docx.

No model generates new claims. Approval is an explicit user action and is recorded in the audit trail.

## Application lifecycle

```
prepared ──► queued ──► submitting ──► submitted
    │            │            │
    │            └──► failed ─┘ (retry)
    └──► withdrawn (assisted or not-yet-submitted)
```

- **Direct API:** only when the provider exposes a documented submission API (Greenhouse) and credentials are configured. The target is queued; the worker performs the HTTP submission, records the confirmation code or error, and retries transient failures with backoff.
- **Email SMTP:** when the posting explicitly publishes an application email, the target is prepared in `email_smtp` mode. The worker sends the tailored resume and cover letter through SMTP from `SMTP_FROM`, with the candidate in `Reply-To`. Authentication and recipient failures become manual actions; transport failures retry.
- **Assisted:** the API generates a ZIP packet containing the tailored resume, cover letter, and instructions. The user completes the employer's form and marks the target submitted with an optional confirmation code. This is the path for Naukri, LinkedIn, Indeed, and other logged-in portals.

Jobs from portals that block automated fetching can be added manually (`POST /api/v1/jobs/manual`); they are stored with provider `manual` and go through the same matching and application pipeline.
- **Withdraw:** sets `withdrawn`, cancels any pending queue job through `queue_service.cancel`, and the worker re-checks status before submitting so a withdrawn target cannot be sent. A submitted application cannot be withdrawn through AutoJob.

## Queue semantics

- Jobs are rows in `queue_jobs` with `status` (`pending`, `running`, `done`, `dead`), `attempts`, `run_after`, `dedupe_key`, and `locked_by`/`locked_at`.
- `claim_next` selects a pending job whose `run_after` has passed and locks the row (`FOR UPDATE SKIP LOCKED` on PostgreSQL), then marks it running and records the worker.
- Failures increment attempts; retryable errors use exponential backoff. Exhausted jobs become `dead` with the last error.
- Workers write heartbeats every 30 seconds. Jobs held by a worker that has not heartbeated within `WORKER_STALE_MINUTES` are recovered and made claimable again.
- The scheduler enqueues due source syncs every `SCHEDULER_POLL_SECONDS` and maintenance every 15 minutes with bucketed dedupe keys.

## Data model

| Entity | Purpose |
| --- | --- |
| `organizations` | Tenant boundary |
| `users` | Accounts, roles, password hashes, active flag, lockout counters |
| `candidate_profiles` | Skills, experience, target role, preferences, base resume |
| `job_sources` | Provider, config, encrypted credentials, schedule, sync status |
| `external_jobs` | Normalized postings, fingerprint, skills, status |
| `match_runs` | Scores, breakdown, approval status, tailored resume |
| `application_targets` | Apply mode, status, adapter, packet path, confirmation, events |
| `queue_jobs` | Durable async work |
| `worker_heartbeats` | Liveness of worker/scheduler processes |
| `audit_events` | Actor, action, entity, metadata |
| `refresh_sessions` | Hashed refresh tokens, rotation, revocation |

Every tenant-owned table carries `organization_id`; services always scope queries to the authenticated user's organization.

## Security controls

- scrypt password hashing; password strength validation.
- Access JWTs (15 minutes) and rotating refresh cookies (`httpOnly`, `SameSite=Lax`, path-scoped, `Secure` when appropriate).
- Login lockout after repeated failures; per-route sliding-window rate limits for auth and URL import.
- Fernet credential encryption with HKDF-derived key material.
- SSRF-safe URL import: scheme allowlist, DNS resolution checks, private/loopback/link-local rejection, redirect limits.
- TrustedHost, CORS allowlists, security headers, request IDs, and JSON logs that avoid secret values.
- Admin-only team management and audit access; role checks in dependencies.

## Failure handling

- Provider calls use bounded timeouts and typed errors; one bad source cannot stop a scheduler tick.
- The worker catches all handler exceptions, records failure details, and survives individual job failure.
- Health (`/health`) checks the database; readiness (`/ready`) checks database, schema, and storage. Kubernetes keeps pods out of service until migrations exist.
- Graceful shutdown uses `SIGTERM` handling, with a pre-stop delay on the API and a 60-second worker grace period.

## Scaling guidance

- **API:** stateless; scale horizontally behind the ingress. Set `DB_POOL_SIZE` and `DB_MAX_OVERFLOW` per replica and size the database accordingly.
- **Worker:** safe to run multiple replicas because claims are row-locked. Keep the storage volume shared (ReadWriteMany).
- **Scheduler:** one replica is sufficient; duplicate ticks are deduped by key but unnecessary.
- **Rate limiting and lockout** are in-process. With many replicas, move limits to a shared store or the ingress tier.
