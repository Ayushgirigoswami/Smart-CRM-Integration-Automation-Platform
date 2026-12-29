from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Smart CRM Integration & Automation Platform"
    APP_ENV: str = "development"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Zero-setup SQLite default; set to postgresql+psycopg://... for PostgreSQL
    DATABASE_URL: str = "sqlite:///./data/crm_platform.db"

    # HubSpot Integration (empty token => built-in persistent simulator)
    HUBSPOT_ACCESS_TOKEN: str = ""
    HUBSPOT_BASE_URL: str = "https://api.hubapi.com"
    HUBSPOT_WEBHOOK_SECRET: str = "dev-hubspot-webhook-secret"

    # Workflow policies
    FOLLOWUP_SLA_HOURS: int = 24
    CONFLICT_RESOLUTION_POLICY: Literal[
        "latest_timestamp_wins", "hubspot_wins", "platform_wins"
    ] = "latest_timestamp_wins"
    DUPLICATE_MERGE_POLICY: Literal[
        "fill_missing_and_prefer_newer", "fill_missing_only", "overwrite_with_incoming"
    ] = "fill_missing_and_prefer_newer"

    # Pure-Python DB-backed background worker (replaces Celery + Redis)
    WORKER_ENABLED: bool = True
    WORKER_POLL_INTERVAL_SECONDS: float = 1.5
    SYNC_MAX_ATTEMPTS: int = 5
    SYNC_BACKOFF_BASE_SECONDS: float = 3.0
    SYNC_BACKOFF_MAX_SECONDS: float = 120.0

    # Seed realistic demo leads/reps on first start
    SEED_DEMO_DATA: bool = True

    @property
    def is_hubspot_live(self) -> bool:
        return bool(self.HUBSPOT_ACCESS_TOKEN and self.HUBSPOT_ACCESS_TOKEN.strip())

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    def ensure_data_dir(self) -> None:
        if self.is_sqlite and "./data/" in self.DATABASE_URL:
            Path("data").mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
