from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AuditEvent


def record(
    db: Session,
    *,
    organization_id: int | None,
    user_id: int | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        user_id=user_id,
        action=action[:80],
        entity_type=(entity_type or "")[:60] or None,
        entity_id=str(entity_id)[:60] if entity_id is not None else None,
        metadata_json=metadata or {},
    )
    db.add(event)
    return event
