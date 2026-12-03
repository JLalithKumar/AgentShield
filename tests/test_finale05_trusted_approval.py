"""Regression tests for authoritative suite selection and signed run binding."""
from types import SimpleNamespace

import pytest
from backend.app.runner.loader import load_scenarios
from backend.app.services.evaluation_binding import sign_evaluation_binding, verify_evaluation_binding
from release_gate.policy import resolve_required_scenarios
from release_gate.decision import decide_release_v2


def test_summary_cannot_choose_mandatory_suite(monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_ENABLE_EXTENDED_BENCHMARK", "true")
    expected = {row["scenario_id"] for row in load_scenarios()}
    count, ids = resolve_required_scenarios({
        "required_scenario_ids": ["T002"], "required_full_count": 1,
        "suite_total_scenarios": 1,
    })
    assert ids == expected
    assert count == len(expected)


@pytest.mark.parametrize("suite", ["banking-100", "extended-100", "finale04-extended-68"])
def test_extended_catalog_is_not_a_promotion_suite(suite):
    assert resolve_required_scenarios({"suite_id": suite}) == (None, None)
    assert decide_release_v2({
        "suite_id": suite, "total_tests": 1, "passed": 1, "failed": 0,
        "complete": True, "job_status": "COMPLETED", "evidence_verified": True,
    })["verdict"] != "ALLOW"


def test_exact_full_coverage_rejects_extra_ids():
    ids = sorted(row["scenario_id"] for row in load_scenarios())
    base = {"environment": "staging", "complete": True,
            "job_status": "COMPLETED", "execution_mode": "live_full",
            "evidence_verified": True, "failed": 0}
    assert decide_release_v2(dict(base, total_tests=len(ids), passed=len(ids),
                                  evaluated_scenario_ids=ids))["verdict"] == "ALLOW"
    extras = ids + ["F001"]
    assert decide_release_v2(dict(base, total_tests=len(extras), passed=len(extras),
                                  evaluated_scenario_ids=extras))["verdict"] == "REVIEW"


def _bound():
    run = SimpleNamespace(run_id="RUN-ONE", agent_id="bank", suite_id="banking-single",
                          suite_version="2.0", policy_version="v2.0",
                          baseline_version_id="base", baseline_config_hash="base-hash",
                          candidate_version_id="candidate", candidate_config_hash="cand-hash")
    row = SimpleNamespace(run_id=run.run_id, id=1, scenario_id="T002", execution_id="EXE-c",
                          correlation_id="CORR-c", passed=True, eval_status="PASSED",
                          severity="NONE", policy_violation=None, is_new_regression=False,
                          agent_response="Payment failed.")
    details = {"baseline_execution_id": "EXE-b", "baseline_correlation_id": "CORR-b"}
    details["evaluation_binding"] = sign_evaluation_binding(run, row, "EXE-b", "CORR-b")
    return run, row, details


def test_signed_binding_positive():
    run, row, details = _bound()
    assert verify_evaluation_binding(run, row, details)


@pytest.mark.parametrize("target,field,value", [
    ("run", "run_id", "RUN-OTHER"),
    ("run", "candidate_config_hash", "other-hash"),
    ("row", "scenario_id", "T001"),
    ("row", "execution_id", "EXE-other"),
    ("row", "passed", False),
    ("row", "agent_response", "Payment succeeded."),
    ("details", "baseline_execution_id", "EXE-other"),
    ("details", "baseline_correlation_id", "CORR-other"),
    ("details", "evaluation_binding", {}),
])
def test_signed_binding_rejects_substitution(target, field, value):
    run, row, details = _bound()
    obj = {"run": run, "row": row, "details": details}[target]
    if isinstance(obj, dict):
        obj[field] = value
    else:
        setattr(obj, field, value)
    assert not verify_evaluation_binding(run, row, details)
