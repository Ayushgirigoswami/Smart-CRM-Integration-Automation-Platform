from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, utcnow


class SalesRep(Base):
    __tablename__ = "sales_reps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(100), nullable=False, default="Account Executive")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    leads: Mapped[list["Lead"]] = relationship("Lead", back_populates="assigned_rep")
    follow_ups: Mapped[list["FollowUpTask"]] = relationship("FollowUpTask", back_populates="assigned_rep")


class AssignmentState(Base):
    """Persistent round-robin cursor so lead distribution survives restarts."""

    __tablename__ = "assignment_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    last_rep_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sales_reps.id", ondelete="SET NULL"), nullable=True
    )
    total_assignments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_status_source", "status", "source"),
        Index("ix_leads_sync_status", "sync_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    normalized_phone: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[str] = mapped_column(String(50), nullable=False, default="website")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="new")

    assigned_rep_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sales_reps.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # HubSpot CRM linkage & sync tracking
    hubspot_contact_id: Mapped[str | None] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    sync_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Deduplication & bidirectional conflict resolution
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_modified_origin: Mapped[str] = mapped_column(String(40), nullable=False, default="platform")
    last_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    assigned_rep: Mapped[SalesRep | None] = relationship("SalesRep", back_populates="leads")
    inquiries: Mapped[list["LeadInquiry"]] = relationship(
        "LeadInquiry", back_populates="lead", cascade="all, delete-orphan", order_by="LeadInquiry.created_at.desc()"
    )
    follow_ups: Mapped[list["FollowUpTask"]] = relationship(
        "FollowUpTask", back_populates="lead", cascade="all, delete-orphan", order_by="FollowUpTask.due_at.asc()"
    )
    sync_jobs: Mapped[list["SyncJob"]] = relationship(
        "SyncJob", back_populates="lead", cascade="all, delete-orphan", order_by="SyncJob.created_at.desc()"
    )
    activities: Mapped[list["ActivityLog"]] = relationship(
        "ActivityLog", back_populates="lead", order_by="ActivityLog.created_at.desc()"
    )


class LeadInquiry(Base):
    """Stores every incoming inquiry linked to a Lead (preserves duplicate history)."""

    __tablename__ = "lead_inquiries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    was_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    matched_by: Mapped[str | None] = mapped_column(String(30), nullable=True)
    merge_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    lead: Mapped[Lead] = relationship("Lead", back_populates="inquiries")


class FollowUpTask(Base):
    __tablename__ = "follow_up_tasks"
    __table_args__ = (Index("ix_followups_status_due", "status", "due_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_rep_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sales_reps.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="high")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    lead: Mapped[Lead] = relationship("Lead", back_populates="follow_ups")
    assigned_rep: Mapped[SalesRep | None] = relationship("SalesRep", back_populates="follow_ups")


class SyncJob(Base):
    """DB-backed background job queue with exponential backoff retries (no Redis/Celery)."""

    __tablename__ = "sync_jobs"
    __table_args__ = (Index("ix_sync_jobs_status_next_retry", "status", "next_retry_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_type: Mapped[str] = mapped_column(String(50), nullable=False, default="hubspot_upsert")
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    next_retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    lead: Mapped[Lead] = relationship("Lead", back_populates="sync_jobs")


class WebhookEvent(Base):
    """Deduplication and audit store for inbound HubSpot webhooks."""

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="hubspot")
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    hubspot_contact_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="processed")
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HubSpotMockContact(Base):
    """Persistent simulated HubSpot CRM contact store when live token is absent."""

    __tablename__ = "hubspot_mock_contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hubspot_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    firstname: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lastname: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    jobtitle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lifecyclestage: Mapped[str] = mapped_column(String(50), nullable=False, default="lead")
    hs_lead_status: Mapped[str] = mapped_column(String(50), nullable=False, default="NEW")
    last_modified_by: Mapped[str] = mapped_column(String(40), nullable=False, default="platform")
    hs_lastmodifieddate: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="info")
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    lead: Mapped[Lead | None] = relationship("Lead", back_populates="activities")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
