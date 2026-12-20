import re
from dataclasses import dataclass, field
from typing import Any

from app.engine.skills import normalize_candidate_skills

STOPWORDS = {
    "a",
    "an",
    "and",
    "at",
    "for",
    "full",
    "in",
    "intern",
    "internship",
    "job",
    "of",
    "on",
    "or",
    "part",
    "position",
    "remote",
    "role",
    "the",
    "time",
    "to",
    "with",
    "senior",
    "junior",
    "lead",
    "staff",
    "principal",
    "head",
    "chief",
    "sr",
    "jr",
}

TITLE_SYNONYMS = {
    "analyst": "analysis",
    "analytics": "analysis",
    "analytical": "analysis",
    "engineer": "engineering",
    "engineering": "engineering",
    "developer": "development",
    "development": "development",
    "designer": "design",
    "design": "design",
    "manager": "management",
    "management": "management",
    "administrator": "administration",
    "administration": "administration",
    "scientist": "science",
    "science": "science",
    "consultant": "consulting",
    "consulting": "consulting",
    "specialist": "specialty",
    "coordinator": "coordination",
    "assistant": "support",
    "representative": "sales",
    "executive": "sales",
    "technician": "technical",
    "technical": "technical",
    "recruiter": "recruiting",
    "recruiting": "recruiting",
}


@dataclass
class ScoreComponent:
    name: str
    ratio: float
    weight: int
    points: float
    detail: str


@dataclass
class MatchResult:
    score: float
    breakdown: dict[str, Any]
    matched_required: list[str] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    matched_preferred: list[str] = field(default_factory=list)
    matched_skills: list[str] = field(default_factory=list)


def _title_tokens(value: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9+#. ]", " ", (value or "").lower().replace("&", " and "))
    tokens: set[str] = set()
    for raw in cleaned.split():
        token = raw.strip(".")
        if not token or token in STOPWORDS:
            continue
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("s") and not token.endswith("ss") and len(token) > 3:
            token = token[:-1]
        tokens.add(TITLE_SYNONYMS.get(token, token))
    return tokens


def title_similarity(candidate_role: str, job_title: str) -> tuple[float, str]:
    target = _title_tokens(candidate_role)
    title = _title_tokens(job_title)
    if not target or not title:
        return 0.5, "Not enough title information; neutral score applied."
    target_coverage = len(target & title) / len(target)
    title_coverage = len(target & title) / len(title)
    ratio = max(target_coverage, title_coverage)
    if candidate_role.strip().lower() in job_title.strip().lower():
        ratio = 1.0
    return min(ratio, 1.0), f"{len(target & title)} shared role keyword(s) between '{candidate_role}' and '{job_title}'."


YEAR_PATTERN = re.compile(r"(\d{1,2})\s*\+?\s*(?:to\s*\d{1,2}\s*)?(?:years?|yrs?)", re.IGNORECASE)
MIN_YEAR_PATTERN = re.compile(
    r"(?:minimum|at least|min\.?)\s*(?:of\s*)?(\d{1,2})\s*(?:years?|yrs?)",
    re.IGNORECASE,
)


def experience_fit(candidate_years: int, description: str) -> tuple[float, str]:
    matches = [int(value) for value in YEAR_PATTERN.findall(description or "")]
    matches += [int(value) for value in MIN_YEAR_PATTERN.findall(description or "")]
    required_years = max([value for value in matches if 1 <= value <= 30], default=0)
    if required_years == 0:
        return 0.7, f"No explicit minimum years found; {candidate_years} year(s) treated as neutral."
    if candidate_years >= required_years:
        return 1.0, f"{candidate_years} year(s) meets the stated {required_years}+ years."
    ratio = candidate_years / required_years if required_years else 0.0
    return round(ratio, 3), f"{candidate_years} year(s) against a stated {required_years}+ years."


def _location_tokens(value: str) -> set[str]:
    return {
        token
        for token in re.split(r"[^a-z0-9]+", (value or "").lower())
        if token and token not in {"the", "and", "of", "in", "at", "remote"}
    }


def location_fit(
    job_location: str,
    job_is_remote: bool,
    candidate_location: str | None,
    preferred_locations: list[str],
    remote_preference: str,
) -> tuple[float, str]:
    location = (job_location or "").lower()
    remote_job = job_is_remote or "remote" in location
    if remote_job:
        if remote_preference in {"remote", "any"}:
            return 1.0, "Remote role matches your remote preference."
        if remote_preference == "hybrid":
            return 0.9, "Remote role is compatible with a hybrid preference."
        return 0.4, "Remote role against an onsite-only preference."
    if not location or location in {"not specified", "unknown", "n/a"}:
        return 0.7, "Job location is not specified."
    job_tokens = _location_tokens(job_location)
    candidate_tokens = _location_tokens(candidate_location or "")
    for preferred in preferred_locations:
        candidate_tokens |= _location_tokens(preferred)
    if job_tokens & candidate_tokens:
        return 1.0, "Job location overlaps your location preferences."
    return 0.35, "Job location is outside your stated locations."


def compute_match(
    *,
    job_title: str,
    job_description: str,
    job_location: str,
    job_is_remote: bool,
    required_skills: list[str],
    preferred_skills: list[str],
    candidate_target_role: str,
    candidate_skills: list[str],
    candidate_years: int,
    candidate_location: str | None,
    candidate_preferred_locations: list[str],
    candidate_remote_preference: str,
) -> MatchResult:
    candidate_set = set(normalize_candidate_skills(candidate_skills))
    required = {skill for skill in required_skills if skill}
    preferred = {skill for skill in preferred_skills if skill}

    matched_required = sorted(required & candidate_set)
    missing_required = sorted(required - candidate_set)
    matched_preferred = sorted(preferred & candidate_set)

    components: list[ScoreComponent] = []

    if required:
        required_ratio = len(matched_required) / len(required)
        components.append(
            ScoreComponent(
                "required_skills",
                required_ratio,
                50,
                required_ratio * 50,
                f"{len(matched_required)} of {len(required)} required skills matched.",
            )
        )
    else:
        components.append(
            ScoreComponent("required_skills", 0.5, 20, 10.0, "No required skills could be parsed; neutral score applied.")
        )

    if preferred:
        preferred_ratio = len(matched_preferred) / len(preferred)
        components.append(
            ScoreComponent(
                "preferred_skills",
                preferred_ratio,
                15,
                preferred_ratio * 15,
                f"{len(matched_preferred)} of {len(preferred)} preferred skills matched.",
            )
        )

    title_ratio, title_detail = title_similarity(candidate_target_role, job_title)
    components.append(ScoreComponent("title", title_ratio, 15, title_ratio * 15, title_detail))

    exp_ratio, exp_detail = experience_fit(candidate_years, job_description)
    components.append(ScoreComponent("experience", exp_ratio, 10, exp_ratio * 10, exp_detail))

    loc_ratio, loc_detail = location_fit(
        job_location,
        job_is_remote,
        candidate_location,
        candidate_preferred_locations,
        candidate_remote_preference,
    )
    components.append(ScoreComponent("location", loc_ratio, 10, loc_ratio * 10, loc_detail))

    total_weight = sum(component.weight for component in components)
    raw_points = sum(component.points for component in components)
    score = round((raw_points / total_weight) * 100, 1) if total_weight else 0.0

    breakdown = {
        "components": [
            {
                "name": component.name,
                "ratio_pct": round(component.ratio * 100, 1),
                "weight": component.weight,
                "points": round(component.points, 2),
                "detail": component.detail,
            }
            for component in components
        ],
        "required_total": len(required),
        "required_matched": len(matched_required),
        "preferred_total": len(preferred),
        "preferred_matched": len(matched_preferred),
        "matched_required": matched_required,
        "missing_required": missing_required,
        "matched_preferred": matched_preferred,
    }

    return MatchResult(
        score=score,
        breakdown=breakdown,
        matched_required=matched_required,
        missing_required=missing_required,
        matched_preferred=matched_preferred,
        matched_skills=sorted(set(matched_required) | set(matched_preferred)),
    )
