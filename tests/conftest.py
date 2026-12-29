import os

# Disable background polling and seeding before importing app modules
os.environ["WORKER_ENABLED"] = "false"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["HUBSPOT_ACCESS_TOKEN"] = ""
os.environ["HUBSPOT_WEBHOOK_SECRET"] = "test-webhook-secret"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.models import SalesRep


@pytest.fixture()
def db_session():
    get_settings.cache_clear()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def seeded_reps(db_session):
    reps = [
        SalesRep(name="Rep A", email="rep.a@techgrow.io", role="AE", is_active=True),
        SalesRep(name="Rep B", email="rep.b@techgrow.io", role="AE", is_active=True),
        SalesRep(name="Rep C", email="rep.c@techgrow.io", role="AE", is_active=True),
    ]
    db_session.add_all(reps)
    db_session.commit()
    return reps


@pytest.fixture()
def client(db_session, seeded_reps):
    app = create_app()

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
