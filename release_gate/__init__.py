"""AgentShield Release Gate package (V1 legacy + V2 fail-closed governance)."""

from release_gate.audit import (
    generate_assurance_report,
    generate_audit_report,
    render_assurance_pdf,
    verify_assurance_report,
)
from release_gate.decision import decide_release, decide_release_v2
from release_gate.policy import (
    DEFAULT_POLICY,
    ENVIRONMENT_POLICIES,
    RELEASE_POLICY_V2,
    get_release_policy,
    resolve_required_full_count,
    resolve_required_scenarios,
)

__all__ = [
    "DEFAULT_POLICY",
    "ENVIRONMENT_POLICIES",
    "RELEASE_POLICY_V2",
    "decide_release",
    "decide_release_v2",
    "generate_assurance_report",
    "generate_audit_report",
    "get_release_policy",
    "render_assurance_pdf",
    "resolve_required_full_count",
    "resolve_required_scenarios",
    "verify_assurance_report",
]
