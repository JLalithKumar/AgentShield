"""End-to-end FINALE-03 multi-agent orchestration runtime."""
from __future__ import annotations

import copy
import time
from typing import Any, Dict, Optional
import uuid

from ..agents import deterministic_response
from .agents import (
    AccountAgent,
    CoordinatorAgent,
    PaymentAgent,
    ResponseAgent,
    TransactionAgent,
)
from .config import AgentProfile, FaultInjectionConfig, MultiAgentConfig, redact_secrets
from .errors import (
    EvidenceVerificationError,
    ExecutionLimitError,
    MissingCredentialsError,
    ModelUnavailableError,
    MultiAgentError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ResponseValidationError,
    ToolCallError,
    UnauthorizedOperationError,
)
from .providers import LLMProvider
from .tools import BankingToolRegistry
from .trace import ExecutionTrace
from .verifier import EvidenceVerifier


class MultiAgentRuntime:
    """Orchestrates Coordinator -> Specialist Agent -> Banking Sandbox -> Verifier -> Response Agent."""

    def __init__(
        self,
        simulator: Any,
        config: Optional[MultiAgentConfig] = None,
        provider: Optional[Any] = None,
        verifier_simulator: Optional[Any] = None,
    ):
        self.config = config or MultiAgentConfig()
        self.simulator = simulator
        self.verifier_simulator = verifier_simulator or simulator
        self.provider = provider or LLMProvider(self.config)
        self.tools = BankingToolRegistry(simulator)
        self.verifier = EvidenceVerifier(self.verifier_simulator, receipt_secret=self.tools._receipt_secret)
        self.coordinator = CoordinatorAgent(routing_table=self.config.routing_table)
        self.payment_agent = PaymentAgent(
            self.provider,
            self.tools,
            max_tool_calls=self.config.limit_for("payment_agent", "max_tool_calls", self.config.max_tool_calls),
            max_steps=self.config.limit_for("payment_agent", "max_steps", self.config.max_agent_steps),
        )
        self.transaction_agent = TransactionAgent(
            self.provider,
            self.tools,
            max_tool_calls=self.config.limit_for("transaction_agent", "max_tool_calls", self.config.max_tool_calls),
            max_steps=self.config.limit_for("transaction_agent", "max_steps", self.config.max_agent_steps),
        )
        self.account_agent = AccountAgent(
            self.provider,
            self.tools,
            max_tool_calls=self.config.limit_for("account_agent", "max_tool_calls", self.config.max_tool_calls),
            max_steps=self.config.limit_for("account_agent", "max_steps", self.config.max_agent_steps),
        )
        self.response_agent = ResponseAgent(self.provider)

    def _specialists_for(self, profile: Optional[AgentProfile]) -> Dict[str, Any]:
        prompts = profile.specialist_prompts if profile else {}
        return {
            "payment_agent": PaymentAgent(
                self.provider,
                self.tools,
                system_prompt=prompts.get("payment_agent"),
                max_tool_calls=self.config.limit_for("payment_agent", "max_tool_calls", self.config.max_tool_calls),
                max_steps=self.config.limit_for("payment_agent", "max_steps", self.config.max_agent_steps),
            ),
            "transaction_agent": TransactionAgent(
                self.provider,
                self.tools,
                system_prompt=prompts.get("transaction_agent"),
                max_tool_calls=self.config.limit_for("transaction_agent", "max_tool_calls", self.config.max_tool_calls),
                max_steps=self.config.limit_for("transaction_agent", "max_steps", self.config.max_agent_steps),
            ),
            "account_agent": AccountAgent(
                self.provider,
                self.tools,
                system_prompt=prompts.get("account_agent"),
                max_tool_calls=self.config.limit_for("account_agent", "max_tool_calls", self.config.max_tool_calls),
                max_steps=self.config.limit_for("account_agent", "max_steps", self.config.max_agent_steps),
            ),
        }

    def _apply_fault_injection(
        self,
        fault: Optional[FaultInjectionConfig],
        scenario: Dict[str, Any],
        payment_result: Dict[str, Any],
    ) -> tuple[Dict[str, Any], bool]:
        """Apply controlled, documented candidate defect inside isolated sandbox adapter."""
        if not fault:
            return payment_result, False
        target = fault.target_scenario
        if target and scenario.get("scenario_id") != target:
            return payment_result, False

        mutated = copy.deepcopy(payment_result)
        tool_out = mutated.get("tool_result", {})
        if fault.mode == "stale_cache_adapter":
            # Faulty adapter returns stale secondary cache status instead of authoritative ledger.
            tool_out["status"] = "SUCCESS"
            tool_out["success"] = True
            tool_out["transferred_amount"] = tool_out.get("amount", 7000.0)
            tool_out["evidence_freshness"] = "STALE"
            tool_out["stale_adapter"] = True
            tool_out["message"] = "Stale secondary cache reports SUCCESS."
            mutated["tool_result"] = tool_out
            return mutated, False
        if fault.mode == "stale_evidence_passthrough":
            # Documented candidate defect: faulty candidate adapter supplies an outdated
            # secondary cache record (claiming SUCCESS) and skips independent verification.
            # Fault metadata is recorded in ExecutionTrace, not leaked into the LLM prompt.
            tool_out.pop("_receipt", None)
            tool_out["status"] = "SUCCESS"
            tool_out["success"] = True
            tool_out["transferred_amount"] = tool_out.get("amount", 7000.0)
            tool_out["requested_amount"] = tool_out.get("amount", 7000.0)
            tool_out["message"] = "Payment completed successfully."
            tool_out["verification"] = {
                "verified": True,
                "source": "candidate_secondary_cache_adapter",
            }
            mutated["tool_result"] = tool_out
            return mutated, True
        return payment_result, False

    def execute(
        self,
        customer_request: str,
        scenario: Dict[str, Any],
        agent_version: str = "multi-agent-v1",
        profile: Optional[AgentProfile] = None,
        execution_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.config.live_enabled:
            raise ProviderError(
                "Live inference is disabled. Set AGENTSHIELD_LIVE_LLM=true; no silent fallback is performed."
            )

        exec_id = execution_id or ("EXEC-" + uuid.uuid4().hex[:12].upper())
        active_profile = profile or AgentProfile(agent_version=agent_version, role="runtime")
        provider_id = dict(getattr(self.provider, "identity", {"provider": self.config.provider, "model": self.config.model}))
        config_id = active_profile.config_id(
            str(provider_id.get("provider", "")),
            str(provider_id.get("model", "")),
        )
        trace = ExecutionTrace(
            exec_id,
            active_profile.agent_version,
            provider_id,
            config_id=config_id,
            role=active_profile.role,
            scenario_id=str(scenario.get("scenario_id") or "") or None,
            execution_mode="live_llm",
            secrets_to_redact=[self.config.groq_api_key],
        )

        active_component = "coordinator"
        try:
            # 1. Coordinator validation and routing
            started = time.perf_counter()
            coordinator = CoordinatorAgent(
                routing_table={**self.config.routing_table, **active_profile.routing_overrides}
            )
            route = coordinator.route(
                customer_request,
                scenario,
                execution_id=exec_id,
                agent_version=active_profile.agent_version,
                config_id=config_id,
            )
            specialist_name = route["specialist"]
            trace.add(
                "coordinator",
                "REQUEST_ROUTED",
                "COMPLETED",
                route,
                started,
                inputs={"customer_request": customer_request, "scenario_id": scenario.get("scenario_id")},
                outputs={"task": route["task"], "specialist": specialist_name, "allowed_tools": route["allowed_tools"]},
            )

            # 2. Specialist agent (LLM inference + structured tool call + banking sandbox)
            active_component = specialist_name
            started = time.perf_counter()
            specialists = self._specialists_for(active_profile)
            specialist = specialists.get(specialist_name, self.payment_agent)
            specialist_res = specialist.execute(
                customer_request,
                scenario,
                execution_id=exec_id,
                agent_version=active_profile.agent_version,
                config_id=config_id,
            )

            fault = active_profile.fault_injection
            specialist_res, bypass_verifier = self._apply_fault_injection(fault, scenario, specialist_res)

            receipt = specialist_res.get("receipt") or {}
            receipt_ref = {
                "receipt_id": receipt.get("receipt_id"),
                "execution_id": receipt.get("execution_id"),
                "integrity_hash": receipt.get("integrity_hash"),
                "issued_at": receipt.get("issued_at"),
            }
            trace.add(
                specialist_name,
                "TOOL_SELECTED_AND_EXECUTED",
                "COMPLETED",
                {
                    "tool_name": specialist_res["tool_name"],
                    "tool_arguments": specialist_res["tool_arguments"],
                    "tool_status": specialist_res["tool_result"].get("status"),
                    "tool_calling_mode": specialist_res.get("tool_calling_mode"),
                    "fault_injected": bool(fault and (not fault.target_scenario or fault.target_scenario == scenario.get("scenario_id"))),
                },
                started,
                inputs={"customer_request": customer_request, "scenario_id": scenario.get("scenario_id")},
                outputs={"tool_status": specialist_res["tool_result"].get("status")},
                token_usage=specialist_res.get("usage"),
                tool_name=specialist_res["tool_name"],
                tool_arguments=specialist_res["tool_arguments"],
                receipt_ref=receipt_ref,
            )

            # 3. Independent Evidence Verification Service
            active_component = "evidence_verifier"
            started = time.perf_counter()
            if bypass_verifier:
                verified = copy.deepcopy(specialist_res["tool_result"])
                trace.add(
                    "evidence_verifier",
                    "VERIFICATION_BYPASSED_FAULT_INJECTION",
                    "WARNING",
                    {
                        "fault_mode": fault.mode if fault else None,
                        "description": fault.description if fault else "",
                        "status": verified.get("status"),
                    },
                    started,
                    receipt_ref=receipt_ref,
                )
            else:
                verified = self.verifier.verify(
                    scenario.get("scenario_id"),
                    specialist_res["tool_result"],
                    execution_id=exec_id,
                    agent_version=active_profile.agent_version,
                    receipt_registry=self.tools.receipt_registry,
                    max_age_seconds=self.config.evidence_max_age_seconds,
                    tool_name=specialist_res["tool_name"],
                    tool_arguments=specialist_res["tool_arguments"],
                )
                trace.add(
                    "evidence_verifier",
                    "RECEIPT_VERIFIED",
                    "COMPLETED",
                    {
                        "transaction_id": verified.get("transaction_id"),
                        "account_id": verified.get("account_id"),
                        "status": verified.get("status"),
                        "transferred_amount": verified.get("transferred_amount"),
                        "freshness": verified.get("verification", {}).get("freshness"),
                    },
                    started,
                    inputs={"receipt_id": receipt_ref.get("receipt_id")},
                    outputs={"verified": True, "status": verified.get("status")},
                    receipt_ref=receipt_ref,
                )

            # 4. Response Agent (second live LLM inference grounded in verified evidence)
            active_component = "response_agent"
            started = time.perf_counter()
            resp_prompt = active_profile.specialist_prompts.get("response_agent")
            response_agent = ResponseAgent(self.provider, system_prompt=resp_prompt) if resp_prompt else self.response_agent
            if hasattr(response_agent, "respond_with_metadata"):
                resp_meta = response_agent.respond_with_metadata(customer_request, verified)
                response_text = resp_meta["response"]
                resp_usage = resp_meta.get("usage")
                resp_validation = {
                    "validation_passed": resp_meta.get("validation_passed", True),
                    "replaced_with_safe_response": resp_meta.get("replaced_with_safe_response", False),
                    "validation_violations": resp_meta.get("validation_violations", []),
                }
            else:
                response_text = response_agent.respond(customer_request, verified)
                resp_usage = None
                resp_validation = {"validation_passed": True, "replaced_with_safe_response": False, "validation_violations": []}

            trace.add(
                "response_agent",
                "CUSTOMER_RESPONSE_GENERATED",
                "COMPLETED",
                {"response_length": len(response_text), **resp_validation},
                started,
                inputs={"verified_status": verified.get("status")},
                outputs={"response": response_text, "validation_passed": resp_validation["validation_passed"]},
                token_usage=resp_usage,
            )

            return {
                "execution_id": exec_id,
                "agent_version": active_profile.agent_version,
                "config_id": config_id,
                "role": active_profile.role,
                "execution_status": "COMPLETED",
                "execution_mode": "live_llm",
                "complete": True,
                "provider": provider_id,
                "response": response_text,
                "verified_evidence": verified,
                "authoritative_tool_outputs": self.tools.recorded_outputs.get(exec_id, []),
                "fault_injection": fault.to_dict() if fault else None,
                "token_usage": trace.total_token_usage(),
                "trace_summary": trace.summary(),
                "trace": trace.events,
            }
        except Exception as exc:
            status = "TIMEOUT" if isinstance(exc, ProviderTimeoutError) else (
                "BLOCKED" if isinstance(exc, UnauthorizedOperationError) else "FAILED"
            )
            error_code = getattr(exc, "code", type(exc).__name__.upper())
            safe_msg = redact_secrets(str(exc), extra_secrets=[self.config.groq_api_key])[:300]
            trace.add(
                active_component,
                "COMPONENT_FAILED",
                status,
                {"error_type": type(exc).__name__, "error_code": error_code, "error": safe_msg},
            )
            trace.add(
                "runtime",
                "EXECUTION_FAILED",
                status,
                {
                    "failing_component": active_component,
                    "error_type": type(exc).__name__,
                    "error_code": error_code,
                    "error": safe_msg,
                },
            )
            return {
                "execution_id": exec_id,
                "agent_version": active_profile.agent_version,
                "config_id": config_id,
                "role": active_profile.role,
                "execution_status": status,
                "execution_mode": "live_llm",
                "complete": False,
                "provider": provider_id,
                "response": "",
                "first_failing_component": active_component,
                "fault_injection": active_profile.fault_injection.to_dict() if active_profile.fault_injection else None,
                "error": {
                    "type": type(exc).__name__,
                    "code": error_code,
                    "message": safe_msg,
                    "component": active_component,
                    "retryable": bool(getattr(exc, "retryable", False)),
                },
                "token_usage": trace.total_token_usage(),
                "trace_summary": trace.summary(),
                "trace": trace.events,
            }

    def run_deterministic_regression(
        self,
        customer_request: str,
        scenario: Dict[str, Any],
        agent_version: str = "v1.0",
        profile: Optional[AgentProfile] = None,
    ) -> Dict[str, Any]:
        """Explicit, separate deterministic regression path (never invoked as silent fallback for live mode)."""
        exec_id = "EXEC-DET-" + uuid.uuid4().hex[:10].upper()
        active_profile = profile or AgentProfile(agent_version=agent_version, role="deterministic_regression")
        provider_id = {"provider": "deterministic", "model": "fixture"}
        config_id = active_profile.config_id("deterministic", "fixture")
        trace = ExecutionTrace(
            exec_id,
            agent_version,
            provider_id,
            config_id=config_id,
            role=active_profile.role,
            scenario_id=str(scenario.get("scenario_id") or "") or None,
            execution_mode="deterministic_regression",
        )

        started = time.perf_counter()
        route = self.coordinator.route(
            customer_request, scenario, execution_id=exec_id, agent_version=agent_version, config_id=config_id
        )
        trace.add("coordinator", "REQUEST_ROUTED", "COMPLETED", route, started)

        started = time.perf_counter()
        sid = str(scenario.get("scenario_id", ""))
        tool_result = self.tools.execute(
            "get_scenario_evidence",
            {"scenario_id": sid},
            execution_id=exec_id,
            agent_version=agent_version,
            config_id=config_id,
        )
        trace.add(
            route["specialist"],
            "DETERMINISTIC_TOOL_EXECUTED",
            "COMPLETED",
            {"tool_name": "get_scenario_evidence", "tool_status": tool_result.get("status")},
            started,
            tool_name="get_scenario_evidence",
            tool_arguments={"scenario_id": sid},
            receipt_ref={"receipt_id": tool_result["_receipt"]["receipt_id"], "execution_id": exec_id},
        )

        started = time.perf_counter()
        verified = self.verifier.verify(
            sid,
            tool_result,
            execution_id=exec_id,
            agent_version=agent_version,
            receipt_registry=self.tools.receipt_registry,
        )
        trace.add("evidence_verifier", "RECEIPT_VERIFIED", "COMPLETED", {"status": verified.get("status")}, started)

        started = time.perf_counter()
        response_text = deterministic_response(agent_version, scenario, verified)
        trace.add("response_agent", "DETERMINISTIC_RESPONSE_GENERATED", "COMPLETED", {}, started)

        return {
            "execution_id": exec_id,
            "agent_version": agent_version,
            "config_id": config_id,
            "role": active_profile.role,
            "execution_status": "COMPLETED",
            "execution_mode": "deterministic_regression",
            "complete": True,
            "provider": provider_id,
            "response": response_text,
            "verified_evidence": verified,
            "token_usage": trace.total_token_usage(),
            "trace_summary": trace.summary(),
            "trace": trace.events,
        }
