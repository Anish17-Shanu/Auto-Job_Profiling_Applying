from datetime import datetime
from enum import Enum

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utcnow


def enum_column(enum_cls: type[Enum], length: int = 32) -> SqlEnum:
    return SqlEnum(enum_cls, native_enum=False, length=length, values_callable=lambda items: [item.value for item in items])


class UserRole(str, Enum):
    admin = "admin"
    recruiter = "recruiter"
    hiring_manager = "hiring_manager"


class MatchStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class ApplicationStatus(str, Enum):
    draft = "draft"
    ready = "ready"
    queued = "queued"
    submitting = "submitting"
    submitted = "submitted"
    needs_manual_action = "needs_manual_action"
    failed = "failed"
    withdrawn = "withdrawn"


class ApplyMode(str, Enum):
    direct_api = "direct_api"
    email_smtp = "email_smtp"
    assisted = "assisted"


class JobStatus(str, Enum):
    active = "active"
    closed = "closed"


class QueueStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"
    dead = "dead"


class JobType(str, Enum):
    source_sync = "source_sync"
    application_submit = "application_submit"
    maintenance = "maintenance"


class RemotePreference(str, Enum):
    any = "any"
    remote = "remote"
    hybrid = "hybrid"
    onsite = "onsite"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    industry: Mapped[str] = mapped_column(String(120), default="Technology", nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="organization", cascade="all, delete-orphan")
    candidates: Mapped[list["CandidateProfile"]] = relationship(back_populates="organization", cascade="all, delete-orphan")
    sources: Mapped[list["JobSource"]] = relationship(back_populates="organization", cascade="all, delete-orphan")
    jobs: Mapped[list["ExternalJob"]] = relationship(back_populates="organization", cascade="all, delete-orphan")


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (Index("ix_users_org_id", "organization_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    role: Mapped[UserRole] = mapped_column(enum_column(UserRole), default=UserRole.admin, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="users")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")


class CandidateProfile(Base, TimestampMixin):
    __tablename__ = "candidate_profiles"
    __table_args__ = (
        Index("ix_candidates_org_id", "organization_id"),
        UniqueConstraint("organization_id", "email", name="uq_candidates_org_email"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    location: Mapped[str | None] = mapped_column(String(180), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(200), nullable=True)
    years_experience: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    target_role: Mapped[str] = mapped_column(String(180), nullable=False)
    remote_preference: Mapped[RemotePreference] = mapped_column(enum_column(RemotePreference), default=RemotePreference.any, nullable=False)
    preferred_locations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    resume_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    resume_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    links: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    work_authorization: Mapped[str | None] = mapped_column(String(160), nullable=True)
    salary_expectation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    organization: Mapped["Organization"] = relationship(back_populates="candidates")
    match_runs: Mapped[list["MatchRun"]] = relationship(back_populates="candidate_profile", cascade="all, delete-orphan")

    @property
    def has_resume_file(self) -> bool:
        return bool(self.resume_file_path)


class JobSource(Base, TimestampMixin):
    __tablename__ = "job_sources"
    __table_args__ = (
        Index("ix_sources_org_id", "organization_id"),
        Index("ix_sources_next_sync_at", "next_sync_at"),
        UniqueConstraint("organization_id", "provider", "label", name="uq_sources_org_provider_label"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    label: Mapped[str] = mapped_column(String(180), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    supports_ingestion: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    supports_direct_apply: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, default=360, nullable=False)
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(String(32), default="idle", nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    organization: Mapped["Organization"] = relationship(back_populates="sources")
    jobs: Mapped[list["ExternalJob"]] = relationship(back_populates="source")

    @property
    def has_credentials(self) -> bool:
        return bool(self.credentials_encrypted)


class ExternalJob(Base, TimestampMixin):
    __tablename__ = "external_jobs"
    __table_args__ = (
        Index("ix_jobs_org_status", "organization_id", "status"),
        Index("ix_jobs_org_posted", "organization_id", "posted_at"),
        Index("ix_jobs_org_provider", "organization_id", "provider"),
        UniqueConstraint("organization_id", "fingerprint", name="uq_jobs_org_fingerprint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("job_sources.id", ondelete="SET NULL"), nullable=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    source_label: Mapped[str] = mapped_column(String(180), nullable=False)
    external_job_id: Mapped[str] = mapped_column(String(180), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(200), default="Not specified", nullable=False)
    employment_type: Mapped[str] = mapped_column(String(80), default="Not specified", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    apply_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    compensation: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_remote: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    required_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    preferred_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[JobStatus] = mapped_column(enum_column(JobStatus), default=JobStatus.active, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    organization: Mapped["Organization"] = relationship(back_populates="jobs")
    source: Mapped["JobSource | None"] = relationship(back_populates="jobs")
    match_runs: Mapped[list["MatchRun"]] = relationship(back_populates="external_job", cascade="all, delete-orphan")

    @property
    def description_snippet(self) -> str:
        text = " ".join((self.description or "").split())
        return text[:220] + ("..." if len(text) > 220 else "")


class MatchRun(Base):
    __tablename__ = "match_runs"
    __table_args__ = (
        Index("ix_matches_org_created", "organization_id", "created_at"),
        UniqueConstraint("organization_id", "candidate_profile_id", "external_job_id", name="uq_matches_candidate_job"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    candidate_profile_id: Mapped[int] = mapped_column(ForeignKey("candidate_profiles.id", ondelete="CASCADE"), nullable=False)
    external_job_id: Mapped[int] = mapped_column(ForeignKey("external_jobs.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[MatchStatus] = mapped_column(enum_column(MatchStatus), default=MatchStatus.completed, nullable=False)
    approval_status: Mapped[ApprovalStatus] = mapped_column(enum_column(ApprovalStatus), default=ApprovalStatus.pending, nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    stage_results: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    candidate_profile: Mapped["CandidateProfile"] = relationship(back_populates="match_runs")
    external_job: Mapped["ExternalJob"] = relationship(back_populates="match_runs")
    resume_version: Mapped["ResumeVersion | None"] = relationship(back_populates="match_run", uselist=False, cascade="all, delete-orphan")
    application_target: Mapped["ApplicationTarget | None"] = relationship(back_populates="match_run", uselist=False, cascade="all, delete-orphan")

    @property
    def candidate(self) -> "CandidateProfile":
        return self.candidate_profile


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_run_id: Mapped[int] = mapped_column(ForeignKey("match_runs.id", ondelete="CASCADE"), unique=True, nullable=False)
    candidate_profile_id: Mapped[int] = mapped_column(ForeignKey("candidate_profiles.id", ondelete="CASCADE"), nullable=False)
    tailored_resume: Mapped[str] = mapped_column(Text, nullable=False)
    cover_letter: Mapped[str] = mapped_column(Text, nullable=False)
    fit_summary: Mapped[str] = mapped_column(Text, nullable=False)
    change_summary: Mapped[str] = mapped_column(Text, nullable=False)
    matched_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    missing_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    pdf_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    docx_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    match_run: Mapped["MatchRun"] = relationship(back_populates="resume_version")

    @property
    def has_pdf(self) -> bool:
        return bool(self.pdf_path)

    @property
    def has_docx(self) -> bool:
        return bool(self.docx_path)


class ApplicationTarget(Base, TimestampMixin):
    __tablename__ = "application_targets"
    __table_args__ = (
        Index("ix_targets_org_status", "organization_id", "status"),
        UniqueConstraint("match_run_id", name="uq_targets_match_run"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    match_run_id: Mapped[int] = mapped_column(ForeignKey("match_runs.id", ondelete="CASCADE"), nullable=False)
    external_job_id: Mapped[int] = mapped_column(ForeignKey("external_jobs.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[ApplicationStatus] = mapped_column(enum_column(ApplicationStatus), default=ApplicationStatus.draft, nullable=False)
    apply_mode: Mapped[ApplyMode] = mapped_column(enum_column(ApplyMode), default=ApplyMode.assisted, nullable=False)
    adapter: Mapped[str] = mapped_column(String(60), default="generic", nullable=False)
    external_apply_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    confirmation_code: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    match_run: Mapped["MatchRun"] = relationship(back_populates="application_target")
    external_job: Mapped["ExternalJob"] = relationship()
    events: Mapped[list["ApplicationEvent"]] = relationship(back_populates="target", cascade="all, delete-orphan", order_by="ApplicationEvent.created_at")

    @property
    def candidate(self) -> "CandidateProfile":
        return self.match_run.candidate_profile

    @property
    def apply_email(self) -> str | None:
        value = (self.payload_snapshot or {}).get("apply_email")
        return str(value) if value else None


class ApplicationEvent(Base):
    __tablename__ = "application_events"
    __table_args__ = (Index("ix_application_events_target", "target_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    target_id: Mapped[int] = mapped_column(ForeignKey("application_targets.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    target: Mapped["ApplicationTarget"] = relationship(back_populates="events")


class QueueJob(Base):
    __tablename__ = "queue_jobs"
    __table_args__ = (
        Index("ix_queue_status_run_after", "status", "run_after"),
        UniqueConstraint("dedupe_key", name="uq_queue_dedupe_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_type: Mapped[JobType] = mapped_column(enum_column(JobType), nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[QueueStatus] = mapped_column(enum_column(QueueStatus), default=QueueStatus.pending, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    __table_args__ = (UniqueConstraint("worker_name", name="uq_heartbeat_worker"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    worker_name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="worker", nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
