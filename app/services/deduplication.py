from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lead
from app.services.normalization import normalize_phone


def find_duplicate_lead(
    db: Session,
    *,
    normalized_email: str,
    normalized_phone: str | None,
) -> tuple[Lead | None, str | None]:
    """Identify an existing Lead by normalized email first, then normalized phone."""
    existing = db.execute(
        select(Lead).where(Lead.normalized_email == normalized_email)
    ).scalar_one_or_none()
    if existing is not None:
        return existing, "email"

    if normalized_phone and len(normalized_phone) >= 10:
        existing_phone = db.execute(
            select(Lead).where(Lead.normalized_phone == normalized_phone)
        ).scalars().first()
        if existing_phone is not None:
            return existing_phone, "phone"

    return None, None


def merge_lead_fields(
    lead: Lead,
    *,
    name: str | None,
    phone: str | None,
    company: str | None,
    job_title: str | None,
    message: str | None,
    source: str,
    policy: str = "fill_missing_and_prefer_newer",
) -> list[str]:
    """Merge incoming duplicate data into an existing Lead according to policy.

    Returns a list of human-readable change descriptions.
    """
    changes: list[str] = []

    def _apply(attr: str, incoming_val: str | None, label: str) -> None:
        if not incoming_val:
            return
        current_val = getattr(lead, attr)
        if current_val == incoming_val:
            return
        if not current_val:
            setattr(lead, attr, incoming_val)
            changes.append(f"{label} set to '{incoming_val}'")
        elif policy == "overwrite_with_incoming":
            setattr(lead, attr, incoming_val)
            changes.append(f"{label} updated '{current_val}' -> '{incoming_val}'")
        elif policy == "fill_missing_and_prefer_newer":
            # Prefer incoming non-empty values for enrichment fields from high-intent sources
            if attr in ("phone", "company", "job_title") and source in ("website", "api", "email"):
                setattr(lead, attr, incoming_val)
                changes.append(f"{label} updated '{current_val}' -> '{incoming_val}'")

    if name and (not lead.name or policy == "overwrite_with_incoming"):
        if lead.name != name:
            changes.append(f"name updated '{lead.name}' -> '{name}'")
            lead.name = name

    _apply("phone", phone, "phone")
    if phone and lead.phone == phone:
        lead.normalized_phone = normalize_phone(phone)

    _apply("company", company, "company")
    _apply("job_title", job_title, "job_title")

    if message:
        if not lead.message:
            lead.message = message
            changes.append("message added")
        elif message not in lead.message:
            lead.message = f"{lead.message}\n\n[{source}] {message}"
            changes.append(f"new note appended from {source}")

    return changes
