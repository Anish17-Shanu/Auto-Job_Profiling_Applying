import json
import re
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.providers.base import NormalizedJob, ProviderError, clean_text, make_job, safe_url, salary_range
from app.providers.boards import html_to_text
from app.providers.url_safety import safe_fetch, validate_public_url

_JOB_TYPES = {"JobPosting"}
_MAX_JSONLD_BLOCKS = 30
_MAX_JSONLD_CHARS = 600_000


def import_job_url(url: str) -> NormalizedJob:
    """Import any public job posting page that exposes structured data or sane metadata."""
    target = validate_public_url((url or "").strip())
    content, content_type, final_url = safe_fetch(target)
    if "json" in content_type.lower():
        try:
            payload = json.loads(content.decode("utf-8", errors="replace"))
        except ValueError as exc:
            raise ProviderError("The URL returned JSON that could not be parsed.") from exc
        posting = _find_posting_in_json(payload)
        if posting is None:
            raise ProviderError("The URL did not contain a JobPosting record.")
        return _from_jsonld(posting, final_url=final_url)
    if len(content) == 0:
        raise ProviderError("The page returned no content.")
    soup = BeautifulSoup(content, "html.parser")
    posting = _find_posting_in_soup(soup)
    if posting is not None:
        return _from_jsonld(posting, final_url=final_url, soup=soup)
    return _from_page_metadata(soup, final_url=final_url)


def _jsonld_blocks(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    budget = _MAX_JSONLD_CHARS
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        budget -= len(raw)
        if budget < 0:
            break
        try:
            blocks.append(json.loads(raw))
        except ValueError:
            continue
        if len(blocks) >= _MAX_JSONLD_BLOCKS:
            break
    return blocks


def _find_posting_in_soup(soup: BeautifulSoup) -> dict[str, Any] | None:
    for block in _jsonld_blocks(soup):
        posting = _find_posting_in_json(block)
        if posting is not None:
            return posting
    return None


def _find_posting_in_json(value: Any, depth: int = 0) -> dict[str, Any] | None:
    if depth > 6:
        return None
    if isinstance(value, list):
        for item in value:
            found = _find_posting_in_json(item, depth + 1)
            if found is not None:
                return found
        return None
    if not isinstance(value, dict):
        return None
    types = value.get("@type")
    type_names = {str(entry).split("/")[-1] for entry in (types if isinstance(types, list) else [types]) if entry}
    if type_names & _JOB_TYPES:
        return value
    for key in ("@graph", "mainEntity", "itemListElement", "item"):
        if key in value:
            found = _find_posting_in_json(value[key], depth + 1)
            if found is not None:
                return found
    return None


def _location_text(value: Any) -> str:
    entries = value if isinstance(value, list) else [value]
    parts: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            parts.append(entry)
            continue
        if not isinstance(entry, dict):
            continue
        address = entry.get("address") if isinstance(entry.get("address"), dict) else entry
        segments = [
            address.get("addressLocality"),
            address.get("addressRegion"),
            address.get("addressCountry") if isinstance(address.get("addressCountry"), str) else (address.get("addressCountry") or {}).get("name") if isinstance(address.get("addressCountry"), dict) else None,
        ]
        text = ", ".join(str(segment) for segment in segments if segment)
        if text:
            parts.append(text)
    return clean_text("; ".join(dict.fromkeys(parts)), 200)


def _company_name(value: Any) -> str:
    if isinstance(value, dict):
        return clean_text(value.get("name") or value.get("legalName"), 200)
    return clean_text(value, 200)


def _employment_type(value: Any) -> str:
    entries = value if isinstance(value, list) else [value]
    labels = []
    for entry in entries:
        text = str(entry or "").replace("_", " ").strip()
        if text:
            labels.append(text.title())
    return clean_text(", ".join(dict.fromkeys(labels)), 80)


def _compensation(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    amount = value.get("value") if isinstance(value.get("value"), dict) else value
    minimum = amount.get("minValue") or amount.get("value")
    maximum = amount.get("maxValue")
    unit = str(amount.get("unitText") or "").lower()
    suffix = ""
    if unit in {"hour", "hourly", "h"}:
        suffix = "/hr"
    elif unit in {"day", "daily"}:
        suffix = "/day"
    elif unit in {"month", "monthly"}:
        suffix = "/mo"
    elif unit in {"year", "yearly", "annual"}:
        suffix = "/yr"
    currency = amount.get("currency") or value.get("currency")
    text = salary_range(minimum, maximum, str(currency).upper() if currency else None)
    return f"{text}{suffix}" if text else None


def _identifier(value: Any, fallback: str) -> str:
    if isinstance(value, dict):
        return clean_text(value.get("value") or value.get("name"), 180) or fallback
    text = clean_text(value, 180)
    return text or fallback


def _from_jsonld(posting: dict[str, Any], *, final_url: str, soup: BeautifulSoup | None = None) -> NormalizedJob:
    description = html_to_text(posting.get("description")) or _page_description(soup)
    title = clean_text(posting.get("title") or posting.get("name"), 200)
    if not title and soup is not None:
        title = _page_title(soup, final_url)
    location = _location_text(posting.get("jobLocation"))
    remote = str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    if not location and remote:
        location = "Remote"
    company = _company_name(posting.get("hiringOrganization")) or _page_site_name(soup, final_url)
    apply_url = safe_url(posting.get("url"), fallback=final_url)
    external_id = _identifier(posting.get("identifier"), apply_url or title)
    return make_job(
        provider="web",
        source_label=f"Web: {urlparse(final_url).netloc or 'imported'}",
        external_job_id=external_id,
        title=title or "Untitled role",
        company=company or "Unknown company",
        location=location or "Not specified",
        employment_type=_employment_type(posting.get("employmentType")),
        description=description,
        apply_url=apply_url or final_url,
        compensation=_compensation(posting.get("baseSalary") or posting.get("estimatedSalary")),
        is_remote=remote or "remote" in location.lower(),
        posted_at=posting.get("datePosted") or posting.get("dateModified"),
        raw_payload={"source_url": final_url, "direct_apply": posting.get("directApply")},
    )


def _page_title(soup: BeautifulSoup, final_url: str) -> str:
    for selector in (("meta", {"property": "og:title"}), ("meta", {"name": "twitter:title"})):
        tag = soup.find(*selector)
        if tag and tag.get("content"):
            return clean_text(tag["content"], 200)
    if soup.title and soup.title.string:
        return clean_text(soup.title.string, 200)
    heading = soup.find("h1")
    if heading:
        return clean_text(heading.get_text(" "), 200)
    return urlparse(final_url).netloc


def _page_site_name(soup: BeautifulSoup | None, final_url: str) -> str:
    if soup is not None:
        tag = soup.find("meta", attrs={"property": "og:site_name"})
        if tag and tag.get("content"):
            return clean_text(tag["content"], 200)
    host = urlparse(final_url).netloc
    return clean_text(host.removeprefix("www.").split(".")[0].replace("-", " ").title(), 200)


def _page_description(soup: BeautifulSoup | None) -> str:
    if soup is None:
        return ""
    tag = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    if tag and tag.get("content"):
        return clean_text(tag["content"], 2000)
    body = soup.find("main") or soup.find("article") or soup.body
    return clean_text(body.get_text("\n")) if body else ""


def _from_page_metadata(soup: BeautifulSoup, *, final_url: str) -> NormalizedJob:
    title = _page_title(soup, final_url)
    description = _page_description(soup)
    if len(description) < 40 and len(title) < 3:
        raise ProviderError("That page does not look like a job posting. Paste the direct posting URL.")
    return make_job(
        provider="web",
        source_label=f"Web: {urlparse(final_url).netloc}",
        external_job_id=final_url,
        title=re.sub(r"\s*[|\-–]\s*(careers?|jobs?).*$", "", title, flags=re.IGNORECASE).strip() or title,
        company=_page_site_name(soup, final_url),
        location=_guess_location(description) or "Not specified",
        employment_type=None,
        description=description or title,
        apply_url=final_url,
        is_remote="remote" in f"{title} {description}".lower(),
        posted_at=None,
        raw_payload={"source_url": final_url, "fallback": True},
    )


_LOCATION_PATTERN = re.compile(
    r"(?:location|based in|located in)\s*[:\-]\s*([A-Za-z][A-Za-z .,'\-/]{2,80})", re.IGNORECASE
)


def _guess_location(description: str) -> str | None:
    match = _LOCATION_PATTERN.search(description)
    if not match:
        return None
    return clean_text(match.group(1).strip(" .,-"), 120)
