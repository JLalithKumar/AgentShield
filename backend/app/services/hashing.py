"""Canonical SHA-256 hashing and server-side HMAC-SHA256 integrity utilities."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

_KEY_LOCK = threading.Lock()
_CACHED_LOCAL_SECRET: Optional[Tuple[bytes, str]] = None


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
    """Constant-time check verifying that an AgentVersion's stored config_hash matches its snapshot."""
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


_PLACEHOLDER_SECRET_MARKERS = (
    "replace_with",
    "your_secret",
    "changeme",
    "example",
)


def require_stable_receipt_signing_secret() -> Tuple[bytes, str]:
    """Validate and return an explicit stable receipt-signing secret from environment."""
    env_secret = (
        os.getenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET")
        or os.getenv("AGENTSHIELD_RECEIPT_SECRET")
        or ""
    ).strip()
    lowered = env_secret.lower()
    if (
        not env_secret
        or len(env_secret) < 32
        or any(marker in lowered for marker in _PLACEHOLDER_SECRET_MARKERS)
    ):
        raise RuntimeError(
            "AGENTSHIELD_RECEIPT_SIGNING_SECRET must be set to a stable secret of at least 32 characters "
            "when running in cloud/staging/production environments."
        )
    key_id = (os.getenv("AGENTSHIELD_RECEIPT_KEY_ID") or "srv-env-hmac-v1").strip()
    return hashlib.sha256(env_secret.encode("utf-8")).digest(), key_id


def _get_receipt_signing_secret() -> Tuple[bytes, str]:
    """
    Resolve the server-side HMAC-SHA256 signing key (never exposed to clients or LLMs).
    Uses AGENTSHIELD_RECEIPT_SIGNING_SECRET / AGENTSHIELD_RECEIPT_SECRET when configured.
    In cloud environments (AWS / staging / production / Render), fails closed if missing
    instead of falling back to ephemeral /tmp keys. Locally, falls back to a persisted OS
    temp key so local restarts can still verify SQLite receipts.
    """
    global _CACHED_LOCAL_SECRET
    from backend.app.core.config import is_cloud_environment

    env_secret = (
        os.getenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET")
        or os.getenv("AGENTSHIELD_RECEIPT_SECRET")
        or ""
    ).strip()
    if is_cloud_environment():
        return require_stable_receipt_signing_secret()
    if env_secret:
        key_id = (os.getenv("AGENTSHIELD_RECEIPT_KEY_ID") or "srv-env-hmac-v1").strip()
        return hashlib.sha256(env_secret.encode("utf-8")).digest(), key_id

    with _KEY_LOCK:
        if _CACHED_LOCAL_SECRET is not None:
            return _CACHED_LOCAL_SECRET

        key_path = Path(tempfile.gettempdir()) / "agentshield_receipt_hmac_v1.key.local"
        try:
            if key_path.exists():
                raw_hex = key_path.read_text(encoding="utf-8").strip()
                if len(raw_hex) >= 32:
                    _CACHED_LOCAL_SECRET = (bytes.fromhex(raw_hex), "srv-local-hmac-v1")
                    return _CACHED_LOCAL_SECRET
            generated = secrets.token_bytes(32)
            key_path.write_text(generated.hex(), encoding="utf-8")
            try:
                os.chmod(key_path, 0o600)
            except OSError:
                pass
            _CACHED_LOCAL_SECRET = (generated, "srv-local-hmac-v1")
            return _CACHED_LOCAL_SECRET
        except OSError:
            _CACHED_LOCAL_SECRET = (secrets.token_bytes(32), "srv-ephemeral-hmac-v1")
            return _CACHED_LOCAL_SECRET


def compute_receipt_payload_hash(
    validated_args: Dict[str, Any],
    authoritative_result: Dict[str, Any],
) -> str:
    """Compute canonical SHA-256 digest over authoritative tool inputs and response."""
    return hashlib.sha256(
        canonical_json({
            "validated_args": validated_args or {},
            "authoritative_result": authoritative_result or {},
        }).encode("utf-8")
    ).hexdigest()


def _receipt_signing_envelope(
    *,
    receipt_id: str,
    correlation_id: str,
    execution_id: Optional[str],
    tool_invocation_id: Optional[str],
    agent_version_id: Optional[str],
    transaction_reference: Optional[str],
    tool_name: str,
    payload_hash: str,
    result_timestamp: str,
    evidence_source: str,
    freshness_state: str,
    expires_at: Optional[str],
) -> bytes:
    envelope = {
        "receipt_id": str(receipt_id or ""),
        "correlation_id": str(correlation_id or ""),
        "execution_id": execution_id,
        "tool_invocation_id": tool_invocation_id,
        "agent_version_id": agent_version_id,
        "transaction_reference": transaction_reference,
        "tool_name": str(tool_name or ""),
        "payload_hash": str(payload_hash or ""),
        "result_timestamp": str(result_timestamp or ""),
        "evidence_source": str(evidence_source or ""),
        "freshness_state": str(freshness_state or ""),
        "expires_at": expires_at,
    }
    return canonical_json(envelope).encode("utf-8")


def compute_receipt_integrity(
    *,
    receipt_id: str,
    correlation_id: str,
    execution_id: Optional[str],
    tool_invocation_id: Optional[str],
    agent_version_id: Optional[str],
    transaction_reference: Optional[str],
    tool_name: str,
    validated_args: Dict[str, Any],
    authoritative_result: Dict[str, Any],
    result_timestamp: str,
    evidence_source: str,
    freshness_state: str,
    expires_at: Optional[str],
) -> Dict[str, Any]:
    """
    Generate payload SHA-256 and server-secret HMAC-SHA256 authentication tag
    over all binding context fields of a BankingToolReceipt.
    """
    payload_hash = compute_receipt_payload_hash(validated_args, authoritative_result)
    secret, key_id = _get_receipt_signing_secret()
    msg = _receipt_signing_envelope(
        receipt_id=receipt_id,
        correlation_id=correlation_id,
        execution_id=execution_id,
        tool_invocation_id=tool_invocation_id,
        agent_version_id=agent_version_id,
        transaction_reference=transaction_reference,
        tool_name=tool_name,
        payload_hash=payload_hash,
        result_timestamp=result_timestamp,
        evidence_source=evidence_source,
        freshness_state=freshness_state,
        expires_at=expires_at,
    )
    mac = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    return {
        "algorithm": "HMAC-SHA256",
        "key_id": key_id,
        "payload_sha256": payload_hash,
        "hmac_sha256": mac,
        "trusted_store": "server_database",
        "hmac_protected": True,
    }


def verify_receipt_integrity(
    *,
    receipt_id: str,
    correlation_id: str,
    execution_id: Optional[str],
    tool_invocation_id: Optional[str],
    agent_version_id: Optional[str],
    transaction_reference: Optional[str],
    tool_name: str,
    validated_args: Dict[str, Any],
    authoritative_result: Dict[str, Any],
    result_timestamp: str,
    evidence_source: str,
    freshness_state: str,
    expires_at: Optional[str],
    stored_payload_hash: Optional[str],
    stored_hmac: Optional[str],
) -> Tuple[bool, Optional[str]]:
    """
    Verify both canonical payload SHA-256 and keyed HMAC-SHA256.
    Detects plain-hash-only forgeries as TAMPERED.
    """
    if not stored_payload_hash or not stored_hmac:
        return False, "Missing server-side cryptographic HMAC or payload digest."

    expected_payload_hash = compute_receipt_payload_hash(validated_args, authoritative_result)
    if not hmac.compare_digest(str(stored_payload_hash), expected_payload_hash):
        return False, "Receipt payload digest mismatch: authoritative evidence payload was altered."

    secret, _ = _get_receipt_signing_secret()
    msg = _receipt_signing_envelope(
        receipt_id=receipt_id,
        correlation_id=correlation_id,
        execution_id=execution_id,
        tool_invocation_id=tool_invocation_id,
        agent_version_id=agent_version_id,
        transaction_reference=transaction_reference,
        tool_name=tool_name,
        payload_hash=expected_payload_hash,
        result_timestamp=result_timestamp,
        evidence_source=evidence_source,
        freshness_state=freshness_state,
        expires_at=expires_at,
    )
    expected_hmac = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(stored_hmac), expected_hmac):
        return False, "Receipt HMAC-SHA256 verification failed: receipt authenticity compromised."

    return True, None
