import io
import json
import zipfile
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.database import utcnow
from app.engine.rendering import render_cover_letter_docx, render_cover_letter_pdf
from app.models.entities import (
    ApplicationEvent,
    ApplicationStatus,
    ApplicationTarget,
    ApplyMode,
    ExternalJob,
    JobSource,
    JobType,
    MatchRun,
    ResumeVersion,
)
from app.providers.apply import (
    detect_assisted_adapter,
    greenhouse_direct_apply,
    split_name,
)
from app.providers.base import NormalizedJob, ProviderError
from app.services import audit, queue_service, storage
from app.services.email_apply import extract_application_email, send_application_email
from app.services.errors import ConflictError, NotFoundError, ValidationError
from app.services.source_service import load_credentials


class RetryableSubmissionError(Exception):
    pass


def _event(db: Session, target: ApplicationTarget, status: str, message: str | None = None) -> None:
    db.add(ApplicationEvent(target_id=target.id, status=status, message=(message or "")[:2000] or None))


def get_target(db: Session, org_id: int, target_id: int) -> ApplicationTarget:
    target = db.scalar(
        select(ApplicationTarget)
        .where(ApplicationTarget.id == target_id, ApplicationTarget.organization_id == org_id)
        .options(
            selectinload(ApplicationTarget.external_job),
            selectinload(ApplicationTarget.events),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.candidate_profile),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.resume_version),
        )
    )
    if target is None:
        raise NotFoundError("Application target not found.")
    return target


def list_targets(
    db: Session,
    org_id: int,
    *,
    status: str | None = None,
    candidate_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ApplicationTarget], int]:
    stmt = select(ApplicationTarget).where(ApplicationTarget.organization_id == org_id)
    count_stmt = select(func.count(ApplicationTarget.id)).where(ApplicationTarget.organization_id == org_id)
    if status:
        try:
            target_status = ApplicationStatus(status)
        except ValueError as exc:
            raise ValidationError("Unknown application status filter.") from exc
        stmt = stmt.where(ApplicationTarget.status == target_status)
        count_stmt = count_stmt.where(ApplicationTarget.status == target_status)
    if candidate_id:
        stmt = stmt.join(MatchRun, ApplicationTarget.match_run_id == MatchRun.id).where(
            MatchRun.candidate_profile_id == candidate_id
        )
        count_stmt = count_stmt.join(MatchRun, ApplicationTarget.match_run_id == MatchRun.id).where(
            MatchRun.candidate_profile_id == candidate_id
        )
    total = int(db.scalar(count_stmt) or 0)
    targets = list(
        db.scalars(
            stmt.options(
                selectinload(ApplicationTarget.external_job),
                selectinload(ApplicationTarget.events),
                selectinload(ApplicationTarget.match_run).selectinload(MatchRun.candidate_profile),
                selectinload(ApplicationTarget.match_run).selectinload(MatchRun.resume_version),
            )
            .order_by(ApplicationTarget.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return targets, total


def prepare_targets(db: Session, org_id: int, user_id: int, match_ids: list[int]) -> list[ApplicationTarget]:
    if not match_ids:
        raise ValidationError("Select at least one approved match.")
    matches = list(
        db.scalars(
            select(MatchRun)
            .where(MatchRun.organization_id == org_id, MatchRun.id.in_(match_ids[:100]))
            .options(
                selectinload(MatchRun.candidate_profile),
                selectinload(MatchRun.external_job).selectinload(ExternalJob.source),
                selectinload(MatchRun.resume_version),
                selectinload(MatchRun.application_target),
            )
        ).all()
    )
    if not matches:
        raise NotFoundError("No matching match runs were found.")
    created: list[ApplicationTarget] = []
    for match in matches:
        resume = match.resume_version
        if resume is None or not resume.approved:
            raise ValidationError("Approve every tailored resume before preparing applications.")
        if match.application_target is not None:
            created.append(match.application_target)
            continue
        job = match.external_job
        source = job.source
        direct = (
            job.provider == "greenhouse"
            and source is not None
            and source.provider == "greenhouse"
            and source.supports_direct_apply
            and bool(source.credentials_encrypted)
            and bool((source.config or {}).get("board_token"))
        )
        adapter = detect_assisted_adapter(job.provider, job.apply_url)
        apply_email = None if direct else extract_application_email(job.description, job.apply_url)
        email_mode = bool(apply_email)
        apply_mode = ApplyMode.direct_api if direct else ApplyMode.email_smtp if email_mode else ApplyMode.assisted
        adapter_key = "greenhouse" if direct else "email" if email_mode else adapter.key
        target = ApplicationTarget(
            organization_id=org_id,
            match_run_id=match.id,
            external_job_id=job.id,
            status=ApplicationStatus.ready,
            apply_mode=apply_mode,
            adapter=adapter_key,
            external_apply_url=job.apply_url,
            payload_snapshot={
                "job": {"title": job.title, "company": job.company, "apply_url": job.apply_url},
                "candidate": {
                    "full_name": match.candidate_profile.full_name,
                    "email": match.candidate_profile.email,
                },
                "resume_version_id": resume.id,
                "direct": direct,
                "apply_email": apply_email,
            },
        )
        db.add(target)
        db.flush()
        if direct:
            message = "Ready for direct API submission."
        elif apply_email:
            message = f"Ready to email this application to {apply_email}."
        else:
            message = f"Assisted apply via {adapter.label}."
        _event(db, target, "ready", message)
        created.append(target)
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="applications.prepared",
        entity_type="application_target",
        metadata={"count": len(created)},
    )
    db.commit()
    return created


def queue_targets(db: Session, org_id: int, user_id: int, target_ids: list[int]) -> list[ApplicationTarget]:
    if not target_ids:
        raise ValidationError("Select at least one direct-apply target.")
    targets = list(
        db.scalars(
            select(ApplicationTarget).where(
                ApplicationTarget.organization_id == org_id,
                ApplicationTarget.id.in_(target_ids[:100]),
            )
        ).all()
    )
    if not targets:
        raise NotFoundError("No application targets were found.")
    queued: list[ApplicationTarget] = []
    for target in targets:
        if target.apply_mode not in {ApplyMode.direct_api, ApplyMode.email_smtp}:
            raise ValidationError("Only API or email applications can be queued. Use the packet for assisted applications.")
        if target.apply_mode == ApplyMode.email_smtp:
            if not target.apply_email:
                raise ValidationError("This target has no application email. Apply with the packet instead.")
            if not settings.smtp_configured:
                raise ValidationError("SMTP is not configured. Set SMTP_HOST and SMTP_FROM (or SMTP_USERNAME) first.")
        if target.status == ApplicationStatus.withdrawn:
            raise ValidationError("Withdrawn applications cannot be queued.")
        if target.status == ApplicationStatus.submitted:
            continue
        if target.status == ApplicationStatus.submitting:
            queued.append(target)
            continue
        target.status = ApplicationStatus.queued
        target.error_message = None
        if target.apply_mode == ApplyMode.email_smtp:
            _event(db, target, "queued", f"Queued to send the application email to {target.apply_email}.")
        else:
            _event(db, target, "queued", "Queued for direct API submission.")
        queue_service.enqueue(
            db,
            job_type=JobType.application_submit,
            payload={"target_id": target.id, "organization_id": org_id},
            dedupe_key=f"application:{org_id}:{target.id}",
        )
        queued.append(target)
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="applications.queued",
        entity_type="application_target",
        metadata={"count": len(queued)},
    )
    db.commit()
    return queued


def queue_status(db: Session, org_id: int) -> dict[str, int]:
    rows = db.execute(
        select(ApplicationTarget.status, func.count(ApplicationTarget.id))
        .where(ApplicationTarget.organization_id == org_id)
        .group_by(ApplicationTarget.status)
    ).all()
    counts = {status.value: 0 for status in ApplicationStatus}
    for status, total in rows:
        counts[status.value if hasattr(status, "value") else str(status)] = int(total)
    return counts


def mark_submitted(
    db: Session,
    org_id: int,
    user_id: int,
    target_id: int,
    confirmation_code: str | None,
    note: str | None,
) -> ApplicationTarget:
    target = get_target(db, org_id, target_id)
    if target.status == ApplicationStatus.withdrawn:
        raise ConflictError("This application was withdrawn.")
    if target.status == ApplicationStatus.submitting:
        raise ConflictError("The application is currently being submitted.")
    target.status = ApplicationStatus.submitted
    target.submitted_at = target.submitted_at or utcnow()
    target.confirmation_code = (confirmation_code or target.confirmation_code or "")[:255] or None
    target.error_message = None
    _event(db, target, "submitted", note or "Marked as submitted after completing the assisted application.")
    audit.record(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="application.marked_submitted",
        entity_type="application_target",
        entity_id=target.id,
    )
    db.commit()
    return get_target(db, org_id, target_id)


def withdraw(db: Session, org_id: int, user_id: int, target_id: int) -> ApplicationTarget:
    target = get_target(db, org_id, target_id)
    if target.status == ApplicationStatus.submitted:
        raise ValidationError("Submitted applications cannot be withdrawn here. Withdraw with the employer.")
    if target.status == ApplicationStatus.submitting:
        raise ConflictError("The application is currently being submitted. Wait for it to finish.")
    target.status = ApplicationStatus.withdrawn
    queue_service.cancel(db, f"application:{org_id}:{target.id}", "Withdrawn by the user.")
    _event(db, target, "withdrawn", "Withdrawn by the user.")
    audit.record(db, organization_id=org_id, user_id=user_id, action="application.withdrawn", entity_type="application_target", entity_id=target.id)
    db.commit()
    return get_target(db, org_id, target_id)


def submit_target_direct(db: Session, target_id: int) -> None:
    """Worker entrypoint. Commits its own state changes."""
    target = db.scalar(
        select(ApplicationTarget)
        .where(ApplicationTarget.id == target_id)
        .options(
            selectinload(ApplicationTarget.external_job),
            selectinload(ApplicationTarget.events),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.candidate_profile),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.resume_version),
        )
    )
    if target is None:
        return
    if target.status in {ApplicationStatus.submitted, ApplicationStatus.withdrawn}:
        return
    if target.apply_mode != ApplyMode.direct_api:
        raise ValidationError("This application is not eligible for direct submission.")
    resume: ResumeVersion | None = target.match_run.resume_version
    candidate = target.match_run.candidate_profile
    if resume is None or not resume.approved:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The tailored resume is no longer approved."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    pdf_file = storage.resolve(resume.pdf_path)
    if pdf_file is None:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The tailored resume file is missing. Regenerate and approve it, then retry."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    job = target.external_job
    source = db.get(JobSource, job.source_id) if job.source_id else None
    if source is None or source.provider != "greenhouse":
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The Greenhouse source for this job is unavailable. Apply with the packet instead."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    try:
        credentials = load_credentials(source)
    except ValidationError as exc:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = str(exc)
        _event(db, target, "needs_manual_action", str(exc))
        db.commit()
        return
    board_token = str((source.config or {}).get("board_token", ""))
    api_key = credentials.get("api_key", "")
    first_name, last_name = split_name(candidate.full_name)
    cover_pdf = render_cover_letter_pdf(resume.cover_letter, candidate.full_name)
    target.status = ApplicationStatus.submitting
    target.attempts += 1
    _event(db, target, "submitting", "Submitting through the Greenhouse job board API.")
    db.commit()
    try:
        outcome = greenhouse_direct_apply(
            board_token=board_token,
            api_key=api_key,
            job=NormalizedJob(
                provider=job.provider,
                source_label=job.source_label,
                external_job_id=job.external_job_id,
                title=job.title,
                company=job.company,
                location=job.location,
                employment_type=job.employment_type,
                description=job.description,
                apply_url=job.apply_url,
            ),
            first_name=first_name,
            last_name=last_name,
            email=candidate.email,
            phone=candidate.phone,
            location=candidate.location,
            resume_bytes=pdf_file.read_bytes(),
            resume_filename="resume.pdf",
            cover_bytes=cover_pdf,
            cover_filename="cover-letter.pdf",
            cover_letter_text=resume.cover_letter,
        )
    except ProviderError as exc:
        target.status = ApplicationStatus.queued
        target.error_message = str(exc)
        _event(db, target, "retry", str(exc))
        db.commit()
        raise RetryableSubmissionError(str(exc)) from exc

    if outcome.succeeded:
        target.status = ApplicationStatus.submitted
        target.submitted_at = utcnow()
        target.confirmation_code = outcome.confirmation_code
        target.error_message = None
        _event(db, target, "submitted", outcome.message)
        audit.record(
            db,
            organization_id=target.organization_id,
            user_id=None,
            action="application.submitted",
            entity_type="application_target",
            entity_id=target.id,
            metadata={"adapter": "greenhouse", "confirmation": outcome.confirmation_code},
        )
        db.commit()
        return
    if outcome.retryable:
        target.status = ApplicationStatus.queued
        target.error_message = outcome.message
        _event(db, target, "retry", outcome.message)
        db.commit()
        raise RetryableSubmissionError(outcome.message)
    target.status = ApplicationStatus.needs_manual_action
    target.error_message = outcome.message
    _event(db, target, "needs_manual_action", outcome.message)
    audit.record(
        db,
        organization_id=target.organization_id,
        user_id=None,
        action="application.needs_manual_action",
        entity_type="application_target",
        entity_id=target.id,
        metadata={"adapter": "greenhouse"},
    )
    db.commit()


def submit_target_email(db: Session, target_id: int) -> None:
    """Worker entrypoint for email applications. Commits its own state changes."""
    target = db.scalar(
        select(ApplicationTarget)
        .where(ApplicationTarget.id == target_id)
        .options(
            selectinload(ApplicationTarget.external_job),
            selectinload(ApplicationTarget.events),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.candidate_profile),
            selectinload(ApplicationTarget.match_run).selectinload(MatchRun.resume_version),
        )
    )
    if target is None:
        return
    if target.status in {ApplicationStatus.submitted, ApplicationStatus.withdrawn}:
        return
    if target.apply_mode != ApplyMode.email_smtp:
        raise ValidationError("This application is not eligible for email submission.")
    recipient = target.apply_email
    if not recipient:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The application email is missing. Apply with the packet instead."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    if not settings.smtp_configured:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "SMTP is not configured. Set SMTP_HOST and SMTP_FROM (or SMTP_USERNAME)."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    resume: ResumeVersion | None = target.match_run.resume_version
    candidate = target.match_run.candidate_profile
    if resume is None or not resume.approved:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The tailored resume is no longer approved."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    pdf_file = storage.resolve(resume.pdf_path)
    if pdf_file is None:
        target.status = ApplicationStatus.needs_manual_action
        target.error_message = "The tailored resume file is missing. Regenerate and approve it, then retry."
        _event(db, target, "needs_manual_action", target.error_message)
        db.commit()
        return
    job = target.external_job
    cover_pdf = render_cover_letter_pdf(resume.cover_letter, candidate.full_name)
    target.status = ApplicationStatus.submitting
    target.attempts += 1
    _event(db, target, "submitting", f"Sending the application email to {recipient}.")
    db.commit()
    outcome = send_application_email(
        to_email=recipient,
        job_title=job.title,
        company=job.company,
        candidate_name=candidate.full_name,
        candidate_email=candidate.email,
        candidate_phone=candidate.phone,
        candidate_location=candidate.location,
        job_url=job.apply_url,
        cover_letter=resume.cover_letter,
        resume_bytes=pdf_file.read_bytes(),
        resume_filename="resume.pdf",
        cover_bytes=cover_pdf,
        cover_filename="cover-letter.pdf",
    )
    if outcome.succeeded:
        target.status = ApplicationStatus.submitted
        target.submitted_at = utcnow()
        target.confirmation_code = outcome.confirmation_code
        target.error_message = None
        _event(db, target, "submitted", outcome.message)
        audit.record(
            db,
            organization_id=target.organization_id,
            user_id=None,
            action="application.submitted",
            entity_type="application_target",
            entity_id=target.id,
            metadata={"adapter": "email", "recipient": recipient},
        )
        db.commit()
        return
    if outcome.retryable:
        target.status = ApplicationStatus.queued
        target.error_message = outcome.message
        _event(db, target, "retry", outcome.message)
        db.commit()
        raise RetryableSubmissionError(outcome.message)
    target.status = ApplicationStatus.needs_manual_action
    target.error_message = outcome.message
    _event(db, target, "needs_manual_action", outcome.message)
    audit.record(
        db,
        organization_id=target.organization_id,
        user_id=None,
        action="application.needs_manual_action",
        entity_type="application_target",
        entity_id=target.id,
        metadata={"adapter": "email"},
    )
    db.commit()


def packet_zip(db: Session, org_id: int, target_id: int) -> tuple[str, bytes]:
    target = get_target(db, org_id, target_id)
    resume = target.match_run.resume_version
    if resume is None:
        raise ValidationError("Generate the tailored resume before downloading a packet.")
    candidate = target.match_run.candidate_profile
    job = target.external_job
    adapter = detect_assisted_adapter(job.provider, job.apply_url)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        pdf_file = storage.resolve(resume.pdf_path)
        if pdf_file is not None:
            archive.writestr("resume-tailored.pdf", pdf_file.read_bytes())
        docx_file = storage.resolve(resume.docx_path)
        if docx_file is not None:
            archive.writestr("resume-tailored.docx", docx_file.read_bytes())
        archive.writestr("cover-letter.pdf", render_cover_letter_pdf(resume.cover_letter, candidate.full_name))
        archive.writestr("cover-letter.docx", render_cover_letter_docx(resume.cover_letter))
        archive.writestr("cover-letter.txt", resume.cover_letter)
        if candidate.resume_file_path:
            original = storage.resolve(candidate.resume_file_path)
            if original is not None:
                archive.writestr(f"original-resume{original.suffix.lower()}", original.read_bytes())
        archive.writestr(
            "application.json",
            json.dumps(
                {
                    "job": {
                        "title": job.title,
                        "company": job.company,
                        "location": job.location,
                        "apply_url": job.apply_url,
                        "source": job.source_label,
                    },
                    "candidate": {
                        "full_name": candidate.full_name,
                        "email": candidate.email,
                        "phone": candidate.phone,
                        "location": candidate.location,
                        "links": candidate.links,
                    },
                    "match_score": target.match_run.score,
                    "fit_summary": resume.fit_summary,
                    "matched_skills": resume.matched_skills,
                    "missing_skills": resume.missing_skills,
                    "adapter": adapter.key,
                    "apply_email": target.apply_email,
                },
                indent=2,
            ),
        )
        archive.writestr(
            "READ-ME.txt",
            "\n".join(
                [
                    f"Application packet for {job.title} at {job.company}",
                    "",
                    f"Apply here: {job.apply_url or 'Open the original posting.'}",
                    f"Application email: {target.apply_email}" if target.apply_email else "",
                    f"ATS: {adapter.label}",
                    "",
                    adapter.hint,
                    "",
                    "Files included:",
                    "- resume-tailored.pdf / .docx  (upload this)",
                    "- cover-letter.pdf / .docx / .txt",
                    "- application.json  (copy the fields into the form)",
                    "",
                    "After submitting, return to Applications and mark this target as submitted.",
                ]
            ),
        )
    filename = f"{job.company}-{job.title}".replace(" ", "-")
    filename = "".join(character for character in filename if character.isalnum() or character in {"-", "_"})[:80] or "application"
    audit.record(
        db,
        organization_id=org_id,
        user_id=None,
        action="application.packet_downloaded",
        entity_type="application_target",
        entity_id=target.id,
    )
    db.commit()
    return f"{filename}-packet.zip", buffer.getvalue()


def upcoming_deadline_summary(db: Session, org_id: int) -> list[dict]:
    rows = db.execute(
        select(ApplicationTarget, ExternalJob)
        .join(ExternalJob, ApplicationTarget.external_job_id == ExternalJob.id)
        .where(ApplicationTarget.organization_id == org_id, ApplicationTarget.status == ApplicationStatus.ready)
        .order_by(ApplicationTarget.created_at.desc())
        .limit(5)
    ).all()
    return [
        {
            "id": target.id,
            "title": job.title,
            "company": job.company,
            "apply_mode": target.apply_mode.value,
            "created_at": target.created_at.isoformat() if isinstance(target.created_at, datetime) else None,
        }
        for target, job in rows
    ]
