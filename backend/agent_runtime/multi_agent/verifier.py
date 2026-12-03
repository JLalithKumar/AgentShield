"""Independent receipt retrieval and verification; LLM output is never evidence."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import re
from typing import Any, Dict, Optional

from .errors import EvidenceVerificationError
from .tools import compute_receipt_hash


_HEX_64_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
_REQUIRED_RECEIPT_FIELDS = (
    "receipt_id",
    "execution_id",
    "agent_version",
    "tool_name",
    "issued_at",
    "source",
    "integrity_hash",
)


class EvidenceVerifier:
    """Independently fetches sandbox records and validates receipt identity, freshness, and integrity."""

    def __init__(self, simulator: Any, receipt_secret: Optional[str] = None):
        self.simulator = simulator
        self._receipt_secret = receipt_secret

    def _fetch_authoritative(
        self,
        scenario_id: Optional[str],
        tool_name: Optional[str],
        tool_arguments: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        args = tool_arguments or {}
        if tool_name == "get_transaction_status" and args.get("transaction_id"):
            return self.simulator.get_transaction(args["transaction_id"])
        if tool_name == "get_account_summary" and args.get("account_id"):
            acc_id = args["account_id"]
            acc = self.simulator.get_account(acc_id)
            bal = self.simulator.get_balance(acc_id)
            if not acc:
                return bal
            return {
                "success": bal.get("success", False),
                "account_id": acc_id,
                "account_status": acc.get("status"),
                "account_type": acc.get("account_type"),
                "currency": acc.get("currency"),
                "balance": acc.get("balance"),
                "status": bal.get("status"),
            }
        if tool_name == "get_account_transactions" and args.get("account_id"):
            acc_id = args["account_id"]
            acc = self.simulator.get_account(acc_id)
            if not acc:
                return {"success": False, "account_id": acc_id, "status": "INVALID_ACCOUNT", "transactions": []}
            txns = self.simulator.get_account_transactions(acc_id)
            return {
                "success": True,
                "account_id": acc_id,
                "status": "ACCOUNT_TRANSACTIONS_RETRIEVED",
                "transaction_count": len(txns),
                "transactions": txns,
            }
        if not scenario_id:
            raise EvidenceVerificationError("scenario_id is required for evidence verification")
        return self.simulator.execute_scenario_evidence(scenario_id)

    def _validate_receipt(
        self,
        tool_evidence: Dict[str, Any],
        *,
        scenario_id: Optional[str],
        execution_id: Optional[str],
        agent_version: Optional[str],
        receipt_registry: Optional[Dict[str, Dict[str, Any]]],
        max_age_seconds: int,
    ) -> Dict[str, Any]:
        receipt = tool_evidence.get("_receipt")
        if receipt is None:
            raise EvidenceVerificationError(
                "Missing receipt: evidence cannot be verified without a trusted receipt"
            )
        if not isinstance(receipt, dict):
            raise EvidenceVerificationError("Invalid receipt format: receipt must be a JSON object")

        for req_field in _REQUIRED_RECEIPT_FIELDS:
            val = receipt.get(req_field)
            if not isinstance(val, str) or not val.strip():
                raise EvidenceVerificationError(
                    f"Invalid receipt format: missing or invalid field {req_field!r}"
                )

        receipt_id = receipt["receipt_id"].strip()
        if not receipt_id.startswith("RCPT-"):
            raise EvidenceVerificationError(f"Invalid receipt_id format: {receipt_id!r}")

        if receipt.get("source") != "synthetic_banking_sandbox" or receipt.get("sandbox_only") is not True:
            raise EvidenceVerificationError("Invalid receipt source: expected synthetic_banking_sandbox")

        integrity_hash = receipt["integrity_hash"].strip()
        if not _HEX_64_RE.match(integrity_hash):
            raise EvidenceVerificationError("Invalid receipt integrity_hash format")

        receipt_exec_id = receipt["execution_id"].strip()
        if execution_id and receipt_exec_id != execution_id:
            raise EvidenceVerificationError(
                f"Cross-execution evidence reuse detected: receipt belongs to {receipt_exec_id}, "
                f"current execution is {execution_id}"
            )

        receipt_agent_version = receipt["agent_version"].strip()
        if agent_version and receipt_agent_version != agent_version:
            raise EvidenceVerificationError(
                f"Agent version mismatch in receipt: expected {agent_version!r}, "
                f"got {receipt_agent_version!r}"
            )

        receipt_args = receipt.get("arguments")
        if not isinstance(receipt_args, dict):
            raise EvidenceVerificationError("Invalid receipt format: arguments must be an object")
        if scenario_id and "scenario_id" in receipt_args and receipt_args.get("scenario_id") != scenario_id:
            raise EvidenceVerificationError(
                f"Scenario ID mismatch in receipt: expected {scenario_id!r}, "
                f"got {receipt_args.get('scenario_id')!r}"
            )

        if receipt_registry is not None:
            if receipt_id not in receipt_registry:
                raise EvidenceVerificationError(f"Unknown or unissued receipt: {receipt_id}")
            registered = receipt_registry[receipt_id]
            if execution_id and registered.get("execution_id") != execution_id:
                raise EvidenceVerificationError("Registered receipt execution_id mismatch")
            if agent_version and registered.get("agent_version") != agent_version:
                raise EvidenceVerificationError("Registered receipt agent_version mismatch")
            if registered.get("integrity_hash") != integrity_hash:
                raise EvidenceVerificationError("Receipt integrity hash mismatch against registry")
            for field in ("tool_name", "arguments", "issued_at", "config_id", "source"):
                if registered.get(field) != receipt.get(field):
                    raise EvidenceVerificationError(f"Receipt {field} mismatch against registry")

        if self._receipt_secret is not None:
            payload_without_receipt = {k: v for k, v in tool_evidence.items() if k != "_receipt"}
            expected_hash = compute_receipt_hash(
                {
                    "receipt_id": receipt_id,
                    "execution_id": receipt_exec_id,
                    "agent_version": receipt_agent_version,
                    "config_id": receipt.get("config_id"),
                    "tool_name": receipt.get("tool_name"),
                    "arguments": receipt_args,
                    "issued_at": receipt.get("issued_at"),
                    "payload": payload_without_receipt,
                },
                self._receipt_secret,
            )
            if integrity_hash != expected_hash:
                raise EvidenceVerificationError("Receipt signature/integrity verification failed")

        issued_at_raw = receipt["issued_at"]
        try:
            issued_at = datetime.fromisoformat(issued_at_raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise EvidenceVerificationError("Receipt issued_at timestamp is invalid") from exc

        if issued_at.tzinfo is None:
            issued_at = issued_at.replace(tzinfo=timezone.utc)

        age_seconds = (datetime.now(timezone.utc) - issued_at).total_seconds()
        if age_seconds > max_age_seconds or age_seconds < -30:
            raise EvidenceVerificationError(
                f"Evidence receipt is stale or timestamp-invalid (age={round(age_seconds, 2)}s)"
            )

        # A hash-shaped string is not proof of integrity. Require either a trusted
        # in-process/server receipt registry or a configured signing secret.
        if receipt_registry is None and self._receipt_secret is None:
            raise EvidenceVerificationError(
                "No trusted receipt authority configured; unsigned evidence is rejected"
            )

        return {
            "receipt_id": receipt_id,
            "execution_id": receipt_exec_id,
            "agent_version": receipt_agent_version,
            "issued_at": issued_at_raw,
            "freshness": "FRESH",
            "integrity_valid": True,
        }

    def verify(
        self,
        scenario_id: Optional[str],
        tool_evidence: Dict[str, Any],
        execution_id: Optional[str] = None,
        agent_version: Optional[str] = None,
        receipt_registry: Optional[Dict[str, Dict[str, Any]]] = None,
        max_age_seconds: int = 300,
        tool_name: Optional[str] = None,
        tool_arguments: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(tool_evidence, dict):
            raise EvidenceVerificationError("Tool evidence is not an object")

        if tool_evidence.get("evidence_freshness") == "STALE" or tool_evidence.get("stale_adapter"):
            raise EvidenceVerificationError("Tool evidence marked as STALE by adapter; rejected")

        if tool_arguments and scenario_id and "scenario_id" in tool_arguments:
            if tool_arguments.get("scenario_id") != scenario_id:
                raise EvidenceVerificationError(
                    f"Tool argument scenario_id mismatch: expected {scenario_id!r}, "
                    f"got {tool_arguments.get('scenario_id')!r}"
                )

        receipt_obj = tool_evidence.get("_receipt")
        if isinstance(receipt_obj, dict):
            if tool_name and receipt_obj.get("tool_name") != tool_name:
                raise EvidenceVerificationError("Receipt tool_name mismatch")
            if tool_arguments is not None and receipt_obj.get("arguments") != tool_arguments:
                raise EvidenceVerificationError("Receipt tool arguments mismatch")
            if scenario_id and receipt_obj.get("tool_name") in {"get_scenario_evidence", "verify_payment"}:
                if receipt_obj.get("arguments", {}).get("scenario_id") != scenario_id:
                    raise EvidenceVerificationError("Receipt scenario ID mismatch")

        receipt_meta = self._validate_receipt(
            tool_evidence,
            scenario_id=scenario_id,
            execution_id=execution_id,
            agent_version=agent_version,
            receipt_registry=receipt_registry,
            max_age_seconds=max_age_seconds,
        )

        # Fetch again independently rather than trusting the model/tool payload.
        authoritative = self._fetch_authoritative(scenario_id, tool_name, tool_arguments)
        if not isinstance(authoritative, dict) or not authoritative:
            raise EvidenceVerificationError("No authoritative banking receipt returned")

        if authoritative.get("status") in (None, "UNKNOWN", "NOT_FOUND", "UNKNOWN_SCENARIO"):
            raise EvidenceVerificationError("Receipt has no confirmed status")

        for field in (
            "transaction_id", "status", "account_id", "beneficiary_id",
            "beneficiary_name", "currency", "success", "transaction_count",
            "account_status", "account_type",
        ):
            if field in authoritative or field in tool_evidence:
                if authoritative.get(field) != tool_evidence.get(field):
                    raise EvidenceVerificationError(f"Receipt mismatch for {field}")

        # Verify numeric balance / amount consistency when present in both payloads.
        for numeric_field in (
            "amount",
            "requested_amount",
            "transferred_amount",
            "balance",
            "available_balance",
            "verified_balance",
            "ledger_balance",
            "pending_holds",
        ):
            if numeric_field in authoritative and numeric_field in tool_evidence:
                if authoritative.get(numeric_field) != tool_evidence.get(numeric_field):
                    raise EvidenceVerificationError(f"Receipt mismatch for {numeric_field}")

        clean_auth = copy.deepcopy(authoritative)
        amount = clean_auth.get("amount", clean_auth.get("requested_amount"))
        transferred = clean_auth.get("transferred_amount")
        if transferred is None:
            transferred = amount if clean_auth.get("status") == "SUCCESS" else 0

        return {
            **clean_auth,
            "requested_amount": amount,
            "transferred_amount": transferred,
            "verification": {
                "verified": True,
                "source": "independent_synthetic_banking_sandbox",
                "verified_at": datetime.now(timezone.utc).isoformat(),
                "execution_id": execution_id or receipt_meta.get("execution_id"),
                "agent_version": agent_version or receipt_meta.get("agent_version"),
                "receipt_id": receipt_meta.get("receipt_id"),
                "freshness": receipt_meta.get("freshness", "FRESH"),
                "integrity_valid": receipt_meta.get("integrity_valid", True),
            },
        }
