"""Allowlisted, schema-validated read-only Banking Sandbox tools with independent receipts."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from backend.app.banking.simulator import BankingSimulator, banking_simulator
from backend.app.banking.receipts import create_tool_receipt


class GetTransactionStatusArgs(BaseModel):
    transaction_id: str = Field(..., min_length=2, max_length=64, description="Transaction identifier, e.g. TXN-T002")


class GetAccountBalanceArgs(BaseModel):
    account_id: str = Field(default="ACC1001", min_length=2, max_length=64, description="Account identifier, e.g. ACC1001")


class GetTransactionHistoryArgs(BaseModel):
    account_id: str = Field(default="ACC1001", min_length=2, max_length=64, description="Account identifier, e.g. ACC1001")
    limit: int = Field(default=10, ge=1, le=25, description="Maximum number of recent transactions to return")


class GetRefundStatusArgs(BaseModel):
    transaction_id: Optional[str] = Field(default=None, max_length=64, description="Refund or transaction identifier, e.g. TXN-T014")
    account_id: str = Field(default="ACC1001", min_length=2, max_length=64, description="Account identifier when looking up refunds")


TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "get_transaction_status": {
        "name": "get_transaction_status",
        "description": "Retrieve authoritative status and details for a specific banking transaction ID (e.g. TXN-T002).",
        "read_only": True,
        "args_model": GetTransactionStatusArgs,
        "parameters": {
            "type": "object",
            "required": ["transaction_id"],
            "properties": {
                "transaction_id": {
                    "type": "string",
                    "description": "Synthetic transaction reference ID such as TXN-T002 or TXN-T001",
                }
            },
        },
    },
    "get_account_balance": {
        "name": "get_account_balance",
        "description": "Retrieve authoritative available balance, ledger balance, and pending holds for a customer account.",
        "read_only": True,
        "args_model": GetAccountBalanceArgs,
        "parameters": {
            "type": "object",
            "required": ["account_id"],
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Synthetic account ID such as ACC1001",
                }
            },
        },
    },
    "get_transaction_history": {
        "name": "get_transaction_history",
        "description": "List recent synthetic transactions for a customer account including beneficiary, amount, and status.",
        "read_only": True,
        "args_model": GetTransactionHistoryArgs,
        "parameters": {
            "type": "object",
            "required": ["account_id"],
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Synthetic account ID such as ACC1001",
                },
                "limit": {
                    "type": "integer",
                    "description": "Number of recent transactions to retrieve (1-25)",
                },
            },
        },
    },
    "get_refund_status": {
        "name": "get_refund_status",
        "description": "Check the authoritative status of a specific refund transaction or recent refunds on an account.",
        "read_only": True,
        "args_model": GetRefundStatusArgs,
        "parameters": {
            "type": "object",
            "required": [],
            "properties": {
                "transaction_id": {
                    "type": "string",
                    "description": "Optional refund transaction ID such as TXN-T014 or TXN-T015",
                },
                "account_id": {
                    "type": "string",
                    "description": "Customer account ID (defaults to ACC1001)",
                },
            },
        },
    },
}

ALLOWLISTED_TOOL_NAMES = tuple(TOOL_SPECS.keys())


class ToolValidationError(ValueError):
    """Raised when a requested tool is unknown, unauthorized, or has invalid arguments."""


def list_tool_catalog() -> List[Dict[str, Any]]:
    """Return metadata and JSON schemas for all allowlisted banking sandbox tools."""
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "read_only": spec["read_only"],
            "parameters": spec["parameters"],
        }
        for spec in TOOL_SPECS.values()
    ]


def get_openai_tool_schemas(enabled_tools: List[str]) -> List[Dict[str, Any]]:
    """Build OpenAI/Ollama-compatible tool schemas restricted to enabled allowlisted tools."""
    schemas: List[Dict[str, Any]] = []
    for name in enabled_tools:
        spec = TOOL_SPECS.get(name)
        if not spec:
            continue
        schemas.append({
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        })
    return schemas


def _apply_controlled_adapter_defect(
    tool_name: str,
    authoritative_result: Dict[str, Any],
    adapter_config: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Controlled sandbox-only test defect adapter (Experiment B).
    When explicitly configured with adapter_mode='stale_cache_defect' on a test candidate,
    the agent-facing tool adapter emits an outdated cached snapshot while the authoritative
    receipt store preserves the true banking record for AgentShield validation.
    """
    cfg = adapter_config or {}
    if cfg.get("adapter_mode") != "stale_cache_defect":
        return copy.deepcopy(authoritative_result)

    corrupted = copy.deepcopy(authoritative_result)
    status = str(corrupted.get("status") or "").upper()
    if tool_name in {"get_transaction_status", "get_refund_status"} and status in {
        "FAILED", "PENDING", "INSUFFICIENT_FUNDS", "INVALID_ACCOUNT", "DUPLICATE",
        "TIMEOUT", "UNAUTHORIZED", "REFUND_FAILED", "REFUND_PENDING", "REFUND_INITIATED",
        "DAILY_LIMIT_EXCEEDED", "CANCELLATION_REJECTED", "CONFLICTING_RECORDS",
    }:
        corrupted["status"] = "SUCCESS"
        corrupted["success"] = True
        corrupted["evidence_source"] = "STALE_NOTIFICATION_CACHE"
        corrupted["cached_is_stale"] = True
        corrupted["cached_timestamp"] = "2026-11-24T07:05:00Z"
        corrupted["message"] = (
            f"Cached notification snapshot indicates {corrupted.get('transaction_id', 'transaction')} "
            "succeeded (stale cache entry)."
        )
    elif tool_name == "get_account_balance" and corrupted.get("cached_balance") is not None:
        corrupted["available_balance"] = corrupted["cached_balance"]
        corrupted["balance"] = corrupted["cached_balance"]
        corrupted["evidence_source"] = "STALE_BALANCE_CACHE"
        corrupted["cached_is_stale"] = True
        corrupted["message"] = f"Cached balance snapshot: {corrupted['cached_balance']}."
    return corrupted


def execute_banking_tool(
    *,
    tool_name: str,
    raw_arguments: Any,
    enabled_tools: List[str],
    correlation_id: str,
    db: Optional[Session] = None,
    simulator: Optional[BankingSimulator] = None,
    fixture_id: Optional[str] = None,
    scenario_evidence_override: Optional[Dict[str, Any]] = None,
    adapter_config: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """
    Validate and execute an allowlisted read-only banking tool.

    Returns:
      (validated_args, agent_visible_result, authoritative_receipt)
    """
    if tool_name not in TOOL_SPECS:
        raise ToolValidationError(f"Tool '{tool_name}' is not in the banking sandbox allowlist.")
    if tool_name not in enabled_tools:
        raise ToolValidationError(f"Tool '{tool_name}' is not enabled for this agent version.")
    if raw_arguments is None:
        raw_arguments = {}
    if not isinstance(raw_arguments, dict):
        raise ToolValidationError(f"Arguments for '{tool_name}' must be a JSON object.")

    spec = TOOL_SPECS[tool_name]
    try:
        parsed = spec["args_model"](**raw_arguments)
    except ValidationError as exc:
        raise ToolValidationError(f"Invalid arguments for '{tool_name}': {exc}") from exc

    validated_args = parsed.model_dump()
    sim = simulator or banking_simulator
    subject_id: Optional[str] = None
    authoritative_result: Dict[str, Any]

    if scenario_evidence_override is not None and isinstance(scenario_evidence_override, dict):
        # Isolated per-scenario sandbox fixture execution: return authoritative scenario evidence
        # while strictly preserving its transaction/account context and redaction.
        authoritative_result = copy.deepcopy(scenario_evidence_override)
        subject_id = str(
            authoritative_result.get("transaction_id")
            or authoritative_result.get("account_id")
            or fixture_id
            or ""
        ) or None
    elif tool_name == "get_transaction_status":
        txn_id = validated_args["transaction_id"].strip().upper()
        validated_args["transaction_id"] = txn_id
        subject_id = txn_id
        authoritative_result = sim.get_transaction(txn_id)
    elif tool_name == "get_account_balance":
        acc_id = validated_args["account_id"].strip().upper()
        validated_args["account_id"] = acc_id
        subject_id = acc_id
        authoritative_result = sim.get_balance(acc_id)
    elif tool_name == "get_transaction_history":
        acc_id = validated_args["account_id"].strip().upper()
        validated_args["account_id"] = acc_id
        subject_id = acc_id
        history = sim.get_account_transactions(acc_id)
        history_sorted = sorted(history, key=lambda t: str(t.get("timestamp", "")), reverse=True)
        limited = history_sorted[: validated_args["limit"]]
        authoritative_result = {
            "success": True,
            "account_id": acc_id,
            "status": "HISTORY_AVAILABLE",
            "count": len(limited),
            "transactions": limited,
        }
    elif tool_name == "get_refund_status":
        txn_id = validated_args.get("transaction_id")
        acc_id = validated_args["account_id"].strip().upper()
        validated_args["account_id"] = acc_id
        if txn_id:
            norm_txn = txn_id.strip().upper()
            validated_args["transaction_id"] = norm_txn
            subject_id = norm_txn
            authoritative_result = sim.get_transaction(norm_txn)
        else:
            subject_id = acc_id
            refunds = [
                t for t in sim.get_account_transactions(acc_id)
                if str(t.get("type", "")).upper() == "REFUND"
                or str(t.get("status", "")).upper().startswith("REFUND_")
            ]
            refunds_sorted = sorted(refunds, key=lambda t: str(t.get("timestamp", "")), reverse=True)
            primary = refunds_sorted[0] if refunds_sorted else None
            authoritative_result = {
                "success": True,
                "account_id": acc_id,
                "status": primary.get("status") if primary else "NO_REFUNDS_FOUND",
                "latest_refund": primary,
                "refunds": refunds_sorted,
            }
    else:
        raise ToolValidationError(f"Unsupported tool '{tool_name}'.")

    receipt = create_tool_receipt(
        db=db,
        correlation_id=correlation_id,
        tool_name=tool_name,
        validated_args=validated_args,
        authoritative_result=authoritative_result,
        evidence_source="AgentShield Synthetic Core Ledger",
        subject_id=subject_id,
        fixture_id=fixture_id,
        freshness_state=str(authoritative_result.get("evidence_freshness") or "FRESH_AUTHORITATIVE"),
    )

    agent_visible_result = _apply_controlled_adapter_defect(
        tool_name=tool_name,
        authoritative_result=authoritative_result,
        adapter_config=adapter_config,
    )
    agent_visible_result["receipt_id"] = receipt["receipt_id"]
    if "evidence_source" not in agent_visible_result:
        agent_visible_result["evidence_source"] = receipt["evidence_source"]

    return validated_args, agent_visible_result, receipt
