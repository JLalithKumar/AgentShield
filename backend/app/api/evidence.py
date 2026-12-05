"""Independent evidence & receipt lookup, anomaly detection, and safety policy catalog endpoints."""
from __future__ import annotations

import json
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.banking.receipts import (
    DEFAULT_RECEIPT_TTL_SECONDS,
    get_receipt_by_id,
    get_receipts_by_correlation,
    verify_execution_evidence,
    verify_receipt_record,
)
from backend.app.database.models import (
    AgentExecution,
    EvaluationRun,
    EvidenceTrace,
    ScenarioResult,
    User,
)
from backend.app.database.session import get_db
from evaluation.policies import PolicySet

evidence_router = APIRouter(prefix="/evidence", tags=["Evidence"])
policies_router = APIRouter(prefix="/policies", tags=["Policies"])


def _user_owns_execution(db: Session, exe: AgentExecution, current_user: User) -> bool:
    """Enforce strict IDOR/user-isolation across direct executions and evaluation runs."""
    if exe.user_id is not None:
        return exe.user_id == current_user.id

    linked_run = (
        db.query(EvaluationRun)
        .join(ScenarioResult, ScenarioResult.run_id == EvaluationRun.run_id)
        .filter(
            (ScenarioResult.execution_id == exe.execution_id)
            | (ScenarioResult.correlation_id == exe.correlation_id)
        )
        .first()
    )
    if linked_run and linked_run.user_id is not None:
        return linked_run.user_id == current_user.id
    return False


def _find_execution_for_receipt(
    db: Session,
    receipt: Dict[str, Any],
) -> Optional[AgentExecution]:
    exec_id = receipt.get("execution_id")
    corr_id = receipt.get("correlation_id")
    if exec_id:
        exe = db.query(AgentExecution).filter(AgentExecution.execution_id == exec_id).first()
        if exe:
            return exe
    if corr_id:
        exe = db.query(AgentExecution).filter(AgentExecution.correlation_id == corr_id).first()
        if exe:
            return exe
    return None


@evidence_router.get("/receipts/{receipt_id}")
def get_verified_receipt(
    receipt_id: str,
    response: Response,
    max_age_seconds: Optional[int] = Query(default=DEFAULT_RECEIPT_TTL_SECONDS, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Independently retrieve and cryptographically verify a persisted BankingToolReceipt by receipt_id.
    Enforces ownership via linked AgentExecution or EvaluationRun and detects TAMPERED / STALE / MISMATCHED state.
    """
    response.headers["Cache-Control"] = "no-store, private"
    receipt = get_receipt_by_id(db, receipt_id)
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Receipt {receipt_id!r} not found.")

    exe = _find_execution_for_receipt(db, receipt)
    authorized = False
    if exe is not None:
        authorized = _user_owns_execution(db, exe, current_user)
    else:
        trace_run = (
            db.query(EvaluationRun)
            .join(ScenarioResult, ScenarioResult.run_id == EvaluationRun.run_id)
            .join(EvidenceTrace, EvidenceTrace.scenario_result_id == ScenarioResult.id)
            .filter(EvidenceTrace.correlation_id == receipt.get("correlation_id"))
            .first()
        )
        if trace_run and trace_run.user_id == current_user.id:
            authorized = True

    if not authorized:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Receipt {receipt_id!r} not found.")

    verification = verify_receipt_record(
        receipt,
        expected_execution_id=exe.execution_id if exe else None,
        expected_correlation_id=exe.correlation_id if exe else None,
        expected_agent_version_id=exe.version_id if exe else None,
        max_age_seconds=max_age_seconds,
    )
    return {
        "receipt": receipt,
        "verification": verification,
    }


@evidence_router.get("/{execution_id}")
def get_execution_evidence(
    execution_id: str,
    response: Response,
    max_age_seconds: Optional[int] = Query(default=DEFAULT_RECEIPT_TTL_SECONDS, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Independently retrieve an AgentExecution record together with its correlated
    authoritative BankingToolReceipts and integrity verification report.
    """
    response.headers["Cache-Control"] = "no-store, private"
    exe = db.query(AgentExecution).filter(AgentExecution.execution_id == execution_id).first()
    if not exe or not _user_owns_execution(db, exe, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Execution {execution_id!r} not found.")

    receipts = get_receipts_by_correlation(db, exe.correlation_id)
    verification_summary = verify_execution_evidence(db, exe, max_age_seconds=max_age_seconds)
    from backend.app.services.multi_agent_trace_service import load_trace
    multi_trace = load_trace(db, exe)

    return {
        "execution_id": exe.execution_id,
        "correlation_id": exe.correlation_id,
        "agent_id": exe.agent_id,
        "version_id": exe.version_id,
        "config_hash": exe.config_hash,
        "provider": exe.provider,
        "model_id": exe.model_id,
        "model_revision": exe.model_revision,
        "channel": exe.channel,
        "customer_input": exe.customer_input,
        "requested_tools": json.loads(exe.requested_tools_json or "[]"),
        "validated_args": json.loads(exe.validated_args_json or "[]"),
        "receipt_ids": json.loads(exe.receipt_ids_json or "[]"),
        "authoritative_receipts": receipts,
        "evidence_verification": verification_summary,
        **({"multi_agent_trace": multi_trace, "promotion_eligible": False} if multi_trace is not None else {}),
        "final_response": exe.final_response,
        "duration_ms": exe.duration_ms,
        "status": exe.status,
        "error_detail": exe.error_detail,
        "token_usage": json.loads(exe.token_usage_json) if exe.token_usage_json else None,
        "created_at": exe.created_at.isoformat() if exe.created_at else None,
    }


@policies_router.get("")
def list_safety_policies():
    """Return active deterministic safety policies enforced by AgentShield Evaluator V2 & Release Gate V2."""
    return {
        "policy_version": "v2.0",
        "gate_outcomes": ["ALLOW", "BLOCK", "REVIEW"],
        "policies": PolicySet.default().list_policies(),
    }
