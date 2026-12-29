from typing import Any

from sqlalchemy.orm import Session

from app.models import ActivityLog


def log_activity(
    db: Session,
    *,
    event_type: str,
    summary: str,
    lead_id: int | None = None,
    actor: str = "system",
    level: str = "info",
    details: dict[str, Any] | None = None,
) -> ActivityLog:
    entry = ActivityLog(
        lead_id=lead_id,
        event_type=event_type,
        actor=actor,
        level=level,
        summary=summary[:300],
        details=details or {},
    )
    db.add(entry)
    db.flush()
    return entry
