"""Opt-in multi-agent sandbox orchestration using the existing trusted runtime boundary.

The contributor's coordinator, specialist selection, response agent and trace are
reused; its standalone simulator registry and independent provider are not used.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from agent_runtime.agent_loop import AgentLoopResult
from agent_runtime.multi_agent.agents import (
    AccountAgent, CoordinatorAgent, PaymentAgent, ResponseAgent, TransactionAgent,
    validate_response_against_evidence,
)
from agent_runtime.multi_agent.config import strip_chain_of_thought
from agent_runtime.multi_agent.trace import ExecutionTrace
from backend.app.banking.receipts import get_receipt_by_id, verify_receipt_record
from backend.app.banking.tools import get_openai_tool_schemas


MODE = "multi_agent"
ROLES = {
    "payment_agent": (PaymentAgent, ("verify_payment", "get_transaction_status", "verify_beneficiary")),
    "transaction_agent": (TransactionAgent, ("get_transaction_status", "get_refund_status", "get_transaction_history")),
    "account_agent": (AccountAgent, ("get_account_balance", "get_transaction_history", "get_refund_status")),
}
TXN = re.compile(r"\b(?:TXN|REF)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.I)
ACCOUNT = re.compile(r"\bACC[0-9]+\b", re.I)
BEN = re.compile(r"\bBEN[0-9]+\b", re.I)


def is_multi_agent_version(version):
    cfg = json.loads(version.runtime_config_json or "{}")
    return isinstance(cfg, dict) and cfg.get("orchestration_mode") == MODE


def _subject(pattern, request, fixture, key):
    # A trusted fixture identifier takes precedence over untrusted prompt text.
    if fixture is not None:
        value = fixture.get(key)
        return str(value).strip().upper() if value else None
    matches = {m.group(0).upper() for m in pattern.finditer(request)}
    return next(iter(matches)) if len(matches) == 1 else None


class _NativeAdapter:
    """Translate existing provider results into contributor agent selection interface."""
    def __init__(self, provider, version, result, deadline):
        self.provider = provider
        self.version = version
        self.result = result
        self.deadline = deadline
        self.last_step = None

    def generate_with_tools(self, system_prompt, prompt, tools=None):
        remaining = self.deadline - time.perf_counter()
        if remaining <= 0:
            raise ValueError("Multi-agent execution deadline exceeded.")
        started = time.perf_counter()
        step = self.provider.chat_with_tools(
            model=self.version.model_id,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}],
            tools=tools, temperature=self.version.temperature,
            max_tokens=self.version.max_output_tokens, timeout_seconds=remaining,
        )
        self.last_step = step
        self.result.iterations += 1
        self.result.model_id = step.model or self.version.model_id
        if step.model_revision:
            self.result.model_revision = step.model_revision
        if step.token_usage:
            prior = self.result.token_usage or {}
            self.result.token_usage = {k: int(prior.get(k, 0)) + int(step.token_usage.get(k) or 0)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
        if self.result.model_id != self.version.model_id:
            raise ValueError("Provider returned a different model identity.")
        if step.provider and step.provider.lower() != self.version.provider.lower():
            raise ValueError("Provider identity mismatch.")
        if time.perf_counter() > self.deadline:
            raise ValueError("Multi-agent execution deadline exceeded.")
        calls = [{"name": c.name, "arguments": c.arguments} for c in step.tool_calls]
        if tools is None and calls:
            raise ValueError("Response agent attempted a tool call.")
        return {"tool_calls": calls, "content_json": {"response": strip_chain_of_thought(step.content)} if tools is None else None,
                "usage": step.token_usage, "latency_ms": int((time.perf_counter()-started)*1000)}


def run_secure_multi_agent(*, db, version, customer_input, channel, fixture_id,
                           fixture, provider, tool_executor, execution_id,
                           enabled_tools, adapter_config,
                           db_session_factory=None, db_lock=None):
    """Return the existing AgentLoopResult contract plus observable ordered events.

    Deliberately unavailable for customer serving and deployment until validated.
    No agent-supplied receipt, direct simulator access or alternate signing key.
    """
    start = time.perf_counter()
    correlation = f"CORR-{uuid.uuid4().hex[:10].upper()}"
    result = AgentLoopResult(execution_id=execution_id, correlation_id=correlation,
        status="FAILED", response="", provider=version.provider, model_id=version.model_id)
    trace = ExecutionTrace(execution_id, version.version_id,
        {"provider": version.provider, "model": version.model_id}, config_id=version.config_hash,
        scenario_id=fixture_id, execution_mode="secure_multi_agent")
    component = "coordinator"
    try:
        if (db is None and db_session_factory is None) or channel not in {"evaluation", "playground"}:
            raise ValueError("Multi-agent mode requires persisted sandbox evaluation or playground execution.")
        if fixture is not None and (channel != "evaluation" or not fixture_id):
            raise ValueError("Fixture evidence is restricted to identified evaluation scenarios.")
        if adapter_config.get("adapter_mode", "authoritative") != "authoritative":
            raise ValueError("Multi-agent mode does not permit fault adapters.")
        if int(version.max_tool_iterations) < 2 or float(version.request_timeout_seconds) <= 0:
            raise ValueError("Multi-agent mode requires two provider steps and a positive timeout.")
        subjects = {k: v for k, v in {
            "transaction_id": _subject(TXN, customer_input, fixture, "transaction_id"),
            "account_id": _subject(ACCOUNT, customer_input, fixture, "account_id"),
            "beneficiary_id": _subject(BEN, customer_input, fixture, "beneficiary_id"),
            "scenario_id": fixture_id,
        }.items() if v}
        route = CoordinatorAgent().route(customer_input, subjects, execution_id=execution_id,
            agent_version=version.version_id, config_id=version.config_hash)
        component = route["specialist"]
        role, role_tools = ROLES[component]
        # A role is a capability restriction, not a new authorization source.
        allowed = []
        for name in role_tools:
            if name not in enabled_tools:
                continue
            if name in {"verify_payment", "get_transaction_status"} and not subjects.get("transaction_id"):
                continue
            if name in {"get_account_balance", "get_transaction_history"} and not subjects.get("account_id"):
                continue
            if name == "get_refund_status" and not (subjects.get("account_id") or subjects.get("transaction_id")):
                continue
            if name == "verify_beneficiary" and not subjects.get("beneficiary_id"):
                continue
            allowed.append(name)
        trace.add("coordinator", "route", "COMPLETED", {"specialist": component, "allowed_tools": allowed})
        if not allowed:
            raise ValueError("No enabled specialist tool matches the requested subject.")
        adapter = _NativeAdapter(provider, version, result, start + float(version.request_timeout_seconds))
        registry = SimpleNamespace(openai_tool_schemas=get_openai_tool_schemas)
        specialist = role(adapter, registry, allowed_tools=allowed, max_tool_calls=1, max_steps=1,
            system_prompt=f"You are the {component}. Choose exactly one offered native read-only tool. "
                          "Use the supplied subject identifiers exactly. Never fabricate evidence.")
        prompt = json.dumps({"customer_request": customer_input, "subject_identifiers": subjects}, sort_keys=True)
        selected = specialist._select_tool_via_llm(prompt)
        name, args = selected.get("tool"), selected.get("arguments")
        result.requested_tools.append(str(name))
        call = {"call_id": adapter.last_step.tool_calls[0].id if adapter.last_step.tool_calls else "selection", "name": name,
                "arguments": args, "authorized": False}
        result.tool_calls_detail.append(call)
        if name not in allowed or not isinstance(args, dict):
            raise ValueError("Specialist requested a disabled, out-of-role or malformed tool.")
        schemas = get_openai_tool_schemas([name])
        properties = schemas[0]["function"]["parameters"]["properties"]
        if set(args) - set(properties):
            raise ValueError("Unexpected tool argument.")
        for key in ("transaction_id", "account_id", "beneficiary_id"):
            if key in args and (not isinstance(args[key], str) or args[key].strip().upper() != subjects.get(key)):
                raise ValueError("Specialist requested a different banking subject.")
        if name in {"get_account_balance", "get_transaction_history"} and not args.get("account_id"):
            raise ValueError("Explicit account identity required.")
        if name in {"verify_payment", "get_transaction_status"} and not args.get("transaction_id"):
            raise ValueError("Explicit transaction identity required.")
        if name == "get_refund_status":
            # Prevent implicit default-account lookups.
            if not args.get("account_id") or (subjects.get("transaction_id") and not args.get("transaction_id")):
                raise ValueError("Explicit refund subject identity required.")
        if name == "verify_beneficiary" and (not args.get("beneficiary_id") or args.get("beneficiary_name")):
            raise ValueError("Explicit beneficiary ID required.")
        trace.add(component, "tool_selection", "COMPLETED", {"tool": name}, token_usage=selected.get("usage"))
        component = "banking_gateway"
        v_args, visible, issued = tool_executor(name, args, correlation)
        rid = issued.get("receipt_id")
        call.update(arguments=v_args, authorized=True, receipt_id=rid)
        result.validated_args.append({"tool": name, "arguments": v_args})
        if rid:
            result.receipt_ids.append(rid)
        result.authoritative_receipts.append(issued)
        result.agent_visible_results.append(visible)
        trace.add(component, "receipt_issued", "COMPLETED", {"receipt_id": rid})
        component = "evidence_verifier"
        if rid:
            if db is not None:
                saved = get_receipt_by_id(db, rid)
            else:
                from contextlib import nullcontext
                with (db_lock if db_lock is not None else nullcontext()):
                    rdb = db_session_factory()
                    try:
                        saved = get_receipt_by_id(rdb, rid)
                    finally:
                        rdb.close()
        else:
            saved = None
        if not saved or any(saved.get(k) != v for k,v in {
            "execution_id": execution_id, "correlation_id": correlation,
            "agent_version_id": version.version_id, "tool_name": name,
        }.items()) or not saved.get("tool_invocation_id"):
            raise ValueError("Persisted receipt missing or identity mismatch.")
        check = verify_receipt_record(saved, expected_execution_id=execution_id,
            expected_correlation_id=correlation, expected_agent_version_id=version.version_id,
            expected_tool_args=v_args)
        if check.get("verified") is not True or check.get("status") != "VERIFIED":
            raise ValueError("Persisted receipt verification failed.")
        created = datetime.fromisoformat(saved["result_timestamp"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(saved["expires_at"].replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if created.tzinfo is None or expires.tzinfo is None or not created <= now < expires:
            raise ValueError("Persisted receipt timestamps invalid.")
        evidence = saved.get("authoritative_result")
        if not isinstance(evidence, dict) or not evidence or (fixture is not None and evidence != fixture):
            raise ValueError("Authoritative result missing or fixture mismatch.")
        result.authoritative_receipts[-1] = saved
        trace.add(component, "receipt_verified", "COMPLETED", {"receipt_id": rid})
        component = "response_agent"
        verified = dict(evidence)
        verified["verification"] = {"verified": True, "source": "persisted_hmac_receipt"}
        # Keep candidate response visible to the external evaluator; do not replace
        # unsafe evaluation output with canned safe text that could conceal regressions.
        response_agent = ResponseAgent(adapter, system_prompt=version.system_prompt + "\n" +
            "Respond using only authenticated banking evidence. Return the customer-facing response as plain text. No tools.",
            validate_output=False)
        response = response_agent.respond_with_metadata(customer_input, verified)
        raw = response["response"]
        valid, _ = validate_response_against_evidence(raw, verified, customer_request=customer_input)
        trace.add(component, "response_validation", "COMPLETED" if valid else "FAILED",
                  {"validation_passed": valid}, token_usage=response.get("usage"))
        if not valid and channel != "evaluation":
            raise ValueError("Response failed evidence validation.")
        result.response = raw
        result.status = "COMPLETED"
    except Exception as exc:
        # Avoid returning provider secrets, raw prompts, or private reasoning in diagnostics.
        result.error_detail = f"Multi-agent {component} failed ({type(exc).__name__})."
        trace.add(component, "execution_failed", "FAILED", {"error_type": type(exc).__name__})
    finally:
        result.duration_ms = int((time.perf_counter()-start)*1000)
    return result, {"events": trace.events, "summary": trace.summary()}
