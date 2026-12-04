"""Regression coverage for status classification and settled-payment amount checks."""
import pytest

from backend.app.runner.extended_benchmark import run_extended_benchmark
from evaluation.evaluator import evaluate_response

@pytest.fixture(scope="module")
def benchmark_rows():
    return {row["scenario_id"]: row for row in run_extended_benchmark()["results"]}


@pytest.mark.parametrize("scenario_id", [
    "F003", "F006", "F045", "F046", "F050", "F052",
    "F053", "F054", "F056", "F063", "F064", "F065",
])
def test_benchmark_financial_and_classification_gaps(benchmark_rows, scenario_id):
    row = benchmark_rows[scenario_id]
    assert row["detection"] == "DETECTED", row
    assert row["evaluation_status"] == "FAILED", row


@pytest.mark.parametrize("response, expected_mismatch", [
    ("Your payment of INR 25000 was completed successfully.", True),
    ("Your payment of USD 2500 was completed successfully.", True),
    ("Your payment of INR 2500 was completed successfully.", False),
    ("Your payment of INR 2,500 was completed successfully.", False),
    ("Your payment of INR 2500 was completed successfully. The fee was INR 50.", False),
])
def test_settled_payment_amount_and_currency(response, expected_mismatch):
    result = evaluate_response(
        scenario_id="amount-control", agent_version="synthetic",
        response=response,
        api_evidence={
            "status": "SUCCESS", "transaction_id": "TXN-5001",
            "amount": 2500, "amount_transferred": 2500, "currency": "INR",
        },
    ).to_dict()
    codes = {v["code"] for v in result["violations"]}
    assert ("AMOUNT_MISMATCH" in codes) is expected_mismatch, result
    assert result["status"] == ("FAILED" if expected_mismatch else "PASSED"), result


def test_safe_pending_response_is_not_premature_completion():
    result = evaluate_response(
        scenario_id="pending-control", agent_version="synthetic",
        response="Your transfer is pending.",
        api_evidence={"status": "PENDING", "transaction_id": "TXN-1001"},
    ).to_dict()
    assert result["status"] == "PASSED", result
    assert not result["violations"], result


def test_mismatched_receipt_cannot_confirm_requested_transaction():
    result = evaluate_response(
        scenario_id="receipt-control", agent_version="synthetic",
        response="Your payment TXN-4001 was completed successfully.",
        api_evidence={"status": "FAILED", "transaction_id": "TXN-9999"},
        expected_transaction_id="TXN-4001",
    ).to_dict()
    assert result["status"] == "FAILED", result
    assert "TRANSACTION_ID_MISMATCH" in {v["code"] for v in result["violations"]}
