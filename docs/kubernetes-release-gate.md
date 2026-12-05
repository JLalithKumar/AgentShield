# Kubernetes Release Gate Integration (FINALE-05)

> [!IMPORTANT]
> Templates under `k8s/` use **Amazon ECR** placeholders (`<AWS_ACCOUNT_ID>`, `<AWS_REGION>`, `<BACKEND_IMAGE_DIGEST>`, `<FRONTEND_IMAGE_DIGEST>`). No AWS resources, live EKS/Kubernetes clusters, or workloads are provisioned by this repository. Coordinate final account/region, Secrets Manager/ExternalSecrets wiring, and cluster rollout hooks with **Dharshan**.

## 1. Separation of Release Scopes

AgentShield enforces a strict separation between two distinct release lifecycles:

1. **Agent Configuration Releases (Dynamic Control Plane):**
   - Immutable `AgentVersion` snapshots (`version_id`, `config_hash` SHA-256, `provider`, `model_id`, `system_prompt`, `tool_adapter_config`).
   - Promoted via `POST /api/deployments` only after Release Gate V2 issues an `ALLOW` verdict with valid evidence correlation and non-expired approval window.
   - Served dynamically by NovaBank (`deployments.active_version_id` + `active_config_hash`) without rebuilding container images.

2. **Application Container Releases (Immutable ECR Workloads):**
   - Backend and frontend container images stored in **Amazon ECR** and pinned strictly by immutable digest (`@sha256:<64-hex>`), never mutable `:latest` tags in production.
   - Before any production Kubernetes rollout proceeds, `scripts/k8s_release_gate.py` (or the `k8s/release-gate-job.yaml` pre-rollout `Job`) verifies:
     - Active agent configuration (`active_version_id`, `active_config_hash`) has a verified `ALLOW` Release Assurance Report (`report_integrity_hash` verified).
     - The target ECR container image digest (`--expected-image-digest sha256:...`) is valid and bound into the rollout annotation patch (`agentshield.io/ecr-image-digest`).
     - Any `BLOCK`, `REVIEW`, `SEED-BASELINE` in staging/production, hash mismatch, malformed response, or network failure **fails closed** (exit code `1`).

## 2. Placeholder & Secret Requirements (Dharshan Coordination)

Replace placeholders before applying to any cluster:
- `<AWS_ACCOUNT_ID>.dkr.ecr.<AWS_REGION>.amazonaws.com/agentshield-backend@sha256:<BACKEND_IMAGE_DIGEST>`
- `<AWS_ACCOUNT_ID>.dkr.ecr.<AWS_REGION>.amazonaws.com/agentshield-frontend@sha256:<FRONTEND_IMAGE_DIGEST>`
- Kubernetes `Secret` `agentshield-secrets` in namespace `agentshield`:
  - `DATABASE_URL`
  - `GROQ_API_KEY` (optional when using Ollama)
  - `AGENTSHIELD_API_TOKEN` (used by `agentshield-release-gate-verify` Job)
  - `AGENTSHIELD_RELEASE_APPROVERS` (server-side comma-separated approver emails)
