# Contributing

Thank you for contributing to the **Smart CRM Integration & Automation Platform**.

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Code Organization

- `app/api/` — HTTP route handlers only (keep business logic in `app/services/`).
- `app/services/` — Domain logic (normalization, deduplication, assignment, follow-ups, HubSpot adapter, retry queue, webhooks, Sheets).
- `app/models.py` & `app/schemas.py` — SQLAlchemy ORM models and Pydantic v2 DTOs.
- `tests/` — Automated pytest suite (always uses an isolated in-memory SQLite DB with HubSpot simulator forced).

## Before Opening a Pull Request

1. Never commit `.env`, API tokens, webhook secrets, or local database files (`data/*.db`).
2. Verify Python syntax and run all tests:
   ```powershell
   python -m compileall -q app tests run.py
   .\.venv\Scripts\pytest.exe -v
   ```
3. Add or update tests for any new API endpoint, service rule, or bug fix.
