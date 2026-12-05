import os
import sys
from threading import Event
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

# Set a safe default before importing any application module. All database-backed
# fixtures below use their own temporary SQLite files, including application startup.
os.environ["APP_ENV"] = "test"
os.environ["AGENT_DEFAULT_ENVIRONMENT"] = "sandbox"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy.engine import URL

from backend.app.main import app
from backend.app.database import session as database
from backend.app.banking.simulator import banking_simulator

# A separate temporary SQLite file per test permits independent DBAPI connections.
# Never share one in-memory connection or ORM Session across API/worker threads.
@pytest.fixture(scope="function")
def db(tmp_path, monkeypatch):
    from backend.app.services import evaluation_service

    test_url = URL.create("sqlite", database=str(tmp_path / "agentshield-test.sqlite3"))
    engine = create_engine(
        test_url,
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.commit()
    database.Base.metadata.create_all(bind=engine)
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", testing_session)
    monkeypatch.setattr(database, "_db_initialized", False)

    # Lifespans and direct service tests use the same worker ownership and database.
    monkeypatch.setattr(evaluation_service, "_ACTIVE_EXECUTOR", None)
    monkeypatch.setattr(evaluation_service, "_SHUTDOWN_REQUESTED", Event())
    monkeypatch.setattr(evaluation_service, "_CANCEL_FLAGS", {})
    evaluation_service.prepare_evaluation_workers()
    session = testing_session()
    try:
        yield session
    finally:
        # Release any test-thread transaction before waiting for worker commits.
        session.close()
        try:
            evaluation_service.shutdown_evaluation_workers()
        finally:
            database.dispose_db()


@pytest.fixture(scope="function")
def client(db):
    """Run the actual lifespan and request dependencies on the same test engine."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_simulator():
    """Reset simulated banking environment before every test."""
    banking_simulator.reset()
    yield
    banking_simulator.reset()
