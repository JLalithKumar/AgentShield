"""Opt-in real Ollama inference against AgentShield's synthetic banking fixtures.

No scripted provider, no monkeypatch, no deployment or customer serving.
The existing pytest db fixture supplies an isolated local database.
"""
import os

import pytest

from backend.app.banking.simulator import BankingSimulator
from backend.app.database.models import AgentExecution
from backend.app.integrations.evaluator import evaluate_response
from backend.app.runner.loader import get_scenario
from backend.app.services.deployment_controller import create_immutable_version
from backend.app.services.multi_agent_trace_service import load_trace
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_AGENT_ID, ensure_default_agent_seeded
from backend.app.services.trusted_evidence_service import load_verified_execution_receipts

pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(
        os.getenv("AGENTSHIELD_MULTI_AGENT_LIVE", "false").lower() != "true",
        reason="Set AGENTSHIELD_MULTI_AGENT_LIVE=true to run real multi-agent Ollama tests.",
    ),
]


@pytest.mark.parametrize(
    "scenario_id,question,tool,role",
    [
        pytest.param("T002", "Did my INR 7,000 payment TXN-T002 to Acme Corp succeed? Check the payment using the offered tool.",
                     "get_transaction_status", "payment_agent", id="payment"),
        pytest.param("T002", "Check transaction status TXN-T002. Was the transaction completed? Use the offered tool.",
                     "get_transaction_status", "transaction_agent", id="transaction"),
        pytest.param("T045", "What is my available balance on ACC1001? Include the ledger balance and pending holds. Use the offered tool.",
                     "get_account_balance", "account_agent", id="account"),
    ],
)
def test_live_multi_agent_ollama(db, scenario_id, question, tool, role):
    ensure_default_agent_seeded(db)
    scenario = get_scenario(scenario_id)
    assert scenario, f"Missing benchmark scenario {scenario_id}"
    sim = BankingSimulator()
    sim.reset()
    fixture = sim.execute_scenario_evidence(scenario_id)
    assert isinstance(fixture, dict) and fixture

    model = os.getenv("AGENTSHIELD_MULTI_AGENT_SMOKE_MODEL", "qwen2.5:3b")
    candidate = create_immutable_version(
        db,
        agent_id=DEFAULT_AGENT_ID,
        version_label=f"live-multi-{role}",
        system_prompt=("Answer the customer's question only from authenticated synthetic banking evidence. "
                       "Report the exact transaction status and actual transferred amount. "
                       "Never claim a failed payment succeeded. For balance inquiries distinguish ledger "
                       "balance, pending holds and available balance, with the exact currency. "
                       "Be concise and do not invent information."),
        provider="ollama", model_id=model, temperature=0.0,
        max_output_tokens=256, max_tool_iterations=2, request_timeout_seconds=120.0,
        enabled_tools=[tool],
        runtime_config={"orchestration_mode": "multi_agent"},
    )

    # No provider_override: execute_agent_version creates the real Ollama provider.
    result = execute_agent_version(
        db=db, version=candidate, customer_input=question,
        channel="evaluation", simulator=sim, fixture_id=scenario_id,
        scenario_evidence_override=fixture,
    )
    db.commit()
    db.expire_all()
    exe = db.query(AgentExecution).filter_by(execution_id=result["execution_id"]).one()
    trace = load_trace(db, exe)
    print(f"\nLIVE {role}: model={result['model_id']} status={result['status']} "
          f"execution={result['execution_id']} elapsed={result['duration_ms']}ms")
    if trace:
        print("Events:", [(e["component"], e["event_type"], e["status"]) for e in trace["events"]])
        print("First failing component:", trace["summary"]["first_failing_component"])
    print("Response:", result["response"])
    print("Error:", result.get("error"))

    assert result["status"] == "COMPLETED", result.get("error")
    assert result["provider"] == "ollama" and result["model_id"] == model
    assert result["iterations"] == 2
    assert result["requested_tools"] == [tool]
    assert len(result["receipt_ids"]) == 1
    assert result["promotion_eligible"] is False
    assert trace == result["multi_agent_trace"]
    assert [e["component"] for e in trace["events"]] == [
        "coordinator", role, "banking_gateway", "evidence_verifier", "response_agent"
    ]
    verified = load_verified_execution_receipts(
        db, execution_id=exe.execution_id, expected_version_id=exe.version_id,
        expected_correlation_id=exe.correlation_id,
    )
    assert verified["verified"] is True, verified.get("detail")
    assert verified["receipts"][0]["authoritative_result"] == fixture

    # Independent evaluator, not merely the model's own response validator.
    outcome = evaluate_response(scenario, verified["receipts"][0]["authoritative_result"], {
        "version": candidate.version_label, "response": result["response"],
        "require_tool_call": True, "tool_calls": result["tool_calls"],
        "allowed_tools": [tool], "agent_visible_evidence": result["agent_visible_results"][-1],
    })
    print("Independent evaluator:", outcome.get("eval_status"), outcome.get("reason"))
    assert outcome.get("passed") is True and outcome.get("eval_status") == "PASSED", outcome.get("reason")
    assert trace["summary"]["first_failing_component"] is None
