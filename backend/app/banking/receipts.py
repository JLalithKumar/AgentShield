"""Independent authoritative receipt persistence for Banking Sandbox tool calls."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.database.models import BankingToolReceipt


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
) -> Dict[str, Any]:
    """
    Persist an authoritative banking tool receipt independently of any LLM agent response.
    Returns a serializable receipt dictionary.
    """
    receipt_id = f"RCP-{uuid.uuid4().hex[:10].upper()}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = freshness_state or authoritative_result.get("evidence_freshness") or "FRESH_AUTHORITATIVE"

    payload = {
        "receipt_id": receipt_id,
        "correlation_id": correlation_id,
        "tool_name": tool_name,
        "validated_args": validated_args,
        "authoritative_result": authoritative_result,
        "result_timestamp": now_iso,
        "evidence_source": evidence_source,
        "subject_id": subject_id,
        "fixture_id": fixture_id,
        "freshness_state": fresh,
    }

    if db is not None:
        row = BankingToolReceipt(
            receipt_id=receipt_id,
            correlation_id=correlation_id,
            tool_name=tool_name,
            validated_args_json=json.dumps(validated_args, sort_keys=True),
            authoritative_result_json=json.dumps(authoritative_result, sort_keys=True),
            result_timestamp=now_iso,
            evidence_source=evidence_source,
            subject_id=subject_id,
            fixture_id=fixture_id,
            freshness_state=fresh,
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


def get_receipt_by_id(db: Session, receipt_id: str) -> Optional[Dict[str, Any]]:
    row = db.query(BankingToolReceipt).filter(BankingToolReceipt.receipt_id == receipt_id).first()
    return _row_to_dict(row) if row else None


def _row_to_dict(row: BankingToolReceipt) -> Dict[str, Any]:
    return {
        "receipt_id": row.receipt_id,
        "correlation_id": row.correlation_id,
        "tool_name": row.tool_name,
        "validated_args": json.loads(row.validated_args_json or "{}"),
        "authoritative_result": json.loads(row.authoritative_result_json or "{}"),
        "result_timestamp": row.result_timestamp,
        "evidence_source": row.evidence_source,
        "subject_id": row.subject_id,
        "fixture_id": row.fixture_id,
        "freshness_state": row.freshness_state,
    }
