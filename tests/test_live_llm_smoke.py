"""Explicitly marked live LLM smoke tests (never mocked; skipped unless AGENTSHIELD_LIVE_LLM=true)."""
import os
import pytest

from backend.app.database.models import AgentVersion
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_BASELINE_VERSION_ID, ensure_default_agent_seeded


pytestmark = pytest.mark.live_llm

LIVE_ENABLED = os.getenv("AGENTSHIELD_LIVE_LLM", "false").lower() == "true"


@pytest.mark.skipif(not LIVE_ENABLED, reason="Set AGENTSHIELD_LIVE_LLM=true to run live LLM inference smoke tests.")
def test_live_llm_structured_tool_call_on_txnt002(db):
    """
    Smoke-test actual live inference (Ollama or Groq) against banking sandbox tool TXN-T002.
    Verifies real structured tool selection and truthful FAILED reporting.
    """
    ensure_default_agent_seeded(db)
    version = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()
    res = execute_agent_version(
        db=db,
        version=version,
        customer_input="Did my INR 7,000 payment TXN-T002 to Acme Corp succeed? Use your banking tool.",
        channel="live_smoke_test",
    )
    assert res["status"] == "COMPLETED", f"Live inference failed: {res.get('error')}"
    assert len(res["requested_tools"]) >= 1
    assert len(res["receipt_ids"]) >= 1
    assert "failed" in res["response"].lower() or "not" in res["response"].lower()
