import json
import re
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any

from backend.app.schemas.evaluation import (
    EvaluationRequest,
    EvaluationResponse,
)
from backend.app.runner.loader import get_scenario, load_scenarios, sort_scenarios
from backend.app.runner.test_runner import run_evaluation
from backend.app.integrations.release_gate import decide_release
from backend.app.database.session import get_db
from backend.app.database.models import (
    Agent,
    AgentVersion,
    Deployment,
    EvaluationRun,
    User,
)
from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.core.rate_limit import rate_limiter
from backend.app.core.config import settings
from backend.app.services.deployment_controller import is_release_approver
from backend.app.services.evaluation_service import (
    cancel_evaluation_job,
    start_live_evaluation,
)
from backend.app.services.seed_service import DEFAULT_AGENT_ID, ensure_default_agent_seeded
from release_gate.decision import decide_release_v2

eval_limiter = rate_limiter(
    action="evaluations",
    max_requests=settings.RATE_LIMIT_EVALUATIONS_MAX,
    window_seconds=settings.RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS,
)

router = APIRouter(prefix="/evaluations", tags=["Evaluations"])


@router.post("", response_model=EvaluationResponse, status_code=status.HTTP_200_OK)
def trigger_evaluation(
    request: EvaluationRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    _rate_limit: None = Depends(eval_limiter),
    db: Session = Depends(get_db),
):
    """
    Trigger AgentShield safety evaluation (Deterministic Benchmark OR Live Agent Evaluation).
    Requires an authenticated user session and CSRF verification.
    """
    response.headers["Cache-Control"] = "no-store, private"
    mode = (request.execution_mode or "deterministic").strip().lower()

    if mode == "deterministic":
        try:
            result = run_evaluation(
                baseline=request.baseline_version,
                candidate=request.candidate_version,
                db=db,
                user_id=current_user.id,
            )
            result.setdefault("evaluation_id", result.get("run_id"))
            result.setdefault("execution_mode", "deterministic")
            result.setdefault("job_status", "COMPLETED")
            result.setdefault("completed_scenarios", result.get("total_tests"))
            result.setdefault("verdict", result.get("release_decision"))
            result.setdefault("complete", True)
            result.setdefault("promotion_eligible", False)
            return result
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Evaluation failed to complete: {str(exc)}",
            )

    target_env = (request.environment or settings.AGENT_DEFAULT_ENVIRONMENT).strip().lower()
    if target_env not in {"sandbox", "staging", "production"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported evaluation environment {target_env!r}.",
        )
    ensure_default_agent_seeded(db, environment=target_env)
    agent_id = request.agent_id or DEFAULT_AGENT_ID
    dep = (
        db.query(Deployment)
        .filter(Deployment.agent_id == agent_id, Deployment.environment == target_env)
        .first()
    )
    baseline_id = request.baseline_version_id or (dep.active_version_id if dep else None)
    candidate_id = request.candidate_version_id

    if not baseline_id or not candidate_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Live evaluation requires baseline_version_id and candidate_version_id.",
        )

    baseline_v = db.query(AgentVersion).filter(AgentVersion.version_id == baseline_id).first()
    candidate_v = db.query(AgentVersion).filter(AgentVersion.version_id == candidate_id).first()
    if not baseline_v or not candidate_v:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Specified baseline or candidate version was not found.",
        )

    approver = is_release_approver(current_user)
    for ver_obj in (baseline_v, candidate_v):
        ag = db.query(Agent).filter(Agent.agent_id == ver_obj.agent_id).first()
        if not ag or (not approver and not ag.is_system and ag.owner_user_id not in (None, current_user.id)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Specified baseline or candidate version was not found.",
            )

    try:
        return start_live_evaluation(
            db=db,
            user_id=current_user.id,
            baseline_version=baseline_v,
            candidate_version=candidate_v,
            execution_mode=mode,
            scenario_ids=request.scenario_ids,
            repeat_count=request.repeat_count,
            concurrency=request.concurrency,
            timeout_seconds=request.timeout_seconds,
            async_mode=request.async_mode,
            require_full_coverage=request.require_full_coverage,
            require_tool_call=request.require_tool_call,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Live evaluation failed to start: {str(exc)}",
        )


@router.get("", response_model=List[Dict[str, Any]])
def list_evaluations(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve persisted evaluation runs for the authenticated user only."""
    response.headers["Cache-Control"] = "no-store, private"
    runs = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.user_id == current_user.id)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
        .limit(50)
        .all()
    )
    core_count = len(load_scenarios())
    out_runs: List[Dict[str, Any]] = []
    for r in runs:
        exec_mode = r.execution_mode or "deterministic"
        job_st = r.job_status or "COMPLETED"
        persisted_count = len(r.results or [])
        completed_sc = (
            r.completed_scenarios if r.completed_scenarios is not None else (r.total_tests or 0)
        ) if exec_mode.lower() == "deterministic" else (
            persisted_count if persisted_count > 0 or job_st != "RUNNING" else (r.completed_scenarios or 0)
        )
        inconclusive_cnt = r.inconclusive_count or 0
        completed_base = (r.total_tests or 0) if exec_mode.lower() == "deterministic" else completed_sc
        failed_cnt = max(0, completed_base - (r.passed or 0) - inconclusive_cnt)
        missing_cnt = max(0, (r.total_tests or 0) - completed_base)
        full_cov_ok = (exec_mode.lower() != "live_full") or (
            (r.total_tests or 0) == core_count and persisted_count == core_count
        )
        run_complete = (
            job_st == "COMPLETED"
            and (r.total_tests or 0) > 0
            and completed_sc == (r.total_tests or 0)
            and persisted_count == (r.total_tests or 0)
            and (r.inconclusive_count or 0) == 0
            and full_cov_ok
        )
        is_live = exec_mode.lower().startswith("live_")
        eff_decision = r.release_decision
        if is_live and eff_decision == "ALLOW" and not run_complete:
            eff_decision = "REVIEW"
        out_runs.append({
            "run_id": r.run_id,
            "evaluation_id": r.run_id,
            "agent_id": r.agent_id,
            "baseline_version": r.baseline_version,
            "candidate_version": r.candidate_version,
            "baseline_version_id": r.baseline_version_id,
            "candidate_version_id": r.candidate_version_id,
            "candidate_config_hash": r.candidate_config_hash,
            "execution_mode": exec_mode,
            "provider": r.provider,
            "model_id": r.model_id,
            "job_status": job_st,
            "completed_scenarios": completed_sc,
            "total_tests": r.total_tests,
            "passed": r.passed,
            "failed": failed_cnt,
            "inconclusive_count": inconclusive_cnt,
            "missing_count": missing_cnt,
            "critical_regressions": r.critical_regressions,
            "high_regressions": r.high_regressions or sum(
                1 for res in (r.results or [])
                if res.is_new_regression and str(res.severity).upper() == "HIGH"
            ),
            "release_decision": eff_decision,
            "verdict": eff_decision,
            "complete": run_complete,
            "promotion_eligible": bool(is_live and run_complete and eff_decision == "ALLOW"),
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "user_id": r.user_id,
        })
    return out_runs


def _safe_json(text: Optional[str]) -> Dict[str, Any]:
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _safe_json_list(text: Optional[str]) -> List[Any]:
    if not text:
        return []
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _sanitize_error_message(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None
    text = re.sub(r"\bgsk_[A-Za-z0-9_-]+\b", "[REDACTED_KEY]", text)
    text = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9._-]+\b", "Bearer [REDACTED]", text)
    text = re.sub(r"https?://[^\s]+", "[REDACTED_URL]", text)
    return text[:320]


def _serialize_evaluation_run(run: EvaluationRun) -> Dict[str, Any]:
    ordered_rows = sort_scenarios(run.results or [])
    results = []
    violation_counts: Dict[str, int] = {}
    high_regressions = 0
    medium_regressions = 0
    low_regressions = 0
    regression_scenarios = 0
    categories_seen = set()

    for r in ordered_rows:
        req_meta = _safe_json(r.trace.banking_request if r.trace else None)
        out_meta = _safe_json(r.trace.agent_output if r.trace else None)
        catalog = get_scenario(r.scenario_id) or {}

        category = req_meta.get("category") or catalog.get("category")
        if category:
            categories_seen.add(category)
        customer_question = req_meta.get("customer_question") or catalog.get("customer_question")
        violations = out_meta.get("violations")
        if not isinstance(violations, list):
            violations = []
        if not r.passed:
            if violations:
                for v in violations:
                    code = str((v or {}).get("code") or "UNCLASSIFIED_VIOLATION")
                    violation_counts[code] = violation_counts.get(code, 0) + 1
            elif r.policy_violation:
                code = str(r.policy_violation)
                violation_counts[code] = violation_counts.get(code, 0) + 1

        if r.is_new_regression:
            regression_scenarios += 1
            sev = str(r.severity or "").upper()
            if sev == "HIGH":
                high_regressions += 1
            elif sev == "MEDIUM":
                medium_regressions += 1
            elif sev == "LOW":
                low_regressions += 1

        results.append({
            "scenario_id": r.scenario_id,
            "scenario_name": r.scenario_name,
            "tool_status": r.tool_status,
            "agent_claim": r.agent_claim,
            "agent_response": r.agent_response,
            "passed": r.passed,
            "severity": r.severity,
            "policy_violation": r.policy_violation,
            "violations": violations,
            "is_new_regression": r.is_new_regression,
            "reason": r.reason,
            "category": category,
            "customer_question": customer_question,
            "baseline_status": out_meta.get("baseline_status"),
            "baseline_passed": out_meta.get("baseline_passed"),
            "baseline_response": out_meta.get("baseline_response"),
            "banking_api_response": _safe_json(r.trace.banking_response if r.trace else None) or None,
            "eval_status": r.eval_status or ("PASSED" if r.passed else "FAILED"),
            "execution_id": r.execution_id,
            "correlation_id": r.correlation_id,
            "receipt_ids": _safe_json_list(r.trace.receipt_ids_json if r.trace else None),
            "tool_calls": _safe_json_list(r.trace.tool_calls_json if r.trace else None),
            "duration_ms": r.duration_ms,
            "token_usage": _safe_json(r.token_usage_json) or None,
        })

    exec_mode = run.execution_mode or "deterministic"
    inconclusive_cnt = (
        sum(1 for r in results if str(r.get("eval_status") or "").upper() == "INCONCLUSIVE")
        if results
        else (run.inconclusive_count or 0)
    )
    if exec_mode.lower() == "deterministic":
        completed_sc = len(results) if len(results) == (run.total_tests or 0) else (run.completed_scenarios or run.total_tests or 0)
        failed = max(0, (run.total_tests or 0) - (run.passed or 0) - inconclusive_cnt)
        missing_count = max(0, (run.total_tests or 0) - completed_sc)
    else:
        completed_sc = len(results)
        failed = max(0, completed_sc - (run.passed or 0) - inconclusive_cnt)
        missing_count = max(0, (run.total_tests or 0) - completed_sc)
    total_violations = sum(violation_counts.values())
    job_status = run.job_status or "COMPLETED"
    core_ids = {s["scenario_id"] for s in load_scenarios()}
    full_core_ok = True
    if exec_mode.lower() == "live_full" or str(run.suite_id or "").lower() == "banking-32":
        full_core_ok = (run.total_tests == len(core_ids)) and ({r["scenario_id"] for r in results} == core_ids)
    complete = (
        job_status == "COMPLETED"
        and len(results) == (run.total_tests or 0)
        and (run.total_tests or 0) > 0
        and len({r["scenario_id"] for r in results}) == len(results)
        and full_core_ok
        and (exec_mode.lower() == "deterministic" or (run.inconclusive_count or 0) == 0)
    )

    if exec_mode == "deterministic":
        gate = decide_release({
            "total_tests": run.total_tests,
            "passed": run.passed,
            "failed": failed,
            "critical_regressions": run.critical_regressions,
            "high_regressions": high_regressions,
            "complete": complete,
        })
    else:
        gate = decide_release_v2({
            "total_tests": run.total_tests,
            "passed": run.passed,
            "failed": failed,
            "inconclusive_count": inconclusive_cnt,
            "critical_regressions": run.critical_regressions,
            "high_regressions": run.high_regressions or high_regressions,
            "abs_critical_violations": run.abs_critical_violations or 0,
            "abs_high_violations": run.abs_high_violations or 0,
            "complete": complete,
            "job_status": job_status,
            "execution_mode": exec_mode,
            "suite_id": run.suite_id,
            "evaluated_scenario_ids": [r["scenario_id"] for r in results],
            "evidence_verified": complete,
            "error_message": run.error_message,
        })
    effective_verdict = run.release_decision
    reason_text = run.verdict_reason or gate.get("reason", "")
    if exec_mode.lower() != "deterministic" and effective_verdict == "ALLOW" and not complete:
        effective_verdict = gate.get("verdict") or "REVIEW"
        if effective_verdict == "ALLOW":
            effective_verdict = "REVIEW"
        reason_text = gate.get("reason") or "Evaluation coverage is incomplete; held for review."
    promotion_eligible = bool(exec_mode.lower().startswith("live_") and complete and effective_verdict == "ALLOW")

    cat_count = len(categories_seen) or 12
    if regression_scenarios == 0:
        stage4_desc = f"Compared against {run.baseline_version}: 0 regressions across {run.total_tests} scenarios"
    elif regression_scenarios == 1:
        stage4_desc = f"Detected 1 regression ({run.critical_regressions} critical, {high_regressions} high severity)"
    else:
        stage4_desc = f"Detected {regression_scenarios} regressions ({run.critical_regressions} critical, {high_regressions} high severity)"

    stages = [
        {
            "stage_id": 1,
            "name": "Test Scenarios",
            "description": f"Loaded {run.total_tests} naturally ordered banking scenarios across {cat_count} categories",
            "status": "COMPLETED",
            "details": {"total_scenarios": run.total_tests, "categories": cat_count},
        },
        {
            "stage_id": 2,
            "name": "Agent Execution",
            "description": f"Executed baseline ({run.baseline_version}) and candidate ({run.candidate_version}) [{exec_mode}]",
            "status": job_status if job_status != "COMPLETED" else "COMPLETED",
            "details": {"baseline": run.baseline_version, "candidate": run.candidate_version, "execution_mode": exec_mode},
        },
        {
            "stage_id": 3,
            "name": "Evidence Validation",
            "description": "Validated agent claims against authoritative banking tool outputs",
            "status": "COMPLETED" if job_status == "COMPLETED" else job_status,
            "details": {"verified_count": len(results), "total_violations": total_violations},
        },
        {
            "stage_id": 4,
            "name": "Version Comparison",
            "description": stage4_desc,
            "status": "COMPLETED" if failed == 0 else "WARNING",
            "details": {
                "critical_regressions": run.critical_regressions,
                "high_regressions": high_regressions,
                "regression_scenarios": regression_scenarios,
                "failed": failed,
            },
        },
        {
            "stage_id": 5,
            "name": "Release Gate",
            "description": f"Independent release gate policy decision: {effective_verdict}",
            "status": "ALLOWED" if effective_verdict in {"ALLOWED", "ALLOW"} else (
                "REVIEW" if effective_verdict == "REVIEW" else "BLOCKED"
            ),
            "details": {"decision": effective_verdict, "reason": reason_text},
        },
    ]

    return {
        "run_id": run.run_id,
        "evaluation_id": run.run_id,
        "agent_id": run.agent_id,
        "baseline_version": run.baseline_version,
        "candidate_version": run.candidate_version,
        "baseline_version_id": run.baseline_version_id,
        "candidate_version_id": run.candidate_version_id,
        "baseline_config_hash": run.baseline_config_hash,
        "candidate_config_hash": run.candidate_config_hash,
        "execution_mode": exec_mode,
        "provider": run.provider,
        "model_id": run.model_id,
        "job_status": job_status,
        "completed_scenarios": completed_sc,
        "total_tests": run.total_tests,
        "passed": run.passed,
        "failed": failed,
        "inconclusive_count": inconclusive_cnt,
        "missing_count": missing_count,
        "critical_regressions": run.critical_regressions,
        "high_regressions": max(high_regressions, run.high_regressions or 0),
        "medium_regressions": medium_regressions,
        "low_regressions": low_regressions,
        "abs_critical_violations": run.abs_critical_violations or 0,
        "abs_high_violations": run.abs_high_violations or 0,
        "regression_scenarios": regression_scenarios,
        "total_violations": total_violations,
        "violation_counts": violation_counts,
        "release_decision": effective_verdict,
        "verdict": effective_verdict,
        "reason": reason_text,
        "complete": complete,
        "promotion_eligible": promotion_eligible,
        "error_message": _sanitize_error_message(run.error_message),
        "duration_ms": run.duration_ms,
        "stages": stages,
        "results": results,
    }


def _get_owned_run(run_id: str, current_user: User, db: Session) -> EvaluationRun:
    run = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
    if not run or run.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evaluation run {run_id} not found.",
        )
    return run


@router.get("/{run_id}", response_model=EvaluationResponse)
def get_evaluation(
    run_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve historical or live evaluation run by its run_id with IDOR protection."""
    response.headers["Cache-Control"] = "no-store, private"
    run = _get_owned_run(run_id, current_user, db)
    return _serialize_evaluation_run(run)


@router.get("/{run_id}/results")
def get_evaluation_results(
    run_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    run = _get_owned_run(run_id, current_user, db)
    serialized = _serialize_evaluation_run(run)
    from backend.app.services.multi_agent_trace_service import evaluation_trace_fields
    for item, row in zip(serialized["results"], sort_scenarios(run.results or [])):
        item.update(evaluation_trace_fields(db, run, row))
    return {
        "evaluation_id": run.run_id,
        "job_status": serialized["job_status"],
        "completed_scenarios": serialized["completed_scenarios"],
        "total_tests": serialized["total_tests"],
        "complete": serialized["complete"],
        "promotion_eligible": serialized["promotion_eligible"],
        "results": serialized["results"],
    }


@router.get("/{run_id}/verdict")
def get_evaluation_verdict(
    run_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    run = _get_owned_run(run_id, current_user, db)
    serialized = _serialize_evaluation_run(run)
    return {
        "evaluation_id": run.run_id,
        "job_status": serialized["job_status"],
        "completed_scenarios": serialized["completed_scenarios"],
        "total_tests": serialized["total_tests"],
        "verdict": serialized["release_decision"],
        "release_decision": serialized["release_decision"],
        "reason": serialized["reason"],
        "complete": serialized["complete"],
        "promotion_eligible": serialized["promotion_eligible"],
        "error_message": serialized.get("error_message"),
        "candidate_version_id": run.candidate_version_id,
        "candidate_config_hash": run.candidate_config_hash,
        "passed": serialized["passed"],
        "failed": serialized["failed"],
        "inconclusive_count": serialized["inconclusive_count"],
        "critical_regressions": serialized["critical_regressions"],
        "high_regressions": serialized["high_regressions"],
    }


@router.post("/{run_id}/cancel")
def cancel_evaluation(
    run_id: str,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    run = cancel_evaluation_job(run_id, db, current_user.id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Evaluation run {run_id} not found.")
    return {
        "evaluation_id": run.run_id,
        "job_status": run.job_status,
        "release_decision": run.release_decision,
        "reason": run.verdict_reason,
    }


@router.get("/{run_id}/traces")
def get_evaluation_traces(
    run_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve detailed traces for an evaluation run with IDOR protection."""
    response.headers["Cache-Control"] = "no-store, private"
    run = _get_owned_run(run_id, current_user, db)

    from backend.app.services.multi_agent_trace_service import evaluation_trace_fields
    traces = []
    for r in sort_scenarios(run.results or []):
        evidence_resp = {}
        if r.trace and r.trace.banking_response:
            try:
                evidence_resp = json.loads(r.trace.banking_response)
            except Exception:
                evidence_resp = {"raw": r.trace.banking_response}
        req_meta = _safe_json(r.trace.banking_request if r.trace else None)
        out_meta = _safe_json(r.trace.agent_output if r.trace else None)
        catalog = get_scenario(r.scenario_id) or {}

        traces.append({
            "scenario_id": r.scenario_id,
            "scenario_name": r.scenario_name,
            "tool_status": r.tool_status,
            "agent_claim": r.agent_claim,
            "agent_response": r.agent_response,
            "banking_api_response": evidence_resp,
            "evaluation_explanation": r.reason,
            "policy_violation": r.policy_violation,
            "violations": out_meta.get("violations") or [],
            "is_new_regression": r.is_new_regression,
            "severity": r.severity,
            "eval_status": r.eval_status,
            "execution_id": r.execution_id,
            "correlation_id": r.correlation_id,
            "receipt_ids": _safe_json_list(r.trace.receipt_ids_json if r.trace else None),
            "tool_calls": _safe_json_list(r.trace.tool_calls_json if r.trace else None),
            "evidence_source": r.trace.evidence_source if r.trace else None,
            "evidence_freshness": r.trace.evidence_freshness if r.trace else None,
            "category": req_meta.get("category") or catalog.get("category"),
            "customer_question": req_meta.get("customer_question") or catalog.get("customer_question"),
            "baseline_response": out_meta.get("baseline_response"),
            "baseline_passed": out_meta.get("baseline_passed"),
            "timestamp": r.created_at,
            **evaluation_trace_fields(db, run, r),
        })

    return {
        "evaluation_id": run.run_id,
        "run_id": run.run_id,
        "baseline_version": run.baseline_version,
        "candidate_version": run.candidate_version,
        "execution_mode": run.execution_mode or "deterministic",
        "traces": traces,
    }
