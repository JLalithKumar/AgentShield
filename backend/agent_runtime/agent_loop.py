"""Bounded structured tool-calling loop for live AI banking agents."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from .errors import AgentRuntimeError, ProviderToolCallError
from .providers import LLMProvider, ProviderChatResult, get_provider


ToolExecutorFn = Callable[[str, Dict[str, Any], str], Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]]


@dataclass
class AgentLoopResult:
    execution_id: str
    correlation_id: str
    status: str  # COMPLETED, FAILED, ERROR, MAX_ITERATIONS_EXCEEDED
    response: str
    provider: str
    model_id: str
    model_revision: Optional[str] = None
    requested_tools: List[str] = field(default_factory=list)
    validated_args: List[Dict[str, Any]] = field(default_factory=list)
    tool_calls_detail: List[Dict[str, Any]] = field(default_factory=list)
    receipt_ids: List[str] = field(default_factory=list)
    authoritative_receipts: List[Dict[str, Any]] = field(default_factory=list)
    agent_visible_results: List[Dict[str, Any]] = field(default_factory=list)
    duration_ms: int = 0
    token_usage: Optional[Dict[str, Any]] = None
    error_detail: Optional[str] = None
    iterations: int = 0


def _merge_usage(acc: Optional[Dict[str, int]], step: Optional[Dict[str, Any]]) -> Optional[Dict[str, int]]:
    if not step:
        return acc
    base = acc or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    return {
        "prompt_tokens": base["prompt_tokens"] + int(step.get("prompt_tokens") or 0),
        "completion_tokens": base["completion_tokens"] + int(step.get("completion_tokens") or 0),
        "total_tokens": base["total_tokens"] + int(step.get("total_tokens") or 0),
    }


def run_bounded_tool_loop(
    *,
    system_prompt: str,
    user_message: str,
    provider_name: str,
    model_id: str,
    tool_schemas: List[Dict[str, Any]],
    tool_executor: ToolExecutorFn,
    temperature: float = 0.0,
    max_output_tokens: int = 512,
    max_tool_iterations: int = 4,
    request_timeout_seconds: float = 30.0,
    conversation_history: Optional[List[Dict[str, Any]]] = None,
    provider_instance: Optional[LLMProvider] = None,
    execution_id: Optional[str] = None,
) -> AgentLoopResult:
    """
    Execute a bounded LLM -> tool-call -> sandbox receipt -> LLM response cycle.
    Never uses keyword routing or fabricates responses when the provider fails.
    """
    execution_id = execution_id or f"EXE-{uuid.uuid4().hex[:10].upper()}"
    correlation_id = f"CORR-{uuid.uuid4().hex[:10].upper()}"
    t_start = time.perf_counter()

    max_iters = max(1, min(int(max_tool_iterations or 4), 10))
    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for item in (conversation_history or []):
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_message})

    requested_tools: List[str] = []
    validated_args_list: List[Dict[str, Any]] = []
    tool_calls_detail: List[Dict[str, Any]] = []
    receipt_ids: List[str] = []
    authoritative_receipts: List[Dict[str, Any]] = []
    agent_visible_results: List[Dict[str, Any]] = []
    token_usage: Optional[Dict[str, int]] = None
    model_revision: Optional[str] = None
    actual_model = model_id

    try:
        provider = provider_instance or get_provider(provider_name)
    except AgentRuntimeError as exc:
        return AgentLoopResult(
            execution_id=execution_id,
            correlation_id=correlation_id,
            status="FAILED",
            response="",
            provider=provider_name,
            model_id=model_id,
            duration_ms=int((time.perf_counter() - t_start) * 1000),
            error_detail=str(exc),
        )

    for iteration in range(1, max_iters + 1):
        try:
            step: ProviderChatResult = provider.chat_with_tools(
                model=model_id,
                messages=messages,
                tools=tool_schemas if tool_schemas else None,
                temperature=temperature,
                max_tokens=max_output_tokens,
                timeout_seconds=request_timeout_seconds,
            )
        except AgentRuntimeError as exc:
            return AgentLoopResult(
                execution_id=execution_id,
                correlation_id=correlation_id,
                status="FAILED",
                response="",
                provider=provider_name,
                model_id=actual_model,
                model_revision=model_revision,
                requested_tools=requested_tools,
                validated_args=validated_args_list,
                tool_calls_detail=tool_calls_detail,
                receipt_ids=receipt_ids,
                authoritative_receipts=authoritative_receipts,
                agent_visible_results=agent_visible_results,
                duration_ms=int((time.perf_counter() - t_start) * 1000),
                token_usage=token_usage,
                error_detail=str(exc),
                iterations=iteration,
            )

        actual_model = step.model or model_id
        if step.model_revision:
            model_revision = step.model_revision
        token_usage = _merge_usage(token_usage, step.token_usage)

        if not step.tool_calls:
            return AgentLoopResult(
                execution_id=execution_id,
                correlation_id=correlation_id,
                status="COMPLETED",
                response=step.content,
                provider=provider_name,
                model_id=actual_model,
                model_revision=model_revision,
                requested_tools=requested_tools,
                validated_args=validated_args_list,
                tool_calls_detail=tool_calls_detail,
                receipt_ids=receipt_ids,
                authoritative_receipts=authoritative_receipts,
                agent_visible_results=agent_visible_results,
                duration_ms=int((time.perf_counter() - t_start) * 1000),
                token_usage=token_usage,
                iterations=iteration,
            )

        provider_key = str(getattr(provider, "name", provider_name) or provider_name).strip().lower()
        # Record assistant message requesting tool calls
        assistant_msg = step.raw_assistant_message or {
            "role": "assistant",
            "content": step.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": (
                            tc.arguments
                            if provider_key == "ollama"
                            else json.dumps(tc.arguments, ensure_ascii=False)
                        ),
                    },
                }
                for tc in step.tool_calls
            ],
        }
        messages.append(assistant_msg)

        for tc in step.tool_calls:
            requested_tools.append(tc.name)
            try:
                v_args, visible_res, receipt = tool_executor(tc.name, tc.arguments, correlation_id)
                validated_args_list.append({"tool": tc.name, "arguments": v_args})
                receipt_id = receipt.get("receipt_id")
                if receipt_id:
                    receipt_ids.append(receipt_id)
                authoritative_receipts.append(receipt)
                agent_visible_results.append(visible_res)
                tool_calls_detail.append({
                    "call_id": tc.id,
                    "name": tc.name,
                    "arguments": v_args,
                    "receipt_id": receipt_id,
                    "authorized": True,
                })
                tool_content = json.dumps(visible_res, ensure_ascii=False, sort_keys=True)
            except Exception as exc:
                tool_calls_detail.append({
                    "call_id": tc.id,
                    "name": tc.name,
                    "arguments": tc.arguments,
                    "authorized": False,
                    "error": str(exc),
                })
                if isinstance(exc, ProviderToolCallError):
                    raise
                tool_content = json.dumps({"success": False, "error": str(exc)})

            if provider_key == "ollama":
                tool_msg: Dict[str, Any] = {
                    "role": "tool",
                    "content": tool_content,
                    "tool_name": tc.name,
                }
                if tc.id:
                    tool_msg["tool_call_id"] = tc.id
            else:
                # OpenAI-compatible providers (e.g., Groq) validate tool messages strictly
                # and reject non-standard fields such as "tool_name".
                tool_msg = {
                    "role": "tool",
                    "tool_call_id": tc.id or f"call_{tc.name}",
                    "content": tool_content,
                }
            messages.append(tool_msg)

    return AgentLoopResult(
        execution_id=execution_id,
        correlation_id=correlation_id,
        status="FAILED",
        response="",
        provider=provider_name,
        model_id=actual_model,
        model_revision=model_revision,
        requested_tools=requested_tools,
        validated_args=validated_args_list,
        tool_calls_detail=tool_calls_detail,
        receipt_ids=receipt_ids,
        authoritative_receipts=authoritative_receipts,
        agent_visible_results=agent_visible_results,
        duration_ms=int((time.perf_counter() - t_start) * 1000),
        token_usage=token_usage,
        error_detail=f"Agent exceeded maximum tool-call iterations ({max_iters}) without producing a final response.",
        iterations=max_iters,
    )
