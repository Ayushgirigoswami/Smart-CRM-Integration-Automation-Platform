from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import serialize_activity
from app.database import get_db, utcnow
from app.models import ActivityLog, FollowUpTask, Lead, SyncJob, WebhookEvent
from app.schemas import ActivityLogOut, DashboardMetrics, SystemSettingsUpdate
from app.services.hubspot import HubSpotClient
from app.services.settings_store import (
    CONFLICT_POLICY_KEY,
    MERGE_POLICY_KEY,
    SLA_HOURS_KEY,
    get_conflict_policy,
    get_followup_sla_hours,
    get_merge_policy,
    is_hubspot_outage_simulated,
    set_hubspot_outage_simulated,
    set_setting,
)
from app.services.sync_queue import worker

router = APIRouter(prefix="/api", tags=["Dashboard & Settings"])


@router.get("/dashboard/metrics", response_model=DashboardMetrics)
def get_dashboard_metrics(db: Session = Depends(get_db)):
    leads = db.execute(select(Lead)).scalars().all()
    total_leads = len(leads)
    new_leads = sum(1 for l in leads if l.status == "new")
    assigned_leads = sum(1 for l in leads if l.assigned_rep_id is not None)
    synced_leads = sum(1 for l in leads if l.sync_status == "synced")
    pending_sync_leads = sum(1 for l in leads if l.sync_status in ("pending", "retrying"))
    duplicates_merged = sum(l.duplicate_count for l in leads)

    by_source = dict(Counter(l.source for l in leads))
    by_status = dict(Counter(l.status for l in leads))
    by_sync_status = dict(Counter(l.sync_status for l in leads))

    failed_syncs = (
        db.execute(
            select(func.count(SyncJob.id)).where(SyncJob.status.in_(("failed", "dead_letter")))
        ).scalar()
        or 0
    )
    dead_letter_jobs = (
        db.execute(select(func.count(SyncJob.id)).where(SyncJob.status == "dead_letter")).scalar()
        or 0
    )

    now = utcnow()
    pending_tasks = db.execute(
        select(FollowUpTask).where(FollowUpTask.status == "pending")
    ).scalars().all()
    pending_follow_ups = len(pending_tasks)
    overdue_follow_ups = sum(
        1
        for t in pending_tasks
        if (t.due_at if t.due_at.tzinfo else t.due_at.replace(tzinfo=now.tzinfo)) < now
    )

    webhook_events_processed = (
        db.execute(
            select(func.count(WebhookEvent.id)).where(WebhookEvent.status == "processed")
        ).scalar()
        or 0
    )

    recent_logs = db.execute(
        select(ActivityLog).order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).limit(15)
    ).scalars().all()

    # Illustrative automation savings calculation (3 min/lead manual * 80% automated = 2.4 min saved/lead)
    daily_minutes_saved = round(total_leads * 3.0 * 0.8, 1)
    est_daily_hours = round(daily_minutes_saved / 60.0, 2)
    est_monthly_hours = round(est_daily_hours * 22, 1)

    return DashboardMetrics(
        total_leads=total_leads,
        new_leads=new_leads,
        assigned_leads=assigned_leads,
        synced_leads=synced_leads,
        pending_sync_leads=pending_sync_leads,
        failed_syncs=int(failed_syncs),
        dead_letter_jobs=int(dead_letter_jobs),
        pending_follow_ups=pending_follow_ups,
        overdue_follow_ups=overdue_follow_ups,
        duplicates_merged=duplicates_merged,
        webhook_events_processed=int(webhook_events_processed),
        hubspot_mode=HubSpotClient().mode,
        hubspot_simulate_outage=is_hubspot_outage_simulated(db),
        worker_running=worker.running,
        by_source=by_source,
        by_status=by_status,
        by_sync_status=by_sync_status,
        estimated_hours_saved_daily=est_daily_hours,
        estimated_hours_saved_monthly=est_monthly_hours,
        recent_activity=[serialize_activity(a) for a in recent_logs],
    )


@router.get("/dashboard/activity", response_model=list[ActivityLogOut])
def list_activity_logs(
    level: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    limit: int = Query(default=80, ge=1, le=300),
    db: Session = Depends(get_db),
):
    stmt = select(ActivityLog).order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
    if level:
        stmt = stmt.where(ActivityLog.level == level)
    if event_type:
        stmt = stmt.where(ActivityLog.event_type == event_type)
    rows = db.execute(stmt.limit(limit)).scalars().all()
    return [serialize_activity(r) for r in rows]


@router.get("/settings")
def get_runtime_settings(db: Session = Depends(get_db)):
    return {
        "followup_sla_hours": get_followup_sla_hours(db),
        "conflict_resolution_policy": get_conflict_policy(db),
        "duplicate_merge_policy": get_merge_policy(db),
        "hubspot_simulate_outage": is_hubspot_outage_simulated(db),
        "hubspot_mode": HubSpotClient().mode,
        "worker_running": worker.running,
    }


@router.patch("/settings")
def update_runtime_settings(payload: SystemSettingsUpdate, db: Session = Depends(get_db)):
    if payload.followup_sla_hours is not None:
        set_setting(db, SLA_HOURS_KEY, str(payload.followup_sla_hours))
    if payload.conflict_resolution_policy is not None:
        set_setting(db, CONFLICT_POLICY_KEY, payload.conflict_resolution_policy)
    if payload.duplicate_merge_policy is not None:
        set_setting(db, MERGE_POLICY_KEY, payload.duplicate_merge_policy)
    if payload.hubspot_simulate_outage is not None:
        set_hubspot_outage_simulated(db, payload.hubspot_simulate_outage)
    db.commit()
    return get_runtime_settings(db)
