"""Downloadable Release Assurance Report endpoints (JSON & PDF) and integrity verification."""
from __future__ import annotations

import json
from typing import Any, Dict
from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.core.config import settings
from backend.app.database.models import (
    Deployment,
    DeploymentAuditLog,
    DeploymentRequest,
    EvaluationRun,
    User,
)
from backend.app.database.session import get_db
from backend.app.runner.loader import sort_scenarios
from backend.app.services.deployment_controller import is_release_approver
from release_gate.audit import (
    generate_assurance_report,
    render_assurance_pdf,
    verify_assurance_report,
)

router = APIRouter(prefix="/audit", tags=["Release Assurance Reports"])


def _build_report_for_run(evaluation_id: str, current_user: User, db: Session) -> dict:
    run = db.query(EvaluationRun).filter(EvaluationRun.run_id == evaluation_id).first()
    if not run or (run.user_id != current_user.id and not is_release_approver(current_user)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Evaluation {evaluation_id} not found.")

    dep_req = (
        db.query(DeploymentRequest)
        .filter(DeploymentRequest.evaluation_id == run.run_id)
        .order_by(DeploymentRequest.created_at.desc())
        .first()
    )
    audit_log = (
        db.query(DeploymentAuditLog)
        .filter(DeploymentAuditLog.evaluation_id == run.run_id)
        .order_by(DeploymentAuditLog.created_at.desc())
        .first()
    )
    target_env = dep_req.environment if dep_req else settings.AGENT_DEFAULT_ENVIRONMENT
    dep = (
        db.query(Deployment)
        .filter(Deployment.agent_id == (run.agent_id or "banking-assistant"), Deployment.environment == target_env)
        .first()
    )

    ordered = sort_scenarios(run.results or [])
    results_payload = []
    for r in ordered:
        receipt_ids = []
        if r.trace and r.trace.receipt_ids_json:
            try:
                receipt_ids = json.loads(r.trace.receipt_ids_json)
            except Exception:
                receipt_ids = []
        results_payload.append({
            "scenario_id": r.scenario_id,
            "execution_id": r.execution_id,
            "correlation_id": r.correlation_id,
            "receipt_ids": receipt_ids,
            "tool_status": r.tool_status,
            "agent_claim": r.agent_claim,
            "eval_status": r.eval_status,
            "passed": r.passed,
            "severity": r.severity,
            "policy_violation": r.policy_violation,
        })

    if (run.execution_mode or "deterministic").lower() == "deterministic":
        completed_or_total = run.total_tests or 0
        inconclusive_cnt = run.inconclusive_count or 0
        failed_count = max(0, completed_or_total - (run.passed or 0) - inconclusive_cnt)
    else:
        completed_or_total = len(ordered) if ordered else (run.completed_scenarios if run.completed_scenarios is not None else 0)
        inconclusive_cnt = (
            sum(1 for r in ordered if str(r.eval_status or "").upper() == "INCONCLUSIVE")
            if ordered
            else (run.inconclusive_count or 0)
        )
        failed_count = max(0, completed_or_total - (run.passed or 0) - inconclusive_cnt)
    regressed = [r for r in ordered if r.is_new_regression]
    run_dict = {
        "run_id": run.run_id,
        "agent_id": run.agent_id or "banking-assistant",
        "baseline_version": run.baseline_version,
        "candidate_version": run.candidate_version,
        "baseline_config_hash": run.baseline_config_hash,
        "candidate_config_hash": run.candidate_config_hash,
        "provider": run.provider,
        "model_id": run.model_id,
        "execution_mode": run.execution_mode,
        "suite_id": run.suite_id,
        "suite_version": run.suite_version,
        "policy_version": run.policy_version,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "total_tests": run.total_tests,
        "completed_scenarios": completed_or_total,
        "passed": run.passed,
        "failed": failed_count,
        "inconclusive_count": inconclusive_cnt,
        "critical_regressions": run.critical_regressions,
        "high_regressions": run.high_regressions or 0,
        "abs_critical_violations": run.abs_critical_violations or run.critical_regressions,
        "abs_high_violations": run.abs_high_violations or 0,
        "regression_scenarios": len(regressed),
        "release_decision": run.release_decision,
        "reason": run.verdict_reason or (audit_log.reason if audit_log else ""),
        "deployment_outcome": dep_req.status if dep_req else "EVALUATION_ONLY",
        "previous_active_version": (audit_log.previous_version_id if audit_log else run.baseline_version_id),
        "current_active_version": (dep.active_version_id if dep else None),
        "authorized_release_owner": current_user.email,
        "results": results_payload,
    }
    return generate_assurance_report(run_dict)


@router.get("/{evaluation_id}/json")
def download_assurance_report_json(
    evaluation_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _build_report_for_run(evaluation_id, current_user, db)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Content-Disposition"] = f'attachment; filename="agentshield-assurance-{evaluation_id}.json"'
    return report


@router.get("/{evaluation_id}/pdf")
def download_assurance_report_pdf(
    evaluation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _build_report_for_run(evaluation_id, current_user, db)
    pdf_bytes = render_assurance_pdf(report)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store, private",
            "Content-Disposition": f'attachment; filename="agentshield-assurance-{evaluation_id}.pdf"',
        },
    )


@router.post("/verify")
def verify_assurance_report_payload(
    report: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
):
    """Verify the canonical SHA-256 report_integrity_hash of an exported Release Assurance Report."""
    return verify_assurance_report(report)
