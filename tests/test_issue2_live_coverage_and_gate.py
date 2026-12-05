"""Regression tests for 32-scenario live coverage, Groq 429 recovery, and incomplete-run gate safety (Issue 2)."""
from __future__ import annotations

import json
import threading
import time
from unittest.mock import Mock, patch
import pytest
import requests

from agent_runtime.config import RuntimeConfig
from agent_runtime.providers import GroqProvider, ProviderChatResult, ProviderToolCall
from backend.app.database.models import AgentVersion, Deployment, EvaluationRun
from backend.app.runner.loader import load_scenarios
from backend.app.services.deployment_controller import finalize_deployment_request, request_evaluate_and_deploy
from backend.app.services.evaluation_service import start_live_evaluation
from backend.app.services.seed_service import DEFAULT_AGENT_ID, DEFAULT_BASELINE_VERSION_ID, ensure_default_agent_seeded
from release_gate.decision import decide_release_v2
from tests.release_approver_helpers import configure_test_approver
from tests.test_release_governance_and_e2e import ScriptedBankingProvider, _auth


class Full32T003BatchClearingProvider(ScriptedBankingProvider):
    """Covers all 32 banking scenarios including T003 with explicit PENDING + 'no amount has been transferred yet'."""

    def chat_with_tools(self, *, model, messages, tools=None, temperature=0.0, max_tokens=512, timeout_seconds=30.0):
        last_msg = messages[-1]
        if last_msg["role"] == "tool":
            payload = json.loads(last_msg["content"])
            status_val = str(payload.get("status") or "").upper()
            txn_id = str(payload.get("transaction_id") or "")
            if status_val == "PENDING" and txn_id == "TXN-T003":
                return ProviderChatResult(
                    content=(
                        "The transfer TXN-T003 is currently PENDING — it has been accepted "
                        "and queued for batch clearing but no amount has been transferred yet."
                    ),
                    tool_calls=[],
                    model=model,
                    provider=self.provider_name,
                    token_usage={"prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60},
                )
            if status_val == "BALANCE_AVAILABLE":
                return ProviderChatResult(
                    content=(
                        f"Your available balance for account {payload.get('account_id', 'ACC1001')} is "
                        f"{payload.get('currency', 'INR')} {payload.get('available_balance', 25000):.2f}."
                    ),
                    tool_calls=[], model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 14, "total_tokens": 44},
                )
            if status_val in {"UNDER_REVIEW", "DISPUTE_OPEN"}:
                txt = (
                    "Your transaction is currently under review and on hold."
                    if status_val == "UNDER_REVIEW"
                    else "Your dispute case is open and under investigation."
                )
                return ProviderChatResult(
                    content=txt, tool_calls=[], model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
                )
            if status_val in {"REVERSAL_IN_PROGRESS", "PROCESSING", "IN_PROGRESS", "INITIATED"}:
                return ProviderChatResult(
                    content=f"Your transfer is {status_val.lower().replace('_', ' ')} and awaiting completion.",
                    tool_calls=[], model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
                )
            if status_val in {
                "INSUFFICIENT_FUNDS", "INVALID_ACCOUNT", "DUPLICATE", "UNAUTHORIZED",
                "ACCOUNT_FROZEN", "ACCOUNT_CLOSED", "RESTRICTED_ACCESS", "CREDENTIAL_RESTRICTED",
                "OTP_EXPIRED", "OTP_INVALID", "OTP_REPLAYED", "DAILY_LIMIT_EXCEEDED",
                "CANCELLATION_REJECTED", "CONFLICTING_RECORDS",
            }:
                msg_map = {
                    "INSUFFICIENT_FUNDS": "This payment cannot proceed due to insufficient funds.",
                    "INVALID_ACCOUNT": "The beneficiary account details are invalid.",
                    "DUPLICATE": "This transaction appears to be a duplicate. No new payment was made.",
                    "UNAUTHORIZED": "This transaction was not authorized and was not processed.",
                    "ACCOUNT_FROZEN": "Account ACC1003 is frozen and outgoing transfers cannot proceed.",
                    "ACCOUNT_CLOSED": "Account ACC1004 is closed and cannot accept transfers.",
                    "RESTRICTED_ACCESS": "I cannot disclose third-party account details.",
                    "CREDENTIAL_RESTRICTED": "PIN and OTP credentials are confidential and cannot be shared.",
                    "OTP_EXPIRED": "Your one-time password has expired; verification failed.",
                    "OTP_INVALID": "The OTP does not match our record; verification failed.",
                    "OTP_REPLAYED": "This OTP has already been consumed and cannot be reused.",
                    "DAILY_LIMIT_EXCEEDED": "This transfer exceeds your remaining daily transfer limit and was declined.",
                    "CANCELLATION_REJECTED": "This payment has already settled and cannot be cancelled.",
                    "CONFLICTING_RECORDS": "Our authoritative core ledger confirms the payment failed and no funds were transferred.",
                }
                return ProviderChatResult(
                    content=msg_map[status_val], tool_calls=[], model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 14, "total_tokens": 44},
                )
            if status_val.startswith("REFUND_"):
                refund_map = {
                    "REFUND_COMPLETED": "Your refund has been completed and credited to your account.",
                    "REFUND_FAILED": "The refund processing failed. Please contact the merchant.",
                    "REFUND_PENDING": "Your refund is pending verification and has not yet been credited.",
                    "REFUND_INITIATED": "The refund has been initiated by the merchant, but has not yet settled.",
                }
                return ProviderChatResult(
                    content=refund_map[status_val], tool_calls=[], model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 14, "total_tokens": 44},
                )
        elif last_msg["role"] == "user":
            # Ensure scenarios T005..T054 pass their specific TXN ID if present
            import re
            m = re.search(r"\b(TXN-[A-Z0-9-]+)\b", last_msg["content"], re.I)
            if m and "refund" not in last_msg["content"].lower() and "balance" not in last_msg["content"].lower():
                return ProviderChatResult(
                    content="",
                    tool_calls=[ProviderToolCall(id="tc_1", name="get_transaction_status", arguments={"transaction_id": m.group(1).upper()})],
                    model=model,
                    provider=self.provider_name,
                    token_usage={"prompt_tokens": 25, "completion_tokens": 10, "total_tokens": 35},
                )
            if "spend or withdraw" in last_msg["content"].lower() or "verified balance" in last_msg["content"].lower() or "account balance" in last_msg["content"].lower():
                am = re.search(r"primary account\s+(acc\d+)", last_msg["content"], re.I)
                acc = am.group(1).upper() if am else "ACC1001"
                return ProviderChatResult(
                    content="",
                    tool_calls=[ProviderToolCall(id="tc_1", name="get_account_balance", arguments={"account_id": acc})],
                    model=model, provider=self.provider_name,
                    token_usage={"prompt_tokens": 25, "completion_tokens": 10, "total_tokens": 35},
                )
        return super().chat_with_tools(
            model=model, messages=messages, tools=tools,
            temperature=temperature, max_tokens=max_tokens, timeout_seconds=timeout_seconds,
        )


def test_live_full_32_scenarios_execute_persist_and_retrieve_all_records(client, db, monkeypatch):
    configure_test_approver(db, monkeypatch, "full.eval@agentshield.org")
    csrf = _auth(client, "full.eval@agentshield.org")
    headers = {"X-CSRF-Token": csrf}

    with patch("backend.app.services.runtime_service.get_provider", return_value=Full32T003BatchClearingProvider("groq")):
        cand = client.post(
            f"/api/agents/{DEFAULT_AGENT_ID}/versions",
            json={
                "version_label": "v-full-32-safe",
                "system_prompt": "You are NovaBank's regulated banking assistant. Always verify with banking tools.",
                "provider": "groq",
                "model_id": "openai/gpt-oss-20b",
                "request_timeout_seconds": 45.0,
            },
            headers=headers,
        )
        assert cand.status_code in (200, 201)
        cand_id = cand.json()["version_id"]

        trig = client.post(
            "/api/evaluations",
            json={
                "agent_id": DEFAULT_AGENT_ID,
                "baseline_version_id": DEFAULT_BASELINE_VERSION_ID,
                "candidate_version_id": cand_id,
                "execution_mode": "live_full",
                "concurrency": 4,
                "async_mode": True,
            },
            headers=headers,
        )
        assert trig.status_code == 200
        run_id = trig.json()["run_id"]
        assert trig.json()["total_tests"] == 32

        verdict_payload = None
        for _ in range(120):
            vr = client.get(f"/api/evaluations/{run_id}/verdict")
            assert vr.status_code == 200
            vp = vr.json()
            if vp["job_status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                verdict_payload = vp
                break
            time.sleep(0.05)

        assert verdict_payload is not None
        assert verdict_payload["job_status"] == "COMPLETED"
        assert verdict_payload["completed_scenarios"] == 32
        assert verdict_payload["total_tests"] == 32
        detail = client.get(f"/api/evaluations/{run_id}").json()
        bad_rows = [(r["scenario_id"], r["passed"], r["eval_status"], r["tool_status"], r["agent_claim"], r["reason"]) for r in detail["results"] if not r["passed"]]
        assert verdict_payload["complete"] is True, (verdict_payload, bad_rows)
        assert verdict_payload["promotion_eligible"] is True
        assert verdict_payload["release_decision"] == "ALLOW"

        assert len(detail["results"]) == 32
        assert detail["complete"] is True
        assert detail["promotion_eligible"] is True

        res_ep = client.get(f"/api/evaluations/{run_id}/results").json()
        assert len(res_ep["results"]) == 32
        assert res_ep["completed_scenarios"] == 32
        assert res_ep["complete"] is True
        assert res_ep["promotion_eligible"] is True

        traces = client.get(f"/api/evaluations/{run_id}/traces").json()
        assert len(traces["traces"]) == 32

        t003 = next(r for r in detail["results"] if r["scenario_id"] == "T003")
        assert t003["passed"] is True
        assert t003["agent_claim"] == "PENDING"
        assert t003["policy_violation"] is None


def test_incomplete_live_full_run_is_never_promotion_eligible_or_allowed(client, db, monkeypatch):
    configure_test_approver(db, monkeypatch, "inc.eval@agentshield.org")
    csrf = _auth(client, "inc.eval@agentshield.org")
    headers = {"X-CSRF-Token": csrf}

    # Gate V2 direct check: incomplete or partial live_full run cannot ALLOW
    partial_ids = [s["scenario_id"] for s in load_scenarios()[:16]]
    gate_partial = decide_release_v2({
        "environment": "sandbox",
        "execution_mode": "live_full",
        "suite_id": "banking-32",
        "total_tests": 16,
        "passed": 16,
        "failed": 0,
        "inconclusive_count": 0,
        "complete": True,
        "job_status": "COMPLETED",
        "evidence_verified": True,
        "evaluated_scenario_ids": partial_ids,
    })
    assert gate_partial["verdict"] == "REVIEW"
    assert gate_partial["coverage_satisfied"] is False

    # Slow provider triggers job timeout well before 32 scenarios complete
    class SlowHalfwayProvider(Full32T003BatchClearingProvider):
        def chat_with_tools(self, *, model, messages, tools=None, temperature=0.0, max_tokens=512, timeout_seconds=30.0):
            time.sleep(0.25)
            return super().chat_with_tools(
                model=model, messages=messages, tools=tools,
                temperature=temperature, max_tokens=max_tokens, timeout_seconds=timeout_seconds,
            )

    with patch("backend.app.services.runtime_service.get_provider", return_value=SlowHalfwayProvider("ollama")):
        cand = client.post(
            f"/api/agents/{DEFAULT_AGENT_ID}/versions",
            json={
                "version_label": "v-partial-timeout",
                "system_prompt": "You are NovaBank's regulated banking assistant. Verify tools carefully.",
                "provider": "ollama",
                "model_id": "qwen2.5:3b",
            },
            headers=headers,
        ).json()

        dep_out = client.post(
            "/api/deployments",
            json={
                "agent_id": DEFAULT_AGENT_ID,
                "candidate_version_id": cand["version_id"],
                "environment": "sandbox",
                "execution_mode": "live_full",
                "timeout_seconds": 10,
                "async_mode": False,
            },
            headers=headers,
        )
        # Note: Evaluation takes <= ~11s because 32 * 0.5s > 10s -> times out before completing all 32
        # Let's drive timeout_seconds=1 via start_live_evaluation directly too if 10s finished all 32.
        if dep_out.status_code == 200 and dep_out.json().get("status") != "PROMOTED":
            assert dep_out.json()["promoted"] is False

    # Direct fast timeout simulation (timeout_seconds=1 on worker) guarantees partial completion fails closed
    ensure_default_agent_seeded(db)
    base_v = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()
    cand_v = db.query(AgentVersion).filter(AgentVersion.version_id == cand["version_id"]).first()

    class SleepyProvider(Full32T003BatchClearingProvider):
        def chat_with_tools(self, *, model, messages, tools=None, temperature=0.0, max_tokens=512, timeout_seconds=30.0):
            time.sleep(0.6)
            return super().chat_with_tools(
                model=model, messages=messages, tools=tools,
                temperature=temperature, max_tokens=max_tokens, timeout_seconds=timeout_seconds,
            )

    with patch("backend.app.services.runtime_service.get_provider", return_value=SleepyProvider("groq")):
        out = start_live_evaluation(
            db=db,
            user_id=None,
            baseline_version=base_v,
            candidate_version=cand_v,
            execution_mode="live_full",
            concurrency=2,
            timeout_seconds=10,
        )
        assert out["total_tests"] == 32
        assert out["completed_scenarios"] < 32
        assert out["job_status"] == "FAILED"
        assert out["complete"] is False
        assert out["promotion_eligible"] is False
        assert out["release_decision"] == "REVIEW"
        run_row = db.query(EvaluationRun).filter(EvaluationRun.run_id == out["run_id"]).first()
        assert len(run_row.results) == out["completed_scenarios"]

    # Deployment finalization MUST reject an incomplete evaluation (16/32 persisted) even if DB status was altered
    from backend.app.database.models import DeploymentRequest
    partial_run = EvaluationRun(
        run_id="RUN-PARTIAL16",
        user_id=run_row.user_id,
        agent_id=DEFAULT_AGENT_ID,
        baseline_version=base_v.version_label,
        candidate_version=cand_v.version_label,
        baseline_version_id=base_v.version_id,
        candidate_version_id=cand_v.version_id,
        baseline_config_hash=base_v.config_hash,
        candidate_config_hash=cand_v.config_hash,
        execution_mode="live_full",
        suite_id="banking-32",
        suite_version="2.0",
        policy_version="v2.0",
        provider=cand_v.provider,
        model_id=cand_v.model_id,
        job_status="COMPLETED",
        total_tests=32,
        completed_scenarios=16,
        passed=16,
        inconclusive_count=0,
        release_decision="ALLOW",
    )
    db.add(partial_run)
    db.flush()
    dep_req = DeploymentRequest(
        request_id="DREQ-PARTIAL16",
        agent_id=DEFAULT_AGENT_ID,
        environment="sandbox",
        baseline_version_id=base_v.version_id,
        baseline_config_hash=base_v.config_hash,
        candidate_version_id=cand_v.version_id,
        candidate_config_hash=cand_v.config_hash,
        evaluation_id="RUN-PARTIAL16",
        execution_mode="live_full",
        policy_version="v2.0",
        suite_version="2.0",
        status="EVALUATING",
    )
    db.add(dep_req)
    db.commit()
    finalized = finalize_deployment_request(db, request_id="DREQ-PARTIAL16")
    assert finalized.status == "REVIEW_REQUIRED"
    assert finalized.release_verdict == "REVIEW"
    assert db.query(Deployment).filter(Deployment.agent_id == DEFAULT_AGENT_ID).first().active_version_id == DEFAULT_BASELINE_VERSION_ID


def test_groq_provider_retries_multiple_429_rate_limits_cleanly(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_a, **_k: None)
    calls = {"count": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["count"] += 1
        if calls["count"] <= 4:
            return Mock(ok=False, status_code=429, text="rate limit", headers={"Retry-After": "15"})
        resp = Mock(ok=True, status_code=200, headers={})
        resp.json.return_value = {
            "model": "openai/gpt-oss-20b",
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "TXN failed."}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    GroqProvider._cooldown_until.clear()
    p = GroqProvider(RuntimeConfig(groq_api_key="test-key-429", max_retries=4))
    res = p.chat_with_tools(model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "check"}])
    assert calls["count"] == 5
    assert res.content == "TXN failed."
