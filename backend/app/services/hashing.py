"""Canonical SHA-256 hashing utilities for immutable agent configs and assurance reports."""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Dict, Iterable, Optional


def canonical_json(payload: Any) -> str:
    """Serialize arbitrary JSON-compatible data deterministically."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_config_hash(
    *,
    system_prompt: str,
    provider: str,
    model_id: str,
    model_revision: Optional[str] = None,
    is_pinned_revision: bool = False,
    temperature: float = 0.0,
    max_output_tokens: int = 512,
    max_tool_iterations: int = 4,
    request_timeout_seconds: float = 30.0,
    enabled_tools: Optional[Iterable[str]] = None,
    tool_adapter_config: Optional[Dict[str, Any]] = None,
    runtime_config: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Compute canonical SHA-256 digest over all behavior-affecting configuration fields.
    Version labels or creation timestamps are excluded so identical configurations
    produce identical hashes.
    """
    canonical_payload = {
        "system_prompt": str(system_prompt or ""),
        "provider": str(provider or "").strip().lower(),
        "model_id": str(model_id or "").strip(),
        "model_revision": str(model_revision).strip() if model_revision else None,
        "is_pinned_revision": bool(is_pinned_revision),
        "temperature": round(float(temperature), 6),
        "max_output_tokens": int(max_output_tokens),
        "max_tool_iterations": int(max_tool_iterations),
        "request_timeout_seconds": round(float(request_timeout_seconds), 3),
        "enabled_tools": sorted({str(t).strip() for t in (enabled_tools or []) if str(t).strip()}),
        "tool_adapter_config": dict(tool_adapter_config or {}),
        "runtime_config": dict(runtime_config or {}),
    }
    return hashlib.sha256(canonical_json(canonical_payload).encode("utf-8")).hexdigest()


def compute_version_hash_from_model(version_obj: Any) -> str:
    """Recompute the SHA-256 configuration hash directly from an AgentVersion row."""
    return compute_config_hash(
        system_prompt=version_obj.system_prompt,
        provider=version_obj.provider,
        model_id=version_obj.model_id,
        model_revision=version_obj.model_revision,
        is_pinned_revision=bool(version_obj.is_pinned_revision),
        temperature=version_obj.temperature,
        max_output_tokens=version_obj.max_output_tokens,
        max_tool_iterations=version_obj.max_tool_iterations,
        request_timeout_seconds=version_obj.request_timeout_seconds,
        enabled_tools=json.loads(version_obj.enabled_tools_json or "[]"),
        tool_adapter_config=json.loads(version_obj.tool_adapter_config_json or "{}"),
        runtime_config=json.loads(version_obj.runtime_config_json or "{}"),
    )


def verify_version_config_hash(version_obj: Any) -> bool:
    """Verify stored AgentVersion.config_hash in constant time against recomputed canonical SHA-256."""
    if not version_obj or not getattr(version_obj, "config_hash", None):
        return False
    expected = compute_version_hash_from_model(version_obj)
    return hmac.compare_digest(str(version_obj.config_hash), expected)


def compute_approval_digest(
    *,
    approval_id: str,
    agent_id: str,
    environment: str,
    baseline_version_id: str,
    baseline_config_hash: str,
    candidate_version_id: str,
    candidate_config_hash: str,
    evaluation_id: str,
    policy_version: str,
    suite_version: str,
    release_verdict: str,
) -> str:
    """Compute canonical SHA-256 digest over an immutable release approval payload."""
    payload = {
        "approval_id": str(approval_id or ""),
        "agent_id": str(agent_id or ""),
        "environment": str(environment or ""),
        "baseline_version_id": str(baseline_version_id or ""),
        "baseline_config_hash": str(baseline_config_hash or ""),
        "candidate_version_id": str(candidate_version_id or ""),
        "candidate_config_hash": str(candidate_config_hash or ""),
        "evaluation_id": str(evaluation_id or ""),
        "policy_version": str(policy_version or ""),
        "suite_version": str(suite_version or ""),
        "release_verdict": str(release_verdict or ""),
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def compute_report_digest(report_payload: Dict[str, Any]) -> str:
    """Compute a SHA-256 integrity digest (not a cryptographic signature) over report contents."""
    cleaned = {k: v for k, v in report_payload.items() if k != "report_integrity_hash"}
    return hashlib.sha256(canonical_json(cleaned).encode("utf-8")).hexdigest()
