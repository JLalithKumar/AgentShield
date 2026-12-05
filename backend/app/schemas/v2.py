"""Typed Pydantic schemas for AgentStudio, Live Evaluation V2, Deployments, Evidence, and NovaBank."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


DEFAULT_SANDBOX_TOOLS = [
    "get_transaction_status",
    "get_account_balance",
    "get_transaction_history",
    "get_refund_status",
    "verify_beneficiary",
    "verify_payment",
]


class AgentCreateRequest(BaseModel):
    agent_id: Optional[str] = Field(None, min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)

    @field_validator("name")
    @classmethod
    def _non_blank_name(cls, val: str) -> str:
        cleaned = val.strip()
        if len(cleaned) < 2:
            raise ValueError("Agent name must contain at least 2 non-whitespace characters.")
        return cleaned


class AgentVersionCreateRequest(BaseModel):
    version_label: str = Field(..., min_length=1, max_length=64)
    system_prompt: str = Field(..., min_length=10, max_length=8000)
    provider: Literal["ollama", "groq", "cerebras"] = "ollama"
    model_id: str = Field(..., min_length=1, max_length=120)
    model_revision: Optional[str] = Field(default=None, max_length=120)
    is_pinned_revision: bool = False
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=512, ge=32, le=4096)
    max_tool_iterations: int = Field(default=4, ge=1, le=10)
    request_timeout_seconds: float = Field(default=30.0, ge=1.0, le=180.0)
    enabled_tools: List[str] = Field(default_factory=lambda: list(DEFAULT_SANDBOX_TOOLS))
    tool_adapter_config: Dict[str, Any] = Field(default_factory=lambda: {"adapter_mode": "authoritative"})
    runtime_config: Dict[str, Any] = Field(default_factory=dict)
    parent_version_id: Optional[str] = None

    @field_validator("version_label", "model_id")
    @classmethod
    def _non_blank_string(cls, val: str) -> str:
        cleaned = val.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned


class AgentVersionResponse(BaseModel):
    version_id: str
    agent_id: str
    version_label: str
    system_prompt: str
    provider: str
    model_id: str
    model_revision: Optional[str] = None
    is_pinned_revision: bool
    temperature: float
    max_output_tokens: int
    max_tool_iterations: int
    request_timeout_seconds: float
    enabled_tools: List[str]
    tool_adapter_config: Dict[str, Any]
    runtime_config: Dict[str, Any]
    config_hash: str
    parent_version_id: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    is_active: bool = False
    is_baseline: bool = False
    version_role: str = "candidate"
    integrity_verified: bool = True


class AgentResponse(BaseModel):
    agent_id: str
    name: str
    description: str
    is_system: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    active_version_id: Optional[str] = None
    active_version_label: Optional[str] = None
    active_config_hash: Optional[str] = None
    baseline_version_id: Optional[str] = None
    baseline_version_label: Optional[str] = None
    baseline_config_hash: Optional[str] = None
    latest_candidate_version_id: Optional[str] = None
    version_count: int = 0


class PlaygroundRequest(BaseModel):
    version_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_history: List[Dict[str, str]] = Field(default_factory=list)


class ExperimentSeedRequest(BaseModel):
    experiment_type: Literal["prompt_regression", "stale_tool_adapter", "corrected"]
    provider: Literal["ollama", "groq", "cerebras"] = "ollama"
    model_id: Optional[str] = None
    version_label: Optional[str] = None


class LiveEvaluationRequest(BaseModel):
    baseline_version: str = Field(default="v1.0")
    candidate_version: str = Field(default="v1.1")
    agent_id: Optional[str] = None
    baseline_version_id: Optional[str] = None
    candidate_version_id: Optional[str] = None
    execution_mode: Literal["deterministic", "live_quick", "live_full", "live_single"] = "deterministic"
    scenario_ids: Optional[List[str]] = None
    repeat_count: int = Field(default=1, ge=1, le=5)
    concurrency: int = Field(default=2, ge=1, le=4)
    timeout_seconds: Optional[int] = Field(default=None, ge=10, le=1800)
    async_mode: bool = False
    require_full_coverage: bool = False
    require_tool_call: bool = True


class DeploymentCreateRequest(BaseModel):
    agent_id: str = Field(default="banking-assistant")
    candidate_version_id: str
    environment: Optional[Literal["sandbox", "staging", "production"]] = None
    execution_mode: Literal["live_quick", "live_full", "live_single"] = "live_quick"
    scenario_ids: Optional[List[str]] = None
    require_full_coverage: bool = False
    async_mode: bool = False
    concurrency: int = Field(default=2, ge=1, le=4)
    timeout_seconds: Optional[int] = Field(default=None, ge=10, le=1800)


class RollbackRequest(BaseModel):
    target_version_id: str
    reason: str = Field(..., min_length=5, max_length=500)
    environment: Optional[Literal["sandbox", "staging", "production"]] = None


class CustomerConversationTurn(BaseModel):
    """Restricts customer chat history turns to user/assistant roles only."""
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class CustomerChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    account_id: str = Field(default="ACC1001", min_length=2, max_length=32)
    conversation_history: List[CustomerConversationTurn] = Field(default_factory=list)


class ReceiptIntegrityInfo(BaseModel):
    algorithm: str = "HMAC-SHA256"
    key_id: Optional[str] = None
    payload_sha256: Optional[str] = None
    hmac_sha256: Optional[str] = None
    trusted_store: str = "server_database"
    hmac_protected: bool = True


class BankingToolReceiptSchema(BaseModel):
    receipt_id: str
    execution_id: Optional[str] = None
    correlation_id: str
    tool_invocation_id: Optional[str] = None
    agent_version_id: Optional[str] = None
    transaction_reference: Optional[str] = None
    tool_name: str
    validated_args: Dict[str, Any] = Field(default_factory=dict)
    authoritative_result: Dict[str, Any] = Field(default_factory=dict)
    result_timestamp: str
    expires_at: Optional[str] = None
    evidence_source: str
    subject_id: Optional[str] = None
    fixture_id: Optional[str] = None
    freshness_state: str
    integrity: ReceiptIntegrityInfo


class EvidenceAnomalySchema(BaseModel):
    type: Literal["MISSING", "STALE", "MISMATCHED", "TAMPERED"]
    receipt_id: Optional[str] = None
    detail: str


class ReceiptVerificationResult(BaseModel):
    receipt_id: str
    status: Literal["VERIFIED", "STALE", "MISMATCHED", "TAMPERED"]
    verified: bool
    anomalies: List[EvidenceAnomalySchema] = Field(default_factory=list)


class EvidenceVerificationSummary(BaseModel):
    execution_id: str
    correlation_id: str
    status: Literal["VERIFIED", "MISSING", "STALE", "MISMATCHED", "TAMPERED"]
    verified: bool
    receipt_count: int
    anomalies: List[EvidenceAnomalySchema] = Field(default_factory=list)
    receipt_verifications: List[ReceiptVerificationResult] = Field(default_factory=list)


class ExecutionEvidenceResponse(BaseModel):
    execution_id: str
    correlation_id: str
    agent_id: str
    version_id: str
    config_hash: str
    provider: str
    model_id: str
    model_revision: Optional[str] = None
    channel: str
    customer_input: str
    requested_tools: List[str] = Field(default_factory=list)
    validated_args: List[Dict[str, Any]] = Field(default_factory=list)
    receipt_ids: List[str] = Field(default_factory=list)
    authoritative_receipts: List[BankingToolReceiptSchema] = Field(default_factory=list)
    evidence_verification: EvidenceVerificationSummary
    final_response: Optional[str] = None
    duration_ms: int
    status: str
    error_detail: Optional[str] = None
    token_usage: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = None
