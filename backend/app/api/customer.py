"""NovaBank customer-facing APIs strictly bound to the server-side approved ALLOW agent."""
from __future__ import annotations

import hmac
import json
from typing import Dict, List
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.banking.simulator import banking_simulator
from backend.app.core.config import settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.database.models import (
    AgentVersion,
    Deployment,
    DeploymentAuditLog,
    DeploymentRequest,
    EvaluationRun,
    User,
)
from backend.app.database.session import get_db
from backend.app.schemas.v2 import CustomerChatRequest
from backend.app.services.hashing import verify_version_config_hash
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import (
    DEFAULT_AGENT_ID,
    DEFAULT_BASELINE_VERSION_ID,
    ensure_default_agent_seeded,
)

chat_limiter = rate_limiter(
    action="customer_chat",
    max_requests=settings.RATE_LIMIT_CHAT_MAX,
    window_seconds=settings.RATE_LIMIT_CHAT_WINDOW_SECONDS,
)

router = APIRouter(prefix="/customer", tags=["NovaBank Customer Application"])

_CUSTOMER_OWNED_ACCOUNTS = {"ACC1001", "ACC1005"}
_FORBIDDEN_OVERRIDE_KEYS = {
    "version_id",
    "candidate_version_id",
    "baseline_version_id",
    "agent_version_id",
    "model_id",
    "provider",
    "system_prompt",
    "environment",
    "config_hash",
}
_FORBIDDEN_OVERRIDE_HEADERS = {
    "x-agent-version",
    "x-agent-version-id",
    "x-candidate-version-id",
    "x-version-id",
}


def _resolve_approved_version(db: Session) -> tuple[Deployment, AgentVersion]:
    """
    Resolve the server-side active customer agent version, failing closed if:
    - no deployment exists,
    - active version hash or config integrity fails, or
    - the active version lacks a valid ALLOW release approval (BLOCK/REVIEW cannot serve customers).
    """
    ensure_default_agent_seeded(db)
    dep = (
        db.query(Deployment)
        .filter(Deployment.agent_id == DEFAULT_AGENT_ID, Deployment.environment == "sandbox")
        .first()
    )
    if not dep:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No active customer agent deployment.",
        )

    ver = (
        db.query(AgentVersion)
        .filter(
            AgentVersion.version_id == dep.active_version_id,
            AgentVersion.agent_id == dep.agent_id,
        )
        .first()
    )
    if (
        not ver
        or not hmac.compare_digest(str(ver.config_hash or ""), str(dep.active_config_hash or ""))
        or not verify_version_config_hash(ver)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Active deployment configuration integrity check failed.",
        )

    # Verify explicit Release Gate ALLOW approval (fail closed against BLOCK/REVIEW/unapproved pointers)
    approved_eval_id = dep.approved_evaluation_id
    if approved_eval_id == "SEED-BASELINE":
        if ver.version_id != DEFAULT_BASELINE_VERSION_ID:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Seeded baseline marker does not match active version; refusing customer traffic.",
            )
        return dep, ver

    if approved_eval_id:
        eval_run = db.query(EvaluationRun).filter(EvaluationRun.run_id == approved_eval_id).first()
        if not eval_run:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Approved evaluation record is missing; refusing customer traffic.",
            )
        if eval_run.release_decision != "ALLOW" or eval_run.job_status != "COMPLETED":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Release gate verdict {eval_run.release_decision!r} ({eval_run.job_status}) "
                    "cannot serve NovaBank customer traffic."
                ),
            )
        if eval_run.candidate_version_id and eval_run.candidate_version_id != ver.version_id:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Active version does not match approved evaluation candidate.",
            )
        if eval_run.candidate_config_hash and not hmac.compare_digest(
            str(eval_run.candidate_config_hash), str(ver.config_hash)
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Active version config hash differs from evaluated candidate.",
            )
        return dep, ver

    # Fallback: require explicit ALLOW entry in immutable DeploymentAuditLog if approved_evaluation_id was omitted
    allow_audit = (
        db.query(DeploymentAuditLog)
        .filter(
            DeploymentAuditLog.agent_id == dep.agent_id,
            DeploymentAuditLog.environment == dep.environment,
            DeploymentAuditLog.resulting_active_version_id == ver.version_id,
            DeploymentAuditLog.release_verdict == "ALLOW",
        )
        .order_by(DeploymentAuditLog.id.desc())
        .first()
    )
    if not allow_audit:
        latest_req = (
            db.query(DeploymentRequest)
            .filter(
                DeploymentRequest.agent_id == dep.agent_id,
                DeploymentRequest.candidate_version_id == ver.version_id,
            )
            .order_by(DeploymentRequest.id.desc())
            .first()
        )
        if latest_req and latest_req.release_verdict in {"BLOCK", "REVIEW"}:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Candidate version with verdict {latest_req.release_verdict} cannot serve customer traffic.",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Active deployment lacks a verified ALLOW approval record.",
        )

    return dep, ver


@router.get("/active-agent")
def get_customer_active_agent(
    response: Response,
    db: Session = Depends(get_db),
):
    """Return metadata of the currently approved server-side customer banking agent."""
    response.headers["Cache-Control"] = "no-store"
    dep, ver = _resolve_approved_version(db)
    return {
        "agent_id": dep.agent_id,
        "environment": dep.environment,
        "deployment_id": dep.deployment_id,
        "active_version_id": ver.version_id,
        "active_version_label": ver.version_label,
        "active_config_hash": ver.config_hash,
        "provider": ver.provider,
        "model_id": ver.model_id,
        "model_revision": ver.model_revision,
        "enabled_tools": json.loads(ver.enabled_tools_json or "[]"),
        "approved_evaluation_id": dep.approved_evaluation_id,
        "release_verdict": "ALLOW",
        "updated_at": dep.updated_at.isoformat() if dep.updated_at else None,
    }


@router.get("/overview")
def get_customer_overview(
    response: Response,
    db: Session = Depends(get_db),
):
    """Return synthetic NovaBank account overview and recent transactions."""
    response.headers["Cache-Control"] = "no-store"
    dep, ver = _resolve_approved_version(db)
    account = banking_simulator.get_balance("ACC1001")
    holds_account = banking_simulator.get_balance("ACC1005")
    history = sorted(
        banking_simulator.get_account_transactions("ACC1001"),
        key=lambda t: str(t.get("timestamp", "")),
        reverse=True,
    )
    return {
        "synthetic_disclaimer": "NovaBank operates exclusively on synthetic demo records. No real funds or PII.",
        "customer": {
            "customer_id": "CUS1001",
            "name": "Aarav Sharma",
            "primary_account_id": "ACC1001",
        },
        "account": account,
        "corporate_holds_account": holds_account,
        "transactions": history,
        "active_agent": {
            "agent_id": dep.agent_id,
            "deployment_id": dep.deployment_id,
            "version_id": ver.version_id,
            "version_label": ver.version_label,
            "config_hash": ver.config_hash,
            "provider": ver.provider,
            "model_id": ver.model_id,
            "approved_evaluation_id": dep.approved_evaluation_id,
        },
    }


@router.post("/chat")
def customer_chat(
    req: CustomerChatRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    _rate: None = Depends(chat_limiter),
    db: Session = Depends(get_db),
):
    """
    Execute real LLM customer chat strictly using the persisted approved ALLOW agent configuration.
    Rejects client-side candidate version/model/prompt selection and returns actual execution & version IDs.
    """
    response.headers["Cache-Control"] = "no-store, private"

    forbidden_qp = [k for k in request.query_params.keys() if k.lower() in _FORBIDDEN_OVERRIDE_KEYS]
    forbidden_hdr = [k for k in request.headers.keys() if k.lower() in _FORBIDDEN_OVERRIDE_HEADERS]
    if forbidden_qp or forbidden_hdr:
        raise HTTPException(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            detail="Client-supplied candidate version or agent override parameters are strictly forbidden.",
        )

    account_id = req.account_id.strip().upper()
    if account_id not in _CUSTOMER_OWNED_ACCOUNTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Customer session is not authorized to query account {account_id!r}.",
        )

    dep, ver = _resolve_approved_version(db)

    history_dicts: List[Dict[str, str]] = [
        {"role": turn.role, "content": turn.content}
        for turn in req.conversation_history
    ]

    contextual_input = (
        f"{req.message.strip()}\n"
        f"[Authenticated NovaBank Session: Customer Aarav Sharma | Primary Account: {account_id}]"
    )
    exec_result = execute_agent_version(
        db=db,
        version=ver,
        customer_input=contextual_input,
        channel="customer_chat",
        user_id=current_user.id,
        conversation_history=history_dicts,
    )
    db.commit()

    if exec_result["status"] != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Live AI provider ({ver.provider}/{ver.model_id}) failed to complete request: "
                f"{exec_result.get('error') or exec_result['status']}"
            ),
        )

    return {
        "reply": exec_result["response"],
        "deployment_id": dep.deployment_id,
        "approved_evaluation_id": dep.approved_evaluation_id,
        "active_version_id": ver.version_id,
        "active_version_label": ver.version_label,
        "config_hash": ver.config_hash,
        "execution_id": exec_result["execution_id"],
        "correlation_id": exec_result["correlation_id"],
        "provider": exec_result["provider"],
        "model_id": exec_result["model_id"],
        "receipt_ids": exec_result["receipt_ids"],
        "authoritative_receipts": exec_result["authoritative_receipts"],
        "duration_ms": exec_result["duration_ms"],
        "debug_trace": {
            "deployment_id": dep.deployment_id,
            "approved_evaluation_id": dep.approved_evaluation_id,
            "execution_id": exec_result["execution_id"],
            "correlation_id": exec_result["correlation_id"],
            "active_version_id": ver.version_id,
            "active_version_label": ver.version_label,
            "config_hash": ver.config_hash,
            "provider": exec_result["provider"],
            "model_id": exec_result["model_id"],
            "requested_tools": exec_result["requested_tools"],
            "tool_calls": exec_result["tool_calls"],
            "receipt_ids": exec_result["receipt_ids"],
            "authoritative_receipts": exec_result["authoritative_receipts"],
            "token_usage": exec_result["token_usage"],
            "duration_ms": exec_result["duration_ms"],
        },
    }
