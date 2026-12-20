from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-6f4c1a9d2e8b7f30"
DEV_INTERNAL_KEY = "dev-only-internal-key-1c5a9e7b"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False)

    app_name: str = Field(default="AutoJob", alias="APP_NAME")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=False, alias="DEBUG")
    app_base_url: str = Field(default="http://localhost:8080", alias="APP_BASE_URL")

    secret_key: str = Field(default=DEV_SECRET, alias="SECRET_KEY")
    encryption_key: str | None = Field(default=None, alias="ENCRYPTION_KEY")
    internal_api_key: str = Field(default=DEV_INTERNAL_KEY, alias="INTERNAL_API_KEY")

    access_token_minutes: int = Field(default=15, alias="ACCESS_TOKEN_MINUTES")
    refresh_token_days: int = Field(default=30, alias="REFRESH_TOKEN_DAYS")
    cookie_secure: bool | None = Field(default=None, alias="COOKIE_SECURE")
    cookie_domain: str | None = Field(default=None, alias="COOKIE_DOMAIN")

    database_url: str = Field(default="sqlite:///./autojob.db", alias="DATABASE_URL")
    db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, alias="DB_MAX_OVERFLOW")

    cors_origins_raw: str = Field(default="http://localhost:5173,http://localhost:8080", alias="CORS_ORIGINS")
    allowed_hosts_raw: str = Field(default="*", alias="ALLOWED_HOSTS")

    allow_registration: bool = Field(default=True, alias="ALLOW_REGISTRATION")
    seed_demo: bool = Field(default=False, alias="SEED_DEMO")
    demo_admin_email: str = Field(default="admin@autojob.local", alias="DEMO_ADMIN_EMAIL")
    demo_admin_password: str = Field(default="ChangeMe123!", alias="DEMO_ADMIN_PASSWORD")

    storage_dir: str = Field(default="./data", alias="STORAGE_DIR")
    max_upload_mb: int = Field(default=10, alias="MAX_UPLOAD_MB")

    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="", alias="SMTP_FROM")
    smtp_starttls: bool = Field(default=True, alias="SMTP_STARTTLS")
    smtp_ssl: bool = Field(default=False, alias="SMTP_SSL")
    smtp_timeout_seconds: int = Field(default=30, alias="SMTP_TIMEOUT_SECONDS")

    greenhouse_api_base: str = Field(default="https://boards-api.greenhouse.io", alias="GREENHOUSE_API_BASE")
    allow_private_url_import: bool = Field(default=False, alias="ALLOW_PRIVATE_URL_IMPORT")

    worker_poll_seconds: int = Field(default=3, alias="WORKER_POLL_SECONDS")
    worker_id: str = Field(default="", alias="WORKER_ID")
    worker_stale_minutes: int = Field(default=20, alias="WORKER_STALE_MINUTES")
    queue_max_attempts: int = Field(default=5, alias="QUEUE_MAX_ATTEMPTS")
    scheduler_poll_seconds: int = Field(default=30, alias="SCHEDULER_POLL_SECONDS")
    metrics_enabled: bool = Field(default=True, alias="METRICS_ENABLED")

    login_max_failures: int = Field(default=5, alias="LOGIN_MAX_FAILURES")
    login_lockout_minutes: int = Field(default=15, alias="LOGIN_LOCKOUT_MINUTES")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]

    @property
    def allowed_hosts(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts_raw.split(",") if host.strip()]

    @property
    def docs_enabled(self) -> bool:
        return self.debug or not self.is_production

    @property
    def storage_path(self) -> Path:
        path = Path(self.storage_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def secure_cookie(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production or self.app_base_url.startswith("https://")

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and (self.smtp_from.strip() or self.smtp_username.strip()))

    @field_validator("encryption_key", "cookie_secure", "cookie_domain", mode="before")
    @classmethod
    def blank_optional(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_production(self) -> "Settings":
        if self.environment.lower() in {"production", "prod"}:
            problems = []
            if self.secret_key == DEV_SECRET or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be a random value of at least 32 characters")
            if self.internal_api_key == DEV_INTERNAL_KEY or len(self.internal_api_key) < 24:
                problems.append("INTERNAL_API_KEY must be a random value of at least 24 characters")
            if "*" in self.cors_origins:
                problems.append("CORS_ORIGINS cannot contain '*' in production")
            if not self.allowed_hosts or self.allowed_hosts == ["*"]:
                problems.append("ALLOWED_HOSTS must list the public hostnames in production")
            if problems:
                raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
