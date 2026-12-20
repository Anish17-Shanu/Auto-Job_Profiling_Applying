from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.providers.base import NormalizedJob, ProviderAuthError, ProviderError


@dataclass
class DirectApplyOutcome:
    succeeded: bool
    confirmation_code: str | None
    message: str
    retryable: bool = False


@dataclass
class AssistedAdapter:
    key: str
    label: str
    hint: str


_ATS_MATCHERS: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (
        ("greenhouse.io", "boards.greenhouse.io", "job-boards.greenhouse.io"),
        "greenhouse",
        "Greenhouse",
        "Open the Greenhouse application form. Upload the tailored resume and cover letter PDF, answer the employer questions, and submit.",
    ),
    (
        ("lever.co", "jobs.lever.co"),
        "lever",
        "Lever",
        "Open the Lever application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("ashbyhq.com", "jobs.ashbyhq.com"),
        "ashby",
        "Ashby",
        "Open the Ashby application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("workable.com", "apply.workable.com"),
        "workable",
        "Workable",
        "Open the Workable application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("smartrecruiters.com", "jobs.smartrecruiters.com"),
        "smartrecruiters",
        "SmartRecruiters",
        "Open the SmartRecruiters application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("recruitee.com",),
        "recruitee",
        "Recruitee",
        "Open the Recruitee application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("myworkdayjobs.com", "workday.com", "wd1.myworkday", "wd3.myworkday", "wd5.myworkday"),
        "workday",
        "Workday",
        "Workday requires an account. Create or sign in, upload the tailored resume, and complete the multi-step form.",
    ),
    (
        ("icims.com",),
        "icims",
        "iCIMS",
        "iCIMS requires an account. Create or sign in, upload the tailored resume, and complete the form.",
    ),
    (
        ("taleo.net",),
        "taleo",
        "Taleo",
        "Taleo requires an account. Create or sign in, upload the tailored resume, and complete the form.",
    ),
    (
        ("successfactors.com", "sapsf.com", "jobs.sap.com"),
        "successfactors",
        "SAP SuccessFactors",
        "SuccessFactors requires an account. Create or sign in, upload the tailored resume, and complete the form.",
    ),
    (
        ("bamboohr.com",),
        "bamboohr",
        "BambooHR",
        "Open the BambooHR application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("jobvite.com",),
        "jobvite",
        "Jobvite",
        "Open the Jobvite application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("breezy.hr",),
        "breezy",
        "Breezy HR",
        "Open the Breezy application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("teamtailor.com",),
        "teamtailor",
        "Teamtailor",
        "Open the Teamtailor application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("personio.com", "personio.de"),
        "personio",
        "Personio",
        "Open the Personio application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("jazzhr.com", "applytojob.com"),
        "jazzhr",
        "JazzHR",
        "Open the JazzHR application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("pinpointhq.com",),
        "pinpoint",
        "Pinpoint",
        "Open the Pinpoint application form. Upload the tailored resume PDF and paste the cover letter, then submit.",
    ),
    (
        ("linkedin.com",),
        "linkedin",
        "LinkedIn",
        "LinkedIn Easy Apply requires you to be signed in. Download the packet and apply from the LinkedIn posting.",
    ),
    (
        ("indeed.com",),
        "indeed",
        "Indeed",
        "Indeed requires you to be signed in. Download the packet and apply from the Indeed posting.",
    ),
    (
        ("glassdoor.com",),
        "glassdoor",
        "Glassdoor",
        "Glassdoor redirects to the employer site. Download the packet and apply from the posting.",
    ),
    (
        ("ziprecruiter.com",),
        "ziprecruiter",
        "ZipRecruiter",
        "ZipRecruiter requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("dice.com",),
        "dice",
        "Dice",
        "Dice requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("monster.com",),
        "monster",
        "Monster",
        "Monster requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("wellfound.com", "angel.co"),
        "wellfound",
        "Wellfound",
        "Wellfound requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("naukri.com",),
        "naukri",
        "Naukri",
        "Naukri requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("internshala.com",),
        "internshala",
        "Internshala",
        "Internshala requires you to be signed in. Download the packet and apply from the posting.",
    ),
    (
        ("usajobs.gov",),
        "usajobs",
        "USAJOBS",
        "USAJOBS requires a federal account. Download the packet and complete the official application.",
    ),
)


def detect_assisted_adapter(provider: str, apply_url: str) -> AssistedAdapter:
    host = (urlparse(apply_url or "").hostname or "").lower()
    for domains, key, label, hint in _ATS_MATCHERS:
        if any(host == domain or host.endswith(f".{domain}") for domain in domains):
            return AssistedAdapter(key=key, label=label, hint=hint)
    if provider in {"greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters"}:
        return AssistedAdapter(
            key=provider,
            label=provider.title(),
            hint="Open the employer application page. Upload the tailored resume PDF and paste the cover letter, then submit.",
        )
    return AssistedAdapter(
        key="generic",
        label="Employer site",
        hint="Open the employer application page. Upload the tailored resume PDF and paste the cover letter, then submit.",
    )


def greenhouse_direct_apply(
    *,
    board_token: str,
    api_key: str,
    job: NormalizedJob,
    first_name: str,
    last_name: str,
    email: str,
    phone: str | None,
    location: str | None,
    resume_bytes: bytes,
    resume_filename: str,
    cover_bytes: bytes | None,
    cover_filename: str,
    cover_letter_text: str,
) -> DirectApplyOutcome:
    if not board_token or not api_key:
        raise ProviderAuthError("This Greenhouse source is missing its board token or API key.")
    url = f"{settings.greenhouse_api_base.rstrip('/')}/v1/boards/{board_token}/jobs/{job.external_job_id}"
    data = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "phone": phone or "",
        "location": location or "",
        "cover_letter_text": cover_letter_text[:20_000],
    }
    files: dict[str, tuple[str, bytes, str]] = {
        "resume": (resume_filename, resume_bytes, "application/pdf"),
    }
    if cover_bytes:
        files["cover_letter"] = (cover_filename, cover_bytes, "application/pdf")
    try:
        with httpx.Client(timeout=40) as client:
            response = client.post(
                url,
                data={key: value for key, value in data.items() if value},
                files=files,
                auth=(api_key, ""),
                headers={"Accept": "application/json"},
            )
    except httpx.TimeoutException:
        return DirectApplyOutcome(False, None, "The Greenhouse API timed out.", retryable=True)
    except httpx.HTTPError as exc:
        raise ProviderError("The Greenhouse API could not be reached.") from exc

    if response.status_code in {200, 201}:
        code: str | None = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                code = str(payload.get("id") or payload.get("application_id") or "") or None
        except ValueError:
            code = None
        return DirectApplyOutcome(True, code, "Greenhouse accepted the application.")
    if response.status_code in {401, 403}:
        return DirectApplyOutcome(False, None, "Greenhouse rejected the board API key. Update the source credentials.")
    if response.status_code == 429:
        return DirectApplyOutcome(False, None, "Greenhouse rate-limited this submission. It will be retried.", retryable=True)
    if response.status_code >= 500:
        return DirectApplyOutcome(False, None, "Greenhouse had a server error. It will be retried.", retryable=True)
    return DirectApplyOutcome(
        False,
        None,
        "Greenhouse rejected the application. The posting may require custom questions; apply manually with the packet.",
    )


def split_name(full_name: str) -> tuple[str, str]:
    parts = [part for part in (full_name or "").strip().split(" ") if part]
    if not parts:
        return "Candidate", "Candidate"
    if len(parts) == 1:
        return parts[0], parts[0]
    return parts[0][:80], " ".join(parts[1:])[:80]
