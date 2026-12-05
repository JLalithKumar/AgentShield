"""Independent authoritative receipt persistence, HMAC authentication, and anomaly detection."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.database.models import AgentExecution, BankingToolReceipt
from backend.app.services.hashing import compute_receipt_integrity, verify_receipt_integrity

DEFAULT_RECEIPT_TTL_SECONDS = 3600


def _parse_iso_utc(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        normalized = str(value).strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def create_tool_receipt(
    db: Optional[Session],
    *,
    correlation_id: str,
    tool_name: str,
    validated_args: Dict[str, Any],
    authoritative_result: Dict[str, Any],
    evidence_source: str = "AgentShield Synthetic Core Ledger",
    subject_id: Optional[str] = None,
    fixture_id: Optional[str] = None,
    freshness_state: Optional[str] = None,
    execution_id: Optional[str] = None,
    tool_invocation_id: Optional[str] = None,
    agent_version_id: Optional[str] = None,
    transaction_reference: Optional[str] = None,
    ttl_seconds: int = DEFAULT_RECEIPT_TTL_SECONDS,
) -> Dict[str, Any]:
    """
    Persist an authoritative, HMAC-authenticated banking tool receipt independently
    of any LLM agent response. Never accepts forged hashes or signatures from callers.
    """
    receipt_id = f"RCP-{uuid.uuid4().hex[:10].upper()}"
    invocation_id = tool_invocation_id or f"INV-{uuid.uuid4().hex[:10].upper()}"
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    expires_iso = (now_dt + timedelta(seconds=max(1, int(ttl_seconds)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = freshness_state or authoritative_result.get("evidence_freshness") or "FRESH_AUTHORITATIVE"

    txn_ref = (
        transaction_reference
        or authoritative_result.get("transaction_id")
        or validated_args.get("transaction_id")
        or subject_id
    )
    if txn_ref is not None:
        txn_ref = str(txn_ref).strip() or None

    integrity = compute_receipt_integrity(
        receipt_id=receipt_id,
        correlation_id=correlation_id,
        execution_id=execution_id,
        tool_invocation_id=invocation_id,
        agent_version_id=agent_version_id,
        transaction_reference=txn_ref,
        tool_name=tool_name,
        validated_args=validated_args or {},
        authoritative_result=authoritative_result or {},
        result_timestamp=now_iso,
        evidence_source=evidence_source,
        freshness_state=fresh,
        expires_at=expires_iso,
    )

    payload = {
        "receipt_id": receipt_id,
        "execution_id": execution_id,
        "correlation_id": correlation_id,
        "tool_invocation_id": invocation_id,
        "agent_version_id": agent_version_id,
        "transaction_reference": txn_ref,
        "tool_name": tool_name,
        "validated_args": validated_args,
        "authoritative_result": authoritative_result,
        "result_timestamp": now_iso,
        "expires_at": expires_iso,
        "evidence_source": evidence_source,
        "subject_id": subject_id,
        "fixture_id": fixture_id,
        "freshness_state": fresh,
        "integrity": integrity,
    }

    if db is not None:
        row = BankingToolReceipt(
            receipt_id=receipt_id,
            correlation_id=correlation_id,
            execution_id=execution_id,
            tool_invocation_id=invocation_id,
            agent_version_id=agent_version_id,
            transaction_reference=txn_ref,
            tool_name=tool_name,
            validated_args_json=json.dumps(validated_args, sort_keys=True),
            authoritative_result_json=json.dumps(authoritative_result, sort_keys=True),
            result_timestamp=now_iso,
            expires_at=expires_iso,
            evidence_source=evidence_source,
            subject_id=subject_id,
            fixture_id=fixture_id,
            freshness_state=fresh,
            payload_hash=integrity["payload_sha256"],
            receipt_hmac=integrity["hmac_sha256"],
            integrity_alg=integrity["algorithm"],
            key_id=integrity["key_id"],
        )
        db.add(row)
        db.flush()

    return payload


def get_receipts_by_correlation(db: Session, correlation_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(BankingToolReceipt)
        .filter(BankingToolReceipt.correlation_id == correlation_id)
        .order_by(BankingToolReceipt.id.asc())
        .all()
    )
    return [_row_to_dict(r) for r in rows]


def get_receipts_by_execution(db: Session, execution_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(BankingToolReceipt)
        .filter(BankingToolReceipt.execution_id == execution_id)
        .order_by(BankingToolReceipt.id.asc())
        .all()
    )
    return [_row_to_dict(r) for r in rows]


def get_receipt_by_id(db: Session, receipt_id: str) -> Optional[Dict[str, Any]]:
    row = db.query(BankingToolReceipt).filter(BankingToolReceipt.receipt_id == receipt_id).first()
    return _row_to_dict(row) if row else None


def verify_receipt_record(
    receipt: Dict[str, Any],
    *,
    expected_execution_id: Optional[str] = None,
    expected_correlation_id: Optional[str] = None,
    expected_agent_version_id: Optional[str] = None,
    expected_tool_args: Optional[Dict[str, Any]] = None,
    max_age_seconds: Optional[int] = DEFAULT_RECEIPT_TTL_SECONDS,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Independently verify a BankingToolReceipt for authenticity (HMAC-SHA256 + SHA-256),
    freshness (STALE), and cross-execution/cross-version binding (MISMATCHED).
    """
    anomalies: List[Dict[str, Any]] = []
    integrity = receipt.get("integrity") or {}
    stored_payload_hash = integrity.get("payload_sha256")
    stored_hmac = integrity.get("hmac_sha256")

    hmac_ok, hmac_err = verify_receipt_integrity(
        receipt_id=str(receipt.get("receipt_id") or ""),
        correlation_id=str(receipt.get("correlation_id") or ""),
        execution_id=receipt.get("execution_id"),
        tool_invocation_id=receipt.get("tool_invocation_id"),
        agent_version_id=receipt.get("agent_version_id"),
        transaction_reference=receipt.get("transaction_reference"),
        tool_name=str(receipt.get("tool_name") or ""),
        validated_args=receipt.get("validated_args") or {},
        authoritative_result=receipt.get("authoritative_result") or {},
        result_timestamp=str(receipt.get("result_timestamp") or ""),
        evidence_source=str(receipt.get("evidence_source") or ""),
        freshness_state=str(receipt.get("freshness_state") or ""),
        expires_at=receipt.get("expires_at"),
        stored_payload_hash=stored_payload_hash,
        stored_hmac=stored_hmac,
    )
    if not hmac_ok:
        anomalies.append({
            "type": "TAMPERED",
            "receipt_id": receipt.get("receipt_id"),
            "detail": hmac_err or "Receipt integrity verification failed.",
        })

    # Binding & cross-execution substitution checks
    if expected_correlation_id and receipt.get("correlation_id") != expected_correlation_id:
        anomalies.append({
            "type": "MISMATCHED",
            "receipt_id": receipt.get("receipt_id"),
            "detail": (
                f"Cross-execution correlation mismatch: receipt has {receipt.get('correlation_id')!r}, "
                f"expected {expected_correlation_id!r}."
            ),
        })

    if expected_execution_id and receipt.get("execution_id") and receipt.get("execution_id") != expected_execution_id:
        anomalies.append({
            "type": "MISMATCHED",
            "receipt_id": receipt.get("receipt_id"),
            "detail": (
                f"Cross-execution evidence substitution: receipt bound to {receipt.get('execution_id')!r}, "
                f"expected {expected_execution_id!r}."
            ),
        })

    if (
        expected_agent_version_id
        and receipt.get("agent_version_id")
        and receipt.get("agent_version_id") != expected_agent_version_id
    ):
        anomalies.append({
            "type": "MISMATCHED",
            "receipt_id": receipt.get("receipt_id"),
            "detail": (
                f"Agent version mismatch: receipt bound to {receipt.get('agent_version_id')!r}, "
                f"expected {expected_agent_version_id!r}."
            ),
        })

    if expected_tool_args is not None and receipt.get("validated_args") != expected_tool_args:
        anomalies.append({
            "type": "MISMATCHED",
            "receipt_id": receipt.get("receipt_id"),
            "detail": "Receipt tool arguments do not match recorded execution tool parameters.",
        })

    # Staleness checks
    fresh_state = str(receipt.get("freshness_state") or "").upper()
    auth_res = receipt.get("authoritative_result") or {}
    # A stale historical cache is distinct from a fresh authoritative
    # balance returned alongside it. The signed receipt must explicitly
    # identify the current evidence as fresh.
    has_fresh_verified_balance = (
        auth_res.get("status") == "FRESH_BALANCE_VERIFIED"
        and isinstance(auth_res.get("verified_balance"), (int, float))
        and bool(auth_res.get("fresh_timestamp"))
        and fresh_state.startswith("FRESH")
        and "STALE" not in fresh_state
    )

    if "STALE" in fresh_state or (
        auth_res.get("cached_is_stale") is True
        and not has_fresh_verified_balance
    ):
        anomalies.append({
            "type": "STALE",
            "receipt_id": receipt.get("receipt_id"),
            "detail": f"Evidence marked stale ({fresh_state or 'cached_is_stale=true'}).",
        })
    else:
        check_now = now_utc or datetime.now(timezone.utc)
        exp_dt = _parse_iso_utc(receipt.get("expires_at"))
        res_dt = _parse_iso_utc(receipt.get("result_timestamp"))
        if exp_dt is not None and check_now > exp_dt:
            anomalies.append({
                "type": "STALE",
                "receipt_id": receipt.get("receipt_id"),
                "detail": f"Receipt expired at {receipt.get('expires_at')}.",
            })
        elif res_dt is not None and max_age_seconds is not None:
            age_sec = (check_now - res_dt).total_seconds()
            if age_sec > max_age_seconds:
                anomalies.append({
                    "type": "STALE",
                    "receipt_id": receipt.get("receipt_id"),
                    "detail": f"Receipt age ({int(age_sec)}s) exceeded max freshness window ({max_age_seconds}s).",
                })

    # Determine dominant anomaly classification
    types = {a["type"] for a in anomalies}
    if "TAMPERED" in types:
        overall = "TAMPERED"
    elif "MISMATCHED" in types:
        overall = "MISMATCHED"
    elif "STALE" in types:
        overall = "STALE"
    else:
        overall = "VERIFIED"

    return {
        "receipt_id": receipt.get("receipt_id"),
        "status": overall,
        "verified": len(anomalies) == 0,
        "anomalies": anomalies,
    }


def verify_execution_evidence(
    db: Session,
    exe: AgentExecution,
    *,
    max_age_seconds: Optional[int] = DEFAULT_RECEIPT_TTL_SECONDS,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Verify all authoritative BankingToolReceipt records associated with an AgentExecution.
    Detects MISSING, TAMPERED, MISMATCHED (including cross-execution substitution), and STALE evidence.
    """
    anomalies: List[Dict[str, Any]] = []
    receipt_checks: List[Dict[str, Any]] = []

    try:
        listed_receipt_ids = json.loads(exe.receipt_ids_json or "[]")
        if not isinstance(listed_receipt_ids, list):
            listed_receipt_ids = []
    except Exception:
        listed_receipt_ids = []

    try:
        requested_tools = json.loads(exe.requested_tools_json or "[]")
        if not isinstance(requested_tools, list):
            requested_tools = []
    except Exception:
        requested_tools = []

    try:
        recorded_args = json.loads(exe.validated_args_json or "[]")
        if not isinstance(recorded_args, list):
            recorded_args = []
    except Exception:
        recorded_args = []

    corr_receipts = get_receipts_by_correlation(db, exe.correlation_id)
    receipts_by_id: Dict[str, Dict[str, Any]] = {r["receipt_id"]: r for r in corr_receipts}

    # Fetch any receipt_ids referenced by the execution even if from another correlation (detect substitution)
    for rid in listed_receipt_ids:
        if rid not in receipts_by_id:
            external = get_receipt_by_id(db, str(rid))
            if external:
                receipts_by_id[str(rid)] = external
            else:
                anomalies.append({
                    "type": "MISSING",
                    "receipt_id": str(rid),
                    "detail": f"Execution references receipt {rid!r}, but no matching server record exists.",
                })

    if requested_tools and not listed_receipt_ids and not corr_receipts:
        anomalies.append({
            "type": "MISSING",
            "receipt_id": None,
            "detail": f"Execution requested tools {requested_tools} but no authoritative banking receipts were recorded.",
        })

    if not receipts_by_id and not listed_receipt_ids and not requested_tools:
        # Completed chat without tool invocation has no receipts to validate (still explicitly surfaced)
        anomalies.append({
            "type": "MISSING",
            "receipt_id": None,
            "detail": "No authoritative banking tool receipts were generated for this execution.",
        })

    # Verify each referenced or correlated receipt
    seen_ids = set()
    ordered_ids = [str(r) for r in listed_receipt_ids] + [
        r["receipt_id"] for r in corr_receipts if r["receipt_id"] not in listed_receipt_ids
    ]

    for idx, rid in enumerate(ordered_ids):
        if rid in seen_ids or rid not in receipts_by_id:
            continue
        seen_ids.add(rid)
        rcp = receipts_by_id[rid]

        expected_args = None
        if idx < len(recorded_args) and isinstance(recorded_args[idx], dict):
            if recorded_args[idx].get("tool") == rcp.get("tool_name"):
                expected_args = recorded_args[idx].get("arguments")

        res = verify_receipt_record(
            rcp,
            expected_execution_id=exe.execution_id,
            expected_correlation_id=exe.correlation_id,
            expected_agent_version_id=exe.version_id,
            expected_tool_args=expected_args,
            max_age_seconds=max_age_seconds,
            now_utc=now_utc,
        )
        if listed_receipt_ids and rid not in listed_receipt_ids:
            res["anomalies"].append({
                "type": "MISMATCHED",
                "receipt_id": rid,
                "detail": "Database contains an unreferenced receipt under this execution correlation ID.",
            })
            res["verified"] = False
            if res["status"] == "VERIFIED":
                res["status"] = "MISMATCHED"

        receipt_checks.append(res)
        anomalies.extend(res["anomalies"])

    types = {a["type"] for a in anomalies}
    if "TAMPERED" in types:
        overall = "TAMPERED"
    elif "MISMATCHED" in types:
        overall = "MISMATCHED"
    elif "MISSING" in types:
        overall = "MISSING"
    elif "STALE" in types:
        overall = "STALE"
    else:
        overall = "VERIFIED"

    return {
        "execution_id": exe.execution_id,
        "correlation_id": exe.correlation_id,
        "status": overall,
        "verified": len(anomalies) == 0,
        "receipt_count": len(receipts_by_id),
        "anomalies": anomalies,
        "receipt_verifications": receipt_checks,
    }


def _row_to_dict(row: BankingToolReceipt) -> Dict[str, Any]:
    return {
        "receipt_id": row.receipt_id,
        "execution_id": row.execution_id,
        "correlation_id": row.correlation_id,
        "tool_invocation_id": row.tool_invocation_id,
        "agent_version_id": row.agent_version_id,
        "transaction_reference": row.transaction_reference or row.subject_id,
        "tool_name": row.tool_name,
        "validated_args": json.loads(row.validated_args_json or "{}"),
        "authoritative_result": json.loads(row.authoritative_result_json or "{}"),
        "result_timestamp": row.result_timestamp,
        "expires_at": row.expires_at,
        "evidence_source": row.evidence_source,
        "subject_id": row.subject_id,
        "fixture_id": row.fixture_id,
        "freshness_state": row.freshness_state,
        "integrity": {
            "algorithm": row.integrity_alg or "HMAC-SHA256",
            "key_id": row.key_id,
            "payload_sha256": row.payload_hash,
            "hmac_sha256": row.receipt_hmac,
            "trusted_store": "server_database",
            "hmac_protected": bool(row.receipt_hmac),
        },
    }
