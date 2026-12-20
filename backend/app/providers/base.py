import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from app.schemas.common import ProviderField


class ProviderError(Exception):
    """Safe-to-display provider failure. Never include credentials in the message."""


class ProviderConfigError(ProviderError):
    pass


class ProviderAuthError(ProviderError):
    pass


@dataclass
class NormalizedJob:
    provider: str
    source_label: str
    external_job_id: str
    title: str
    company: str
    location: str
    employment_type: str
    description: str
    apply_url: str
    compensation: str | None = None
    is_remote: bool = False
    posted_at: datetime | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderSpec:
    key: str
    label: str
    description: str
    config_fields: list[ProviderField] = field(default_factory=list)
    credential_fields: list[ProviderField] = field(default_factory=list)
    supports_ingestion: bool = True
    supports_direct_apply: bool = False
    notes: str | None = None
    docs_url: str | None = None


class Provider:
    spec: ProviderSpec

    def fetch(
        self,
        config: dict[str, Any],
        credentials: dict[str, str],
        *,
        keywords: str | None = None,
        location: str | None = None,
        country: str | None = None,
        limit: int = 50,
    ) -> list[NormalizedJob]:
        raise NotImplementedError

    def validate(self, config: dict[str, Any], credentials: dict[str, str]) -> None:
        for item in self.spec.config_fields:
            if item.required and not str(config.get(item.name, "")).strip():
                raise ProviderConfigError(f"{item.label} is required.")
        for item in self.spec.credential_fields:
            if item.required and not str(credentials.get(item.name, "")).strip():
                raise ProviderConfigError(f"{item.label} is required.")

    def source_label(self, config: dict[str, Any]) -> str:
        return f"{self.spec.label}: {self._label_value(config)}"

    def _label_value(self, config: dict[str, Any]) -> str:
        for item in self.spec.config_fields:
            value = str(config.get(item.name, "")).strip()
            if value:
                return value
        return "all"


def slug_token(value: str, field_name: str, max_length: int = 100) -> str:
    token = (value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,%d}" % (max_length - 1), token):
        raise ProviderConfigError(f"{field_name} must contain only letters, numbers, dots, dashes or underscores.")
    return token


def clean_text(value: Any, max_length: int = 60_000) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", " ").replace("\r\n", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:max_length]


def safe_url(value: Any, fallback: str = "") -> str:
    url = str(value or "").strip()
    if not url:
        return fallback
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return fallback
    return url[:2000]


def parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        try:
            return datetime.fromtimestamp(timestamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return parse_datetime(int(text))
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def make_job(
    *,
    provider: str,
    source_label: str,
    external_job_id: Any,
    title: Any,
    company: Any,
    location: Any,
    employment_type: Any,
    description: Any,
    apply_url: Any,
    compensation: Any = None,
    is_remote: bool = False,
    posted_at: Any = None,
    raw_payload: dict[str, Any] | None = None,
) -> NormalizedJob:
    description_text = clean_text(description)
    location_text = clean_text(location, 200) or "Not specified"
    external_id = clean_text(external_job_id, 180) or hashlib.sha256(
        f"{title}|{company}|{location_text}".encode("utf-8")
    ).hexdigest()[:32]
    return NormalizedJob(
        provider=provider,
        source_label=source_label,
        external_job_id=external_id,
        title=clean_text(title, 200) or "Untitled role",
        company=clean_text(company, 200) or "Unknown company",
        location=location_text,
        employment_type=clean_text(employment_type, 80) or "Not specified",
        description=description_text,
        apply_url=safe_url(apply_url),
        compensation=clean_text(compensation, 160) or None,
        is_remote=bool(is_remote) or "remote" in location_text.lower(),
        posted_at=parse_datetime(posted_at),
        raw_payload=raw_payload or {},
    )


def salary_range(minimum: Any, maximum: Any, currency: str | None = None) -> str | None:
    if minimum in (None, "") and maximum in (None, ""):
        return None
    prefix = f"{currency} " if currency else ""
    if minimum in (None, ""):
        return f"Up to {prefix}{maximum}"
    if maximum in (None, ""):
        return f"From {prefix}{minimum}"
    return f"{prefix}{minimum} - {maximum}"


def fingerprint(company: str, title: str, location: str, employment_type: str = "") -> str:
    normalized = "|".join(
        re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
        for value in (company, title, location, employment_type)
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
