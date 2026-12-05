# AgentShield

**Evidence-based safety evaluation and release governance for AI agents**

Built by **Team CodeBattalions** for Visionet Techthon 2026.

[![Frontend](https://img.shields.io/badge/Frontend-React%20%2B%20Vite-149ECA?logo=react&logoColor=white)](#technology-stack)
[![Backend](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](#technology-stack)
[![Deployment](https://img.shields.io/badge/Deployment-AWS%20Staging-232F3E)](#cloud-deployment)
[![Tests](https://img.shields.io/badge/Automated%20tests-504%20passed-238636)](#validation-results)
[![Release](https://img.shields.io/badge/Release-RC6-blue)](https://github.com/dharshanworks/AgentShield-Techthon-2026/tree/techthon-2026-rc6)

**[Live staging application](https://d1mxngvau8pjb4.cloudfront.net) · [Architecture](#system-architecture) · [Demo workflow](#prototype-demo) · [Validation](#validation-results) · [Known limitations](#known-limitations-and-future-work)**

> **Release status:** Techthon Grand Finale staging prototype, frozen on 5 December 2026. This is a controlled banking sandbox for demonstration and evaluation, not a production banking system.

## 1. The problem

AI agents are increasingly used to answer customer questions and interact with enterprise systems. A change to an agent's prompt, model, tool configuration or orchestration can introduce subtle but consequential regressions.

In banking, an agent could report that a failed payment succeeded, claim that a pending transfer was completed, or give an incorrect account balance. A fluent response does not establish that the underlying transaction was successful.

Conventional software tests check application behavior, but AI-agent releases also need to verify whether model-generated claims agree with trusted operational evidence.

## 2. Our solution

AgentShield is a pre-release assurance platform that evaluates an AI agent candidate against a baseline version and authoritative sandbox banking receipts. It classifies safety violations, explains the evidence behind findings and enforces release eligibility through a policy-controlled deployment process.

The objective is not to build another banking chatbot. It is to provide a **safety and governance layer for changes to AI agents**.

| Without release assurance | With AgentShield |
| --- | --- |
| A prompt or model update may introduce unnoticed failures. | Compare an immutable candidate against the active baseline. |
| A confident answer can be mistaken for a true answer. | Compare extracted claims with authoritative banking evidence. |
| Safety findings may remain isolated in a report. | Apply release policies that restrict unsafe or incomplete candidates. |
| Investigating an incorrect answer is difficult. | Inspect execution records, tool calls, receipt references and evaluation findings. |

## 3. Product workspaces

| Workspace | Purpose |
| --- | --- |
| **AgentStudio** | Configure agents, select LLM providers and tools, create immutable versions, and execute candidate versions in a playground. |
| **AgentShield** | Run baseline/candidate evaluations, explore scenarios and evidence, inspect regressions, review release decisions and export audit reports. |
| **NovaBank** | Simulated customer-facing banking experience that uses the active approved agent version rather than an unverified draft. |

These workspaces separate **agent development**, **independent evaluation**, and **customer-facing execution**.

## 4. System architecture

### Application and release flow

```mermaid
flowchart TD
    A["AgentStudio: configure agent"] --> B["Immutable candidate + configuration hash"]
    B --> C["AgentShield: evaluation"]
    D["Active baseline"] --> C
    C --> E["Agent runtime and LLM provider"]
    E --> F["Controlled banking tools"]
    F --> G["Authoritative sandbox receipts"]
    E --> H["Agent claims and execution records"]
    G --> I["Independent safety evaluator"]
    H --> I
    I --> J{"Release gate"}
    J -->|ALLOW + authorization| K["Eligible version promotion"]
    J -->|BLOCK or REVIEW| L["Retain active version"]
    K --> M["Active agent version"]
    L --> M
    M --> N["NovaBank customer sandbox"]
    I --> O["Evidence, history and audit exports"]
```

The ALLOW branch describes the intended authorized promotion flow. A successful complete live promotion and rollback demonstration remains subject to further validation.

### Safety evaluation

1. Select immutable baseline and candidate configurations.
2. Execute the same evaluation scenarios using the configured runtime and banking sandbox.
3. Extract factual claims from agent responses and retrieve trusted receipt evidence.
4. Compare claims and evidence, classify policy violations and identify regressions.
5. Apply release policy and persist the evaluation outcome, findings and available trace metadata.

The evaluator distinguishes a confirmed failure from an inconclusive result. Missing evidence or provider execution failures must not be interpreted as a safety pass.

### Release governance

| Outcome | Meaning |
| --- | --- |
| **ALLOW** | Eligible under the applicable release policy; promotion still requires the appropriate authorization and complete release evidence. |
| **BLOCK** | Promotion is denied because the release policy is not satisfied. |
| **REVIEW** | Additional investigation or approval is required; the candidate is not automatically promoted. |

Agent versions are associated with immutable configuration snapshots and SHA-256 hashes. Release records, evaluation history and assurance exports support traceability. An unsuccessful candidate must not replace the active customer-facing version.

### Multi-agent runtime

The prototype includes an experimental specialist-based multi-agent orchestration path, controlled banking tools, independent evidence verification and execution trace analysis. Single-agent execution is also supported.

Local Ollama specialist smoke tests were completed during integration. Experimental multi-agent promotion is restricted, and full cloud multi-agent qualification is not claimed for this release.

## 5. Core capabilities

- Immutable agent configuration and version management.
- Live inference through Groq and Cerebras, with Ollama available for local development.
- Controlled banking tool execution and authoritative sandbox receipts.
- Baseline-versus-candidate regression detection.
- A 32-scenario deterministic banking benchmark and a six-scenario quick live evaluation.
- Severity-based policy findings, evidence comparison and evaluation history.
- Runtime metadata, tool invocation details and trace inspection where recorded events are available.
- Policy-driven release eligibility and authorized release controls.
- Downloadable JSON and PDF assurance reports.
- Automated backend and frontend regression testing using GitHub Actions.

## 6. Cloud deployment

The RC6 application is deployed to an AWS-managed staging environment in **ap-south-1 (Mumbai)**.

```mermaid
flowchart TD
    U["Browser"] --> CF["Amazon CloudFront"]
    CF -->|Frontend| S3["Amazon S3"]
    CF -->|API traffic| ALB["Application Load Balancer"]
    ALB --> ECS["Amazon ECS backend"]
    ECR["Amazon ECR"] -->|Container image| ECS
    SM["AWS Secrets Manager"] -->|Runtime configuration| ECS
    ECS --> RDS["Amazon RDS PostgreSQL"]
    ECS --> LLM["Groq / Cerebras APIs"]
    ECS --> CW["Amazon CloudWatch Logs"]
    TF["Terraform"] -.->|Provisioning| ECS
    TF -.-> RDS
```

| AWS service | Role |
| --- | --- |
| Amazon S3 | Static frontend assets |
| Amazon CloudFront | HTTPS distribution and routing |
| Application Load Balancer | Backend API traffic routing |
| Amazon ECS / ECR | Container execution and image registry |
| Amazon RDS PostgreSQL | Persistent application and evaluation data |
| AWS Secrets Manager | Runtime credential storage |
| Amazon CloudWatch Logs | Backend operational logs |
| Terraform | Infrastructure as code |

The original Kubernetes deployment plan was superseded by the AWS-managed ECS architecture. Kubernetes is not part of the deployed RC6 staging environment.

## 7. Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI |
| AI runtime | LLM inference, structured tool calls, specialist orchestration |
| Inference providers | Groq, Cerebras, Ollama |
| Data | PostgreSQL; simulated banking evidence |
| Safety assurance | Python evaluation engine, policy checks, release gate |
| Testing | pytest, Vitest |
| Containers and cloud | Docker, AWS ECS, ECR, RDS, S3, CloudFront, ALB |
| Infrastructure and automation | Terraform, GitHub Actions |

## 8. Getting started

### Live staging

Open the [AgentShield staging application](https://d1mxngvau8pjb4.cloudfront.net). Use an authorized account and the provided banking sandbox; no real financial transactions are performed.

### Local development

Prerequisites: Git, Python, Node.js/npm, Docker with Docker Compose, and a configured development database. A valid provider API key is required only for the corresponding live inference mode.

```bash
git clone https://github.com/dharshanworks/AgentShield-Techthon-2026.git
cd AgentShield-Techthon-2026
git checkout main
```

The repository includes Docker Compose configuration. Review the checked-in configuration and environment requirements before starting the stack:

```bash
docker compose config --services
docker compose up --build
```

Use the ports defined in the repository's Compose configuration. Configure development-only database and provider settings locally; do not commit credentials or reuse staging secrets.

### Automated checks

From the repository root, set up the Python environment and install the backend requirements:

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
```

For frontend development and testing:

```bash
cd frontend
npm ci
npx vitest run
npm run build
npm run dev
```

Use the repository's GitHub Actions workflows as the source of truth for exact CI test selection and environment configuration. Live-provider tests require appropriate credentials and are distinct from offline regression tests.

### Backend health endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Service and database health |
| `GET /api/ready` | Readiness checks |
| `GET /api/live` | Liveness checks |

## 9. Prototype demo

A suggested seven-step demonstration:

1. Open **AgentStudio** and show the active baseline version, model and enabled banking tools.
2. Select an immutable candidate in the **Playground**. Execute a sample failed-payment inquiry and inspect the actual response, tool call and receipt ID.
3. Open **AgentShield → Scenario Library** and show the deterministic banking benchmark.
4. Open **Evaluation Console**. Select the baseline and candidate, then run the quick live evaluation.
5. Inspect the release decision and open a scenario in **Trace Explorer**. Compare the banking evidence with the extracted agent claim; distinguish confirmed violations from inconclusive findings.
6. Export the assurance report as JSON or PDF, and verify that a blocked candidate has not replaced the active version.
7. Open **NovaBank** to demonstrate the customer-facing sandbox and its separation from candidate development.

Live LLM outputs can vary and depend on provider availability. If a live run is unavailable, demonstrate the preserved evaluation history or the deterministic benchmark and label it explicitly as recorded or offline evidence.

## 10. Validation results

### RC6 automated regression testing

| Validation | Recorded result |
| --- | ---: |
| Backend automated tests | 392 passed |
| Frontend automated tests | 112 passed |
| **Combined automated tests** | **504 passed** |
| Frontend build | Successful |
| Main branch Frontend CI | Passed (#34) |
| Main branch Release Gate Tests | Passed (#112) |
| Deterministic benchmark catalog | 32 core scenarios |
| Extended synthetic negative-case detector benchmark | 68/68 detected during earlier integration |
| Local Ollama specialist smoke tests | 3/3 passed during earlier integration |
| PostgreSQL TLS smoke test | Passed |
| AWS staging health and readiness | Verified |

The 504 figure refers to automated regression tests, not 504 live AI evaluations. Four live tests were deselected from the recorded backend regression run. The 68/68 result is a synthetic benchmark result, not a guarantee of real-world detection accuracy.

### Recorded live staging evaluation

Run ID: `RUN-F0C6F631`  
Baseline: `v1.0.0` (Groq)  
Candidate: `exp-c-cerebras-safe` (Cerebras)  
Scope: Quick live evaluation, six scenarios

| Result | Count |
| --- | ---: |
| Scenarios evaluated | 6/6 |
| Passed | 4 |
| Failed | 1 |
| Inconclusive | 1 |
| Release decision | **BLOCK** |

The high-severity failure concerned transaction timeout handling (T007). The inconclusive stale-balance scenario (T050) was associated with exhausted Groq baseline provider quota. The candidate was not eligible for promotion, and the active seeded baseline remained unchanged.

The run demonstrates that safety regressions and incomplete evidence do not silently qualify a candidate for release. A complete 32-scenario live evaluation and successful corrected-candidate qualification remain outstanding.

## 11. Security and operational boundaries

- The banking environment is simulated; it does not execute real payments or connect to real customer bank accounts.
- Credentials are configured outside source code; AWS runtime secrets are managed using Secrets Manager.
- The container runs under a non-root user, and PostgreSQL TLS connectivity was verified.
- Release eligibility depends on safety policy and evaluation evidence, not solely on application build success.
- Audit exports provide recorded assurance evidence; they are not a regulatory certification.
- Residual container vulnerabilities and incomplete end-to-end validation mean RC6 is a staging prototype, not a production-qualified release.

## 12. Team CodeBattalions

| Team member | Primary contribution |
| --- | --- |
| Dharshan R | Frontend and three-workspace integration, product experience, AWS infrastructure, DevOps and final release integration |
| Lalit | Backend APIs, persistence and trusted banking evidence |
| Lathika | Multi-agent runtime, orchestration and tool integration |
| Prathisha | Safety evaluation engine V2, evidence validation and regression detection |
| Yuvasri | Release governance, automated safety gate and audit infrastructure |

The final release combines contributions from all five team members. Development history and merged pull requests remain available in GitHub.

## 13. Known limitations and future work

- Complete live qualification across all 32 core banking scenarios, including corrected-candidate evaluation.
- Demonstrate authorized successful candidate promotion and rollback in staging.
- Extend semantic claim validation for amounts, beneficiary names and transaction references.
- Complete controlled faulty multi-agent comparisons and authenticated component-level trace verification.
- Improve provider quota, timeout and failure handling.
- Remediate remaining container scan findings and complete comprehensive infrastructure and secret security reviews.
- Perform load, scalability and operational resilience testing before any production deployment.

These are post-Techthon engineering priorities; the RC6 prototype is frozen for the Grand Finale demonstration.

## 14. Release information

| Item | Reference |
| --- | --- |
| Repository | [AgentShield-Techthon-2026](https://github.com/dharshanworks/AgentShield-Techthon-2026) |
| Default branch | `main` |
| RC6 source snapshot | [techthon-2026-rc6](https://github.com/dharshanworks/AgentShield-Techthon-2026/tree/techthon-2026-rc6) |
| RC6 merge commit | `f3601b2` |
| Final integration PR | [#45](https://github.com/dharshanworks/AgentShield-Techthon-2026/pull/45) |
| Previous milestone archive | [techthon-2026-round2](https://github.com/dharshanworks/AgentShield-Techthon-2026/tree/techthon-2026-round2) |
| CI evidence | [GitHub Actions](https://github.com/dharshanworks/AgentShield-Techthon-2026/actions) |
| Live environment | [AWS staging](https://d1mxngvau8pjb4.cloudfront.net) |

---

**AgentShield — Evaluate before you deploy.**

*Developed by Team CodeBattalions for Visionet Techthon 2026.*
