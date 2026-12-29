from app.models import Lead, SyncJob
from app.services.sync_queue import calculate_backoff_seconds, enqueue_sync_job, process_single_job


def test_exponential_backoff_calculation():
    assert calculate_backoff_seconds(1, base_seconds=3.0, max_seconds=120.0) == 3.0
    assert calculate_backoff_seconds(2, base_seconds=3.0, max_seconds=120.0) == 6.0
    assert calculate_backoff_seconds(3, base_seconds=3.0, max_seconds=120.0) == 12.0
    assert calculate_backoff_seconds(10, base_seconds=3.0, max_seconds=30.0) == 30.0


def test_hubspot_outage_schedules_retries_and_recovers_without_duplicates(client):
    # Enable simulated outage
    assert client.post("/api/sync/outage", json={"simulate_outage": True}).status_code == 200

    # Create lead and sync immediately -> should fail and schedule retry
    resp = client.post(
        "/api/leads",
        json={
            "name": "Rahul Sharma",
            "email": "rahul.outage@example.com",
            "company": "ABC Tech",
            "source": "website",
            "sync_immediately": True,
        },
    )
    assert resp.status_code == 201
    lead_id = resp.json()["lead"]["id"]
    assert resp.json()["lead"]["sync_status"] == "retrying"
    assert resp.json()["sync_job"]["status"] == "failed"
    assert resp.json()["sync_job"]["attempts"] == 1

    # Metrics must show unresolved failure
    metrics = client.get("/api/dashboard/metrics").json()
    assert metrics["failed_syncs"] >= 1

    # Restore HubSpot and retry
    assert client.post("/api/sync/outage", json={"simulate_outage": False}).status_code == 200
    retry_res = client.post("/api/sync/retry-failed").json()
    assert retry_res["succeeded"] == 1

    # Sync the same lead again -> must update existing HubSpot contact (no duplicates)
    sync_again = client.post(f"/api/leads/{lead_id}/sync")
    assert sync_again.status_code == 200
    assert sync_again.json()["status"] == "succeeded"

    hs_contacts = client.get("/api/sync/hubspot-contacts").json()["contacts"]
    matching = [c for c in hs_contacts if c["email"] == "rahul.outage@example.com"]
    assert len(matching) == 1


def test_dead_letter_after_max_attempts_and_idempotency_key(db_session, seeded_reps):
    lead = Lead(
        name="Max Retry Lead",
        email="retry@example.com",
        normalized_email="retry@example.com",
        source="api",
        status="new",
        assigned_rep_id=seeded_reps[0].id,
    )
    db_session.add(lead)
    db_session.commit()

    job1 = enqueue_sync_job(db_session, lead=lead, idempotency_key="idem-fixed-key-1")
    job2 = enqueue_sync_job(db_session, lead=lead, idempotency_key="idem-fixed-key-1")
    db_session.commit()
    assert job1.id == job2.id

    # Force outage and exhaust max_attempts
    from app.services.settings_store import set_hubspot_outage_simulated

    set_hubspot_outage_simulated(db_session, True)
    job1.max_attempts = 2
    db_session.commit()

    process_single_job(db_session, job1, base_backoff_seconds=1.0)
    assert job1.status == "failed"
    assert job1.attempts == 1

    process_single_job(db_session, job1, base_backoff_seconds=1.0)
    assert job1.status == "dead_letter"
    assert job1.attempts == 2
    assert db_session.get(Lead, lead.id).sync_status == "dead_letter"
    assert db_session.get(SyncJob, job1.id).completed_at is not None
