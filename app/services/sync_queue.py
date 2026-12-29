import asyncio
import logging
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, ensure_utc, utcnow
from app.models import Lead, SyncJob
from app.services.activity import log_activity
from app.services.hubspot import HubSpotClient, HubSpotPermanentError, HubSpotTemporaryError
from app.services.normalization import compute_lead_hash

logger = logging.getLogger(__name__)


def calculate_backoff_seconds(
    attempt: int,
    *,
    base_seconds: float | None = None,
    max_seconds: float | None = None,
) -> float:
    """Compute exponential backoff delay: base * 2^(attempt - 1), capped at max_seconds."""
    settings = get_settings()
    base = base_seconds if base_seconds is not None else settings.SYNC_BACKOFF_BASE_SECONDS
    cap = max_seconds if max_seconds is not None else settings.SYNC_BACKOFF_MAX_SECONDS
    delay = base * (2 ** max(0, attempt - 1))
    return float(min(cap, delay))


def enqueue_sync_job(
    db: Session,
    *,
    lead: Lead,
    job_type: str = "hubspot_upsert",
    idempotency_key: str | None = None,
    payload: dict | None = None,
) -> SyncJob:
    """Insert a background sync job into PostgreSQL/SQLite (replaces Celery + Redis)."""
    settings = get_settings()
    if idempotency_key is None:
        idempotency_key = f"{job_type}:lead-{lead.id}:{uuid.uuid4().hex[:12]}"

    existing = db.execute(
        select(SyncJob).where(SyncJob.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    job = SyncJob(
        lead_id=lead.id,
        job_type=job_type,
        idempotency_key=idempotency_key,
        payload=payload or {"lead_id": lead.id, "email": lead.normalized_email},
        status="pending",
        attempts=0,
        max_attempts=settings.SYNC_MAX_ATTEMPTS,
        next_retry_at=utcnow(),
    )
    db.add(job)
    lead.sync_status = "pending"
    db.flush()
    return job


def process_single_job(
    db: Session,
    job: SyncJob,
    *,
    hubspot_client: HubSpotClient | None = None,
    base_backoff_seconds: float | None = None,
) -> SyncJob:
    """Execute one sync job with idempotency protection and exponential backoff."""
    client = hubspot_client or HubSpotClient()
    lead = db.get(Lead, job.lead_id)
    if lead is None:
        job.status = "dead_letter"
        job.last_error = f"Lead {job.lead_id} no longer exists"
        job.completed_at = utcnow()
        db.commit()
        return job

    now = utcnow()
    job.status = "processing"
    job.locked_at = now
    job.attempts += 1
    db.commit()

    try:
        hubspot_id, action = client.upsert_contact(db, lead)
        done_at = utcnow()
        lead.hubspot_contact_id = hubspot_id
        lead.sync_status = "synced"
        lead.last_synced_at = done_at
        lead.last_sync_error = None
        lead.last_payload_hash = compute_lead_hash(
            name=lead.name,
            email=lead.email,
            phone=lead.phone,
            company=lead.company,
            job_title=lead.job_title,
            status=lead.status,
        )

        job.status = "succeeded"
        job.last_error = None
        job.result_summary = f"HubSpot contact {action} ({hubspot_id}) on attempt {job.attempts}"
        job.completed_at = done_at
        job.locked_at = None

        log_activity(
            db,
            lead_id=lead.id,
            event_type="hubspot_synced",
            actor=f"hubspot-{client.mode}",
            level="success",
            summary=f"Synced {lead.name} to HubSpot ({action}: {hubspot_id})",
            details={
                "hubspot_contact_id": hubspot_id,
                "action": action,
                "attempt": job.attempts,
                "job_id": job.id,
            },
        )
        db.commit()
        return job

    except HubSpotTemporaryError as exc:
        err_msg = str(exc)
        job.last_error = err_msg
        job.locked_at = None
        lead.last_sync_error = err_msg

        if job.attempts >= job.max_attempts:
            job.status = "dead_letter"
            job.completed_at = utcnow()
            lead.sync_status = "dead_letter"
            log_activity(
                db,
                lead_id=lead.id,
                event_type="hubspot_dead_letter",
                actor="sync-worker",
                level="error",
                summary=f"Sync permanently failed after {job.attempts} attempts for {lead.name}",
                details={"job_id": job.id, "error": err_msg},
            )
        else:
            delay = calculate_backoff_seconds(job.attempts, base_seconds=base_backoff_seconds)
            job.status = "failed"
            job.next_retry_at = utcnow() + timedelta(seconds=delay)
            lead.sync_status = "retrying"
            log_activity(
                db,
                lead_id=lead.id,
                event_type="hubspot_sync_retry_scheduled",
                actor="sync-worker",
                level="warning",
                summary=f"HubSpot sync failed for {lead.name} (attempt {job.attempts}/{job.max_attempts}); retry in {delay:.1f}s",
                details={
                    "job_id": job.id,
                    "attempt": job.attempts,
                    "backoff_seconds": delay,
                    "next_retry_at": job.next_retry_at.isoformat(),
                    "error": err_msg,
                },
            )
        db.commit()
        return job

    except HubSpotPermanentError as exc:
        err_msg = str(exc)
        job.status = "dead_letter"
        job.last_error = err_msg
        job.locked_at = None
        job.completed_at = utcnow()
        lead.sync_status = "failed"
        lead.last_sync_error = err_msg
        log_activity(
            db,
            lead_id=lead.id,
            event_type="hubspot_sync_failed",
            actor="sync-worker",
            level="error",
            summary=f"Permanent HubSpot error for {lead.name}: {err_msg[:120]}",
            details={"job_id": job.id, "error": err_msg},
        )
        db.commit()
        return job


def process_due_jobs(db: Session, *, limit: int = 20) -> int:
    """Process all pending/retryable jobs whose next_retry_at has arrived."""
    now = utcnow()
    candidates = list(
        db.execute(
            select(SyncJob)
            .where(SyncJob.status.in_(("pending", "failed")))
            .order_by(SyncJob.next_retry_at.asc(), SyncJob.id.asc())
            .limit(limit * 2)
        ).scalars().all()
    )

    due_jobs = [
        j for j in candidates if (ensure_utc(j.next_retry_at) or now) <= now
    ][:limit]

    processed = 0
    for job in due_jobs:
        process_single_job(db, job)
        processed += 1
    return processed


def retry_job_now(db: Session, job_id: int) -> SyncJob | None:
    job = db.get(SyncJob, job_id)
    if job is None:
        return None
    if job.status == "succeeded":
        return job
    job.status = "pending"
    job.next_retry_at = utcnow()
    if job.attempts >= job.max_attempts:
        job.max_attempts = job.attempts + 1
    lead = db.get(Lead, job.lead_id)
    if lead:
        lead.sync_status = "pending"
    db.commit()
    return process_single_job(db, job)


def retry_all_failed(db: Session) -> dict[str, int]:
    jobs = list(
        db.execute(
            select(SyncJob).where(SyncJob.status.in_(("failed", "dead_letter", "pending")))
        ).scalars().all()
    )
    succeeded = 0
    failed = 0
    for job in jobs:
        job.status = "pending"
        job.next_retry_at = utcnow()
        if job.attempts >= job.max_attempts:
            job.max_attempts = job.attempts + 1
        db.commit()
        result = process_single_job(db, job)
        if result.status == "succeeded":
            succeeded += 1
        else:
            failed += 1
    return {"retried": len(jobs), "succeeded": succeeded, "failed": failed}


class BackgroundSyncWorker:
    """Pure-Python asyncio background worker polling the DB sync_jobs queue."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_event: asyncio.Event | None = None
        self.running = False

    async def start(self) -> None:
        if self.running:
            return
        self._stop_event = asyncio.Event()
        self.running = True
        self._task = asyncio.create_task(self._run_loop(), name="crm-sync-worker")
        logger.info("Background DB-backed sync worker started (no Redis/Celery)")

    async def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        if self._stop_event:
            self._stop_event.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
        logger.info("Background sync worker stopped")

    async def _run_loop(self) -> None:
        settings = get_settings()
        interval = max(0.5, settings.WORKER_POLL_INTERVAL_SECONDS)
        while self.running and self._stop_event and not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self._tick)
            except Exception:
                logger.exception("Error inside background sync worker loop")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    @staticmethod
    def _tick() -> None:
        db = SessionLocal()
        try:
            process_due_jobs(db, limit=15)
        finally:
            db.close()


worker = BackgroundSyncWorker()
