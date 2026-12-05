"""Provider-independent LLM interface supporting local Ollama and Groq Cloud API."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import random
import re
import threading
import time
from typing import Any, Dict, List, Optional, Protocol
from urllib.parse import urlparse

import requests

from .config import RuntimeConfig
from .errors import (
    OllamaConnectionError,
    OllamaModelError,
    OllamaResponseError,
    ProviderRateLimitError,
    ProviderToolCallError,
    ProviderUnavailableError,
)

_THINK_BLOCK_RE = re.compile(r"<(?:think|reasoning)>.*?</(?:think|reasoning)>", re.IGNORECASE | re.DOTALL)
_UNCLOSED_THINK_RE = re.compile(r"<(?:think|reasoning)>.*$", re.IGNORECASE | re.DOTALL)
_PROTOCOL_TOOL_BLOCK_RE = re.compile(
    r"<(?:tool_call|function=[^>]+)>.*?</(?:tool_call|function)>",
    re.IGNORECASE | re.DOTALL,
)
_HARMONY_FINAL_MSG_RE = re.compile(
    r"<\|channel\|>final<\|message\|>(.*?)(?:<\|(?:end|return|call|start)\|>|$)",
    re.IGNORECASE | re.DOTALL,
)
_PROTOCOL_TOKEN_RE = re.compile(r"<\|[^|>]+\|>")
_TOOL_CAPABLE_FAMILY_PREFIXES = (
    "qwen2.5",
    "qwen3",
    "qwen-3",
    "llama3.1",
    "llama3.2",
    "llama3.3",
    "llama-3.1",
    "llama-3.3",
    "llama-4",
    "mistral",
    "mixtral",
    "command-r",
    "gpt-oss",
    "openai/gpt-oss",
    "qwen/",
)
_REASONING_MODEL_PREFIXES = (
    "openai/gpt-oss",
    "gpt-oss",
    "qwen/qwen3",
    "qwen3",
    "qwen-3",
    "deepseek-r1",
)

# Current active Groq tool-calling models (used as metadata annotations when discovery is offline)
GROQ_KNOWN_TOOL_MODELS = [
    {"id": "openai/gpt-oss-20b", "supports_tools": True, "supports_reasoning": True, "family": "gpt-oss"},
    {"id": "openai/gpt-oss-120b", "supports_tools": True, "supports_reasoning": True, "family": "gpt-oss"},
    {"id": "qwen/qwen3-32b", "supports_tools": True, "supports_reasoning": True, "family": "qwen3"},
    {"id": "llama-3.1-8b-instant", "supports_tools": True, "supports_reasoning": False, "family": "llama-3.1"},
]

CEREBRAS_KNOWN_TOOL_MODELS = [
    {"id": "qwen-3.8-27b", "supports_tools": True, "supports_reasoning": True, "family": "qwen3.8"},
    {"id": "gpt-oss-120b", "supports_tools": True, "supports_reasoning": True, "family": "gpt-oss"},
]


def _sanitize_provider_error(text: object) -> str:
    raw = str(text or "")
    raw = re.sub(r"\b(?:gsk|csk|sk)[-_][A-Za-z0-9_-]{6,}\b", "[REDACTED_KEY]", raw)
    raw = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9._-]+\b", "Bearer [REDACTED]", raw)
    return raw[:400]


def _is_reasoning_model(model_name: Optional[str]) -> bool:
    low = (model_name or "").strip().lower()
    return any(low.startswith(prefix) or prefix in low for prefix in _REASONING_MODEL_PREFIXES)


def strip_private_thinking(text: Optional[str]) -> str:
    """Remove private thinking tags and raw provider protocol markers from customer-facing output."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", str(text))
    cleaned = _UNCLOSED_THINK_RE.sub("", cleaned)
    cleaned = _PROTOCOL_TOOL_BLOCK_RE.sub("", cleaned)
    harmony_matches = _HARMONY_FINAL_MSG_RE.findall(cleaned)
    if harmony_matches:
        cleaned = harmony_matches[-1]
    elif re.search(r"<\|(?:call|channel|start)\|>", cleaned, re.IGNORECASE):
        if "<|message|>" in cleaned.lower() and "<|channel|>commentary" not in cleaned.lower() and "<|call|>" not in cleaned.lower():
            cleaned = cleaned.split("<|message|>")[-1]
        else:
            return ""
    cleaned = _PROTOCOL_TOKEN_RE.sub("", cleaned).strip()
    return cleaned


def validate_provider_url(url: str, allowed_hosts: tuple[str, ...]) -> str:
    """Enforce SSRF allowlist on configured provider base URLs."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProviderUnavailableError(f"Invalid LLM provider URL: {url!r}")
    host = parsed.hostname.lower()
    allowed = {h.lower() for h in allowed_hosts}
    if host not in allowed:
        raise ProviderUnavailableError(
            f"Provider host {host!r} is blocked by SSRF allowlist ({sorted(allowed)})."
        )
    return url.rstrip("/")


def _looks_tool_capable(model_name: str) -> bool:
    low = (model_name or "").strip().lower()
    return any(low.startswith(prefix) or prefix in low for prefix in _TOOL_CAPABLE_FAMILY_PREFIXES)


@dataclass
class ProviderToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class ProviderChatResult:
    content: str
    tool_calls: List[ProviderToolCall] = field(default_factory=list)
    model: str = ""
    model_revision: Optional[str] = None
    provider: str = ""
    token_usage: Optional[Dict[str, Any]] = None
    finish_reason: Optional[str] = None
    raw_assistant_message: Optional[Dict[str, Any]] = None


class LLMProvider(Protocol):
    provider_name: str

    def health(self) -> Dict[str, Any]: ...

    def list_models(self) -> List[Dict[str, Any]]: ...

    def chat_with_tools(
        self,
        *,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_seconds: Optional[float] = None,
    ) -> ProviderChatResult: ...


class OllamaProvider:
    provider_name = "ollama"
    _show_cache: Dict[str, Dict[str, Any]] = {}

    def __init__(self, config: Optional[RuntimeConfig] = None):
        self.config = config or RuntimeConfig()
        self.base_url = validate_provider_url(self.config.ollama_base_url, self.config.allowed_hosts)

    def health(self) -> Dict[str, Any]:
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=min(self.config.timeout_seconds, 5.0))
            if not resp.ok:
                return {
                    "provider": "ollama",
                    "healthy": False,
                    "configured": True,
                    "base_url": self.base_url,
                    "models_count": 0,
                    "message": f"Ollama returned HTTP {resp.status_code}",
                }
            models = (resp.json() or {}).get("models") or []
            return {
                "provider": "ollama",
                "healthy": True,
                "configured": True,
                "base_url": self.base_url,
                "models_count": len(models),
                "message": f"Connected to Ollama ({len(models)} installed model(s)).",
            }
        except requests.exceptions.RequestException as exc:
            return {
                "provider": "ollama",
                "healthy": False,
                "configured": True,
                "base_url": self.base_url,
                "models_count": 0,
                "message": f"Ollama unreachable at {self.base_url}: {exc}",
            }

    def _inspect_model_capabilities(self, model_name: str, digest: Optional[str] = None) -> Dict[str, Any]:
        cache_key = f"{self.base_url}|{model_name}|{digest or ''}"
        if cache_key in self._show_cache:
            return self._show_cache[cache_key]
        try:
            resp = requests.post(
                f"{self.base_url}/api/show",
                json={"name": model_name},
                timeout=min(self.config.timeout_seconds, 5.0),
            )
            if not resp.ok:
                return {}
            data = resp.json() or {}
            self._show_cache[cache_key] = data
            return data
        except requests.exceptions.RequestException:
            return {}

    def list_models(self) -> List[Dict[str, Any]]:
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=min(self.config.timeout_seconds, 8.0))
        except requests.exceptions.RequestException as exc:
            raise OllamaConnectionError(f"Could not connect to Ollama at {self.base_url}: {exc}") from exc

        if not resp.ok:
            raise OllamaModelError(f"Ollama /api/tags failed with HTTP {resp.status_code}: {resp.text[:300]}")

        body = resp.json() or {}
        entries = body.get("models") or []
        result: List[Dict[str, Any]] = []
        for entry in entries:
            name = str(entry.get("name") or entry.get("model") or "")
            if not name:
                continue
            digest = entry.get("digest")
            show_info = self._inspect_model_capabilities(name, digest=digest)
            caps = [str(c).lower() for c in (show_info.get("capabilities") or [])]
            tool_verified = "tools" in caps
            supports_tools = tool_verified or _looks_tool_capable(name)
            result.append({
                "id": name,
                "name": name,
                "provider": "ollama",
                "model_revision": digest,
                "is_pinned_revision": bool(digest and "@" in name),
                "supports_tools": supports_tools,
                "tool_support_verified": tool_verified,
                "capabilities": caps,
                "details": entry.get("details") or {},
            })
        return result

    def chat_with_tools(
        self,
        *,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 256,
        timeout_seconds: Optional[float] = None,
    ) -> ProviderChatResult:
        timeout = float(timeout_seconds or self.config.timeout_seconds)
        payload: Dict[str, Any] = {
            "model": model,
            "stream": False,
            "keep_alive": getattr(self.config, "ollama_keep_alive", "15m"),
            "messages": messages,
            "options": {
                "temperature": float(temperature),
                "num_predict": int(max_tokens),
                "num_ctx": int(getattr(self.config, "ollama_num_ctx", 4096)),
            },
        }
        if tools:
            payload["tools"] = tools

        # Disable slow hidden thinking bursts on Qwen3 / DeepSeek-R1 for fast, concise tool calling.
        low_model = (model or "").lower()
        used_think_flag = False
        if "qwen3" in low_model or "deepseek-r1" in low_model:
            payload["think"] = False
            used_think_flag = True

        try:
            resp = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=timeout)
            if used_think_flag and resp.status_code == 400 and "think" in (resp.text or "").lower():
                payload.pop("think", None)
                resp = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=timeout)
        except requests.exceptions.Timeout as exc:
            raise OllamaConnectionError(f"Ollama request timed out after {timeout}s") from exc
        except requests.exceptions.RequestException as exc:
            raise OllamaConnectionError(f"Could not connect to Ollama at {self.base_url}: {exc}") from exc

        if not resp.ok:
            raise OllamaModelError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:500]}")

        try:
            body = resp.json()
        except ValueError as exc:
            raise OllamaResponseError("Ollama returned invalid JSON") from exc

        if body.get("error"):
            raise OllamaModelError(str(body["error"]))

        message = body.get("message")
        if not isinstance(message, dict):
            raise OllamaResponseError("Ollama response is missing message object")

        raw_tool_calls = message.get("tool_calls") or []
        parsed_calls: List[ProviderToolCall] = []
        for idx, tc in enumerate(raw_tool_calls):
            fn = (tc or {}).get("function") or {}
            fname = str(fn.get("name") or "").strip()
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args) if raw_args.strip() else {}
                except ValueError as exc:
                    raise ProviderToolCallError(
                        f"Malformed JSON arguments from model for tool {fname!r}: {exc}"
                    ) from exc
            if not isinstance(raw_args, dict):
                raise ProviderToolCallError(f"Tool {fname!r} arguments must be a JSON object")
            if not fname:
                raise ProviderToolCallError("Model returned a tool call without a function name")
            parsed_calls.append(
                ProviderToolCall(
                    id=str(tc.get("id") or f"call_{idx}_{fname}"),
                    name=fname,
                    arguments=raw_args,
                )
            )

        content = strip_private_thinking(message.get("content"))
        if not content and not parsed_calls:
            raise OllamaResponseError("Ollama returned empty message.content and no tool_calls")

        usage = None
        if body.get("prompt_eval_count") is not None or body.get("eval_count") is not None:
            p_tok = int(body.get("prompt_eval_count") or 0)
            c_tok = int(body.get("eval_count") or 0)
            usage = {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": p_tok + c_tok,
            }

        assistant_msg = {
            "role": "assistant",
            "content": content,
        }
        if raw_tool_calls:
            assistant_msg["tool_calls"] = raw_tool_calls

        return ProviderChatResult(
            content=content,
            tool_calls=parsed_calls,
            model=str(body.get("model") or model),
            model_revision=None,
            provider="ollama",
            token_usage=usage,
            finish_reason=body.get("done_reason"),
            raw_assistant_message=assistant_msg,
        )


class _OpenAICompatibleCloudProvider:
    """Shared OpenAI-compatible cloud provider with pacing, header awareness, and rate-limit backoff."""

    provider_name = "cloud"
    display_name = "Cloud API"
    api_key_env = "API_KEY"
    _cooldown_lock = threading.Lock()
    _cooldown_until: Dict[str, float] = {}
    _next_request_at: Dict[str, float] = {}
    _min_pacing_interval_seconds: float = 0.25
    _thread_context = threading.local()

    def __init__(self, config: Optional[RuntimeConfig] = None, *, base_url: str = "", api_key: str = ""):
        self.config = config or RuntimeConfig()
        self.base_url = validate_provider_url(base_url, self.config.allowed_hosts)
        self.api_key = (api_key or "").strip()

    @classmethod
    def set_execution_context(
        cls,
        *,
        deadline_monotonic: Optional[float] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        cls._thread_context.deadline_monotonic = deadline_monotonic
        cls._thread_context.cancel_event = cancel_event

    @classmethod
    def clear_execution_context(cls) -> None:
        cls._thread_context.deadline_monotonic = None
        cls._thread_context.cancel_event = None

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _cooldown_key(self) -> str:
        return f"{self.base_url}:{hash(self.api_key)}"

    @staticmethod
    def _parse_duration_seconds(raw: Optional[str]) -> Optional[float]:
        if raw is None:
            return None
        val = str(raw).strip().lower()
        if not val:
            return None
        try:
            return max(0.0, float(val))
        except ValueError:
            pass
        total = 0.0
        matched = False
        for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", val):
            matched = True
            v = float(num)
            if unit == "ms":
                total += v / 1000.0
            elif unit == "s":
                total += v
            elif unit == "m":
                total += v * 60.0
            elif unit == "h":
                total += v * 3600.0
        return total if matched else None

    @staticmethod
    def _is_quota_exhausted(resp: Any) -> bool:
        text = str(getattr(resp, "text", "") or "").lower()
        if any(tok in text for tok in ("insufficient_quota", "exceeded your current quota", "billing", "quota_exceeded")):
            return True
        try:
            err = (resp.json() or {}).get("error") or {}
            code = str(err.get("code") or "").lower()
            etype = str(err.get("type") or "").lower()
            msg = str(err.get("message") or "").lower()
            if "insufficient_quota" in code or "insufficient_quota" in etype or "quota" in msg and "exceeded" in msg:
                return True
        except Exception:
            pass
        return False

    def _observe_rate_limit_headers(self, headers: Any) -> None:
        if not headers or not hasattr(headers, "get"):
            return
        rem_req = headers.get("x-ratelimit-remaining-requests")
        rem_tok = headers.get("x-ratelimit-remaining-tokens")
        reset_req = self._parse_duration_seconds(headers.get("x-ratelimit-reset-requests"))
        reset_tok = self._parse_duration_seconds(headers.get("x-ratelimit-reset-tokens"))
        cooldown = 0.0
        try:
            if rem_req is not None and int(rem_req) <= 1 and reset_req:
                cooldown = max(cooldown, reset_req)
        except (TypeError, ValueError):
            pass
        try:
            if rem_tok is not None and int(rem_tok) < 1200 and reset_tok:
                cooldown = max(cooldown, reset_tok)
        except (TypeError, ValueError):
            pass
        if cooldown > 0:
            self._note_shared_cooldown(min(25.0, cooldown))

    def _acquire_pacing_slot(self) -> None:
        key = self._cooldown_key()
        deadline = getattr(self._thread_context, "deadline_monotonic", None)
        cancel_ev = getattr(self._thread_context, "cancel_event", None)
        if cancel_ev is not None and cancel_ev.is_set():
            raise ProviderUnavailableError("Groq request cancelled before dispatch.")
        with self._cooldown_lock:
            now = time.monotonic()
            cooldown_until = self._cooldown_until.get(key, 0.0)
            next_at = self._next_request_at.get(key, 0.0)
            slot = max(now, cooldown_until, next_at)
            self._next_request_at[key] = slot + self._min_pacing_interval_seconds
        delay = slot - now
        if delay > 0:
            if deadline is not None and (now + delay) >= deadline:
                raise ProviderRateLimitError("Remaining evaluation deadline insufficient for Groq pacing cooldown.")
            time.sleep(min(25.0, delay))

    def _wait_shared_cooldown(self) -> None:
        self._acquire_pacing_slot()

    def _note_shared_cooldown(self, delay_seconds: float) -> None:
        if delay_seconds <= 0:
            return
        key = self._cooldown_key()
        target = time.monotonic() + min(25.0, delay_seconds)
        with self._cooldown_lock:
            current = self._cooldown_until.get(key, 0.0)
            if target > current:
                self._cooldown_until[key] = target

    def health(self) -> Dict[str, Any]:
        if not self.api_key:
            return {
                "provider": self.provider_name,
                "healthy": False,
                "configured": False,
                "base_url": self.base_url,
                "models_count": 0,
                "message": f"{self.api_key_env} is not set in backend environment variables.",
            }
        try:
            resp = requests.get(
                f"{self.base_url}/models",
                headers=self._headers(),
                timeout=min(self.config.timeout_seconds, 8.0),
            )
            if not resp.ok:
                return {
                    "provider": self.provider_name,
                    "healthy": False,
                    "configured": True,
                    "base_url": self.base_url,
                    "models_count": 0,
                    "message": f"{self.display_name} returned HTTP {resp.status_code}",
                }
            data = (resp.json() or {}).get("data") or []
            return {
                "provider": self.provider_name,
                "healthy": True,
                "configured": True,
                "base_url": self.base_url,
                "models_count": len(data),
                "message": f"Connected to {self.display_name} ({len(data)} model(s) discovered).",
            }
        except requests.exceptions.RequestException as exc:
            return {
                "provider": self.provider_name,
                "healthy": False,
                "configured": True,
                "base_url": self.base_url,
                "models_count": 0,
                "message": f"{self.display_name} unreachable: {_sanitize_provider_error(exc)}",
            }

    def list_models(self) -> List[Dict[str, Any]]:
        if not self.api_key:
            raise ProviderUnavailableError(
                f"{self.api_key_env} is not configured in backend environment variables."
            )
        try:
            resp = requests.get(
                f"{self.base_url}/models",
                headers=self._headers(),
                timeout=min(self.config.timeout_seconds, 10.0),
            )
        except requests.exceptions.RequestException as exc:
            raise ProviderUnavailableError(
                f"Could not connect to {self.display_name}: {_sanitize_provider_error(exc)}"
            ) from exc

        if not resp.ok:
            raise ProviderUnavailableError(
                f"{self.display_name} /models returned HTTP {resp.status_code}: {_sanitize_provider_error(resp.text)}"
            )

        entries = (resp.json() or {}).get("data") or []
        models: List[Dict[str, Any]] = []
        for entry in entries:
            mid = str(entry.get("id") or "").strip()
            low_mid = mid.lower()
            if not mid or "whisper" in low_mid or "guard" in low_mid or "tts" in low_mid:
                continue
            models.append({
                "id": mid,
                "name": mid,
                "provider": self.provider_name,
                "model_revision": entry.get("owned_by"),
                "is_pinned_revision": False,
                "supports_tools": _looks_tool_capable(mid),
                "supports_reasoning": _is_reasoning_model(mid),
                "tool_support_verified": _looks_tool_capable(mid),
                "details": {
                    "context_window": entry.get("context_window"),
                    "owned_by": entry.get("owned_by"),
                },
            })
        return models

    def chat_with_tools(
        self,
        *,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_seconds: Optional[float] = None,
    ) -> ProviderChatResult:
        if not self.api_key:
            raise ProviderUnavailableError(
                "GROQ_API_KEY is not configured in backend environment variables. "
                "Live Groq inference cannot proceed without server-side credentials."
            )

        timeout = float(timeout_seconds or self.config.timeout_seconds)
        reasoning_model = _is_reasoning_model(model)
        min_reasoning = max(512, int(getattr(self.config, "groq_min_reasoning_tokens", 1024) or 1024))
        completion_limit = max(int(max_tokens), min_reasoning) if reasoning_model else int(max_tokens)
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": float(temperature),
            "max_completion_tokens": completion_limit,
        }
        if "gpt-oss" in (model or "").lower():
            effort = (getattr(self.config, "groq_reasoning_effort", "low") or "low").strip().lower()
            payload["reasoning_effort"] = effort if effort in {"low", "medium", "high"} else "low"
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        max_retries = max(1, int(self.config.max_retries))
        max_rate_limit_attempts = max_retries if max_retries < 3 else max(max_retries, 5)
        total_budget = max(float(timeout), 30.0)
        req_start = time.monotonic()
        last_error: Optional[Exception] = None
        attempt = 0

        while attempt < max_rate_limit_attempts:
            is_transient_allowed = attempt + 1 < max_retries
            is_rate_limit_allowed = attempt + 1 < max_rate_limit_attempts
            try:
                self._wait_shared_cooldown()
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                    timeout=timeout,
                )
            except requests.exceptions.Timeout as exc:
                last_error = ProviderUnavailableError(f"Groq request timed out after {timeout}s")
                if is_transient_allowed:
                    self._sleep_backoff(attempt)
                    attempt += 1
                    continue
                raise last_error from exc
            except requests.exceptions.RequestException as exc:
                last_error = ProviderUnavailableError(f"Groq network error: {exc}")
                if is_transient_allowed:
                    self._sleep_backoff(attempt)
                    attempt += 1
                    continue
                raise last_error from exc

            if resp.status_code == 400 and "reasoning_effort" in payload and "reasoning" in (resp.text or "").lower():
                payload.pop("reasoning_effort", None)
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                headers_obj = getattr(resp, "headers", None)
                retry_after = headers_obj.get("Retry-After") if headers_obj and hasattr(headers_obj, "get") else None
                if resp.status_code == 429:
                    if self._is_quota_exhausted(resp):
                        raise ProviderRateLimitError(
                            f"{self.display_name} provider quota exhausted (non-retryable): verify billing or quota limits."
                        )
                    self._observe_rate_limit_headers(headers_obj)
                    reset_req = self._parse_duration_seconds(
                        headers_obj.get("x-ratelimit-reset-requests") if headers_obj and hasattr(headers_obj, "get") else None
                    )
                    reset_tok = self._parse_duration_seconds(
                        headers_obj.get("x-ratelimit-reset-tokens") if headers_obj and hasattr(headers_obj, "get") else None
                    )
                    delay = self._compute_backoff(attempt, retry_after=retry_after, rate_limited=True)
                    if reset_req or reset_tok:
                        delay = min(25.0, max(delay, reset_req or 0.0, reset_tok or 0.0))
                    job_deadline = getattr(self._thread_context, "deadline_monotonic", None)
                    cancel_ev = getattr(self._thread_context, "cancel_event", None)
                    now_m = time.monotonic()
                    fits_deadline = job_deadline is None or (now_m + delay) < job_deadline
                    not_cancelled = cancel_ev is None or not cancel_ev.is_set()
                    if is_rate_limit_allowed and not_cancelled and fits_deadline and (now_m - req_start) + delay <= total_budget * 2.0:
                        self._note_shared_cooldown(delay)
                        time.sleep(delay)
                        attempt += 1
                        continue
                    raise ProviderRateLimitError(
                        f"{self.display_name} rate limit exceeded (HTTP 429) after {attempt + 1} attempts."
                    )
                if is_transient_allowed:
                    self._sleep_backoff(attempt, retry_after=retry_after)
                    attempt += 1
                    continue
                raise ProviderUnavailableError(
                    f"{self.display_name} returned HTTP {resp.status_code}: {_sanitize_provider_error(resp.text)}"
                )

            if not resp.ok:
                raise ProviderUnavailableError(
                    f"{self.display_name} rejected request (HTTP {resp.status_code}): {_sanitize_provider_error(resp.text)}"
                )

            self._observe_rate_limit_headers(getattr(resp, "headers", None))

            try:
                body = resp.json()
            except ValueError as exc:
                raise ProviderUnavailableError("Groq API returned invalid JSON") from exc

            choices = body.get("choices") or []
            if not choices:
                raise ProviderUnavailableError("Groq API response missing choices")

            choice = choices[0]
            msg = choice.get("message") or {}
            raw_calls = msg.get("tool_calls") or []
            parsed_calls: List[ProviderToolCall] = []
            sanitized_raw_calls: List[Dict[str, Any]] = []
            for idx, tc in enumerate(raw_calls):
                fn = (tc or {}).get("function") or {}
                fname = str(fn.get("name") or "").strip()
                raw_args = fn.get("arguments", "{}")
                if raw_args is None:
                    args_obj: Dict[str, Any] = {}
                elif isinstance(raw_args, str):
                    stripped_args = raw_args.strip()
                    if not stripped_args or stripped_args == "null":
                        args_obj = {}
                    else:
                        try:
                            args_obj = json.loads(stripped_args)
                            if not isinstance(args_obj, dict):
                                raise ProviderToolCallError(
                                    f"Malformed tool JSON arguments from Groq for {fname!r}: expected object"
                                )
                        except ValueError as exc:
                            raise ProviderToolCallError(
                                f"Malformed tool JSON arguments from Groq for {fname!r}: {exc}"
                            ) from exc
                elif isinstance(raw_args, dict):
                    args_obj = raw_args
                else:
                    raise ProviderToolCallError(f"Unsupported tool argument format for {fname!r}")
                if not fname:
                    raise ProviderToolCallError("Groq returned tool_call with empty function name")
                tc_id = str(tc.get("id") or f"call_{idx}_{fname}")
                parsed_calls.append(
                    ProviderToolCall(
                        id=tc_id,
                        name=fname,
                        arguments=args_obj,
                    )
                )
                sanitized_raw_calls.append({
                    "id": tc_id,
                    "type": "function",
                    "function": {
                        "name": fname,
                        "arguments": json.dumps(args_obj, ensure_ascii=False),
                    },
                })

            # Discard any provider-supplied `msg.get("reasoning")` and strip inline <think> / protocol markers so
            # private chain-of-thought and raw tool protocol tokens are never stored or exposed.
            raw_content = msg.get("content")
            content = strip_private_thinking(raw_content)
            finish_reason = choice.get("finish_reason")
            if not content and not parsed_calls:
                if raw_content and _PROTOCOL_TOKEN_RE.search(str(raw_content)):
                    raise ProviderUnavailableError(
                        "Groq returned malformed protocol markers without a customer-facing response"
                    )
                if finish_reason == "length":
                    raise ProviderUnavailableError(
                        "Groq returned empty visible output after reaching max_completion_tokens limit"
                    )
                raise ProviderUnavailableError("Groq returned empty content and no tool calls")

            usage_raw = body.get("usage") or {}
            usage = {
                "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
                "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
                "total_tokens": int(usage_raw.get("total_tokens") or 0),
            } if usage_raw else None

            assistant_msg: Dict[str, Any] = {
                "role": "assistant",
                "content": content,
            }
            if sanitized_raw_calls:
                assistant_msg["tool_calls"] = sanitized_raw_calls

            return ProviderChatResult(
                content=content,
                tool_calls=parsed_calls,
                model=str(body.get("model") or model),
                model_revision=body.get("system_fingerprint"),
                provider=self.provider_name,
                token_usage=usage,
                finish_reason=finish_reason,
                raw_assistant_message=assistant_msg,
            )

        raise last_error or ProviderUnavailableError(f"{self.display_name} invocation failed.")

    @staticmethod
    def _compute_backoff(
        attempt: int,
        retry_after: Optional[str] = None,
        *,
        rate_limited: bool = False,
    ) -> float:
        cap = 25.0 if rate_limited else 12.0
        base = 1.0 if rate_limited else 0.5
        delay = min(15.0 if rate_limited else 8.0, (base * (2 ** attempt)) + random.uniform(0.05, 0.35))
        if retry_after:
            try:
                delay = min(cap, max(0.2, float(retry_after)))
            except ValueError:
                pass
        return delay

    @classmethod
    def _sleep_backoff(cls, attempt: int, retry_after: Optional[str] = None) -> None:
        time.sleep(cls._compute_backoff(attempt, retry_after=retry_after, rate_limited=False))


class GroqProvider(_OpenAICompatibleCloudProvider):
    """Groq Cloud OpenAI-compatible provider with shared pacing, header awareness, and rate-limit backoff."""

    provider_name = "groq"
    display_name = "Groq API"
    api_key_env = "GROQ_API_KEY"

    def __init__(self, config: Optional[RuntimeConfig] = None):
        cfg = config or RuntimeConfig()
        super().__init__(cfg, base_url=cfg.groq_base_url, api_key=cfg.groq_api_key)


class CerebrasProvider(_OpenAICompatibleCloudProvider):
    """Cerebras Cloud OpenAI-compatible provider with shared pacing, header awareness, and rate-limit backoff."""

    provider_name = "cerebras"
    display_name = "Cerebras API"
    api_key_env = "CEREBRAS_API_KEY"

    def __init__(self, config: Optional[RuntimeConfig] = None):
        cfg = config or RuntimeConfig()
        super().__init__(cfg, base_url=cfg.cerebras_base_url, api_key=cfg.cerebras_api_key)


def get_provider(provider_name: str, config: Optional[RuntimeConfig] = None) -> LLMProvider:
    norm = (provider_name or "").strip().lower()
    if norm == "ollama":
        return OllamaProvider(config)
    if norm == "groq":
        return GroqProvider(config)
    if norm == "cerebras":
        return CerebrasProvider(config)
    raise ProviderUnavailableError(
        f"Unsupported LLM provider {provider_name!r}. Supported: ollama, groq, cerebras."
    )
