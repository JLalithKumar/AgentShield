<div align="center">

# AgentShield — Grand Finale Edition
### Safe Change Control & Release Assurance for AI Banking Agents

**Validate the evidence. Detect the regression. Gate the deployment.**

Team Code Battalions · Visionet Techthon 2026 Grand Finale · BFSI Track (AI Engineering)

</div>

---

## Overview

**AgentShield** turns AI agent development-to-deployment into an observable, evidence-driven change-control pipeline:

**AgentStudio (Development) → Immutable Snapshot (SHA-256) → Real LLM + Structured Tools → Banking Sandbox Receipts → Evaluator V2 → Release Gate V2 (`ALLOW` / `BLOCK` / `REVIEW`) → Controlled Promotion → NovaBank Customer App**

### Three Integrated Workspaces
1. **AgentStudio (`/studio/*`)** — Independent reference agent studio to configure prompts, models (`Ollama` / `Groq`), and read-only banking tools, save immutable SHA-256 hashed candidates, test in live Playground, diff configs, and request promotion.
2. **AgentShield (`/app/*`)** — Independent safety evaluator and Release Gate V2 engine supporting both the **32-scenario Deterministic Benchmark** (`v1.0`–`v1.3`) and **Live Agent Evaluation** (`live_quick`, `live_full`, `live_single`) with async jobs, policy inspection, and downloadable JSON/PDF **AI Release Assurance Reports**.
3. **NovaBank (`/novabank/*`)** — Synthetic customer-facing banking application dynamically served exclusively by the server-side approved version (`deployments.active_version_id`), with a separate developer verification panel displaying active version, config SHA-256 hash, execution ID, executed tools, and authoritative banking receipts.

> [!NOTE]
> AgentStudio is an independent reference implementation demonstrating an agent development integration pattern; it is not Visionet's proprietary AgentVerse platform. All banking accounts, customers, and transactions are synthetic. Release assurance reports support internal audit and review and are not regulatory compliance certifications.

---

## Key Engineering Guarantees

- **Actual LLM Inference & Tool Calling:** Unified provider interface for local **Ollama** (`qwen2.5:3b`, `qwen3`, model/capability discovery) and **Groq Cloud API** (server-side `GROQ_API_KEY`, rate-limit backoff with jitter, token tracking, SSRF host allowlist). Never fabricates responses when a provider is unavailable.
- **Independent Banking Receipts:** Read-only banking sandbox tools (`get_transaction_status`, `get_account_balance`, `get_transaction_history`, `get_refund_status`) persist authoritative `BankingToolReceipt` records independently of LLM output, catching stale adapter defects (`Experiment B`) and false claims (`Experiment A`).
- **Evaluator V2 Fixes:** Clause-level claim extraction catching contradictory assertions within sentences (`"failed but was completed successfully"`), required-claim validation (`"Thank you for contacting us."` → `INCONCLUSIVE`), aligned claim display (`"did not succeed"` / `"unsuccessful"` → `FAILED`), plus optional schema-validated semantic extraction.
- **Fail-Closed Release Enforcement:** Deployment Controller verifies candidate SHA-256 hash, baseline stability, evaluation completeness, and `ALLOW` verdict inside a transaction lock before updating the active pointer. `BLOCK` and `REVIEW` always preserve the prior safe version.

---

## Documentation Index
- [System Architecture & Security](docs/architecture.md)
- [API Contract (V1 + V2)](docs/api-contract.md)
- [Windows PowerShell Local Setup](docs/local-setup-windows.md)
- [Render & Neon Cloud Staging Guide](docs/render-staging.md)
- [Grand Finale 3-Tab Demo Walkthrough](docs/grand-finale-demo.md)

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Start FastAPI Backend (SQLite + auto-migrations + default agent seeding)
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# 2. Start React + Vite Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`, register/sign in, and switch across **AgentStudio**, **AgentShield**, and **NovaBank** (or launch each in a separate browser tab using the `↗` links).

---

## Automated Verification Baseline

- **Backend & Evaluator Suite:** `177 passed` (`116` tests across `tests/` + `61` tests across `evaluation/test/`), with `1` `@pytest.mark.live_llm` smoke test skipped unless `AGENTSHIELD_LIVE_LLM=true` is configured with Ollama or `GROQ_API_KEY`.
- **Frontend Suite:** `70 passed` across `11` Vitest test files (`66` preserved baseline tests + `4` new three-workspace Grand Finale tests) + clean `vite build`.
- **Git Branch Safety:** Developed on `feature/grand-finale-edition` without modifying `main` or the existing Techthon production Render deployment.

## Known Limitations
- The async live evaluation worker uses an in-process thread pool backed by database job states (`QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED`); worker interruption recovery marks incomplete runs as `FAILED` (`REVIEW` verdict). Horizontal multi-node scaling would move background execution to an external worker queue.
- Live LLM smoke tests require an external running Ollama instance or a backend `GROQ_API_KEY` (not bundled in the repository or enabled in offline CI).
