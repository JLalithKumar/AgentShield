# AgentShield API Contract (V1 Backward-Compatible + Grand Finale V2)

All authenticated mutation endpoints require either:
- Cookie session (`agentshield_session`) + matching `X-CSRF-Token` header (`agentshield_csrf`), OR
- `Authorization: Bearer <session_token>`.

## Health & Scenarios
- `GET /health`, `GET /api/health` — Service health status.
- `GET /api/scenarios` — List all 32 naturally ordered synthetic banking scenarios.
- `GET /api/scenarios/{scenario_id}` — Retrieve single scenario specification.

## Authentication (`/api/auth`)
- `POST /api/auth/register` — Register user (Argon2id + session cookies).
- `POST /api/auth/login` — Authenticate user.
- `GET /api/auth/me` — Check session status.
- `POST /api/auth/logout` — Revoke server-side session token and clear cookies.

## AgentStudio (`/api/agents`, `/api/models`, `/api/tools`)
- `GET /api/agents` — List accessible agents with active deployment summary.
- `POST /api/agents` — Register a new agent owned by current user.
- `GET /api/agents/{agent_id}` — Get agent details and active version snapshot.
- `GET /api/agents/{agent_id}/active-version?environment=sandbox` — Get active approved version.
- `GET /api/agents/{agent_id}/versions` — List all immutable versions.
- `POST /api/agents/{agent_id}/versions` — Create new immutable candidate version with canonical SHA-256 `config_hash`.
- `GET /api/agents/{agent_id}/versions/{version_id}` — Retrieve specific immutable version.
- `GET /api/agents/{agent_id}/versions/compare?baseline_version_id=...&candidate_version_id=...` — Field-by-field diff.
- `POST /api/agents/{agent_id}/experiments` — Seed controlled sandbox experiment (`prompt_regression`, `stale_tool_adapter`, `corrected`).
- `POST /api/agents/{agent_id}/playground` — Execute live bounded LLM + tool-calling run against an immutable version.
- `GET /api/models` — Discover Ollama and Groq models with tool-calling support metadata.
- `GET /api/models/health` — Check Ollama & Groq availability (without leaking secrets).
- `GET /api/tools` — List allowlisted read-only banking sandbox tools and JSON schemas.

## Evaluations & Evidence (`/api/evaluations`, `/api/evidence`, `/api/policies`)
- `POST /api/evaluations`
  - **Mode 1 (`execution_mode: "deterministic"`, default):** Runs 32-scenario benchmark for `v1.0`..`v1.3` synchronously (`200 OK`).
  - **Mode 2 (`execution_mode: "live_quick" | "live_full" | "live_single"`):** Runs real LLM + tool calling comparing `baseline_version_id` and `candidate_version_id`. Supports `async_mode: true` (`QUEUED` → `RUNNING` → `COMPLETED` / `FAILED` / `CANCELLED`), `repeat_count`, `concurrency`, `timeout_seconds`, `require_full_coverage`.
- `GET /api/evaluations` — List user-owned evaluation runs.
- `GET /api/evaluations/{evaluation_id}` — Full evaluation summary and scenario results.
- `GET /api/evaluations/{evaluation_id}/results` — Scenario results & completion progress.
- `GET /api/evaluations/{evaluation_id}/verdict` — Release Gate V2 verdict (`ALLOW` | `BLOCK` | `REVIEW`), counts, and job status.
- `GET /api/evaluations/{evaluation_id}/traces` — Evidence traces, receipts, and tool calls.
- `POST /api/evaluations/{evaluation_id}/cancel` — Cancel an active evaluation job (sets `CANCELLED` / `REVIEW`).
- `GET /api/evidence/{execution_id}` — Inspect execution record and correlated `BankingToolReceipt`s.
- `GET /api/policies` — List deterministic safety policies enforced by Evaluator V2.

## Deployments & Audit (`/api/deployments`, `/api/audit`)
- `GET /api/deployments` — List active deployment pointers.
- `GET /api/deployments/requests` — List deployment requests and gate outcomes.
- `GET /api/deployments/audit-logs` — List immutable deployment audit log events.
- `POST /api/deployments` — Trigger the 13-step **Evaluate & Deploy** workflow. Atomically promotes ONLY when evaluation completes cleanly, hashes/baseline match, and Release Gate V2 returns `ALLOW`.
- `GET /api/deployments/{deployment_id}` — Inspect deployment or deployment request status.
- `POST /api/deployments/{deployment_id}/finalize` — Verify & finalize an async deployment request.
- `POST /api/deployments/{deployment_id}/rollback` — Authorized, audited rollback to a previously approved immutable version.
- `GET /api/audit/{evaluation_id}/json` — Download **AgentShield — AI Release Assurance Report** (JSON with SHA-256 integrity hash).
- `GET /api/audit/{evaluation_id}/pdf` — Download **AgentShield — AI Release Assurance Report** (PDF).

## NovaBank Customer Application (`/api/customer`)
- `GET /api/customer/active-agent` — Returns active server-enforced approved version metadata.
- `GET /api/customer/overview` — Synthetic account overview (`ACC1001`, `ACC1005`) and transaction history (`TXN-T002`, etc.).
- `POST /api/customer/chat` — Executes live LLM inference strictly using the server-side active approved version. Strictly forbids `version_id` or prompt override fields (`422`).
