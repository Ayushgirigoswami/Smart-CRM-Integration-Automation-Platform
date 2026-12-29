from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import (
    serialize_followup,
    serialize_lead_detail,
    serialize_lead_summary,
    serialize_sync_job,
)
from app.database import get_db
from app.models import FollowUpTask, Lead, SyncJob
from app.schemas import (
    LeadCreate,
    LeadDetailOut,
    LeadIngestResult,
    LeadSummaryOut,
    LeadUpdate,
    SyncJobOut,
)
from app.services.leads import ingest_lead, update_lead
from app.services.sync_queue import enqueue_sync_job, process_single_job

router = APIRouter(prefix="/api/leads", tags=["Leads"])


@router.post("", response_model=LeadIngestResult, status_code=status.HTTP_201_CREATED)
def create_lead_endpoint(payload: LeadCreate, db: Session = Depends(get_db)):
    result = ingest_lead(db, payload)
    lead = db.execute(
        select(Lead).options(joinedload(Lead.assigned_rep)).where(Lead.id == result["lead"].id)
    ).scalar_one()

    follow_up_out = None
    if result["follow_up_created"] is not None:
        fu = db.execute(
            select(FollowUpTask)
            .options(joinedload(FollowUpTask.lead), joinedload(FollowUpTask.assigned_rep))
            .where(FollowUpTask.id == result["follow_up_created"].id)
        ).scalar_one_or_none()
        if fu:
            follow_up_out = serialize_followup(fu)

    job_out = None
    if result["sync_job"] is not None:
        job = db.execute(
            select(SyncJob).options(joinedload(SyncJob.lead)).where(SyncJob.id == result["sync_job"].id)
        ).scalar_one_or_none()
        if job:
            job_out = serialize_sync_job(job)

    return LeadIngestResult(
        action=result["action"],
        matched_by=result["matched_by"],
        merge_notes=result["merge_notes"],
        lead=serialize_lead_summary(lead),
        follow_up_created=follow_up_out,
        sync_job=job_out,
    )


@router.get("", response_model=list[LeadSummaryOut])
def list_leads_endpoint(
    q: str | None = Query(default=None, description="Search by name, email, company, or phone"),
    lead_status: str | None = Query(default=None, alias="status"),
    source: str | None = Query(default=None),
    sync_status: str | None = Query(default=None),
    assigned_rep_id: int | None = Query(default=None),
    duplicates_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Lead).options(joinedload(Lead.assigned_rep)).order_by(Lead.updated_at.desc(), Lead.id.desc())

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Lead.name.ilike(pattern),
                Lead.email.ilike(pattern),
                Lead.company.ilike(pattern),
                Lead.phone.ilike(pattern),
            )
        )
    if lead_status:
        stmt = stmt.where(Lead.status == lead_status)
    if source:
        stmt = stmt.where(Lead.source == source)
    if sync_status:
        stmt = stmt.where(Lead.sync_status == sync_status)
    if assigned_rep_id is not None:
        stmt = stmt.where(Lead.assigned_rep_id == assigned_rep_id)
    if duplicates_only:
        stmt = stmt.where(Lead.duplicate_count > 0)

    leads = db.execute(stmt.offset(offset).limit(limit)).scalars().unique().all()
    return [serialize_lead_summary(lead) for lead in leads]


@router.get("/{lead_id}", response_model=LeadDetailOut)
def get_lead_endpoint(lead_id: int, db: Session = Depends(get_db)):
    lead = db.execute(
        select(Lead)
        .options(
            joinedload(Lead.assigned_rep),
            joinedload(Lead.inquiries),
            joinedload(Lead.follow_ups).joinedload(FollowUpTask.assigned_rep),
            joinedload(Lead.sync_jobs),
            joinedload(Lead.activities),
        )
        .where(Lead.id == lead_id)
    ).unique().scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return serialize_lead_detail(lead)


@router.patch("/{lead_id}", response_model=LeadSummaryOut)
def update_lead_endpoint(lead_id: int, payload: LeadUpdate, db: Session = Depends(get_db)):
    lead = db.execute(
        select(Lead).options(joinedload(Lead.assigned_rep)).where(Lead.id == lead_id)
    ).scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    updated = update_lead(db, lead, payload)
    updated = db.execute(
        select(Lead).options(joinedload(Lead.assigned_rep)).where(Lead.id == updated.id)
    ).scalar_one()
    return serialize_lead_summary(updated)


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead_endpoint(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    db.delete(lead)
    db.commit()
    return None


@router.post("/{lead_id}/sync", response_model=SyncJobOut)
def sync_lead_now_endpoint(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    job = enqueue_sync_job(db, lead=lead, job_type="hubspot_upsert")
    db.commit()
    processed = process_single_job(db, job)
    processed = db.execute(
        select(SyncJob).options(joinedload(SyncJob.lead)).where(SyncJob.id == processed.id)
    ).scalar_one()
    return serialize_sync_job(processed)
