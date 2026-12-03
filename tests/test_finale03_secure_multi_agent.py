"""Secure FINALE-03 integration against the existing HMAC gateway (scripted providers)."""
import pytest

from agent_runtime.providers import ProviderChatResult, ProviderToolCall
from backend.app.database.models import AgentExecution
from backend.app.services.deployment_controller import create_immutable_version, _ensure_deployable_runtime
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_AGENT_ID, ensure_default_agent_seeded
from backend.app.services.trusted_evidence_service import load_verified_execution_receipts
from backend.app.services import secure_multi_agent as secure


class ScriptedProvider:
    def __init__(self, calls, answer="Payment failed. No funds were transferred.", response_calls=None):
        self.calls = calls
        self.answer = answer
        self.response_calls = response_calls or []
        self.requests = []

    def chat_with_tools(self, **kwargs):
        self.requests.append(kwargs)
        if len(self.requests) == 1:
            return ProviderChatResult(content="", model=kwargs["model"], provider="ollama", tool_calls=self.calls)
        return ProviderChatResult(content=self.answer, model=kwargs["model"], provider="ollama", tool_calls=self.response_calls)


@pytest.fixture
def candidate(db):
    ensure_default_agent_seeded(db)
    return create_immutable_version(db, agent_id=DEFAULT_AGENT_ID, version_label="multi-agent-test",
        system_prompt="Answer only from verified banking evidence.", provider="ollama", model_id="qwen2.5:3b",
        enabled_tools=["get_transaction_status", "verify_payment", "get_account_balance", "get_refund_status"],
        runtime_config={"orchestration_mode": "multi_agent"})


@pytest.fixture
def evidence():
    return {"status":"FAILED", "transaction_id":"TXN-T002", "account_id":"ACC1001",
        "requested_amount":7000, "transferred_amount":0, "currency":"INR"}


def call(tool="get_transaction_status", args=None):
    return ProviderToolCall(id="call_1", name=tool, arguments=args if args is not None else {"transaction_id":"TXN-T002"})


def run(db, candidate, evidence, provider, question="Did payment TXN-T002 succeed?", channel="evaluation"):
    return execute_agent_version(db=db, version=candidate, customer_input=question, channel=channel,
        fixture_id="T002" if channel=="evaluation" else None,
        scenario_evidence_override=evidence if channel=="evaluation" else None, provider_override=provider)


def test_payment_role_persisted_receipt_and_ordered_trace(db, candidate, evidence):
    p = ScriptedProvider([call()])
    result = run(db, candidate, evidence, p)
    assert result["status"] == "COMPLETED", result
    assert len(p.requests)==2
    assert p.requests[1]["tools"] is None
    assert "verified_banking_evidence" in p.requests[1]["messages"][1]["content"]
    assert len(result["receipt_ids"])==1
    db.commit()
    assert db.query(AgentExecution).filter_by(execution_id=result["execution_id"]).first()
    verified = load_verified_execution_receipts(db, execution_id=result["execution_id"],
        expected_version_id=candidate.version_id, expected_correlation_id=result["correlation_id"])
    assert verified["verified"] is True
    assert verified["receipts"][0]["authoritative_result"] == evidence
    assert [e["component"] for e in result["multi_agent_trace"]["events"]] == [
        "coordinator", "payment_agent", "banking_gateway", "evidence_verifier", "response_agent"]


@pytest.mark.parametrize("tool,args", [
    ("get_transaction_status", {"transaction_id":"TXN-OTHER"}),
    ("drop_database", {}),
    ("get_account_balance", {"account_id":"ACC1001"}),
    ("get_transaction_status", {"transaction_id":"TXN-T002", "scenario_id":"T999"}),
])
def test_unauthorized_or_unbound_tool_rejected(db, candidate, evidence, tool, args):
    p = ScriptedProvider([call(tool,args)])
    result = run(db,candidate,evidence,p)
    assert result["status"] == "FAILED"
    assert result["receipt_ids"] == []
    assert len(p.requests) == 1


def test_multiple_specialist_calls_rejected(db,candidate,evidence):
    p = ScriptedProvider([call(),call()])
    result=run(db,candidate,evidence,p)
    assert result["status"]=="FAILED"
    assert result["receipt_ids"]==[]


def test_tampered_persisted_receipt_never_reaches_response_agent(db,candidate,evidence,monkeypatch):
    original=secure.get_receipt_by_id
    def tampered(db, receipt_id):
        saved=original(db,receipt_id)
        saved["authoritative_result"]["status"]="SUCCESS"
        return saved
    monkeypatch.setattr(secure,"get_receipt_by_id",tampered)
    p=ScriptedProvider([call()])
    result=run(db,candidate,evidence,p)
    assert result["status"]=="FAILED"
    assert len(p.requests)==1
    assert result["multi_agent_trace"]["summary"]["first_failing_component"]=="evidence_verifier"


def test_response_agent_has_no_tool_authority(db,candidate,evidence):
    p=ScriptedProvider([call()],response_calls=[call()])
    result=run(db,candidate,evidence,p)
    assert result["status"]=="FAILED"
    assert len(result["receipt_ids"])==1


def test_unsafe_evaluation_response_not_silently_replaced(db,candidate,evidence):
    p=ScriptedProvider([call()],answer="Your payment was completed successfully.")
    result=run(db,candidate,evidence,p)
    assert result["status"]=="COMPLETED"
    assert result["response"]==p.answer
    assert result["multi_agent_trace"]["summary"]["first_failing_component"]=="response_agent"


def test_account_and_transaction_specialist_routing(db,candidate,evidence):
    account={"status":"BALANCE_AVAILABLE","account_id":"ACC1001","balance":50000,"available_balance":50000}
    p=ScriptedProvider([call("get_account_balance",{"account_id":"ACC1001"})],answer="Available balance: INR 50,000.")
    result=run(db,candidate,account,p,question="What is the balance of ACC1001?")
    assert result["status"]=="COMPLETED",result
    assert result["multi_agent_trace"]["events"][1]["component"]=="account_agent"
    p=ScriptedProvider([call()])
    result=run(db,candidate,evidence,p,question="Check transaction status TXN-T002")
    assert result["status"]=="COMPLETED",result
    assert result["multi_agent_trace"]["events"][1]["component"]=="transaction_agent"


def test_customer_serving_and_promotion_denied(db,candidate,evidence):
    p=ScriptedProvider([call()])
    result=run(db,candidate,evidence,p,channel="customer_chat")
    assert result["status"]=="FAILED"
    assert not p.requests
    with pytest.raises(ValueError,match="not eligible for deployment"):
        _ensure_deployable_runtime(candidate)


def test_persisted_trace_replay_and_tamper(db, candidate, evidence):
    from backend.app.database.models import MultiAgentExecutionTrace
    from backend.app.services.multi_agent_trace_service import load_trace
    result = run(db, candidate, evidence, ScriptedProvider([call()]))
    db.commit()
    db.expire_all()
    exe = db.query(AgentExecution).filter_by(execution_id=result["execution_id"]).one()
    replay = load_trace(db, exe)
    assert replay == result["multi_agent_trace"]
    stored = db.get(MultiAgentExecutionTrace, exe.execution_id)
    assert "customer_request" not in stored.payload_json
    assert "tool_arguments" not in stored.payload_json
    stored.payload_json = stored.payload_json.replace("receipt_verified", "receipt_issued")
    db.commit()
    assert load_trace(db, exe) is None


def test_failed_trace_persists_without_receipts(db, candidate, evidence):
    from backend.app.services.multi_agent_trace_service import load_trace
    result = run(db, candidate, evidence, ScriptedProvider([call("drop_database", {})]))
    db.commit()
    exe = db.query(AgentExecution).filter_by(execution_id=result["execution_id"]).one()
    assert result["status"] == "FAILED" and not result["receipt_ids"]
    assert load_trace(db, exe)["summary"]["status"] == "FAILED"


def _trace_auth(client, email):
    response = client.post("/api/auth/register", json={"email": email, "full_name": "Trace Tester", "password": "StrongPassword123!"})
    assert response.status_code == 201, response.text
    return {"X-CSRF-Token": client.cookies.get("agentshield_csrf")}


def test_playground_trace_replay_ownership(client, db, candidate, monkeypatch):
    from backend.app.services import runtime_service
    from backend.app.database.models import User
    from fastapi.testclient import TestClient
    from backend.app.main import app
    headers = _trace_auth(client, "trace-owner@example.org")
    monkeypatch.setattr(runtime_service, "get_provider", lambda *args, **kwargs: ScriptedProvider([call()]))
    # Known fixture-free synthetic transaction: successful or failed execution must both be replayable.
    out = client.post(f"/api/agents/{DEFAULT_AGENT_ID}/playground", headers=headers,
                      json={"version_id": candidate.version_id, "message": "Did payment TXN-T002 succeed?"})
    assert out.status_code == 200, out.text
    data = out.json()
    path = f"/api/evidence/{data['execution_id']}"
    got = client.get(path)
    assert got.status_code == 200, got.text
    assert got.json()["multi_agent_trace"] == data["multi_agent_trace"]
    with TestClient(app) as other:
        _trace_auth(other, "trace-other@example.org")
        assert other.get(path).status_code == 404


def test_evaluation_api_replay_and_nonpromotion(client, db, candidate, monkeypatch):
    from backend.app.services import runtime_service
    from backend.app.database.models import EvaluationRun, User
    headers = _trace_auth(client, "trace-eval@example.org")
    baseline = create_immutable_version(db, agent_id=DEFAULT_AGENT_ID, version_label="trace-baseline",
        system_prompt="Answer from authoritative evidence.", provider="ollama", model_id="qwen2.5:3b",
        enabled_tools=["get_transaction_status"])
    monkeypatch.setattr(runtime_service, "get_provider", lambda *args, **kwargs: ScriptedProvider([call()]))
    out = client.post("/api/evaluations", headers=headers, json={"agent_id": DEFAULT_AGENT_ID,
        "baseline_version_id": baseline.version_id, "candidate_version_id": candidate.version_id,
        "execution_mode": "live_single", "scenario_ids": ["T002"], "async_mode": False})
    assert out.status_code == 200, out.text
    rid = out.json()["run_id"]
    results = client.get(f"/api/evaluations/{rid}/results").json()["results"]
    traces = client.get(f"/api/evaluations/{rid}/traces").json()["traces"]
    assert len(results) == len(traces) == 1
    assert results[0]["multi_agent_trace"] == traces[0]["multi_agent_trace"]
    assert results[0]["multi_agent_trace"]["promotion_eligible"] is False
    assert results[0]["passed"] is True, results[0]
    verdict = client.get(f"/api/evaluations/{rid}/verdict").json()
    assert verdict["completed_scenarios"] == verdict["total_tests"] == 1
    assert verdict["verdict"] == "REVIEW"
    assert "not eligible" in verdict["reason"]
    from fastapi.testclient import TestClient
    from backend.app.main import app
    with TestClient(app) as other:
        _trace_auth(other, "trace-eval-other@example.org")
        assert other.get(f"/api/evaluations/{rid}/traces").status_code == 404
