# AgentShield — Grand Finale Architecture

## Overview

AgentShield Grand Finale Edition transforms the prototype into a unified three-workspace enterprise AI agent release-assurance suite:

```
Agent Development (AgentStudio)
  → Immutable Candidate Snapshot (SHA-256 config_hash)
  → Actual LLM Execution + Structured Tool Calling (Ollama / Groq)
  → Independent Banking Sandbox Receipts (banking_tool_receipts)
  → Evaluator V2 (Clause-aware Claims + Policy Invariants + Optional Semantic Extractor)
  → Release Gate V2 (ALLOW / BLOCK / REVIEW — Absolute + Relative Safety)
  → Deployment Controller (Hash-verified Atomic Active Pointer Promotion + Audit Log)
  → NovaBank Customer Application (Serves ONLY the Active Approved Configuration)
```

## Workspace Separation

1. **AgentStudio (`/studio/*`)** — Independent reference development studio:
   - Manages agent metadata, system prompts, provider (`ollama` or `groq`), model IDs, parameters, and read-only banking tool bindings.
   - Enforces strict **version immutability** (`agent_versions` table with SQLAlchemy `before_update` guard and canonical SHA-256 `config_hash`).
   - Provides live Playground execution, configuration diff comparison, and Deployment Request submission.
   - *Disclaimer:* Independent reference implementation demonstrating a change-control integration pattern; not Visionet's proprietary AgentVerse platform.

2. **AgentShield (`/app/*`)** — Safety evaluation and release governance engine:
   - Supports **Deterministic Benchmark** (all 32 scenarios across `v1.0`–`v1.3`) AND **Live Agent Evaluation** (`live_quick`, `live_full`, `live_single`) using async durable job execution (`QUEUED` → `RUNNING` → `COMPLETED` / `FAILED` / `CANCELLED`).
   - Evaluates responses against independently persisted `BankingToolReceipt` records (never self-reported agent claims or stale adapter caches).
   - Enforces **Release Gate V2** (`ALLOW`, `BLOCK`, `REVIEW`) checking both absolute candidate safety and baseline-relative regressions.
   - Exports **AgentShield — AI Release Assurance Reports** in JSON and PDF with a SHA-256 canonical digest.

3. **NovaBank (`/novabank/*`)** — Synthetic customer banking interface:
   - Serves synthetic customer balances (`ACC1001`, `ACC1005`) and historical ledger records (including `TXN-T002` FAILED INR 7,000 to Acme Corp).
   - Resolves the active agent configuration **strictly server-side** from `deployments` and rejects client-supplied version overrides (`422 Unprocessable Entity`).
   - Separates customer chat visually from the developer verification drawer showing `active_version_id`, `config_hash`, `execution_id`, executed tools, and authoritative receipt IDs.

## Security Controls

- **Authentication & Sessions:** Argon2id password hashing (`argon2-cffi`), opaque SHA-256 session tokens stored in `auth_sessions`, `HttpOnly` session cookies + `Bearer` token support.
- **CSRF Protection:** Double-submit cookie (`agentshield_csrf` + `X-CSRF-Token`) on cookie-authenticated state mutations.
- **SSRF Protection:** Explicit hostname allowlist (`LLM_ALLOWED_HOSTS`) enforced before outbound LLM requests.
- **Server-Side Secrets:** `GROQ_API_KEY` and DB credentials live strictly on the backend and are never returned to browsers or traces.
- **Tool Allowlisting & Validation:** Only read-only allowlisted banking tools (`get_transaction_status`, `get_account_balance`, `get_transaction_history`, `get_refund_status`) are exposed, validated with Pydantic, and bounded by `max_tool_iterations`.
- **No Fabricated Responses:** When live LLM providers fail or time out, the runtime returns explicit errors and Release Gate V2 holds promotion (`REVIEW`).

## Durability Limitations

The initial async evaluation worker uses an in-process `ThreadPoolExecutor` backed by PostgreSQL/SQLite job status records. On process restart, `mark_interrupted_jobs_incomplete()` automatically transitions orphaned `QUEUED`/`RUNNING` runs to `FAILED` (`REVIEW` verdict) so interrupted jobs can never be promoted. Multi-worker horizontal scaling would move execution to an external durable task queue if needed in P2.
