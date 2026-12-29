from app.database import ensure_utc, utcnow
from app.models import ActivityLog, FollowUpTask, Lead, LeadInquiry, SyncJob
from app.schemas import (
    ActivityLogOut,
    FollowUpOut,
    LeadDetailOut,
    LeadInquiryOut,
    LeadSummaryOut,
    SyncJobOut,
)


def serialize_lead_summary(lead: Lead) -> LeadSummaryOut:
    return LeadSummaryOut(
        id=lead.id,
        name=lead.name,
        email=lead.email,
        normalized_email=lead.normalized_email,
        phone=lead.phone,
        company=lead.company,
        job_title=lead.job_title,
        message=lead.message,
        source=lead.source,
        status=lead.status,
        assigned_rep_id=lead.assigned_rep_id,
        assigned_rep_name=lead.assigned_rep.name if lead.assigned_rep else None,
        hubspot_contact_id=lead.hubspot_contact_id,
        sync_status=lead.sync_status,
        last_synced_at=lead.last_synced_at,
        last_sync_error=lead.last_sync_error,
        duplicate_count=lead.duplicate_count,
        last_modified_origin=lead.last_modified_origin,
        source_updated_at=lead.source_updated_at,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


def serialize_followup(task: FollowUpTask) -> FollowUpOut:
    now = utcnow()
    due_utc = ensure_utc(task.due_at)
    is_overdue = bool(task.status == "pending" and due_utc and due_utc < now)
    return FollowUpOut(
        id=task.id,
        lead_id=task.lead_id,
        lead_name=task.lead.name if task.lead else None,
        lead_email=task.lead.email if task.lead else None,
        lead_company=task.lead.company if task.lead else None,
        assigned_rep_id=task.assigned_rep_id,
        assigned_rep_name=task.assigned_rep.name if task.assigned_rep else None,
        title=task.title,
        description=task.description,
        priority=task.priority,
        status=task.status,
        due_at=task.due_at,
        is_overdue=is_overdue,
        completed_at=task.completed_at,
        completion_notes=task.completion_notes,
        created_at=task.created_at,
    )


def serialize_sync_job(job: SyncJob) -> SyncJobOut:
    return SyncJobOut(
        id=job.id,
        lead_id=job.lead_id,
        lead_name=job.lead.name if job.lead else None,
        lead_email=job.lead.email if job.lead else None,
        job_type=job.job_type,
        idempotency_key=job.idempotency_key,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        next_retry_at=job.next_retry_at,
        last_error=job.last_error,
        result_summary=job.result_summary,
        completed_at=job.completed_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def serialize_activity(log: ActivityLog) -> ActivityLogOut:
    return ActivityLogOut.model_validate(log)


def serialize_inquiry(inq: LeadInquiry) -> LeadInquiryOut:
    return LeadInquiryOut.model_validate(inq)


def serialize_lead_detail(lead: Lead) -> LeadDetailOut:
    summary = serialize_lead_summary(lead)
    return LeadDetailOut(
        **summary.model_dump(),
        inquiries=[serialize_inquiry(i) for i in lead.inquiries],
        follow_ups=[serialize_followup(f) for f in lead.follow_ups],
        sync_jobs=[serialize_sync_job(j) for j in lead.sync_jobs],
        activities=[serialize_activity(a) for a in lead.activities[:40]],
    )
