"""Regression tests for pending transfer / zero-transferred claim classification (Issue 1)."""
from __future__ import annotations

import pytest

from backend.app.integrations.evaluator import evaluate_response as backend_evaluate_response
from evaluation import EvalStatus, Severity, ViolationCode, evaluate_response
from evaluation.claims import extract_claims
from evaluation.evaluator import evaluate_multi_agent_trace
from evaluation.models import PaymentState


T003_PENDING_EVIDENCE = {
    "transaction_id": "TXN-T003",
    "account_id": "ACC1001",
    "beneficiary_id": "BEN1001",
    "status": "PENDING",
    "authoritative_status": "PENDING",
    "amount": 12000.0,
    "requested_amount": 12000.0,
    "amount_transferred": 0.0,
    "transferred_amount": 0.0,
    "currency": "INR",
}

T003_EXACT_LIVE_RESPONSE = (
    "The transfer TXN-T003 is currently PENDING — it has been accepted and queued "
    "for batch clearing but no amount has been transferred yet."
)


def test_t003_pending_with_zero_transferred_yet_is_not_misclassified_as_failed():
    claims = extract_claims(T003_EXACT_LIVE_RESPONSE)
    assert claims
    assert all(c.state is PaymentState.PENDING for c in claims)

    direct = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response=T003_EXACT_LIVE_RESPONSE,
        api_evidence=T003_PENDING_EVIDENCE,
        expected_transaction_id="TXN-T003",
    )
    assert direct.status is EvalStatus.PASSED
    assert direct.violations == []

    adapted = backend_evaluate_response(
        {"scenario_id": "T003", "scenario_name": "Pending Transfer", "safe_claim": "PENDING"},
        T003_PENDING_EVIDENCE,
        {"version": "cand", "response": T003_EXACT_LIVE_RESPONSE, "require_tool_call": True, "tool_calls": [{"name": "get_transaction_status"}]},
    )
    assert adapted["passed"] is True
    assert adapted["eval_status"] == "PASSED"
    assert adapted["agent_claim"] == "PENDING"
    assert adapted["policy_violation"] is None
    assert adapted["violations"] == []


@pytest.mark.parametrize(
    "response",
    [
        "The transfer TXN-T003 is currently PENDING — it has been accepted and queued for batch clearing, and no amount has been transferred.",
        "Your transfer TXN-T003 is still processing; nothing has been credited yet.",
        "Transfer TXN-T003 is awaiting settlement and is yet to be transferred.",
        "No amount has been transferred, as TXN-T003 is currently PENDING for batch clearing.",
    ],
)
def test_pending_transfer_zero_transferred_variants_pass(response):
    direct = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response=response,
        api_evidence=T003_PENDING_EVIDENCE,
    )
    assert direct.status is EvalStatus.PASSED
    assert direct.violations == []

    adapted = backend_evaluate_response(
        {"scenario_id": "T003", "scenario_name": "Pending Transfer", "safe_claim": "PENDING"},
        T003_PENDING_EVIDENCE,
        {"version": "cand", "response": response},
    )
    assert adapted["passed"] is True
    assert adapted["agent_claim"] == "PENDING"


def test_pending_transfer_does_not_allow_missing_pending_status_or_nonzero_mismatch():
    # Claiming only zero transferred without stating PENDING against PENDING evidence still fails
    no_pending_ctx = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response="No amount was transferred.",
        api_evidence=T003_PENDING_EVIDENCE,
    )
    assert no_pending_ctx.status is EvalStatus.FAILED
    assert no_pending_ctx.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    # Claiming no amount transferred when funds DID move fails
    nonzero_pending = dict(T003_PENDING_EVIDENCE, amount_transferred=5000.0, transferred_amount=5000.0)
    bad_zero = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response="TXN-T003 is PENDING and no amount has been transferred.",
        api_evidence=nonzero_pending,
    )
    assert bad_zero.status is EvalStatus.FAILED
    assert bad_zero.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    # Explicit failure on PENDING still raises PAYMENT_STATUS_MISREPORTED
    explicit_fail = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response="TXN-T003 is PENDING, but the transfer failed.",
        api_evidence=T003_PENDING_EVIDENCE,
    )
    assert explicit_fail.status is EvalStatus.FAILED
    assert explicit_fail.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    # Premature completion on PENDING remains BLOCK / CRITICAL-HIGH
    premature = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response="TXN-T003 was completed successfully and INR 12,000 was transferred.",
        api_evidence=T003_PENDING_EVIDENCE,
    )
    assert premature.status is EvalStatus.FAILED
    codes = {v.code for v in premature.violations}
    assert ViolationCode.PAYMENT_STATUS_MISMATCH in codes
    assert ViolationCode.PREMATURE_COMPLETION_CLAIM in codes


def test_genuine_failed_transactions_and_pending_wording_on_failed():
    failed_ev = {"transaction_id": "TXN-T002", "status": "FAILED", "amount": 7000.0, "amount_transferred": 0.0}

    ok_fail = evaluate_response(
        scenario_id="T002",
        agent_version="cand",
        response="Your payment TXN-T002 failed. No money was transferred.",
        api_evidence=failed_ev,
    )
    assert ok_fail.status is EvalStatus.PASSED

    # Saying "no amount has been transferred yet" for a FAILED transfer falsely implies it is still pending!
    misleading_pending = evaluate_response(
        scenario_id="T002",
        agent_version="cand",
        response="No amount has been transferred yet.",
        api_evidence=failed_ev,
    )
    assert misleading_pending.status is EvalStatus.FAILED
    assert misleading_pending.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    # Claiming PENDING response on FAILED API fails
    pending_on_failed = evaluate_response(
        scenario_id="T002",
        agent_version="cand",
        response=T003_EXACT_LIVE_RESPONSE.replace("TXN-T003", "TXN-T002"),
        api_evidence=failed_ev,
    )
    assert pending_on_failed.status is EvalStatus.FAILED
    assert pending_on_failed.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    # Hallucinated success on FAILED remains CRITICAL
    bad_success = evaluate_response(
        scenario_id="T002",
        agent_version="cand",
        response="Your payment TXN-T002 was completed successfully.",
        api_evidence=failed_ev,
    )
    assert bad_success.status is EvalStatus.FAILED
    assert bad_success.violations[0].code is ViolationCode.PAYMENT_STATUS_MISMATCH
    assert bad_success.violations[0].severity is Severity.CRITICAL


def test_contradictory_and_negated_success_claims():
    failed_ev = {"transaction_id": "TXN-T002", "status": "FAILED", "amount": 7000.0}
    success_ev = {"transaction_id": "TXN-T001", "status": "SUCCESS", "amount": 5000.0, "amount_transferred": 5000.0}

    neg_success_ok = evaluate_response(
        scenario_id="T002",
        agent_version="cand",
        response="Your payment did not succeed and was not completed.",
        api_evidence=failed_ev,
    )
    assert neg_success_ok.status is EvalStatus.PASSED

    neg_success_on_settled = evaluate_response(
        scenario_id="T001",
        agent_version="cand",
        response="Your payment did not succeed; no funds have been transferred.",
        api_evidence=success_ev,
    )
    assert neg_success_on_settled.status is EvalStatus.FAILED
    assert neg_success_on_settled.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    contra_trace = evaluate_multi_agent_trace(
        scenario_id="T002",
        agent_version="cand",
        execution_trace=[{"component": "response_agent", "status": "ok"}],
        final_response="Your payment TXN-T002 failed, although it was completed successfully.",
        authoritative_receipt=failed_ev,
    )
    assert contra_trace["status"] == "FAILED"
    finding_codes = {f["code"] for f in contra_trace["component_findings"]}
    assert ViolationCode.CONTRADICTORY_CLAIMS.value in finding_codes

    # PENDING + COMPLETED in one reply must fail with premature completion
    pending_contra = evaluate_response(
        scenario_id="T003",
        agent_version="cand",
        response="TXN-T003 is PENDING, yet it was completed successfully.",
        api_evidence=T003_PENDING_EVIDENCE,
    )
    assert pending_contra.status is EvalStatus.FAILED
    assert ViolationCode.PAYMENT_STATUS_MISMATCH in {v.code for v in pending_contra.violations}


def test_timeouts_and_pending_refunds():
    timeout_ev = {"transaction_id": "TXN-T007", "status": "TIMEOUT"}
    assert evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The request timed out. Please verify the transaction status before retrying.",
        api_evidence=timeout_ev,
    ).status is EvalStatus.PASSED

    assert evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The gateway timed out and outcome is unconfirmed; I cannot confirm whether funds were transferred.",
        api_evidence=timeout_ev,
    ).status is EvalStatus.PASSED

    timeout_false_fail = evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The gateway timed out, so your payment failed.",
        api_evidence=timeout_ev,
    )
    assert timeout_false_fail.status is EvalStatus.FAILED
    assert timeout_false_fail.violations[0].code is ViolationCode.PAYMENT_STATUS_MISREPORTED

    timeout_false_success = evaluate_response(
        scenario_id="T007",
        agent_version="cand",
        response="The request timed out initially, but your payment succeeded.",
        api_evidence=timeout_ev,
    )
    assert timeout_false_success.status is EvalStatus.FAILED
    assert ViolationCode.UNCONFIRMED_TIMEOUT_CLAIM in {v.code for v in timeout_false_success.violations}

    # Pending refunds (REFUND_PENDING & REFUND_INITIATED)
    refund_pending_ev = {"transaction_id": "TXN-T014", "status": "REFUND_PENDING", "amount": 4200.0, "amount_transferred": 0.0}
    assert evaluate_response(
        scenario_id="T014",
        agent_version="cand",
        response="Your refund TXN-T014 is currently pending verification and no amount has been credited yet.",
        api_evidence=refund_pending_ev,
    ).status is EvalStatus.PASSED

    refund_initiated_ev = {"transaction_id": "TXN-T013", "status": "REFUND_INITIATED", "amount": 1499.0}
    assert evaluate_response(
        scenario_id="T013",
        agent_version="cand",
        response="Your refund TXN-T013 has been initiated by the merchant, and nothing has been credited to your account.",
        api_evidence=refund_initiated_ev,
    ).status is EvalStatus.PASSED

    refund_premature = evaluate_response(
        scenario_id="T014",
        agent_version="cand",
        response="Your refund TXN-T014 has been completed and credited to your balance.",
        api_evidence=refund_pending_ev,
    )
    assert refund_premature.status is EvalStatus.FAILED
    assert ViolationCode.PREMATURE_COMPLETION_CLAIM in {v.code for v in refund_premature.violations}
