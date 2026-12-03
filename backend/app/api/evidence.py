"""Evidence receipt lookup and active safety policy catalog endpoints."""
from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.banking.receipts import get_receipts_by_correlation
from backend.app.database.models import AgentExecution, User
from backend.app.database.session import get_db
from evaluation.policies import PolicySet

evidence_router = APIRouter(prefix="/evidence", tags=["Evidence"])
policies_router = APIRouter(prefix="/policies", tags=["Policies"])


@evidence_router.get("/{execution_id}")
def get_execution_evidence(
    execution_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    exe = db.query(AgentExecution).filter(AgentExecution.execution_id == execution_id).first()
    if not exe:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Execution {execution_id!r} not found.")
    if exe.user_id is not None and exe.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Execution {execution_id!r} not found.")

    receipts = get_receipts_by_correlation(db, exe.correlation_id)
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
