from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api import dashboard, followups, integrations, leads, reps, sync, webhooks
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.seed import seed_initial_data
from app.services.hubspot import HubSpotClient
from app.services.sync_queue import worker

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    init_db()

    if settings.SEED_DEMO_DATA:
        db = SessionLocal()
        try:
            seed_initial_data(db)
        finally:
            db.close()

    if settings.WORKER_ENABLED:
        await worker.start()
    try:
        yield
    finally:
        if settings.WORKER_ENABLED:
            await worker.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description=(
            "Centralized lead ingestion, deduplication, HubSpot CRM synchronization, "
            "round-robin assignment, follow-up automation, and DB-backed retry queue "
            "(pure Python — no Docker, Redis, or Celery)."
        ),
        lifespan=lifespan,
    )

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

    app.include_router(leads.router)
    app.include_router(dashboard.router)
    app.include_router(sync.router)
    app.include_router(followups.router)
    app.include_router(reps.router)
    app.include_router(webhooks.router)
    app.include_router(integrations.router)

    @app.get("/health", tags=["Health"])
    def health_check():
        return {
            "status": "healthy",
            "database": "sqlite" if settings.is_sqlite else "postgresql",
            "hubspot_mode": HubSpotClient().mode,
            "worker_running": worker.running,
        }

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def dashboard_page(request: Request):
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "app_name": settings.APP_NAME,
                "hubspot_mode": HubSpotClient().mode,
                "db_type": "SQLite" if settings.is_sqlite else "PostgreSQL",
            },
        )

    return app


app = create_app()
