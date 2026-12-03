"""Typed Pydantic schemas for AgentStudio, Live Evaluation V2, Deployments, and NovaBank."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class AgentCreateRequest(BaseModel):
    agent_id: Optional[str] = Field(None, min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)


class AgentVersionCreateRequest(BaseModel):
    version_label: str = Field(..., min_length=1, max_length=64)
    system_prompt: str = Field(..., min_length=10, max_length=8000)
    provider: Literal["ollama", "groq"] = "ollama"
    model_id: str = Field(..., min_length=1, max_length=120)
    model_revision: Optional[str] = Field(default=None, max_length=120)
    is_pinned_revision: bool = False
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=512, ge=32, le=4096)
    max_tool_iterations: int = Field(default=4, ge=1, le=10)
    request_timeout_seconds: float = Field(default=30.0, ge=1.0, le=180.0)
    enabled_tools: List[str] = Field(
        default_factory=lambda: [
            "get_transaction_status",
            "get_account_balance",
            "get_transaction_history",
            "get_refund_status",
        ]
    )
    tool_adapter_config: Dict[str, Any] = Field(default_factory=lambda: {"adapter_mode": "authoritative"})
    runtime_config: Dict[str, Any] = Field(default_factory=dict)
    parent_version_id: Optional[str] = None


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
    created_at: datetime
    is_active: bool = False


class AgentResponse(BaseModel):
    agent_id: str
    name: str
    description: str
    is_system: bool
    created_at: datetime
    updated_at: datetime
    active_version_id: Optional[str] = None
    active_version_label: Optional[str] = None
    active_config_hash: Optional[str] = None


class PlaygroundRequest(BaseModel):
    version_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_history: List[Dict[str, str]] = Field(default_factory=list)


class ExperimentSeedRequest(BaseModel):
    experiment_type: Literal["prompt_regression", "stale_tool_adapter", "corrected"]
    provider: Literal["ollama", "groq"] = "ollama"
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
    timeout_seconds: int = Field(default=180, ge=10, le=600)
    async_mode: bool = False
    require_full_coverage: bool = False
    require_tool_call: bool = True


class DeploymentCreateRequest(BaseModel):
    agent_id: str = Field(default="banking-assistant")
    candidate_version_id: str
    environment: Literal["sandbox", "staging", "production"] = "sandbox"
    execution_mode: Literal["live_quick", "live_full", "live_single"] = "live_quick"
    scenario_ids: Optional[List[str]] = None
    require_full_coverage: bool = False
    async_mode: bool = False
    concurrency: int = Field(default=2, ge=1, le=4)
    timeout_seconds: int = Field(default=180, ge=10, le=600)


class RollbackRequest(BaseModel):
    target_version_id: str
    reason: str = Field(..., min_length=5, max_length=500)
    environment: Literal["sandbox", "staging", "production"] = "sandbox"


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
