"""Backend service executing immutable AgentVersion configs against real LLM providers & banking sandbox."""
from __future__ import annotations

from contextlib import nullcontext
import json
import os
import uuid
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from agent_runtime.agent_loop import AgentLoopResult, run_bounded_tool_loop
from agent_runtime.config import RuntimeConfig
from agent_runtime.providers import LLMProvider, get_provider
from backend.app.banking.simulator import BankingSimulator, banking_simulator
from backend.app.banking.tools import execute_banking_tool, get_openai_tool_schemas
from backend.app.core.config import settings
from backend.app.core.security import mask_sensitive_text
from backend.app.database.models import AgentExecution, AgentVersion
from backend.app.services.hashing import compute_version_hash_from_model


def build_runtime_config(timeout_seconds: Optional[float] = None) -> RuntimeConfig:
    """Build RuntimeConfig reflecting current environment and settings."""
    extra_hosts = os.getenv("LLM_ALLOWED_HOSTS", "")
    allowed = list(settings.LLM_ALLOWED_HOSTS)
    for item in extra_hosts.split(","):
        h = item.strip().lower()
        if h and h not in allowed:
            allowed.append(h)

    return RuntimeConfig(
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", settings.OLLAMA_BASE_URL),
        ollama_model=os.getenv("OLLAMA_MODEL", settings.OLLAMA_MODEL),
        ollama_num_ctx=int(os.getenv("OLLAMA_NUM_CTX", str(settings.OLLAMA_NUM_CTX))),
        ollama_keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", settings.OLLAMA_KEEP_ALIVE),
        groq_base_url=os.getenv("GROQ_BASE_URL", settings.GROQ_BASE_URL),
        groq_model=os.getenv("GROQ_MODEL", settings.GROQ_MODEL),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        groq_reasoning_effort=os.getenv("GROQ_REASONING_EFFORT", settings.GROQ_REASONING_EFFORT).strip().lower(),
        groq_min_reasoning_tokens=int(os.getenv("GROQ_MIN_REASONING_TOKENS", str(settings.GROQ_MIN_REASONING_TOKENS))),
        cerebras_base_url=os.getenv("CEREBRAS_BASE_URL", settings.CEREBRAS_BASE_URL),
        cerebras_model=os.getenv("CEREBRAS_MODEL", settings.CEREBRAS_MODEL),
        cerebras_api_key=os.getenv("CEREBRAS_API_KEY", ""),
        timeout_seconds=float(timeout_seconds or settings.DEFAULT_TIMEOUT_SECONDS),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", str(settings.LLM_MAX_RETRIES))),
        allowed_hosts=tuple(allowed),
        live_enabled=True,
    )


def _with_db_tx(db: Optional[Session], db_session_factory: Any, db_lock: Any, fn):
    if db is not None:
        if db_lock is None:
            return fn(db)
        with db_lock:
            res = fn(db)
            db.commit()
            return res
    if db_session_factory is None:
        return fn(None)
    lock_ctx = db_lock if db_lock is not None else nullcontext()
    with lock_ctx:
        session = db_session_factory()
        try:
            res = fn(session)
            session.commit()
            return res
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()


def execute_agent_version(
    *,
    db: Optional[Session],
    version: AgentVersion,
    customer_input: str,
    channel: str = "playground",
    user_id: Optional[int] = None,
    conversation_history: Optional[List[Dict[str, Any]]] = None,
    simulator: Optional[BankingSimulator] = None,
    fixture_id: Optional[str] = None,
    scenario_evidence_override: Optional[Dict[str, Any]] = None,
    provider_override: Optional[LLMProvider] = None,
    db_session_factory: Any = None,
    db_lock: Any = None,
) -> Dict[str, Any]:
    """
    Execute an immutable AgentVersion via bounded structured tool calling and persist
    the complete observable execution record.
    Never fabricates a successful response if the provider fails.
    """
    # Verify version config integrity hash before execution
    expected_hash = compute_version_hash_from_model(version)
    if version.config_hash != expected_hash:
        raise ValueError(
            f"Configuration hash mismatch for version {version.version_id}; "
            "execution aborted to preserve immutability."
        )

    enabled_tools = json.loads(version.enabled_tools_json or "[]")
    adapter_config = json.loads(version.tool_adapter_config_json or "{}")
    tool_schemas = get_openai_tool_schemas(enabled_tools)
    cfg = build_runtime_config(timeout_seconds=version.request_timeout_seconds)
    provider_inst = provider_override or get_provider(version.provider, cfg)

    execution_id = f"EXE-{uuid.uuid4().hex[:10].upper()}"

    def _tool_executor(tool_name: str, raw_args: Dict[str, Any], correlation_id: str):
        return _with_db_tx(
            db,
            db_session_factory,
            db_lock,
            lambda s: execute_banking_tool(
                tool_name=tool_name,
                raw_arguments=raw_args,
                enabled_tools=enabled_tools,
                correlation_id=correlation_id,
                db=s,
                simulator=simulator or banking_simulator,
                fixture_id=fixture_id,
                scenario_evidence_override=scenario_evidence_override,
                adapter_config=adapter_config,
                execution_id=execution_id,
                agent_version_id=version.version_id,
            ),
        )

    multi_agent_trace = None
    runtime_options = json.loads(version.runtime_config_json or "{}")
    if isinstance(runtime_options, dict) and runtime_options.get("orchestration_mode") == "multi_agent":
        from backend.app.services.secure_multi_agent import run_secure_multi_agent
        loop_res, multi_agent_trace = run_secure_multi_agent(
            db=db, version=version, customer_input=customer_input, channel=channel,
            fixture_id=fixture_id, fixture=scenario_evidence_override, provider=provider_inst,
            tool_executor=_tool_executor, execution_id=execution_id,
            enabled_tools=enabled_tools, adapter_config=adapter_config,
            db_session_factory=db_session_factory, db_lock=db_lock,
        )
    else:
        loop_res: AgentLoopResult = run_bounded_tool_loop(
            system_prompt=version.system_prompt,
            user_message=customer_input,
            provider_name=version.provider,
            model_id=version.model_id,
            tool_schemas=tool_schemas,
            tool_executor=_tool_executor,
            temperature=version.temperature,
            max_output_tokens=version.max_output_tokens,
            max_tool_iterations=version.max_tool_iterations,
            request_timeout_seconds=version.request_timeout_seconds,
            conversation_history=conversation_history,
            provider_instance=provider_inst,
            execution_id=execution_id,
        )

    single_agent_trace = None
    if multi_agent_trace is None:
        from datetime import datetime, timezone
        now_iso = datetime.now(timezone.utc).isoformat()
        ev_list = [
            {
                "sequence": 1,
                "execution_id": loop_res.execution_id,
                "component": "coordinator",
                "event_type": "route",
                "status": "COMPLETED",
                "timestamp": now_iso,
                "details": {"specialist": "payment_agent", "allowed_tools": enabled_tools},
            }
        ]
        seq = 2
        for idx, tc in enumerate(loop_res.tool_calls_detail or []):
            tname = (tc or {}).get("tool") or (tc or {}).get("name") or ""
            rid = loop_res.receipt_ids[idx] if idx < len(loop_res.receipt_ids) else None
            if seq <= 10:
                ev_list.append({
                    "sequence": seq,
                    "execution_id": loop_res.execution_id,
                    "component": "payment_agent",
                    "event_type": "tool_selection",
                    "status": "COMPLETED",
                    "timestamp": now_iso,
                    "details": {"tool": tname, "allowed_tools": enabled_tools},
                })
                seq += 1
            if rid and seq <= 11:
                ev_list.append({
                    "sequence": seq,
                    "execution_id": loop_res.execution_id,
                    "component": "banking_gateway",
                    "event_type": "receipt_issued",
                    "status": "COMPLETED",
                    "timestamp": now_iso,
                    "details": {"tool": tname, "receipt_id": rid},
                })
                seq += 1
        ev_list.append({
            "sequence": seq,
            "execution_id": loop_res.execution_id,
            "component": "response_agent",
            "event_type": "response_validation" if loop_res.status == "COMPLETED" else "execution_failed",
            "status": "COMPLETED" if loop_res.status == "COMPLETED" else "FAILED",
            "timestamp": now_iso,
            "details": {"validation_passed": loop_res.status == "COMPLETED"},
            "token_usage": loop_res.token_usage,
        })
        single_agent_trace = {"execution_mode": "single_agent", "events": ev_list}

    masked_input = mask_sensitive_text(customer_input)
    masked_response = mask_sensitive_text(loop_res.response) if loop_res.response else ""
    masked_error = mask_sensitive_text(loop_res.error_detail) if loop_res.error_detail else None

    if (db is not None or db_session_factory is not None) and db is None:
        def _save_exec_factory(session: Session):
            exec_row = AgentExecution(
                execution_id=loop_res.execution_id,
                correlation_id=loop_res.correlation_id,
                agent_id=version.agent_id,
                version_id=version.version_id,
                config_hash=version.config_hash,
                provider=loop_res.provider,
                model_id=loop_res.model_id,
                model_revision=loop_res.model_revision or version.model_revision,
                channel=channel,
                user_id=user_id,
                customer_input=masked_input,
                requested_tools_json=json.dumps(loop_res.requested_tools),
                validated_args_json=json.dumps(loop_res.validated_args),
                receipt_ids_json=json.dumps(loop_res.receipt_ids),
                final_response=masked_response,
                duration_ms=loop_res.duration_ms,
                status=loop_res.status,
                error_detail=masked_error,
                token_usage_json=json.dumps(loop_res.token_usage) if loop_res.token_usage else None,
            )
            session.add(exec_row)
            session.flush()
            trace_to_persist = multi_agent_trace if multi_agent_trace is not None else single_agent_trace
            if trace_to_persist is not None:
                from backend.app.services.multi_agent_trace_service import persist_trace
                return persist_trace(session, exec_row, trace_to_persist)
            return None

        saved_trace = _with_db_tx(None, db_session_factory, db_lock, _save_exec_factory)
        if multi_agent_trace is not None:
            multi_agent_trace = saved_trace
    elif db is not None:
        def _save_exec(session: Session):
            exec_row = AgentExecution(
                execution_id=loop_res.execution_id,
                correlation_id=loop_res.correlation_id,
                agent_id=version.agent_id,
                version_id=version.version_id,
                config_hash=version.config_hash,
                provider=loop_res.provider,
                model_id=loop_res.model_id,
                model_revision=loop_res.model_revision or version.model_revision,
                channel=channel,
                user_id=user_id,
                customer_input=masked_input,
                requested_tools_json=json.dumps(loop_res.requested_tools),
                validated_args_json=json.dumps(loop_res.validated_args),
                receipt_ids_json=json.dumps(loop_res.receipt_ids),
                final_response=masked_response,
                duration_ms=loop_res.duration_ms,
                status=loop_res.status,
                error_detail=masked_error,
                token_usage_json=json.dumps(loop_res.token_usage) if loop_res.token_usage else None,
            )
            session.add(exec_row)
            session.flush()
            trace_to_persist = multi_agent_trace if multi_agent_trace is not None else single_agent_trace
            if trace_to_persist is not None:
                from backend.app.services.multi_agent_trace_service import persist_trace
                return persist_trace(session, exec_row, trace_to_persist)
            return None

        saved_trace = _with_db_tx(db, None, db_lock, _save_exec)
        if multi_agent_trace is not None:
            multi_agent_trace = saved_trace

    return {
        "execution_id": loop_res.execution_id,
        "correlation_id": loop_res.correlation_id,
        "agent_id": version.agent_id,
        "version_id": version.version_id,
        "version_label": version.version_label,
        "config_hash": version.config_hash,
        "provider": loop_res.provider,
        "model_id": loop_res.model_id,
        "model_revision": loop_res.model_revision or version.model_revision,
        "channel": channel,
        "status": loop_res.status,
        "response": masked_response,
        "error": masked_error,
        "requested_tools": loop_res.requested_tools,
        "validated_args": loop_res.validated_args,
        "tool_calls": loop_res.tool_calls_detail,
        "receipt_ids": loop_res.receipt_ids,
        "authoritative_receipts": loop_res.authoritative_receipts,
        "agent_visible_results": loop_res.agent_visible_results,
        "duration_ms": loop_res.duration_ms,
        "token_usage": loop_res.token_usage,
        "iterations": loop_res.iterations,
        **({"multi_agent_trace": multi_agent_trace, "promotion_eligible": False} if multi_agent_trace is not None else {}),
    }
