# Smart CRM Integration & Automation Platform

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render-46E3B7?style=for-the-badge&logo=render&logoColor=000)](https://smart-crm-integration-automation-platform.onrender.com/)
[![API Docs](https://img.shields.io/badge/API%20Docs-Swagger%20UI-85EA2D?style=for-the-badge&logo=swagger&logoColor=000)](https://smart-crm-integration-automation-platform.onrender.com/docs)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=fff)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=fff)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?style=for-the-badge&logo=postgresql&logoColor=fff)](https://neon.tech/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

> **Backend Engineering · API Integration · Workflow Automation · Forward Deployed Engineering (FDE) Project**

### 🌐 Live Deployment

| Service | URL |
| :--- | :--- |
| **Monitoring Dashboard** | https://smart-crm-integration-automation-platform.onrender.com/ |
| **Interactive API Docs (Swagger UI)** | https://smart-crm-integration-automation-platform.onrender.com/docs |
| **Health Check** | https://smart-crm-integration-automation-platform.onrender.com/health |

*Hosted on **Render** (free tier) with **Neon PostgreSQL**. Because Render's free instance sleeps after inactivity, the first load may take ~30–50 seconds to wake up.*

---

An end-to-end, centralized lead management and CRM synchronization platform that automatically collects, validates, deduplicates, assigns, synchronizes, and tracks customer leads across multiple channels and **HubSpot CRM** — complete with a pure-Python **database-backed background retry queue** and a real-time **monitoring dashboard**.

> **Architectural Highlight:** Designed to run cleanly out of the box with **zero Docker, zero Redis, and zero Celery**. Asynchronous processing, retry scheduling, exponential backoff, and dead-letter handling are implemented directly with Python `asyncio` and a durable `sync_jobs` database table.

---

## Table of Contents

1. [Problem Statement](#1-problem-statement)
2. [Our Solution](#2-our-solution)
3. [Core Features](#3-core-features)
4. [Technology Stack](#4-technology-stack)
5. [System Architecture](#5-system-architecture)
6. [Project Workflow & Automation Pipeline](#6-project-workflow--automation-pipeline)
7. [Results & Verification](#7-results--verification)
8. [Business Impact](#8-business-impact)
9. [Forward Deployed Engineering (FDE) Value](#9-forward-deployed-engineering-fde-value)
10. [Project Structure](#10-project-structure)
11. [Step-by-Step Guide to Run the Project](#11-step-by-step-guide-to-run-the-project)
12. [API Endpoint Reference](#12-api-endpoint-reference)
13. [Configuration Reference](#13-configuration-reference)

---

## 1. Problem Statement

### Real-World Example: TechGrow Solutions

Imagine a growing B2B software company called **TechGrow Solutions** that receives **200 customer inquiries daily** across disconnected channels:

| Channel | How Leads Arrive |
| :--- | :--- |
| **Website** | Prospects submit contact and product demo request forms |
| **Google Sheets** | Marketing teams track campaign and webinar leads in spreadsheets |
| **Email** | Potential customers send inquiries directly to sales inboxes |
| **HubSpot CRM** | Sales representatives manage existing contacts and deal updates |

*Note: TechGrow Solutions and its lead volume are hypothetical examples used to illustrate the operational problem.*

### What Goes Wrong Without Automation

Consider a prospect named **Rahul Sharma**:

1. Rahul submits a demo request on the company website.
2. A sales operations employee manually copies Rahul's details into HubSpot CRM.
3. Another team member imports the same Rahul from a Google Sheets campaign file.
4. **Two sales representatives contact Rahul** because duplicate contact records now exist.
5. A critical follow-up is **missed** because no reminder or SLA task is created.
6. Leadership has **no centralized visibility** into lead ownership, sync failures, or follow-up status.

### Key Business Challenges

- **Duplicate customer records** across spreadsheets, web forms, and CRM
- **Manual, repetitive data entry** slowing down sales teams
- **Delayed customer follow-ups** leading to lost conversion opportunities
- **Inconsistent contact information** when updates occur only in one system
- **Lack of operational visibility** into sync errors, queues, and rep workload
- **Fragile integrations** with no retry mechanism during temporary API outages

> **Core Problem:** *How can a company automatically collect, validate, deduplicate, synchronize, assign, and track customer leads across multiple platforms without manual intervention?*

---

## 2. Our Solution

The **Smart CRM Integration & Automation Platform** acts as a centralized integration hub between every lead source and **HubSpot CRM**.

Walking through **Rahul's example** with our platform in place:

1. **Lead Collection** — Rahul submits a demo request on the website (or appears in a Google Sheet/API call). The FastAPI backend receives the payload instantly.
2. **Data Validation & Normalization** — Pydantic v2 validates required fields and emails; emails are normalized (lowercased, `+alias` tags stripped, Gmail dots canonicalized) and phones are converted to comparable digit strings.
3. **Duplicate Detection & Smart Merge** — The deduplication engine queries the database for normalized email and canonical 10-digit phone matches.
   - If Rahul is **new**, a master lead record is created.
   - If Rahul **already exists** (e.g., previously imported from Google Sheets), the new inquiry is linked to Rahul's record inside `lead_inquiries`, missing/newer enrichment fields are merged per policy, and **no duplicate contact is created**.
4. **Automated Lead Assignment** — New or unassigned leads are distributed fairly to active sales representatives via persistent **round-robin assignment**.
5. **Follow-Up Automation** — A prioritized follow-up task is automatically scheduled within the configured SLA window (default: **24 hours**).
6. **HubSpot CRM Synchronization** — A durable background job (`sync_jobs`) pushes Rahul's record to HubSpot CRM (live v3 API or built-in persistent simulator) with idempotency protection and exponential backoff retries on temporary failures.
7. **Bidirectional Sync & Monitoring** — If a sales rep later updates Rahul's phone number or status in HubSpot, verified HMAC-SHA256 webhooks sync the change back locally while preventing infinite loops and resolving stale conflicts. Managers monitor everything live in the Bootstrap dashboard.

---

## 3. Core Features

| # | Feature | Implementation Details |
| :--- | :--- | :--- |
| **1** | **Multi-Channel Lead Ingestion** | Accepts leads from website demo forms, Google Sheets (CSV upload, one-click sample import, or published CSV export URL), bulk REST API (`/api/integrations/bulk-leads`), and email/webhook sources. |
| **2** | **Validation & Normalization** | Strict Pydantic v2 validation (`email-validator`), email normalization (`Rahul+demo@Example.com` → `rahul@example.com`, Gmail dot handling), and canonical phone digit extraction. |
| **3** | **Duplicate Detection & Audit Merge** | Matches existing records by normalized email first, then canonical 10-digit phone. Preserves every submission in `lead_inquiries` and supports configurable merge policies (`fill_missing_and_prefer_newer`, `fill_missing_only`, `overwrite_with_incoming`). |
| **4** | **HubSpot CRM Synchronization** | Dual-mode adapter: connects to the **live HubSpot CRM v3 API** when `HUBSPOT_ACCESS_TOKEN` is set in `.env`, or runs with a persistent built-in **HubSpot Simulator** (`hubspot_mock_contacts` table) with zero external setup. Lists live HubSpot contacts directly inside the dashboard. |
| **5** | **Persistent Round-Robin Assignment** | Distributes leads sequentially (`Rep A → Rep B → Rep C → Rep A`) using the `assignment_state` cursor table so rotation survives server restarts. Automatically skips paused/inactive reps. |
| **6** | **Automated 24-Hour Follow-Up Tasks** | Automatically schedules follow-up tasks for assigned reps within the configured SLA (`FOLLOWUP_SLA_HOURS=24`). Marks demo/pricing/website inquiries as `high` priority and tracks overdue tasks. |
| **7** | **Fault Tolerance & Exponential Backoff** | Pure-Python `asyncio` worker processes the durable `sync_jobs` queue. Uses idempotency keys to prevent duplicate contacts, retries temporary errors (`429`, `5xx`, timeouts, simulated outages) with exponential backoff (`base × 2^(attempt-1)`), and moves exhausted jobs to `dead_letter`. Includes a live **Simulate HubSpot Outage** toggle. |
| **8** | **Bidirectional Sync (Verified Webhooks)** | `POST /api/webhooks/hubspot` validates HMAC-SHA256 signatures (`X-HubSpot-Signature-256`), deduplicates repeated events via `webhook_events.event_id`, prevents sync loops (`origin="platform"` check + payload SHA-256 hash comparison), and resolves conflicts (`latest_timestamp_wins`, `hubspot_wins`, `platform_wins`). |
| **9** | **Real-Time Monitoring Dashboard** | Built with Bootstrap 5 and vanilla JavaScript. Features KPI cards, channel & pipeline breakdowns, illustrative ROI summary, searchable/filterable Leads Directory, Lead Detail Modal (with inquiry timeline & webhook simulator), Sync Job Queue controls, live HubSpot Contact viewer, Follow-Ups tracker, Sales Reps rotation cards, test forms, and full Activity Audit Log. |

### Sample Lead Ingestion Request

```http
POST /api/leads
Content-Type: application/json

{
  "name": "Rahul Sharma",
  "email": "rahul@example.com",
  "phone": "+91-9876543210",
  "company": "ABC Technologies",
  "job_title": "VP Engineering",
  "message": "Requesting a product demo for our sales team.",
  "source": "website",
  "status": "new"
}
```

---

## 4. Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Language** | Python 3.13 | Core backend and automation logic |
| **API Framework** | FastAPI + Uvicorn | High-performance REST APIs, webhooks, OpenAPI/Swagger docs |
| **Validation & Config** | Pydantic v2 + `pydantic-settings` | Request/response validation, `.env` configuration management |
| **ORM & Database** | SQLAlchemy 2.0 (SQLite default / PostgreSQL via `psycopg`) | Relational storage for leads, inquiries, follow-ups, jobs, webhooks, and audit logs |
| **Background Automation** | Pure-Python `asyncio` worker + `sync_jobs` DB table | Asynchronous job execution, retry scheduling, exponential backoff, and dead-letter tracking *(replaces Celery + Redis)* |
| **External CRM** | HubSpot CRM v3 REST API (`httpx`) + Persistent Simulator | Contact create, search, update, live listing, and bidirectional webhooks |
| **Frontend Dashboard** | HTML5, CSS3, Bootstrap 5, Bootstrap Icons, Vanilla JS | Responsive single-page monitoring console with auto-refresh and interactive modals |
| **Testing** | Pytest + `pytest-asyncio` + FastAPI `TestClient` | Automated unit & integration testing with isolated in-memory DB |
| **Version Control** | Git / GitHub | Source control (`.env` and local DB files excluded via `.gitignore`) |

> **Why no Docker, Redis, or Celery?** Per project requirements, external infrastructure brokers and containers were intentionally omitted so the entire platform starts instantly with a single command (`python run.py`) on any Python environment while preserving real production patterns (durable queues, idempotency keys, exponential backoff, dead-letter states, and PostgreSQL compatibility).

---

## 5. System Architecture

```mermaid
flowchart LR
    subgraph Sources["Lead Sources"]
        W["Website Forms"]
        G["Google Sheets (CSV / URL)"]
        E["Direct Email Inquiries"]
        A["External REST APIs"]
    end

    subgraph Platform["Smart CRM Automation Platform (FastAPI)"]
        API["REST API & Webhook Routers"]
        VAL["Validation & Normalization"]
        DEDUP["Deduplication & Merge Engine"]
        ASSIGN["Round-Robin Assignment"]
        FU["Follow-Up Automation (24h SLA)"]
        WORKER["Pure-Python Async Worker"]
        DB[("SQLite / PostgreSQL\n(leads, sync_jobs, follow_ups,\ninquiries, webhooks, logs)")]
        UI["Bootstrap 5 Monitoring Dashboard"]
    end

    subgraph CRM["External CRM"]
        HS["HubSpot CRM v3 API\n(or Built-in Simulator)"]
    end

    W --> API
    G --> API
    E --> API
    A --> API
    API --> VAL --> DEDUP --> DB
    DEDUP --> ASSIGN --> DB
    DEDUP --> FU --> DB
    DB --> WORKER
    WORKER <-->|"Upsert + Backoff Retries"| HS
    HS -->|"HMAC-SHA256 Webhooks"| API
    DB <--> UI
```

### Architecture Component Responsibilities

| Component | Responsibility |
| :--- | :--- |
| **Lead Sources** | Website forms, Google Sheets CSV/URL imports, direct emails, and REST API clients |
| **FastAPI Routers** (`app/api/`) | Serve REST endpoints, webhook receivers, dashboard views, and OpenAPI docs |
| **Validation & Normalization** (`normalization.py`) | Validate payloads with Pydantic v2; normalize emails and phones for accurate matching |
| **Deduplication Engine** (`deduplication.py`) | Locate existing leads by email/phone and merge enrichment fields per policy |
| **Assignment Engine** (`assignment.py`) | Assign leads using a persistent round-robin cursor across active sales reps |
| **Follow-Up Service** (`followups.py`) | Schedule prioritized outreach tasks within configured SLA hours |
| **Database Layer** (`models.py`) | Persist leads, inquiry history, follow-ups, sync jobs, webhook events, mock CRM store, and audit logs |
| **Background Queue Worker** (`sync_queue.py`) | Poll `sync_jobs`, execute HubSpot syncs, apply exponential backoff, handle dead-letter jobs |
| **HubSpot Adapter** (`hubspot.py`) | Integrate with live HubSpot CRM v3 API or fall back to the persistent simulator |
| **Webhook Processor** (`webhooks.py`) | Verify HMAC-SHA256 signatures, deduplicate events, block loops, and resolve conflicts |
| **Monitoring Dashboard** (`templates/`, `static/`) | Display real-time metrics, queue health, HubSpot contacts, follow-ups, and test controls |

### Core Database Tables

| Table | Purpose |
| :--- | :--- |
| `leads` | Master customer records with HubSpot ID, sync state, duplicate count, and conflict metadata |
| `lead_inquiries` | Complete submission history linked to each lead (preserves duplicate channel events) |
| `sales_reps` | Sales team pool with active/paused availability flag |
| `assignment_state` | Persistent singleton cursor storing `last_rep_id` for restart-safe round-robin |
| `follow_up_tasks` | SLA-tracked outreach tasks with priority, due timestamp, status, and completion notes |
| `sync_jobs` | Durable background queue with `idempotency_key`, `attempts`, `max_attempts`, and `next_retry_at` |
| `webhook_events` | Inbound webhook ledger used for event deduplication, signature status, and loop auditing |
| `hubspot_mock_contacts` | Persistent local CRM store used when `HUBSPOT_ACCESS_TOKEN` is not configured |
| `activity_logs` | Chronological audit trail across ingestion, dedup, assignment, sync, and follow-ups |
| `system_settings` | Runtime configuration toggles (e.g., `hubspot_simulate_outage`, SLA hours, policies) |

---

## 6. Project Workflow & Automation Pipeline

### A. End-to-End Lead Ingestion Pipeline

```mermaid
flowchart TD
    S1["1. Receive Lead\n(POST /api/leads or CSV Import)"] --> S2["2. Validate & Normalize\n(email, +alias, Gmail dots, phone digits)"]
    S2 --> S3{"3. Duplicate Found?\n(email -> phone)"}
    S3 -->|"Yes"| M1["Merge fields per policy\nIncrement duplicate_count\nAppend LeadInquiry record"]
    S3 -->|"No"| C1["Create master Lead\nLog initial LeadInquiry"]
    C1 --> S4["4. Round-Robin Assign\n(Next active Sales Rep)"]
    S4 --> S5["5. Schedule Follow-Up Task\n(Due within 24h SLA)"]
    M1 --> S6["6. Enqueue sync_jobs Record\n(Unique idempotency_key)"]
    S5 --> S6
    S6 --> S7["7. Log Audit Activity\n& Update Dashboard"]
```

### B. Background Sync, Outage Handling & Exponential Backoff

```mermaid
stateDiagram-v2
    [*] --> pending : Job enqueued
    pending --> processing : Worker picks due job
    processing --> succeeded : HubSpot 2xx OK (save hubspot_contact_id & hash)
    processing --> failed : Temporary error (429/5xx/timeout/outage) & attempts < max
    failed --> processing : next_retry_at reached (base * 2^(attempt-1))
    processing --> dead_letter : Permanent error (400/401/403) OR attempts >= max_attempts
    failed --> processing : Manual Retry button
    dead_letter --> processing : Manual Retry button
    succeeded --> [*]
```

### C. Bidirectional HubSpot Webhook Pipeline

1. **Receive** raw payload at `POST /api/webhooks/hubspot`.
2. **Verify** HMAC-SHA256 signature (`X-HubSpot-Signature-256`) using `hmac.compare_digest` — invalid signatures return `401` and are logged.
3. **Deduplicate** using `webhook_events.event_id` — duplicate deliveries return cleanly without re-applying updates.
4. **Prevent Sync Loops** — skip events with `origin="platform"` or where the canonical SHA-256 field hash matches `lead.last_payload_hash`.
5. **Resolve Conflicts** — enforce configured policy (`latest_timestamp_wins`, `hubspot_wins`, or `platform_wins`).
6. **Persist & Audit** — update local `Lead`, align timestamp/hash, and record `bidirectional_sync_inbound` in `activity_logs`.

---

## 7. Results & Verification

### Expected Functional Outcomes

| Area | Expected Outcome |
| :--- | :--- |
| **Lead Collection** | Automatic multi-channel ingestion without copy-pasting |
| **Data Quality** | Fewer duplicate customer records through email/phone normalization |
| **CRM Integration** | Reliable automated contact creation, update, and live retrieval in HubSpot |
| **Sales Workflow** | Fair, persistent round-robin lead distribution across active reps |
| **Follow-Ups** | Automated SLA-bound reminders preventing missed customer outreach |
| **Reliability** | Transient CRM failures automatically retried with exponential backoff |
| **Bidirectional Sync** | CRM edits reflect back locally without infinite webhook loops |
| **Monitoring** | Single-pane dashboard visibility into leads, sync jobs, errors, and activity |

*Note: Operational outcomes above describe the system's designed capabilities rather than measured enterprise production benchmarks.*

### Automated Verification Completed

All **16 automated tests** pass cleanly via Pytest (`.\.venv\Scripts\pytest.exe -v`):

- `test_leads_and_dedup.py` (5 tests) — email validation, full creation pipeline, normalized email + `+alias` merge, phone-number dedup merge, Gmail dot canonicalization.
- `test_assignment_and_followups.py` (3 tests) — `A → B → C → A` round-robin cycle, inactive rep skipping, 24h SLA task scheduling and completion.
- `test_sync_and_retries.py` (3 tests) — exponential backoff math, HubSpot outage failure → retry → recovery without duplicate contacts, `dead_letter` transition and idempotency keys.
- `test_webhooks_bidirectional.py` (3 tests) — invalid HMAC signature rejection (`401`), inbound bidirectional update + event deduplication, loop prevention + stale conflict resolution.
- `test_integrations_and_dashboard.py` (2 tests) — Google Sheets sample & CSV upload with dedup/error counts, health/metrics/dashboard rendering.

Live HubSpot connectivity was also verified against `api.hubapi.com` (`HTTP 200`), confirming real-time reading of contacts via `HubSpotClient.list_live_contacts()`.

---

## 8. Business Impact

### Illustrative Time-Savings Model (TechGrow Solutions)

Assuming a company receives **200 leads/day** and employees spend **3 minutes** manually entering and coordinating each lead:

| Metric | Before Automation | After Automation *(Illustrative 80% Reduction)* |
| :--- | :--- | :--- |
| **Manual time per lead** | 3.0 minutes | ~0.6 minutes |
| **Daily manual effort (200 leads)** | 600 min (**10 hours/day**) | 120 min (**2 hours/day**) |
| **Potential daily time saved** | — | **8 hours/day** |
| **Potential monthly savings (22 working days)** | — | **176 employee-hours/month** |

*Disclaimer: These figures are illustrative assumptions based on the hypothetical TechGrow Solutions scenario, not measured production achievements. Actual savings depend on lead volume, team process, and deployment context.*

### Additional Operational Benefits

1. **Faster Lead Response** — Leads enter HubSpot and receive an assigned rep and follow-up task within seconds instead of waiting for manual batch entry.
2. **Higher CRM Trust** — Deduplication and conflict-resolution rules eliminate conflicting records across marketing and sales teams.
3. **Improved Sales Coordination** — Balanced round-robin distribution prevents cherry-picking and double-calling the same prospect.
4. **Centralized Operational Visibility** — Managers immediately spot overdue follow-ups, failing sync jobs, and dead-letter exceptions.
5. **Resilient Background Processing** — Database-backed asynchronous retries protect lead delivery even during third-party CRM downtime.

---

## 9. Forward Deployed Engineering (FDE) Value

| FDE Skill | How This Project Demonstrates It |
| :--- | :--- |
| **Requirement Gathering** | Translates disconnected sales/marketing operations pain into clear automated workflows |
| **Problem Decomposition** | Separates ingestion, normalization, deduplication, assignment, follow-ups, queue, CRM adapter, and webhooks into clean modular services |
| **API Integration** | Production-style HubSpot CRM v3 REST integration with live/simulator parity |
| **System Reliability** | Idempotency keys, exponential backoff, dead-letter queue, HMAC webhook verification, loop prevention, and outage simulation |
| **Data Engineering** | Normalization pipelines, merge policies, audit lineage (`lead_inquiries`), and timestamp conflict resolution |
| **Business Communication** | Connects technical architecture directly to operational clarity and illustrative ROI |

---

## 10. Project Structure

```text
crm/
├── .github/
│   └── workflows/
│       └── ci.yml                   # GitHub Actions CI (compile check + pytest)
├── app/
│   ├── main.py                      # FastAPI app, lifespan, worker startup, dashboard route
│   ├── config.py                    # Pydantic settings loaded from .env
│   ├── database.py                  # SQLAlchemy 2.0 engine (SQLite default / PostgreSQL-ready)
│   ├── models.py                    # 10 relational ORM models
│   ├── schemas.py                   # Pydantic v2 request/response schemas
│   ├── seed.py                      # TechGrow Solutions demo reps & sample leads
│   ├── api/
│   │   ├── leads.py                 # Lead CRUD, filters, detail view, manual sync trigger
│   │   ├── dashboard.py             # KPIs, activity logs, runtime settings
│   │   ├── sync.py                  # Queue monitor, retries, outage toggle, HubSpot contacts
│   │   ├── followups.py             # Follow-up task filtering & completion
│   │   ├── reps.py                  # Sales rep management & rotation availability
│   │   ├── webhooks.py              # Verified HubSpot webhooks & inbound update simulator
│   │   ├── integrations.py          # Google Sheets CSV/URL/sample & bulk lead ingestion
│   │   └── serializers.py           # Clean ORM-to-Pydantic serializers
│   ├── services/
│   │   ├── normalization.py         # Email/phone normalization & payload SHA-256 hashing
│   │   ├── deduplication.py         # Duplicate lookup & field merge policies
│   │   ├── assignment.py            # Persistent round-robin rep assignment
│   │   ├── followups.py             # SLA-based follow-up task automation
│   │   ├── hubspot.py               # HubSpot CRM v3 API adapter + persistent simulator
│   │   ├── sync_queue.py            # Pure-Python asyncio worker & exponential backoff queue
│   │   ├── webhooks.py              # HMAC verification, dedup, loop & conflict protection
│   │   ├── sheets.py                # Google Sheets CSV parser & URL fetcher
│   │   ├── leads.py                 # Orchestrated 7-step lead ingestion & update service
│   │   ├── settings_store.py        # Runtime DB-backed settings helper
│   │   └── activity.py              # Audit log helper
│   ├── templates/
│   │   └── index.html               # Bootstrap 5 Monitoring Dashboard
│   └── static/
│       ├── css/styles.css           # Dashboard styling
│       └── js/app.js                # Live dashboard interactions & API client
├── tests/
│   ├── conftest.py                  # Isolated in-memory SQLite fixtures (simulator forced)
│   ├── test_leads_and_dedup.py
│   ├── test_assignment_and_followups.py
│   ├── test_sync_and_retries.py
│   ├── test_webhooks_bidirectional.py
│   └── test_integrations_and_dashboard.py
├── .env.example                     # Safe environment template
├── .gitignore                       # Excludes .env, .venv/, data/, caches, IDE files
├── CONTRIBUTING.md                  # Local dev & PR guidelines
├── LICENSE                          # MIT License
├── pyproject.toml                   # Project & pytest configuration
├── requirements.txt                 # Python dependencies
├── run.py                           # Convenience server launcher
└── README.md                        # Full project documentation
```

---

## 11. Step-by-Step Guide to Run the Project

### Prerequisites

- **Python 3.11+** (tested on Python 3.13.3)
- *(No Docker, Redis, or Celery needed)*

### Step 1: Clone or Open the Project

```powershell
cd C:\Users\ayush\Desktop\crm
```

### Step 2: Create & Activate a Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies

```powershell
pip install -r requirements.txt
```

### Step 4: Configure Environment Variables

Copy the template file to `.env`:

```powershell
Copy-Item .env.example .env
```

Choose your mode in `.env`:

- **Zero-setup Demo Mode (default):** Leave `DATABASE_URL=sqlite:///./data/crm_platform.db` and `HUBSPOT_ACCESS_TOKEN=` empty. Uses local SQLite and the built-in persistent HubSpot Simulator.
- **Live HubSpot CRM Mode:** Set your HubSpot Private App token (`crm.objects.contacts.read` & `crm.objects.contacts.write` scopes):
  ```env
  HUBSPOT_ACCESS_TOKEN=pat-na1-your-token-here
  HUBSPOT_WEBHOOK_SECRET=your-webhook-secret
  ```
  *(Set `SEED_DEMO_DATA=false` if you do not want the 4 TechGrow demo leads pushed into your live HubSpot portal on first startup.)*
- **PostgreSQL Mode (local Postgres or Neon):**
  ```env
  DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/smart_crm
  ```

### Step 5: Start the Application

```powershell
python run.py
```

Open in your browser:

| Surface | URL |
| :--- | :--- |
| **Monitoring Dashboard** | http://127.0.0.1:8000 |
| **Interactive Swagger API Docs** | http://127.0.0.1:8000/docs |
| **Health Check** | http://127.0.0.1:8000/health |

### Step 6: Try the Interactive Demo Walkthrough

1. **Duplicate Detection** — Go to **Integrations → Website Demo Request Form** and submit a lead using an existing email (e.g., `rahul.sharma@abctech.in`). Watch it merge into Rahul's record and appear inside his **Inquiry & Deduplication History**.
2. **Google Sheets Import** — Click **Import Sample Google Sheet** on the **Integrations** tab to ingest 4 campaign leads with automatic deduplication.
3. **Outage Simulation & Backoff Retries** — Go to **Sync & Retries**, click **Simulate HubSpot Outage**, add a new lead, watch the job fail and schedule exponential backoff retries, then click **Restore HubSpot CRM → Retry All Unresolved**.
4. **Bidirectional Sync** — Click any lead in **Leads Directory**, edit the phone/status under **Simulate Inbound HubSpot Update**, and click **Send HubSpot Webhook Event**. Inspect the **Inbound Webhook Events** log on the **Sync & Retries** tab.
5. **Round-Robin Pool** — Go to **Sales Reps**, pause one rep with the toggle switch, add new leads, and confirm rotation automatically skips the paused rep.

### Step 7: Run Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

*(Tests always run against an isolated in-memory SQLite DB with HubSpot simulator forced, so your `.env` live HubSpot account is never touched.)*

---

## 12. API Endpoint Reference

| Group | Method | Endpoint | Description |
| :--- | :--- | :--- | :--- |
| **Health** | `GET` | `/health` | Service status, DB type, HubSpot mode, worker status |
| **Leads** | `POST` | `/api/leads` | Ingest lead through the full 7-step automation pipeline |
| | `GET` | `/api/leads` | List/search/filter leads (`q`, `status`, `source`, `sync_status`, `duplicates_only`) |
| | `GET` | `/api/leads/{lead_id}` | Full lead detail with inquiries, follow-ups, sync jobs, and activities |
| | `PATCH` | `/api/leads/{lead_id}` | Update lead fields and enqueue HubSpot sync |
| | `DELETE` | `/api/leads/{lead_id}` | Delete a lead record |
| | `POST` | `/api/leads/{lead_id}/sync` | Trigger immediate HubSpot sync for a lead |
| **Dashboard** | `GET` | `/api/dashboard/metrics` | Real-time KPIs, breakdowns, ROI estimate, recent activity |
| | `GET` | `/api/dashboard/activity` | Filterable audit log (`level`, `event_type`, `limit`) |
| | `GET` / `PATCH` | `/api/settings` | Read or update SLA hours, conflict policy, merge policy, outage toggle |
| **Sync & Queue** | `GET` | `/api/sync/jobs` | List background sync jobs (`status` filter) |
| | `POST` | `/api/sync/jobs/{job_id}/retry` | Retry a single failed/dead-letter sync job immediately |
| | `POST` | `/api/sync/retry-failed` | Retry all unresolved sync jobs |
| | `POST` | `/api/sync/process-now` | Process all due pending/retry jobs immediately |
| | `GET` | `/api/sync/hubspot-contacts` | Fetch contacts from Live HubSpot API or Simulator store |
| | `POST` | `/api/sync/outage` | Toggle simulated HubSpot outage for retry testing |
| **Follow-Ups** | `GET` | `/api/followups` | List tasks (`status`, `assigned_rep_id`, `overdue_only`) |
| | `PATCH` | `/api/followups/{task_id}` | Complete, reschedule, or add notes to a follow-up task |
| **Sales Reps** | `GET` | `/api/reps` | List reps with assigned counts, open follow-ups, and `NEXT` pointer |
| | `POST` | `/api/reps` | Add a new sales rep to round-robin pool |
| | `PATCH` | `/api/reps/{rep_id}` | Update rep info or pause/resume availability |
| | `DELETE` | `/api/reps/{rep_id}` | Remove a sales rep |
| **Webhooks** | `POST` | `/api/webhooks/hubspot` | Verified HMAC-SHA256 inbound HubSpot webhook receiver |
| | `POST` | `/api/webhooks/hubspot/simulate-update` | Simulate an inbound HubSpot contact update from the UI |
| | `GET` | `/api/webhooks/events` | Audit log of received, deduplicated, ignored, and processed webhooks |
| **Integrations** | `GET` | `/api/integrations/google-sheets/sample-csv` | Download sample marketing campaign CSV |
| | `POST` | `/api/integrations/google-sheets/sample` | One-click sample campaign sheet import |
| | `POST` | `/api/integrations/google-sheets/csv` | Upload a CSV file exported from Google Sheets |
| | `POST` | `/api/integrations/google-sheets/url` | Fetch & import a publicly published Google Sheet CSV URL |
| | `POST` | `/api/integrations/bulk-leads` | Bulk JSON lead ingestion endpoint |

---

## 13. Configuration Reference

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `Smart CRM Integration & Automation Platform` | Display title in API docs & dashboard |
| `DATABASE_URL` | `sqlite:///./data/crm_platform.db` | SQLite default or `postgresql+psycopg://...` |
| `HUBSPOT_ACCESS_TOKEN` | *(empty)* | Set for live HubSpot CRM v3 API; empty uses simulator |
| `HUBSPOT_BASE_URL` | `https://api.hubapi.com` | HubSpot API base URL |
| `HUBSPOT_WEBHOOK_SECRET` | `dev-hubspot-webhook-secret` | Shared secret for HMAC-SHA256 webhook verification |
| `FOLLOWUP_SLA_HOURS` | `24` | Hours until auto-created follow-up task is due |
| `CONFLICT_RESOLUTION_POLICY` | `latest_timestamp_wins` | `latest_timestamp_wins` · `hubspot_wins` · `platform_wins` |
| `DUPLICATE_MERGE_POLICY` | `fill_missing_and_prefer_newer` | `fill_missing_and_prefer_newer` · `fill_missing_only` · `overwrite_with_incoming` |
| `WORKER_ENABLED` | `true` | Enable pure-Python DB-backed background worker on startup |
| `WORKER_POLL_INTERVAL_SECONDS` | `1.5` | How often the worker polls `sync_jobs` |
| `SYNC_MAX_ATTEMPTS` | `5` | Attempts before a failing job moves to `dead_letter` |
| `SYNC_BACKOFF_BASE_SECONDS` | `3.0` | Base delay for exponential backoff |
| `SYNC_BACKOFF_MAX_SECONDS` | `120.0` | Maximum backoff cap between retry attempts |
| `SEED_DEMO_DATA` | `true` | Seed TechGrow Solutions reps & demo leads on empty DB |

---

*Built as a Forward Deployed Engineering demonstration project showcasing reliable API integration, workflow automation, data quality engineering, and operational observability.*
