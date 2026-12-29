from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FollowUpTask, Lead, SalesRep
from app.schemas import SalesRepCreate, SalesRepOut, SalesRepUpdate
from app.services.activity import log_activity
from app.services.assignment import peek_next_rep_id

router = APIRouter(prefix="/api/reps", tags=["Sales Representatives"])


@router.get("", response_model=list[SalesRepOut])
def list_reps(db: Session = Depends(get_db)):
    reps = db.execute(select(SalesRep).order_by(SalesRep.id.asc())).scalars().all()
    lead_counts = dict(
        db.execute(
            select(Lead.assigned_rep_id, func.count(Lead.id))
            .where(Lead.assigned_rep_id.is_not(None))
            .group_by(Lead.assigned_rep_id)
        ).all()
    )
    fu_counts = dict(
        db.execute(
            select(FollowUpTask.assigned_rep_id, func.count(FollowUpTask.id))
            .where(FollowUpTask.assigned_rep_id.is_not(None), FollowUpTask.status == "pending")
            .group_by(FollowUpTask.assigned_rep_id)
        ).all()
    )
    next_rep_id = peek_next_rep_id(db)

    return [
        SalesRepOut(
            id=r.id,
            name=r.name,
            email=r.email,
            role=r.role,
            is_active=r.is_active,
            assigned_lead_count=int(lead_counts.get(r.id, 0)),
            pending_followup_count=int(fu_counts.get(r.id, 0)),
            is_next_in_rotation=(r.id == next_rep_id),
            created_at=r.created_at,
        )
        for r in reps
    ]


@router.post("", response_model=SalesRepOut, status_code=status.HTTP_201_CREATED)
def create_rep(payload: SalesRepCreate, db: Session = Depends(get_db)):
    existing = db.execute(
        select(SalesRep).where(SalesRep.email == str(payload.email).lower())
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="A sales rep with this email already exists")

    rep = SalesRep(
        name=payload.name.strip(),
        email=str(payload.email).lower(),
        role=payload.role.strip(),
        is_active=payload.is_active,
    )
    db.add(rep)
    log_activity(
        db,
        event_type="rep_created",
        actor="dashboard",
        level="info",
        summary=f"Added sales rep {rep.name} ({rep.role}) to round-robin pool",
    )
    db.commit()
    db.refresh(rep)
    next_rep_id = peek_next_rep_id(db)
    return SalesRepOut(
        id=rep.id,
        name=rep.name,
        email=rep.email,
        role=rep.role,
        is_active=rep.is_active,
        assigned_lead_count=0,
        pending_followup_count=0,
        is_next_in_rotation=(rep.id == next_rep_id),
        created_at=rep.created_at,
    )


@router.patch("/{rep_id}", response_model=SalesRepOut)
def update_rep(rep_id: int, payload: SalesRepUpdate, db: Session = Depends(get_db)):
    rep = db.get(SalesRep, rep_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Sales rep not found")
    if payload.name is not None:
        rep.name = payload.name.strip()
    if payload.role is not None:
        rep.role = payload.role.strip()
    if payload.is_active is not None:
        rep.is_active = payload.is_active
        log_activity(
            db,
            event_type="rep_availability_changed",
            actor="dashboard",
            level="info",
            summary=f"Set {rep.name} as {'ACTIVE' if rep.is_active else 'INACTIVE'} in round-robin rotation",
        )
    db.commit()
    db.refresh(rep)

    lead_count = db.execute(
        select(func.count(Lead.id)).where(Lead.assigned_rep_id == rep.id)
    ).scalar() or 0
    fu_count = db.execute(
        select(func.count(FollowUpTask.id)).where(
            FollowUpTask.assigned_rep_id == rep.id, FollowUpTask.status == "pending"
        )
    ).scalar() or 0
    next_rep_id = peek_next_rep_id(db)

    return SalesRepOut(
        id=rep.id,
        name=rep.name,
        email=rep.email,
        role=rep.role,
        is_active=rep.is_active,
        assigned_lead_count=int(lead_count),
        pending_followup_count=int(fu_count),
        is_next_in_rotation=(rep.id == next_rep_id),
        created_at=rep.created_at,
    )


@router.delete("/{rep_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rep(rep_id: int, db: Session = Depends(get_db)):
    rep = db.get(SalesRep, rep_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Sales rep not found")
    db.delete(rep)
    db.commit()
    return None
