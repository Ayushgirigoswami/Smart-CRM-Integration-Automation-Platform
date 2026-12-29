from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import utcnow
from app.models import HubSpotMockContact, Lead
from app.services.normalization import normalize_email, split_name
from app.services.settings_store import is_hubspot_outage_simulated


class HubSpotTemporaryError(Exception):
    """Retryable error (rate limit, timeout, 5xx, simulated outage)."""


class HubSpotPermanentError(Exception):
    """Non-retryable client error (400, 401, 403, invalid payload)."""


def _lead_to_hubspot_properties(lead: Lead) -> dict[str, str]:
    firstname, lastname = split_name(lead.name)
    status_map = {
        "new": "NEW",
        "contacted": "IN_PROGRESS",
        "qualified": "OPEN_DEAL",
        "converted": "CONNECTED",
        "lost": "UNQUALIFIED",
    }
    props = {
        "email": lead.normalized_email,
        "firstname": firstname,
        "lastname": lastname,
        "phone": lead.phone or "",
        "company": lead.company or "",
        "jobtitle": lead.job_title or "",
        "hs_lead_status": status_map.get(lead.status, "NEW"),
        "lifecyclestage": "customer" if lead.status == "converted" else "lead",
    }
    return props


class HubSpotClient:
    """Adapter for HubSpot CRM v3 API with a persistent built-in simulator fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def mode(self) -> str:
        return "live" if self.settings.is_hubspot_live else "simulator"

    def upsert_contact(self, db: Session, lead: Lead) -> tuple[str, str]:
        """Create or update a contact in HubSpot CRM.

        Returns (hubspot_contact_id, action) where action is 'created' or 'updated'.
        """
        if is_hubspot_outage_simulated(db):
            raise HubSpotTemporaryError(
                "503 Service Unavailable: HubSpot CRM temporarily unavailable (simulated outage)"
            )

        if self.settings.is_hubspot_live:
            return self._upsert_live(lead)
        return self._upsert_mock(db, lead)

    def _upsert_mock(self, db: Session, lead: Lead) -> tuple[str, str]:
        props = _lead_to_hubspot_properties(lead)
        now = utcnow()
        norm_email = normalize_email(lead.email)

        existing: HubSpotMockContact | None = None
        if lead.hubspot_contact_id:
            existing = db.execute(
                select(HubSpotMockContact).where(
                    HubSpotMockContact.hubspot_id == lead.hubspot_contact_id
                )
            ).scalar_one_or_none()
        if existing is None:
            existing = db.execute(
                select(HubSpotMockContact).where(HubSpotMockContact.email == norm_email)
            ).scalar_one_or_none()

        if existing is not None:
            existing.firstname = props["firstname"]
            existing.lastname = props["lastname"]
            existing.phone = props["phone"] or None
            existing.company = props["company"] or None
            existing.jobtitle = props["jobtitle"] or None
            existing.hs_lead_status = props["hs_lead_status"]
            existing.lifecyclestage = props["lifecyclestage"]
            existing.last_modified_by = "platform"
            existing.hs_lastmodifieddate = now
            db.flush()
            return existing.hubspot_id, "updated"

        # Deterministic-friendly unique ID for simulator contacts
        count = len(db.execute(select(HubSpotMockContact.id)).all()) + 1
        hubspot_id = f"hs_{10000 + count}"
        # Guard against collision after deletions
        while (
            db.execute(
                select(HubSpotMockContact).where(HubSpotMockContact.hubspot_id == hubspot_id)
            ).scalar_one_or_none()
            is not None
        ):
            count += 1
            hubspot_id = f"hs_{10000 + count}"

        contact = HubSpotMockContact(
            hubspot_id=hubspot_id,
            email=norm_email,
            firstname=props["firstname"],
            lastname=props["lastname"],
            phone=props["phone"] or None,
            company=props["company"] or None,
            jobtitle=props["jobtitle"] or None,
            hs_lead_status=props["hs_lead_status"],
            lifecyclestage=props["lifecyclestage"],
            last_modified_by="platform",
            hs_lastmodifieddate=now,
        )
        db.add(contact)
        db.flush()
        return hubspot_id, "created"

    def _upsert_live(self, lead: Lead) -> tuple[str, str]:
        base = self.settings.HUBSPOT_BASE_URL.rstrip("/")
        headers = {
            "Authorization": f"Bearer {self.settings.HUBSPOT_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }
        props = _lead_to_hubspot_properties(lead)

        try:
            with httpx.Client(timeout=15.0) as client:
                contact_id = lead.hubspot_contact_id

                # Search existing contact by email if we don't have the ID yet
                if not contact_id:
                    search_resp = client.post(
                        f"{base}/crm/v3/objects/contacts/search",
                        headers=headers,
                        json={
                            "filterGroups": [
                                {
                                    "filters": [
                                        {
                                            "propertyName": "email",
                                            "operator": "EQ",
                                            "value": lead.normalized_email,
                                        }
                                    ]
                                }
                            ]
                        },
                    )
                    self._check_response_errors(search_resp)
                    results = search_resp.json().get("results", [])
                    if results:
                        contact_id = str(results[0]["id"])

                if contact_id:
                    resp = client.patch(
                        f"{base}/crm/v3/objects/contacts/{contact_id}",
                        headers=headers,
                        json={"properties": props},
                    )
                    self._check_response_errors(resp)
                    return contact_id, "updated"

                resp = client.post(
                    f"{base}/crm/v3/objects/contacts",
                    headers=headers,
                    json={"properties": props},
                )
                self._check_response_errors(resp)
                created_id = str(resp.json()["id"])
                return created_id, "created"
        except httpx.TimeoutException as exc:
            raise HubSpotTemporaryError(f"HubSpot API timeout: {exc}") from exc
        except httpx.NetworkError as exc:
            raise HubSpotTemporaryError(f"HubSpot network error: {exc}") from exc

    @staticmethod
    def _check_response_errors(resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        msg = f"HubSpot API HTTP {resp.status_code}: {resp.text[:300]}"
        if resp.status_code in (429, 500, 502, 503, 504):
            raise HubSpotTemporaryError(msg)
        raise HubSpotPermanentError(msg)

    def get_mock_contacts(self, db: Session) -> list[dict[str, Any]]:
        rows = db.execute(
            select(HubSpotMockContact).order_by(HubSpotMockContact.hs_lastmodifieddate.desc())
        ).scalars().all()
        return [
            {
                "hubspot_id": r.hubspot_id,
                "email": r.email,
                "firstname": r.firstname,
                "lastname": r.lastname,
                "phone": r.phone,
                "company": r.company,
                "jobtitle": r.jobtitle,
                "hs_lead_status": r.hs_lead_status,
                "lifecyclestage": r.lifecyclestage,
                "last_modified_by": r.last_modified_by,
                "hs_lastmodifieddate": r.hs_lastmodifieddate,
            }
            for r in rows
        ]

    def list_live_contacts(self, *, limit: int = 50) -> list[dict[str, Any]]:
        base = self.settings.HUBSPOT_BASE_URL.rstrip("/")
        headers = {"Authorization": f"Bearer {self.settings.HUBSPOT_ACCESS_TOKEN}"}
        params = {
            "limit": limit,
            "properties": "email,firstname,lastname,phone,company,jobtitle,hs_lead_status,lifecyclestage,hs_lastmodifieddate",
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    f"{base}/crm/v3/objects/contacts",
                    headers=headers,
                    params=params,
                )
                self._check_response_errors(resp)
                results = resp.json().get("results", [])
        except httpx.TimeoutException as exc:
            raise HubSpotTemporaryError(f"HubSpot API timeout: {exc}") from exc
        except httpx.NetworkError as exc:
            raise HubSpotTemporaryError(f"HubSpot network error: {exc}") from exc

        contacts: list[dict[str, Any]] = []
        for item in results:
            p = item.get("properties") or {}
            contacts.append(
                {
                    "hubspot_id": str(item.get("id")),
                    "email": p.get("email") or "",
                    "firstname": p.get("firstname"),
                    "lastname": p.get("lastname"),
                    "phone": p.get("phone"),
                    "company": p.get("company"),
                    "jobtitle": p.get("jobtitle"),
                    "hs_lead_status": p.get("hs_lead_status") or "",
                    "lifecyclestage": p.get("lifecyclestage") or "",
                    "last_modified_by": "hubspot_live",
                    "hs_lastmodifieddate": p.get("hs_lastmodifieddate") or item.get("updatedAt"),
                }
            )
        return contacts
