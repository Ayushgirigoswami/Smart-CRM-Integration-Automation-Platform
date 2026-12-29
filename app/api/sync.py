from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import serialize_sync_job
from app.database import get_db
from app.models import SyncJob
from app.schemas import OutageToggleIn, SyncJobOut
from app.services.activity import log_activity
from app.services.hubspot import HubSpotClient, HubSpotPermanentError, HubSpotTemporaryError
from app.services.settings_store import is_hubspot_outage_simulated, set_hubspot_outage_simulated
from app.services.sync_queue import process_due_jobs, retry_all_failed, retry_job_now

router = APIRouter(prefix="/api/sync", tags=["Sync & Queue"])


@router.get("/jobs", response_model=list[SyncJobOut])
def list_sync_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
):
    stmt = (
        select(SyncJob)
        .options(joinedload(SyncJob.lead))
        .order_by(SyncJob.updated_at.desc(), SyncJob.id.desc())
    )
    if status:
        if status == "unresolved":
            stmt = stmt.where(SyncJob.status.in_(("failed", "dead_letter", "pending")))
        else:
            stmt = stmt.where(SyncJob.status == status)
    jobs = db.execute(stmt.limit(limit)).scalars().all()
    return [serialize_sync_job(j) for j in jobs]


@router.post("/jobs/{job_id}/retry", response_model=SyncJobOut)
def retry_single_job_endpoint(job_id: int, db: Session = Depends(get_db)):
    job = retry_job_now(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Sync job not found")
    job = db.execute(
        select(SyncJob).options(joinedload(SyncJob.lead)).where(SyncJob.id == job.id)
    ).scalar_one()
    return serialize_sync_job(job)


@router.post("/retry-failed")
def retry_all_failed_endpoint(db: Session = Depends(get_db)):
    return retry_all_failed(db)


@router.post("/process-now")
def process_due_jobs_endpoint(db: Session = Depends(get_db)):
    processed = process_due_jobs(db, limit=50)
    return {"processed": processed}


@router.get("/hubspot-contacts")
def list_hubspot_contacts(db: Session = Depends(get_db)):
    client = HubSpotClient()
    if client.mode == "live":
        try:
            contacts = client.list_live_contacts(limit=50)
            return {"mode": "live", "contacts": contacts}
        except (HubSpotTemporaryError, HubSpotPermanentError) as exc:
            return {"mode": "live", "contacts": [], "note": str(exc)}
    return {"mode": "simulator", "contacts": client.get_mock_contacts(db)}


@router.post("/outage")
def toggle_outage_endpoint(payload: OutageToggleIn, db: Session = Depends(get_db)):
    enabled = set_hubspot_outage_simulated(db, payload.simulate_outage)
    log_activity(
        db,
        event_type="outage_simulation_toggled",
        actor="dashboard",
        level="warning" if enabled else "success",
        summary=(
            "Simulated HubSpot CRM outage ENABLED (syncs will fail and schedule exponential backoff retries)"
            if enabled
            else "Simulated HubSpot CRM outage DISABLED (queued retries can now recover)"
        ),
        details={"simulate_outage": enabled},
    )
    db.commit()
    return {"hubspot_simulate_outage": is_hubspot_outage_simulated(db)}
