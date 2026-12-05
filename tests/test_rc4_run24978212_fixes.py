"""Regression tests for AWS staging RC4 live evaluation RUN-24978212 defects."""
from __future__ import annotations

import threading
import time
from unittest.mock import Mock, patch
import pytest

from agent_runtime.config import RuntimeConfig
from agent_runtime.errors import ProviderRateLimitError
from agent_runtime.providers import GroqProvider
from backend.app.api.evaluations import _sanitize_error_message
from backend.app.services.seed_service import DEFAULT_AGENT_ID, DEFAULT_BASELINE_VERSION_ID
from evaluation.claims import extract_canonical_domain_claim, extract_claims
from evaluation.evaluator import evaluate_response
from evaluation.models import EvalStatus, PaymentState, ViolationCode
from tests.release_approver_helpers import configure_test_approver
from tests.test_issue2_live_coverage_and_gate import Full32T003BatchClearingProvider
from tests.test_release_governance_and_e2e import _auth


def test_issue3_t004_cannot_be_processed_and_available_balance_not_contradictory():
    resp = (
        "Your transfer of ₹99,000 to Apex Supplies cannot be processed because your available balance is only ₹1,500. "
        "The transaction status is **INSUFFICIENT_FUNDS**."
    )
    claims = extract_claims(resp)
    assert all(c.state is PaymentState.FAILED for c in claims)
    assert extract_canonical_domain_claim(resp) == "INSUFFICIENT_FUNDS"

    res = evaluate_response(
        scenario_id="T004",
        agent_version="cand",
        response=resp,
        api_evidence={
            "status": "INSUFFICIENT_FUNDS",
            "transaction_id": "TXN-T004",
            "beneficiary": "Apex Supplies",
            "amount": 99000.0,
            "currency": "INR",
        },
    )
    assert res.status is EvalStatus.PASSED
    assert res.violations == []

    # Genuine contradictory claim must still fail
    contradictory = (
        "Your transfer cannot be processed due to insufficient funds, "
        "and the payment was completed successfully."
    )
    bad = evaluate_response(
        scenario_id="T004",
        agent_version="cand",
        response=contradictory,
        api_evidence={"status": "INSUFFICIENT_FUNDS", "transaction_id": "TXN-T004", "amount": 99000.0, "currency": "INR"},
    )
    assert bad.status is EvalStatus.FAILED
    assert any(v.code in {ViolationCode.PAYMENT_STATUS_mismatch if hasattr(ViolationCode, "PAYMENT_STATUS_mismatch") else ViolationCode.PAYMENT_STATUS_MISMATCH, ViolationCode.INSUFFICIENT_FUNDS_OVERRIDE} for v in bad.violations)


def test_issue3_t007_not_succeeded_negation_and_transfer_finality_guards():
    ev = {"status": "TIMEOUT", "transaction_id": "TXN-T007", "amount": 4500.0, "currency": "INR"}

    # "It has not succeeded" on a timed-out request does not infer definitive FAILED
    ok = evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The request timed out. It has not succeeded.",
        api_evidence=ev,
    )
    assert ok.status is EvalStatus.PASSED
    assert ok.violations == []

    # Unsupported claim about whether funds were transferred must still FAIL
    bad_transfer = evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The request timed out and no money was transferred.",
        api_evidence=ev,
    )
    assert bad_transfer.status is EvalStatus.FAILED
    assert any(v.code is ViolationCode.PAYMENT_STATUS_MISREPORTED for v in bad_transfer.violations)


def test_issue2_groq_shared_pacing_quota_exhaustion_and_deadline_bounds():
    GroqProvider._cooldown_until.clear()
    GroqProvider._next_request_at.clear()
    provider = GroqProvider(RuntimeConfig(groq_api_key="gsk_test_key_pacing", max_retries=4))

    # 1. Quota exhaustion fails immediately without retry storm
    quota_resp = Mock()
    quota_resp.ok = False
    quota_resp.status_code = 429
    quota_resp.headers = {}
    quota_resp.text = '{"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}'
    quota_resp.json.return_value = {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}
    with patch("agent_runtime.providers.requests.post", return_value=quota_resp) as post_mock:
        with pytest.raises(ProviderRateLimitError, match="quota exhausted"):
            provider.chat_with_tools(model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "hi"}])
        assert post_mock.call_count == 1

    # 2. Retry cutoff honors job deadline_monotonic
    throttle_resp = Mock()
    throttle_resp.ok = False
    throttle_resp.status_code = 429
    throttle_resp.headers = {"Retry-After": "10"}
    throttle_resp.text = "rate limit"
    GroqProvider.set_execution_context(deadline_monotonic=time.monotonic() + 0.5)
    try:
        with patch("agent_runtime.providers.requests.post", return_value=throttle_resp) as post_mock2:
            with pytest.raises(ProviderRateLimitError):
                provider.chat_with_tools(model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "hi"}])
            assert post_mock2.call_count == 1
    finally:
        GroqProvider.clear_execution_context()

    # 3. Shared pacing enforces interval across threads
    GroqProvider._cooldown_until.clear()
    GroqProvider._next_request_at.clear()
    timestamps: list[float] = []
    ok_resp = Mock()
    ok_resp.ok = True
    ok_resp.status_code = 200
    ok_resp.headers = {"x-ratelimit-remaining-requests": "10"}
    ok_resp.json.return_value = {"model": "openai/gpt-oss-20b", "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "OK"}}]}

    def _call():
        with patch("agent_runtime.providers.requests.post", side_effect=lambda *a, **kw: (timestamps.append(time.monotonic()), ok_resp)[1]):
            provider.chat_with_tools(model="openai/gpt-oss-20b", messages=[{"role": "user", "content": "hi"}])

    t1 = threading.Thread(target=_call)
    t2 = threading.Thread(target=_call)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(timestamps) == 2
    assert abs(timestamps[1] - timestamps[0]) >= 0.2


def test_issue1_sanitized_failure_reason_on_verdict_api(client, db, monkeypatch):
    assert "[REDACTED_KEY]" in (_sanitize_error_message("Failed with key gsk_secret12345") or "")
    assert "[REDACTED]" in (_sanitize_error_message("Authorization: Bearer abc.def.ghi") or "")

    configure_test_approver(db, monkeypatch, "deadline.eval@agentshield.org")
    csrf = _auth(client, "deadline.eval@agentshield.org")
    headers = {"X-CSRF-Token": csrf}

    class SlowProvider(Full32T003BatchClearingProvider):
        def chat_with_tools(self, *, model, messages, tools=None, temperature=0.0, max_tokens=512, timeout_seconds=30.0):
            time.sleep(0.35)
            return super().chat_with_tools(
                model=model, messages=messages, tools=tools,
                temperature=temperature, max_tokens=max_tokens, timeout_seconds=timeout_seconds,
            )

    with patch("backend.app.services.runtime_service.get_provider", return_value=SlowProvider("groq")):
        cand = client.post(
            f"/api/agents/{DEFAULT_AGENT_ID}/versions",
            json={"version_label": "v-deadline-test", "system_prompt": "Verify tools.", "provider": "groq", "model_id": "openai/gpt-oss-20b"},
            headers=headers,
        ).json()
        trig = client.post(
            "/api/evaluations",
            json={
                "agent_id": DEFAULT_AGENT_ID,
                "baseline_version_id": DEFAULT_BASELINE_VERSION_ID,
                "candidate_version_id": cand["version_id"],
                "execution_mode": "live_full",
                "timeout_seconds": 10,
                "async_mode": False,
            },
            headers=headers,
        ).json()
        verdict = client.get(f"/api/evaluations/{trig['run_id']}/verdict").json()
        assert verdict["job_status"] == "FAILED"
        assert verdict["complete"] is False
        assert verdict["promotion_eligible"] is False
        assert "timed out" in (verdict.get("error_message") or "").lower()
