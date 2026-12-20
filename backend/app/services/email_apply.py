import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from urllib.parse import urlparse

from app.core.config import settings

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}")
_CONTEXT_PATTERNS = (
    re.compile(
        r"(?:sending|send|emailing|email|e-mailing|e-mail|mailing|mail|forwarding|forward|sharing|share|submitting|submit)"
        r"[^.\n]{0,60}?\b(?:resumes?|résumés?|cvs?|applications?|profiles?|details)\b[^.\n]{0,80}?\b(?:to|at|on)\b[^.\n]{0,40}$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:resumes?|cvs?|applications?)\b[^.\n]{0,60}?"
        r"\b(?:send|sent|email|emailed|mail|mailed|forward|forwarded|share|shared|submit|submitted)\b"
        r"[^.\n]{0,40}?\b(?:to|at)\b[^.\n]{0,20}$",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:apply|applying)\b[^.\n]{0,50}?\b(?:email|e-mail|mail)\b[^.\n]{0,30}$", re.IGNORECASE),
)
_BLOCKED_LOCAL_PARTS = {
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "privacy",
    "legal",
    "abuse",
    "postmaster",
    "webmaster",
    "unsubscribe",
    "notifications",
    "newsletter",
}
_BLOCKED_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "domain.com",
    "yourdomain.com",
    "email.com",
    "test.com",
    "localhost",
}
_PREFERRED_LOCAL_PARTS = {
    "jobs",
    "job",
    "careers",
    "career",
    "hr",
    "humanresources",
    "recruiting",
    "recruitment",
    "recruit",
    "talent",
    "hiring",
    "apply",
    "applications",
    "resumes",
    "resume",
    "cv",
    "people",
    "join",
    "work",
    "opportunities",
}


@dataclass
class EmailOutcome:
    succeeded: bool
    confirmation_code: str | None
    message: str
    retryable: bool = False


def _valid_email(address: str) -> str | None:
    address = (address or "").strip().strip(".,;:()[]<>\"'").lower()
    if not address or len(address) > 254 or address.count("@") != 1:
        return None
    local, domain = address.split("@", 1)
    if not local or not domain or ".." in address or domain.startswith(".") or domain.endswith("."):
        return None
    if local in _BLOCKED_LOCAL_PARTS or domain in _BLOCKED_DOMAINS:
        return None
    if not _EMAIL_RE.fullmatch(address):
        return None
    return address


def extract_application_email(description: str | None, apply_url: str | None = None) -> str | None:
    """Find an application address only when the posting explicitly asks for one."""
    url = (apply_url or "").strip()
    if url.lower().startswith("mailto:"):
        address = _valid_email(urlparse(url).path.split("?")[0])
        if address:
            return address

    text = " ".join((description or "").split())
    if not text:
        return None
    matches: list[tuple[int, int, str]] = []
    for match in _EMAIL_RE.finditer(text):
        address = _valid_email(match.group(0))
        if not address:
            continue
        window = text[max(0, match.start() - 200) : match.start()]
        if not any(pattern.search(window) for pattern in _CONTEXT_PATTERNS):
            continue
        local = address.split("@", 1)[0].replace("-", "").replace("_", "").replace(".", "")
        matches.append((1 if local in _PREFERRED_LOCAL_PARTS else 0, -match.start(), address))
    if not matches:
        return None
    return max(matches)[2]


def _clean_header(value: str | None, limit: int = 180) -> str:
    return " ".join(str(value or "").split())[:limit]


def send_application_email(
    *,
    to_email: str,
    job_title: str,
    company: str,
    candidate_name: str,
    candidate_email: str,
    candidate_phone: str | None,
    candidate_location: str | None,
    job_url: str | None,
    cover_letter: str,
    resume_bytes: bytes,
    resume_filename: str,
    cover_bytes: bytes | None,
    cover_filename: str,
) -> EmailOutcome:
    if not settings.smtp_configured:
        return EmailOutcome(
            False,
            None,
            "SMTP is not configured. Set SMTP_HOST and SMTP_FROM (or SMTP_USERNAME) before sending email applications.",
        )

    from_address = (settings.smtp_from or settings.smtp_username).strip()
    display_name = _clean_header(candidate_name, 120)
    message = EmailMessage()
    message["From"] = formataddr((display_name, from_address))
    message["To"] = to_email
    message["Reply-To"] = formataddr((display_name, candidate_email))
    message["Subject"] = (
        f"Application: {_clean_header(job_title)} at {_clean_header(company)} - {display_name}"
    )
    message_id = make_msgid(domain=from_address.split("@")[-1] or "autojob.local")
    message["Message-ID"] = message_id

    contact_lines = [candidate_name, candidate_email]
    if candidate_phone:
        contact_lines.append(candidate_phone)
    if candidate_location:
        contact_lines.append(candidate_location)
    body = (cover_letter or "").strip()
    body = f"{body}\n\n{chr(10).join(contact_lines)}".strip()
    if job_url:
        body = f"{body}\n\nPosting: {job_url}"
    message.set_content(body)

    message.add_attachment(resume_bytes, maintype="application", subtype="pdf", filename=resume_filename)
    if cover_bytes:
        message.add_attachment(cover_bytes, maintype="application", subtype="pdf", filename=cover_filename)

    try:
        context = ssl.create_default_context()
        if settings.smtp_ssl:
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=context,
            )
        else:
            server = smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            )
        with server:
            server.ehlo()
            if not settings.smtp_ssl and settings.smtp_starttls:
                server.starttls(context=context)
                server.ehlo()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message, from_addr=from_address, to_addrs=[to_email])
    except smtplib.SMTPAuthenticationError:
        return EmailOutcome(False, None, "SMTP authentication failed. Check SMTP_USERNAME and SMTP_PASSWORD.")
    except smtplib.SMTPRecipientsRefused:
        return EmailOutcome(False, None, f"The employer's mail server rejected {to_email}. Apply with the packet instead.")
    except (smtplib.SMTPException, OSError) as exc:
        return EmailOutcome(False, None, f"Email delivery failed: {exc}. It will be retried.", retryable=True)

    return EmailOutcome(True, message_id, f"Application email sent to {to_email}.")
