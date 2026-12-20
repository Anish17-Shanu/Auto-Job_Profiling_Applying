import re
from io import BytesIO
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.engine.skills import detect_skills_in_text
from app.providers.base import clean_text

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

PHONE_PATTERN = re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{2,4}")
YEARS_PATTERN = re.compile(r"(\d{1,2})\s*\+?\s*years?", re.IGNORECASE)
LINK_PATTERN = re.compile(r"https?://[^\s)>\]]+", re.IGNORECASE)
EMAIL_IN_TEXT = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class ResumeParseError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    extension = Path(filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ResumeParseError("Upload a PDF, DOCX, TXT, or Markdown resume.")
    if not data:
        raise ResumeParseError("The uploaded file is empty.")
    if extension == ".pdf":
        text = _pdf_text(data)
    elif extension == ".docx":
        text = _docx_text(data)
    else:
        text = data.decode("utf-8", errors="replace")
    text = clean_text(text, 100_000)
    if len(text) < 40:
        raise ResumeParseError("No selectable text was found. Export the resume as a text-based PDF or DOCX.")
    return text


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:  # pypdf raises several parser-specific errors
        raise ResumeParseError("The PDF could not be read.") from exc
    if reader.is_encrypted:
        raise ResumeParseError("Password-protected PDFs are not supported.")
    pages = []
    for page in reader.pages[:40]:
        pages.append(page.extract_text() or "")
    return "\n".join(pages)


def _docx_text(data: bytes) -> str:
    try:
        document = Document(BytesIO(data))
    except Exception as exc:
        raise ResumeParseError("The DOCX file could not be read.") from exc
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def summarize_resume(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    skills = detect_skills_in_text(text)[:40]
    years = [int(value) for value in YEARS_PATTERN.findall(text) if 0 < int(value) <= 50]
    links: dict[str, str] = {}
    for url in LINK_PATTERN.findall(text):
        lowered = url.lower()
        if "linkedin.com" in lowered and "linkedin" not in links:
            links["linkedin"] = url[:500]
        elif "github.com" in lowered and "github" not in links:
            links["github"] = url[:500]
    email_match = EMAIL_IN_TEXT.search(text)
    phone_match = PHONE_PATTERN.search(text)
    headline = ""
    for line in lines[:12]:
        lowered = line.lower()
        if "@" in line or len(line) > 90 or lowered.startswith(("http", "linkedin", "github")):
            continue
        if any(keyword in lowered for keyword in ("engineer", "developer", "analyst", "designer", "manager", "scientist", "consultant", "specialist", "architect", "administrator")):
            headline = line[:200]
            break
    return {
        "resume_text": text,
        "skills": skills,
        "years_experience": max(years, default=None),
        "email": email_match.group(0) if email_match else None,
        "phone": clean_text(phone_match.group(0), 50) if phone_match else None,
        "links": links,
        "headline": headline,
        "preview": "\n".join(lines[:25])[:1500],
    }
