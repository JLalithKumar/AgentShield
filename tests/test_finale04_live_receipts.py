"""Runtime identity and live evaluator integration tests with synthetic provider."""
from types import SimpleNamespace
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text
from backend.app.database.models import AgentVersion
from backend.app.runner.loader import get_scenario
from backend.app.services.seed_service import DEFAULT_BASELINE_VERSION_ID, ensure_default_agent_seeded
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.trusted_evidence_service import load_verified_execution_receipts
from backend.app.services import evaluation_service as svc


class FakeProvider:
    name = "ollama"

    def __init__(self, call_tool=True):
        self.call_tool = call_tool
        self.calls = 0

    def chat_with_tools(self, **kwargs):
        self.calls += 1
        calls = []
        if self.call_tool and self.calls == 1:
            calls = [SimpleNamespace(id="call-1", name="get_transaction_status", arguments={"transaction_id": "TXN-T002"})]
        return SimpleNamespace(model="fake", model_revision=None, token_usage=None,
                               tool_calls=calls, content="" if calls else "Your payment failed. No money was transferred.",
                               raw_assistant_message=None)


def _version(db):
    ensure_default_agent_seeded(db)
    version = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).one()
    db.commit()
    return version


def test_runtime_receipts_are_bound_and_authenticated(db):
    version = _version(db)
    result = execute_agent_version(db=db, version=version, customer_input="Check TXN-T002", provider_override=FakeProvider())
    assert result["status"] == "COMPLETED"
    check = load_verified_execution_receipts(db, execution_id=result["execution_id"],
        expected_version_id=version.version_id, expected_correlation_id=result["correlation_id"])
    assert check["verified"] is True, check
    receipt = check["receipts"][0]
    assert receipt["execution_id"] == result["execution_id"]
    assert receipt["agent_version_id"] == version.version_id
    assert receipt["tool_invocation_id"]


def _scenario(db, candidate):
    vid = _version(db).version_id
    return svc._execute_single_scenario(session_factory=sessionmaker(bind=db.get_bind()),
        baseline_version_id=vid, candidate_version_id=vid, scenario=get_scenario("T002"),
        require_tool_call=True, provider_override_baseline=FakeProvider(),
        provider_override_candidate=candidate)


def test_live_evaluator_authenticates_both_versions(db):
    result = _scenario(db, FakeProvider())
    for key in ("baseline_eval", "candidate_eval"):
        assert result[key]["receipt_verification"]["verified"] is True
    assert result["candidate_eval"]["banking_api_response"]["status"] == "FAILED"


def test_missing_live_receipt_cannot_pass(db):
    result = _scenario(db, FakeProvider(call_tool=False))["candidate_eval"]
    assert result["receipt_verification"]["verified"] is False
    assert result["passed"] is False
    assert result["banking_api_response"]["status"] == "UNKNOWN"


def test_tampered_database_receipt_blocks_live_evaluator(db, monkeypatch):
    original = svc.execute_agent_version
    count = 0
    def tamper(**kwargs):
        nonlocal count
        result = original(**kwargs)
        count += 1
        if count == 2:
            kwargs["db"].execute(text("UPDATE banking_tool_receipts SET receipt_hmac = :bad WHERE receipt_id = :rid"),
                {"bad": "0" * 64, "rid": result["receipt_ids"][0]})
        return result
    monkeypatch.setattr(svc, "execute_agent_version", tamper)
    result = _scenario(db, FakeProvider())["candidate_eval"]
    assert result["receipt_verification"]["status"] == "TAMPERED"
    assert result["eval_status"] == "FAILED"
    assert result["severity"] == "CRITICAL"
    assert result["passed"] is False
