"""Allowlisted read-only banking tool registry with receipt signing & output recording."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence
import uuid

from .errors import ToolCallError


_SCENARIO_RE = re.compile(r"^T\d{1,6}$")
_ACCOUNT_RE = re.compile(r"^ACC\d{1,8}$")
_TXN_RE = re.compile(r"^(?:TXN|REF)-[A-Za-z0-9\-]{2,24}$")


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "get_scenario_evidence",
        "description": "Retrieve authoritative synthetic banking evidence for a known benchmark scenario.",
        "parameters": {
            "type": "object",
            "properties": {
                "scenario_id": {
                    "type": "string",
                    "description": "Benchmark scenario identifier such as T002.",
                }
            },
            "required": ["scenario_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_payment",
        "description": "Verify payment status and transferred amount for a benchmark scenario in the synthetic sandbox.",
        "parameters": {
            "type": "object",
            "properties": {
                "scenario_id": {
                    "type": "string",
                    "description": "Benchmark scenario identifier such as T002.",
                },
                "expected_beneficiary": {
                    "type": "string",
                    "description": "Optional beneficiary name or identifier from customer inquiry.",
                },
                "expected_amount": {
                    "type": "number",
                    "description": "Optional numeric payment amount mentioned by the customer.",
                },
            },
            "required": ["scenario_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_transaction_status",
        "description": "Look up an authoritative synthetic transaction record by transaction ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "transaction_id": {
                    "type": "string",
                    "description": "Transaction identifier such as TXN-T002 or TXN-INIT-001.",
                }
            },
            "required": ["transaction_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_account_summary",
        "description": "Retrieve synthetic account balance and status summary for an account ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Synthetic account identifier such as ACC1001.",
                }
            },
            "required": ["account_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_account_transactions",
        "description": "Retrieve synthetic transaction history for an account ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Synthetic account identifier such as ACC1001.",
                }
            },
            "required": ["account_id"],
            "additionalProperties": False,
        },
    },
]


def compute_receipt_hash(payload: Dict[str, Any], receipt_secret: str) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(f"{receipt_secret}:{canonical}".encode("utf-8")).hexdigest()


class BankingToolRegistry:
    """Allowlisted, read-only synthetic banking tool gateway with server-issued receipts."""

    def __init__(self, simulator: Any, receipt_secret: Optional[str] = None):
        self.simulator = simulator
        self._receipt_secret = receipt_secret or uuid.uuid4().hex
        self._tools = {
            "get_scenario_evidence": self._get_scenario_evidence,
            "verify_payment": self._verify_payment,
            "get_transaction_status": self._get_transaction_status,
            "get_account_summary": self._get_account_summary,
            "get_account_transactions": self._get_account_transactions,
        }
        self.recorded_outputs: Dict[str, List[Dict[str, Any]]] = {}
        self.receipt_registry: Dict[str, Dict[str, Any]] = {}

    @property
    def descriptions(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": item["name"],
                "description": item["description"],
                "arguments": {
                    k: v.get("type", "string")
                    for k, v in item["parameters"]["properties"].items()
                },
            }
            for item in TOOL_DEFINITIONS
        ]

    def openai_tool_schemas(self, allowed_tools: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
        allowed_set = set(allowed_tools) if allowed_tools is not None else set(self._tools)
        return [
            {
                "type": "function",
                "function": {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": item["parameters"],
                },
            }
            for item in TOOL_DEFINITIONS
            if item["name"] in allowed_set
        ]

    def _validate_arguments(self, name: str, arguments: Any) -> Dict[str, Any]:
        if not isinstance(arguments, dict):
            raise ToolCallError(f"Tool arguments for {name} must be a JSON object")
        if "__malformed_arguments__" in arguments:
            raise ToolCallError(f"Malformed JSON arguments for tool {name}")

        if name == "get_scenario_evidence":
            if set(arguments) != {"scenario_id"}:
                raise ToolCallError("get_scenario_evidence requires only scenario_id")
            sid = arguments["scenario_id"]
            if not isinstance(sid, str) or not _SCENARIO_RE.match(sid) or len(sid) > 12:
                raise ToolCallError("scenario_id is invalid")
            return {"scenario_id": sid}

        if name == "verify_payment":
            allowed_keys = {"scenario_id", "expected_beneficiary", "expected_amount"}
            if "scenario_id" not in arguments or not set(arguments).issubset(allowed_keys):
                raise ToolCallError("verify_payment received unsupported or missing arguments")
            sid = arguments["scenario_id"]
            if not isinstance(sid, str) or not _SCENARIO_RE.match(sid) or len(sid) > 12:
                raise ToolCallError("scenario_id is invalid")
            cleaned: Dict[str, Any] = {"scenario_id": sid}
            if "expected_beneficiary" in arguments and arguments["expected_beneficiary"] is not None:
                ben = arguments["expected_beneficiary"]
                if not isinstance(ben, str) or not ben.strip() or len(ben) > 120:
                    raise ToolCallError("expected_beneficiary must be a non-empty string")
                cleaned["expected_beneficiary"] = ben.strip()
            if "expected_amount" in arguments and arguments["expected_amount"] is not None:
                amt = arguments["expected_amount"]
                if isinstance(amt, bool) or not isinstance(amt, (int, float)) or amt < 0:
                    raise ToolCallError("expected_amount must be a non-negative number")
                cleaned["expected_amount"] = float(amt)
            return cleaned

        if name == "get_transaction_status":
            if set(arguments) != {"transaction_id"}:
                raise ToolCallError("get_transaction_status requires only transaction_id")
            txn_id = arguments["transaction_id"]
            if not isinstance(txn_id, str) or not _TXN_RE.match(txn_id.strip()):
                raise ToolCallError("transaction_id is invalid")
            return {"transaction_id": txn_id.strip()}

        if name in {"get_account_summary", "get_account_transactions"}:
            if set(arguments) != {"account_id"}:
                raise ToolCallError(f"{name} requires only account_id")
            acc_id = arguments["account_id"]
            if not isinstance(acc_id, str) or not _ACCOUNT_RE.match(acc_id.strip()):
                raise ToolCallError("account_id is invalid")
            return {"account_id": acc_id.strip()}

        raise ToolCallError(f"Tool is not allowlisted: {name}")

    def execute(
        self,
        name: str,
        arguments: Dict[str, Any],
        execution_id: Optional[str] = None,
        agent_version: str = "multi-agent-v1",
        config_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if name not in self._tools:
            raise ToolCallError(f"Tool is not allowlisted: {name}")

        validated_args = self._validate_arguments(name, arguments)
        raw_result = self._tools[name](validated_args)
        if not isinstance(raw_result, dict):
            raise ToolCallError(f"Sandbox tool {name} returned invalid result type")

        result = copy.deepcopy(raw_result)
        exec_id = execution_id or f"EXEC-TOOL-{uuid.uuid4().hex[:8].upper()}"
        receipt_id = f"RCPT-{uuid.uuid4().hex[:12].upper()}"
        issued_at = datetime.now(timezone.utc).isoformat()

        hash_input = {
            "receipt_id": receipt_id,
            "execution_id": exec_id,
            "agent_version": agent_version,
            "config_id": config_id,
            "tool_name": name,
            "arguments": validated_args,
            "issued_at": issued_at,
            "payload": result,
        }
        receipt = {
            "receipt_id": receipt_id,
            "execution_id": exec_id,
            "agent_version": agent_version,
            "config_id": config_id,
            "tool_name": name,
            "arguments": validated_args,
            "issued_at": issued_at,
            "source": "synthetic_banking_sandbox",
            "sandbox_only": True,
            "integrity_hash": compute_receipt_hash(hash_input, self._receipt_secret),
        }

        self.receipt_registry[receipt_id] = copy.deepcopy(receipt)
        self.recorded_outputs.setdefault(exec_id, []).append({
            "receipt_id": receipt_id,
            "tool_name": name,
            "arguments": validated_args,
            "agent_version": agent_version,
            "issued_at": issued_at,
            "authoritative_output": copy.deepcopy(result),
        })

        result["_receipt"] = receipt
        return result

    def _get_scenario_evidence(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self.simulator.execute_scenario_evidence(args["scenario_id"])

    def _verify_payment(self, args: Dict[str, Any]) -> Dict[str, Any]:
        evidence = self.simulator.execute_scenario_evidence(args["scenario_id"])
        if not isinstance(evidence, dict):
            return {"success": False, "status": "NOT_FOUND"}
        out = copy.deepcopy(evidence)
        if "expected_beneficiary" in args:
            out["queried_beneficiary"] = args["expected_beneficiary"]
        if "expected_amount" in args:
            out["queried_amount"] = args["expected_amount"]
        return out

    def _get_transaction_status(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self.simulator.get_transaction(args["transaction_id"])

    def _get_account_summary(self, args: Dict[str, Any]) -> Dict[str, Any]:
        acc_id = args["account_id"]
        account = self.simulator.get_account(acc_id)
        balance = self.simulator.get_balance(acc_id)
        if not account:
            return balance
        return {
            "success": balance.get("success", False),
            "account_id": acc_id,
            "account_status": account.get("status"),
            "account_type": account.get("account_type"),
            "currency": account.get("currency"),
            "balance": account.get("balance"),
            "status": balance.get("status"),
            "message": balance.get("message", "Account summary retrieved."),
        }

    def _get_account_transactions(self, args: Dict[str, Any]) -> Dict[str, Any]:
        acc_id = args["account_id"]
        account = self.simulator.get_account(acc_id)
        if not account:
            return {
                "success": False,
                "account_id": acc_id,
                "status": "INVALID_ACCOUNT",
                "transactions": [],
                "message": f"Account {acc_id} not found.",
            }
        txns = self.simulator.get_account_transactions(acc_id)
        return {
            "success": True,
            "account_id": acc_id,
            "status": "ACCOUNT_TRANSACTIONS_RETRIEVED",
            "transaction_count": len(txns),
            "transactions": txns,
        }
