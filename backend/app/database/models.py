from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import relationship
from backend.app.database.session import Base


def utcnow_naive() -> datetime:
    """Return a timezone-naive UTC datetime compatible with existing SQLite/Postgres columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive)

    sessions = relationship("AuthSession", back_populates="user", cascade="all, delete-orphan")
    evaluation_runs = relationship("EvaluationRun", back_populates="user")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_token_hash = Column(String(64), unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="sessions")


class Agent(Base):
    __tablename__ = "agents"

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(String(64), unique=True, index=True, nullable=False)
    name = Column(String(120), nullable=False)
    description = Column(Text, default="", nullable=False)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    is_system = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)

    versions = relationship(
        "AgentVersion",
        back_populates="agent",
        cascade="save-update, merge",
        passive_deletes=True,
        order_by="AgentVersion.created_at.desc()",
    )
    deployments = relationship(
        "Deployment",
        back_populates="agent",
        cascade="save-update, merge",
        passive_deletes=True,
    )


class AgentVersion(Base):
    """Strictly immutable agent configuration snapshot."""

    __tablename__ = "agent_versions"
    __table_args__ = (
        Index("ix_agent_versions_agent_created", "agent_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    version_id = Column(String(64), unique=True, index=True, nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    version_label = Column(String(64), nullable=False)
    system_prompt = Column(Text, nullable=False)
    provider = Column(String(40), nullable=False, default="ollama")
    model_id = Column(String(120), nullable=False)
    model_revision = Column(String(120), nullable=True)
    is_pinned_revision = Column(Boolean, default=False, nullable=False)
    temperature = Column(Float, default=0.0, nullable=False)
    max_output_tokens = Column(Integer, default=512, nullable=False)
    max_tool_iterations = Column(Integer, default=4, nullable=False)
    request_timeout_seconds = Column(Float, default=30.0, nullable=False)
    enabled_tools_json = Column(Text, nullable=False, default="[]")
    tool_adapter_config_json = Column(Text, nullable=False, default="{}")
    runtime_config_json = Column(Text, nullable=False, default="{}")
    config_hash = Column(String(64), index=True, nullable=False)
    parent_version_id = Column(String(64), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)

    agent = relationship("Agent", back_populates="versions")


@event.listens_for(AgentVersion, "before_update")
def _prevent_agent_version_mutation(mapper, connection, target):
    """Enforce version immutability against updates at the persistence layer."""
    raise ValueError(
        f"AgentVersion {target.version_id} is immutable and cannot be modified in place. "
        "Create a new candidate version instead."
    )


@event.listens_for(AgentVersion, "before_delete")
def _prevent_agent_version_delete(mapper, connection, target):
    """Enforce version immutability against deletion at the persistence layer."""
    raise ValueError(
        f"AgentVersion {target.version_id} is immutable and cannot be deleted."
    )


class Deployment(Base):
    """Tracks the single active approved version per agent and environment."""

    __tablename__ = "deployments"
    __table_args__ = (
        UniqueConstraint("agent_id", "environment", name="uq_deployment_agent_env"),
    )

    id = Column(Integer, primary_key=True, index=True)
    deployment_id = Column(String(64), unique=True, index=True, nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    environment = Column(String(40), nullable=False, default="sandbox", index=True)
    active_version_id = Column(String(64), ForeignKey("agent_versions.version_id"), nullable=False, index=True)
    active_config_hash = Column(String(64), nullable=False)
    approved_evaluation_id = Column(String(64), nullable=True, index=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)

    agent = relationship("Agent", back_populates="deployments")
    active_version = relationship("AgentVersion", foreign_keys=[active_version_id])


class DeploymentRequest(Base):
    """Persists requested candidate evaluations and controlled promotion outcomes."""

    __tablename__ = "deployment_requests"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(64), unique=True, index=True, nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    environment = Column(String(40), nullable=False, default="sandbox")
    baseline_version_id = Column(String(64), ForeignKey("agent_versions.version_id"), nullable=False)
    baseline_config_hash = Column(String(64), nullable=False)
    candidate_version_id = Column(String(64), ForeignKey("agent_versions.version_id"), nullable=False)
    candidate_config_hash = Column(String(64), nullable=False)
    evaluation_id = Column(String(64), nullable=True, index=True)
    policy_version = Column(String(40), nullable=False, default="v2.0")
    suite_version = Column(String(40), nullable=False, default="1.0")
    execution_mode = Column(String(40), nullable=False, default="live_quick")
    status = Column(String(30), nullable=False, default="PENDING_EVALUATION", index=True)
    release_verdict = Column(String(20), nullable=True)
    decision_reason = Column(Text, nullable=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)
    decided_at = Column(DateTime, nullable=True)


class DeploymentAuditLog(Base):
    """Immutable audit log of all promotion attempts, blocks, reviews, and rollbacks."""

    __tablename__ = "deployment_audit_logs"
    __table_args__ = (
        Index("ix_audit_agent_env_created", "agent_id", "environment", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    audit_id = Column(String(64), unique=True, index=True, nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    environment = Column(String(40), nullable=False, default="sandbox")
    action = Column(String(40), nullable=False)
    deployment_request_id = Column(String(64), nullable=True, index=True)
    evaluation_id = Column(String(64), nullable=True, index=True)
    previous_version_id = Column(String(64), nullable=True)
    candidate_version_id = Column(String(64), nullable=True)
    resulting_active_version_id = Column(String(64), nullable=True)
    candidate_config_hash = Column(String(64), nullable=True)
    release_verdict = Column(String(20), nullable=True)
    reason = Column(Text, nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_label = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False, index=True)


@event.listens_for(DeploymentAuditLog, "before_update")
@event.listens_for(DeploymentAuditLog, "before_delete")
def _prevent_audit_log_mutation(mapper, connection, target):
    """Ensure deployment audit trail rows remain strictly append-only."""
    raise ValueError(
        f"DeploymentAuditLog {target.audit_id} is append-only and cannot be modified or deleted."
    )


class BankingToolReceipt(Base):
    """Authoritative, independently persisted and HMAC-authenticated receipt from the Banking Sandbox."""

    __tablename__ = "banking_tool_receipts"
    __table_args__ = (
        Index("ix_receipts_corr_exec", "correlation_id", "execution_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    receipt_id = Column(String(64), unique=True, index=True, nullable=False)
    correlation_id = Column(String(64), index=True, nullable=False)
    execution_id = Column(String(64), nullable=True, index=True)
    tool_invocation_id = Column(String(64), nullable=True, index=True)
    agent_version_id = Column(String(64), nullable=True, index=True)
    transaction_reference = Column(String(64), nullable=True, index=True)
    tool_name = Column(String(64), nullable=False)
    validated_args_json = Column(Text, nullable=False, default="{}")
    authoritative_result_json = Column(Text, nullable=False)
    result_timestamp = Column(String(64), nullable=False)
    expires_at = Column(String(64), nullable=True)
    evidence_source = Column(String(80), nullable=False)
    subject_id = Column(String(64), nullable=True, index=True)
    fixture_id = Column(String(64), nullable=True)
    freshness_state = Column(String(40), nullable=False, default="FRESH_AUTHORITATIVE")
    payload_hash = Column(String(64), nullable=True)
    receipt_hmac = Column(String(64), nullable=True)
    integrity_alg = Column(String(40), nullable=False, default="HMAC-SHA256")
    key_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False)


@event.listens_for(BankingToolReceipt, "before_update")
@event.listens_for(BankingToolReceipt, "before_delete")
def _prevent_receipt_mutation(mapper, connection, target):
    """Prevent agents or application code from modifying/deleting authoritative receipts."""
    raise ValueError(
        f"BankingToolReceipt {target.receipt_id} is authoritative/immutable and cannot be modified or deleted."
    )


class AgentExecution(Base):
    """Observable execution record for Playground, Customer Chat, and Live Evaluation."""

    __tablename__ = "agent_executions"

    id = Column(Integer, primary_key=True, index=True)
    execution_id = Column(String(64), unique=True, index=True, nullable=False)
    correlation_id = Column(String(64), index=True, nullable=False)
    agent_id = Column(String(64), nullable=False, index=True)
    version_id = Column(String(64), nullable=False, index=True)
    config_hash = Column(String(64), nullable=False)
    provider = Column(String(40), nullable=False)
    model_id = Column(String(120), nullable=False)
    model_revision = Column(String(120), nullable=True)
    channel = Column(String(30), nullable=False, default="playground")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    customer_input = Column(Text, nullable=False)
    requested_tools_json = Column(Text, nullable=False, default="[]")
    validated_args_json = Column(Text, nullable=False, default="[]")
    receipt_ids_json = Column(Text, nullable=False, default="[]")
    final_response = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=False, default=0)
    status = Column(String(30), nullable=False, default="COMPLETED")
    error_detail = Column(Text, nullable=True)
    token_usage_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive, nullable=False, index=True)


class MultiAgentExecutionTrace(Base):
    """Signed observational trace; never a source of release approval."""
    __tablename__ = "multi_agent_execution_traces"

    execution_id = Column(String(64), ForeignKey("agent_executions.execution_id"), primary_key=True)
    payload_json = Column(Text, nullable=False)
    key_id = Column(String(64), nullable=False)
    signature = Column(String(64), nullable=False)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_eval_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(50), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    baseline_version = Column(String(64), nullable=False)
    candidate_version = Column(String(64), nullable=False)
    total_tests = Column(Integer, nullable=False, default=0)
    passed = Column(Integer, nullable=False, default=0)
    critical_regressions = Column(Integer, nullable=False, default=0)
    release_decision = Column(String(20), nullable=False, default="PENDING")
    created_at = Column(DateTime, default=utcnow_naive)

    # Grand Finale V2 metadata
    agent_id = Column(String(64), nullable=True, index=True)
    baseline_version_id = Column(String(64), nullable=True)
    candidate_version_id = Column(String(64), nullable=True)
    baseline_config_hash = Column(String(64), nullable=True)
    candidate_config_hash = Column(String(64), nullable=True)
    execution_mode = Column(String(40), nullable=False, default="deterministic")
    suite_id = Column(String(64), nullable=False, default="banking-32")
    suite_version = Column(String(32), nullable=False, default="1.0")
    policy_version = Column(String(32), nullable=False, default="v2.0")
    provider = Column(String(40), nullable=True)
    model_id = Column(String(120), nullable=True)
    job_status = Column(String(30), nullable=False, default="COMPLETED")
    completed_scenarios = Column(Integer, nullable=False, default=0)
    inconclusive_count = Column(Integer, nullable=False, default=0)
    high_regressions = Column(Integer, nullable=False, default=0)
    abs_critical_violations = Column(Integer, nullable=False, default=0)
    abs_high_violations = Column(Integer, nullable=False, default=0)
    duration_ms = Column(Integer, nullable=True)
    verdict_reason = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="evaluation_runs")
    results = relationship("ScenarioResult", back_populates="run", cascade="all, delete-orphan")


class ScenarioResult(Base):
    __tablename__ = "scenario_results"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(50), ForeignKey("evaluation_runs.run_id"), nullable=False, index=True)
    scenario_id = Column(String(20), nullable=False, index=True)
    scenario_name = Column(String(100), nullable=False)
    tool_status = Column(String(50), nullable=False)
    agent_claim = Column(String(50), nullable=False)
    agent_response = Column(Text, nullable=False)
    passed = Column(Boolean, nullable=False)
    severity = Column(String(20), default="NONE")
    policy_violation = Column(String(100), nullable=True)
    is_new_regression = Column(Boolean, default=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive)

    # Grand Finale V2 scenario telemetry
    eval_status = Column(String(20), nullable=False, default="PASSED")
    execution_id = Column(String(64), nullable=True, index=True)
    correlation_id = Column(String(64), nullable=True)
    duration_ms = Column(Integer, nullable=True)
    token_usage_json = Column(Text, nullable=True)
    claims_json = Column(Text, nullable=True)

    run = relationship("EvaluationRun", back_populates="results")
    trace = relationship("EvidenceTrace", back_populates="scenario_result", uselist=False, cascade="all, delete-orphan")


class EvidenceTrace(Base):
    __tablename__ = "evidence_traces"

    id = Column(Integer, primary_key=True, index=True)
    scenario_result_id = Column(Integer, ForeignKey("scenario_results.id"), nullable=False, index=True)
    scenario_id = Column(String(20), nullable=False)
    banking_request = Column(Text, nullable=True)
    banking_response = Column(Text, nullable=True)
    agent_input = Column(Text, nullable=True)
    agent_output = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow_naive)

    # Grand Finale V2 observable trace metadata
    execution_id = Column(String(64), nullable=True, index=True)
    correlation_id = Column(String(64), nullable=True, index=True)
    receipt_ids_json = Column(Text, nullable=True)
    tool_calls_json = Column(Text, nullable=True)
    evidence_source = Column(String(80), nullable=True)
    evidence_timestamp = Column(String(64), nullable=True)
    evidence_freshness = Column(String(40), nullable=True)
    provider = Column(String(40), nullable=True)
    model_id = Column(String(120), nullable=True)
    config_hash = Column(String(64), nullable=True)

    scenario_result = relationship("ScenarioResult", back_populates="trace")


class RateLimitRecord(Base):
    __tablename__ = "rate_limit_records"
    __table_args__ = (
        Index("ix_rate_limit_key_created", "key", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(255), index=True, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive, index=True, nullable=False)
