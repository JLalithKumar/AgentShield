# AgentShield CI/CD & Kubernetes Safety Gate (FINALE-05)

## 1. GitHub Actions Architecture

Two workflows under `.github/workflows/` implement automated test verification and gated release checks without altering the existing Round 2 `render.yaml` deployment configuration:

- **`.github/workflows/tests.yml` (`Automated Test & Build Suite`):**
  - **Triggers:** `push` to `main`, `feature/**`, and `finale/**`; `pull_request` targeting `main`, `feature/grand-finale-edition`, and `finale/**`.
  - **Backend Job (`backend-tests`, Python `3.12`):** Installs `requirements.txt`, enforces byte-for-byte parity between `release_gate/` and `backend/release_gate/`, runs targeted tests (`tests/test_release_gate.py`, `tests/test_audit.py`, `tests/test_ci_release_gate_script.py`, `tests/test_release_governance_and_e2e.py`, `tests/test_evaluator_v2.py -k test_duplicated_packages_parity`), and executes `pytest -m "not live_llm" -q`.
  - **Frontend Job (`frontend-checks`, Node `22`):** Runs `npm ci`, `npm test`, and `npm run build` in `frontend/`.
  - **Safety Controls:** No `continue-on-error: true` on mandatory safety checks; read-only PR jobs do not require production secrets.
- **`.github/workflows/agent-release-gate.yml` (`AgentShield CI Release Gate`):**
  - **Trigger:** Manual `workflow_dispatch` with inputs `execution_mode` (`live_quick`, `live_full`, `live_single`, `deterministic`), `environment` (`sandbox`, `staging`, `production`), `promote_on_allow` (default **`false`**), `require_full_coverage` (default **`true`**), and `config_path` (default `docs/sample-agent-candidate.json`).
  - **Safe Input & Secret Handling:** Passes all `${{ inputs.* }}` values via step `env:` variables rather than raw shell interpolation; avoids checking secret presence inside `if:` expressions (validating credentials inside `scripts/ci_release_gate.py`); configures least-privilege `permissions: contents: read`.
  - **Artifacts Uploaded:** `agentshield-release-verdict.json` and `agentshield-assurance-report.json`.

---

## 2. CI Release Gate Script (`scripts/ci_release_gate.py`)

`run_ci_release_gate()` acts as an automated release-control client against a running AgentShield backend:

1. **Candidate Validation (`validate_candidate_config`):** Requires `agent_id`, `version_label`, `system_prompt`, `provider`, and `model_id`; restricts enabled tools to read-only allowlisted banking tools; rejects unsafe/stale tool adapters (`stale_cache_defect`, non-`authoritative` modes); and computes the canonical SHA-256 `config_hash`.
2. **Staging Authentication:** Authenticates via `Authorization: Bearer <AGENTSHIELD_API_TOKEN>` (read from CLI `--token` or `AGENTSHIELD_API_TOKEN` / `AGENTSHIELD_API_KEY` environment variables).
3. **Immutable Registration & Identity Verification:** Calls `POST /api/agents/{agent_id}/versions` and verifies the returned `config_hash` matches the locally computed canonical hash before evaluation.
4. **Evaluation / Promoted Deployment Flow:**
   - **Default (`promote_on_allow=False`):** Submits `POST /api/evaluations` (`async_mode=True` or sync), polls `GET /api/evaluations/{run_id}` (for async jobs) until terminal status, verifies `candidate_config_hash` matches, and checks `decide_release_v2()`.
   - **Optional Promotion (`--promote` / `promote_on_allow=True`):** Submits `POST /api/deployments` with `--environment`, `--async-deploy` support, and `require_full_coverage`, polls `GET /api/deployments/{request_id}` (and triggers `POST /api/deployments/{request_id}/finalize` when evaluation finishes), verifying `verdict`, `promoted`, and `current_active_version_id`.
5. **Artifact & Exit Code Output:** Downloads verified assurance JSON via `GET /api/audit/{evaluation_id}/json` (`--assurance-report`) when present and writes the machine-readable verdict artifact (`--output`). Returns **`0`** only on verified `ALLOW` (and confirmed promotion when `--promote` was requested); otherwise returns **`1`**.

---

## 3. Secret Management

- **Required CI / Control-Plane Environment Variables:**
  - `AGENTSHIELD_BASE_URL` — Staging/control-plane base URL.
  - `AGENTSHIELD_API_TOKEN` (or `AGENTSHIELD_API_KEY`) — Bearer session token for authorized CI release service account.
  - `AGENTSHIELD_RELEASE_APPROVERS` — Server-side comma-separated allowlist for `staging`/`production` deployments.
  - `GROQ_API_KEY` — Server-side only LLM credential on backend hosts when running live Groq inference (never passed from or exposed to frontend).
- **Security Controls:** Untrusted pull requests (`tests.yml`) execute offline tests without access to privileged deploy credentials. Tokens are never logged by `ci_release_gate.py` or persisted into `agentshield-release-verdict.json` / assurance artifacts. Never commit `.env` files, API keys, JWT secrets, or connection strings.

---

## 4. Fail-Closed Behavior

`scripts/ci_release_gate.py` fails closed (returns exit code **`1`**) across all failure modes:

| Failure Condition | Observed CI Behavior |
|---|---|
| **`BLOCK` verdict** | Exit `1`; prints blocking rationale; never sets `promoted=True`; leaves active version unchanged. |
| **`REVIEW` verdict** | Exit `1`; prints manual-review reason; never sets `promoted=True`. |
| **Missing `BASE_URL` or `API_TOKEN`** | Exit `1` immediately before network calls; writes fail-closed verdict summary if artifact requested. |
| **Missing provider credentials (`GROQ_API_KEY`)** | Backend records `job_status=FAILED`, Gate V2 returns `REVIEW`; CI gate reads actual failed job + `REVIEW` verdict and exits `1`. |
| **Malformed / non-JSON API response** | `_safe_json()` / `_safe_request()` rejects payload fail-closed and exits `1`. |
| **Network error or HTTP timeout** | Catches `requests.RequestException` (or session errors) without crashing uncaught; exits `1`. |
| **Async polling timeout** | Stops polling on deadline expiration and exits `1` without assuming `ALLOW`. |
| **Candidate identity / hash mismatch** | Rejects registration or evaluation if returned `version_id` or `config_hash` differs from candidate config; exits `1`. |
| **Requested promotion fails / unauthorized (`403`)** | Exits `1` whenever `--promote` is set and backend response does not confirm `promoted=True`. |

---

## 5. Agent Configuration Releases vs. Application Container Releases

AgentShield separates dynamic **agent configuration changes** from **application container deployments**:

1. **Agent Configuration Releases (Database-Backed Control Plane):**
   - Changes limited to `system_prompt`, `provider`, `model_id`, `temperature`, `max_output_tokens`, `enabled_tools`, or adapter settings create immutable `AgentVersion` records (`config_hash`).
   - Approved versions promote atomically via `DeploymentController` and take effect immediately on NovaBank without rebuilding or redeploying backend/frontend containers.
2. **Application Container Releases (Kubernetes + Amazon ECR):**
   - Changes to application code, evaluator logic, dependencies, or runtime containers follow the container pipeline contract (`docs/kubernetes-release-gate.md`, `k8s/`, `scripts/k8s_release_gate.py`):
     1. Run software & safety regression tests (`pytest`, `npm test`, `npm run build`).
     2. Build and scan backend/frontend container images (external CI / ECR scan hook).
     3. Publish immutable images referenced strictly by digest (`@sha256:<64-hex>`) to **Amazon ECR**.
     4. Deploy candidate container runtime to isolated staging using staging manifests/secrets.
     5. Evaluate the exact staged candidate runtime via AgentShield (`ci_release_gate.py --environment staging --require-full-coverage`).
     6. Bind release gate verification (`scripts/k8s_release_gate.py`) to **both** the verified active `config_hash` (`ALLOW` assurance report) and the exact immutable ECR `--expected-image-digest sha256:...` (`validate_image_digest()`).
     7. Update protected production manifests (`agentshield.io/approved-version-id`, `agentshield.io/approved-config-hash`, `agentshield.io/ecr-image-digest` annotations) and verify pod health probes (`/api/health`).

---

## 6. Kubernetes & ArgoCD Integration

- **Manifests Prepared (`k8s/`):** `namespace.yaml` (`agentshield`), `configmap.yaml`, `backend-deployment.yaml`, `backend-service.yaml`, `frontend-deployment.yaml`, `frontend-service.yaml`, `release-gate-job.yaml`, and `kustomization.yaml`.
- **Security & Runtime Settings:**
  - Read-only / non-root `securityContext`, dropped capabilities, explicit health probes (`livenessProbe` / `readinessProbe` on port `8000` / `80`), consistent Service ports, `Secret` references (`agentshield-secrets`), and Amazon ECR `@sha256:<DIGEST>` placeholders.
  - Production enforcement in `scripts/k8s_release_gate.py` rejects `SEED-BASELINE`, non-`ALLOW` verdicts, missing or `:latest`-tagged images, hash mismatches, invalid assurance reports, network outages, and malformed JSON (`exit 1`).
- **Mandatory Gate Enforcement & ArgoCD:**
  - Running `k8s/release-gate-job.yaml` as an unguarded standalone `Job` does **not** by itself prevent an out-of-band `kubectl apply`; deployment pipelines or **ArgoCD PreSync hooks** / protected GitOps manifest branches must enforce `scripts/k8s_release_gate.py` as a hard prerequisite before production sync.
  - Rollbacks revert Kubernetes manifests to the prior pinned `@sha256:` image digest **and** use authorized `/api/deployments/{id}/rollback` when agent config restoration is also needed.
- **Render Preservation:** The existing Round 2 `render.yaml` deployment configuration remains completely untouched.

---

## 7. Operational Limitations

| Area | Current Status | Pending External / Team Dependency |
| :--- | :--- | :--- |
| **CI Gate CLI (`scripts/ci_release_gate.py`) & K8s Gate (`scripts/k8s_release_gate.py`)** | Implemented and locally verified (`8/8` tests with TestClient adapter & fault injection). | Live staging backend URL & CI service token in GitHub Secrets. |
| **GitHub Actions Workflows (`.github/workflows/*.yml`)** | Configured, tab-checked, and reviewed (`env:` inputs, no secret `if:` expressions). | Remote execution pending push to `origin/finale/release-gate` / PR; no local `PyYAML` parser installed. |
| **Kubernetes Manifests (`k8s/*.yaml`)** | Templates prepared using Amazon ECR digest placeholders; mocked Python gate tests pass. | Coordination with **Dharshan** for real `<AWS_ACCOUNT_ID>` / `<AWS_REGION>`, ECR push/scan pipeline, EKS cluster, `ExternalSecrets`/`Secret` provisioning, `kubectl --dry-run=server`, and ArgoCD PreSync configuration. |
