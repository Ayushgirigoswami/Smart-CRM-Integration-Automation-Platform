from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import utcnow
from app.models import SalesRep
from app.schemas import LeadCreate
from app.services.leads import ingest_lead
from app.services.sync_queue import process_due_jobs


def seed_initial_data(db: Session) -> None:
    """Seed realistic TechGrow Solutions reps and sample leads once on empty DB."""
    existing_reps = db.execute(select(SalesRep)).scalars().all()
    if existing_reps:
        return

    reps = [
        SalesRep(name="Aarav Mehta", email="aarav.mehta@techgrow.io", role="Senior Account Executive", is_active=True),
        SalesRep(name="Priya Kapoor", email="priya.kapoor@techgrow.io", role="Account Executive", is_active=True),
        SalesRep(name="Rohan Desai", email="rohan.desai@techgrow.io", role="SDR Team Lead", is_active=True),
    ]
    db.add_all(reps)
    db.commit()

    demo_leads = [
        LeadCreate(
            name="Rahul Sharma",
            email="rahul.sharma@abctech.in",
            phone="+91-9876543210",
            company="ABC Technologies",
            job_title="VP Engineering",
            message="Requesting a product demo for our 40-person sales engineering team.",
            source="website",
            status="new",
        ),
        LeadCreate(
            name="Sneha Joshi",
            email="sneha.joshi@nexacorp.in",
            phone="+91-9811223344",
            company="NexaCorp Solutions",
            job_title="Head of Growth",
            message="Captured from Q4 Google Ads campaign sheet.",
            source="google_sheets",
            status="contacted",
        ),
        LeadCreate(
            name="Arjun Malhotra",
            email="arjun@orbitlabs.io",
            phone="+91-9765432109",
            company="OrbitLabs",
            job_title="CTO",
            message="Sent direct inquiry via email asking about CRM automation pricing.",
            source="email",
            status="qualified",
        ),
        LeadCreate(
            name="Kavya Reddy",
            email="kavya@pulsemetrics.co",
            phone="+91-9845011223",
            company="PulseMetrics",
            job_title="RevOps Manager",
            message="API submission from partner integration portal.",
            source="api",
            status="new",
        ),
    ]

    for item in demo_leads:
        ingest_lead(db, item)

    # Demonstrate Rahul submitting again from Google Sheets -> deduplicated automatically!
    ingest_lead(
        db,
        LeadCreate(
            name="Rahul Sharma",
            email="Rahul.Sharma@abctech.in",
            phone="+91-9876543210",
            company="ABC Technologies",
            message="Also filled campaign webinar signup sheet.",
            source="google_sheets",
            status="new",
        ),
    )

    # Process initial queued sync jobs so dashboard starts with realistic synced records
    process_due_jobs(db, limit=20)

    # Make one follow-up task slightly overdue for realistic monitoring visibility
    from app.models import FollowUpTask

    first_task = db.execute(select(FollowUpTask).order_by(FollowUpTask.id.asc())).scalars().first()
    if first_task:
        first_task.due_at = utcnow() - timedelta(hours=2)
        db.commit()
