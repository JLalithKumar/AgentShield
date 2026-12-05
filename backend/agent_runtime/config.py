"""Runtime configuration; deterministic mode is the safe default for legacy benchmark calls."""
from dataclasses import dataclass, field
import os
from typing import Tuple


def _default_allowed_hosts() -> Tuple[str, ...]:
    base = ["localhost", "127.0.0.1", "host.docker.internal", "ollama", "api.groq.com", "api.cerebras.ai"]
    extra = os.getenv("LLM_ALLOWED_HOSTS", "")
    for item in extra.split(","):
        h = item.strip().lower()
        if h and h not in base:
            base.append(h)
    return tuple(base)


@dataclass(frozen=True)
class RuntimeConfig:
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    ollama_num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "15m")
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_reasoning_effort: str = os.getenv("GROQ_REASONING_EFFORT", "low").strip().lower()
    groq_min_reasoning_tokens: int = int(os.getenv("GROQ_MIN_REASONING_TOKENS", "1024"))
    cerebras_base_url: str = os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1")
    cerebras_model: str = os.getenv("CEREBRAS_MODEL", "qwen-3.8-27b")
    cerebras_api_key: str = os.getenv("CEREBRAS_API_KEY", "")
    timeout_seconds: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))
    temperature: float = float(os.getenv("OLLAMA_TEMPERATURE", "0"))
    max_retries: int = int(os.getenv("LLM_MAX_RETRIES", "4"))
    allowed_hosts: Tuple[str, ...] = field(default_factory=_default_allowed_hosts)
    live_enabled: bool = os.getenv(
        "AGENTSHIELD_LIVE_LLM", os.getenv("ENABLE_LIVE_LLM", "false")
    ).lower() == "true"
