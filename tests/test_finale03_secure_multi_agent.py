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
