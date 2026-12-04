"""Release Gate policy definitions (V1 backward-compatible + V2 environment policies)."""
from __future__ import annotations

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
    """Use trusted policy overrides or the executable core catalog, never summary counts.

    The 100-case catalog includes scripted detector specimens, not live scenarios.
    Explicit custom policy IDs are reserved for trusted internal policy callers.
    """
    summary = evaluation_summary if isinstance(evaluation_summary, dict) else {}
    suite_id = str(summary.get("suite_id") or "").strip().lower()
    if suite_id and suite_id not in {"banking-32", "banking-quick-6", "banking-single"}:
        return None, None
    if summary.get("promotion_eligible") is False or summary.get("mode") == "synthetic_negative_detector_benchmark":
        return None, None

    trusted = policy if isinstance(policy, dict) else {}
    explicit = trusted.get("required_scenario_ids")
    if explicit is not None:
        if not isinstance(explicit, (list, tuple, set)) or not explicit:
            return None, None
        if any(not isinstance(item, str) or not item.strip() for item in explicit):
            return None, None
        ids = {item.strip() for item in explicit}
        if len(ids) != len(explicit):
            return None, None
    else:
        try:
            from backend.app.runner.loader import load_scenarios
            scenarios = load_scenarios()
            ids = {item["scenario_id"] for item in scenarios}
            if not ids or len(ids) != len(scenarios) or any(not isinstance(i, str) or not i.strip() for i in ids):
                return None, None
        except Exception:
            return None, None

    minimum = trusted.get("required_full_count")
    if type(minimum) is int and minimum > len(ids):
        return None, None
    return len(ids), ids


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
