from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


LeadSource = Literal["website", "google_sheets", "email", "api", "hubspot_webhook"]
LeadStatus = Literal["new", "contacted", "qualified", "converted", "lost"]
SyncStatus = Literal["pending", "synced", "failed", "retrying", "dead_letter"]
FollowUpStatus = Literal["pending", "completed", "cancelled"]
Priority = Literal["high", "medium", "low"]


# --- Sales Reps ---

class SalesRepCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    role: str = Field(default="Account Executive", max_length=100)
    is_active: bool = True


class SalesRepUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class SalesRepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: str
    is_active: bool
    assigned_lead_count: int = 0
    pending_followup_count: int = 0
    is_next_in_rotation: bool = False
    created_at: datetime


# --- Leads ---

class LeadCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=150)
    job_title: str | None = Field(default=None, max_length=120)
    message: str | None = Field(default=None, max_length=2000)
    source: LeadSource = "website"
    status: LeadStatus = "new"
    create_followup: bool = True
    sync_immediately: bool = False

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Name cannot be empty")
        return cleaned

    @field_validator("phone", "company", "job_title", "message")
    @classmethod
    def empty_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class LeadUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=150)
    job_title: str | None = Field(default=None, max_length=120)
    message: str | None = Field(default=None, max_length=2000)
    status: LeadStatus | None = None
    assigned_rep_id: int | None = None
    sync_to_hubspot: bool = True


class LeadInquiryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    was_duplicate: bool
    matched_by: str | None
    merge_notes: str | None
    raw_payload: dict[str, Any]
    created_at: datetime


class FollowUpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int
    lead_name: str | None = None
    lead_email: str | None = None
    lead_company: str | None = None
    assigned_rep_id: int | None
    assigned_rep_name: str | None = None
    title: str
    description: str | None
    priority: str
    status: str
    due_at: datetime
    is_overdue: bool = False
    completed_at: datetime | None
    completion_notes: str | None
    created_at: datetime


class FollowUpUpdate(BaseModel):
    status: FollowUpStatus | None = None
    completion_notes: str | None = Field(default=None, max_length=1000)
    due_at: datetime | None = None
    priority: Priority | None = None


class SyncJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int
    lead_name: str | None = None
    lead_email: str | None = None
    job_type: str
    idempotency_key: str
    status: str
    attempts: int
    max_attempts: int
    next_retry_at: datetime
    last_error: str | None
    result_summary: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ActivityLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int | None
    event_type: str
    actor: str
    level: str
    summary: str
    details: dict[str, Any]
    created_at: datetime


class LeadSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    normalized_email: str
    phone: str | None
    company: str | None
    job_title: str | None
    message: str | None
    source: str
    status: str
    assigned_rep_id: int | None
    assigned_rep_name: str | None = None
    hubspot_contact_id: str | None
    sync_status: str
    last_synced_at: datetime | None
    last_sync_error: str | None
    duplicate_count: int
    last_modified_origin: str
    source_updated_at: datetime
    created_at: datetime
    updated_at: datetime


class LeadDetailOut(LeadSummaryOut):
    inquiries: list[LeadInquiryOut] = []
    follow_ups: list[FollowUpOut] = []
    sync_jobs: list[SyncJobOut] = []
    activities: list[ActivityLogOut] = []


class LeadIngestResult(BaseModel):
    action: Literal["created", "merged_duplicate"]
    matched_by: str | None = None
    merge_notes: str | None = None
    lead: LeadSummaryOut
    follow_up_created: FollowUpOut | None = None
    sync_job: SyncJobOut | None = None


# --- Webhooks (Bidirectional Sync) ---

class HubSpotWebhookEventIn(BaseModel):
    event_id: str = Field(..., min_length=1, max_length=150)
    event_type: str = Field(default="contact.propertyChange", max_length=100)
    hubspot_contact_id: str | None = None
    email: EmailStr | None = None
    origin: str = Field(default="hubspot", max_length=40)
    occurred_at: datetime | None = None
    properties: dict[str, Any] = Field(default_factory=dict)


class SimulateHubSpotUpdateIn(BaseModel):
    lead_id: int
    phone: str | None = None
    company: str | None = None
    job_title: str | None = None
    name: str | None = None
    status: LeadStatus | None = None
    occurred_at: datetime | None = None
    event_id: str | None = None


class WebhookEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str
    source: str
    event_type: str
    hubspot_contact_id: str | None
    signature_valid: bool
    status: str
    details: str | None
    received_at: datetime
    processed_at: datetime | None


# --- Integrations ---

class GoogleSheetUrlIn(BaseModel):
    sheet_csv_url: str = Field(..., min_length=8, max_length=1000)


class BulkLeadItem(BaseModel):
    name: str
    email: str
    phone: str | None = None
    company: str | None = None
    job_title: str | None = None
    message: str | None = None
    status: str = "new"


class BulkImportResult(BaseModel):
    source: str
    total_rows: int
    created: int
    merged_duplicates: int
    errors: int
    error_details: list[dict[str, Any]] = []


# --- Dashboard & Settings ---

class DashboardMetrics(BaseModel):
    total_leads: int
    new_leads: int
    assigned_leads: int
    synced_leads: int
    pending_sync_leads: int
    failed_syncs: int
    dead_letter_jobs: int
    pending_follow_ups: int
    overdue_follow_ups: int
    duplicates_merged: int
    webhook_events_processed: int
    hubspot_mode: str
    hubspot_simulate_outage: bool
    worker_running: bool
    by_source: dict[str, int]
    by_status: dict[str, int]
    by_sync_status: dict[str, int]
    estimated_hours_saved_daily: float
    estimated_hours_saved_monthly: float
    recent_activity: list[ActivityLogOut]


class OutageToggleIn(BaseModel):
    simulate_outage: bool


class SystemSettingsUpdate(BaseModel):
    followup_sla_hours: int | None = Field(default=None, ge=1, le=168)
    conflict_resolution_policy: Literal[
        "latest_timestamp_wins", "hubspot_wins", "platform_wins"
    ] | None = None
    duplicate_merge_policy: Literal[
        "fill_missing_and_prefer_newer", "fill_missing_only", "overwrite_with_incoming"
    ] | None = None
    hubspot_simulate_outage: bool | None = None
