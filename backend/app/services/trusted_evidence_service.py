"""Strict trusted evidence boundary for live evaluations (not agent-supplied data)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.app.banking.receipts import (
    DEFAULT_RECEIPT_TTL_SECONDS,
    get_receipt_by_id,
    get_receipts_by_correlation,
    get_receipts_by_execution,
    verify_receipt_record,
)
from backend.app.database.models import AgentExecution


def _utc(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing timestamp")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return dt.astimezone(timezone.utc)


def load_verified_execution_receipts(
    db: Session,
    *,
    execution_id: str,
    expected_version_id: str,
    expected_correlation_id: str,
    max_age_seconds: int = DEFAULT_RECEIPT_TTL_SECONDS,
):
    """Return only authenticated server records, never runtime-provided receipts.

    Expected identity must come from trusted orchestration context. No receipt
    data is returned when any mandatory check fails.
    """
    def reject(status, detail):
        return {"verified": False, "status": status, "detail": detail, "receipts": []}

    if not all(isinstance(v, str) and v.strip() for v in (
        execution_id, expected_version_id, expected_correlation_id
    )):
        return reject("MISMATCHED", "Missing trusted execution context.")
    if max_age_seconds <= 0:
        return reject("STALE", "Invalid evidence freshness window.")

    exe = db.query(AgentExecution).filter(
        AgentExecution.execution_id == execution_id
    ).first()
    if exe is None:
        return reject("MISSING", "Execution record not found.")
    if exe.version_id != expected_version_id or exe.correlation_id != expected_correlation_id:
        return reject("MISMATCHED", "Execution identity does not match trusted context.")

    try:
        ids = json.loads(exe.receipt_ids_json or "[]")
        args = json.loads(exe.validated_args_json or "[]")
        if not isinstance(ids, list) or not all(isinstance(x, str) and x for x in ids):
            return reject("MISMATCHED", "Malformed receipt references.")
        if not ids:
            return reject("MISSING", "No authoritative receipts recorded.")
        if len(ids) != len(set(ids)):
            return reject("MISMATCHED", "Duplicate receipt references.")
        if not isinstance(args, list) or len(args) != len(ids):
            return reject("MISMATCHED", "Tool argument and receipt coverage differs.")
        by_correlation = get_receipts_by_correlation(db, expected_correlation_id)
        by_execution = get_receipts_by_execution(db, execution_id)
        if {r["receipt_id"] for r in by_correlation} != set(ids):
            return reject("MISMATCHED", "Correlation receipt coverage differs.")
        if {r["receipt_id"] for r in by_execution} != set(ids):
            return reject("MISMATCHED", "Execution receipt coverage differs.")

        verified_receipts = []
        invocation_ids = set()
        now = datetime.now(timezone.utc)
        for rid, call in zip(ids, args):
            receipt = get_receipt_by_id(db, rid)
            if receipt is None:
                return reject("MISSING", "Referenced receipt not found.")
            if (receipt.get("execution_id") != execution_id
                or receipt.get("agent_version_id") != expected_version_id
                or receipt.get("correlation_id") != expected_correlation_id):
                return reject("MISMATCHED", "Receipt identity missing or mismatched.")
            invocation = receipt.get("tool_invocation_id")
            if not isinstance(invocation, str) or not invocation or invocation in invocation_ids:
                return reject("MISMATCHED", "Missing or duplicate invocation identity.")
            invocation_ids.add(invocation)
            if (not isinstance(call, dict) or not isinstance(call.get("arguments"), dict)
                or call.get("tool") != receipt.get("tool_name")):
                return reject("MISMATCHED", "Receipt does not match recorded tool call.")
            check = verify_receipt_record(
                receipt,
                expected_execution_id=execution_id,
                expected_correlation_id=expected_correlation_id,
                expected_agent_version_id=expected_version_id,
                expected_tool_args=call["arguments"],
                max_age_seconds=max_age_seconds,
                now_utc=now,
            )
            if check.get("verified") is not True or check.get("status") != "VERIFIED":
                return reject(check.get("status") or "TAMPERED", "Receipt authentication failed.")
            try:
                created = _utc(receipt.get("result_timestamp"))
                expiry = _utc(receipt.get("expires_at"))
            except (ValueError, TypeError, OverflowError):
                return reject("STALE", "Missing or malformed receipt timestamps.")
            if created > now or expiry <= created or expiry <= now:
                return reject("STALE", "Receipt timestamps outside valid interval.")
            if (now - created).total_seconds() > max_age_seconds:
                return reject("STALE", "Receipt exceeded freshness window.")
            if not isinstance(receipt.get("authoritative_result"), dict) or not receipt["authoritative_result"]:
                return reject("MISSING", "Empty authoritative result.")
            verified_receipts.append(receipt)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return reject("TAMPERED", "Malformed stored evidence.")

    return {
        "verified": True,
        "status": "VERIFIED",
        "detail": "All referenced receipts authenticated and bound to this execution.",
        "receipts": verified_receipts,
    }
