from sqlalchemy.orm import Session

from app.database import utcnow
from app.models import Lead, LeadInquiry
from app.schemas import LeadCreate, LeadUpdate
from app.services.activity import log_activity
from app.services.assignment import assign_next_rep
from app.services.deduplication import find_duplicate_lead, merge_lead_fields
from app.services.followups import create_followup_task
from app.services.normalization import compute_lead_hash, normalize_email, normalize_phone
from app.services.settings_store import get_merge_policy
from app.services.sync_queue import enqueue_sync_job, process_single_job


def ingest_lead(db: Session, payload: LeadCreate) -> dict:
    """Execute the full 7-step lead automation pipeline:
    1. Normalize email & phone
    2. Deduplicate against existing PostgreSQL/SQLite records
    3. Create new lead OR merge inquiry into existing lead
    4. Round-robin assign new/unassigned lead to an active sales rep
    5. Create follow-up task per configured SLA (default 24h)
    6. Enqueue DB-backed HubSpot CRM sync job (with optional immediate run)
    7. Record full audit activity trail
    """
    norm_email = normalize_email(str(payload.email))
    norm_phone = normalize_phone(payload.phone)
    now = utcnow()

    existing, matched_by = find_duplicate_lead(
        db,
        normalized_email=norm_email,
        normalized_phone=norm_phone,
    )

    if existing is not None:
        policy = get_merge_policy(db)
        changes = merge_lead_fields(
            existing,
            name=payload.name,
            phone=payload.phone,
            company=payload.company,
            job_title=payload.job_title,
            message=payload.message,
            source=payload.source,
            policy=policy,
        )
        existing.duplicate_count += 1
        existing.source_updated_at = now
        existing.last_modified_origin = payload.source

        # Assign if it was previously unassigned
        assigned_rep = existing.assigned_rep
        if existing.assigned_rep_id is None:
            assigned_rep = assign_next_rep(db)
            if assigned_rep:
                existing.assigned_rep_id = assigned_rep.id

        merge_notes = (
            "; ".join(changes)
            if changes
            else f"Linked duplicate {payload.source} inquiry without overwriting existing values"
        )
        inquiry = LeadInquiry(
            lead_id=existing.id,
            source=payload.source,
            was_duplicate=True,
            matched_by=matched_by,
            merge_notes=merge_notes,
            raw_payload=payload.model_dump(mode="json"),
        )
        db.add(inquiry)

        log_activity(
            db,
            lead_id=existing.id,
            event_type="duplicate_merged",
            actor=payload.source,
            level="warning",
            summary=f"Duplicate lead detected for {existing.name} (matched by {matched_by}); linked inquiry",
            details={"matched_by": matched_by, "changes": changes, "source": payload.source},
        )

        sync_job = None
        if changes or existing.sync_status != "synced":
            sync_job = enqueue_sync_job(db, lead=existing, job_type="hubspot_upsert")

        db.commit()
        db.refresh(existing)

        if sync_job and payload.sync_immediately:
            sync_job = process_single_job(db, sync_job)
            db.refresh(existing)

        return {
            "action": "merged_duplicate",
            "matched_by": matched_by,
            "merge_notes": merge_notes,
            "lead": existing,
            "follow_up_created": None,
            "sync_job": sync_job,
        }

    # --- Brand-new Lead ---
    rep = assign_next_rep(db)
    lead = Lead(
        name=payload.name,
        email=str(payload.email).strip(),
        normalized_email=norm_email,
        phone=payload.phone,
        normalized_phone=norm_phone,
        company=payload.company,
        job_title=payload.job_title,
        message=payload.message,
        source=payload.source,
        status=payload.status,
        assigned_rep_id=rep.id if rep else None,
        sync_status="pending",
        source_updated_at=now,
        last_modified_origin=payload.source,
    )
    db.add(lead)
    db.flush()

    inquiry = LeadInquiry(
        lead_id=lead.id,
        source=payload.source,
        was_duplicate=False,
        matched_by=None,
        merge_notes="Initial lead record created",
        raw_payload=payload.model_dump(mode="json"),
    )
    db.add(inquiry)

    log_activity(
        db,
        lead_id=lead.id,
        event_type="lead_created",
        actor=payload.source,
        level="info",
        summary=f"New lead captured: {lead.name} ({lead.company or 'No company'}) via {lead.source}",
        details={"email": lead.normalized_email, "source": lead.source},
    )

    if rep is not None:
        log_activity(
            db,
            lead_id=lead.id,
            event_type="lead_assigned",
            actor="round-robin",
            level="info",
            summary=f"Assigned {lead.name} to {rep.name} (round-robin)",
            details={"rep_id": rep.id, "rep_name": rep.name},
        )

    follow_up = None
    if payload.create_followup:
        follow_up = create_followup_task(db, lead=lead, rep=rep, source=payload.source)
        log_activity(
            db,
            lead_id=lead.id,
            event_type="followup_created",
            actor="automation",
            level="info",
            summary=f"Follow-up task scheduled: '{follow_up.title}'",
            details={
                "follow_up_id": follow_up.id,
                "due_at": follow_up.due_at.isoformat(),
                "rep_id": rep.id if rep else None,
            },
        )

    sync_job = enqueue_sync_job(db, lead=lead, job_type="hubspot_upsert")
    db.commit()
    db.refresh(lead)

    if payload.sync_immediately:
        sync_job = process_single_job(db, sync_job)
        db.refresh(lead)

    return {
        "action": "created",
        "matched_by": None,
        "merge_notes": None,
        "lead": lead,
        "follow_up_created": follow_up,
        "sync_job": sync_job,
    }


def update_lead(db: Session, lead: Lead, payload: LeadUpdate) -> Lead:
    changes: list[str] = []
    data = payload.model_dump(exclude_unset=True)
    should_sync = data.pop("sync_to_hubspot", True)

    for field, val in data.items():
        if field == "assigned_rep_id":
            if val != lead.assigned_rep_id:
                changes.append(f"assigned_rep_id: {lead.assigned_rep_id} -> {val}")
                lead.assigned_rep_id = val
            continue
        old_val = getattr(lead, field)
        if val != old_val:
            setattr(lead, field, val)
            changes.append(f"{field}: '{old_val}' -> '{val}'")
            if field == "phone":
                lead.normalized_phone = normalize_phone(val)

    if changes:
        lead.source_updated_at = utcnow()
        lead.last_modified_origin = "platform"
        lead.last_payload_hash = compute_lead_hash(
            name=lead.name,
            email=lead.email,
            phone=lead.phone,
            company=lead.company,
            job_title=lead.job_title,
            status=lead.status,
        )
        log_activity(
            db,
            lead_id=lead.id,
            event_type="lead_updated",
            actor="dashboard",
            level="info",
            summary=f"Updated {lead.name}: {', '.join(changes)[:180]}",
            details={"changes": changes},
        )
        if should_sync:
            enqueue_sync_job(db, lead=lead, job_type="hubspot_upsert")

    db.commit()
    db.refresh(lead)
    return lead
