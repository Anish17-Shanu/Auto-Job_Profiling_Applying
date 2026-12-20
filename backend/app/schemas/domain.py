from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.entities import ApplicationStatus, ApplyMode, JobStatus, RemotePreference


class OrganizationRead(BaseModel):
    id: int
    name: str
    slug: str
    industry: str

    model_config = ConfigDict(from_attributes=True)


class CandidateSummary(BaseModel):
    id: int
    full_name: str
    target_role: str

    model_config = ConfigDict(from_attributes=True)


class CandidateProfileCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=180)
    headline: str | None = Field(default=None, max_length=200)
    years_experience: int = Field(default=0, ge=0, le=60)
    target_role: str = Field(min_length=2, max_length=180)
    remote_preference: RemotePreference = RemotePreference.any
    preferred_locations: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=100)
    summary: str = Field(min_length=10, max_length=5000)
    resume_text: str = Field(default="", max_length=100_000)
    links: dict[str, str] = Field(default_factory=dict)
    work_authorization: str | None = Field(default=None, max_length=160)
    salary_expectation: str | None = Field(default=None, max_length=120)

    @field_validator("skills", "preferred_locations")
    @classmethod
    def clean_list(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            item = value.strip()
            if item and item.lower() not in {existing.lower() for existing in cleaned}:
                cleaned.append(item[:80])
        return cleaned[:100]

    @field_validator("links")
    @classmethod
    def clean_links(cls, values: dict[str, str]) -> dict[str, str]:
        allowed = {"linkedin", "github", "portfolio", "website", "other"}
        cleaned: dict[str, str] = {}
        for key, value in values.items():
            if key.lower() not in allowed:
                continue
            url = (value or "").strip()
            if url.startswith(("http://", "https://")):
                cleaned[key.lower()] = url[:500]
        return cleaned


class CandidateProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=180)
    headline: str | None = Field(default=None, max_length=200)
    years_experience: int | None = Field(default=None, ge=0, le=60)
    target_role: str | None = Field(default=None, min_length=2, max_length=180)
    remote_preference: RemotePreference | None = None
    preferred_locations: list[str] | None = None
    skills: list[str] | None = None
    summary: str | None = Field(default=None, min_length=10, max_length=5000)
    resume_text: str | None = Field(default=None, max_length=100_000)
    links: dict[str, str] | None = None
    work_authorization: str | None = Field(default=None, max_length=160)
    salary_expectation: str | None = Field(default=None, max_length=120)
    is_archived: bool | None = None


class CandidateProfileRead(CandidateProfileCreate):
    id: int
    is_archived: bool
    has_resume_file: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResumeUploadResponse(BaseModel):
    candidate: CandidateProfileRead
    parsed: dict[str, Any]


class JobSourceCreate(BaseModel):
    provider: str = Field(min_length=2, max_length=50)
    label: str = Field(min_length=2, max_length=180)
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict)
    sync_interval_minutes: int = Field(default=360, ge=15, le=10080)


class JobSourceUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=2, max_length=180)
    config: dict[str, Any] | None = None
    credentials: dict[str, str] | None = None
    sync_interval_minutes: int | None = Field(default=None, ge=15, le=10080)
    is_active: bool | None = None


class JobSourceRead(BaseModel):
    id: int
    provider: str
    label: str
    config: dict[str, Any]
    has_credentials: bool = False
    supports_ingestion: bool
    supports_direct_apply: bool
    sync_interval_minutes: int
    next_sync_at: datetime | None
    last_synced_at: datetime | None
    last_sync_status: str
    last_error: str | None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ExternalJobSummary(BaseModel):
    id: int
    provider: str
    source_label: str
    title: str
    company: str
    location: str
    employment_type: str
    apply_url: str
    compensation: str | None
    is_remote: bool
    posted_at: datetime | None
    required_skills: list[str]
    preferred_skills: list[str]
    status: JobStatus
    description_snippet: str = ""
    score: float | None = None
    score_breakdown: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class ExternalJobRead(ExternalJobSummary):
    description: str
    last_seen_at: datetime
    created_at: datetime
    updated_at: datetime


class JobSearchResponse(BaseModel):
    items: list[ExternalJobSummary]
    total: int
    page: int
    page_size: int
    pages: int


class ImportUrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    label: str | None = Field(default=None, max_length=180)


class ManualJobCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    company: str = Field(min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    employment_type: str | None = Field(default=None, max_length=80)
    description: str = Field(default="", max_length=50_000)
    apply_url: str | None = Field(default=None, max_length=2000)
    is_remote: bool = False


class JobStatusUpdate(BaseModel):
    status: JobStatus


class ImportUrlResponse(BaseModel):
    job: ExternalJobRead
    deduplicated: bool
    provider: str


class MatchGenerationRequest(BaseModel):
    candidate_profile_id: int
    external_job_ids: list[int] = Field(default_factory=list, max_length=100)
    tailor_limit: int = Field(default=6, ge=0, le=25)


class ResumeVersionRead(BaseModel):
    id: int
    match_run_id: int
    tailored_resume: str
    cover_letter: str
    fit_summary: str
    change_summary: str
    matched_skills: list[str]
    missing_skills: list[str]
    approved: bool
    approved_at: datetime | None
    has_pdf: bool = False
    has_docx: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MatchRunRead(BaseModel):
    id: int
    candidate_profile_id: int
    external_job_id: int
    status: str
    approval_status: str
    score: float | None
    score_breakdown: dict[str, Any]
    stage_results: dict[str, Any]
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
    candidate: CandidateSummary | None = None
    external_job: ExternalJobSummary
    resume_version: ResumeVersionRead | None = None

    model_config = ConfigDict(from_attributes=True)


class ResumeApprovalRequest(BaseModel):
    approved: bool


class ApplicationQueueRequest(BaseModel):
    match_run_ids: list[int] = Field(default_factory=list, max_length=100)


class ApplicationSubmitRequest(BaseModel):
    application_target_ids: list[int] = Field(default_factory=list, max_length=100)


class ApplicationMarkSubmittedRequest(BaseModel):
    confirmation_code: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=1000)


class ApplicationEventRead(BaseModel):
    id: int
    status: str
    message: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApplicationTargetRead(BaseModel):
    id: int
    match_run_id: int
    external_job_id: int
    status: ApplicationStatus
    apply_mode: ApplyMode
    adapter: str
    apply_email: str | None = None
    external_apply_url: str
    confirmation_code: str | None
    error_message: str | None
    attempts: int
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    candidate: CandidateSummary | None = None
    external_job: ExternalJobSummary
    events: list[ApplicationEventRead] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class DashboardSummary(BaseModel):
    imported_jobs: int
    active_jobs: int
    candidates: int
    tailored_resumes: int
    approved_resumes: int
    application_targets: int
    submitted_applications: int
    pending_review: int
    failed_applications: int
    avg_score: float
    sources: int
    sources_due: int
    recent_matches: list[MatchRunRead]
    recent_applications: list[ApplicationTargetRead]
    worker_heartbeats: list[dict[str, Any]]
    queue: dict[str, int] = Field(default_factory=dict)


class AuditEventRead(BaseModel):
    id: int
    action: str
    entity_type: str | None
    entity_id: str | None
    metadata_json: dict[str, Any] = Field(validation_alias="metadata_json", serialization_alias="metadata")
    user_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class WorkerClaimResponse(BaseModel):
    id: int
    job_type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


class WorkerCompleteRequest(BaseModel):
    status: str = Field(pattern="^(done|failed|retry)$")
    error: str | None = None
