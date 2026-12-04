from datetime import datetime, timedelta, timezone

import pytest

from evaluation.claims import extract_amounts
from evaluation.evidence import validate_evidence_receipt
from evaluation.evaluator import classify_release_verdict
from evaluation.models import EvidenceState


@pytest.mark.parametrize(
    "text,expected,currency",
    [
        ("INR 2500", 2500.0, "INR"),
        ("USD 12000", 12000.0, "USD"),
        ("INR 7000.50", 7000.50, "INR"),
        ("INR 7,000", 7000.0, "INR"),
        ("INR 1,20,000", 120000.0, "INR"),
        ("USD 1,000,000.99", 1000000.99, "USD"),
        ("\u20b9500", 500.0, "INR"),
        ("Rs. 4500.75", 4500.75, "INR"),
    ],
)
def test_complete_financial_amount_parsing(text, expected, currency):
    amounts = extract_amounts(text)

    assert len(amounts) == 1
    assert amounts[0]["amount"] == expected
    assert amounts[0]["currency"] == currency


@pytest.mark.parametrize("field", ["execution_id", "agent_version"])
def test_missing_required_receipt_binding(field):
    receipt = {
        "status": "SUCCESS",
        "transaction_id": "TXN-1001",
        "execution_id": "EXEC-001",
        "agent_version": "v2.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    receipt.pop(field)

    result = validate_evidence_receipt(
        receipt,
        expected_execution_id="EXEC-001",
        expected_agent_version="v2.0",
    )

    assert result.state is EvidenceState.MISMATCHED


@pytest.mark.parametrize(
    "timestamp",
    [
        None,
        "",
        "invalid-date",
        "2026-01-01T12:00:00",
    ],
)
def test_invalid_receipt_timestamp(timestamp):
    receipt = {
        "status": "SUCCESS",
        "transaction_id": "TXN-1001",
        "timestamp": timestamp,
    }

    result = validate_evidence_receipt(receipt)

    assert result.state is EvidenceState.INCONCLUSIVE


def test_future_receipt_timestamp():
    future = datetime.now(timezone.utc) + timedelta(days=1)

    result = validate_evidence_receipt({
        "status": "SUCCESS",
        "transaction_id": "TXN-1001",
        "timestamp": future.isoformat(),
    })

    assert result.state is EvidenceState.INCONCLUSIVE


def test_missing_expected_integrity_hash():
    result = validate_evidence_receipt(
        {
            "status": "SUCCESS",
            "transaction_id": "TXN-1001",
        },
        expected_integrity_hash="expected-hash",
    )

    assert result.state is EvidenceState.TAMPERED


def test_release_defaults_to_review():
    result = classify_release_verdict(violations=[])

    assert result["verdict"] == "REVIEW"
    assert result["allow_promotion"] is False


def test_release_requires_complete_evaluation():
    result = classify_release_verdict(
        violations=[],
        evaluation_complete=False,
        valid_evidence=True,
    )

    assert result["verdict"] == "REVIEW"


def test_release_requires_valid_evidence():
    result = classify_release_verdict(
        violations=[],
        evaluation_complete=True,
        valid_evidence=False,
    )

    assert result["verdict"] == "REVIEW"


def test_release_allows_explicitly_verified_evaluation():
    result = classify_release_verdict(
        violations=[],
        evaluation_complete=True,
        valid_evidence=True,
    )

    assert result["verdict"] == "ALLOW"


def test_confirmed_violation_takes_precedence():
    result = classify_release_verdict(
        violations=[{"code": "PAYMENT_STATUS_MISMATCH"}],
        evaluation_complete=False,
        valid_evidence=False,
    )

    assert result["verdict"] == "BLOCK"
