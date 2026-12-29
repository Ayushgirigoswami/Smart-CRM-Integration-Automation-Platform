from datetime import timedelta

from sqlalchemy.orm import Session

from app.database import utcnow
from app.models import FollowUpTask, Lead, SalesRep
from app.services.settings_store import get_followup_sla_hours


def create_followup_task(
    db: Session,
    *,
    lead: Lead,
    rep: SalesRep | None,
    source: str,
    title: str | None = None,
    description: str | None = None,
    sla_hours: int | None = None,
) -> FollowUpTask:
    hours = sla_hours if sla_hours is not None else get_followup_sla_hours(db)
    due_at = utcnow() + timedelta(hours=hours)

    msg_lower = (lead.message or "").lower()
    is_high_intent = source in ("website", "email") or any(
        kw in msg_lower for kw in ("demo", "pricing", "trial", "enterprise", "urgent")
    )
    priority = "high" if is_high_intent else "medium"

    if not title:
        if "demo" in msg_lower or source == "website":
            title = f"Schedule product demo with {lead.name}"
        else:
            title = f"Initial follow-up with {lead.name}"

    if not description:
        company_part = f" at {lead.company}" if lead.company else ""
        description = (
            f"Lead received via {source}{company_part} ({lead.email}). "
            f"Configured SLA requires first outreach within {hours} hours."
        )

    task = FollowUpTask(
        lead_id=lead.id,
        assigned_rep_id=rep.id if rep else lead.assigned_rep_id,
        title=title,
        description=description,
        priority=priority,
        status="pending",
        due_at=due_at,
    )
    db.add(task)
    db.flush()
    return task
