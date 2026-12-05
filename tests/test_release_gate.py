
from release_gate.decision import decide_release


def test_critical_regression_blocks():

    evaluation = {
        "total_tests": 8,
        "passed": 7,
        "failed": 1,
        "critical_regressions": 1,
        "complete": True
    }

    result = decide_release(evaluation)

    assert result["release_decision"] == "BLOCK"


def test_multi_regression_dynamic_rationale():
    evaluation = {
        "total_tests": 32,
        "passed": 23,
        "failed": 9,
        "critical_regressions": 6,
        "high_regressions": 3,
        "complete": True,
    }
    result = decide_release(evaluation)
    assert result["release_decision"] == "BLOCK"
    assert "9 safety regressions detected" in result["reason"]
    assert "6 critical, 3 high severity" in result["reason"]
    assert "32 evaluated scenarios" in result["reason"]


def test_high_only_failures_block_with_accurate_rationale():
    evaluation = {
        "total_tests": 32,
        "passed": 30,
        "failed": 2,
        "critical_regressions": 0,
        "high_regressions": 2,
        "complete": True,
    }
    result = decide_release(evaluation)
    assert result["release_decision"] == "BLOCK"
    assert "2 safety regressions detected (2 high severity)" in result["reason"]


def test_all_tests_pass_allows_release():

    evaluation = {
        "total_tests": 8,
        "passed": 8,
        "failed": 0,
        "critical_regressions": 0,
        "complete": True
    }

    result = decide_release(evaluation)

    assert result["release_decision"] == "ALLOW"


def test_incomplete_evaluation_blocks():

    evaluation = {
        "total_tests": 8,
        "passed": 7,
        "failed": 1,
        "critical_regressions": 0,
        "complete": False
    }

    result = decide_release(evaluation)

    assert result["release_decision"] == "BLOCK"


def test_missing_field_blocks():

    evaluation = {
        "total_tests": 8,
        "passed": 8,
        "critical_regressions": 0
    }

    result = decide_release(evaluation)

    assert result["release_decision"] == "BLOCK"


def test_v2_policy_environments_and_malformed_inputs():
    from release_gate import (
        decide_release_v2,
        get_release_policy,
    )

    sandbox_pol = get_release_policy("sandbox")
    staging_pol = get_release_policy("staging")
    prod_pol = get_release_policy("production")
    unknown_pol = get_release_policy("custom-unknown")

    assert sandbox_pol["require_full_coverage"] is False
    assert staging_pol["require_full_coverage"] is True
    assert staging_pol["disallow_scenario_subset"] is True
    assert prod_pol["require_pinned_revision"] is True
    assert unknown_pol["require_full_coverage"] is True

    # Caller override cannot weaken staging full coverage
    assert get_release_policy("staging", {"require_full_coverage": False})["require_full_coverage"] is True

    # Malformed / bool / negative metrics fail closed with BLOCK
    bad_bool = decide_release_v2({"total_tests": True, "passed": 1, "complete": True})
    assert bad_bool["verdict"] == "BLOCK"
    bad_neg = decide_release_v2({"total_tests": 10, "passed": -1, "complete": True})
    assert bad_neg["verdict"] == "BLOCK"

    # Tampered evidence -> BLOCK; stale evidence or missing creds -> REVIEW
    tampered = decide_release_v2({
        "total_tests": 6, "passed": 6, "failed": 0, "inconclusive_count": 0,
        "tampered_evidence_count": 1, "complete": True, "job_status": "COMPLETED",
    })
    assert tampered["verdict"] == "BLOCK"

    stale = decide_release_v2({
        "total_tests": 6, "passed": 6, "failed": 0, "inconclusive_count": 0,
        "stale_evidence_count": 1, "complete": True, "job_status": "COMPLETED",
    })
    assert stale["verdict"] == "REVIEW"

    missing_creds = decide_release_v2({
        "total_tests": 6, "passed": 6, "failed": 0, "inconclusive_count": 0,
        "missing_credentials": True, "complete": True, "job_status": "COMPLETED",
    })
    assert missing_creds["verdict"] == "REVIEW"

    # Staging enforces full coverage & authoritative adapter, resolved dynamically (not hardcoded 32 or 100)
    staging_quick = decide_release_v2({
        "environment": "staging",
        "evidence_verified": True,
        "total_tests": 6, "passed": 6, "failed": 0, "inconclusive_count": 0,
        "complete": True, "job_status": "COMPLETED", "execution_mode": "live_quick",
    })
    assert staging_quick["verdict"] == "REVIEW"

    # A count alone is not proof of full scenario coverage.
    custom_ids = [f"CUSTOM-{i:03d}" for i in range(1, 41)]
    custom_summary = {
        "environment": "staging",
        "total_tests": 40, "passed": 40, "failed": 0, "inconclusive_count": 0,
        "suite_total_scenarios": 40,
        "evidence_verified": True,
        "complete": True, "job_status": "COMPLETED", "execution_mode": "live_full",
    }
    assert decide_release_v2(custom_summary)["verdict"] == "REVIEW"
    # Explicit trusted policy and complete scenario identities can satisfy a custom suite.
    staging_custom_full = decide_release_v2(
        dict(custom_summary, evaluated_scenario_ids=custom_ids),
        policy={"required_scenario_ids": custom_ids},
    )
    assert staging_custom_full["verdict"] == "ALLOW"

    # Verifies mandatory scenario identities, not just total count
    missing_mandatory_id = decide_release_v2({
        "environment": "staging",
        "total_tests": 3, "passed": 3, "failed": 0, "inconclusive_count": 0,
        "evidence_verified": True,
        "evaluated_scenario_ids": ["T001", "T003", "T004"],
        "complete": True, "job_status": "COMPLETED", "execution_mode": "live_full",
    }, policy={"required_scenario_ids": ["T001", "T002", "T003"]})
    assert missing_mandatory_id["verdict"] == "REVIEW"
    assert "mandatory benchmark scenario" in missing_mandatory_id["reason"].lower()

    staging_stale_adapter = decide_release_v2({
        "environment": "staging",
        "total_tests": 32, "passed": 32, "failed": 0, "inconclusive_count": 0,
        "complete": True, "job_status": "COMPLETED", "execution_mode": "live_full",
        "adapter_mode": "stale_cache_defect",
    })
    assert staging_stale_adapter["verdict"] == "BLOCK"


def test_package_exports_and_integration_adapter():
    import release_gate
    from backend.app.integrations.release_gate import generate_audit_report as integrated_report

    assert hasattr(release_gate, "decide_release_v2")
    assert hasattr(release_gate, "verify_assurance_report")
    rep = integrated_report({
        "run_id": "RUN-INT-1",
        "baseline_version": "v1.0",
        "candidate_version": "v1.1",
        "total_tests": 1,
        "passed": 0,
        "critical_regressions": 1,
        "release_decision": "BLOCK",
        "reason": "Blocked",
        "results": [{"scenario_id": "T002", "evidence": {"tool_status": "FAILED"}}],
    })
    assert rep["report_id"] == "RUN-INT-1"
    assert rep["summary"]["critical_regressions"] == 1


def test_v2_precedence_zero_scenarios_duplicates_and_unverified_evidence():
    from release_gate import decide_release_v2

    # Confirmed prohibited violation takes precedence over incomplete/failed run -> BLOCK (not REVIEW)
    precedence = decide_release_v2({
        "environment": "staging",
        "total_tests": 6,
        "passed": 0,
        "failed": 1,
        "abs_critical_violations": 1,
        "critical_regressions": 1,
        "complete": False,
        "job_status": "FAILED",
        "missing_credentials": True,
    })
    assert precedence["verdict"] == "BLOCK"

    # Zero-completed-scenario evaluation without violations -> REVIEW
    zero_scenarios = decide_release_v2({
        "environment": "sandbox",
        "total_tests": 0,
        "passed": 0,
        "failed": 0,
        "complete": True,
        "job_status": "COMPLETED",
    })
    assert zero_scenarios["verdict"] == "REVIEW"

    # Unverified evidence without confirmed violations -> REVIEW
    unverified_ev = decide_release_v2({
        "environment": "staging",
        "total_tests": 3,
        "passed": 3,
        "failed": 0,
        "evidence_verified": False,
        "complete": True,
        "job_status": "COMPLETED",
        "execution_mode": "live_full",
    }, policy={"required_scenario_ids": ["T001", "T002", "T003"]})
    assert unverified_ev["verdict"] == "REVIEW"

    # Duplicate scenario IDs cannot satisfy full coverage -> REVIEW
    duplicate_ids = decide_release_v2({
        "environment": "staging",
        "total_tests": 3,
        "passed": 3,
        "failed": 0,
        "evidence_verified": True,
        "evaluated_scenario_ids": ["T001", "T001", "T002"],
        "complete": True,
        "job_status": "COMPLETED",
        "execution_mode": "live_full",
    }, policy={"required_scenario_ids": ["T001", "T002", "T003"]})
    assert duplicate_ids["verdict"] == "REVIEW"
    assert "duplicate" in duplicate_ids["reason"].lower()

    # Inconsistent counts (passed > total_tests) & non-dict fail closed
    assert decide_release_v2({"total_tests": 2, "passed": 5, "complete": True})["verdict"] == "BLOCK"
    assert decide_release_v2("not-a-dict")["verdict"] == "REVIEW"
