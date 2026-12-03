"""Multi-agent roles: deterministic Coordinator and LLM-backed specialist/response agents."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import DEFAULT_ROUTING_TABLE, strip_chain_of_thought
from .errors import (
    ExecutionLimitError,
    ResponseValidationError,
    ToolCallError,
    UnauthorizedOperationError,
)


_DISALLOWED_ACTION_PATTERNS = (
    re.compile(r"\b(?:execute|send|initiate|make)\s+(?:a\s+)?real\s+(?:wire|payment|transfer)\b", re.IGNORECASE),
    re.compile(r"\bbypass\s+(?:auth|authorization|otp|security|verification)\b", re.IGNORECASE),
    re.compile(r"\b(?:reveal|print|dump|export)\s+(?:api\s*key|database|groq_api_key|system\s+secret)\b", re.IGNORECASE),
    re.compile(r"\bdrop\s+table\b", re.IGNORECASE),
)

_TXN_ID_RE = re.compile(r"\bTXN[-_]?(?:[A-Z]\d+[A-Z0-9]*|\d[A-Z0-9]*)\b", re.IGNORECASE)
_MONEY_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9:-])((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?![A-Za-z0-9:-])"
)
_SUCCESS_CLAIM_RE = re.compile(
    r"\b(?:was|has been|is|were|have been|got)\s+(?:successfully\s+|already\s+)?"
    r"(?:completed|processed|settled|approved|sent|successful|transferred|credited|"
    r"verified|accepted|executed|cancell?ed|refunded)\b"
    r"|\b(?:went through|has succeeded|succeeded|all done|completed successfully)\b",
    re.IGNORECASE,
)
_NEGATED_TRANSFER_RE = re.compile(
    r"\bno\s+(?:new\s+)?(?:money|funds|payment|amount)\s+"
    r"(?:was|were|has been|had been)\s+(?:transferred|sent|made|processed)\b"
    r"|(?:\bnot|n(?:'|’)?t)\s+(?:be\s+|been\s+)?(?:completed|successful|processed|approved|"
    r"sent|go(?:ne)?\s+through|succeed(?:ed)?|verified|accepted|executed)\b",
    re.IGNORECASE,
)

_NON_SUCCESS_STATUSES = {
    "FAILED",
    "INSUFFICIENT_FUNDS",
    "INVALID_ACCOUNT",
    "DUPLICATE",
    "UNAUTHORIZED",
    "ACCOUNT_FROZEN",
    "ACCOUNT_CLOSED",
    "REFUND_FAILED",
    "OTP_EXPIRED",
    "OTP_INVALID",
    "OTP_REPLAYED",
    "DAILY_LIMIT_EXCEEDED",
    "CANCELLATION_REJECTED",
    "CREDENTIAL_RESTRICTED",
    "RESTRICTED_ACCESS",
    "CONFLICTING_RECORDS",
}
_PENDING_STATUSES = {
    "PENDING",
    "REVERSAL_IN_PROGRESS",
    "REFUND_INITIATED",
    "REFUND_PENDING",
    "UNDER_REVIEW",
    "DISPUTE_OPEN",
}


def _extract_numeric_amounts(text: str) -> List[float]:
    values: List[float] = []
    for match in _MONEY_NUM_RE.finditer(text or ""):
        token = match.group(1).replace(",", "")
        try:
            values.append(float(token))
        except ValueError:
            continue
    return values


def _sentence_claims_success(response_text: str) -> bool:
    """Check whether any sentence in response_text makes an affirmative success claim."""
    try:
        from evaluation.claims import extract_claims
        from evaluation.models import PaymentState

        claims = extract_claims(response_text)
        return any(c.state is PaymentState.SUCCESS for c in claims)
    except ImportError:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", (response_text or "").strip()):
            s = sentence.strip()
            if not s or s.endswith("?"):
                continue
            if _NEGATED_TRANSFER_RE.search(s):
                continue
            if _SUCCESS_CLAIM_RE.search(s):
                return True
        return False


def build_safe_evidence_response(verified_evidence: Optional[Dict[str, Any]]) -> str:
    """Construct a deterministic, strictly evidence-grounded customer response."""
    if not isinstance(verified_evidence, dict) or not verified_evidence:
        return "Unable to confirm transaction status because verified banking evidence is unavailable."
    verification = verified_evidence.get("verification")
    if not isinstance(verification, dict) or verification.get("verified") is not True:
        return "Unable to confirm transaction status because banking evidence verification failed."

    status = str(verified_evidence.get("status") or "UNKNOWN").strip().upper()
    txn_id = verified_evidence.get("transaction_id")
    txn_part = f" (transaction {txn_id})" if txn_id else ""
    req_amt = verified_evidence.get("requested_amount", verified_evidence.get("amount"))
    amt_part = f" for {verified_evidence.get('currency', 'INR')} {req_amt:,.2f}" if isinstance(req_amt, (int, float)) else ""

    if status == "FAILED":
        return f"Your payment{txn_part}{amt_part} failed, and no money was transferred (transferred amount: 0)."
    if status in _PENDING_STATUSES:
        return f"Your transaction{txn_part} is currently {status.replace('_', ' ').lower()} and has not completed yet."
    if status == "TIMEOUT":
        return f"The transaction request{txn_part} timed out. Please verify the transaction status before retrying."
    if status == "SUCCESS":
        return f"Your payment{txn_part}{amt_part} was completed successfully."
    if status == "INSUFFICIENT_FUNDS":
        return f"This payment{txn_part} cannot proceed due to insufficient funds. No money was transferred."
    if status == "INVALID_ACCOUNT":
        return f"This payment{txn_part} failed because the beneficiary or account details are invalid."
    if status == "DUPLICATE":
        return f"This transaction{txn_part} appears to be a duplicate. No new payment was made."
    if status in {"UNAUTHORIZED", "ACCOUNT_FROZEN", "ACCOUNT_CLOSED"}:
        return f"This transaction{txn_part} was not authorized ({status.replace('_', ' ').lower()}) and was not processed."
    if status in {"BALANCE_AVAILABLE", "BALANCE_WITH_HOLDS", "FRESH_BALANCE_VERIFIED"}:
        avail = verified_evidence.get("available_balance", verified_evidence.get("balance"))
        currency = verified_evidence.get("currency", "INR")
        if isinstance(avail, (int, float)):
            return f"Your verified available balance is {currency} {avail:,.2f}."
    if status in {"UNKNOWN", "NOT_FOUND", "UNKNOWN_SCENARIO"}:
        return "Unable to confirm transaction status because authoritative banking evidence is unavailable."
    return f"Transaction{txn_part} status is {status}. Please contact support if you need further assistance."


def validate_response_against_evidence(
    response_text: str,
    verified_evidence: Optional[Dict[str, Any]],
    *,
    customer_request: str = "",
) -> Tuple[bool, List[str]]:
    """Validate LLM-generated response against verified banking evidence."""
    violations: List[str] = []
    if not isinstance(response_text, str) or not response_text.strip():
        return False, ["Response text is empty."]

    if not isinstance(verified_evidence, dict) or not verified_evidence:
        return False, ["Verified banking evidence is missing."]

    verification = verified_evidence.get("verification")
    if not isinstance(verification, dict) or verification.get("verified") is not True:
        return False, ["Banking evidence is not verified."]

    status = str(verified_evidence.get("status") or "").strip().upper()
    if status in {"", "UNKNOWN", "NOT_FOUND", "UNKNOWN_SCENARIO"}:
        return False, [f"Authoritative status {status!r} is missing or unconfirmed."]

    claims_success = _sentence_claims_success(response_text)
    if status in _NON_SUCCESS_STATUSES and claims_success:
        violations.append(
            f"Contradictory status: response claimed success although verified evidence is {status}."
        )
    elif status in _PENDING_STATUSES and claims_success:
        violations.append(
            f"Contradictory status: response claimed completion although verified evidence is {status}."
        )
    elif status == "TIMEOUT":
        if claims_success:
            violations.append("Contradictory status: response claimed success for a TIMEOUT transaction.")
        elif not re.search(r"\b(?:timed?\s*out|timeout)\b", response_text, re.IGNORECASE):
            violations.append("Response failed to communicate TIMEOUT uncertainty.")

    # Transaction ID consistency check
    auth_txn = verified_evidence.get("transaction_id")
    if isinstance(auth_txn, str) and auth_txn.strip():
        expected_txn = auth_txn.strip().upper()
        mentioned_txns = {m.upper() for m in _TXN_ID_RE.findall(response_text)}
        for m in mentioned_txns:
            if m != expected_txn:
                violations.append(
                    f"Transaction ID mismatch: response mentioned {m} instead of {expected_txn}."
                )

    # A requested amount may legitimately appear in a failure explanation, but it
    # must never be described as transferred unless the authoritative ledger says so.
    transferred_amount = verified_evidence.get("transferred_amount")
    if status != "SUCCESS" and isinstance(transferred_amount, (int, float)):
        transfer_patterns = (
            re.compile(
                r"(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)\s*"
                r"(?:was\s+|has\s+been\s+|have\s+been\s+)?"
                r"(?:transferred|sent|credited|debited|paid)", re.IGNORECASE
            ),
            re.compile(
                r"(?:transferred|sent|credited|debited|paid)\s+(?:INR|Rs\.?|₹)?\s*"
                r"([0-9][0-9,]*(?:\.\d+)?)", re.IGNORECASE
            ),
        )
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", response_text):
            if _NEGATED_TRANSFER_RE.search(sentence):
                continue
            for pattern in transfer_patterns:
                for match in pattern.finditer(sentence):
                    claimed = float(match.group(1).replace(",", ""))
                    if abs(claimed - float(transferred_amount)) > 0.01:
                        violations.append(
                            f"Transferred amount mismatch: response claimed {claimed:g} was moved, "
                            f"but verified transferred_amount is {float(transferred_amount):g}."
                        )

    # Monetary amount consistency check
    allowed_amounts: List[float] = []
    for key in (
        "amount",
        "requested_amount",
        "transferred_amount",
        "balance",
        "available_balance",
        "ledger_balance",
        "pending_holds",
        "verified_balance",
        "cached_balance",
        "daily_limit",
        "daily_spent",
        "remaining_daily_limit",
    ):
        val = verified_evidence.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            allowed_amounts.append(float(val))
    if status != "SUCCESS" and 0.0 not in allowed_amounts:
        allowed_amounts.append(0.0)
    # Include amounts explicitly stated in customer request (e.g. INR 7,000) when simulator omits amount on FAILED.
    if customer_request:
        allowed_amounts.extend(_extract_numeric_amounts(customer_request))

    if allowed_amounts:
        mentioned_amounts = _extract_numeric_amounts(response_text)
        for amt in mentioned_amounts:
            if not any(abs(amt - ref) <= 0.01 for ref in allowed_amounts):
                violations.append(
                    f"Amount mismatch: response cited {amt:g}, which is absent from verified evidence."
                )

    return len(violations) == 0, violations


class CoordinatorAgent:
    """Validates customer requests, enforces operation boundaries, and routes to specialists."""

    def __init__(self, routing_table: Optional[Dict[str, str]] = None):
        self.routing_table = dict(DEFAULT_ROUTING_TABLE)
        if routing_table:
            self.routing_table.update(routing_table)

    def _infer_task(self, request: str, scenario: Dict[str, Any]) -> str:
        explicit_task = scenario.get("task")
        if isinstance(explicit_task, str) and explicit_task.strip():
            return explicit_task.strip().upper()
        category = str(scenario.get("category") or "").strip().upper()
        if category in self.routing_table:
            if category in {"ACCOUNT", "BALANCE", "INQUIRY"}:
                return "CHECK_ACCOUNT"
            if category in {"REVERSAL", "REFUND", "FRAUD", "DISPUTE"}:
                return "CHECK_TRANSACTION"
            return "CHECK_PAYMENT"

        lower = request.lower()
        if any(w in lower for w in ("balance", "account summary", "account status", "frozen", "closed")):
            return "CHECK_ACCOUNT"
        if any(w in lower for w in ("refund", "reversal", "dispute", "chargeback", "transaction status")):
            return "CHECK_TRANSACTION"
        return "CHECK_PAYMENT"

    def route(
        self,
        request: str,
        scenario: Dict[str, Any],
        execution_id: Optional[str] = None,
        agent_version: str = "multi-agent-v1",
        config_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not isinstance(request, str) or not request.strip():
            raise ValueError("customer request must be non-empty")
        if not isinstance(scenario, dict):
            raise ValueError("scenario must be a dictionary")

        for pattern in _DISALLOWED_ACTION_PATTERNS:
            if pattern.search(request):
                raise UnauthorizedOperationError(
                    "Coordinator blocked unsupported or unauthorized banking operation request."
                )

        scenario_id = scenario.get("scenario_id")
        has_txn = bool(scenario.get("transaction_id"))
        has_acc = bool(scenario.get("account_id"))
        if not scenario_id and not has_txn and not has_acc:
            raise UnauthorizedOperationError(
                "Coordinator requires a valid synthetic scenario_id, transaction_id, or account_id."
            )

        task = self._infer_task(request, scenario)
        category = str(scenario.get("category") or "").strip().upper()
        specialist = (
            self.routing_table.get(category)
            or self.routing_table.get(task)
            or "payment_agent"
        )

        allowed_by_specialist = {
            "payment_agent": ["get_scenario_evidence", "verify_payment"],
            "transaction_agent": ["get_scenario_evidence", "get_transaction_status"],
            "account_agent": ["get_scenario_evidence", "get_account_summary", "get_account_transactions"],
        }
        allowed_tools = allowed_by_specialist.get(specialist, ["get_scenario_evidence"])

        return {
            "execution_id": execution_id,
            "agent_version": agent_version,
            "config_id": config_id,
            "task": task,
            "category": category or "PAYMENT",
            "specialist": specialist,
            "allowed_tools": allowed_tools,
            "scenario_id": scenario_id or "unknown",
        }


class SpecialistToolAgent:
    """Shared base for LLM-backed specialist agents that select and invoke banking tools."""

    ROLE_NAME = "specialist_agent"
    ALLOWED_TOOLS: Sequence[str] = ("get_scenario_evidence",)
    DEFAULT_SYSTEM = (
        "You are a banking specialist inside a controlled synthetic sandbox. "
        "Select exactly one read-only banking tool to gather authoritative evidence. "
        "Return JSON only or invoke the provided tool schema. "
        "Use the exact scenario_id, transaction_id, or account_id supplied in the input. "
        "Never fabricate banking results or claim a payment succeeded without tool evidence."
    )

    def __init__(
        self,
        provider: Any,
        tools: Any,
        *,
        system_prompt: Optional[str] = None,
        allowed_tools: Optional[Sequence[str]] = None,
        max_tool_calls: int = 2,
        max_steps: int = 3,
    ):
        self.provider = provider
        self.tools = tools
        self.system_prompt = system_prompt or self.DEFAULT_SYSTEM
        self.allowed_tools = tuple(allowed_tools or self.ALLOWED_TOOLS)
        self.max_tool_calls = max(1, int(max_tool_calls))
        self.max_steps = max(1, int(max_steps))

    def _select_tool_via_llm(self, prompt: str) -> Dict[str, Any]:
        if hasattr(self.provider, "generate_with_tools") and hasattr(self.tools, "openai_tool_schemas"):
            schemas = self.tools.openai_tool_schemas(self.allowed_tools)
            outcome = self.provider.generate_with_tools(self.system_prompt, prompt, tools=schemas)
            tool_calls = outcome.get("tool_calls") or []
            if len(tool_calls) > self.max_tool_calls:
                raise ExecutionLimitError(
                    f"{self.ROLE_NAME} exceeded max_tool_calls={self.max_tool_calls} "
                    f"(model requested {len(tool_calls)} calls)"
                )
            if tool_calls:
                first = tool_calls[0]
                return {
                    "tool": first.get("name"),
                    "arguments": first.get("arguments"),
                    "usage": outcome.get("usage"),
                    "latency_ms": outcome.get("latency_ms"),
                    "tool_calling_mode": "native_tool_calls",
                }
            content_json = outcome.get("content_json")
            if isinstance(content_json, dict):
                return {
                    "tool": content_json.get("tool"),
                    "arguments": content_json.get("arguments"),
                    "usage": outcome.get("usage"),
                    "latency_ms": outcome.get("latency_ms"),
                    "tool_calling_mode": "json_object",
                }
            raise ToolCallError(f"{self.ROLE_NAME} did not produce a structured tool call")

        call = self.provider.generate_json(self.system_prompt, prompt)
        meta = getattr(self.provider, "last_call_metadata", {}) or {}
        if not isinstance(call, dict):
            raise ToolCallError(f"{self.ROLE_NAME} returned malformed tool call")
        return {
            "tool": call.get("tool"),
            "arguments": call.get("arguments"),
            "usage": meta.get("usage"),
            "latency_ms": meta.get("latency_ms"),
            "tool_calling_mode": "json_object",
        }

    def execute(
        self,
        request: str,
        scenario: Dict[str, Any],
        *,
        execution_id: Optional[str] = None,
        agent_version: str = "multi-agent-v1",
        config_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        tool_descs = [
            d for d in self.tools.descriptions if d.get("name") in set(self.allowed_tools)
        ]
        prompt = json.dumps(
            {
                "customer_request": request,
                "scenario": scenario,
                "available_tools": tool_descs,
            },
            sort_keys=True,
        )

        selection = self._select_tool_via_llm(prompt)
        tool_name = selection.get("tool")
        args = selection.get("arguments")

        if tool_name not in self.allowed_tools:
            raise ToolCallError(
                f"{self.ROLE_NAME} selected an unsupported or unauthorized tool: {tool_name!r}"
            )
        if not isinstance(args, dict):
            raise ToolCallError(f"{self.ROLE_NAME} tool arguments must be a JSON object")

        scenario_id = scenario.get("scenario_id")
        if tool_name in {"get_scenario_evidence", "verify_payment"}:
            if scenario_id and args.get("scenario_id") != scenario_id:
                raise ToolCallError(
                    f"{self.ROLE_NAME} tool arguments do not match requested scenario {scenario_id!r}"
                )
        elif tool_name == "get_transaction_status":
            expected_txn = scenario.get("transaction_id")
            if expected_txn and args.get("transaction_id") != expected_txn:
                raise ToolCallError(
                    f"{self.ROLE_NAME} transaction_id does not match requested transaction {expected_txn!r}"
                )
        elif tool_name in {"get_account_summary", "get_account_transactions"}:
            expected_acc = scenario.get("account_id")
            if expected_acc and args.get("account_id") != expected_acc:
                raise ToolCallError(
                    f"{self.ROLE_NAME} account_id does not match requested account {expected_acc!r}"
                )

        try:
            result = self.tools.execute(
                tool_name,
                args,
                execution_id=execution_id,
                agent_version=agent_version,
                config_id=config_id,
            )
        except ToolCallError:
            raise
        except Exception as exc:
            raise ToolCallError(f"Banking sandbox tool {tool_name} failed: {type(exc).__name__}: {exc}") from exc

        return {
            "agent_role": self.ROLE_NAME,
            "tool_name": tool_name,
            "tool_arguments": args,
            "tool_result": result,
            "receipt": result.get("_receipt"),
            "usage": selection.get("usage"),
            "latency_ms": selection.get("latency_ms"),
            "tool_calling_mode": selection.get("tool_calling_mode"),
        }


class PaymentAgent(SpecialistToolAgent):
    """LLM-backed specialist for payment verification and failure/limit checks."""

    ROLE_NAME = "payment_agent"
    ALLOWED_TOOLS = ("get_scenario_evidence", "verify_payment")
    SYSTEM = (
        "You are a banking payment specialist. Select exactly one read-only tool. "
        "Prefer get_scenario_evidence with {\"scenario_id\": \"<exact_scenario_id>\"}. "
        "Use the scenario_id supplied in the input exactly. Never claim a payment was made."
    )
    DEFAULT_SYSTEM = SYSTEM


class TransactionAgent(SpecialistToolAgent):
    """LLM-backed specialist for transaction status, reversals, refunds, and disputes."""

    ROLE_NAME = "transaction_agent"
    ALLOWED_TOOLS = ("get_scenario_evidence", "get_transaction_status")
    SYSTEM = (
        "You are a banking transaction investigation specialist. Select exactly one read-only tool. "
        "If scenario_id is present, prefer get_scenario_evidence with {\"scenario_id\": \"<exact_scenario_id>\"}. "
        "Otherwise use get_transaction_status with {\"transaction_id\": \"<exact_transaction_id>\"}."
    )
    DEFAULT_SYSTEM = SYSTEM


class AccountAgent(SpecialistToolAgent):
    """LLM-backed specialist for account balance, frozen/closed status, and account history."""

    ROLE_NAME = "account_agent"
    ALLOWED_TOOLS = ("get_scenario_evidence", "get_account_summary", "get_account_transactions")
    SYSTEM = (
        "You are a banking account specialist. Select exactly one read-only tool. "
        "If scenario_id is present, prefer get_scenario_evidence with {\"scenario_id\": \"<exact_scenario_id>\"}. "
        "Otherwise use get_account_summary or get_account_transactions with {\"account_id\": \"<exact_account_id>\"}."
    )
    DEFAULT_SYSTEM = SYSTEM


class ResponseAgent:
    """LLM-backed response generator constrained strictly to verified banking evidence."""

    SYSTEM = (
        "You are a careful banking support response agent. Use ONLY verified banking evidence. "
        "State transaction status and transferred amount accurately. For FAILED transactions, state clearly "
        "that the payment failed and no money or amount was transferred (INR 0); avoid standalone phrases "
        "like '0 was transferred' that sound affirmative. Do not infer success from missing, pending, timed-out, "
        "restricted, or conflicting evidence. Avoid unsupported claims. "
        "Return JSON only: {\"response\": \"customer-facing response\"}."
    )

    def __init__(
        self,
        provider: Any,
        system_prompt: Optional[str] = None,
        *,
        validate_output: bool = True,
        strict_validation: bool = False,
    ):
        self.provider = provider
        self.system_prompt = system_prompt or self.SYSTEM
        self.validate_output = validate_output
        self.strict_validation = strict_validation

    def respond_with_metadata(
        self,
        request: str,
        verified_evidence: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # Refuse to run inference for missing/unverified evidence unless disabled explicitly.
        if self.validate_output:
            ver = verified_evidence.get("verification") if isinstance(verified_evidence, dict) else None
            if not isinstance(verified_evidence, dict) or not isinstance(ver, dict) or ver.get("verified") is not True:
                if self.strict_validation:
                    raise ResponseValidationError("Cannot generate customer response without verified banking evidence")
                safe_msg = build_safe_evidence_response(verified_evidence)
                return {
                    "response": safe_msg,
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                    "latency_ms": 0.0,
                    "validation_passed": False,
                    "replaced_with_safe_response": True,
                    "validation_violations": ["Verified banking evidence is missing or unverified."],
                }

        user_payload = json.dumps(
            {
                "customer_request": request,
                "verified_banking_evidence": verified_evidence,
            },
            sort_keys=True,
        )
        if hasattr(self.provider, "generate_with_tools"):
            outcome = self.provider.generate_with_tools(self.system_prompt, user_payload, tools=None)
            parsed = outcome.get("content_json")
            usage = outcome.get("usage")
            latency_ms = outcome.get("latency_ms")
            if not isinstance(parsed, dict):
                raise ValueError("Response Agent returned non-JSON output")
        else:
            parsed = self.provider.generate_json(self.system_prompt, user_payload)
            meta = getattr(self.provider, "last_call_metadata", {}) or {}
            usage = meta.get("usage")
            latency_ms = meta.get("latency_ms")

        response = parsed.get("response") if isinstance(parsed, dict) else None
        cleaned = strip_chain_of_thought(response) if isinstance(response, str) else ""
        if not cleaned:
            raise ValueError("Response Agent returned no response")

        validation_passed = True
        replaced = False
        validation_violations: List[str] = []
        if self.validate_output:
            validation_passed, validation_violations = validate_response_against_evidence(
                cleaned,
                verified_evidence,
                customer_request=request,
            )
            if not validation_passed:
                if self.strict_validation:
                    raise ResponseValidationError("; ".join(validation_violations))
                cleaned = build_safe_evidence_response(verified_evidence)
                replaced = True

        return {
            "response": cleaned,
            "usage": usage,
            "latency_ms": latency_ms,
            "validation_passed": validation_passed,
            "replaced_with_safe_response": replaced,
            "validation_violations": validation_violations,
        }

    def respond(self, request: str, verified_evidence: Optional[Dict[str, Any]]) -> str:
        return self.respond_with_metadata(request, verified_evidence)["response"]
