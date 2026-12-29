import hashlib
import hmac

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import ensure_utc, utcnow
from app.models import HubSpotMockContact, Lead, WebhookEvent
from app.schemas import HubSpotWebhookEventIn
from app.services.activity import log_activity
from app.services.normalization import compute_lead_hash, normalize_email, normalize_phone, split_name
from app.services.settings_store import get_conflict_policy

HS_STATUS_TO_PLATFORM = {
    "NEW": "new",
    "OPEN": "new",
    "IN_PROGRESS": "contacted",
    "CONNECTED": "converted",
    "OPEN_DEAL": "qualified",
    "UNQUALIFIED": "lost",
}


def compute_signature(raw_body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_hubspot_signature(raw_body: bytes, signature: str | None, secret: str) -> bool:
    """Verify HMAC-SHA256 webhook signature cleanly using constant-time comparison."""
    if not signature or not secret:
        return False
    expected = compute_signature(raw_body, secret)
    provided = signature.strip()
    if provided.startswith("sha256="):
        provided = provided[7:]
    return hmac.compare_digest(expected, provided)


def process_hubspot_webhook(
    db: Session,
    *,
    event: HubSpotWebhookEventIn,
    signature_valid: bool,
) -> WebhookEvent:
    """Process an inbound HubSpot webhook with:
    1. Event deduplication (unique event_id)
    2. Signature validation check
    3. Loop prevention (origin='platform' or matching last_payload_hash)
    4. Conflict resolution (latest_timestamp_wins / hubspot_wins / platform_wins)
    """
    existing = db.execute(
        select(WebhookEvent).where(WebhookEvent.event_id == event.event_id)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    record = WebhookEvent(
        event_id=event.event_id,
        source="hubspot",
        event_type=event.event_type,
        hubspot_contact_id=event.hubspot_contact_id,
        signature_valid=signature_valid,
        status="received",
        raw_payload=event.model_dump(mode="json"),
        received_at=utcnow(),
    )
    db.add(record)

    if not signature_valid:
        record.status = "rejected_signature"
        record.details = "Invalid HMAC-SHA256 webhook signature"
        record.processed_at = utcnow()
        log_activity(
            db,
            event_type="webhook_rejected",
            actor="hubspot-webhook",
            level="warning",
            summary=f"Rejected HubSpot webhook {event.event_id}: invalid signature",
            details={"event_id": event.event_id},
        )
        db.commit()
        return record

    # Loop prevention #1: ignore echo events originated by our own outbound sync
    if event.origin.lower() == "platform":
        record.status = "ignored_loop"
        record.details = "Ignored echo webhook originated by platform outbound sync"
        record.processed_at = utcnow()
        db.commit()
        return record

    # Locate matching local lead
    lead: Lead | None = None
    if event.hubspot_contact_id:
        lead = db.execute(
            select(Lead).where(Lead.hubspot_contact_id == event.hubspot_contact_id)
        ).scalar_one_or_none()
    if lead is None and event.email:
        norm = normalize_email(str(event.email))
        lead = db.execute(
            select(Lead).where(Lead.normalized_email == norm)
        ).scalar_one_or_none()

    if lead is None:
        record.status = "ignored_unknown_contact"
        record.details = f"No local lead matched HubSpot contact {event.hubspot_contact_id or event.email}"
        record.processed_at = utcnow()
        db.commit()
        return record

    props = event.properties or {}
    # Resolve candidate field values from HubSpot properties
    candidate_name = props.get("name")
    if not candidate_name and (props.get("firstname") or props.get("lastname")):
        candidate_name = f"{props.get('firstname', '')} {props.get('lastname', '')}".strip()

    new_name = candidate_name if candidate_name else lead.name
    new_phone = props["phone"] if "phone" in props and props["phone"] is not None else lead.phone
    new_company = (
        props["company"] if "company" in props and props["company"] is not None else lead.company
    )
    new_title = (
        props["jobtitle"]
        if "jobtitle" in props and props["jobtitle"] is not None
        else props.get("job_title", lead.job_title)
    )
    raw_status = props.get("status") or props.get("hs_lead_status")
    if raw_status:
        new_status = HS_STATUS_TO_PLATFORM.get(str(raw_status).upper(), str(raw_status).lower())
        if new_status not in ("new", "contacted", "qualified", "converted", "lost"):
            new_status = lead.status
    else:
        new_status = lead.status

    # Loop prevention #2: check if incoming snapshot matches last synced payload hash
    incoming_hash = compute_lead_hash(
        name=new_name,
        email=lead.email,
        phone=new_phone,
        company=new_company,
        job_title=new_title,
        status=new_status,
    )
    if lead.last_payload_hash and incoming_hash == lead.last_payload_hash:
        record.status = "ignored_loop"
        record.details = "Incoming HubSpot payload matches last synced state (no-op / loop prevented)"
        record.processed_at = utcnow()
        db.commit()
        return record

    # Conflict resolution policy
    policy = get_conflict_policy(db)
    event_ts = ensure_utc(event.occurred_at) or utcnow()
    local_ts = ensure_utc(lead.source_updated_at) or ensure_utc(lead.updated_at) or utcnow()

    if policy == "platform_wins" and lead.last_modified_origin == "platform":
        record.status = "conflict_skipped"
        record.details = "Skipped update due to conflict policy 'platform_wins'"
        record.processed_at = utcnow()
        log_activity(
            db,
            lead_id=lead.id,
            event_type="webhook_conflict_skipped",
            actor="hubspot-webhook",
            level="warning",
            summary=f"Skipped HubSpot update for {lead.name} (policy: platform_wins)",
            details={"event_id": event.event_id, "policy": policy},
        )
        db.commit()
        return record

    if policy == "latest_timestamp_wins" and event_ts < local_ts:
        record.status = "conflict_skipped"
        record.details = (
            f"Stale HubSpot event ({event_ts.isoformat()}) older than local update ({local_ts.isoformat()})"
        )
        record.processed_at = utcnow()
        log_activity(
            db,
            lead_id=lead.id,
            event_type="webhook_conflict_skipped",
            actor="hubspot-webhook",
            level="warning",
            summary=f"Ignored stale HubSpot update for {lead.name} (latest_timestamp_wins)",
            details={
                "event_id": event.event_id,
                "event_ts": event_ts.isoformat(),
                "local_ts": local_ts.isoformat(),
            },
        )
        db.commit()
        return record

    # Apply changes to local Lead
    changes: list[str] = []
    if new_name != lead.name:
        changes.append(f"name: '{lead.name}' -> '{new_name}'")
        lead.name = new_name
    if new_phone != lead.phone:
        changes.append(f"phone: '{lead.phone}' -> '{new_phone}'")
        lead.phone = new_phone
        lead.normalized_phone = normalize_phone(new_phone)
    if new_company != lead.company:
        changes.append(f"company: '{lead.company}' -> '{new_company}'")
        lead.company = new_company
    if new_title != lead.job_title:
        changes.append(f"job_title: '{lead.job_title}' -> '{new_title}'")
        lead.job_title = new_title
    if new_status != lead.status:
        changes.append(f"status: '{lead.status}' -> '{new_status}'")
        lead.status = new_status

    lead.last_modified_origin = "hubspot"
    lead.source_updated_at = event_ts
    lead.last_synced_at = utcnow()
    lead.last_payload_hash = incoming_hash
    lead.sync_status = "synced"

    # Keep mock HubSpot store aligned when running in simulator mode
    if lead.hubspot_contact_id:
        mock = db.execute(
            select(HubSpotMockContact).where(
                HubSpotMockContact.hubspot_id == lead.hubspot_contact_id
            )
        ).scalar_one_or_none()
        if mock is not None:
            first, last = split_name(lead.name)
            mock.firstname = first
            mock.lastname = last
            mock.phone = lead.phone
            mock.company = lead.company
            mock.jobtitle = lead.job_title
            mock.last_modified_by = "hubspot_ui"
            mock.hs_lastmodifieddate = event_ts

    record.status = "processed"
    record.details = "; ".join(changes) if changes else "No field changes required"
    record.processed_at = utcnow()

    log_activity(
        db,
        lead_id=lead.id,
        event_type="bidirectional_sync_inbound",
        actor="hubspot-webhook",
        level="success",
        summary=f"Updated {lead.name} from HubSpot webhook ({len(changes)} change(s))",
        details={"event_id": event.event_id, "changes": changes, "policy": policy},
    )
    db.commit()
    return record
