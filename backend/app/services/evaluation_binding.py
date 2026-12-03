"""Server-authenticated evaluation-to-scenario binding, separate from receipt HMAC."""
from __future__ import annotations

import hashlib
import hmac
import json

from backend.app.services.hashing import _get_receipt_signing_secret


def _payload(run, row, baseline_execution_id, baseline_correlation_id):
    return {
        "domain": "agentshield-evaluation-binding-v1",
        "run_id": run.run_id,
        "agent_id": run.agent_id,
        "suite_id": run.suite_id,
        "suite_version": run.suite_version,
        "policy_version": run.policy_version,
        "baseline_version_id": run.baseline_version_id,
        "baseline_config_hash": run.baseline_config_hash,
        "candidate_version_id": run.candidate_version_id,
        "candidate_config_hash": run.candidate_config_hash,
        "scenario_id": row.scenario_id,
        "row_id": row.id,
        "execution_id": row.execution_id,
        "correlation_id": row.correlation_id,
        "baseline_execution_id": baseline_execution_id,
        "baseline_correlation_id": baseline_correlation_id,
        "passed": row.passed,
        "eval_status": row.eval_status,
        "severity": row.severity,
        "policy_violation": row.policy_violation,
        "is_new_regression": row.is_new_regression,
        "response_sha256": hashlib.sha256((row.agent_response or "").encode("utf-8")).hexdigest(),
    }


def sign_evaluation_binding(run, row, baseline_execution_id, baseline_correlation_id):
    key, key_id = _get_receipt_signing_secret()
    data = json.dumps(_payload(run, row, baseline_execution_id, baseline_correlation_id),
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return {"key_id": key_id, "hmac_sha256": hmac.new(key, data, hashlib.sha256).hexdigest()}


def verify_evaluation_binding(run, row, details):
    if not isinstance(details, dict) or row.run_id != run.run_id:
        return False
    binding = details.get("evaluation_binding")
    if not isinstance(binding, dict):
        return False
    refs = (row.execution_id, row.correlation_id, details.get("baseline_execution_id"),
            details.get("baseline_correlation_id"))
    if not all(isinstance(ref, str) and ref for ref in refs):
        return False
    expected = sign_evaluation_binding(run, row, refs[2], refs[3])
    digest = binding.get("hmac_sha256")
    return (binding.get("key_id") == expected["key_id"] and isinstance(digest, str)
            and hmac.compare_digest(digest, expected["hmac_sha256"]))
