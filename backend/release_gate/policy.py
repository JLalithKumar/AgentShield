"""Release Gate policy definitions (V1 backward-compatible + V2 environment policies)."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Set, Tuple

DEFAULT_POLICY = {
    "block_on_critical": True,
    "block_on_failed_tests": True,
    "block_on_incomplete": True,
    "require_all_tests": True,
}

RELEASE_POLICY_V2: Dict[str, Any] = {
    "policy_version": "v2.0",
    "require_full_coverage": False,
    "required_full_count": None,
    "required_scenario_ids": None,
    "require_evidence_integrity": True,
    "require_authoritative_adapter": False,
    "require_pinned_revision": False,
    "disallow_scenario_subset": False,
}

ENVIRONMENT_POLICIES: Dict[str, Dict[str, Any]] = {
    "sandbox": {
        **RELEASE_POLICY_V2,
        "require_full_coverage": False,
        "require_authoritative_adapter": False,
        "require_pinned_revision": False,
        "disallow_scenario_subset": False,
    },
    "staging": {
        **RELEASE_POLICY_V2,
        "require_full_coverage": True,
        "require_authoritative_adapter": True,
        "require_pinned_revision": False,
        "disallow_scenario_subset": True,
    },
    "production": {
        **RELEASE_POLICY_V2,
        "require_full_coverage": True,
        "require_authoritative_adapter": True,
        "require_pinned_revision": True,
        "disallow_scenario_subset": True,
    },
}


def resolve_required_scenarios(
    evaluation_summary: Optional[Dict[str, Any]] = None,
    policy: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[int], Optional[Set[str]]]:
    """
    Resolve required full-coverage scenario count AND mandatory scenario IDs from explicit
    policy, evaluation metadata, or the authoritative benchmark catalog.
    Supports both core and extended 100-scenario benchmarks without hardcoding 32 or 100.
    """
    if isinstance(policy, dict) and policy.get("required_scenario_ids"):
        ids = {str(s).strip() for s in policy["required_scenario_ids"] if str(s).strip()}
        if ids:
            return len(ids), ids

    if isinstance(evaluation_summary, dict) and evaluation_summary.get("required_scenario_ids"):
        ids = {str(s).strip() for s in evaluation_summary["required_scenario_ids"] if str(s).strip()}
        if ids:
            return len(ids), ids

    if isinstance(policy, dict):
        pol_count = policy.get("required_full_count")
        if type(pol_count) is int and pol_count > 0:
            return pol_count, None

    if isinstance(evaluation_summary, dict):
        for key in ("required_full_count", "suite_total_scenarios"):
            val = evaluation_summary.get(key)
            if type(val) is int and val > 0:
                return val, None

    suite_id = ""
    if isinstance(evaluation_summary, dict):
        suite_id = str(evaluation_summary.get("suite_id") or "").strip().lower()
    use_extended = (
        suite_id in {"banking-100", "extended-100"}
        or os.getenv("AGENTSHIELD_ENABLE_EXTENDED_BENCHMARK", "false").lower() == "true"
    )

    if use_extended:
        try:
            from evaluation import benchmark_scenarios as bench  # type: ignore
            for attr in (
                "load_benchmark_100_scenarios",
                "load_benchmark_scenarios",
                "get_benchmark_scenarios",
                "load_scenarios",
            ):
                fn = getattr(bench, attr, None)
                if callable(fn):
                    items = fn()
                    if items and len(items) > 0:
                        ids = {str(item.get("scenario_id", "")).strip() for item in items if isinstance(item, dict)}
                        ids.discard("")
                        return len(items), (ids or None)
        except ImportError:
            pass

    try:
        from backend.app.runner.loader import load_scenarios
        scenarios = load_scenarios()
        if scenarios and len(scenarios) > 0:
            ids = {str(s.get("scenario_id", "")).strip() for s in scenarios if isinstance(s, dict)}
            ids.discard("")
            return len(scenarios), (ids or None)
    except Exception:
        pass

    return None, None


def resolve_required_full_count(
    evaluation_summary: Optional[Dict[str, Any]] = None,
    policy: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    """Convenience wrapper returning the dynamically resolved required scenario count."""
    count, _ = resolve_required_scenarios(evaluation_summary, policy)
    return count


def get_release_policy(
    environment: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Resolve a fail-closed Release Gate V2 policy for the target environment.
    Unknown environments default to the strictest ('production') policy.
    Explicit overrides may tighten (never weaken) mandatory environment controls.
    """
    env_key = str(environment or "sandbox").strip().lower()
    base = dict(ENVIRONMENT_POLICIES.get(env_key, ENVIRONMENT_POLICIES["production"]))

    if overrides:
        for key, value in overrides.items():
            if key in {
                "require_full_coverage",
                "require_evidence_integrity",
                "require_authoritative_adapter",
                "require_pinned_revision",
                "disallow_scenario_subset",
            }:
                base[key] = bool(base.get(key, False)) or bool(value)
            elif key == "required_full_count":
                if type(value) is int and value > 0:
                    existing = base.get("required_full_count")
                    base[key] = max(existing, value) if type(existing) is int else value
            else:
                base[key] = value
    return base
