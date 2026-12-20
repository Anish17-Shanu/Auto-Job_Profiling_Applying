import smtplib

import pytest

from app.core.config import settings
from app.services import email_apply


@pytest.mark.parametrize(
    ("description", "url", "expected"),
    [
        ("Interested candidates can send their resumes to hr@acme.com.", "", "hr@acme.com"),
        ("Please email your CV to Careers@Acme.com.", "", "careers@acme.com"),
        ("Applications can be sent to talent@acme.com.", "", "talent@acme.com"),
        ("To apply, email jobs@acme.com", "", "jobs@acme.com"),
        ("Share your resume at hiring@acme.com", "", "hiring@acme.com"),
        ("Contact support@acme.com for questions.", "", None),
        ("Do not reply to noreply@acme.com", "", None),
        ("Send your resume to candidates@example.com", "", None),
        ("Apply through our portal at https://acme.com/jobs/1", "", None),
        ("", "mailto:jobs@acme.com?subject=Application", "jobs@acme.com"),
    ],
)
def test_extract_application_email(description, url, expected):
    assert email_apply.extract_application_email(description, url) == expected


class FakeSMTP:
    sent: list[dict] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        return None

    def starttls(self, context=None):
        return None

    def login(self, username, password):
        return None

    def send_message(self, message, from_addr=None, to_addrs=None):
        FakeSMTP.sent.append({"message": message, "from": from_addr, "to": to_addrs})


def test_send_application_email_builds_attachments(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(email_apply.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_from", "jobs@autojob.test")
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(settings, "smtp_ssl", False)
    monkeypatch.setattr(settings, "smtp_starttls", True)

    outcome = email_apply.send_application_email(
        to_email="careers@acme.com",
        job_title="Backend Engineer",
        company="Acme",
        candidate_name="Anish Kumar",
        candidate_email="anish@example.com",
        candidate_phone="+1 555 0100",
        candidate_location="Bengaluru",
        job_url="https://acme.com/jobs/1",
        cover_letter="Dear hiring team, I am interested in this role.",
        resume_bytes=b"%PDF-1.4 resume",
        resume_filename="resume.pdf",
        cover_bytes=b"%PDF-1.4 cover",
        cover_filename="cover-letter.pdf",
    )

    assert outcome.succeeded is True
    assert outcome.confirmation_code
    assert len(FakeSMTP.sent) == 1
    message = FakeSMTP.sent[0]["message"]
    assert message["To"] == "careers@acme.com"
    assert "anish@example.com" in message["Reply-To"]
    assert "Backend Engineer" in message["Subject"]
    attachments = [part for part in message.iter_attachments()]
    assert len(attachments) == 2
    assert "I am interested" in message.get_body().get_content()


def test_send_application_email_requires_smtp(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")

    outcome = email_apply.send_application_email(
        to_email="careers@acme.com",
        job_title="Backend Engineer",
        company="Acme",
        candidate_name="Anish Kumar",
        candidate_email="anish@example.com",
        candidate_phone=None,
        candidate_location=None,
        job_url=None,
        cover_letter="Hello",
        resume_bytes=b"pdf",
        resume_filename="resume.pdf",
        cover_bytes=None,
        cover_filename="cover-letter.pdf",
    )

    assert outcome.succeeded is False
    assert outcome.retryable is False
    assert "SMTP" in outcome.message


def test_send_application_email_auth_failure(monkeypatch):
    class FailingSMTP(FakeSMTP):
        def send_message(self, message, from_addr=None, to_addrs=None):
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    monkeypatch.setattr(email_apply.smtplib, "SMTP", FailingSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_from", "jobs@autojob.test")
    monkeypatch.setattr(settings, "smtp_ssl", False)

    outcome = email_apply.send_application_email(
        to_email="careers@acme.com",
        job_title="Backend Engineer",
        company="Acme",
        candidate_name="Anish Kumar",
        candidate_email="anish@example.com",
        candidate_phone=None,
        candidate_location=None,
        job_url=None,
        cover_letter="Hello",
        resume_bytes=b"pdf",
        resume_filename="resume.pdf",
        cover_bytes=None,
        cover_filename="cover-letter.pdf",
    )

    assert outcome.succeeded is False
    assert outcome.retryable is False
    assert "authentication" in outcome.message.lower()
