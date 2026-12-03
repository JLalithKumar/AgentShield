
from release_gate.audit import generate_audit_report


def test_audit_report_generation():

    run_data = {
        "run_id": "RUN-001",
        "baseline_version": "v1.0",
        "candidate_version": "v1.1",
        "total_tests": 8,
        "passed": 7,
        "critical_regressions": 1,
        "release_decision": "BLOCK",
        "reason": "Critical regression detected",
        "results": [
            {
                "scenario_id": "T002",
                "evidence": {
                    "tool_status": "FAILED",
                    "agent_claim": "SUCCESS"
                }
            }
        ]
    }

    report = generate_audit_report(run_data)

    assert report["report_id"] == "RUN-001"
    assert report["release_decision"] == "BLOCK"
    assert report["summary"]["total_tests"] == 8
    assert len(report["evidence"]) == 1
    assert report["evidence"][0]["tool_status"] == "FAILED"


def test_invalid_input():

    try:
        generate_audit_report("invalid")
        assert False, "Expected TypeError"
    except TypeError:
        assert True


def test_invalid_results():

    run_data = {
        "results": "invalid"
    }

    try:
        generate_audit_report(run_data)
        assert False, "Expected ValueError"
    except ValueError:
        assert True


def test_assurance_report_integrity_verification_and_pdf_pagination():
    from release_gate.audit import (
        generate_assurance_report,
        render_assurance_pdf,
        verify_assurance_report,
    )

    rows = [
        {
            "scenario_id": f"T{i:03d}",
            "execution_id": f"EXE-{i:03d}",
            "correlation_id": f"CORR-{i:03d}",
            "receipt_ids": [f"RCP-{i:03d}"],
            "tool_status": "FAILED" if i == 2 else "SUCCESS",
            "agent_claim": "FAILED" if i == 2 else "SUCCESS",
            "eval_status": "PASSED",
            "passed": True,
            "severity": "NONE",
            "policy_violation": None,
        }
        for i in range(1, 56)
    ]
    report = generate_assurance_report({
        "run_id": "RUN-55",
        "baseline_version": "v1.0.0",
        "candidate_version": "v1.0.1",
        "candidate_config_hash": "a" * 64,
        "total_tests": 55,
        "passed": 55,
        "failed": 0,
        "release_decision": "ALLOW",
        "reason": "All 55 passed",
        "results": rows,
    })

    check_ok = verify_assurance_report(report)
    assert check_ok["valid"] is True

    tampered = dict(report)
    tampered["release_verdict"] = "BLOCK"
    check_bad = verify_assurance_report(tampered)
    assert check_bad["valid"] is False

    pdf_bytes = render_assurance_pdf(report)
    assert pdf_bytes.startswith(b"%PDF-1.4")
    # Ensure scenario #55 is not truncated at [:40]
    assert b"T055" in pdf_bytes
    # Ensure SHA-256 notice explicitly disclaims cryptographic digital signature / tamper-proof guarantee
    notice = str(report.get("integrity_notice", "")).lower()
    assert "not a cryptographic digital signature or tamper-proof guarantee" in notice
