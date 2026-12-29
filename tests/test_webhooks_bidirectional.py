import json
from datetime import timedelta

from app.database import utcnow
from app.services.webhooks import compute_signature

WEBHOOK_SECRET = "test-webhook-secret"


def _signed_post(client, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    sig = compute_signature(raw, WEBHOOK_SECRET)
    return client.post(
        "/api/webhooks/hubspot",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-HubSpot-Signature-256": f"sha256={sig}",
        },
    )


def test_webhook_rejects_invalid_signature(client):
    payload = {
        "event_id": "evt_bad_sig",
        "event_type": "contact.propertyChange",
        "hubspot_contact_id": "hs_99999",
        "origin": "hubspot",
        "properties": {"phone": "+91-1111111111"},
    }
    resp = client.post(
        "/api/webhooks/hubspot",
        json=payload,
        headers={"X-HubSpot-Signature-256": "invalid-signature"},
    )
    assert resp.status_code == 401


def test_bidirectional_webhook_updates_local_lead_and_deduplicates_events(client):
    lead_resp = client.post(
        "/api/leads",
        json={
            "name": "Rahul Sharma",
            "email": "rahul.bi@example.com",
            "phone": "+91-9876543210",
            "company": "ABC Technologies",
            "source": "website",
            "sync_immediately": True,
        },
    )
    lead = lead_resp.json()["lead"]
    hs_id = lead["hubspot_contact_id"]
    assert hs_id is not None

    event_payload = {
        "event_id": "evt_hs_unique_001",
        "event_type": "contact.propertyChange",
        "hubspot_contact_id": hs_id,
        "origin": "hubspot",
        "occurred_at": (utcnow() + timedelta(seconds=30)).isoformat(),
        "properties": {"phone": "+91-9000099999", "status": "contacted"},
    }
    r1 = _signed_post(client, event_payload)
    assert r1.status_code == 200
    assert r1.json()["status"] == "processed"

    updated = client.get(f"/api/leads/{lead['id']}").json()
    assert updated["phone"] == "+91-9000099999"
    assert updated["status"] == "contacted"
    assert updated["last_modified_origin"] == "hubspot"

    # Re-sending exact same event_id must be deduplicated cleanly
    r2 = _signed_post(client, event_payload)
    assert r2.status_code == 200
    assert r2.json()["id"] == r1.json()["id"]


def test_webhook_prevents_sync_loop_and_resolves_stale_conflict(client):
    lead = client.post(
        "/api/leads",
        json={
            "name": "Loop Test",
            "email": "loop@example.com",
            "phone": "+91-9800000001",
            "source": "website",
            "sync_immediately": True,
        },
    ).json()["lead"]

    # Echo from platform origin must be ignored
    echo = _signed_post(
        client,
        {
            "event_id": "evt_loop_echo",
            "hubspot_contact_id": lead["hubspot_contact_id"],
            "origin": "platform",
            "properties": {"phone": "+91-9800000001"},
        },
    )
    assert echo.status_code == 200
    assert echo.json()["status"] == "ignored_loop"

    # Stale update older than local source_updated_at must be skipped (latest_timestamp_wins)
    stale = _signed_post(
        client,
        {
            "event_id": "evt_stale_001",
            "hubspot_contact_id": lead["hubspot_contact_id"],
            "origin": "hubspot",
            "occurred_at": (utcnow() - timedelta(days=2)).isoformat(),
            "properties": {"phone": "+91-1234567890"},
        },
    )
    assert stale.status_code == 200
    assert stale.json()["status"] == "conflict_skipped"

    current = client.get(f"/api/leads/{lead['id']}").json()
    assert current["phone"] == "+91-9800000001"
