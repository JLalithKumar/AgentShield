import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from typing import Optional
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy.engine import URL
from concurrent.futures import ThreadPoolExecutor

from backend.app.main import app
from backend.app.database.session import Base, get_db
from backend.app.database import models  # Ensure all models are registered on Base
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
    Base.metadata.create_all(bind=engine)
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = testing_session()
    # Use a fresh executor so no asynchronous job survives the database fixture.
    executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="test-eval-worker")
    monkeypatch.setattr(evaluation_service, "_ACTIVE_EXECUTOR", executor)
    try:
        yield session
    finally:
        # Release any test-thread transaction before waiting for worker commits.
        session.close()
        with evaluation_service._JOB_LOCK:
            for flag in evaluation_service._CANCEL_FLAGS.values():
                flag.set()
        try:
            executor.shutdown(wait=True)
        finally:
            engine.dispose()


@pytest.fixture(scope="function")
def client(db):
    """API requests use separate sessions bound to this test's temporary database."""
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())

    def override_get_db():
        with testing_session() as request_session:
            yield request_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def reset_simulator():
    """Reset simulated banking environment before every test."""
    banking_simulator.reset()
    yield
    banking_simulator.reset()
