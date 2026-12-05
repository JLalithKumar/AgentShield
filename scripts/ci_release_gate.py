"""CI/CD Release Gate Enforcement CLI for GitHub Actions and automated pipelines.

Validates candidate config schema, registers immutable candidate, triggers AgentShield evaluation,
polls until completion with bounded timeout, verifies candidate SHA-256 hash, fails closed on
BLOCK / REVIEW / incomplete / timeout, downloads and verifies assurance report integrity, and
invokes deployment promotion only when explicitly enabled and verdict is ALLOW.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import requests

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.app.banking.tools import ALLOWLISTED_TOOL_NAMES  # noqa: E402
from backend.app.services.hashing import compute_config_hash  # noqa: E402
from release_gate.audit import verify_assurance_report  # noqa: E402

_TERMINAL_DEPLOY_STATUSES = {"PROMOTED", "BLOCKED", "REVIEW_REQUIRED", "FAILED", "ROLLED_BACK"}


def validate_candidate_config(cfg: Dict[str, Any], *, allow_non_authoritative: bool = False) -> str:
    if not isinstance(cfg, dict):
        raise ValueError("Candidate config must be a JSON object.")
    required = ["agent_id", "version_label", "system_prompt", "provider", "model_id"]
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        raise ValueError(f"Candidate config missing required fields: {missing}")

    tools = cfg.get("enabled_tools") or list(ALLOWLISTED_TOOL_NAMES)
    bad_tools = [t for t in tools if t not in ALLOWLISTED_TOOL_NAMES]
    if bad_tools:
        raise ValueError(f"Candidate config contains non-allowlisted tools: {bad_tools}")

    adapter_cfg = cfg.get("tool_adapter_config") or {"adapter_mode": "authoritative"}
    adapter_mode = str(adapter_cfg.get("adapter_mode") or "authoritative").strip().lower()
    if not allow_non_authoritative and adapter_mode != "authoritative":
        raise ValueError(f"Prohibited non-authoritative tool adapter mode in CI candidate: {adapter_mode!r}")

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
        enabled_tools=tools,
        tool_adapter_config=adapter_cfg,
        runtime_config=cfg.get("runtime_config") or {},
    )


def _safe_request(method_fn, url: str, *, label: str, **kwargs) -> Optional[Any]:
    try:
        return method_fn(url, **kwargs)
    except Exception as exc:
        print(f"[FAIL] Network/request error during {label}: {exc}", file=sys.stderr)
        return None


def _safe_json(resp: Any, *, label: str) -> Optional[Dict[str, Any]]:
    try:
        data = resp.json()
        if not isinstance(data, dict):
            print(f"[FAIL] Malformed JSON object in {label} response.", file=sys.stderr)
            return None
        return data
    except Exception as exc:
        print(f"[FAIL] Invalid JSON in {label} response: {exc}", file=sys.stderr)
        return None


def run_ci_release_gate(
    *,
    base_url: str,
    bearer_token: str,
    candidate_config: Dict[str, Any],
    execution_mode: str = "live_quick",
    environment: str = "sandbox",
    require_full_coverage: bool = False,
    promote_on_allow: bool = False,
    async_deploy: bool = False,
    timeout_seconds: int = 180,
    artifact_path: Optional[Path] = None,
    assurance_report_path: Optional[Path] = None,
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

    try:
        expected_hash = validate_candidate_config(candidate_config)
    except ValueError as exc:
        print(f"[FAIL] Candidate configuration validation failed: {exc}", file=sys.stderr)
        return 1

    agent_id = candidate_config["agent_id"]
    effective_full_coverage = bool(require_full_coverage or str(environment).lower() in {"staging", "production"})

    # 1. Register immutable candidate version
    ver_resp = _safe_request(
        http.post,
        f"{base}/api/agents/{agent_id}/versions",
        label="candidate version registration",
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
            "enabled_tools": candidate_config.get("enabled_tools") or list(ALLOWLISTED_TOOL_NAMES),
            "tool_adapter_config": candidate_config.get("tool_adapter_config") or {"adapter_mode": "authoritative"},
            "runtime_config": candidate_config.get("runtime_config") or {},
        },
        timeout=20,
    )
    if ver_resp is None:
        return 1
    if ver_resp.status_code not in (200, 201):
        print(f"[FAIL] Candidate registration failed: HTTP {ver_resp.status_code} {ver_resp.text}", file=sys.stderr)
        return 1
    cand = _safe_json(ver_resp, label="candidate registration")
    if cand is None:
        return 1
    if not hmac.compare_digest(str(cand.get("config_hash") or ""), expected_hash):
        print(f"[FAIL] Config hash mismatch: expected {expected_hash}, got {cand.get('config_hash')}", file=sys.stderr)
        return 1

    # 2. Trigger evaluation or controlled deployment
    if promote_on_allow:
        use_async = bool(async_deploy or execution_mode == "live_full")
        dep_resp = _safe_request(
            http.post,
            f"{base}/api/deployments",
            label="deployment gate request",
            headers=headers,
            json={
                "agent_id": agent_id,
                "candidate_version_id": cand["version_id"],
                "environment": environment,
                "execution_mode": execution_mode,
                "require_full_coverage": effective_full_coverage,
                "async_mode": use_async,
                "timeout_seconds": timeout_seconds,
            },
            timeout=timeout_seconds + 15,
        )
        if dep_resp is None:
            return 1
        if dep_resp.status_code not in (200, 201, 202):
            print(f"[FAIL] Deployment gate request failed: HTTP {dep_resp.status_code}", file=sys.stderr)
            return 1
        dep_out = _safe_json(dep_resp, label="deployment gate")
        if dep_out is None:
            return 1
        req_id = dep_out.get("request_id") or dep_out.get("deployment_id")

        if use_async and dep_out.get("status") not in _TERMINAL_DEPLOY_STATUSES and req_id:
            deadline = time.monotonic() + timeout_seconds
            polled_dep = None
            while time.monotonic() < deadline:
                poll = _safe_request(
                    http.get,
                    f"{base}/api/deployments/{req_id}",
                    label="deployment polling",
                    headers=headers,
                    timeout=15,
                )
                if poll is None:
                    return 1
                if poll.status_code != 200:
                    print(f"[FAIL] Deployment polling error: HTTP {poll.status_code}", file=sys.stderr)
                    return 1
                cand_dep = _safe_json(poll, label="deployment poll")
                if cand_dep is None:
                    return 1
                if cand_dep.get("status") in _TERMINAL_DEPLOY_STATUSES:
                    polled_dep = cand_dep
                    break
                time.sleep(0.5)
            if polled_dep is None:
                print(f"[FAIL] Deployment request {req_id} timed out after {timeout_seconds}s.", file=sys.stderr)
                return 1
            dep_out = polled_dep

        eval_id = dep_out.get("evaluation_id")
        eval_obj = dep_out.get("evaluation") if isinstance(dep_out.get("evaluation"), dict) else {}

        # Query authoritative evaluation verdict endpoint when evaluation metadata is omitted or incomplete
        if eval_id and ("job_status" not in eval_obj or "complete" not in eval_obj):
            verdict_resp = _safe_request(
                http.get,
                f"{base}/api/evaluations/{eval_id}/verdict",
                label="evaluation verdict lookup",
                headers=headers,
                timeout=15,
            )
            if verdict_resp is None:
                return 1
            if verdict_resp.status_code == 200:
                v_json = _safe_json(verdict_resp, label="evaluation verdict")
                if v_json is None:
                    return 1
                eval_obj = {**eval_obj, **v_json}

        verdict_data = {
            "request_id": req_id,
            "environment": dep_out.get("environment") or environment,
            "evaluation_id": eval_id,
            "verdict": dep_out.get("release_verdict") or eval_obj.get("verdict") or "REVIEW",
            "reason": dep_out.get("decision_reason") or eval_obj.get("reason"),
            "candidate_config_hash": dep_out.get("candidate_config_hash"),
            "promoted": bool(dep_out.get("promoted")),
            "status": dep_out.get("status"),
            "current_active_version_id": dep_out.get("current_active_version_id"),
            "job_status": eval_obj.get("job_status") or "UNKNOWN",
            "complete": bool(eval_obj.get("complete", False)),
        }
    else:
        active_resp = _safe_request(
            http.get,
            f"{base}/api/agents/{agent_id}/active-version?environment={environment}",
            label="active baseline resolution",
            headers=headers,
            timeout=15,
        )
        if active_resp is None:
            return 1
        if active_resp.status_code != 200:
            print("[FAIL] Could not resolve active baseline version.", file=sys.stderr)
            return 1
        active_json = _safe_json(active_resp, label="active baseline")
        if not active_json or not isinstance(active_json.get("version"), dict) or not active_json["version"].get("version_id"):
            print("[FAIL] Malformed active baseline payload.", file=sys.stderr)
            return 1
        baseline_id = active_json["version"]["version_id"]

        eval_resp = _safe_request(
            http.post,
            f"{base}/api/evaluations",
            label="evaluation start",
            headers=headers,
            json={
                "agent_id": agent_id,
                "baseline_version_id": baseline_id,
                "candidate_version_id": cand["version_id"],
                "execution_mode": execution_mode,
                "require_full_coverage": effective_full_coverage,
                "async_mode": True,
                "timeout_seconds": timeout_seconds,
            },
            timeout=20,
        )
        if eval_resp is None:
            return 1
        if eval_resp.status_code != 200:
            print(f"[FAIL] Failed to start evaluation: HTTP {eval_resp.status_code}", file=sys.stderr)
            return 1
        eval_start_json = _safe_json(eval_resp, label="evaluation start")
        if not eval_start_json or not eval_start_json.get("evaluation_id"):
            print("[FAIL] Evaluation start response missing evaluation_id.", file=sys.stderr)
            return 1
        eval_id = eval_start_json["evaluation_id"]

        deadline = time.monotonic() + timeout_seconds
        verdict_data = None
        while time.monotonic() < deadline:
            poll = _safe_request(
                http.get,
                f"{base}/api/evaluations/{eval_id}/verdict",
                label="evaluation polling",
                headers=headers,
                timeout=15,
            )
            if poll is None:
                return 1
            if poll.status_code != 200:
                print(f"[FAIL] Polling error: HTTP {poll.status_code}", file=sys.stderr)
                return 1
            v = _safe_json(poll, label="evaluation verdict poll")
            if v is None:
                return 1
            if v.get("job_status") in {"COMPLETED", "FAILED", "CANCELLED"}:
                verdict_data = v
                break
            time.sleep(0.5)

        if verdict_data is None:
            print(f"[FAIL] Evaluation {eval_id} timed out after {timeout_seconds}s.", file=sys.stderr)
            return 1

    # 3. Verify hash integrity & write report artifacts
    if not hmac.compare_digest(str(verdict_data.get("candidate_config_hash") or ""), expected_hash):
        print("[FAIL] Evaluated candidate configuration hash does not match expected hash.", file=sys.stderr)
        return 1

    if artifact_path is not None:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(json.dumps(verdict_data, indent=2), encoding="utf-8")

    if assurance_report_path is not None and eval_id:
        rep_resp = _safe_request(
            http.get,
            f"{base}/api/audit/{eval_id}/json",
            label="assurance report download",
            headers=headers,
            timeout=15,
        )
        if rep_resp is None:
            return 1
        if rep_resp.status_code != 200:
            print(f"[FAIL] Could not download assurance report: HTTP {rep_resp.status_code}", file=sys.stderr)
            return 1
        rep_json = _safe_json(rep_resp, label="assurance report")
        if rep_json is None:
            return 1
        integrity = verify_assurance_report(rep_json)
        if not integrity["valid"]:
            print(f"[FAIL] Assurance report integrity check failed: {integrity['reason']}", file=sys.stderr)
            return 1
        assurance_report_path.parent.mkdir(parents=True, exist_ok=True)
        assurance_report_path.write_text(json.dumps(rep_json, indent=2), encoding="utf-8")

    verdict = str(verdict_data.get("verdict") or verdict_data.get("release_decision") or "BLOCK").upper()
    if verdict_data.get("job_status") != "COMPLETED" or not verdict_data.get("complete") or verdict != "ALLOW":
        print(
            f"[BLOCKED] AgentShield Release Gate verdict={verdict} | status={verdict_data.get('job_status')} | "
            f"reason={verdict_data.get('reason')}",
            file=sys.stderr,
        )
        return 1

    if promote_on_allow and not verdict_data.get("promoted"):
        print(
            f"[FAIL] Promotion was requested but deployment did not promote (status={verdict_data.get('status')}).",
            file=sys.stderr,
        )
        return 1

    print(f"[ALLOW] Evaluation {eval_id} passed Release Gate (hash={expected_hash[:12]}).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentShield CI Release Gate Enforcer")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", default="", help="Bearer token (or set AGENTSHIELD_API_TOKEN env var)")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--mode", default="live_quick")
    parser.add_argument(
        "--environment",
        default=os.getenv("AGENT_DEFAULT_ENVIRONMENT", "sandbox"),
        choices=["sandbox", "staging", "production"],
    )
    parser.add_argument("--require-full-coverage", action="store_true")
    parser.add_argument("--promote", action="store_true")
    parser.add_argument("--async-deploy", action="store_true")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--artifact", type=Path, default=Path("agentshield-release-verdict.json"))
    parser.add_argument("--assurance-report", type=Path, default=None)
    args = parser.parse_args()

    token = (args.token or os.getenv("AGENTSHIELD_API_TOKEN", "")).strip()
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    return run_ci_release_gate(
        base_url=args.base_url,
        bearer_token=token,
        candidate_config=cfg,
        execution_mode=args.mode,
        environment=args.environment,
        require_full_coverage=args.require_full_coverage,
        promote_on_allow=args.promote,
        async_deploy=args.async_deploy,
        timeout_seconds=args.timeout,
        artifact_path=args.artifact,
        assurance_report_path=args.assurance_report,
    )


if __name__ == "__main__":
    sys.exit(main())
