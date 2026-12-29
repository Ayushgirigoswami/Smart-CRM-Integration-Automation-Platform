from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AssignmentState, SalesRep


def _get_active_reps(db: Session) -> list[SalesRep]:
    return list(
        db.execute(
            select(SalesRep).where(SalesRep.is_active.is_(True)).order_by(SalesRep.id.asc())
        ).scalars().all()
    )


def _get_or_create_state(db: Session) -> AssignmentState:
    state = db.get(AssignmentState, 1)
    if state is None:
        state = AssignmentState(id=1, last_rep_id=None, total_assignments=0)
        db.add(state)
        db.flush()
    return state


def _choose_next_rep(active_reps: list[SalesRep], last_rep_id: int | None) -> SalesRep | None:
    if not active_reps:
        return None
    if last_rep_id is None:
        return active_reps[0]
    for rep in active_reps:
        if rep.id > last_rep_id:
            return rep
    return active_reps[0]


def assign_next_rep(db: Session) -> SalesRep | None:
    """Assign the next active sales representative using persistent round-robin."""
    active_reps = _get_active_reps(db)
    if not active_reps:
        return None

    state = _get_or_create_state(db)
    chosen = _choose_next_rep(active_reps, state.last_rep_id)
    if chosen is not None:
        state.last_rep_id = chosen.id
        state.total_assignments += 1
        db.flush()
    return chosen


def peek_next_rep_id(db: Session) -> int | None:
    active_reps = _get_active_reps(db)
    state = db.get(AssignmentState, 1)
    last_id = state.last_rep_id if state else None
    chosen = _choose_next_rep(active_reps, last_id)
    return chosen.id if chosen else None
