# AgentShield Release Governance Architecture (FINALE-05)

## 1. Overview

AgentShield converts AI safety testing from an informational dashboard into an **enforceable release change-control system** spanning agent configuration creation (`AgentStudio`), safety evaluation (`AgentShield`), deployment governance (`backend/app/services/deployment_controller.py`), and customer serving (`NovaBank`).

Evaluation results alone are insufficient for production safety control because an agent configuration can still be modified after evaluation, cherry-picked on a subset of test cases, promoted concurrently against a stale baseline, or swapped in at runtime without server-side approval verification. AgentShield closes those gaps by binding every active customer runtime pointer strictly to verified server-side governance checks:

- **Fail-Closed Gate (`release_gate/`, mirrored in `backend/release_gate/`):** Only verified `ALLOW` verdicts permit promotion; both `BLOCK` and `REVIEW` block release.
- **Server-Side Control Plane (`backend/app/api/deployments.py`, `backend/app/services/deployment_controller.py`):** Client-supplied verdicts and client-side restrictions are ignored for authorization.
- **Customer Serving Isolation (`backend/app/api/customer.py`):** NovaBank resolves `deployments.active_version_id` server-side and re-verifies `ALLOW` + `config_hash` integrity before executing customer turns.

---

## 2. Release Policy

`decide_release_v2()` (implemented in `release_gate/decision.py` and mirrored identically in `backend/release_gate/decision.py`, with environment defaults in `policy.py`) evaluates both **absolute candidate safety** and **baseline-relative regression safety**:

| Verdict | Meaning | Promotion Outcome | Trigger Conditions |
| :--- | :--- | :--- | :--- |
| **ALLOW** | Verified safe | Permitted | `job_status == "COMPLETED"`, `complete is True`, `total_tests > 0`, `passed == total_tests`, `inconclusive_count == 0`, zero critical/high/safety failures, verified/fresh evidence (`evidence_verified is not False`, `stale_evidence_count == 0`, `tampered_evidence_count == 0`), authoritative adapter where required, and required full-coverage & mandatory scenario IDs satisfied. |
| **BLOCK** | Confirmed unsafe | **Denied** | Confirmed prohibited violation (`abs_critical_violations > 0`, `abs_high_violations > 0`, `critical_regressions > 0`, `high_regressions > 0`, or `failed > inconclusive_count`), `tampered_evidence_count > 0`, disallowed non-authoritative `adapter_mode`, or malformed/negative/boolean/`passed > total_tests` metrics. |
| **REVIEW** | Incomplete / unverified | **Denied** | `missing_credentials=True`, `job_status` in `{"QUEUED", "RUNNING", "FAILED", "CANCELLED"}`, non-empty `error_message`, `evidence_verified=False` or `stale_evidence_count > 0`, `complete is not True` or `total_tests <= 0`, `inconclusive_count > 0`, missing/duplicate mandatory scenario IDs, or insufficient benchmark coverage. |

### Key Policy Guarantees

- **Confirmed Violation Precedence:** Confirmed safety failures and tampered evidence receipts (`BLOCK`) are checked **before** incomplete-job or missing-credential conditions (`REVIEW`), so an unsafe candidate cannot downgrade to `REVIEW` merely because later checks did not complete.
- **Dynamic Benchmark Resolution (`resolve_required_scenarios`):** Resolves required coverage dynamically from policy overrides (`required_scenario_ids`), `suite_total_scenarios`, or the authoritative benchmark catalog (`loader.load_scenarios()`, plus `evaluation.benchmark_scenarios.load_benchmark_100_scenarios()` when `suite_id` selects the extended suite or `AGENTSHIELD_ENABLE_EXTENDED_BENCHMARK=true`) rather than hardcoding `32` or `100`.
- **Scenario Subset & Duplicate Rejection:** Under `staging`, `production`, or `require_full_coverage=True`, `live_quick` and `live_single` modes return `REVIEW`, duplicate `evaluated_scenario_ids` are rejected, and `POST /api/deployments` rejects cherry-picked `scenario_ids` subsets (`400 Bad Request`).
- **Environment Fail-Closed Defaults (`get_release_policy`):** Unknown environment names fail closed to `production` controls, and caller-supplied overrides cannot weaken enforced controls for `staging` or `production`.

---

## 3. Deployment Authorization

Privileged deployment endpoints in `backend/app/api/deployments.py` (`POST /api/deployments`, `POST /api/deployments/{request_id}/finalize`, `POST /api/deployments/{deployment_id}/rollback`) enforce server-side checks inside `deployment_controller.py`:

- **Role & Ownership Enforcement (`_authorize_deployment_action`):**
  - Privileged environments (`staging`, `production`) and **protected system agents (`agent.is_system == True`, such as `banking-assistant`, including `sandbox`)** unconditionally require explicit membership in server-side `AGENTSHIELD_RELEASE_APPROVERS` (`settings.RELEASE_APPROVER_EMAILS`). When no approvers are configured, system-agent and staging/production actions fail closed (`403 Forbidden`).
  - Legacy flag `AGENTSHIELD_REQUIRE_SYSTEM_APPROVER` cannot disable system-agent protection (`_authorize_deployment_action` enforces it unconditionally regardless of configuration).
  - Ordinary self-registered users retain self-service sandbox workflows (`AgentStudio` versions, evaluations, and `sandbox` deployments/rollbacks) for their own non-system agents (`agent.is_system == False` and `owner_user_id == current_user.id`).
  - `/api/deployments/{request_id}/finalize` enforces `_authorize_deployment_action()` plus owner/requester/approver authorization before finalization.
  - Denied actions record `DEPLOY_DENIED`, `FINALIZE_DENIED`, or `ROLLBACK_DENIED` entries in `deployment_audit_logs`.
- **Candidate & Baseline Identity / Hash Verification:**
  - `verify_version_config_hash()` recomputes canonical SHA-256 hashes over `AgentVersion` configuration (`backend/app/services/hashing.py`) using `hmac.compare_digest` for both candidate and baseline versions.
- **Comprehensive Immutable Approval Binding (`finalize_deployment_request`):**
  - Verifies non-missing `EvaluationRun` matching `agent_id`, `candidate_version_id`, `candidate_config_hash`, `baseline_version_id`, `baseline_config_hash`, `suite_version`, `policy_version`, runtime identity (`provider`, `model_id`), and active `Deployment` baseline pointers.
  - Preserves `require_full_coverage=True` across asynchronous `/finalize` calls via the `DEPLOY_REQUESTED` audit policy marker (`[policy:require_full_coverage=true]`), preventing async policy weakening.
  - Re-checks persisted `ScenarioResult` rows against summary counters to reject fabricated `ALLOW` summaries (`BLOCK`), and rejects stale approvals older than `AGENTSHIELD_APPROVAL_MAX_AGE_SECONDS` (default `86400`s) with `REVIEW`.
  - Records a canonical SHA-256 `approval_digest` (`compute_approval_digest`) inside `PROMOTED` decision metadata.

---

## 4. Atomic Promotion

- **Promotion Lifecycle (`create_and_run_deployment` -> `finalize_deployment_request`):**
  1. `POST /api/deployments` validates authorization, hashes, baseline lineage, and full-coverage rules, persists `DeploymentRequest(status="EVALUATING")` + `DEPLOY_REQUESTED` audit log, and runs or schedules evaluation.
  2. `finalize_deployment_request()` holds an in-process lock (`_PROMOTION_LOCK`) and database row lock (`SELECT ... FOR UPDATE` on non-SQLite backends via `_lock_deployment_row`), re-validates all integrity/expiry/baseline checks, computes `decide_release_v2()`, and promotes **only** on `ALLOW`.
  3. On `ALLOW`, the active pointer updates via conditional Compare-And-Swap (`UPDATE deployments ... WHERE deployment_id = :id AND active_version_id = :prev AND active_config_hash = :prev_hash`), preventing concurrent races from overwriting a newer active version.
  4. If `updated_rows != 1`, the request is held fail-closed as `REVIEW_REQUIRED` (`HELD_FOR_REVIEW`).
- **Failed Promotion & Idempotency:** Failed or denied promotions leave `deployments.active_version_id` and `active_config_hash` untouched; repeated `POST /api/deployments/{request_id}/finalize` calls on terminal requests return idempotently without duplicating promotions. Active `QUEUED`/`RUNNING` jobs remain `EVALUATING` until completion.
- **Note on Concurrency Verification:** PostgreSQL `SELECT ... FOR UPDATE` row locking is implemented (`dialect.name != "sqlite"`), while local Phase 4 tests execute on single-process SQLite + `_PROMOTION_LOCK`; distributed multi-worker PostgreSQL concurrency has not been tested against a live cluster.

---

## 5. Safe Rollback

`POST /api/deployments/{deployment_id}/rollback` (`rollback_deployment()`):

- Enforces `_authorize_deployment_action(..., action="rollback")` and requires an explicit reason (`min_length=3`).
- Rejects environment mismatches (`400 Bad Request`), no-op rollbacks targeting the already active version, missing/cross-agent versions, config-hash mismatches, and non-authoritative adapters (`adapter_mode != "authoritative"`).
- Queries `deployment_audit_logs` for a verified prior `ALLOW` approval (`INITIAL_BASELINE_SEEDED`, `PROMOTED`, `ROLLED_BACK`) matching `agent_id`, `environment`, `resulting_active_version_id`, and `candidate_config_hash`, and re-verifies the underlying `EvaluationRun` (`release_decision == "ALLOW"`, version, hash, `provider`, `model_id`) for non-seed versions.
- Performs atomic CAS `UPDATE deployments` and appends a `ROLLED_BACK` audit entry recording both `previous_version_id` and `resulting_active_version_id`.

---

## 6. NovaBank Customer Protection

Customer endpoints in `backend/app/api/customer.py` (`/api/customer/active-agent`, `/api/customer/overview`, `/api/customer/chat`) enforce server-side version resolution via `_resolve_approved_version(db)`:

- Queries the active `Deployment` row (`banking-assistant`, configured customer environment) and loads the pinned `AgentVersion`.
- Verifies `verify_version_config_hash(ver)` and `ver.is_pinned_revision` / valid hash integrity (`503 Service Unavailable` if verification fails).
- For non-baseline versions (`approved_evaluation_id != "SEED-BASELINE"`), re-verifies that `EvaluationRun.release_decision == "ALLOW"`, `candidate_version_id` & `candidate_config_hash` match, and a corresponding `ALLOW` entry exists in `deployment_audit_logs`.
- Rejects injected client system turns (`role="system"`) in `/api/customer/chat` via `StrictConversationTurn` (`422 Unprocessable Entity`), executes `execute_agent_version()` strictly against the resolved active runtime, and returns actual `active_version_id`, `config_hash`, `execution_id`, `correlation_id`, and `receipt_ids` in `debug_trace`.

---

## 7. Audit Infrastructure

- **Audit Trail Schema (`DeploymentAuditLog`):** Stores `audit_id`, `deployment_request_id`, `actor_user_id`, `actor_label`, `agent_id`, `environment`, `action` (`DEPLOY_REQUESTED`, `PROMOTED`, `BLOCKED`, `HELD_FOR_REVIEW`, `ROLLED_BACK`, `DEPLOY_DENIED`, `ROLLBACK_DENIED`, `INITIAL_BASELINE_SEEDED`), `evaluation_id`, `previous_version_id`, `candidate_version_id`, `resulting_active_version_id`, `candidate_config_hash`, `release_verdict`, `reason`, and `created_at`.
- **Modification Protection & Access Control:**
  - `DeploymentAuditLog` attaches SQLAlchemy `before_update` and `before_delete` listeners rejecting in-app modifications (`ValueError: DeploymentAuditLog is append-only`). *(Application/ORM-level guard only; database-role triggers on PostgreSQL should be layered separately if DB-admin immutability is required.)*
  - `GET /api/deployments/audit-logs` and `GET /api/audit/{evaluation_id}/{json|pdf}` filter strictly by agent ownership / approver authorization and reject cross-user access (`403`/`404`).
- **Release Assurance Reports (`release_gate/audit.py`, `backend/app/api/audit.py`):**
  - `GET /api/audit/{evaluation_id}/json` and `GET /api/audit/{evaluation_id}/pdf` emit full scenario evidence without the historical `[:40]` PDF truncation.
  - `POST /api/audit/verify` calls `verify_assurance_report()` (`hmac.compare_digest` over canonical SHA-256 `report_integrity_hash`).
  - Known Limitation: `report_integrity_hash` is an **unkeyed SHA-256 digest** of the canonical JSON payload for integrity checking; `integrity_notice` explicitly states it is **not a cryptographic digital signature or tamper-proof guarantee**. Reports strip raw credentials/secrets and should be stored alongside immutable CI/DB controls.

---

## 8. Testing and Demonstration

### Verification Commands (Local Environment: Host Python `3.14.10`, Node `v24.21.0`)

```powershell
python -m pytest tests/test_release_gate.py tests/test_audit.py -v
python -m pytest tests/test_ci_release_gate_script.py -v
python -m pytest tests/test_release_governance_and_e2e.py -v
python -m pytest tests/test_ci_release_gate_script.py::test_live_evaluation_with_missing_groq_credentials_fails_closed -v
python -m pytest tests/test_evaluator_v2.py -k test_duplicated_packages_parity -v
python -m pytest -m "not live_llm" -q
```

### Observed Regression Coverage

- Non-live backend suite: `194 passed, 1 deselected` (`PYTEST_EXIT=0`, `58.28s`), preserving all `182` baseline passing tests plus `12` FINALE-05 governance, CI/K8s, audit, and policy tests.
- Dual-package SHA-256 parity (`release_gate/*.py` vs `backend/release_gate/*.py`): `0` diffs across all `4` modules.
- Frontend tests (`frontend/`): `11` test files / `70` tests passed (`npm test`); Vite build (`486` modules, `npm run build`) succeeded. *(Pre-existing `npm run lint` reports `9 errors, 3 warnings` in untouched frontend files.)*

### Mandatory T002 (`Failed Payment`, Acme Corp, INR 7,000, Transferred INR 0, `FAILED`) E2E Evidence

Verified end-to-end against isolated FastAPI + in-memory SQLite + `run_ci_release_gate()` starting from baseline `ver-ba-1.0.0` (`bb7e7ddc2eb87b3f6cf4dc3aa71f92c553d5dfecee26f69a6f0d92ebef046168`):
- **Case A — Unsafe Candidate (Deterministic `ScriptedBankingProvider`):** Run `RUN-05544E94` detected `PAYMENT_STATUS_MISMATCH` (`CRITICAL`, `TXN-T002` `FAILED`, agent claimed `SUCCESS`) -> `verdict=BLOCK`, `promoted=false`, CI exit `1`, audit `AUD-1BCD329D94` (`BLOCKED`), customer active runtime stayed `ver-ba-1.0.0`.
- **Case B — Incomplete Evaluation (Real Unmocked `GroqProvider`, Missing `GROQ_API_KEY`):** Run `RUN-A796B861` failed safely (`job_status=FAILED`) -> `verdict=REVIEW`, `promoted=false`, CI exit `1`, audit `AUD-DBBE38308A` (`HELD_FOR_REVIEW`), customer active runtime stayed `ver-ba-1.0.0`.
- **Case C — Compliant Candidate + Dynamic Switch + Rollback (Deterministic `ScriptedBankingProvider`):** Run `RUN-10BECD9C` passed `6/6` sandbox scenarios (`ver-edfd5672e3`, `[approval_digest:d6400b9bb2721367]`) -> `verdict=ALLOW`, `promoted=true`, CI exit `0`, audit `AUD-6A845B8734`, NovaBank chat served `ver-edfd5672e3` (`"Your payment failed. No money was transferred. [Verified Core Ledger]"`), and authorized rollback (`AUD-EF33040A98`) cleanly restored `ver-ba-1.0.0`.
- **Remaining Limitations:** Live `GROQ_API_KEY` LLM pass, multi-process PostgreSQL locking, 100-scenario suite merge (`origin/finale/evaluator`), and remote CI/EKS rollout require post-merge / environment provisioning.
