import re
from dataclasses import dataclass, field

from app.engine.matching import MatchResult
from app.engine.skills import detect_skills_in_text, normalize_candidate_skills

HEADING_MAP = {
    "professional summary": "summary",
    "summary": "summary",
    "profile": "summary",
    "objective": "summary",
    "about": "summary",
    "about me": "summary",
    "work experience": "experience",
    "professional experience": "experience",
    "experience": "experience",
    "employment history": "experience",
    "employment": "experience",
    "work history": "experience",
    "education": "education",
    "academic background": "education",
    "skills": "skills",
    "core skills": "skills",
    "technical skills": "skills",
    "technologies": "skills",
    "projects": "projects",
    "selected projects": "projects",
    "certifications": "certifications",
    "certificates": "certifications",
    "licenses": "certifications",
    "awards": "awards",
    "honors": "awards",
    "publications": "publications",
    "research": "publications",
    "languages": "languages",
    "volunteer": "volunteer",
    "volunteering": "volunteer",
    "additional information": "additional",
    "interests": "additional",
}

SECTION_TITLES = {
    "experience": "EXPERIENCE",
    "education": "EDUCATION",
    "projects": "PROJECTS",
    "certifications": "CERTIFICATIONS",
    "awards": "AWARDS",
    "publications": "PUBLICATIONS",
    "languages": "LANGUAGES",
    "volunteer": "VOLUNTEER",
    "additional": "ADDITIONAL",
    "background": "EXPERIENCE & BACKGROUND",
}

BULLET_PATTERN = re.compile(r"^\s*(?:[-*•●▪◦]|\d+[.)])\s+")


@dataclass
class ResumeSection:
    heading: str
    lines: list[str]


@dataclass
class TailoredResume:
    full_name: str
    headline: str
    contact_line: str
    summary: str
    skills_line: str
    sections: list[ResumeSection] = field(default_factory=list)
    cover_letter: str = ""
    fit_summary: str = ""
    change_summary: str = ""
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)

    def plain_text(self) -> str:
        parts = [self.full_name, self.headline, self.contact_line, "", "PROFESSIONAL SUMMARY", self.summary, "", "CORE SKILLS", self.skills_line]
        for section in self.sections:
            parts.extend(["", section.heading])
            parts.extend(section.lines)
        return "\n".join(part for part in parts if part is not None).strip() + "\n"


def _normalize_heading(line: str) -> str | None:
    candidate = line.strip().strip(":").lower()
    if not candidate or len(candidate) > 60:
        return None
    if candidate in HEADING_MAP:
        return HEADING_MAP[candidate]
    if candidate.isupper() and len(candidate.split()) <= 4:
        return HEADING_MAP.get(candidate.lower())
    return None


def parse_resume(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = "background"
    for raw_line in (text or "").replace("\r\n", "\n").splitlines():
        line = raw_line.rstrip()
        heading = _normalize_heading(line)
        if heading:
            current = heading
            sections.setdefault(current, [])
            continue
        if line.strip():
            sections.setdefault(current, []).append(line.strip())
    return sections


def _relevance(line: str, target_skills: set[str]) -> int:
    return len(set(detect_skills_in_text(line)) & target_skills)


def _reorder_bullets(lines: list[str], target_skills: set[str]) -> tuple[list[str], int]:
    reordered = 0
    result: list[str] = []
    block: list[str] = []

    def flush() -> None:
        nonlocal reordered
        if not block:
            return
        if len(block) > 1:
            scored = [(index, _relevance(line, target_skills), line) for index, line in enumerate(block)]
            ordered = sorted(scored, key=lambda item: (-item[1], item[0]))
            if [item[2] for item in ordered] != block:
                reordered += 1
            result.extend(item[2] for item in ordered)
        else:
            result.append(block[0])
        block.clear()

    for line in lines:
        if BULLET_PATTERN.match(line):
            block.append(line)
        else:
            flush()
            result.append(line)
    flush()
    return result, reordered


def _top_skills(skills: list[str], limit: int) -> str:
    return ", ".join(skills[:limit])


def build_tailored_resume(candidate, job, match: MatchResult) -> TailoredResume:
    candidate_skills = normalize_candidate_skills(list(candidate.skills or []))
    matched = match.matched_skills
    target_skills = set(match.matched_required) | set(match.matched_preferred) | set(job.required_skills or [])

    sections_raw = parse_resume(candidate.resume_text or "")
    sections: list[ResumeSection] = []
    reordered_blocks = 0
    for key, lines in sections_raw.items():
        if key in {"summary", "skills"}:
            continue
        if key == "background" and not lines:
            continue
        reordered, count = _reorder_bullets(lines, target_skills)
        reordered_blocks += count
        sections.append(ResumeSection(heading=SECTION_TITLES.get(key, key.upper()), lines=reordered))

    if not sections and candidate.resume_text.strip():
        reordered, count = _reorder_bullets([line.strip() for line in candidate.resume_text.splitlines() if line.strip()], target_skills)
        reordered_blocks += count
        sections.append(ResumeSection(heading="EXPERIENCE & BACKGROUND", lines=reordered))

    contact_bits = [candidate.email]
    if candidate.phone:
        contact_bits.append(candidate.phone)
    if candidate.location:
        contact_bits.append(candidate.location)
    for value in (candidate.links or {}).values():
        if value:
            contact_bits.append(value)

    summary_base = (candidate.summary or "").strip().rstrip(".")
    if len(summary_base) > 700:
        summary_base = summary_base[:697].rstrip() + "..."
    if matched:
        targeting = (
            f" Targeting {job.title} at {job.company}, with demonstrated strengths in {_top_skills(matched, 5)}."
        )
    else:
        transferable = candidate_skills[:5] or ["transferable delivery experience"]
        targeting = f" Targeting {job.title} at {job.company}, bringing {candidate.years_experience} years of experience and a foundation in {_top_skills(transferable, 5)}."
    summary = f"{summary_base}.{targeting}" if summary_base else targeting.strip()

    priority = list(dict.fromkeys(matched + candidate_skills))
    skills_line = " · ".join(priority[:30]) if priority else "Skills not provided"

    required_total = len(job.required_skills or [])
    matched_required = len(match.matched_required)
    pct = round((matched_required / required_total) * 100, 1) if required_total else 0.0
    fit_summary = (
        f"{matched_required} of {required_total or 0} required skills matched ({pct}%). "
        f"Strongest overlap: {_top_skills(match.matched_skills, 6) or 'title and experience level'}. "
        f"Gaps: {_top_skills(match.missing_required, 6) or 'none identified'}."
    )
    change_summary = (
        f"Prioritized {len(matched)} matched skill(s) and reordered {reordered_blocks} experience block(s) to lead with "
        f"job-relevant evidence. No employers, dates, titles, or achievements were added or altered."
    )

    cover_letter = _build_cover_letter(candidate, job, match, candidate_skills)
    headline = candidate.headline or candidate.target_role

    return TailoredResume(
        full_name=candidate.full_name,
        headline=headline,
        contact_line=" · ".join(contact_bits),
        summary=summary,
        skills_line=skills_line,
        sections=sections,
        cover_letter=cover_letter,
        fit_summary=fit_summary,
        change_summary=change_summary,
        matched_skills=matched,
        missing_skills=match.missing_required,
    )


def _build_cover_letter(candidate, job, match: MatchResult, candidate_skills: list[str]) -> str:
    strengths = match.matched_skills[:4] or candidate_skills[:4] or ["relevant delivery experience"]
    role_focus = (job.required_skills or [])[:3] or [job.title]
    summary_line = (candidate.summary or "").strip().split(". ")[0].strip().rstrip(".")
    paragraphs = [
        "Dear Hiring Team,",
        (
            f"I am writing to apply for the {job.title} role at {job.company}. "
            f"With {candidate.years_experience} years of experience as a {candidate.target_role.lower()}, "
            f"I bring hands-on work in {_top_skills(strengths, 4)}."
        ),
    ]
    if summary_line:
        paragraphs.append(f"{summary_line}.")
    paragraphs.append(
        f"The role's emphasis on {_top_skills(role_focus, 3)} aligns directly with my background, "
        f"and I would welcome the opportunity to discuss how I can contribute to {job.company}."
    )
    contact = candidate.email
    if candidate.phone:
        contact += f" | {candidate.phone}"
    paragraphs.append(f"Sincerely,\n{candidate.full_name}\n{contact}")
    return "\n\n".join(paragraphs) + "\n"
