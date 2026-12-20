import pytest

from app.engine.matching import compute_match
from app.engine.rendering import render_cover_letter_pdf, render_resume_pdf
from app.engine.skills import extract_job_skills, normalize_candidate_skills
from app.engine.tailoring import ResumeSection, TailoredResume
from app.providers.apply import detect_assisted_adapter, split_name
from app.providers.base import ProviderError, fingerprint, make_job
from app.providers.url_safety import validate_public_url


def _score(**overrides):
    values = {
        "job_title": "Backend Engineer",
        "job_description": "Requires Python, FastAPI, SQL. 3+ years of experience.",
        "job_location": "Remote",
        "job_is_remote": True,
        "required_skills": ["Python", "FastAPI", "SQL"],
        "preferred_skills": ["Docker"],
        "candidate_target_role": "Backend Engineer",
        "candidate_skills": ["Python", "FastAPI", "SQL", "Docker"],
        "candidate_years": 4,
        "candidate_location": "Bengaluru",
        "candidate_preferred_locations": ["Remote"],
        "candidate_remote_preference": "any",
    }
    values.update(overrides)
    return compute_match(**values)


def test_match_score_rewards_full_overlap():
    result = _score()
    assert result.score >= 85
    assert result.breakdown["required_matched"] == 3
    assert result.breakdown["missing_required"] == []
    assert result.breakdown["preferred_matched"] == 1


def test_match_score_penalises_missing_required_skills():
    strong = _score()
    weak = _score(candidate_skills=["Python"], candidate_years=0)
    assert weak.score < strong.score
    assert set(weak.breakdown["missing_required"]) == {"FastAPI", "SQL"}


def test_match_handles_unparsed_required_skills_neutrally():
    result = _score(required_skills=[], preferred_skills=[])
    assert "required_skills" in [component["name"] for component in result.breakdown["components"]]
    assert 0 <= result.score <= 100


def test_extract_job_skills_uses_headings():
    description = (
        "Requirements\n"
        "- Strong Python and FastAPI experience\n"
        "- Working knowledge of SQL\n"
        "Nice to have\n"
        "- Docker and Kubernetes\n"
    )
    extracted = extract_job_skills(description, "Backend Engineer")
    assert {"Python", "FastAPI", "SQL"} <= set(extracted.required)
    assert {"Docker", "Kubernetes"} & set(extracted.preferred)
    assert not ({"Docker", "Kubernetes"} & set(extracted.required))


def test_normalize_candidate_skills_deduplicates_aliases():
    normalized = normalize_candidate_skills(["python", "Python", "py", "fastapi"])
    assert normalized.count("Python") == 1
    assert "FastAPI" in normalized


def test_fingerprint_is_stable_and_normalised():
    first = fingerprint("Acme  Inc", "Backend Engineer", "Remote", "Full-time")
    second = fingerprint("acme inc", "backend engineer ", "remote", "full-time")
    assert first == second


def test_detect_assisted_adapter_matches_subdomains():
    adapter = detect_assisted_adapter("lever", "https://jobs.lever.co/acme/123")
    assert adapter.key == "lever"

    adapter = detect_assisted_adapter("url", "https://jobs.eu.lever.co/acme/123")
    assert adapter.key == "lever"

    adapter = detect_assisted_adapter("url", "https://apply.workable.com/acme/j/123")
    assert adapter.key == "workable"

    adapter = detect_assisted_adapter("url", "https://careers.example.com/jobs/1")
    assert adapter.key == "generic"


def test_detect_assisted_adapter_falls_back_to_provider():
    adapter = detect_assisted_adapter("greenhouse", "")
    assert adapter.key == "greenhouse"


def test_split_name_handles_single_and_multiple_names():
    assert split_name("Anish Kumar") == ("Anish", "Kumar")
    assert split_name("Cher") == ("Cher", "Cher")
    assert split_name("") == ("Candidate", "Candidate")


def test_validate_public_url_blocks_internal_addresses():
    for url in (
        "http://127.0.0.1/",
        "http://10.0.0.5/job",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://user:pass@example.com/job",
        "ftp://example.com/job",
    ):
        with pytest.raises(ProviderError):
            validate_public_url(url)


def test_pdf_rendering_sanitises_unicode():
    resume = TailoredResume(
        full_name="Anish Kumar",
        headline="Backend Engineer",
        contact_line="anish@example.com",
        summary="Engineer who ships — with “quotes” and 日本語 characters.",
        skills_line="Python, FastAPI",
        sections=[ResumeSection("Experience", ["- Built APIs with Python and FastAPI — reliably."])],
        matched_skills=["Python", "FastAPI"],
        missing_skills=[],
        fit_summary="Strong fit.",
        change_summary="Reordered bullets.",
        cover_letter="Dear Hiring Manager,\n\nI build reliable APIs with Python.\n\nSincerely,\nAnish",
    )
    pdf = render_resume_pdf(resume)
    assert pdf.startswith(b"%PDF-")
    cover = render_cover_letter_pdf(resume.cover_letter, resume.full_name)
    assert cover.startswith(b"%PDF-")


def test_make_job_normalises_payload():
    job = make_job(
        provider="remotive",
        source_label="Remotive",
        external_job_id=None,
        title="  Senior  Backend   Engineer ",
        company="   ",
        location=None,
        employment_type="Full-time",
        description="<p>Hello</p>",
        apply_url="javascript:alert(1)",
    )
    assert job.title == "Senior Backend Engineer"
    assert job.company
    assert job.apply_url == ""
    assert job.external_job_id
