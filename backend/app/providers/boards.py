from typing import Any

from bs4 import BeautifulSoup

from app.providers.base import (
    NormalizedJob,
    Provider,
    ProviderError,
    ProviderSpec,
    clean_text,
    make_job,
    salary_range,
    slug_token,
)
from app.providers.http import fetch_json
from app.schemas.common import ProviderField


def html_to_text(value: Any) -> str:
    if not value:
        return ""
    soup = BeautifulSoup(str(value), "html.parser")
    text = soup.get_text("\n")
    return clean_text(text)


def is_remote(*values: Any) -> bool:
    return any("remote" in str(value or "").lower() or "telecommute" in str(value or "").lower() for value in values)


class GreenhouseProvider(Provider):
    spec = ProviderSpec(
        key="greenhouse",
        label="Greenhouse",
        description="Import public Greenhouse job boards by board token.",
        config_fields=[
            ProviderField(
                name="board_token",
                label="Board token",
                required=True,
                placeholder="stripe",
                help="The token in boards.greenhouse.io/<token>.",
            )
        ],
        credential_fields=[
            ProviderField(
                name="api_key",
                label="Job Board API key",
                type="password",
                secret=True,
                help="Optional. Enables direct API submission of applications for this board.",
            )
        ],
        supports_direct_apply=True,
        notes="Public ingestion needs no credentials. Direct submission requires a board API key and a posting without custom required questions.",
        docs_url="https://developers.greenhouse.io/job-board.html",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        token = slug_token(str(config.get("board_token", "")), "Board token")
        payload = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
        company = clean_text(payload.get("name") or token.replace("-", " ").title(), 200)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("jobs") or [])[: max(limit * 5, limit)]:
            description = html_to_text(item.get("content"))
            if keywords and keywords.lower() not in f"{item.get('title', '')} {description}".lower():
                continue
            if location:
                loc_text = str((item.get("location") or {}).get("name", ""))
                if location.lower() not in loc_text.lower():
                    continue
            jobs.append(
                make_job(
                    provider="greenhouse",
                    source_label=f"Greenhouse: {token}",
                    external_job_id=item.get("id"),
                    title=item.get("title"),
                    company=company,
                    location=(item.get("location") or {}).get("name"),
                    employment_type=(item.get("metadata") or [{}])[0].get("value") if item.get("metadata") else None,
                    description=description,
                    apply_url=item.get("absolute_url"),
                    compensation=None,
                    is_remote=is_remote((item.get("location") or {}).get("name"), description),
                    posted_at=item.get("updated_at") or item.get("first_published"),
                    raw_payload={"id": item.get("id"), "updated_at": item.get("updated_at")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class LeverProvider(Provider):
    spec = ProviderSpec(
        key="lever",
        label="Lever",
        description="Import public Lever postings by company slug.",
        config_fields=[
            ProviderField(
                name="company_slug",
                label="Company slug",
                required=True,
                placeholder="netflix",
                help="The slug in jobs.lever.co/<slug>.",
            )
        ],
        notes="Public ingestion only. Apply pages are assisted because Lever does not expose a public application API.",
        docs_url="https://github.com/lever/postings-api",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        slug = slug_token(str(config.get("company_slug", "")), "Company slug")
        payload = None
        last_error: Exception | None = None
        for base in ("https://api.lever.co", "https://api.eu.lever.co"):
            try:
                payload = fetch_json(f"{base}/v0/postings/{slug}?mode=json")
                break
            except ProviderError as exc:
                last_error = exc
        if payload is None:
            raise last_error or ProviderError("Lever board could not be loaded.")
        company = slug.replace("-", " ").title()
        jobs: list[NormalizedJob] = []
        for item in payload[: max(limit * 5, limit)]:
            categories = item.get("categories") or {}
            desc_plain = item.get("descriptionPlain") or html_to_text(item.get("description"))
            lists = item.get("lists") or []
            list_text = "\n".join(
                f"{entry.get('text', '')}\n{html_to_text(entry.get('content'))}" for entry in lists if isinstance(entry, dict)
            )
            description = clean_text(f"{desc_plain}\n{list_text}")
            if keywords and keywords.lower() not in f"{item.get('text', '')} {description}".lower():
                continue
            loc = categories.get("location") or "Not specified"
            if location and location.lower() not in str(loc).lower():
                continue
            jobs.append(
                make_job(
                    provider="lever",
                    source_label=f"Lever: {slug}",
                    external_job_id=item.get("id") or item.get("hostedUrl"),
                    title=item.get("text"),
                    company=company,
                    location=loc,
                    employment_type=categories.get("commitment"),
                    description=description,
                    apply_url=item.get("hostedUrl") or item.get("applyUrl"),
                    compensation=None,
                    is_remote=is_remote(loc, description),
                    posted_at=item.get("createdAt"),
                    raw_payload={"id": item.get("id")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class AshbyProvider(Provider):
    spec = ProviderSpec(
        key="ashby",
        label="Ashby",
        description="Import public Ashby job boards by organization slug.",
        config_fields=[
            ProviderField(name="organization", label="Organization slug", required=True, placeholder="openai")
        ],
        notes="Public ingestion only; application pages are assisted.",
        docs_url="https://developers.ashbyhq.com/docs/public-job-posting-api",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        org = slug_token(str(config.get("organization", "")), "Organization slug")
        board_url = f"https://api.ashbyhq.com/posting-api/job-board/{org}"
        try:
            payload = fetch_json(board_url, params={"includeCompensation": "true"}, max_bytes=64 * 1024 * 1024)
        except ProviderError:
            payload = fetch_json(board_url, max_bytes=64 * 1024 * 1024)
        company = clean_text(payload.get("organizationName") or org.replace("-", " ").title(), 200)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("jobs") or [])[: max(limit * 5, limit)]:
            description = html_to_text(item.get("descriptionHtml") or item.get("descriptionPlain"))
            if keywords and keywords.lower() not in f"{item.get('title', '')} {description}".lower():
                continue
            loc = item.get("location") or "Not specified"
            if location and location.lower() not in str(loc).lower():
                continue
            compensation = None
            if isinstance(item.get("compensation"), dict):
                comp = item["compensation"]
                compensation = salary_range(comp.get("minValue"), comp.get("maxValue"), comp.get("currencyCode"))
            jobs.append(
                make_job(
                    provider="ashby",
                    source_label=f"Ashby: {org}",
                    external_job_id=item.get("id") or item.get("jobUrl"),
                    title=item.get("title"),
                    company=company,
                    location=loc,
                    employment_type=item.get("employmentType"),
                    description=description,
                    apply_url=item.get("applyUrl") or item.get("jobUrl"),
                    compensation=compensation,
                    is_remote=bool(item.get("isRemote")) or is_remote(loc, description),
                    posted_at=item.get("publishedAt") or item.get("createdAt"),
                    raw_payload={"id": item.get("id")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class WorkableProvider(Provider):
    spec = ProviderSpec(
        key="workable",
        label="Workable",
        description="Import public Workable job boards by account subdomain.",
        config_fields=[
            ProviderField(name="subdomain", label="Account subdomain", required=True, placeholder="acme")
        ],
        notes="Public widget API only; application pages are assisted.",
        docs_url="https://workable.readme.io/",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        subdomain = slug_token(str(config.get("subdomain", "")), "Account subdomain")
        payload = None
        last_error: Exception | None = None
        for url in (
            f"https://apply.workable.com/api/v1/widget/accounts/{subdomain}?details=true",
            f"https://www.workable.com/api/accounts/{subdomain}?details=true",
        ):
            try:
                payload = fetch_json(url)
                break
            except ProviderError as exc:
                last_error = exc
        if payload is None:
            raise last_error or ProviderError("Workable board could not be loaded.")
        company = clean_text(payload.get("name") or subdomain.replace("-", " ").title(), 200)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("jobs") or [])[: max(limit * 5, limit)]:
            description = html_to_text(item.get("description"))
            if keywords and keywords.lower() not in f"{item.get('title', '')} {description}".lower():
                continue
            loc_parts = [
                item.get("city"),
                item.get("region"),
                item.get("country"),
            ]
            loc = ", ".join(part for part in loc_parts if part) or "Not specified"
            if location and location.lower() not in loc.lower():
                continue
            jobs.append(
                make_job(
                    provider="workable",
                    source_label=f"Workable: {subdomain}",
                    external_job_id=item.get("shortcode") or item.get("id"),
                    title=item.get("title"),
                    company=company,
                    location=loc,
                    employment_type=item.get("employment_type") or item.get("type"),
                    description=description,
                    apply_url=item.get("application_url") or item.get("url"),
                    compensation=None,
                    is_remote=bool(item.get("telecommuting")) or is_remote(loc, description),
                    posted_at=item.get("published_on") or item.get("created_at"),
                    raw_payload={"shortcode": item.get("shortcode")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class RecruiteeProvider(Provider):
    spec = ProviderSpec(
        key="recruitee",
        label="Recruitee",
        description="Import public Recruitee career sites by company subdomain.",
        config_fields=[
            ProviderField(name="company", label="Company subdomain", required=True, placeholder="acme")
        ],
        notes="Public offers API only; application pages are assisted.",
        docs_url="https://docs.recruitee.com/reference",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        company_slug = slug_token(str(config.get("company", "")), "Company subdomain")
        payload = fetch_json(f"https://{company_slug}.recruitee.com/api/offers/")
        company = clean_text(payload.get("company", {}).get("name") if isinstance(payload.get("company"), dict) else company_slug, 200)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("offers") or [])[: max(limit * 5, limit)]:
            description = html_to_text(item.get("description"))
            if keywords and keywords.lower() not in f"{item.get('title', '')} {description}".lower():
                continue
            loc = ", ".join(part for part in [item.get("city"), item.get("country_code")] if part) or item.get("location") or "Not specified"
            if location and location.lower() not in str(loc).lower():
                continue
            jobs.append(
                make_job(
                    provider="recruitee",
                    source_label=f"Recruitee: {company_slug}",
                    external_job_id=item.get("id"),
                    title=item.get("title"),
                    company=company,
                    location=loc,
                    employment_type=item.get("employment_type_code"),
                    description=description,
                    apply_url=item.get("careers_apply_url") or item.get("careers_url"),
                    compensation=None,
                    is_remote=bool(item.get("remote")) or is_remote(loc, description),
                    posted_at=item.get("published_at") or item.get("created_at"),
                    raw_payload={"id": item.get("id")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class SmartRecruitersProvider(Provider):
    spec = ProviderSpec(
        key="smartrecruiters",
        label="SmartRecruiters",
        description="Import public SmartRecruiters postings by company identifier.",
        config_fields=[
            ProviderField(name="company", label="Company identifier", required=True, placeholder="Visa")
        ],
        notes="Public postings API; application pages are assisted.",
        docs_url="https://developers.smartrecruiters.com/",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        company_slug = slug_token(str(config.get("company", "")), "Company identifier")
        payload = fetch_json(
            f"https://api.smartrecruiters.com/v1/companies/{company_slug}/postings",
            params={"limit": min(limit, 100)},
        )
        company = company_slug.replace("-", " ").title()
        jobs: list[NormalizedJob] = []
        for item in (payload.get("content") or [])[:limit]:
            loc_obj = item.get("location") or {}
            loc = ", ".join(part for part in [loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")] if part) or "Not specified"
            if location and location.lower() not in loc.lower():
                continue
            title = item.get("name")
            if keywords and keywords.lower() not in f"{title} {loc}".lower():
                continue
            description = ""
            try:
                detail = fetch_json(
                    f"https://api.smartrecruiters.com/v1/companies/{company_slug}/postings/{item.get('id')}"
                )
                sections = (detail.get("jobAd") or {}).get("sections") or {}
                description = html_to_text(
                    "\n".join(str(section.get("text", "")) for section in sections.values() if isinstance(section, dict))
                )
            except ProviderError:
                description = ""
            jobs.append(
                make_job(
                    provider="smartrecruiters",
                    source_label=f"SmartRecruiters: {company_slug}",
                    external_job_id=item.get("id"),
                    title=title,
                    company=company,
                    location=loc,
                    employment_type=(item.get("typeOfEmployment") or {}).get("label"),
                    description=description,
                    apply_url=f"https://jobs.smartrecruiters.com/{company_slug}/{item.get('id')}",
                    compensation=None,
                    is_remote="remote" in loc.lower() or bool(item.get("remote")),
                    posted_at=item.get("releasedDate"),
                    raw_payload={"id": item.get("id")},
                )
            )
        return jobs
