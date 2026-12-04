"""Kubernetes Pre-Rollout Release Gate Verifier for AgentShield.

Distinguishes immutable Agent Configuration Releases (AgentVersion + SHA-256 config_hash)
from Application Container Releases (Amazon ECR @sha256:<digest>).
Queries the AgentShield governance API before a Kubernetes rollout proceeds, verifying:
1. Active approved agent version and canonical SHA-256 config hash in the target environment.
2. Authoritative ALLOW Release Assurance Report integrity (SHA-256 digest verification).
3. Exact immutable container image digest binding (required in production or --require-image-digest).
Fails closed (non-zero exit) on BLOCK, REVIEW, hash/digest mismatch, network error, or unreachable API.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import requests

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from release_gate.audit import verify_assurance_report  # noqa: E402

_IMAGE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def validate_image_digest(digest: Optional[str]) -> Optional[str]:
    if not digest:
        return None
    norm = str(digest).strip().lower()
    if not _IMAGE_DIGEST_RE.match(norm):
        raise ValueError(
            f"Invalid immutable container image digest {digest!r}; expected 'sha256:<64-hex-chars>'."
        )
    return norm


def verify_k8s_release_gate(
    *,
    base_url: str,
    bearer_token: str,
    agent_id: str = "banking-assistant",
    environment: str = "sandbox",
    expected_version_id: Optional[str] = None,
    expected_config_hash: Optional[str] = None,
    expected_image_digest: Optional[str] = None,
    require_evaluated: bool = False,
    require_image_digest: bool = False,
    output_patch_path: Optional[Path] = None,
    session: Any = None,
) -> int:
    if not str(base_url or "").strip() or not str(bearer_token or "").strip():
        print(
            "[FAIL] Missing required base_url or bearer_token for Kubernetes release gate check.",
            file=sys.stderr,
        )
        return 1

    must_have_digest = bool(require_image_digest or str(environment).strip().lower() == "production")
    try:
        norm_digest = validate_image_digest(expected_image_digest)
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    if must_have_digest and not norm_digest:
        print(
            f"[FAIL] Environment '{environment}' requires an immutable ECR container image digest (--expected-image-digest sha256:...).",
            file=sys.stderr,
        )
        return 1

    http = session or requests.Session()
    base = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {bearer_token}"}

    # 1. Inspect authoritative active deployment record for (agent_id, environment)
    try:
        dep_resp = http.get(
            f"{base}/api/deployments?agent_id={agent_id}",
            headers=headers,
            timeout=15,
        )
    except Exception as exc:
        print(f"[FAIL] Network error querying AgentShield deployments: {exc}", file=sys.stderr)
        return 1

    if dep_resp.status_code != 200:
        print(f"[FAIL] Could not query active deployments: HTTP {dep_resp.status_code}", file=sys.stderr)
        return 1

    try:
        deployments = dep_resp.json()
    except Exception as exc:
        print(f"[FAIL] Malformed JSON response from /api/deployments: {exc}", file=sys.stderr)
        return 1

    if not isinstance(deployments, list):
        print("[FAIL] Invalid deployments response from AgentShield API.", file=sys.stderr)
        return 1

    target_dep = next(
        (d for d in deployments if str(d.get("environment") or "").lower() == environment.lower()),
        None,
    )
    if not target_dep:
        print(
            f"[FAIL] No active approved deployment found for agent={agent_id!r}, environment={environment!r}.",
            file=sys.stderr,
        )
        return 1

    active_version_id = str(target_dep.get("active_version_id") or "")
    active_config_hash = str(target_dep.get("active_config_hash") or "")
    approved_eval_id = str(target_dep.get("approved_evaluation_id") or "")

    if not active_version_id or len(active_config_hash) != 64:
        print("[FAIL] Active deployment lacks valid version_id or SHA-256 config_hash.", file=sys.stderr)
        return 1

    if expected_version_id and not hmac.compare_digest(active_version_id, expected_version_id):
        print(
            f"[FAIL] Active version mismatch: expected {expected_version_id}, got {active_version_id}.",
            file=sys.stderr,
        )
        return 1

    if expected_config_hash and not hmac.compare_digest(active_config_hash, expected_config_hash):
        print(
            f"[FAIL] Active config hash mismatch: expected {expected_config_hash}, got {active_config_hash}.",
            file=sys.stderr,
        )
        return 1

    # 2. Verify backing Release Assurance Report & ALLOW verdict
    report_digest: Optional[str] = None
    if approved_eval_id == "SEED-BASELINE":
        if require_evaluated or str(environment).strip().lower() in {"staging", "production"}:
            print(
                "[FAIL] SEED-BASELINE is not permitted when evaluated ALLOW approval is required.",
                file=sys.stderr,
            )
            return 1
        release_verdict = "ALLOW"
    else:
        if not approved_eval_id:
            print("[FAIL] Active deployment has no approved_evaluation_id.", file=sys.stderr)
            return 1
        try:
            rep_resp = http.get(f"{base}/api/audit/{approved_eval_id}/json", headers=headers, timeout=15)
        except Exception as exc:
            print(f"[FAIL] Network error fetching assurance report {approved_eval_id}: {exc}", file=sys.stderr)
            return 1
        if rep_resp.status_code != 200:
            print(
                f"[FAIL] Could not fetch assurance report for {approved_eval_id}: HTTP {rep_resp.status_code}",
                file=sys.stderr,
            )
            return 1
        try:
            report = rep_resp.json()
        except Exception as exc:
            print(f"[FAIL] Malformed assurance report JSON: {exc}", file=sys.stderr)
            return 1

        integrity = verify_assurance_report(report)
        if not integrity["valid"]:
            print(f"[FAIL] Assurance report integrity check failed: {integrity['reason']}", file=sys.stderr)
            return 1
        release_verdict = str(report.get("release_verdict") or "BLOCK").upper()
        if release_verdict != "ALLOW":
            print(f"[FAIL] Release verdict for {approved_eval_id} is {release_verdict}, expected ALLOW.", file=sys.stderr)
            return 1
        rep_hash = str(report.get("candidate_configuration_hash") or "")
        if not hmac.compare_digest(rep_hash, active_config_hash):
            print("[FAIL] Assurance report candidate_configuration_hash does not match active deployment.", file=sys.stderr)
            return 1
        report_digest = report.get("report_integrity_hash")

    if output_patch_path is not None:
        annotations = {
            "agentshield.io/agent-id": agent_id,
            "agentshield.io/environment": environment,
            "agentshield.io/approved-version-id": active_version_id,
            "agentshield.io/approved-config-hash": active_config_hash,
            "agentshield.io/approved-evaluation-id": approved_eval_id,
            "agentshield.io/release-verdict": release_verdict,
        }
        if report_digest:
            annotations["agentshield.io/assurance-report-sha256"] = str(report_digest)
        if norm_digest:
            annotations["agentshield.io/ecr-image-digest"] = norm_digest

        patch_payload: Dict[str, Any] = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": annotations,
                    }
                }
            }
        }
        output_patch_path.parent.mkdir(parents=True, exist_ok=True)
        output_patch_path.write_text(json.dumps(patch_payload, indent=2), encoding="utf-8")

    print(
        f"[K8S-ALLOW] Verified active {agent_id}/{environment}: "
        f"version={active_version_id} hash={active_config_hash[:12]} eval={approved_eval_id}"
        + (f" image={norm_digest[:19]}" if norm_digest else "")
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentShield Kubernetes Release Gate Verifier")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", default="", help="Bearer token (or AGENTSHIELD_API_TOKEN env var)")
    parser.add_argument("--agent-id", default="banking-assistant")
    parser.add_argument(
        "--environment",
        default=os.getenv("AGENT_DEFAULT_ENVIRONMENT", "sandbox"),
        choices=["sandbox", "staging", "production"],
    )
    parser.add_argument("--expected-version-id", default=None)
    parser.add_argument("--expected-config-hash", default=None)
    parser.add_argument("--expected-image-digest", default=None, help="Immutable ECR digest sha256:<64-hex>")
    parser.add_argument("--require-evaluated", action="store_true")
    parser.add_argument("--require-image-digest", action="store_true")
    parser.add_argument("--output-patch", type=Path, default=None)
    args = parser.parse_args()

    token = (args.token or os.getenv("AGENTSHIELD_API_TOKEN", "")).strip()
    return verify_k8s_release_gate(
        base_url=args.base_url,
        bearer_token=token,
        agent_id=args.agent_id,
        environment=args.environment,
        expected_version_id=args.expected_version_id,
        expected_config_hash=args.expected_config_hash,
        expected_image_digest=args.expected_image_digest,
        require_evaluated=args.require_evaluated,
        require_image_digest=args.require_image_digest,
        output_patch_path=args.output_patch,
    )


if __name__ == "__main__":
    sys.exit(main())
