import csv
import io
from typing import Any

import httpx
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.schemas import LeadCreate
from app.services.leads import ingest_lead

HEADER_ALIASES: dict[str, list[str]] = {
    "name": ["name", "full name", "full_name", "contact name", "lead name"],
    "email": ["email", "email address", "email_address", "work email"],
    "phone": ["phone", "phone number", "phone_number", "mobile", "contact"],
    "company": ["company", "company name", "organization", "org"],
    "job_title": ["job_title", "job title", "title", "role", "designation"],
    "message": ["message", "notes", "note", "inquiry", "comments", "comment"],
    "status": ["status", "lead status", "stage"],
}

SAMPLE_GOOGLE_SHEET_CSV = """Full Name,Email Address,Phone,Company,Job Title,Notes
Rahul Sharma,rahul.sharma@abctech.in,+91-9876543210,ABC Technologies,VP Engineering,Downloaded enterprise automation whitepaper
Ananya Verma,ananya.verma@cloudnest.io,+91-9123456780,CloudNest Systems,Head of Sales,Interested in CRM sync for 25 reps
Vikram Patel,vikram@finbridge.co,+91-9988776655,FinBridge Capital,Operations Lead,Needs Google Sheets to HubSpot pipeline
Meera Nair,meera.nair@brightloop.in,+91-9001122334,BrightLoop SaaS,Growth Manager,Campaign: Q4 LinkedIn Demo Drive
"""


def _map_row(raw_row: dict[str, Any]) -> dict[str, Any]:
    lowered = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in raw_row.items() if k}
    mapped: dict[str, Any] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in lowered and lowered[alias]:
                mapped[canonical] = lowered[alias]
                break
    return mapped


def import_csv_leads(db: Session, csv_text: str, *, source: str = "google_sheets") -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    total = 0
    created = 0
    merged = 0
    errors: list[dict[str, Any]] = []

    for row_num, raw_row in enumerate(reader, start=2):
        total += 1
        mapped = _map_row(raw_row)
        mapped.setdefault("status", "new")
        valid_status = str(mapped["status"]).lower()
        if valid_status not in ("new", "contacted", "qualified", "converted", "lost"):
            valid_status = "new"

        try:
            lead_in = LeadCreate(
                name=mapped.get("name", ""),
                email=mapped.get("email", ""),
                phone=mapped.get("phone"),
                company=mapped.get("company"),
                job_title=mapped.get("job_title"),
                message=mapped.get("message"),
                source=source,  # type: ignore[arg-type]
                status=valid_status,  # type: ignore[arg-type]
                create_followup=True,
                sync_immediately=False,
            )
        except ValidationError as exc:
            errors.append(
                {
                    "row": row_num,
                    "email": mapped.get("email"),
                    "error": "; ".join(e["msg"] for e in exc.errors()),
                }
            )
            continue

        result = ingest_lead(db, lead_in)
        if result["action"] == "created":
            created += 1
        else:
            merged += 1

    return {
        "source": source,
        "total_rows": total,
        "created": created,
        "merged_duplicates": merged,
        "errors": len(errors),
        "error_details": errors,
    }


def fetch_google_sheet_csv(url: str) -> str:
    """Fetch a publicly shared Google Sheet CSV export URL."""
    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text
