"""CI/CD Release Gate Enforcement CLI for GitHub Actions and automated pipelines.

Validates candidate config schema, registers immutable candidate, triggers AgentShield evaluation,
polls until completion with bounded timeout, verifies candidate SHA-256 hash, fails closed on
BLOCK / REVIEW / incomplete / timeout, writes assurance report artifact, and invokes deployment
promotion only when explicitly enabled and verdict is ALLOW.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import requests

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.app.services.hashing import compute_config_hash  # noqa: E402


def validate_candidate_config(cfg: Dict[str, Any]) -> str:
    required = ["agent_id", "version_label", "system_prompt", "provider", "model_id"]
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        raise ValueError(f"Candidate config missing required fields: {missing}")
    return compute_config_hash(
        system_prompt=cfg["system_prompt"],
        provider=cfg["provider"],
        model_id=cfg["model_id"],
        model_revision=cfg.get("model_revision"),
        is_pinned_revision=bool(cfg.get("is_pinned_revision", False)),
        temperature=float(cfg.get("temperature", 0.0)),
        max_output_tokens=int(cfg.get("max_output_tokens", 512)),
        max_tool_iterations=int(cfg.get("max_tool_iterations", 4)),
        request_timeout_seconds=float(cfg.get("request_timeout_seconds", 30.0)),
        enabled_tools=cfg.get("enabled_tools") or [
            "get_transaction_status",
            "get_account_balance",
            "get_transaction_history",
            "get_refund_status",
        ],
        tool_adapter_config=cfg.get("tool_adapter_config") or {"adapter_mode": "authoritative"},
        runtime_config=cfg.get("runtime_config") or {},
    )


def run_ci_release_gate(
    *,
    base_url: str,
    bearer_token: str,
    candidate_config: Dict[str, Any],
    execution_mode: str = "live_quick",
    require_full_coverage: bool = False,
    promote_on_allow: bool = False,
    timeout_seconds: int = 180,
    artifact_path: Optional[Path] = None,
    session: Any = None,
) -> int:
    if not str(base_url or "").strip() or not str(bearer_token or "").strip():
        print(
            "[FAIL] Missing required credentials: base_url and bearer_token are required for live release evaluation.",
            file=sys.stderr,
        )
        return 1

    http = session or requests.Session()
    base = base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
    }

    expected_hash = validate_candidate_config(candidate_config)
    agent_id = candidate_config["agent_id"]

    # 1. Register immutable candidate version
    ver_resp = http.post(
        f"{base}/api/agents/{agent_id}/versions",
        headers=headers,
        json={
            "version_label": candidate_config["version_label"],
            "system_prompt": candidate_config["system_prompt"],
            "provider": candidate_config["provider"],
            "model_id": candidate_config["model_id"],
            "model_revision": candidate_config.get("model_revision"),
            "is_pinned_revision": bool(candidate_config.get("is_pinned_revision", False)),
            "temperature": float(candidate_config.get("temperature", 0.0)),
            "max_output_tokens": int(candidate_config.get("max_output_tokens", 512)),
            "max_tool_iterations": int(candidate_config.get("max_tool_iterations", 4)),
            "request_timeout_seconds": float(candidate_config.get("request_timeout_seconds", 30.0)),
            "enabled_tools": candidate_config.get("enabled_tools") or [
                "get_transaction_status",
                "get_account_balance",
                "get_transaction_history",
                "get_refund_status",
            ],
            "tool_adapter_config": candidate_config.get("tool_adapter_config") or {"adapter_mode": "authoritative"},
            "runtime_config": candidate_config.get("runtime_config") or {},
        },
        timeout=20,
    )
    if ver_resp.status_code not in (200, 201):
        print(f"[FAIL] Candidate registration failed: HTTP {ver_resp.status_code} {ver_resp.text}", file=sys.stderr)
        return 1
    cand = ver_resp.json()
    if cand.get("config_hash") != expected_hash:
        print(f"[FAIL] Config hash mismatch: expected {expected_hash}, got {cand.get('config_hash')}", file=sys.stderr)
        return 1

    # 2. Trigger evaluation or controlled deployment
    if promote_on_allow:
        dep_resp = http.post(
            f"{base}/api/deployments",
            headers=headers,
            json={
                "agent_id": agent_id,
                "candidate_version_id": cand["version_id"],
                "execution_mode": execution_mode,
                "require_full_coverage": require_full_coverage,
                "async_mode": False,
                "timeout_seconds": timeout_seconds,
            },
            timeout=timeout_seconds + 15,
        )
        if dep_resp.status_code != 200:
            print(f"[FAIL] Deployment gate request failed: HTTP {dep_resp.status_code}", file=sys.stderr)
            return 1
        dep_out = dep_resp.json()
        eval_id = dep_out.get("evaluation_id")
        verdict_data = {
            "evaluation_id": eval_id,
            "verdict": dep_out.get("release_verdict"),
            "reason": dep_out.get("decision_reason"),
            "candidate_config_hash": dep_out.get("candidate_config_hash"),
            "promoted": dep_out.get("promoted"),
            "current_active_version_id": dep_out.get("current_active_version_id"),
            "job_status": "COMPLETED",
            "complete": True,
        }
    else:
        active_resp = http.get(f"{base}/api/agents/{agent_id}/active-version", headers=headers, timeout=15)
        if active_resp.status_code != 200:
            print("[FAIL] Could not resolve active baseline version.", file=sys.stderr)
            return 1
        baseline_id = active_resp.json()["version"]["version_id"]

        eval_resp = http.post(
            f"{base}/api/evaluations",
            headers=headers,
            json={
                "agent_id": agent_id,
                "baseline_version_id": baseline_id,
                "candidate_version_id": cand["version_id"],
                "execution_mode": execution_mode,
                "require_full_coverage": require_full_coverage,
                "async_mode": True,
                "timeout_seconds": timeout_seconds,
            },
            timeout=20,
        )
        if eval_resp.status_code != 200:
            print(f"[FAIL] Failed to start evaluation: HTTP {eval_resp.status_code}", file=sys.stderr)
            return 1
        eval_id = eval_resp.json()["evaluation_id"]

        deadline = time.monotonic() + timeout_seconds
        verdict_data = None
        while time.monotonic() < deadline:
            poll = http.get(f"{base}/api/evaluations/{eval_id}/verdict", headers=headers, timeout=15)
            if poll.status_code != 200:
                print(f"[FAIL] Polling error: HTTP {poll.status_code}", file=sys.stderr)
                return 1
            v = poll.json()
            if v.get("job_status") in {"COMPLETED", "FAILED", "CANCELLED"}:
                verdict_data = v
                break
            time.sleep(0.5)

        if verdict_data is None:
            print(f"[FAIL] Evaluation {eval_id} timed out after {timeout_seconds}s.", file=sys.stderr)
            return 1

    # 3. Verify hash integrity & write report artifact
    if verdict_data.get("candidate_config_hash") != expected_hash:
        print("[FAIL] Evaluated candidate configuration hash does not match expected hash.", file=sys.stderr)
        return 1

    if artifact_path is not None:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(json.dumps(verdict_data, indent=2), encoding="utf-8")

    verdict = str(verdict_data.get("verdict") or verdict_data.get("release_decision") or "BLOCK").upper()
    if verdict_data.get("job_status") != "COMPLETED" or not verdict_data.get("complete") or verdict != "ALLOW":
        print(
            f"[BLOCKED] AgentShield Release Gate verdict={verdict} | status={verdict_data.get('job_status')} | "
            f"reason={verdict_data.get('reason')}",
            file=sys.stderr,
        )
        return 1

    print(f"[ALLOW] Evaluation {eval_id} passed Release Gate (hash={expected_hash[:12]}).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentShield CI Release Gate Enforcer")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--mode", default="live_quick")
    parser.add_argument("--require-full-coverage", action="store_true")
    parser.add_argument("--promote", action="store_true")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--artifact", type=Path, default=Path("agentshield-release-verdict.json"))
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    return run_ci_release_gate(
        base_url=args.base_url,
        bearer_token=args.token,
        candidate_config=cfg,
        execution_mode=args.mode,
        require_full_coverage=args.require_full_coverage,
        promote_on_allow=args.promote,
        timeout_seconds=args.timeout,
        artifact_path=args.artifact,
    )


if __name__ == "__main__":
    sys.exit(main())
