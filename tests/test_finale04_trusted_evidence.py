"""Integration tests for strict database-backed HMAC evidence verification."""
import json

import pytest
from sqlalchemy import text

from backend.app.banking.receipts import create_tool_receipt
from backend.app.database.models import AgentExecution, AgentVersion
from backend.app.services.hashing import compute_receipt_payload_hash
from backend.app.services.seed_service import (
    DEFAULT_AGENT_ID,
    DEFAULT_BASELINE_VERSION_ID,
    ensure_default_agent_seeded,
)
from backend.app.services.trusted_evidence_service import load_verified_execution_receipts


def _seed(db, *, bound=True, stale=False, extra=False, missing=False):
    ensure_default_agent_seeded(db)
    version = db.query(AgentVersion).filter(
        AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID
    ).first()
    args = {"transaction_id": "TXN-T002"}
    result = {"transaction_id": "TXN-T002", "status": "FAILED", "amount_transferred": 0.0}
    receipt = create_tool_receipt(
        db, correlation_id="CORR-STRICT-1",
        execution_id="EXE-STRICT-1" if bound else None,
        agent_version_id=version.version_id if bound else None,
        tool_name="verify_payment", validated_args=args,
        authoritative_result=result,
        freshness_state="STALE_BALANCE_CACHE" if stale else None,
    )
    if extra:
        create_tool_receipt(
            db, correlation_id="CORR-STRICT-1", execution_id="EXE-STRICT-1",
            agent_version_id=version.version_id, tool_name="verify_payment",
            validated_args=args, authoritative_result=result,
        )
    db.add(AgentExecution(
        execution_id="EXE-STRICT-1", correlation_id="CORR-STRICT-1",
        agent_id=DEFAULT_AGENT_ID, version_id=version.version_id,
        config_hash=version.config_hash, provider="ollama",
        model_id="qwen2.5:3b", channel="evaluation",
        customer_input="Check payment", final_response="Payment failed.",
        requested_tools_json=json.dumps(["verify_payment"]),
        validated_args_json=json.dumps([{"tool": "verify_payment", "arguments": args}]),
        receipt_ids_json=json.dumps(["RCP-MISSING"] if missing else [receipt["receipt_id"]]),
        duration_ms=1, status="COMPLETED",
    ))
    db.commit()
    return receipt


def _load(db, **overrides):
    params = dict(
        execution_id="EXE-STRICT-1", expected_correlation_id="CORR-STRICT-1",
        expected_version_id=DEFAULT_BASELINE_VERSION_ID,
    )
    params.update(overrides)
    return load_verified_execution_receipts(db, **params)


def test_authenticated_persisted_receipt(db):
    receipt = _seed(db)
    result = _load(db)
    assert result["verified"] is True
    assert result["status"] == "VERIFIED"
    assert result["receipts"][0]["receipt_id"] == receipt["receipt_id"]
    assert result["receipts"][0]["authoritative_result"]["status"] == "FAILED"


@pytest.mark.parametrize("options", [
    {"bound": False}, {"extra": True}, {"missing": True}, {"stale": True},
])
def test_invalid_receipt_never_returns_authoritative_data(db, options):
    _seed(db, **options)
    result = _load(db)
    assert result["verified"] is False
    assert result["receipts"] == []


@pytest.mark.parametrize("overrides", [
    {"expected_version_id": "WRONG-VERSION"},
    {"expected_correlation_id": "WRONG-CORRELATION"},
    {"execution_id": "NONEXISTENT"},
])
def test_wrong_execution_context_rejected(db, overrides):
    _seed(db)
    result = _load(db, **overrides)
    assert result["verified"] is False
    assert result["receipts"] == []


def test_plain_hash_forgery_rejected(db):
    receipt = _seed(db)
    forged = {"transaction_id": "TXN-T002", "status": "SUCCESS", "amount_transferred": 7000.0}
    db.execute(text(
        "UPDATE banking_tool_receipts SET authoritative_result_json = :res, "
        "payload_hash = :ph WHERE receipt_id = :rid"
    ), {
        "res": json.dumps(forged, sort_keys=True),
        "ph": compute_receipt_payload_hash(receipt["validated_args"], forged),
        "rid": receipt["receipt_id"],
    })
    db.commit()
    result = _load(db)
    assert result["verified"] is False
    assert result["status"] == "TAMPERED"
    assert result["receipts"] == []
