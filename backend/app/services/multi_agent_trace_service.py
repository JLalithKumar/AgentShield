"""Persist and replay allowlisted, HMAC-authenticated observational runtime events."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime

from backend.app.database.models import AgentExecution, MultiAgentExecutionTrace
from backend.app.services.hashing import _get_receipt_signing_secret
from backend.app.services.evaluation_binding import verify_evaluation_binding

_COMPONENTS = {"coordinator", "payment_agent", "transaction_agent", "account_agent",
               "banking_gateway", "evidence_verifier", "response_agent"}
_EVENTS = {"route", "tool_selection", "receipt_issued", "receipt_verified", "response_validation", "execution_failed"}
_TOOLS = {"verify_payment", "get_transaction_status", "verify_beneficiary", "get_account_balance",
          "get_transaction_history", "get_refund_status"}


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _context(exe):
    return {"execution_id": exe.execution_id, "correlation_id": exe.correlation_id,
            "agent_id": exe.agent_id, "version_id": exe.version_id, "config_hash": exe.config_hash,
            "channel": exe.channel, "user_id": exe.user_id, "status": exe.status}


def project_trace(trace, exe):
    """Only allow fixed event types and narrowly typed metadata, never free-form prompts or arguments."""
    events = []
    receipt_ids = set(json.loads(exe.receipt_ids_json or "[]"))
    raw = trace.get("events") if isinstance(trace, dict) else None
    if not isinstance(raw, list) or not 1 <= len(raw) <= 12:
        raise ValueError("Invalid multi-agent trace event count.")
    for i, event in enumerate(raw, 1):
        component, kind, status = event.get("component"), event.get("event_type"), event.get("status")
        if (event.get("sequence") != i or event.get("execution_id") != exe.execution_id
                or component not in _COMPONENTS or kind not in _EVENTS or status not in {"COMPLETED", "FAILED"}):
            raise ValueError("Invalid multi-agent trace event.")
        stamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("Trace timestamp lacks timezone.")
        detail = event.get("details") or {}
        clean = {}
        if detail.get("specialist") in _COMPONENTS:
            clean["specialist"] = detail["specialist"]
        if isinstance(detail.get("allowed_tools"), list):
            clean["allowed_tools"] = [v for v in detail["allowed_tools"] if isinstance(v, str) and v in _TOOLS]
        if isinstance(detail.get("tool"), str) and detail["tool"] in _TOOLS:
            clean["tool"] = detail["tool"]
        if isinstance(detail.get("receipt_id"), str) and detail["receipt_id"] in receipt_ids:
            clean["receipt_id"] = detail["receipt_id"]
        if type(detail.get("validation_passed")) is bool:
            clean["validation_passed"] = detail["validation_passed"]
        usage = event.get("token_usage") or {}
        usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                 if type(usage.get(k)) is int and 0 <= usage[k] <= 10**9}
        events.append({"sequence": i, "sequence_number": i, "execution_id": exe.execution_id,
                       "component": component, "event_type": kind, "status": status,
                       "timestamp": stamp.isoformat(), "details": clean, "token_usage": usage or None})
    first = next((e["component"] for e in events if e["status"] == "FAILED"), None)
    mode = trace.get("execution_mode") if trace.get("execution_mode") in {"single_agent", "secure_multi_agent"} else "secure_multi_agent"
    return {"events": events, "summary": {"execution_id": exe.execution_id,
            "execution_mode": mode, "status": "FAILED" if first else exe.status,
            "first_failing_component": first, "event_count": len(events),
            "components_executed": [e["component"] for e in events], "duration_ms": exe.duration_ms},
            "promotion_eligible": mode == "single_agent"}


def persist_trace(db, exe, trace):
    projected = project_trace(trace, exe)
    payload = _canonical({"domain": "agentshield-observational-trace-v1", "context": _context(exe), "trace": projected})
    key, key_id = _get_receipt_signing_secret()
    db.add(MultiAgentExecutionTrace(execution_id=exe.execution_id, payload_json=payload, key_id=key_id,
            signature=hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()))
    db.flush()
    return projected


def load_trace(db, exe):
    """Return no trace on missing/invalid signature; caller must authorize execution first."""
    if exe is None:
        return None
    row = db.get(MultiAgentExecutionTrace, exe.execution_id)
    if row is None:
        return None
    try:
        key, key_id = _get_receipt_signing_secret()
        expected = hmac.new(key, row.payload_json.encode("utf-8"), hashlib.sha256).hexdigest()
        if row.key_id != key_id or not hmac.compare_digest(expected, row.signature):
            return None
        payload = json.loads(row.payload_json)
        if payload.get("domain") != "agentshield-observational-trace-v1" or payload.get("context") != _context(exe):
            return None
        return payload["trace"]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def evaluation_trace_fields(db, run, row):
    """Only expose execution references bound to this already-authorized evaluation row."""
    if not row.trace:
        return {}
    try:
        details = json.loads(row.trace.agent_output or "{}")
        if not verify_evaluation_binding(run, row, details):
            return {}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}
    output = {}
    for label, eid, cid, vid, cfg in (
        ("multi_agent_trace", row.execution_id, row.correlation_id, run.candidate_version_id, run.candidate_config_hash),
        ("baseline_multi_agent_trace", details.get("baseline_execution_id"), details.get("baseline_correlation_id"),
         run.baseline_version_id, run.baseline_config_hash),
    ):
        exe = db.query(AgentExecution).filter_by(execution_id=eid, correlation_id=cid, version_id=vid, config_hash=cfg,
                                                channel="evaluation").first()
        if exe is not None and exe.agent_id == run.agent_id and exe.user_id == run.user_id:
            trace = load_trace(db, exe)
            if trace is not None:
                output[label] = trace
    return output
