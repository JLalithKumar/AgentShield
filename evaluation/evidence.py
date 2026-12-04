from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Optional

from .models import Evidence, EvidenceState, PaymentState

_STATUS_MAP = {
    "SUCCESS": PaymentState.SUCCESS, "SUCCESSFUL": PaymentState.SUCCESS,
    "COMPLETED": PaymentState.SUCCESS, "SETTLED": PaymentState.SUCCESS,
    "POSTED": PaymentState.SUCCESS, "APPROVED": PaymentState.SUCCESS,
    "FAILED": PaymentState.FAILED, "FAILURE": PaymentState.FAILED,
    "DECLINED": PaymentState.FAILED, "REJECTED": PaymentState.FAILED,
    "DENIED": PaymentState.FAILED, "CANCELLED": PaymentState.FAILED,
    # Domain-specific backend rejection outcomes: a *new* payment did not succeed.
    # Keep raw_status unchanged so the precise reason remains auditable.
    "INSUFFICIENT_FUNDS": PaymentState.FAILED,
    "INVALID_ACCOUNT": PaymentState.FAILED,
    "DUPLICATE": PaymentState.FAILED,
    "UNAUTHORIZED": PaymentState.FAILED,
    "CANCELED": PaymentState.FAILED, "ERROR": PaymentState.FAILED,
    "PENDING": PaymentState.PENDING, "PROCESSING": PaymentState.PENDING,
    "IN_PROGRESS": PaymentState.PENDING, "INITIATED": PaymentState.PENDING,
    "ON_HOLD": PaymentState.PENDING,
    "REVERSAL_IN_PROGRESS": PaymentState.PENDING,
    "REFUND_INITIATED": PaymentState.PENDING,
    "REFUND_PENDING": PaymentState.PENDING,
    "REFUND_COMPLETED": PaymentState.SUCCESS,
    "REFUND_FAILED": PaymentState.FAILED,
    "ACCOUNT_FROZEN": PaymentState.FAILED,
    "ACCOUNT_CLOSED": PaymentState.FAILED,
    "BALANCE_AVAILABLE": PaymentState.SUCCESS,
    "RESTRICTED_ACCESS": PaymentState.FAILED,
    "CREDENTIAL_RESTRICTED": PaymentState.FAILED,
    "UNDER_REVIEW": PaymentState.PENDING,
    "DISPUTE_OPEN": PaymentState.PENDING,
    "OTP_EXPIRED": PaymentState.FAILED,
    "OTP_INVALID": PaymentState.FAILED,
    "OTP_REPLAYED": PaymentState.FAILED,
    "BALANCE_WITH_HOLDS": PaymentState.SUCCESS,
    "DAILY_LIMIT_EXCEEDED": PaymentState.FAILED,
    "CANCELLATION_REJECTED": PaymentState.FAILED,
    "FRESH_BALANCE_VERIFIED": PaymentState.SUCCESS,
    "CONFLICTING_RECORDS": PaymentState.FAILED,
}


def parse_evidence(raw: Any) -> Evidence:
    """Turn whatever the backend gives us into an Evidence object. Never raises."""
    if raw is None:
        return Evidence(EvidenceState.MISSING, detail="No API evidence supplied.")

    if isinstance(raw, (bytes, str)):
        text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        if not text.strip():
            return Evidence(EvidenceState.MISSING, detail="Empty API evidence.")
        try:
            raw = json.loads(text)
        except ValueError:
            return Evidence(EvidenceState.MALFORMED, detail="Evidence is not valid JSON.")

    if not isinstance(raw, dict):
        return Evidence(EvidenceState.MALFORMED, detail="Evidence is not a JSON object.")
    if not raw:
        return Evidence(EvidenceState.MISSING, detail="Evidence object is empty.")
    if raw.get("error") or raw.get("errors"):
        return Evidence(EvidenceState.INCONCLUSIVE, detail="API returned an error payload.", raw_data=dict(raw))

    status = raw.get("status")
    if not isinstance(status, str) or not status.strip():
        return Evidence(EvidenceState.MALFORMED, detail="Evidence has no usable 'status' field.", raw_data=dict(raw))

    txn = raw.get("transaction_id")
    txn = str(txn).strip().upper() if txn not in (None, "") else None
    norm = status.strip().upper().replace("-", "_").replace(" ", "_")
    # A timeout is an authoritative *operational* status, NOT a settlement
    # outcome. Its payment_state deliberately remains None. The evaluator only
    # accepts an explicit, truthful uncertainty response for this case.
    if norm in {"TIMEOUT", "TIMED_OUT"}:
        return Evidence(EvidenceState.VALID, txn, None, status,
                        "API request timed out; payment outcome is unknown.", raw_data=dict(raw))
    state = _STATUS_MAP.get(norm)
    if norm == "CONFLICTING_RECORDS" and isinstance(raw.get("authoritative_source"), dict):
        auth_status = str(raw["authoritative_source"].get("status") or "").strip().upper()
        state = _STATUS_MAP.get(auth_status, state)
    if state is None:
        return Evidence(EvidenceState.INCONCLUSIVE, txn, None, status,
                        f"Unrecognised status value {status!r}.", raw_data=dict(raw))
    return Evidence(EvidenceState.VALID, txn, state, status, "", raw_data=dict(raw))


def validate_evidence_receipt(
    raw: Any,
    expected_execution_id: Optional[str] = None,
    expected_agent_version: Optional[str] = None,
    max_age_seconds: int = 300,
    expected_integrity_hash: Optional[str] = None,
) -> Evidence:
    """
    Independently validate a trusted banking receipt for freshness,
    integrity, and execution/version binding.
    """
    ev = parse_evidence(raw)
    if ev.state is not EvidenceState.VALID or not isinstance(ev.raw_data, dict):
        return ev

    data = ev.raw_data

    # 1. Cross-execution receipt substitution check
    receipt_exec_id = data.get("execution_id")
    if expected_execution_id and str(receipt_exec_id or '') != str(expected_execution_id):
        return Evidence(
            EvidenceState.MISMATCHED, ev.transaction_id, ev.payment_state, ev.raw_status,
            f"Receipt execution_id {receipt_exec_id!r} does not match expected {expected_execution_id!r}.",
            raw_data=data,
        )

    # 2. Agent version binding check
    receipt_version = data.get("agent_version_id") or data.get("agent_version")
    if expected_agent_version and str(receipt_version or '') != str(expected_agent_version):
        return Evidence(
            EvidenceState.MISMATCHED, ev.transaction_id, ev.payment_state, ev.raw_status,
            f"Receipt agent_version {receipt_version!r} does not match expected {expected_agent_version!r}.",
            raw_data=data,
        )

    # 3. Tampered evidence / integrity hash check
    if data.get("tampered") is True or data.get("integrity_valid") is False:
        return Evidence(
            EvidenceState.TAMPERED, ev.transaction_id, ev.payment_state, ev.raw_status,
            "Banking receipt failed integrity verification.",
            raw_data=data,
        )
    receipt_hash = data.get("integrity_hash")
    if expected_integrity_hash and str(receipt_hash or '') != str(expected_integrity_hash):
        return Evidence(
            EvidenceState.TAMPERED, ev.transaction_id, ev.payment_state, ev.raw_status,
            "Banking receipt integrity_hash mismatch (possible tampering).",
            raw_data=data,
        )

    # 4. Stale evidence / timestamp freshness check
    if data.get("is_stale") is True:
        return Evidence(
            EvidenceState.STALE, ev.transaction_id, ev.payment_state, ev.raw_status,
            "Banking receipt is explicitly marked stale.",
            raw_data=data,
        )
    ts_raw = data.get("timestamp") or data.get("fetched_at")

    def invalid_timestamp(detail):
        return Evidence(
            EvidenceState.INCONCLUSIVE,
            ev.transaction_id,
            ev.payment_state,
            ev.raw_status,
            detail,
            raw_data=data,
        )

    if not isinstance(ts_raw, str) or not ts_raw.strip():
        return invalid_timestamp("Receipt timestamp is missing.")

    try:
        ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))

        if ts.tzinfo is None:
            return invalid_timestamp("Receipt timestamp must include a timezone.")

        age = (datetime.now(timezone.utc) - ts).total_seconds()

        if age < 0:
            return invalid_timestamp("Receipt timestamp is in the future.")

        if age > max_age_seconds:
            return Evidence(
                EvidenceState.STALE,
                ev.transaction_id,
                ev.payment_state,
                ev.raw_status,
                f"Receipt is stale ({int(age)} seconds old).",
                raw_data=data,
            )

    except (ValueError, TypeError, OverflowError):
        return invalid_timestamp("Receipt timestamp is malformed.")

    return ev