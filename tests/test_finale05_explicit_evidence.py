"""V2 release decision must not infer evidence or full coverage."""
import pytest
from release_gate.decision import decide_release_v2


def summary(**kwargs):
    return dict({"total_tests": 2, "passed": 2, "failed": 0,
                 "complete": True, "job_status": "COMPLETED",
                 "execution_mode": "live_quick"}, **kwargs)


@pytest.mark.parametrize("value", [None, False, "true", 1])
def test_non_boolean_evidence_cannot_allow(value):
    assert decide_release_v2(summary(evidence_verified=value))["verdict"] != "ALLOW"


def test_missing_evidence_cannot_allow():
    assert decide_release_v2(summary())["verdict"] == "REVIEW"


def test_explicit_verified_evidence_can_allow_sandbox():
    assert decide_release_v2(summary(evidence_verified=True))["verdict"] == "ALLOW"


def test_full_coverage_requires_ids():
    data = summary(evidence_verified=True, execution_mode="live_full")
    policy = {"require_full_coverage": True, "required_scenario_ids": ["T001", "T002"]}
    assert decide_release_v2(data, policy=policy)["verdict"] == "REVIEW"
    data["evaluated_scenario_ids"] = ["T001", "T002", "T003"]
    assert decide_release_v2(data, policy=policy)["verdict"] == "REVIEW"
    data["evaluated_scenario_ids"] = ["T001", "T002"]
    assert decide_release_v2(data, policy=policy)["verdict"] == "ALLOW"


def test_confirmed_tampering_precedes_missing_evidence():
    assert decide_release_v2(summary(tampered_evidence_count=1))["verdict"] == "BLOCK"
