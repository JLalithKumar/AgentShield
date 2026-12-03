"""NovaBank customer-facing APIs strictly bound to the server-side approved agent."""
from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from typing import Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.banking.simulator import banking_simulator
from backend.app.core.config import settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.database.models import AgentVersion, Deployment, User
from backend.app.database.session import get_db
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_AGENT_ID, ensure_default_agent_seeded

chat_limiter = rate_limiter(
    action="customer_chat",
    max_requests=settings.RATE_LIMIT_CHAT_MAX,
    window_seconds=settings.RATE_LIMIT_CHAT_WINDOW_SECONDS,
)

router = APIRouter(prefix="/customer", tags=["NovaBank Customer Application"])


class StrictCustomerChatRequest(BaseModel):
    """Forbids any client-supplied version/model/prompt overrides so customers only reach approved agents."""
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    account_id: str = Field(default="ACC1001", min_length=2, max_length=32)
    conversation_history: List[Dict[str, str]] = Field(default_factory=list)


def _resolve_approved_version(db: Session) -> tuple[Deployment, AgentVersion]:
    ensure_default_agent_seeded(db)
    dep = (
        db.query(Deployment)
        .filter(Deployment.agent_id == DEFAULT_AGENT_ID, Deployment.environment == "sandbox")
        .first()
    )
    if not dep:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No active customer agent deployment.")
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
    if not ver or ver.config_hash != dep.active_config_hash:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Active deployment configuration integrity check failed.",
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
            "version_id": ver.version_id,
            "version_label": ver.version_label,
            "config_hash": ver.config_hash,
            "provider": ver.provider,
            "model_id": ver.model_id,
        },
    }


@router.post("/chat")
def customer_chat(
    req: StrictCustomerChatRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    _rate: None = Depends(chat_limiter),
    db: Session = Depends(get_db),
):
    """
    Execute real LLM customer chat strictly using the persisted approved agent configuration.
    Never returns fabricated responses if the configured LLM provider is unavailable.
    """
    response.headers["Cache-Control"] = "no-store, private"
    dep, ver = _resolve_approved_version(db)

    contextual_input = (
        f"{req.message.strip()}\n"
        f"[Authenticated NovaBank Session: Customer Aarav Sharma | Primary Account: {req.account_id.strip().upper()}]"
    )
    exec_result = execute_agent_version(
        db=db,
        version=ver,
        customer_input=contextual_input,
        channel="customer_chat",
        user_id=current_user.id,
        conversation_history=req.conversation_history,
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
        "active_version_id": ver.version_id,
        "active_version_label": ver.version_label,
        "config_hash": ver.config_hash,
        "execution_id": exec_result["execution_id"],
        "correlation_id": exec_result["correlation_id"],
        "provider": exec_result["provider"],
        "model_id": exec_result["model_id"],
        "duration_ms": exec_result["duration_ms"],
        "debug_trace": {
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
