from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password, validate_password_strength
from app.models.entities import Organization, User, UserRole


def seed_demo_user() -> None:
    if not settings.seed_demo:
        return
    db = SessionLocal()
    try:
        if db.query(User).first() is not None:
            return
        problems = validate_password_strength(settings.demo_admin_password, settings.demo_admin_email)
        if problems:
            raise RuntimeError("DEMO_ADMIN_PASSWORD is too weak: " + " ".join(problems))
        organization = Organization(name="AutoJob Demo", slug="autojob-demo", industry="Technology")
        db.add(organization)
        db.flush()
        user = User(
            organization_id=organization.id,
            full_name="Demo Admin",
            email=settings.demo_admin_email.strip().lower(),
            role=UserRole.admin,
            password_hash=hash_password(settings.demo_admin_password),
        )
        db.add(user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
