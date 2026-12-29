def test_ingest_lead_validation_rejects_bad_email(client):
    resp = client.post(
        "/api/leads",
        json={"name": "Invalid User", "email": "not-an-email", "source": "website"},
    )
    assert resp.status_code == 422


def test_ingest_lead_creates_record_with_followup_and_sync_job(client):
    resp = client.post(
        "/api/leads",
        json={
            "name": "Rahul Sharma",
            "email": "rahul@example.com",
            "company": "ABC Technologies",
            "source": "website",
            "status": "new",
            "message": "Requesting product demo",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["action"] == "created"
    assert body["lead"]["normalized_email"] == "rahul@example.com"
    assert body["lead"]["assigned_rep_name"] == "Rep A"
    assert body["follow_up_created"] is not None
    assert "demo" in body["follow_up_created"]["title"].lower()
    assert body["sync_job"] is not None
    assert body["sync_job"]["status"] == "pending"


def test_duplicate_detection_merges_by_normalized_email_and_plus_alias(client):
    first = client.post(
        "/api/leads",
        json={
            "name": "Rahul Sharma",
            "email": "rahul@example.com",
            "company": "ABC Technologies",
            "source": "google_sheets",
            "status": "new",
        },
    )
    assert first.status_code == 201
    lead_id = first.json()["lead"]["id"]

    # Second submission uses uppercase, whitespace, +alias, and adds phone number
    second = client.post(
        "/api/leads",
        json={
            "name": "Rahul Sharma",
            "email": "Rahul+demo@Example.com",
            "phone": "+91-98765-43210",
            "source": "website",
            "message": "Submitted website demo form",
        },
    )
    assert second.status_code == 201
    merged = second.json()
    assert merged["action"] == "merged_duplicate"
    assert merged["matched_by"] == "email"
    assert merged["lead"]["id"] == lead_id
    assert merged["lead"]["phone"] == "+91-98765-43210"
    assert merged["lead"]["duplicate_count"] == 1

    detail = client.get(f"/api/leads/{lead_id}").json()
    assert len(detail["inquiries"]) == 2


def test_duplicate_detection_merges_by_phone_number(client):
    first = client.post(
        "/api/leads",
        json={
            "name": "Priya Nair",
            "email": "priya.work@acme.io",
            "phone": "+91 98200 11223",
            "source": "website",
        },
    )
    assert first.status_code == 201
    lead_id = first.json()["lead"]["id"]

    second = client.post(
        "/api/leads",
        json={
            "name": "Priya Nair",
            "email": "priya.personal@gmail.com",
            "phone": "9820011223",
            "company": "Acme Corp",
            "source": "email",
        },
    )
    assert second.status_code == 201
    data = second.json()
    assert data["action"] == "merged_duplicate"
    assert data["matched_by"] == "phone"
    assert data["lead"]["id"] == lead_id
    assert data["lead"]["company"] == "Acme Corp"


def test_gmail_dot_normalization_deduplicates(client):
    first = client.post(
        "/api/leads",
        json={"name": "Amit Roy", "email": "amit.roy@gmail.com", "source": "website"},
    )
    second = client.post(
        "/api/leads",
        json={"name": "Amit Roy", "email": "amitroy+web@googlemail.com", "source": "email"},
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["action"] == "merged_duplicate"
    assert second.json()["lead"]["id"] == first.json()["lead"]["id"]
