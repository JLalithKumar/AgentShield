"""Live LLM provider adapter supporting Groq (cloud) and Ollama (local) with bounded retries,
structured tool calling, token usage tracking, and credential redaction.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional
import requests

from .config import MultiAgentConfig, redact_secrets, strip_chain_of_thought
from .errors import (
    MissingCredentialsError,
    ModelUnavailableError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    """Parse a JSON object from raw model text (stripping markdown fences if present)."""
    cleaned = strip_chain_of_thought(text or "")
    if not cleaned:
        return None
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
        elif cleaned.startswith("```json"):
            cleaned = cleaned[len("```json"):].strip().rstrip("`").strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except ValueError:
                return None
        return None


def _normalize_usage(raw_usage: Optional[Dict[str, Any]], provider: str, body: Dict[str, Any]) -> Dict[str, int]:
    """Normalize token usage across Groq/Cerebras (OpenAI) and Ollama responses."""
    if provider in {"groq", "cerebras"} and isinstance(raw_usage, dict):
        prompt_tokens = int(raw_usage.get("prompt_tokens") or 0)
        completion_tokens = int(raw_usage.get("completion_tokens") or 0)
        total_tokens = int(raw_usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        return {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        }
    if provider == "ollama":
        prompt_tokens = int(body.get("prompt_eval_count") or 0)
        completion_tokens = int(body.get("eval_count") or 0)
        return {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


class LLMProvider:
    """Provider adapter for Groq cloud and Ollama local LLM inference."""

    def __init__(self, config: MultiAgentConfig):
        self.config = config
        self.last_call_metadata: Dict[str, Any] = {}

    @property
    def identity(self) -> Dict[str, str]:
        return {"provider": self.config.provider, "model": self.config.model}

    def _sanitize(self, message: str) -> str:
        return redact_secrets(message, extra_secrets=[self.config.groq_api_key, self.config.cerebras_api_key])

    def check_availability(self) -> Dict[str, Any]:
        """Verify provider credentials / endpoint reachability and model availability."""
        cfg = self.config
        if cfg.provider in {"groq", "cerebras"}:
            api_key = cfg.cerebras_api_key if cfg.provider == "cerebras" else cfg.groq_api_key
            base_url = cfg.cerebras_base_url if cfg.provider == "cerebras" else cfg.groq_base_url
            env_name = "CEREBRAS_API_KEY" if cfg.provider == "cerebras" else "GROQ_API_KEY"
            label = "Cerebras" if cfg.provider == "cerebras" else "Groq"
            if not (api_key or "").strip():
                raise MissingCredentialsError(f"{env_name} is required when provider={cfg.provider}")
            try:
                resp = requests.get(
                    base_url.rstrip("/") + "/models",
                    headers={"Authorization": f"Bearer {api_key.strip()}"},
                    timeout=min(float(cfg.timeout_seconds), 10.0),
                )
            except requests.exceptions.Timeout as exc:
                raise ProviderTimeoutError(
                    self._sanitize(f"{cfg.provider} availability check timed out: {exc}")
                ) from exc
            except requests.exceptions.RequestException as exc:
                raise ProviderError(
                    self._sanitize(f"{cfg.provider} availability check failed: {exc}")
                ) from exc

            if resp.status_code in (401, 403):
                raise MissingCredentialsError(f"{label} rejected credentials (HTTP 401/403)")
            if resp.status_code == 429:
                raise ProviderRateLimitError(f"{label} rate limit reached during availability check")
            if not resp.ok:
                raise ProviderError(self._sanitize(f"{label} returned HTTP {resp.status_code}"))
            models = [m.get("id") for m in (resp.json().get("data") or []) if isinstance(m, dict)]
            if models and cfg.model not in models:
                raise ModelUnavailableError(f"{label} model {cfg.model!r} is not available")
            return {"available": True, "provider": cfg.provider, "model": cfg.model, "models_checked": len(models)}

        if cfg.provider == "ollama":
            try:
                resp = requests.get(
                    cfg.ollama_base_url.rstrip("/") + "/api/tags",
                    timeout=min(float(cfg.timeout_seconds), 10.0),
                )
            except requests.exceptions.Timeout as exc:
                raise ProviderTimeoutError(
                    self._sanitize(f"ollama availability check timed out: {exc}")
                ) from exc
            except requests.exceptions.RequestException as exc:
                raise ProviderError(
                    self._sanitize(f"Could not connect to Ollama at {cfg.ollama_base_url}: {exc}")
                ) from exc
            if not resp.ok:
                raise ProviderError(self._sanitize(f"Ollama returned HTTP {resp.status_code}"))
            models = [m.get("name") for m in (resp.json().get("models") or []) if isinstance(m, dict)]
            if cfg.model not in models and f"{cfg.model}:latest" not in models:
                raise ModelUnavailableError(
                    f"Ollama model {cfg.model!r} is not installed locally (found: {models})"
                )
            return {"available": True, "provider": "ollama", "model": cfg.model, "models_checked": len(models)}

        raise ProviderError(f"Unsupported LLM provider: {cfg.provider}")

    def _classify_http_error(self, response: requests.Response, provider: str) -> ProviderError:
        status_code = int(getattr(response, "status_code", 500) or 500)
        body_text = self._sanitize(str(getattr(response, "text", "") or "")[:300])
        lower = body_text.lower()
        if status_code in (401, 403):
            return MissingCredentialsError(f"{provider} authentication failed (HTTP {status_code})")
        if status_code == 429:
            return ProviderRateLimitError(f"{provider} rate limit exceeded (HTTP 429): {body_text}")
        if status_code == 404 or "model" in lower and ("not found" in lower or "does not exist" in lower):
            return ModelUnavailableError(f"{provider} model {self.config.model!r} unavailable: {body_text}")
        return ProviderError(f"{provider} returned HTTP {status_code}: {body_text}")

    def _post_with_retries(
        self,
        url: str,
        payload: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None,
    ) -> tuple[Dict[str, Any], int, float]:
        cfg = self.config
        max_attempts = max(1, int(cfg.max_retries) + 1)
        last_exc: Optional[ProviderError] = None
        started = time.perf_counter()

        for attempt in range(1, max_attempts + 1):
            try:
                response = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=cfg.timeout_seconds,
                )
            except requests.exceptions.Timeout as exc:
                last_exc = ProviderTimeoutError(
                    self._sanitize(f"{cfg.provider} request timed out after {cfg.timeout_seconds}s")
                )
                if attempt < max_attempts:
                    time.sleep(min(cfg.retry_backoff_seconds * attempt, 2.0))
                    continue
                raise last_exc from exc
            except requests.exceptions.RequestException as exc:
                last_exc = ProviderError(
                    self._sanitize(f"{cfg.provider} connection failed: {type(exc).__name__}: {exc}")
                )
                if attempt < max_attempts:
                    time.sleep(min(cfg.retry_backoff_seconds * attempt, 2.0))
                    continue
                raise last_exc from exc

            if not getattr(response, "ok", 200 <= getattr(response, "status_code", 200) < 300):
                err = self._classify_http_error(response, cfg.provider)
                retryable_status = getattr(response, "status_code", 0) in (429, 500, 502, 503, 504)
                if retryable_status and attempt < max_attempts:
                    retry_after = 0.0
                    try:
                        hdr = getattr(response, "headers", {}) or {}
                        if "Retry-After" in hdr:
                            retry_after = min(float(hdr["Retry-After"]), 2.0)
                    except (TypeError, ValueError):
                        retry_after = 0.0
                    time.sleep(retry_after or min(cfg.retry_backoff_seconds * attempt, 2.0))
                    last_exc = err
                    continue
                raise err

            try:
                body = response.json()
            except ValueError as exc:
                raise ProviderError(f"{cfg.provider} returned invalid JSON body") from exc

            if isinstance(body, dict) and body.get("error"):
                err_msg = self._sanitize(str(body["error"]))
                if "model" in err_msg.lower() and ("not found" in err_msg.lower() or "does not exist" in err_msg.lower()):
                    raise ModelUnavailableError(err_msg)
                raise ProviderError(f"{cfg.provider} error: {err_msg}")

            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            return body, attempt, latency_ms

        raise last_exc or ProviderError(f"{cfg.provider} inference failed")

    def _parse_tool_calls(self, raw_tool_calls: Any) -> List[Dict[str, Any]]:
        if not isinstance(raw_tool_calls, list):
            return []
        normalized: List[Dict[str, Any]] = []
        for idx, tc in enumerate(raw_tool_calls):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
            name = fn.get("name")
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args) if raw_args.strip() else {}
                except ValueError:
                    args = {"__malformed_arguments__": raw_args}
            elif isinstance(raw_args, dict):
                args = raw_args
            else:
                args = {"__malformed_arguments__": raw_args}
            normalized.append({
                "id": tc.get("id") or f"call_{idx + 1}",
                "name": str(name or "").strip(),
                "arguments": args,
            })
        return normalized

    def generate_with_tools(
        self,
        system_prompt: str,
        user_prompt: str,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Execute LLM inference supporting structured tool calls and JSON responses."""
        cfg = self.config
        use_tools = bool(tools) and cfg.use_native_tool_calling
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        if cfg.provider in {"groq", "cerebras"}:
            api_key = cfg.cerebras_api_key if cfg.provider == "cerebras" else cfg.groq_api_key
            base_url = cfg.cerebras_base_url if cfg.provider == "cerebras" else cfg.groq_base_url
            env_name = "CEREBRAS_API_KEY" if cfg.provider == "cerebras" else "GROQ_API_KEY"
            if not (api_key or "").strip():
                raise MissingCredentialsError(f"{env_name} is required when provider={cfg.provider}")
            url = base_url.rstrip("/") + "/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            }
            payload: Dict[str, Any] = {
                "model": cfg.model,
                "temperature": cfg.temperature,
                "max_completion_tokens": 1024 if ("gpt-oss" in (cfg.model or "").lower() or "qwen3" in (cfg.model or "").lower()) else 512,
                "messages": messages,
            }
            if "gpt-oss" in (cfg.model or "").lower():
                payload["reasoning_effort"] = "low"
            if use_tools:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"
            else:
                payload["response_format"] = {"type": "json_object"}

            try:
                body, attempts, latency_ms = self._post_with_retries(url, payload, headers=headers)
            except ProviderError as exc:
                # Some Groq models reject native tool calling or optional reasoning_effort hints; retry cleanly.
                if "reasoning_effort" in payload and "reasoning" in str(exc).lower():
                    payload.pop("reasoning_effort", None)
                    body, attempts, latency_ms = self._post_with_retries(url, payload, headers=headers)
                elif use_tools and "tool" in str(exc).lower():
                    fallback_payload: Dict[str, Any] = {
                        "model": cfg.model,
                        "temperature": cfg.temperature,
                        "max_completion_tokens": payload["max_completion_tokens"],
                        "response_format": {"type": "json_object"},
                        "messages": messages,
                    }
                    body, attempts, latency_ms = self._post_with_retries(url, fallback_payload, headers=headers)
                    use_tools = False
                else:
                    raise

            choices = body.get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                raise ProviderError("groq response missing choices")
            message = choices[0].get("message") or {}
            content = strip_chain_of_thought(str(message.get("content") or ""))
            tool_calls = self._parse_tool_calls(message.get("tool_calls"))
            usage = _normalize_usage(body.get("usage"), "groq", body)

        elif cfg.provider == "ollama":
            url = cfg.ollama_base_url.rstrip("/") + "/api/chat"
            payload = {
                "model": cfg.model,
                "stream": False,
                "think": False,
                "options": {"temperature": cfg.temperature},
                "messages": messages,
            }
            if use_tools:
                payload["tools"] = tools
            else:
                payload["format"] = "json"

            try:
                body, attempts, latency_ms = self._post_with_retries(url, payload)
            except ProviderError as exc:
                if use_tools and "tool" in str(exc).lower():
                    fallback_payload = {
                        "model": cfg.model,
                        "stream": False,
                        "think": False,
                        "format": "json",
                        "options": {"temperature": cfg.temperature},
                        "messages": messages,
                    }
                    body, attempts, latency_ms = self._post_with_retries(url, fallback_payload)
                    use_tools = False
                else:
                    raise

            message = body.get("message") or {}
            content = strip_chain_of_thought(str(message.get("content") or ""))
            tool_calls = self._parse_tool_calls(message.get("tool_calls"))
            usage = _normalize_usage(None, "ollama", body)

        else:
            raise ProviderError(f"Unsupported LLM provider: {cfg.provider}")

        content_json = _extract_json_object(content) if content else None
        result = {
            "tool_calls": tool_calls,
            "content_json": content_json,
            "raw_text": self._sanitize(content),
            "usage": usage,
            "latency_ms": latency_ms,
            "provider": cfg.provider,
            "model": cfg.model,
            "attempts": attempts,
            "tool_calling_mode": "native_tool_calls" if tool_calls else "json_object",
        }
        self.last_call_metadata = {
            "provider": cfg.provider,
            "model": cfg.model,
            "usage": usage,
            "latency_ms": latency_ms,
            "attempts": attempts,
            "tool_calling_mode": result["tool_calling_mode"],
        }
        return result

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        """Execute JSON-object inference (backwards-compatible entry point)."""
        outcome = self.generate_with_tools(system_prompt, user_prompt, tools=None)
        parsed = outcome.get("content_json")
        if not isinstance(parsed, dict):
            raise ProviderError(
                f"{self.config.provider} inference failed: model output was not a JSON object"
            )
        return parsed
