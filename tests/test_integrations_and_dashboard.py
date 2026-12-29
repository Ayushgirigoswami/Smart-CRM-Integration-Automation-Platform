def test_google_sheets_sample_and_csv_upload_with_dedup(client):
    # First import creates 4 leads
    r1 = client.post("/api/integrations/google-sheets/sample")
    assert r1.status_code == 200
    assert r1.json()["created"] == 4
    assert r1.json()["merged_duplicates"] == 0

    # Importing again merges all 4 as duplicates
    r2 = client.post("/api/integrations/google-sheets/sample")
    assert r2.status_code == 200
    assert r2.json()["created"] == 0
    assert r2.json()["merged_duplicates"] == 4

    # Upload custom CSV with 1 valid new lead and 1 invalid row
    csv_bytes = (
        b"Full Name,Email Address,Company,Notes\n"
        b"Neha Gupta,neha@example.com,Skyline Tech,Webinar lead\n"
        b"Bad Row,not-email,Nowhere,Should error\n"
    )
    upload = client.post(
        "/api/integrations/google-sheets/csv",
        files={"file": ("leads.csv", csv_bytes, "text/csv")},
    )
    assert upload.status_code == 200
    body = upload.json()
    assert body["created"] == 1
    assert body["errors"] == 1


def test_dashboard_metrics_and_health_and_ui_render(client):
    client.post(
        "/api/leads",
        json={"name": "Dash User", "email": "dash@example.com", "source": "website", "sync_immediately": True},
    )

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    metrics = client.get("/api/dashboard/metrics")
    assert metrics.status_code == 200
    m = metrics.json()
    assert m["total_leads"] == 1
    assert m["synced_leads"] == 1
    assert m["pending_follow_ups"] == 1
    assert m["by_source"]["website"] == 1

    page = client.get("/")
    assert page.status_code == 200
    assert "SmartCRM Hub" in page.text
