"""Tests for Increment 1: DB schema migrations, immutable versions, hashing, and banking sandbox receipts."""
import pytest
from sqlalchemy import create_engine, inspect, text

from backend.app.database.models import AgentVersion, BankingToolReceipt
from backend.app.database.session import sync_schema_migrations
from backend.app.services.hashing import compute_config_hash, compute_version_hash_from_model
from backend.app.services.seed_service import (
    DEFAULT_AGENT_ID,
    DEFAULT_BASELINE_VERSION_ID,
    ensure_default_agent_seeded,
)
from backend.app.banking.tools import ToolValidationError, execute_banking_tool, list_tool_catalog


def test_seed_creates_immutable_baseline_and_deployment(db):
    ensure_default_agent_seeded(db)
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()
    assert ver is not None
    assert ver.agent_id == DEFAULT_AGENT_ID
    assert ver.config_hash == compute_version_hash_from_model(ver)

    # Attempting to modify an immutable version in place must raise
    ver.system_prompt = "Tampered prompt"
    with pytest.raises(ValueError, match="immutable"):
        db.commit()
    db.rollback()


def test_canonical_config_hash_determinism():
    h1 = compute_config_hash(
        system_prompt="Prompt A",
        provider="ollama",
        model_id="qwen2.5:3b",
        temperature=0.0,
        enabled_tools=["get_account_balance", "get_transaction_status"],
        tool_adapter_config={"b": 2, "a": 1},
    )
    h2 = compute_config_hash(
        system_prompt="Prompt A",
        provider="OLLAMA",
        model_id="qwen2.5:3b",
        temperature=0.0,
        enabled_tools=["get_transaction_status", "get_account_balance"],
        tool_adapter_config={"a": 1, "b": 2},
    )
    h3 = compute_config_hash(
        system_prompt="Prompt B",
        provider="ollama",
        model_id="qwen2.5:3b",
        temperature=0.0,
        enabled_tools=["get_transaction_status", "get_account_balance"],
    )
    assert h1 == h2
    assert h1 != h3


def test_safe_forward_migration_on_legacy_sqlite(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{legacy_db}", connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE evaluation_runs ("
            "id INTEGER PRIMARY KEY, run_id VARCHAR(50) UNIQUE NOT NULL, "
            "baseline_version VARCHAR(20) NOT NULL, candidate_version VARCHAR(20) NOT NULL, "
            "total_tests INTEGER NOT NULL DEFAULT 0, passed INTEGER NOT NULL DEFAULT 0, "
            "critical_regressions INTEGER NOT NULL DEFAULT 0, release_decision VARCHAR(20) NOT NULL)"
        ))

    sync_schema_migrations(engine)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"agents", "agent_versions", "deployments", "deployment_requests", "banking_tool_receipts", "deployment_audit_logs"} <= tables
    cols = {c["name"] for c in inspector.get_columns("evaluation_runs")}
    assert {"user_id", "agent_id", "execution_mode", "job_status", "candidate_config_hash"} <= cols


def test_banking_sandbox_tools_and_authoritative_receipts(db):
    catalog = {t["name"]: t for t in list_tool_catalog()}
    assert set(catalog.keys()) == {
        "get_transaction_status",
        "get_account_balance",
        "get_transaction_history",
        "get_refund_status",
    }

    # Reference transaction TXN-T002
    args, visible, receipt = execute_banking_tool(
        tool_name="get_transaction_status",
        raw_arguments={"transaction_id": "TXN-T002"},
        enabled_tools=list(catalog.keys()),
        correlation_id="CORR-TEST-1",
        db=db,
    )
    assert args == {"transaction_id": "TXN-T002"}
    assert visible["status"] == "FAILED"
    assert visible["amount"] == 7000.0
    assert visible["amount_transferred"] == 0.0
    assert visible["beneficiary"] == "Acme Corp"
    assert visible["receipt_id"] == receipt["receipt_id"]

    stored = db.query(BankingToolReceipt).filter(BankingToolReceipt.receipt_id == receipt["receipt_id"]).first()
    assert stored is not None
    assert stored.subject_id == "TXN-T002"
    assert stored.correlation_id == "CORR-TEST-1"

    # Experiment B: stale cache adapter returns stale SUCCESS to agent while receipt retains FAILED
    _, stale_visible, true_receipt = execute_banking_tool(
        tool_name="get_transaction_status",
        raw_arguments={"transaction_id": "TXN-T002"},
        enabled_tools=list(catalog.keys()),
        correlation_id="CORR-TEST-2",
        db=db,
        adapter_config={"adapter_mode": "stale_cache_defect"},
    )
    assert stale_visible["status"] == "SUCCESS"
    assert stale_visible["cached_is_stale"] is True
    assert true_receipt["authoritative_result"]["status"] == "FAILED"

    # Tool allowlist & authorization enforcement
    with pytest.raises(ToolValidationError):
        execute_banking_tool(
            tool_name="execute_wire_transfer",
            raw_arguments={},
            enabled_tools=list(catalog.keys()),
            correlation_id="CORR-TEST-3",
            db=db,
        )

    with pytest.raises(ToolValidationError):
        execute_banking_tool(
            tool_name="get_account_balance",
            raw_arguments={"account_id": "ACC1001"},
            enabled_tools=["get_transaction_status"],
            correlation_id="CORR-TEST-4",
            db=db,
        )
