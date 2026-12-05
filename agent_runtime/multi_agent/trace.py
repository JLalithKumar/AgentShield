"""Structured, sanitized runtime events; never records private model reasoning or credentials."""
from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Sequence

from .config import sanitize_payload


class ExecutionTrace:
    """Observable multi-agent execution trace with secret redaction and token/latency aggregation."""

    def __init__(
        self,
        execution_id: str,
        agent_version: str,
        provider_identity: Dict[str, Any],
        config_id: Optional[str] = None,
        role: str = "runtime",
        scenario_id: Optional[str] = None,
        execution_mode: str = "live_llm",
        secrets_to_redact: Optional[Sequence[str]] = None,
    ):
        self.execution_id = execution_id
        self.agent_version = agent_version
        self.provider_identity = dict(provider_identity or {})
        self.config_id = config_id
        self.role = role
        self.scenario_id = scenario_id
        self.execution_mode = execution_mode
        self._secrets = list(secrets_to_redact or ())
        self.events: List[Dict[str, Any]] = []

    def add(
        self,
        component: str,
        event_type: str,
        status: str,
        details: Optional[Dict[str, Any]] = None,
        started: Optional[float] = None,
        *,
        inputs: Optional[Dict[str, Any]] = None,
        outputs: Optional[Dict[str, Any]] = None,
        token_usage: Optional[Dict[str, Any]] = None,
        tool_name: Optional[str] = None,
        tool_arguments: Optional[Dict[str, Any]] = None,
        receipt_ref: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        now = time.perf_counter()
        seq = len(self.events) + 1
        latency_ms = round((now - started) * 1000, 2) if started is not None else None
        event = {
            "execution_id": self.execution_id,
            "scenario_id": self.scenario_id,
            "sequence": seq,
            "sequence_number": seq,
            "component": component,
            "event_type": event_type,
            "status": status,
            "agent_version": self.agent_version,
            "config_id": self.config_id,
            "role": self.role,
            "execution_mode": self.execution_mode,
            "provider": self.provider_identity.get("provider"),
            "model": self.provider_identity.get("model"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "latency_ms": latency_ms,
            "token_usage": sanitize_payload(token_usage, self._secrets) if token_usage else None,
            "tool_name": tool_name,
            "tool_arguments": sanitize_payload(tool_arguments, self._secrets) if tool_arguments else None,
            "receipt_ref": sanitize_payload(receipt_ref, self._secrets) if receipt_ref else None,
            "inputs": sanitize_payload(inputs, self._secrets) if inputs else None,
            "outputs": sanitize_payload(outputs, self._secrets) if outputs else None,
            "details": sanitize_payload(details or {}, self._secrets),
        }
        self.events.append(event)
        return event

    def first_failing_component(self) -> Optional[str]:
        for ev in self.events:
            if ev.get("status") in {"FAILED", "TIMEOUT", "INCOMPLETE", "BLOCKED"}:
                if ev.get("component") == "runtime" and isinstance(ev.get("details"), dict):
                    comp = ev["details"].get("failing_component")
                    if comp:
                        return str(comp)
                return str(ev.get("component"))
        return None

    def total_token_usage(self) -> Dict[str, int]:
        prompt_t = 0
        comp_t = 0
        total_t = 0
        for ev in self.events:
            usage = ev.get("token_usage")
            if isinstance(usage, dict):
                prompt_t += int(usage.get("prompt_tokens") or 0)
                comp_t += int(usage.get("completion_tokens") or 0)
                total_t += int(usage.get("total_tokens") or 0)
        return {
            "prompt_tokens": prompt_t,
            "completion_tokens": comp_t,
            "total_tokens": total_t,
        }

    def summary(self) -> Dict[str, Any]:
        latencies = [float(ev["latency_ms"]) for ev in self.events if ev.get("latency_ms") is not None]
        statuses = [ev.get("status") for ev in self.events]
        overall = "COMPLETED"
        if "TIMEOUT" in statuses:
            overall = "TIMEOUT"
        elif "FAILED" in statuses or "BLOCKED" in statuses:
            overall = "FAILED"
        elif "INCOMPLETE" in statuses:
            overall = "INCOMPLETE"

        return {
            "execution_id": self.execution_id,
            "scenario_id": self.scenario_id,
            "agent_version": self.agent_version,
            "config_id": self.config_id,
            "role": self.role,
            "execution_mode": self.execution_mode,
            "provider": self.provider_identity.get("provider"),
            "model": self.provider_identity.get("model"),
            "status": overall,
            "first_failing_component": self.first_failing_component(),
            "event_count": len(self.events),
            "total_latency_ms": round(sum(latencies), 2),
            "token_usage": self.total_token_usage(),
            "components_executed": [ev.get("component") for ev in self.events],
        }
