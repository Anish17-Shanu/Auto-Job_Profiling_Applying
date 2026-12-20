import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse


from app.providers.base import (
    NormalizedJob,
    Provider,
    ProviderConfigError,
    ProviderSpec,
    clean_text,
    make_job,
    salary_range,
)
from app.providers.boards import html_to_text, is_remote
from app.providers.http import fetch_json
from app.providers.url_safety import safe_fetch
from app.schemas.common import ProviderField

ADZUNA_COUNTRIES = {
    "at",
    "au",
    "be",
    "br",
    "ca",
    "ch",
    "de",
    "es",
    "fr",
    "gb",
    "in",
    "it",
    "jp",
    "mx",
    "nl",
    "nz",
    "pl",
    "sg",
    "us",
    "za",
}


class RemotiveProvider(Provider):
    spec = ProviderSpec(
        key="remotive",
        label="Remotive",
        description="Import the public Remotive remote-jobs feed.",
        config_fields=[
            ProviderField(name="keywords", label="Keywords", placeholder="python"),
            ProviderField(name="category", label="Category", placeholder="software-dev"),
        ],
        notes="Public remote jobs feed. Application links go to the employer or Remotive listing.",
        docs_url="https://remotive.com/api/remote-jobs",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        query = keywords or str(config.get("keywords", "")).strip()
        params: dict[str, Any] = {}
        if query:
            params["search"] = query
        if config.get("category"):
            params["category"] = str(config["category"])
        payload = fetch_json("https://remotive.com/api/remote-jobs", params=params)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("jobs") or [])[: limit * 5]:
            desc = html_to_text(item.get("description"))
            loc = item.get("candidate_required_location") or "Remote"
            if location and location.lower() not in str(loc).lower():
                continue
            if keywords and keywords.lower() not in f"{item.get('title', '')} {desc}".lower():
                continue
            jobs.append(
                make_job(
                    provider="remotive",
                    source_label=f"Remotive: {query or 'all'}",
                    external_job_id=item.get("id"),
                    title=item.get("title"),
                    company=item.get("company_name"),
                    location=loc,
                    employment_type=item.get("job_type"),
                    description=desc,
                    apply_url=item.get("url"),
                    compensation=item.get("salary"),
                    is_remote=True,
                    posted_at=item.get("publication_date"),
                    raw_payload={"id": item.get("id")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class AdzunaProvider(Provider):
    spec = ProviderSpec(
        key="adzuna",
        label="Adzuna",
        description="Search the Adzuna jobs API across supported countries.",
        config_fields=[
            ProviderField(name="keywords", label="Keywords", placeholder="data analyst"),
            ProviderField(name="country", label="Country", type="select", required=True, default="us", options=sorted(ADZUNA_COUNTRIES)),
            ProviderField(name="location", label="Location", placeholder="London"),
        ],
        credential_fields=[
            ProviderField(name="app_id", label="App ID", required=True),
            ProviderField(name="app_key", label="App key", type="password", secret=True, required=True),
        ],
        notes="Requires a free Adzuna developer app. Application pages are assisted.",
        docs_url="https://developer.adzuna.com/",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        app_id = str(credentials.get("app_id", "")).strip()
        app_key = str(credentials.get("app_key", "")).strip()
        if not app_id or not app_key:
            raise ProviderConfigError("Adzuna requires an app ID and app key.")
        market = str(country or config.get("country") or "us").lower()
        if market not in ADZUNA_COUNTRIES:
            raise ProviderConfigError("Unsupported Adzuna country code.")
        query = keywords or str(config.get("keywords", "")).strip()
        where = location or str(config.get("location", "")).strip()
        payload = fetch_json(
            f"https://api.adzuna.com/v1/api/jobs/{market}/search/1",
            params={
                "app_id": app_id,
                "app_key": app_key,
                "results_per_page": min(limit, 50),
                "what": query,
                "where": where,
                "content-type": "application/json",
            },
        )
        jobs: list[NormalizedJob] = []
        for item in (payload.get("results") or [])[:limit]:
            desc = html_to_text(item.get("description"))
            loc = (item.get("location") or {}).get("display_name") or "Not specified"
            jobs.append(
                make_job(
                    provider="adzuna",
                    source_label=f"Adzuna: {market}",
                    external_job_id=item.get("id"),
                    title=item.get("title"),
                    company=(item.get("company") or {}).get("display_name"),
                    location=loc,
                    employment_type=item.get("contract_time") or item.get("contract_type"),
                    description=desc,
                    apply_url=item.get("redirect_url"),
                    compensation=salary_range(item.get("salary_min"), item.get("salary_max")),
                    is_remote=is_remote(loc, desc),
                    posted_at=item.get("created"),
                    raw_payload={"id": item.get("id")},
                )
            )
        return jobs


class UsaJobsProvider(Provider):
    spec = ProviderSpec(
        key="usajobs",
        label="USAJOBS",
        description="Search official federal job postings through the USAJOBS API.",
        config_fields=[
            ProviderField(name="keywords", label="Keywords", placeholder="analyst"),
            ProviderField(name="location", label="Location", placeholder="Washington, DC"),
        ],
        credential_fields=[
            ProviderField(name="api_key", label="API key", type="password", secret=True, required=True),
            ProviderField(
                name="user_agent",
                label="Contact email",
                required=True,
                placeholder="you@example.com",
                help="USAJOBS requires your email address in the User-Agent header.",
            ),
        ],
        notes="Requires a free USAJOBS API key. Apply links go to the official announcement.",
        docs_url="https://developer.usajobs.gov/",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        api_key = str(credentials.get("api_key", "")).strip()
        user_agent = str(credentials.get("user_agent", "")).strip()
        if not api_key or not user_agent:
            raise ProviderConfigError("USAJOBS requires an API key and contact email.")
        payload = fetch_json(
            "https://data.usajobs.gov/api/search",
            params={
                "Keyword": keywords or str(config.get("keywords", "")).strip(),
                "LocationName": location or str(config.get("location", "")).strip(),
                "ResultsPerPage": min(limit, 50),
            },
            headers={"Host": "data.usajobs.gov", "User-Agent": user_agent, "Authorization-Key": api_key},
        )
        items = (payload.get("SearchResult") or {}).get("SearchResultItems") or []
        jobs: list[NormalizedJob] = []
        for wrapper in items[:limit]:
            item = wrapper.get("MatchedObjectDescriptor") or {}
            details = ((item.get("UserArea") or {}).get("Details") or {})
            desc = html_to_text(details.get("JobSummary"))
            locations = ", ".join(
                loc.get("LocationName", "")
                for loc in (item.get("PositionLocation") or [])
                if isinstance(loc, dict) and loc.get("LocationName")
            )
            remuneration = (item.get("PositionRemuneration") or [{}])[0]
            apply_url = (item.get("ApplyURI") or [item.get("PositionURI")])[0]
            schedule = (item.get("PositionSchedule") or [{}])[0].get("Name")
            jobs.append(
                make_job(
                    provider="usajobs",
                    source_label="USAJOBS",
                    external_job_id=item.get("PositionID") or item.get("PositionURI"),
                    title=item.get("PositionTitle"),
                    company=item.get("OrganizationName") or "USAJOBS",
                    location=locations or "Not specified",
                    employment_type=schedule,
                    description=desc,
                    apply_url=apply_url,
                    compensation=salary_range(remuneration.get("MinimumRange"), remuneration.get("MaximumRange")),
                    is_remote=is_remote(locations, desc),
                    posted_at=item.get("PublicationStartDate"),
                    raw_payload={"position_id": item.get("PositionID")},
                )
            )
        return jobs


class ArbeitnowProvider(Provider):
    spec = ProviderSpec(
        key="arbeitnow",
        label="Arbeitnow",
        description="Import the public Arbeitnow job board feed (Europe-focused).",
        notes="Public feed; application links go to the employer.",
        docs_url="https://www.arbeitnow.com/api/job-board-api",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        payload = fetch_json("https://www.arbeitnow.com/api/job-board-api")
        jobs: list[NormalizedJob] = []
        for item in (payload.get("data") or [])[: limit * 5]:
            desc = html_to_text(item.get("description"))
            if keywords and keywords.lower() not in f"{item.get('title', '')} {desc}".lower():
                continue
            loc = item.get("location") or "Not specified"
            if location and location.lower() not in str(loc).lower():
                continue
            jobs.append(
                make_job(
                    provider="arbeitnow",
                    source_label="Arbeitnow",
                    external_job_id=item.get("slug") or item.get("url"),
                    title=item.get("title"),
                    company=item.get("company_name"),
                    location=loc,
                    employment_type=", ".join(item.get("job_types") or []) or None,
                    description=desc,
                    apply_url=item.get("url"),
                    compensation=None,
                    is_remote=bool(item.get("remote")) or is_remote(loc, desc),
                    posted_at=item.get("created_at"),
                    raw_payload={"slug": item.get("slug")},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class JobicyProvider(Provider):
    spec = ProviderSpec(
        key="jobicy",
        label="Jobicy",
        description="Import the public Jobicy remote jobs feed.",
        config_fields=[
            ProviderField(name="geo", label="Geography", placeholder="usa"),
            ProviderField(name="industry", label="Industry", placeholder="engineering"),
        ],
        notes="Public remote jobs API; application links go to the employer.",
        docs_url="https://jobicy.com/jobs-rss-feed",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        params: dict[str, Any] = {"count": min(limit, 50)}
        if config.get("geo"):
            params["geo"] = str(config["geo"])
        if config.get("industry"):
            params["industry"] = str(config["industry"])
        payload = fetch_json("https://jobicy.com/api/v2/remote-jobs", params=params)
        jobs: list[NormalizedJob] = []
        for item in (payload.get("jobs") or [])[:limit]:
            desc = html_to_text(item.get("jobDescription") or item.get("jobExcerpt"))
            if keywords and keywords.lower() not in f"{item.get('jobTitle', '')} {desc}".lower():
                continue
            jobs.append(
                make_job(
                    provider="jobicy",
                    source_label="Jobicy",
                    external_job_id=item.get("id"),
                    title=item.get("jobTitle"),
                    company=item.get("companyName"),
                    location=item.get("jobGeo") or "Remote",
                    employment_type=item.get("jobType"),
                    description=desc,
                    apply_url=item.get("url"),
                    compensation=salary_range(item.get("annualSalaryMin"), item.get("annualSalaryMax"), item.get("salaryCurrency")),
                    is_remote=True,
                    posted_at=item.get("pubDate"),
                    raw_payload={"id": item.get("id")},
                )
            )
        return jobs


class RemoteOkProvider(Provider):
    spec = ProviderSpec(
        key="remoteok",
        label="Remote OK",
        description="Import the public Remote OK feed. Attribution required by the provider.",
        notes="Public API requires attribution to Remote OK. Application links go to the employer.",
        docs_url="https://remoteok.com/api",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        payload = fetch_json("https://remoteok.com/api")
        if not isinstance(payload, list):
            return []
        jobs: list[NormalizedJob] = []
        for item in payload:
            if not isinstance(item, dict) or not item.get("position"):
                continue
            desc = html_to_text(item.get("description"))
            if keywords and keywords.lower() not in f"{item.get('position', '')} {desc}".lower():
                continue
            jobs.append(
                make_job(
                    provider="remoteok",
                    source_label="Remote OK",
                    external_job_id=item.get("id"),
                    title=item.get("position"),
                    company=item.get("company"),
                    location=item.get("location") or "Remote",
                    employment_type=None,
                    description=desc,
                    apply_url=item.get("apply_url") or item.get("url"),
                    compensation=salary_range(item.get("salary_min"), item.get("salary_max")),
                    is_remote=True,
                    posted_at=item.get("date") or item.get("epoch"),
                    raw_payload={"id": item.get("id"), "attribution": "Remote OK"},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


class RssProvider(Provider):
    spec = ProviderSpec(
        key="rss",
        label="RSS / Atom feed",
        description="Import any public RSS or Atom jobs feed.",
        config_fields=[
            ProviderField(
                name="feed_url",
                label="Feed URL",
                type="url",
                required=True,
                placeholder="https://example.com/jobs.rss",
            )
        ],
        notes="Works with most job boards that publish RSS. The feed title is used as the company when no employer is present.",
        docs_url="https://www.rssboard.org/rss-specification",
    )

    def fetch(self, config, credentials, *, keywords=None, location=None, country=None, limit=50):
        feed_url = validate_feed_url(str(config.get("feed_url", "")))
        content, _content_type, final_url = safe_fetch(feed_url)
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise ProviderConfigError("The feed is not valid RSS or Atom XML.") from exc

        channel = root.find("channel")
        feed_title = clean_text(
            (channel.findtext("title") if channel is not None else None)
            or root.findtext("{http://www.w3.org/2005/Atom}title")
            or urlparse(final_url).netloc,
            200,
        )
        entries: list[ET.Element] = []
        if channel is not None:
            entries = channel.findall("item")
        else:
            entries = root.findall("{http://www.w3.org/2005/Atom}entry")
        jobs: list[NormalizedJob] = []
        for entry in entries[: limit * 5]:
            if channel is not None:
                title = entry.findtext("title")
                link = entry.findtext("link")
                desc = entry.findtext("description") or entry.findtext("encoded")
                pub = entry.findtext("pubDate")
                author = entry.findtext("author")
                guid = entry.findtext("guid") or link
            else:
                ns = "{http://www.w3.org/2005/Atom}"
                title = entry.findtext(f"{ns}title")
                link_el = entry.find(f"{ns}link")
                link = link_el.get("href") if link_el is not None else None
                desc = entry.findtext(f"{ns}content") or entry.findtext(f"{ns}summary")
                pub = entry.findtext(f"{ns}updated") or entry.findtext(f"{ns}published")
                author_el = entry.find(f"{ns}author")
                author = author_el.findtext(f"{ns}name") if author_el is not None else None
                guid = entry.findtext(f"{ns}id") or link
            desc_text = html_to_text(desc)
            if keywords and keywords.lower() not in f"{title or ''} {desc_text}".lower():
                continue
            jobs.append(
                make_job(
                    provider="rss",
                    source_label=f"RSS: {feed_title}",
                    external_job_id=guid or link or hashlib.sha256(str(title).encode()).hexdigest(),
                    title=title,
                    company=author or feed_title,
                    location="Not specified",
                    employment_type=None,
                    description=desc_text,
                    apply_url=link,
                    is_remote=is_remote(title, desc_text),
                    posted_at=_parse_feed_date(pub),
                    raw_payload={"feed": final_url, "guid": guid},
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


def validate_feed_url(value: str) -> str:
    if not value:
        raise ProviderConfigError("A feed URL is required.")
    return value


def _parse_feed_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
