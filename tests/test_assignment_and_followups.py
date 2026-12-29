from datetime import datetime, timedelta

from app.database import ensure_utc, utcnow


def test_round_robin_assignment_cycles_A_B_C_A(client):
    assigned = []
    for i in range(4):
        resp = client.post(
            "/api/leads",
            json={"name": f"Lead {i+1}", "email": f"lead{i+1}@example.com", "source": "website"},
        )
        assert resp.status_code == 201
        assigned.append(resp.json()["lead"]["assigned_rep_name"])

    assert assigned == ["Rep A", "Rep B", "Rep C", "Rep A"]


def test_round_robin_skips_inactive_rep(client):
    reps = client.get("/api/reps").json()
    rep_b = next(r for r in reps if r["name"] == "Rep B")
    patch_resp = client.patch(f"/api/reps/{rep_b['id']}", json={"is_active": False})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_active"] is False

    assigned = []
    for i in range(3):
        resp = client.post(
            "/api/leads",
            json={"name": f"Active {i+1}", "email": f"active{i+1}@example.com", "source": "api"},
        )
        assigned.append(resp.json()["lead"]["assigned_rep_name"])

    assert "Rep B" not in assigned
    assert assigned == ["Rep A", "Rep C", "Rep A"]


def test_followup_created_within_24h_sla_and_can_complete(client):
    before = utcnow()
    resp = client.post(
        "/api/leads",
        json={
            "name": "Demo Requester",
            "email": "demo@startup.io",
            "source": "website",
            "message": "Please schedule a product demo",
        },
    )
    assert resp.status_code == 201
    fu = resp.json()["follow_up_created"]
    assert fu is not None
    due_at = ensure_utc(datetime.fromisoformat(fu["due_at"]))
    delta = due_at - before
    assert timedelta(hours=23, minutes=50) <= delta <= timedelta(hours=24, minutes=5)

    # Mark follow-up completed
    done = client.patch(
        f"/api/followups/{fu['id']}",
        json={"status": "completed", "completion_notes": "Demo booked for Friday"},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    assert done.json()["completed_at"] is not None
