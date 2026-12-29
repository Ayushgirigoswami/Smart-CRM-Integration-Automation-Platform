import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import BulkImportResult, BulkLeadItem, GoogleSheetUrlIn, LeadCreate
from app.services.leads import ingest_lead
from app.services.sheets import (
    SAMPLE_GOOGLE_SHEET_CSV,
    fetch_google_sheet_csv,
    import_csv_leads,
)

router = APIRouter(prefix="/api/integrations", tags=["Integrations"])


@router.get("/google-sheets/sample-csv", response_class=PlainTextResponse)
def download_sample_csv():
    return PlainTextResponse(
        content=SAMPLE_GOOGLE_SHEET_CSV,
        headers={"Content-Disposition": "attachment; filename=techgrow_campaign_leads.csv"},
    )


@router.post("/google-sheets/sample", response_model=BulkImportResult)
def import_sample_google_sheet(db: Session = Depends(get_db)):
    return import_csv_leads(db, SAMPLE_GOOGLE_SHEET_CSV, source="google_sheets")


@router.post("/google-sheets/csv", response_model=BulkImportResult)
async def import_google_sheet_csv_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        csv_text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        csv_text = content.decode("latin-1", errors="replace")
    if not csv_text.strip():
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty")
    return import_csv_leads(db, csv_text, source="google_sheets")


@router.post("/google-sheets/url", response_model=BulkImportResult)
def sync_google_sheet_url(payload: GoogleSheetUrlIn, db: Session = Depends(get_db)):
    try:
        csv_text = fetch_google_sheet_csv(payload.sheet_csv_url)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch Google Sheet CSV URL: {exc}",
        ) from exc
    return import_csv_leads(db, csv_text, source="google_sheets")


@router.post("/bulk-leads", response_model=BulkImportResult)
def import_bulk_leads(items: list[BulkLeadItem], db: Session = Depends(get_db)):
    created = 0
    merged = 0
    errors: list[dict] = []

    for idx, item in enumerate(items, start=1):
        try:
            status_val = item.status.lower()
            if status_val not in ("new", "contacted", "qualified", "converted", "lost"):
                status_val = "new"
            lead_in = LeadCreate(
                name=item.name,
                email=item.email,
                phone=item.phone,
                company=item.company,
                job_title=item.job_title,
                message=item.message,
                source="api",
                status=status_val,  # type: ignore[arg-type]
            )
        except ValidationError as exc:
            errors.append(
                {
                    "row": idx,
                    "email": item.email,
                    "error": "; ".join(e["msg"] for e in exc.errors()),
                }
            )
            continue

        result = ingest_lead(db, lead_in)
        if result["action"] == "created":
            created += 1
        else:
            merged += 1

    return BulkImportResult(
        source="api",
        total_rows=len(items),
        created=created,
        merged_duplicates=merged,
        errors=len(errors),
        error_details=errors,
    )
