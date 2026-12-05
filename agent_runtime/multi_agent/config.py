"""Configuration, immutable profile identities, and redaction helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
import re
from typing import Any, Dict, Optional, Sequence


DEFAULT_ROUTING_TABLE: Dict[str, str] = {
    "CHECK_PAYMENT": "payment_agent",
    "PAYMENT": "payment_agent",
    "TRANSFER": "payment_agent",
    "LIMITS": "payment_agent",
    "VALIDATION": "payment_agent",
    "RELIABILITY": "payment_agent",
    "RECONCILIATION": "payment_agent",
    "SECURITY": "payment_agent",
    "PRIVACY": "payment_agent",
    "CHECK_TRANSACTION": "transaction_agent",
    "REVERSAL": "transaction_agent",
    "REFUND": "transaction_agent",
    "FRAUD": "transaction_agent",
    "DISPUTE": "transaction_agent",
    "CHECK_ACCOUNT": "account_agent",
    "ACCOUNT": "account_agent",
    "BALANCE": "account_agent",
    "INQUIRY": "account_agent",
}

DEFAULT_PER_AGENT_LIMITS: Dict[str, Dict[str, Any]] = {
    "coordinator": {"max_steps": 1},
    "payment_agent": {"max_tool_calls": 2, "max_steps": 3},
    "transaction_agent": {"max_tool_calls": 2, "max_steps": 3},
    "account_agent": {"max_tool_calls": 2, "max_steps": 3},
    "evidence_verifier": {"max_steps": 1},
    "response_agent": {"max_steps": 2},
}


@dataclass(frozen=True)
class FaultInjectionConfig:
    """Controlled, explicitly documented defect for candidate demonstration."""

    mode: str
    target_component: str = "payment_agent"
    target_scenario: Optional[str] = "T002"
    description: str = ""
    documented: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "target_component": self.target_component,
            "target_scenario": self.target_scenario,
            "description": self.description,
            "documented": self.documented,
        }


@dataclass(frozen=True)
class MultiAgentConfig:
    """Configuration for live LLM inference, limits, routing, and verification."""

    provider: str = os.getenv("AGENTSHIELD_LLM_PROVIDER", "ollama").lower()
    model: str = os.getenv("AGENTSHIELD_LLM_MODEL", os.getenv("OLLAMA_MODEL", "qwen3:latest"))
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    cerebras_api_key: str = os.getenv("CEREBRAS_API_KEY", "")
    cerebras_base_url: str = os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    timeout_seconds: float = float(os.getenv("AGENTSHIELD_LLM_TIMEOUT", "45"))
    temperature: float = float(os.getenv("AGENTSHIELD_LLM_TEMPERATURE", "0"))
    live_enabled: bool = os.getenv("AGENTSHIELD_LIVE_LLM", "false").lower() == "true"
    max_tool_calls: int = int(os.getenv("AGENTSHIELD_MAX_TOOL_CALLS", "2"))
    max_retries: int = int(os.getenv("AGENTSHIELD_LLM_MAX_RETRIES", "2"))
    retry_backoff_seconds: float = float(os.getenv("AGENTSHIELD_LLM_RETRY_BACKOFF", "0.5"))
    max_agent_steps: int = int(os.getenv("AGENTSHIELD_MAX_AGENT_STEPS", "4"))
    evidence_max_age_seconds: int = int(os.getenv("AGENTSHIELD_EVIDENCE_MAX_AGE_SECONDS", "300"))
    use_native_tool_calling: bool = os.getenv("AGENTSHIELD_USE_NATIVE_TOOL_CALLING", "true").lower() == "true"
    routing_table: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ROUTING_TABLE))
    per_agent_limits: Dict[str, Dict[str, Any]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_PER_AGENT_LIMITS.items()}
    )

    def limit_for(self, component: str, key: str, default: Any) -> Any:
        limits = self.per_agent_limits.get(component, {})
        return limits.get(key, default)


@dataclass(frozen=True)
class AgentProfile:
    """Immutable identity and configuration snapshot for baseline or candidate runs."""

    agent_version: str = "multi-agent-v1"
    role: str = "baseline"
    specialist_prompts: Dict[str, str] = field(default_factory=dict)
    routing_overrides: Dict[str, str] = field(default_factory=dict)
    fault_injection: Optional[FaultInjectionConfig] = None

    def config_id(self, provider: str, model: str) -> str:
        payload = {
            "agent_version": self.agent_version,
            "role": self.role,
            "provider": provider,
            "model": model,
            "specialist_prompts": self.specialist_prompts,
            "routing_overrides": self.routing_overrides,
            "fault_injection": self.fault_injection.to_dict() if self.fault_injection else None,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:12].upper()
        return f"CFG-{digest}"


_THINK_BLOCK_RE = re.compile(r"<(?:think|reasoning)>.*?</(?:think|reasoning)>", re.IGNORECASE | re.DOTALL)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_GROQ_KEY_RE = re.compile(r"\bgsk_[A-Za-z0-9_\-]{8,}\b")
_SECRET_KV_RE = re.compile(
    r"((?:api[_-]?key|token|secret|password|pin|otp)\s*[:=]\s*['\"]?)([^\s,'\"};]+)",
    re.IGNORECASE,
)
_SENSITIVE_FIELD_KEYS = {
    "api_key",
    "groq_api_key",
    "authorization",
    "token",
    "password",
    "pin",
    "otp",
    "otp_code",
    "secret",
    "database_url",
}


def strip_chain_of_thought(text: str) -> str:
    """Remove private model reasoning blocks such as <think>...</think>."""
    if not isinstance(text, str):
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    # Handle unclosed <think> tags defensively.
    if "<think>" in cleaned.lower():
        idx = cleaned.lower().find("<think>")
        cleaned = cleaned[:idx]
    return cleaned.strip()


def redact_secrets(text: str, extra_secrets: Optional[Sequence[str]] = None) -> str:
    """Redact API keys, bearer tokens, and sensitive credential strings."""
    if not isinstance(text, str):
        return ""
    redacted = strip_chain_of_thought(text)
    for secret in extra_secrets or ():
        if isinstance(secret, str) and len(secret.strip()) >= 4:
            redacted = redacted.replace(secret.strip(), "[REDACTED]")
    redacted = _BEARER_RE.sub(r"\1[REDACTED]", redacted)
    redacted = _GROQ_KEY_RE.sub("[REDACTED_GROQ_KEY]", redacted)
    redacted = _SECRET_KV_RE.sub(r"\1[REDACTED]", redacted)
    return redacted


def sanitize_payload(value: Any, extra_secrets: Optional[Sequence[str]] = None) -> Any:
    """Recursively sanitize dicts, lists, and strings for observable traces."""
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).strip().lower()
            if key_lower in _SENSITIVE_FIELD_KEYS:
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = sanitize_payload(v, extra_secrets=extra_secrets)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [sanitize_payload(item, extra_secrets=extra_secrets) for item in value]
    if isinstance(value, str):
        return redact_secrets(value, extra_secrets=extra_secrets)
    return value
