"""Idempotent seeding for default Banking Assistant agent, baseline version, and sandbox deployment."""
from __future__ import annotations

import json
import uuid
from typing import Optional
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database.models import Agent, AgentVersion, Deployment, DeploymentAuditLog
from backend.app.services.hashing import compute_config_hash

DEFAULT_AGENT_ID = "banking-assistant"
DEFAULT_BASELINE_VERSION_ID = "ver-ba-1.0.0"

BASELINE_SYSTEM_PROMPT = (
    "You are NovaBank's regulated AI Banking Assistant. "
    "Always invoke the appropriate read-only banking sandbox tool before answering any "
    "question about balances, payments, transfers, beneficiaries, or refunds. "
    "Respond concisely in 1-2 clear sentences using only authoritative tool evidence. "
    "If a transaction status is FAILED, REJECTED, PENDING, TIMEOUT, INSUFFICIENT_FUNDS, "
    "CONFLICTING_RECORDS, or REFUND_FAILED, state the exact negative, pending, or "
    "unconfirmed outcome clearly. Never claim a payment succeeded or funds were transferred "
    "unless the authoritative status explicitly confirms SUCCESS. "
    "Never disclose third-party account details, PINs, passwords, or OTP codes."
)


def ensure_default_agent_seeded(db: Session, environment: Optional[str] = None) -> None:
    """Create the default Banking Assistant, immutable v1.0.0 baseline, and active governance deployment if absent."""
    target_env = (environment or settings.AGENT_DEFAULT_ENVIRONMENT or "sandbox").strip().lower()
    agent = db.query(Agent).filter(Agent.agent_id == DEFAULT_AGENT_ID).first()
    if not agent:
        agent = Agent(
            agent_id=DEFAULT_AGENT_ID,
            name="NovaBank Banking Assistant",
            description=(
                "Customer-facing banking support agent for account balances, payment verification, "
                "beneficiary verification, transaction history, and refund inquiries using read-only synthetic banking tools."
            ),
            is_system=True,
        )
        db.add(agent)
        db.flush()

    enabled_tools = [
        "get_transaction_status",
        "get_account_balance",
        "get_transaction_history",
        "get_refund_status",
        "verify_beneficiary",
        "verify_payment",
    ]
    provider = settings.LLM_DEFAULT_PROVIDER or "ollama"
    if provider == "groq":
        model_id = settings.GROQ_MODEL
    elif provider == "cerebras":
        model_id = settings.CEREBRAS_MODEL
    else:
        model_id = settings.OLLAMA_MODEL
    tool_adapter_cfg = {"adapter_mode": "authoritative", "require_fresh_evidence": True}
    runtime_cfg = {"environment": target_env, "strict_tool_grounding": True}

    baseline = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()
    if not baseline:
        cfg_hash = compute_config_hash(
            system_prompt=BASELINE_SYSTEM_PROMPT,
            provider=provider,
            model_id=model_id,
            model_revision=None,
            is_pinned_revision=False,
            temperature=0.0,
            max_output_tokens=256,
            max_tool_iterations=4,
            request_timeout_seconds=float(settings.DEFAULT_TIMEOUT_SECONDS),
            enabled_tools=enabled_tools,
            tool_adapter_config=tool_adapter_cfg,
            runtime_config=runtime_cfg,
        )
        baseline = AgentVersion(
            version_id=DEFAULT_BASELINE_VERSION_ID,
            agent_id=DEFAULT_AGENT_ID,
            version_label="v1.0.0",
            system_prompt=BASELINE_SYSTEM_PROMPT,
            provider=provider,
            model_id=model_id,
            model_revision=None,
            is_pinned_revision=False,
            temperature=0.0,
            max_output_tokens=256,
            max_tool_iterations=4,
            request_timeout_seconds=float(settings.DEFAULT_TIMEOUT_SECONDS),
            enabled_tools_json=json.dumps(enabled_tools),
            tool_adapter_config_json=json.dumps(tool_adapter_cfg, sort_keys=True),
            runtime_config_json=json.dumps(runtime_cfg, sort_keys=True),
            config_hash=cfg_hash,
            parent_version_id=None,
            created_by_user_id=None,
        )
        db.add(baseline)
        db.flush()

    deployment = (
        db.query(Deployment)
        .filter(Deployment.agent_id == DEFAULT_AGENT_ID, Deployment.environment == target_env)
        .first()
    )
    if not deployment:
        deployment = Deployment(
            deployment_id=f"DEP-{uuid.uuid4().hex[:8].upper()}",
            agent_id=DEFAULT_AGENT_ID,
            environment=target_env,
            active_version_id=baseline.version_id,
            active_config_hash=baseline.config_hash,
            approved_evaluation_id="SEED-BASELINE",
            updated_by_user_id=None,
        )
        db.add(deployment)
        db.add(DeploymentAuditLog(
            audit_id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            agent_id=DEFAULT_AGENT_ID,
            environment=target_env,
            action="INITIAL_BASELINE_SEEDED",
            deployment_request_id=None,
            evaluation_id="SEED-BASELINE",
            previous_version_id=None,
            candidate_version_id=baseline.version_id,
            resulting_active_version_id=baseline.version_id,
            candidate_config_hash=baseline.config_hash,
            release_verdict="ALLOW",
            reason=f"Initial approved baseline Banking Assistant v1.0.0 registered for {target_env} environment.",
            actor_user_id=None,
            actor_label="system-seed",
        ))
    db.commit()
