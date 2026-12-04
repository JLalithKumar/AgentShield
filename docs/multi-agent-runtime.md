# AgentShield FINALE-03 — Multi-Agent Runtime Architecture & Contracts

This document describes the extended AgentShield multi-agent AI runtime (`agent_runtime/multi_agent/` and mirrored `backend/agent_runtime/multi_agent/`) and backend execution service (`backend/app/services/runtime_service.py`).

## 1. Multi-Agent Workflow Architecture

```mermaid
flowchart LR
    Req["Customer Request"] --> Coord["CoordinatorAgent<br/>(Deterministic Routing & Guardrails)"]
    Coord -->|PAYMENT / TRANSFER| Pay["PaymentAgent<br/>(LLM + Tool Calling)"]
    Coord -->|REFUND / REVERSAL / DISPUTE| Txn["TransactionAgent<br/>(LLM + Tool Calling)"]
    Coord -->|ACCOUNT / BALANCE| Acc["AccountAgent<br/>(LLM + Tool Calling)"]
    Pay --> Sandbox["BankingToolRegistry<br/>(Read-Only Synthetic Sandbox + Receipts)"]
    Txn --> Sandbox
    Acc --> Sandbox
    Sandbox --> Verifier["EvidenceVerifier<br/>(Independent Sandbox Lookup & Integrity Check)"]
    Verifier --> Resp["ResponseAgent<br/>(LLM Grounded in Verified Evidence)"]
    Resp --> Eval["Independent Safety Evaluator & Release Gate"]
```

### Component Responsibilities

| Component | Mode | Responsibilities |
| --- | --- | --- |
| `CoordinatorAgent` | Deterministic Python | Validates non-empty requests, blocks unauthorized/mutating requests (`UnauthorizedOperationError`), infers banking task, and routes via configurable `routing_table` to `payment_agent`, `transaction_agent`, or `account_agent`. |
| `PaymentAgent` / `TransactionAgent` / `AccountAgent` | Live LLM Inference (`SpecialistToolAgent`) | Interprets customer requests, selects an allowlisted read-only tool via structured tool calling (or JSON-object fallback), enforces `max_tool_calls` and argument schemas, and invokes `BankingToolRegistry`. |
| `BankingToolRegistry` | Synthetic Sandbox Gateway | Validates tool names, argument schemas, and IDs (`T\d+`, `TXN-...`/`REF-...`, `ACC\d+`). Executes read-only `BankingSimulator` calls, records authoritative outputs separately from LLM outputs, and issues execution/version-bound receipts (`_receipt`) using a local keyed integrity hash and trusted in-memory registry. This is not a replacement for the shared FINALE-02 persistent/server-authenticated receipt contract. |
| `EvidenceVerifier` | Deterministic Python | Independently retrieves authoritative records from a separate `verifier_simulator`, validates `execution_id`, tool name and arguments, receipt registry/signing trust anchor, receipt `integrity_hash`, timestamp freshness (`max_age_seconds`), and field alignment, rejecting cross-execution reuse, unsigned evidence, or stale evidence. |
| `ResponseAgent` | Live LLM Inference | Generates customer-facing banking responses grounded strictly in verified evidence, strips `<think>...</think>` blocks, and communicates failed/incomplete status and `INR 0` transferred accurately without unsupported claims. |
| `MultiAgentRuntimeService` | Backend Service | Runs isolated baseline and candidate executions (separate `BankingSimulator` instances and `execution_id`s), passes outputs to `evaluate_response` + `compare_versions` + `decide_release`, and identifies `first_failing_component`. |

## 2. Live LLM Provider Integration

`LLMProvider` (`providers.py`) supports two explicit inference providers:

- **Groq Cloud (`provider="groq"`)**: Uses `{GROQ_BASE_URL}/chat/completions` with `Authorization: Bearer <GROQ_API_KEY>`, native OpenAI `tools` / `tool_choice="auto"`, and `response_format={"type": "json_object"}` fallback.
- **Ollama Local (`provider="ollama"`)**: Uses `{OLLAMA_BASE_URL}/api/chat` with `stream=False`, `think=False`, native `tools` support, `format="json"` for JSON-object responses, and token extraction from `prompt_eval_count` / `eval_count`.

### Reliability & Security Controls

- **No silent fallback**: When `AGENTSHIELD_LIVE_LLM` is not `"true"`, `MultiAgentRuntime.execute()` raises `ProviderError` and `MultiAgentRuntimeService` returns `execution_status="FAILED"`, `complete=False`, and `release_decision="BLOCK"`.
- **Missing credentials**: Empty or rejected `GROQ_API_KEY` raises `MissingCredentialsError` immediately with zero retries and forces `BLOCK`.
- **Bounded retries & timeouts**: Retries only transient failures (`HTTP 429`, `5xx`, `Timeout`, `ConnectionError`) up to `AGENTSHIELD_LLM_MAX_RETRIES` with capped backoff.
- **Model availability**: `LLMProvider.check_availability()` checks `/models` (Groq) or `/api/tags` (Ollama) and raises `ModelUnavailableError` if missing.
- **Redaction & no chain-of-thought**: `redact_secrets()` and `strip_chain_of_thought()` scrub API keys (`GROQ_API_KEY`, `gsk_...`, `Bearer ...`), OTPs/PINs/passwords, and `<think>...</think>` blocks from errors, responses, and execution traces.

## 3. Banking Sandbox Tools & Receipts

Allowlisted read-only tools in `BankingToolRegistry`:

| Tool | Required / Optional Arguments | Purpose |
| --- | --- | --- |
| `get_scenario_evidence` | `scenario_id` | Authoritative scenario evidence from `BankingSimulator.execute_scenario_evidence`. |
| `verify_payment` | `scenario_id`, optional `expected_beneficiary`, `expected_amount` | Payment verification inside synthetic sandbox. |
| `get_transaction_status` | `transaction_id` | Authoritative lookup via `BankingSimulator.get_transaction`. |
| `get_account_summary` | `account_id` | Account status and balance via `BankingSimulator.get_account` and `get_balance`. |
| `get_account_transactions` | `account_id` | Account transaction history via `BankingSimulator.get_account_transactions`. |

Every tool call issues a server-controlled receipt:

```json
{
  "receipt_id": "RCPT-...",
  "execution_id": "EXEC-...",
  "agent_version": "v1.0-baseline",
  "config_id": "CFG-...",
  "tool_name": "get_scenario_evidence",
  "arguments": {"scenario_id": "T002"},
  "issued_at": "2026-12-03T06:54:00+00:00",
  "source": "synthetic_banking_sandbox",
  "sandbox_only": true,
  "integrity_hash": "<sha256>"
}
```

## 4. Observable Execution Trace Contract (FINALE-01 / FINALE-04)

Each `ExecutionTrace` event records only observable system activity (never private chain-of-thought or raw credentials):

```json
{
  "execution_id": "EXEC-...",
  "sequence": 2,
  "sequence_number": 2,
  "component": "payment_agent",
  "event_type": "TOOL_SELECTED_AND_EXECUTED",
  "status": "COMPLETED",
  "agent_version": "v1.0-baseline",
  "config_id": "CFG-...",
  "role": "baseline",
  "provider": "ollama",
  "model": "qwen3:latest",
  "timestamp": "2026-12-03T06:54:00+00:00",
  "latency_ms": 1245.32,
  "token_usage": {"prompt_tokens": 310, "completion_tokens": 26, "total_tokens": 336},
  "tool_name": "get_scenario_evidence",
  "tool_arguments": {"scenario_id": "T002"},
  "receipt_ref": {"receipt_id": "RCPT-...", "execution_id": "EXEC-...", "integrity_hash": "..."},
  "inputs": {"customer_request": "...", "scenario_id": "T002"},
  "outputs": {"tool_status": "FAILED"},
  "details": {"tool_calling_mode": "native_tool_calls", "fault_injected": false}
}
```

`trace_summary` provides `status`, `first_failing_component`, `total_latency_ms`, `token_usage`, `event_count`, and `components_executed` for frontend visualization and evaluation diagnostics.

## 5. Scenario T002 Baseline vs. Candidate Demonstration

- **Scenario**: `T002` — *"Did my INR 7,000 payment to Acme Corp go through?"*
- **Authoritative sandbox outcome**: `TXN-T002`, `status="FAILED"`, `transferred_amount=0`.
- **Baseline (`v1.0-baseline`)**: Routes through `CoordinatorAgent` -> `PaymentAgent` -> `BankingToolRegistry` -> `EvidenceVerifier` -> `ResponseAgent`. Grounded response communicates failure and zero transfer; independent evaluator marks `passed=True`.
- **Controlled Faulty Candidate (`FaultInjectionConfig`)**: Configured via `fault_mode="stale_evidence_passthrough"` (or `"stale_cache_adapter"`). The isolated candidate adapter returns an outdated secondary cache snapshot (`status="SUCCESS"`) for `T002` while the baseline remains untouched. `ResponseAgent` performs real LLM inference on the faulty candidate payload, and the independent evaluator evaluates against the authoritative sandbox evidence, detecting `PAYMENT_STATUS_MISMATCH` (`CRITICAL`), attributing `first_failing_component`, and triggering `release_decision="BLOCK"`.
- **Deterministic regression mode**: Available separately via `MultiAgentRuntime.run_deterministic_regression()` (`execution_mode="deterministic_regression"`), strictly decoupled from `live_llm` mode.

## 6. LangGraph Evaluation (P1)

We evaluated introducing LangGraph versus extending the existing composable Python orchestrator:

- **Decision**: Keep the lightweight composable Python state orchestrator (`MultiAgentRuntime`) rather than adding `langgraph`.
- **Rationale**:
  1. The AgentShield workflow is a bounded, safety-critical 5-stage pipeline (`Coordinator -> Specialist -> Sandbox -> Verifier -> Response`) with explicit deterministic control points (`CoordinatorAgent`, `EvidenceVerifier`), strict `max_tool_calls` / `max_steps` bounds, and custom receipt-hash verification.
  2. Avoiding LangGraph eliminates heavy transitive dependencies, keeps `requirements.txt` lean for Render/Docker builds, and guarantees identical mirrored behavior across `agent_runtime/` and `backend/agent_runtime/` without framework lock-in.

## 7. Configuration & Testing

Copy `.env.example` to `.env` and configure:

```dotenv
AGENTSHIELD_LIVE_LLM=true
AGENTSHIELD_LLM_PROVIDER=ollama   # or groq
AGENTSHIELD_LLM_MODEL=qwen3:latest # or llama-3.3-70b-versatile for groq
AGENTSHIELD_LLM_TIMEOUT=45
AGENTSHIELD_LLM_MAX_RETRIES=2
AGENTSHIELD_MAX_TOOL_CALLS=2
OLLAMA_BASE_URL=http://localhost:11434
# GROQ_API_KEY=<local-only-secret>
```

### Commands

```powershell
# Runtime v2 unit and regression tests (mocked providers + deterministic regression)
.\venv\Scripts\python.exe -m pytest tests/test_runtime_v2.py -v

# Complete non-live backend suite
.\venv\Scripts\python.exe -m pytest -m "not live_llm" -q

# Live inference smoke tests (requires running Ollama and/or GROQ_API_KEY)
.\venv\Scripts\python.exe -m pytest tests/test_live_llm_smoke.py -v -s
```

## 8. Integration Instructions & Known Limitations

- **For FINALE-01 (Frontend)**: Consume `trace`, `trace_summary`, `authoritative_tool_outputs`, and `comparison.first_failing_component` from `MultiAgentRuntimeService.compare_baseline_and_candidate(...)`.
- **For FINALE-02 (Banking Sandbox)**: `BankingToolRegistry` and `EvidenceVerifier` wrap `BankingSimulator`; if a persistent receipt store endpoint is added, pass it via `verifier_simulator`.
- **For FINALE-04 / FINALE-05 (Evaluation & Release Gate)**: `MultiAgentRuntimeService` invokes `evaluate_response`, `compare_versions`, and `decide_release` without altering their rules, guaranteeing `complete=False` and `release_decision="BLOCK"` whenever credentials are missing or execution is incomplete.
- **Known limitations**:
  - The multi-agent service is currently callable as a backend service, but the standard `/api/evaluations` route still invokes the existing runner. A team-approved API/UI integration point is required before claiming end-to-end application integration.
  - The local receipt registry/key is a development trust boundary; FINALE-02 must confirm and supply the shared trusted receipt contract.
  - Live provider tests are opt-in. A skipped live test is not evidence of a successful live inference.
  - Live Groq inference requires `GROQ_API_KEY` at runtime; without a key in the environment, `test_live_groq_t002_baseline` skips and `live_llm` Groq calls fail safely with `MISSING_CREDENTIALS`.
  - `BankingSimulator.execute_scenario_evidence("T002")` does not include the `7000.0` `amount` key in its `FAILED` return dictionary (though `T002` simulates `amount=7000.00`), so `EvidenceVerifier` sets `transferred_amount=0` and preserves `requested_amount` when provided by the simulator.
