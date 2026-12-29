from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import serialize_followup
from app.database import ensure_utc, get_db, utcnow
from app.models import FollowUpTask
from app.schemas import FollowUpOut, FollowUpUpdate
from app.services.activity import log_activity

router = APIRouter(prefix="/api/followups", tags=["Follow-Ups"])


@router.get("", response_model=list[FollowUpOut])
def list_followups(
    status: str | None = Query(default=None),
    assigned_rep_id: int | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    stmt = (
        select(FollowUpTask)
        .options(joinedload(FollowUpTask.lead), joinedload(FollowUpTask.assigned_rep))
        .order_by(FollowUpTask.due_at.asc(), FollowUpTask.id.asc())
    )
    if status:
        stmt = stmt.where(FollowUpTask.status == status)
    if assigned_rep_id is not None:
        stmt = stmt.where(FollowUpTask.assigned_rep_id == assigned_rep_id)
    tasks = db.execute(stmt).scalars().all()
    if overdue_only:
        now = utcnow()
        tasks = [
            t
            for t in tasks
            if t.status == "pending" and (ensure_utc(t.due_at) or now) < now
        ]
    return [serialize_followup(t) for t in tasks]


@router.patch("/{task_id}", response_model=FollowUpOut)
def update_followup(task_id: int, payload: FollowUpUpdate, db: Session = Depends(get_db)):
    task = db.execute(
        select(FollowUpTask)
        .options(joinedload(FollowUpTask.lead), joinedload(FollowUpTask.assigned_rep))
        .where(FollowUpTask.id == task_id)
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Follow-up task not found")

    if payload.status is not None:
        task.status = payload.status
        if payload.status == "completed":
            task.completed_at = utcnow()
            log_activity(
                db,
                lead_id=task.lead_id,
                event_type="followup_completed",
                actor=task.assigned_rep.name if task.assigned_rep else "sales-rep",
                level="success",
                summary=f"Completed follow-up: '{task.title}'",
                details={"follow_up_id": task.id, "notes": payload.completion_notes},
            )
    if payload.completion_notes is not None:
        task.completion_notes = payload.completion_notes
    if payload.due_at is not None:
        task.due_at = payload.due_at
    if payload.priority is not None:
        task.priority = payload.priority

    db.commit()
    db.refresh(task)
    return serialize_followup(task)
