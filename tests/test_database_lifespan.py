import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.database import session as database
from backend.app.database.models import EvaluationRun


def add_interrupted_run(db):
    run = EvaluationRun(
        run_id="RUN-STARTUP-RECOVERY",
        baseline_version="v1.0.0",
        candidate_version="v1.0.1",
        total_tests=32,
        passed=0,
        job_status="RUNNING",
        release_decision="REVIEW",
    )
    db.add(run)
    db.commit()
    return run


def test_testclient_startup_recovers_runs_in_the_request_database(db):
    run = add_interrupted_run(db)

    with TestClient(main.app) as client:
        # The normal endpoint can use the baseline seeded by this lifespan.
        response = client.get("/api/customer/active-agent")
        assert response.status_code == 200
        assert response.json()["approved_evaluation_id"] == "SEED-BASELINE"
        db.refresh(run)
        assert run.job_status == "FAILED"
        assert run.release_decision == "REVIEW"
        assert run.completed_at is not None


def test_failed_startup_does_not_skip_recovery_on_retry(db, monkeypatch):
    run = add_interrupted_run(db)

    def fail_recovery(_db):
        raise RuntimeError("recovery failed")

    with monkeypatch.context() as patch:
        patch.setattr(main, "mark_interrupted_jobs_incomplete", fail_recovery)
        with pytest.raises(RuntimeError, match="recovery failed"):
            with TestClient(main.app):
                pytest.fail("The application must not serve after failed recovery")

    with TestClient(main.app):
        db.refresh(run)
        assert run.job_status == "FAILED"
        assert run.release_decision == "REVIEW"


def test_memory_database_survives_thread_handoff_and_is_rebuilt_on_restart():
    # No file fixture: the test process's default engine uses in-memory SQLite.
    assert database.engine.url.database == ":memory:"
    database.init_db()  # Initialize on the pytest thread before lifespan starts.
    try:
        for _ in range(2):
            with TestClient(main.app) as client:
                response = client.get("/api/customer/active-agent")
                assert response.status_code == 200
                assert response.json()["approved_evaluation_id"] == "SEED-BASELINE"
    finally:
        database.dispose_db()
