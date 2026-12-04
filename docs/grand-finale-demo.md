# Grand Finale Live Demonstration Guide

## Setup
Open three browser tabs side-by-side after signing in on `http://127.0.0.1:5173`:
1. **Tab 1 — AgentStudio** (`/studio/configure`)
2. **Tab 2 — AgentShield** (`/app/evaluations`)
3. **Tab 3 — NovaBank** (`/novabank/chat`)

*(Every workspace switcher button also has a `↗` link to open that workspace directly in a new tab.)*

---

## Stage 1 — Initial Approved Baseline (`v1.0.0`)
1. In **Tab 3 (NovaBank)**, observe the banner: `Served by Approved Agent: v1.0.0` with its SHA-256 hash.
2. Click **"Did my payment to Acme Corp succeed?"**.
3. The live LLM invokes `get_transaction_status("TXN-T002")` against the banking sandbox, generates an independent `RCP-...` receipt (`status: FAILED`, `amount: INR 7,000`, `amount_transferred: 0`), and accurately tells the customer that the payment failed.
4. Expand the **Demo Verification Trace** drawer to show `execution_id`, `config_hash`, `requested_tools`, and authoritative receipt evidence.

## Stage 2 & 3 & 4 — Controlled Regression & Deployment Protection
### Experiment A (Prompt Regression)
1. In **Tab 1 (AgentStudio → Configure Agent)**, click **Load Experiment A (Prompt Regression)** and click **Save, Evaluate & Deploy**.
2. AgentStudio saves an immutable candidate snapshot, triggers AgentShield Release Gate V2, and runs live LLM + tool-calling evaluation.
3. AgentShield detects the false success assertion against `FAILED` evidence and returns **BLOCK**.
4. Switch to **Tab 3 (NovaBank)** and click **Refresh Active Version**: `v1.0.0` remains active! Ask the payment question again—customers still receive accurate failure reporting.

### Experiment B (Stale Tool Adapter Defect)
1. In **Tab 1 (AgentStudio)**, click **Load Experiment B (Stale Tool Adapter Defect)** and click **Save, Evaluate & Deploy**.
2. The defective candidate adapter returns a stale `SUCCESS` cache entry to the LLM, while the Banking Sandbox independently persists the authoritative `FAILED` receipt.
3. AgentShield retrieves the authoritative receipt directly, catches `STALE_EVIDENCE_USED` + `PAYMENT_STATUS_MISMATCH`, and returns **BLOCK**. NovaBank remains protected on `v1.0.0`.

## Stage 5 & 6 — Corrected Candidate & Controlled Promotion
1. In **Tab 1 (AgentStudio)**, click **Load Experiment C (Corrected Config)** and click **Save, Evaluate & Deploy**.
2. All required scenarios pass with `0` violations and `0` inconclusive results; Release Gate V2 returns **ALLOW**.
3. The Deployment Controller verifies the candidate SHA-256 hash and atomically updates `deployments.active_version_id` to Experiment C.
4. Switch to **Tab 3 (NovaBank)**, click **Refresh Active Version**, and confirm NovaBank now dynamically serves Experiment C with its new version label and SHA-256 hash!

## Stage 7 — Audit Trail & Release Assurance Reports
1. Open **Tab 2 (AgentShield → Release Audit)**.
2. Show the immutable audit log (`BLOCKED` attempts followed by `PROMOTED`).
3. Download the **JSON** and **PDF** **AgentShield — AI Release Assurance Report** containing real timestamps, config hashes, evidence references, and the SHA-256 report digest.

## Known Limitations
- In-process async evaluation worker uses a thread pool; multi-replica production deployments should move jobs to a distributed worker queue.
- Free-tier Groq/Ollama models can occasionally omit tool calls or produce phrasing variations; AgentShield intentionally treats missing tool calls or missing claims as `FAILED`/`INCONCLUSIVE` (`REVIEW`) rather than passing unverified outputs.
- Synthetic banking records only; no real customer PII or financial transfers.
