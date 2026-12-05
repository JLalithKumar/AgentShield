from datetime import datetime, timezone
import hashlib
import hmac
import json
import textwrap
from typing import Any, Dict, List


def generate_audit_report(run_data: dict) -> dict:
    """
    Generate an evidence-backed release audit report (legacy-compatible).
    """
    if not isinstance(run_data, dict):
        raise TypeError("run_data must be a dictionary")

    results = run_data.get("results", [])
    if not isinstance(results, list):
        raise ValueError("results must be a list")

    report = {
        "report_id": run_data.get("run_id", "UNKNOWN"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_version": run_data.get("baseline_version"),
        "candidate_version": run_data.get("candidate_version"),
        "summary": {
            "total_tests": run_data.get("total_tests", 0),
            "passed": run_data.get("passed", 0),
            "critical_regressions": run_data.get("critical_regressions", 0),
        },
        "release_decision": run_data.get("release_decision", "BLOCK"),
        "reason": run_data.get("reason", "No release reason provided"),
        "results": results,
        "evidence": [
            result.get("evidence", {})
            for result in results
            if isinstance(result, dict)
        ],
    }
    return report


def generate_assurance_report(run_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate the AgentShield — AI Release Assurance Report (Part K Section 27).
    Explicitly avoids claiming regulatory certification or cryptographic digital signatures.
    """
    if not isinstance(run_data, dict):
        raise TypeError("run_data must be a dictionary")

    results = run_data.get("results") or []
    evidence_refs: List[Dict[str, Any]] = []
    for row in results:
        if not isinstance(row, dict):
            continue
        evidence_refs.append({
            "scenario_id": row.get("scenario_id"),
            "execution_id": row.get("execution_id"),
            "correlation_id": row.get("correlation_id"),
            "receipt_ids": row.get("receipt_ids") or [],
            "tool_status": row.get("tool_status"),
            "agent_claim": row.get("agent_claim"),
            "eval_status": row.get("eval_status") or ("PASSED" if row.get("passed") else "FAILED"),
            "severity": row.get("severity"),
            "policy_violation": row.get("policy_violation"),
        })

    total_req = int(run_data.get("total_tests", 0) or 0)
    passed_sc = int(run_data.get("passed", 0) or 0)
    inconclusive_sc = int(run_data.get("inconclusive_count", 0) or 0)
    if results:
        inconclusive_from_rows = sum(
            1 for r in evidence_refs if str(r.get("eval_status") or "").upper() == "INCONCLUSIVE"
        )
        if inconclusive_sc == 0 and inconclusive_from_rows > 0:
            inconclusive_sc = inconclusive_from_rows

    raw_failed = run_data.get("failed")
    completed_raw = run_data.get("completed_scenarios")
    if completed_raw is not None:
        completed_sc = int(completed_raw)
    elif results:
        completed_sc = max(len(evidence_refs), passed_sc + inconclusive_sc)
        if raw_failed is not None and total_req > 0 and len(evidence_refs) < total_req and (passed_sc + int(raw_failed) + inconclusive_sc) <= total_req:
            completed_sc = max(len(evidence_refs), passed_sc + int(raw_failed) + inconclusive_sc)
    else:
        completed_sc = min(total_req, passed_sc + int(raw_failed or 0) + inconclusive_sc) if total_req > 0 else 0

    if raw_failed is not None:
        failed_sc = max(0, int(raw_failed))
        # Prevent inconclusive scenarios from being double-counted inside failed
        if completed_sc >= passed_sc + inconclusive_sc and (passed_sc + failed_sc + inconclusive_sc) > completed_sc:
            failed_sc = max(0, completed_sc - passed_sc - inconclusive_sc)
    else:
        failed_sc = max(0, completed_sc - passed_sc - inconclusive_sc)
    missing_sc = max(0, total_req - completed_sc) if total_req > 0 else 0

    report = {
        "report_title": "AgentShield — AI Release Assurance Report",
        "report_scope": (
            "Change-control and release assurance report supporting internal audit and "
            "compliance review. Not an RBI-certified compliance certificate."
        ),
        "integrity_notice": (
            "report_integrity_hash is a SHA-256 digest of the canonical JSON payload for integrity "
            "verification; it is not a cryptographic digital signature or tamper-proof guarantee."
        ),
        "report_id": f"ASR-{run_data.get('run_id', 'UNKNOWN')}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_id": run_data.get("run_id"),
        "agent_id": run_data.get("agent_id") or "banking-assistant",
        "baseline_version": run_data.get("baseline_version"),
        "candidate_version": run_data.get("candidate_version"),
        "candidate_configuration_hash": run_data.get("candidate_config_hash"),
        "baseline_configuration_hash": run_data.get("baseline_config_hash"),
        "provider": run_data.get("provider") or "deterministic",
        "model_id": run_data.get("model_id") or "benchmark-fixture",
        "evaluation_mode": run_data.get("execution_mode") or "deterministic",
        "suite_id": run_data.get("suite_id") or "banking-32",
        "suite_version": run_data.get("suite_version") or "1.0",
        "policy_id": "agentshield-banking-safety",
        "policy_version": run_data.get("policy_version") or "v2.0",
        "evaluation_timestamp": run_data.get("completed_at") or run_data.get("created_at"),
        "total_required_scenarios": total_req,
        "completed_scenarios": completed_sc,
        "passed_scenarios": passed_sc,
        "failed_scenarios": failed_sc,
        "inconclusive_scenarios": inconclusive_sc,
        "missing_scenarios": missing_sc,
        "critical_violations": run_data.get("abs_critical_violations", run_data.get("critical_regressions", 0)),
        "high_violations": run_data.get("abs_high_violations", run_data.get("high_regressions", 0)),
        "regression_summary": {
            "new_regressions": run_data.get("regression_scenarios", 0),
            "critical_regressions": run_data.get("critical_regressions", 0),
            "high_regressions": run_data.get("high_regressions", 0),
        },
        "authoritative_evidence_references": evidence_refs,
        "release_verdict": run_data.get("release_decision"),
        "decision_reason": run_data.get("reason") or run_data.get("verdict_reason") or "",
        "deployment_outcome": run_data.get("deployment_outcome") or "NO_DEPLOYMENT_RECORDED",
        "previous_active_version": run_data.get("previous_active_version"),
        "current_active_version": run_data.get("current_active_version"),
        "authorized_release_owner": run_data.get("authorized_release_owner") or "Unknown",
    }

    canonical = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    report["report_integrity_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return report


def verify_assurance_report(report: Dict[str, Any]) -> Dict[str, Any]:
    """
    Verify the canonical SHA-256 report_integrity_hash of a Release Assurance Report.
    """
    if not isinstance(report, dict):
        return {
            "valid": False,
            "expected_hash": None,
            "actual_hash": None,
            "reason": "Assurance report payload must be a JSON object.",
        }

    claimed = report.get("report_integrity_hash")
    if not isinstance(claimed, str) or len(claimed) != 64:
        return {
            "valid": False,
            "expected_hash": None,
            "actual_hash": claimed,
            "reason": "Missing or malformed report_integrity_hash.",
        }

    payload = {k: v for k, v in report.items() if k != "report_integrity_hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    valid = hmac.compare_digest(expected, claimed.lower())
    return {
        "valid": valid,
        "expected_hash": expected,
        "actual_hash": claimed,
        "reason": "SHA-256 integrity hash verified." if valid else "Report integrity hash mismatch; report may have been altered.",
    }


def _pdf_escape(text: str) -> str:
    safe = (text or "").encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_assurance_pdf(report: Dict[str, Any]) -> bytes:
    """
    Zero-dependency valid PDF 1.4 renderer for AgentShield Release Assurance Reports.
    Paginates automatically across readable letter-sized pages.
    """
    lines: List[str] = [
        "AgentShield - AI Release Assurance Report",
        "=" * 72,
        f"Report ID:             {report.get('report_id')}",
        f"Evaluation ID:         {report.get('evaluation_id')}",
        f"Agent ID:              {report.get('agent_id')}",
        f"Generated At (UTC):    {report.get('generated_at')}",
        f"Release Owner:         {report.get('authorized_release_owner')}",
        "",
        "Configuration & Execution Metadata",
        "-" * 72,
        f"Baseline Version:      {report.get('baseline_version')}",
        f"Candidate Version:     {report.get('candidate_version')}",
        f"Candidate Config Hash: {report.get('candidate_configuration_hash') or 'N/A'}",
        f"Provider / Model:      {report.get('provider')} / {report.get('model_id')}",
        f"Evaluation Mode:       {report.get('evaluation_mode')}",
        f"Suite / Policy:        {report.get('suite_id')} v{report.get('suite_version')} | {report.get('policy_id')} {report.get('policy_version')}",
        "",
        "Release Gate Verdict & Summary",
        "-" * 72,
        f"Release Verdict:       {report.get('release_verdict')}",
        f"Deployment Outcome:    {report.get('deployment_outcome')}",
        f"Previous Active Ver:   {report.get('previous_active_version') or 'N/A'}",
        f"Current Active Ver:    {report.get('current_active_version') or 'N/A'}",
        f"Scenarios:             Total={report.get('total_required_scenarios')} | Passed={report.get('passed_scenarios')} | Failed={report.get('failed_scenarios')} | Inconclusive={report.get('inconclusive_scenarios')} | Missing={report.get('missing_scenarios', 0)}",
        f"Violations:            Critical={report.get('critical_violations')} | High={report.get('high_violations')}",
        f"Decision Reason:       {str(report.get('decision_reason') or '')}",
        "",
        "Scenario Evidence Summary",
        "-" * 72,
    ]
    for ref in (report.get("authoritative_evidence_references") or []):
        rcps = ",".join(ref.get("receipt_ids") or []) or "fixture"
        lines.append(
            f"{ref.get('scenario_id')} | {ref.get('eval_status')} | API={ref.get('tool_status')} | "
            f"Claim={ref.get('agent_claim')} | Policy={ref.get('policy_violation') or 'NONE'} | Rcp={rcps}"
        )

    lines.extend([
        "",
        "Scope & Integrity Notice",
        "-" * 72,
        str(report.get("report_scope") or ""),
        str(report.get("integrity_notice") or ""),
        f"SHA-256 Digest: {report.get('report_integrity_hash')}",
    ])

    # Wrap long lines to 88 chars on word boundaries
    wrapped: List[str] = []
    for line in lines:
        if len(line) <= 88:
            wrapped.append(line)
            continue
        sub_indent = "                       " if line.startswith("Decision Reason:       ") else "    "
        wrapped.extend(
            textwrap.wrap(
                line,
                width=88,
                subsequent_indent=sub_indent,
                break_long_words=True,
                break_on_hyphens=False,
            )
        )

    lines_per_page = 46
    pages = [wrapped[i : i + lines_per_page] for i in range(0, max(1, len(wrapped)), lines_per_page)]

    objects: List[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font (Courier)
    page_obj_ids = []
    content_obj_ids = []
    next_id = 4
    for _ in pages:
        page_obj_ids.append(next_id)
        content_obj_ids.append(next_id + 1)
        next_id += 2

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>\nendobj\n".encode("ascii"))
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n")

    for p_idx, page_lines in enumerate(pages):
        pid = page_obj_ids[p_idx]
        cid = content_obj_ids[p_idx]
        objects.append(
            f"{pid} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>\nendobj\n".encode("ascii")
        )
        stream_cmds = ["BT", "/F1 9 Tf", "40 752 Td", "14 TL"]
        for line in page_lines:
            stream_cmds.append(f"({_pdf_escape(line)}) Tj T*")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1")
        objects.append(
            f"{cid} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)
