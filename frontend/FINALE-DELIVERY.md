# AgentShield Grand Finale frontend

Branch `finale/frontend` · Starting checkpoint `3e68e0a` · 3 December 2026

## UI and dependency audit

The checkpoint already included a public landing page, full-page and modal authentication, a workspace shell, AgentStudio, AgentShield, NovaBank, and a procedural authentication scene. Most routes shipped in one entry bundle. The evaluation UI generated fallback stage and timeline narratives when the API omitted data. Several status displays also substituted fixed version labels or inferred completed work from missing fields.

The implementation reuses the white, slate, and indigo CSS tokens, AgentShield mark, Inter and Plus Jakarta Sans typography, shared dashboard primitives, React, Vite, Motion, Three.js and React Three Fiber. There are no package or lockfile changes. The project does not require Drei, React Flow or GSAP for these views. The checked-in UI was the visual reference for this pass. The attached file contained the specification, and the Round 2 URL could not be inspected with the web tool.

## Routes and implementation

| Route | Implementation |
| --- | --- |
| `/`, `/home` | Public landing page with responsive Three.js hero, an illustrated six-step release story, workspace and deployment architecture, and the explicitly labeled T002 demonstration. |
| `/auth` | Full-page sign-in and registration with shared lazy scene, static fallback, password controls and a homepage return action. The homepage sign-in path opens the authenticated workspace hub. |
| `/workspaces` | Authenticated hub with keyboard-accessible cards linked to the three workspace entry points. |
| `/studio`, `/studio/overview` | Agent overview and inspectable five-component topology. |
| `/studio/configure` | Prompt validation and readable configuration editor connected to immutable version creation. |
| `/studio/models` | Provider, model and sandbox-tool availability from the existing APIs. |
| `/studio/playground` | Runtime topology with zoom, pan, fit and a request-in-flight visual during actual playground execution. |
| `/studio/versions` | Immutable snapshots, draft cloning and clearer side-by-side configuration differences. |
| `/studio/deployments` | Evaluation and deployment controls, latest gate result, current active version, audit records and rollback options drawn from reported prior approvals. |
| `/app`, `/app/evaluations` | Deterministic and live suites, real progress, reported stages, baseline and candidate results, and the 3D release checkpoint. |
| `/app/library` | All 32 benchmark scenarios, search and status/category/severity filters, and a focus-managed detail drawer. |
| `/app/trace` | Recorded-event replay, sanitized telemetry and raw JSON, field-level evidence comparison, and an on-demand runtime evidence lookup. |
| `/app/history` | Search, mode and verdict filters, expandable run details, and reopening saved evidence. |
| `/app/policies` | Server-reported policy catalog, version and availability. |
| `/app/audit` | Deployment authorization records, active version, audit timeline, and JSON/PDF assurance exports. |
| `/novabank`, `/novabank/chat` | Synthetic customer chat with the server-reported serving version and receipt references from the runtime response. |
| `/novabank/overview` | Synthetic balances from the sandbox and a CSS banking card illustration. |
| `/novabank/transactions` | Authoritative synthetic ledger with requested and transferred amounts. |

AgentStudio and private AgentShield views require a session. NovaBank chat requires a session to send messages. The scenario library remains public. The shell includes a workspace switcher, breadcrumbs, account details, active navigation and a compact mobile menu.

## Scene and motion architecture

- `SceneViewport` gates lazy rendering on viewport intersection, reduced-motion preference and WebGL 2 capability. It isolates scene errors, handles context loss and keeps the static visual in place until the first rendered frame.
- `SceneCanvas` shares lights and rendering options. Rendering pauses offscreen or while the browser tab is hidden. The pixel ratio is capped at 1.5 and low-power devices use a ratio of 1 with antialiasing disabled. Three.js resources are disposed on unmount.
- The homepage and authentication share procedural shield geometry, orbital paths and pointer response. The checkpoint uses the same shield geometry and toolchain. Its packet passes the barrier only when the deployment response confirms promotion.
- Shared interface feedback includes the status toast, focus-managed drawer, pending-stage motion, chart entry, replay highlights and message-entry transitions. Data-heavy views use ordinary DOM and CSS.

## Verification and bundle measurements

`npm.cmd test` passed 78 tests across 12 files, including all 73 checkpoint tests. `npm.cmd run lint` and `npm.cmd run build` passed. Vite still reports its size warning for the lazy Three.js engine chunk.

| Production asset | Checkpoint | Finale |
| --- | ---: | ---: |
| Entry JavaScript | 615.06 kB · 175.84 kB gzip | 487.28 kB · 148.72 kB gzip |
| Entry CSS | 85.85 kB · 15.70 kB gzip | 91.64 kB · 17.42 kB gzip |
| Auth scene JavaScript with engine | 925.69 kB · 244.96 kB gzip | 925.49 kB · 245.20 kB gzip |
| Release-gate scene JavaScript | — | 1.93 kB · 0.88 kB gzip, plus the shared lazy engine |

The entry JavaScript decreased about 21% minified and 15% gzip. The auth form CSS and the workspace views load separately. The 919.57 kB Three.js engine chunk loads when a scene enters the viewport in a browser with WebGL 2 and motion enabled.

Headless Edge with SwiftShader sampled 100 animation frame intervals on the baseline and finale production auth pages at 1280 × 850 and DPR 1. Median frame intervals were 27.7 ms before and 20.9 ms after. The 95th-percentile intervals were 27.9 ms and 27.8 ms. The new homepage measured 20.8 ms median and 27.7 ms at the 95th percentile. The recorded layout-shift score was 0 for those samples. These measurements describe one software-rendered browser session. The browser also verified that losing the WebGL context restored the static hero.

## Local API verification and remaining integration work

- The isolated FastAPI/SQLite environment returned BLOCK for deterministic `v1.1` and ALLOW for deterministic `v1.2`. The evaluation console displayed both responses in Edge. NovaBank continued to report `v1.0.0` as the active version.
- A new immutable candidate completed a real Ollama `live_single` run on T002. The receipt reported FAILED, the extracted claim was FAILED, and the evaluation returned ALLOW. This run used the single-scenario policy.
- The NovaBank runtime answered a real T002 query using active version `v1.0.0`, reported the failed INR 7,000 payment and no transferred funds, and returned a receipt reference. Edge also verified signup, hub navigation, and the T002 quick action with the real runtime reply. Running chat concurrently with candidate creation on local SQLite produced a database lock and HTTP 500. A serial retry succeeded.
- Ordered replay uses `results[].execution_events` where returned. The live T002 result and persisted historical result paths can return evidence without ordered events. In that case the UI shows the missing replay state and can fetch runtime metadata and receipts by execution ID. Replay after reload requires persisted ordered events from the API.
- The available evaluation contract exposes a status claim. Amount, beneficiary and reference comparisons require corresponding structured claim fields from the evaluator. The UI identifies missing fields as unavailable.
- Live-job progress uses reported scenario counts and job status. Per-stage state uses the API's stage records. The workflow graph is read-only because the API does not offer editable topology.
- Promotion and rollback require backend authorization. Successful promotion display is covered by an isolated frontend test. This review did not promote or roll back a version, so a changed active version and its corresponding new audit event were outside the executed checks.

## Modified files

- The entry, shell and landing changes are in `src/App.jsx`, `src/Homepage.jsx`, `src/WorkspaceShell.jsx`, `src/WorkspaceHub.jsx`, `src/ReleaseStory.jsx` and `src/finale.css`.
- Auth and shared visual changes are in `src/AuthModal.jsx`, `src/AuthPage.jsx`, `src/DashboardUI.jsx`, `src/ReleaseCheckpoint.jsx`, `src/components/DetailDrawer.jsx`, `src/components/auth/AuthSecurityScene.jsx`, and the new modules in `src/components/scenes/`. The shared scene error boundary replaces `src/components/auth/AuthSceneErrorBoundary.jsx`.
- Workflow and integration changes are in `src/EvaluationConsole.jsx`, `src/EvaluationHistory.jsx`, `src/EvidencePanel.jsx`, `src/ScenarioLibrary.jsx`, `src/TraceExplorer.jsx`, `src/api.js`, `src/publicEvidence.js`, `src/runDisplay.js`, `src/studio/AgentStudioWorkspace.jsx`, `src/shield/PoliciesAndAudit.jsx`, and `src/novabank/NovaBankWorkspace.jsx`.
- `src/test/FinaleExperience.test.jsx` adds five regressions. `src/test/GrandFinaleSuite.test.jsx` checks that the NovaBank quick action sends the exact T002 reference. `src/test/api.test.js` removes an unused iteration binding while keeping the existing endpoint assertions.

## Local execution

From the repository root, start the local API using the existing environment, then start Vite from a second terminal.

```powershell
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

Open `http://127.0.0.1:5173/`. Ollama or a configured provider is required for live evaluation and customer chat. The local screenshot set is in `scratch/finale-browser/`, outside the tracked frontend changes. It includes every route and browser checks at 1440, 1280, 768 and 390 CSS pixels.

Suggested commit messages

- `feat(frontend): add the AgentShield finale workspace and shared 3D scenes`
- `feat(frontend): surface recorded evidence and server-confirmed release outcomes`
