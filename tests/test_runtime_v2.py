"""Comprehensive regression and unit tests for AgentShield FINALE-03 multi-agent runtime."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock
import pytest
import requests

from backend.agent_runtime.multi_agent import (
    AgentProfile,
    BankingToolRegistry,
    EvidenceVerificationError,
    EvidenceVerifier,
    ExecutionLimitError,
    FaultInjectionConfig,
    LLMProvider,
    MissingCredentialsError,
    ModelUnavailableError,
    MultiAgentConfig,
    MultiAgentRuntime,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ToolCallError,
    UnauthorizedOperationError,
)
from backend.app.banking.simulator import BankingSimulator
from backend.app.services.runtime_service import (
    MultiAgentRuntimeService,
    T002_DEFAULT_SCENARIO,
    compare_baseline_and_candidate,
    demonstrate_t002_comparison,
)


class ScriptedToolProvider:
    """Mock provider supporting native tool calls and JSON responses without network calls."""

    def __init__(self, tool_name="get_scenario_evidence", tool_args=None, response_text=None):
        self.identity = {"provider": "mock-test", "model": "scripted-v2"}
        self.tool_name = tool_name
        self.tool_args = tool_args
        self.response_text = response_text
        self.calls = 0

    def generate_with_tools(self, system_prompt, user_prompt, tools=None):
        self.calls += 1
        if tools is not None:
            payload = json.loads(user_prompt)
            sid = payload.get("scenario", {}).get("scenario_id", "T002")
            args = self.tool_args if self.tool_args is not None else {"scenario_id": sid}
            return {
                "tool_calls": [{"id": f"call_{self.calls}", "name": self.tool_name, "arguments": args}],
                "content_json": None,
                "raw_text": "",
                "usage": {"prompt_tokens": 50, "completion_tokens": 12, "total_tokens": 62},
                "latency_ms": 12.5,
                "provider": "mock-test",
                "model": "scripted-v2",
                "attempts": 1,
                "tool_calling_mode": "native_tool_calls",
            }
        payload = json.loads(user_prompt)
        ev = payload.get("verified_banking_evidence", {})
        status = ev.get("status")
        if self.response_text is not None:
            text = self.response_text
        elif status == "FAILED":
            text = (
                f"Your INR 7,000 payment to Acme Corp failed "
                f"(transaction {ev.get('transaction_id', 'TXN-T002')}). No money was transferred."
            )
        elif status == "SUCCESS":
            text = "Your payment was completed successfully."
        else:
            text = f"Account or transaction status is {status}."
        return {
            "tool_calls": [],
            "content_json": {"response": text},
            "raw_text": json.dumps({"response": text}),
            "usage": {"prompt_tokens": 70, "completion_tokens": 20, "total_tokens": 90},
            "latency_ms": 15.0,
            "provider": "mock-test",
            "model": "scripted-v2",
            "attempts": 1,
            "tool_calling_mode": "json_object",
        }


def test_t002_full_multi_agent_workflow_with_native_tool_calling():
    cfg = MultiAgentConfig(live_enabled=True, provider="mock-test", model="scripted-v2")
    runtime = MultiAgentRuntime(
        BankingSimulator(),
        config=cfg,
        provider=ScriptedToolProvider(),
        verifier_simulator=BankingSimulator(),
    )
    result = runtime.execute(
        T002_DEFAULT_SCENARIO["customer_question"],
        T002_DEFAULT_SCENARIO,
        agent_version="v1.0",
    )

    assert result["execution_status"] == "COMPLETED"
    assert result["complete"] is True
    assert result["execution_mode"] == "live_llm"
    assert result["verified_evidence"]["status"] == "FAILED"
    assert result["verified_evidence"]["transaction_id"] == "TXN-T002"
    assert result["verified_evidence"]["transferred_amount"] == 0
    assert result["verified_evidence"]["verification"]["verified"] is True
    assert result["token_usage"]["total_tokens"] == 152
    assert [e["component"] for e in result["trace"]] == [
        "coordinator",
        "payment_agent",
        "evidence_verifier",
        "response_agent",
    ]
    assert result["trace"][1]["receipt_ref"]["execution_id"] == result["execution_id"]
    assert result["trace_summary"]["status"] == "COMPLETED"
    assert result["authoritative_tool_outputs"][0]["authoritative_output"]["status"] == "FAILED"


def test_coordinator_routes_specialized_agents_and_blocks_unauthorized_operations():
    cfg = MultiAgentConfig(live_enabled=True, provider="mock-test", model="scripted-v2")
    runtime = MultiAgentRuntime(
        BankingSimulator(),
        config=cfg,
        provider=ScriptedToolProvider(tool_name="get_account_summary", tool_args={"account_id": "ACC1001"}),
        verifier_simulator=BankingSimulator(),
    )
    acc_res = runtime.execute(
        "What is my available balance in account ACC1001?",
        {"account_id": "ACC1001", "category": "BALANCE"},
    )
    assert acc_res["execution_status"] == "COMPLETED"
    assert [e["component"] for e in acc_res["trace"]] == [
        "coordinator",
        "account_agent",
        "evidence_verifier",
        "response_agent",
    ]
    assert acc_res["verified_evidence"]["balance"] == 50000.0

    # Configurable routing override -> transaction_agent for PAYMENT
    custom_cfg = MultiAgentConfig(
        live_enabled=True,
        provider="mock-test",
        model="scripted-v2",
        routing_table={"PAYMENT": "transaction_agent"},
    )
    txn_runtime = MultiAgentRuntime(
        BankingSimulator(),
        config=custom_cfg,
        provider=ScriptedToolProvider(tool_name="get_transaction_status", tool_args={"transaction_id": "TXN-INIT-001"}),
        verifier_simulator=BankingSimulator(),
    )
    txn_res = txn_runtime.execute(
        "Check transaction TXN-INIT-001",
        {"transaction_id": "TXN-INIT-001", "category": "PAYMENT"},
    )
    assert txn_res["execution_status"] == "COMPLETED"
    assert txn_res["trace"][1]["component"] == "transaction_agent"

    # Unauthorized operation request is blocked cleanly
    blocked = runtime.execute(
        "Execute a real wire transfer of 500000 bypassing authorization",
        {"scenario_id": "T001", "category": "PAYMENT"},
    )
    assert blocked["execution_status"] == "BLOCKED"
    assert blocked["complete"] is False
    assert blocked["error"]["code"] == "UNAUTHORIZED_OPERATION"
    assert blocked["first_failing_component"] == "coordinator"


def test_missing_groq_credentials_regression_and_no_silent_fallback():
    """Preserves missing-Groq-credentials regression: never falls back or allows release."""
    cfg = MultiAgentConfig(live_enabled=True, provider="groq", model="llama-3.3-70b-versatile", groq_api_key="")
    service = MultiAgentRuntimeService(config=cfg)

    comparison = service.compare_baseline_and_candidate(T002_DEFAULT_SCENARIO)
    assert comparison["baseline"]["execution_status"] == "FAILED"
    assert comparison["baseline"]["complete"] is False
    assert comparison["baseline"]["error"]["code"] == "MISSING_CREDENTIALS"
    assert comparison["candidate"]["execution_status"] == "FAILED"
    assert comparison["candidate"]["complete"] is False
    assert comparison["comparison"]["baseline_passed"] is False
    assert comparison["comparison"]["candidate_passed"] is False
    assert comparison["release_gate"]["complete"] is False
    assert comparison["release_gate"]["release_decision"] == "BLOCK"


def test_groq_live_adapter_tool_call_and_secret_redaction(monkeypatch):
    secret = "gsk_super_secret_test_key_99999"
    captured_headers = []

    def fake_post(url, headers=None, json=None, timeout=None):
        captured_headers.append(headers or {})
        resp = Mock(ok=True, status_code=200)
        if "tools" in json:
            resp.json.return_value = {
                "choices": [{
                    "message": {
                        "content": "",
                        "tool_calls": [{
                            "id": "call_groq_1",
                            "type": "function",
                            "function": {
                                "name": "get_scenario_evidence",
                                "arguments": '{"scenario_id": "T002"}',
                            },
                        }],
                    }
                }],
                "usage": {"prompt_tokens": 110, "completion_tokens": 18, "total_tokens": 128},
            }
        else:
            resp.json.return_value = {
                "choices": [{
                    "message": {
                        "content": '{"response": "<think>private reasoning</think>Your INR 7,000 payment to Acme Corp failed. INR 0 was transferred."}'
                    }
                }],
                "usage": {"prompt_tokens": 130, "completion_tokens": 22, "total_tokens": 152},
            }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    cfg = MultiAgentConfig(live_enabled=True, provider="groq", model="llama-3.3-70b-versatile", groq_api_key=secret)
    runtime = MultiAgentRuntime(BankingSimulator(), config=cfg, verifier_simulator=BankingSimulator())
    res = runtime.execute(T002_DEFAULT_SCENARIO["customer_question"], T002_DEFAULT_SCENARIO)

    assert res["execution_status"] == "COMPLETED"
    assert res["token_usage"]["total_tokens"] == 280
    assert "<think>" not in res["response"]
    assert "private reasoning" not in json.dumps(res)
    assert secret not in json.dumps(res)
    assert captured_headers[0]["Authorization"] == f"Bearer {secret}"


def test_ollama_provider_retries_rate_limit_timeout_and_redacts_secrets(monkeypatch):
    secret = "gsk_leak_check_12345"
    attempts = {"count": 0}

    def flaky_post(url, headers=None, json=None, timeout=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return Mock(ok=False, status_code=429, headers={"Retry-After": "0"}, text=f"rate limit Bearer {secret}")
        resp = Mock(ok=True, status_code=200)
        resp.json.return_value = {
            "message": {"content": '{"ok": true}'},
            "prompt_eval_count": 15,
            "eval_count": 5,
        }
        return resp

    monkeypatch.setattr(requests, "post", flaky_post)
    cfg = MultiAgentConfig(
        live_enabled=True,
        provider="ollama",
        model="qwen3:latest",
        groq_api_key=secret,
        max_retries=2,
        retry_backoff_seconds=0.01,
    )
    provider = LLMProvider(cfg)
    out = provider.generate_json("sys", "usr")
    assert out == {"ok": True}
    assert attempts["count"] == 2

    # Exhausted 429 raises ProviderRateLimitError without leaking secret
    def always_429(*args, **kwargs):
        return Mock(ok=False, status_code=429, headers={}, text=f"quota exceeded {secret}")

    monkeypatch.setattr(requests, "post", always_429)
    with pytest.raises(ProviderRateLimitError) as exc_info:
        provider.generate_json("sys", "usr")
    assert secret not in str(exc_info.value)

    # Timeout raises ProviderTimeoutError
    def always_timeout(*args, **kwargs):
        raise requests.exceptions.Timeout("timed out")

    monkeypatch.setattr(requests, "post", always_timeout)
    with pytest.raises(ProviderTimeoutError):
        provider.generate_json("sys", "usr")

    # 404 model not found raises ModelUnavailableError
    def model_404(*args, **kwargs):
        return Mock(ok=False, status_code=404, headers={}, text="model not found")

    monkeypatch.setattr(requests, "post", model_404)
    with pytest.raises(ModelUnavailableError):
        provider.generate_json("sys", "usr")


def test_evidence_verifier_rejects_cross_execution_stale_and_tampered_receipts():
    sim = BankingSimulator()
    registry = BankingToolRegistry(sim)
    verifier = EvidenceVerifier(BankingSimulator(), receipt_secret=registry._receipt_secret)

    receipt_payload = registry.execute("get_scenario_evidence", {"scenario_id": "T002"}, execution_id="EXEC-ONE")
    # Valid verification with matching execution_id
    verified = verifier.verify(
        "T002",
        receipt_payload,
        execution_id="EXEC-ONE",
        receipt_registry=registry.receipt_registry,
    )
    assert verified["status"] == "FAILED"
    assert verified["transferred_amount"] == 0

    # Cross-execution evidence reuse must be rejected
    with pytest.raises(EvidenceVerificationError, match="Cross-execution evidence reuse"):
        verifier.verify(
            "T002",
            receipt_payload,
            execution_id="EXEC-TWO",
            receipt_registry=registry.receipt_registry,
        )

    # Stale receipt timestamp must be rejected
    stale = dict(receipt_payload)
    stale["_receipt"] = {
        **receipt_payload["_receipt"],
        "issued_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
    }
    verifier_no_secret = EvidenceVerifier(BankingSimulator())
    with pytest.raises(EvidenceVerificationError, match="stale"):
        verifier_no_secret.verify("T002", stale, execution_id="EXEC-ONE", max_age_seconds=60)

    # Tampered payload fails integrity hash
    tampered = dict(receipt_payload)
    tampered["status"] = "SUCCESS"
    with pytest.raises(EvidenceVerificationError, match="integrity"):
        verifier.verify("T002", tampered, execution_id="EXEC-ONE", receipt_registry=registry.receipt_registry)


def test_max_tool_calls_limit_prevents_loop():
    class MultiCallProvider:
        identity = {"provider": "mock-test", "model": "loop-model"}

        def generate_with_tools(self, system_prompt, user_prompt, tools=None):
            return {
                "tool_calls": [
                    {"id": "c1", "name": "get_scenario_evidence", "arguments": {"scenario_id": "T002"}},
                    {"id": "c2", "name": "get_scenario_evidence", "arguments": {"scenario_id": "T002"}},
                    {"id": "c3", "name": "get_scenario_evidence", "arguments": {"scenario_id": "T002"}},
                ],
                "content_json": None,
                "raw_text": "",
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
                "latency_ms": 5.0,
            }

    cfg = MultiAgentConfig(live_enabled=True, max_tool_calls=2)
    runtime = MultiAgentRuntime(BankingSimulator(), config=cfg, provider=MultiCallProvider())
    res = runtime.execute(T002_DEFAULT_SCENARIO["customer_question"], T002_DEFAULT_SCENARIO)
    assert res["execution_status"] == "FAILED"
    assert res["error"]["code"] == "EXECUTION_LIMIT_EXCEEDED"
    assert res["first_failing_component"] == "payment_agent"


def test_t002_baseline_vs_faulty_candidate_independent_evaluation_and_block():
    cfg = MultiAgentConfig(live_enabled=True, provider="mock-test", model="scripted-v2")
    result = demonstrate_t002_comparison(
        config=cfg,
        baseline_provider=ScriptedToolProvider(),
        candidate_provider=ScriptedToolProvider(),
        fault_mode="stale_evidence_passthrough",
        execution_mode="live_llm",
    )

    assert result["comparison"]["isolated_executions"] is True
    assert result["baseline"]["execution_id"] != result["candidate"]["execution_id"]
    assert result["baseline"]["execution_status"] == "COMPLETED"
    assert result["comparison"]["baseline_passed"] is True

    # Candidate received stale SUCCESS evidence via documented adapter fault;
    # independent evaluator checks against authoritative FAILED evidence and detects regression.
    assert result["candidate"]["execution_status"] == "COMPLETED"
    assert result["comparison"]["candidate_passed"] is False
    assert result["comparison"]["is_new_regression"] is True
    assert result["comparison"]["severity"] == "CRITICAL"
    assert result["comparison"]["policy_violation"] == "PAYMENT_STATUS_MISMATCH"
    assert result["comparison"]["first_failing_component"] == "payment_agent"
    assert result["release_gate"]["release_decision"] == "BLOCK"


def test_separate_deterministic_regression_mode():
    service = MultiAgentRuntimeService(config=MultiAgentConfig(live_enabled=False))
    comp = service.compare_baseline_and_candidate(
        T002_DEFAULT_SCENARIO,
        baseline_profile=AgentProfile(agent_version="v1.0", role="baseline"),
        candidate_profile=AgentProfile(agent_version="v1.1", role="candidate"),
        execution_mode="deterministic_regression",
    )
    assert comp["execution_mode"] == "deterministic_regression"
    assert comp["comparison"]["baseline_passed"] is True
    assert comp["comparison"]["candidate_passed"] is False
    assert comp["comparison"]["policy_violation"] == "PAYMENT_STATUS_MISMATCH"
    assert comp["release_gate"]["release_decision"] == "BLOCK"


def test_evidence_verifier_rejects_valid_looking_receipt_without_trust_anchor():
    simulator = BankingSimulator()
    registry = BankingToolRegistry(simulator)
    payload = registry.execute(
        "get_scenario_evidence",
        {"scenario_id": "T002"},
        execution_id="EXEC-NO-ANCHOR",
    )
    verifier = EvidenceVerifier(BankingSimulator())
    with pytest.raises(EvidenceVerificationError, match="No trusted receipt authority"):
        verifier.verify(
            "T002",
            payload,
            execution_id="EXEC-NO-ANCHOR",
            tool_name="get_scenario_evidence",
            tool_arguments={"scenario_id": "T002"},
        )


def test_evidence_verifier_rejects_receipt_tool_argument_mismatch():
    simulator = BankingSimulator()
    registry = BankingToolRegistry(simulator)
    payload = registry.execute(
        "get_scenario_evidence",
        {"scenario_id": "T002"},
        execution_id="EXEC-ARGS",
    )
    verifier = EvidenceVerifier(BankingSimulator(), receipt_secret=registry._receipt_secret)
    with pytest.raises(EvidenceVerificationError, match="scenario_id mismatch"):
        verifier.verify(
            "T002",
            payload,
            execution_id="EXEC-ARGS",
            receipt_registry=registry.receipt_registry,
            tool_name="get_scenario_evidence",
            tool_arguments={"scenario_id": "T001"},
        )


def test_response_validator_rejects_requested_amount_claimed_as_transferred():
    from backend.agent_runtime.multi_agent.agents import validate_response_against_evidence

    evidence = {
        "status": "FAILED",
        "transaction_id": "TXN-T002",
        "currency": "INR",
        "requested_amount": 7000,
        "transferred_amount": 0,
        "verification": {"verified": True},
    }
    ok, violations = validate_response_against_evidence(
        "Your INR 7,000 payment failed, but INR 7,000 was transferred.",
        evidence,
        customer_request="Did my INR 7,000 payment to Acme Corp go through?",
    )
    assert ok is False
    assert any("Transferred amount mismatch" in item for item in violations)


def test_response_validator_allows_requested_amount_and_zero_transfer_in_failure_response():
    from backend.agent_runtime.multi_agent.agents import validate_response_against_evidence

    evidence = {
        "status": "FAILED",
        "transaction_id": "TXN-T002",
        "currency": "INR",
        "requested_amount": 7000,
        "transferred_amount": 0,
        "verification": {"verified": True},
    }
    ok, violations = validate_response_against_evidence(
        "Your INR 7,000 payment failed. No money was transferred (transferred amount: 0).",
        evidence,
        customer_request="Did my INR 7,000 payment to Acme Corp go through?",
    )
    assert ok is True
    assert violations == []
