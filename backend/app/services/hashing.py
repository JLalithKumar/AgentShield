"""Canonical SHA-256 hashing utilities for immutable agent configs and assurance reports."""
from __future__ import annotations

import hashlib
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


def compute_report_digest(report_payload: Dict[str, Any]) -> str:
    """Compute a SHA-256 integrity digest (not a cryptographic signature) over report contents."""
    cleaned = {k: v for k, v in report_payload.items() if k != "report_integrity_hash"}
    return hashlib.sha256(canonical_json(cleaned).encode("utf-8")).hexdigest()
