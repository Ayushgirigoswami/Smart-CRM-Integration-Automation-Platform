import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, utcnow
from app.models import Lead, WebhookEvent
from app.schemas import HubSpotWebhookEventIn, SimulateHubSpotUpdateIn, WebhookEventOut
from app.services.webhooks import process_hubspot_webhook, verify_hubspot_signature

router = APIRouter(prefix="/api/webhooks", tags=["Webhooks & Bidirectional Sync"])


@router.post("/hubspot", response_model=WebhookEventOut)
async def receive_hubspot_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    settings = get_settings()

    signature = (
        request.headers.get("X-HubSpot-Signature-256")
        or request.headers.get("X-HubSpot-Signature")
        or request.headers.get("X-Signature")
    )
    sig_valid = verify_hubspot_signature(raw_body, signature, settings.HUBSPOT_WEBHOOK_SECRET)

    try:
        event = HubSpotWebhookEventIn.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    record = process_hubspot_webhook(db, event=event, signature_valid=sig_valid)
    if not sig_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook HMAC-SHA256 signature",
        )
    return WebhookEventOut.model_validate(record)


@router.post("/hubspot/simulate-update", response_model=WebhookEventOut)
def simulate_hubspot_inbound_update(
    payload: SimulateHubSpotUpdateIn,
    db: Session = Depends(get_db),
):
    """Simulate a sales rep updating a contact directly inside HubSpot CRM."""
    lead = db.get(Lead, payload.lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    props: dict = {}
    if payload.phone is not None:
        props["phone"] = payload.phone
    if payload.company is not None:
        props["company"] = payload.company
    if payload.job_title is not None:
        props["jobtitle"] = payload.job_title
    if payload.name is not None:
        props["name"] = payload.name
    if payload.status is not None:
        props["status"] = payload.status

    event = HubSpotWebhookEventIn(
        event_id=payload.event_id or f"evt_hs_sim_{uuid.uuid4().hex[:10]}",
        event_type="contact.propertyChange",
        hubspot_contact_id=lead.hubspot_contact_id,
        email=lead.email,
        origin="hubspot",
        occurred_at=payload.occurred_at or utcnow(),
        properties=props,
    )
    record = process_hubspot_webhook(db, event=event, signature_valid=True)
    return WebhookEventOut.model_validate(record)


@router.get("/events", response_model=list[WebhookEventOut])
def list_webhook_events(db: Session = Depends(get_db)):
    rows = db.execute(
        select(WebhookEvent).order_by(WebhookEvent.received_at.desc(), WebhookEvent.id.desc()).limit(100)
    ).scalars().all()
    return [WebhookEventOut.model_validate(r) for r in rows]
