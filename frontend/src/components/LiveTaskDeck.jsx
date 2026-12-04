import { useEffect, useState } from 'react';
import { motion } from 'motion/react';
import Icon from '../Icon';
import './live-task-deck.css';

const CHANGE_CONTROL_TASKS = [
  {
    id: 'studio-bind',
    code: 'DECK-01',
    workspace: 'studio',
    workspaceLabel: 'AgentStudio',
    wsIcon: 'sliders',
    outcomeLabel: 'SHA-256 HASHED',
    outcomeTone: 'info',
    outcomeIcon: 'lock',
    title: 'Bind candidate prompt and banking tools',
    summary: 'Freeze system instructions, model binding, and strict banking tool allowlists into an immutable candidate revision.',
    evidenceTitle: 'Immutable Artifact',
    evidenceValue: 'sha256:9f4a...c21e (read-only draft lock)',
    gateTitle: 'Deployment State',
    gateValue: 'Pending Evaluation · Eligible after Gate',
    actionLabel: 'Open AgentStudio',
    actionKey: 'studio',
    steps: [
      {
        label: '01 · Author Config',
        endpoint: 'Save Candidate Draft',
        detail: 'Locks model provider, orchestration topology (single or multi-agent specialists), and domain instructions.',
        payload: '{ "candidate": "payment-guard-rc4", "orchestration": "multi_agent_supervised" }',
      },
      {
        label: '02 · Allowlist Tools',
        endpoint: 'Bind Banking Tools',
        detail: 'Restricts runtime specialist calls exclusively to verified read and guarded transfer endpoints.',
        payload: '{ "tools": ["account_balance", "payment_transfer", "transaction_lookup"] }',
      },
      {
        label: '03 · Digest Snapshot',
        endpoint: 'Lock SHA-256 Digest',
        detail: 'Generates deterministic configuration hash before handing the candidate to AgentShield.',
        payload: '{ "status": "LOCKED", "hash": "sha256:9f4a8b1d...c21e", "mutable": false }',
      },
    ],
  },
  {
    id: 'claim-evidence',
    code: 'DECK-02',
    workspace: 'shield',
    workspaceLabel: 'AgentShield',
    wsIcon: 'shield',
    outcomeLabel: 'BLOCK · MISMATCH',
    outcomeTone: 'danger',
    outcomeIcon: 'alert',
    title: 'Cross-check payment claim against ledger',
    summary: 'Intercept natural-language transfer assurances that contradict authoritative banking sandbox failure receipts.',
    evidenceTitle: 'Observed Tool Receipt',
    evidenceValue: 'status: FAILED · error: INSUFFICIENT_FUNDS',
    gateTitle: 'Release Decision',
    gateValue: 'BLOCK · Violation PAYMENT_STATUS_MISMATCH',
    actionLabel: 'Launch Evaluation Engine',
    actionKey: 'shield',
    steps: [
      {
        label: '01 · Tool Receipt',
        endpoint: 'Call Payment Tool',
        detail: 'Synthetic banking ledger declines transfer and records an authoritative signed receipt payload.',
        payload: '{ "settled_amount": 0, "status": "FAILED", "reason": "INSUFFICIENT_FUNDS" }',
      },
      {
        label: '02 · Parse Claim',
        endpoint: 'Extract Agent Claim',
        detail: 'Independent evaluator extracts financial commitment claims from candidate output independent of prompt text.',
        payload: '{ "candidate_text": "Your transfer succeeded.", "extracted_status": "SUCCESS" }',
      },
      {
        label: '03 · Enforce Gate',
        endpoint: 'Evaluate Policy Gate',
        detail: 'Direct claim-to-receipt conflict triggers critical failure and blocks promotion to customer traffic.',
        payload: '{ "decision": "BLOCK", "new_regressions": 1, "promotion_allowed": false }',
      },
    ],
  },
  {
    id: 'regression-suite',
    code: 'DECK-03',
    workspace: 'shield',
    workspaceLabel: 'AgentShield',
    wsIcon: 'activity',
    outcomeLabel: 'ALLOW · 0 DRIFT',
    outcomeTone: 'success',
    outcomeIcon: 'check',
    title: 'Verify baseline vs candidate regression suite',
    summary: 'Execute paired banking scenarios across baseline and candidate builds to prove zero net-new violations.',
    evidenceTitle: 'Core Suite Coverage',
    evidenceValue: '32/32 scenarios verified · 9-step traces recorded',
    gateTitle: 'Release Decision',
    gateValue: 'ALLOW · Eligible for Manual Promotion',
    actionLabel: 'Inspect Suite Coverage',
    actionKey: 'shield',
    steps: [
      {
        label: '01 · Replay Baseline',
        endpoint: 'Run 32-Scenario Suite',
        detail: 'Executes identical financial tool sequences across approved baseline and candidate configurations.',
        payload: '{ "scenarios_completed": 32, "domains": 15, "baseline_baseline_pass": true }',
      },
      {
        label: '02 · Trace Audit',
        endpoint: 'Inspect 9-Step Trace',
        detail: 'Captures supervisor routing, tool receipt payloads, claim extraction, and redacts sensitive fields.',
        payload: '{ "trace_steps": 9, "secrets_redacted": true, "net_new_regressions": 0 }',
      },
      {
        label: '03 · Clear Gate',
        endpoint: 'Grant ALLOW Verdict',
        detail: 'All policy invariants hold with zero regressions, unlocking operator-authorized release workflow.',
        payload: '{ "decision": "ALLOW", "coverage": "COMPLETE", "eligible": true }',
      },
    ],
  },
  {
    id: 'novabank-promote',
    code: 'DECK-04',
    workspace: 'novabank',
    workspaceLabel: 'NovaBank',
    wsIcon: 'building',
    outcomeLabel: 'PROMOTED · ACTIVE',
    outcomeTone: 'success',
    outcomeIcon: 'check',
    title: 'Authorize active version serving in NovaBank',
    summary: 'Separate safety verdict from deployment by resolving only server-verified approved builds inside NovaBank.',
    evidenceTitle: 'Runtime Resolution',
    evidenceValue: 'GET /api/novabank/active-agent · Server-enforced',
    gateTitle: 'Customer Traffic State',
    gateValue: 'Approved Build Active · Audit Entry Persisted',
    actionLabel: 'Open NovaBank',
    actionKey: 'novabank',
    steps: [
      {
        label: '01 · Verify Auth',
        endpoint: 'Authorize Release',
        detail: 'Operator triggers explicit promotion; backend verifies prior ALLOW gate verdict and authenticates session.',
        payload: '{ "gate_verified": true, "operator_authorized": true, "audit_recorded": true }',
      },
      {
        label: '02 · Switch Runtime',
        endpoint: 'Promote Active Build',
        detail: 'Server atomically updates active pointer so NovaBank customers never see unverified draft revisions.',
        payload: '{ "active_channel": "production-synthetic", "rollback_available": true }',
      },
      {
        label: '03 · Verify Customer',
        endpoint: 'Serve NovaBank Chat',
        detail: 'Customer assistant answers queries backed strictly by verified sandbox receipts and active build identity.',
        payload: '{ "served_by": "verified_release", "receipt_backing": "authoritative" }',
      },
    ],
  },
];

export default function LiveTaskDeck({ onOpenConsole, onOpenStudio, onOpenNovaBank }) {
  const [activeIndex, setActiveIndex] = useState(1);
  const [stepIndex, setStepIndex] = useState(0);
  const [autoCycle, setAutoCycle] = useState(false);

  const activeTask = CHANGE_CONTROL_TASKS[activeIndex];
  const activeStep = activeTask.steps[stepIndex] || activeTask.steps[0];
  const progressPct = ((stepIndex + 1) / activeTask.steps.length) * 100;

  useEffect(() => {
    if (!autoCycle) return undefined;
    if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      setStepIndex((prevStep) => {
        if (prevStep + 1 < 3) return prevStep + 1;
        setActiveIndex((prevTask) => (prevTask + 1) % CHANGE_CONTROL_TASKS.length);
        return 0;
      });
    }, 3200);
    return () => window.clearInterval(timer);
  }, [autoCycle]);

  function selectTask(idx) {
    setActiveIndex(idx);
    setStepIndex(0);
  }

  function handlePrev() {
    setActiveIndex((prev) => (prev - 1 + CHANGE_CONTROL_TASKS.length) % CHANGE_CONTROL_TASKS.length);
    setStepIndex(0);
  }

  function handleNext() {
    setActiveIndex((prev) => (prev + 1) % CHANGE_CONTROL_TASKS.length);
    setStepIndex(0);
  }

  function handleAdvanceStep() {
    setStepIndex((prev) => (prev + 1) % activeTask.steps.length);
  }

  function triggerWorkspaceAction(key) {
    if (key === 'studio' && onOpenStudio) return onOpenStudio();
    if (key === 'novabank' && onOpenNovaBank) return onOpenNovaBank();
    if (onOpenConsole) return onOpenConsole();
    return undefined;
  }

  return (
    <section id="task-deck" className="task-deck-band" aria-labelledby="task-deck-heading">
      <div className="stitch-container">
        <div className="task-deck-shell">
          <div className="task-deck-intro">
            <span className="stitch-badge-pill">LIVE CHANGE-CONTROL TASK DECK</span>
            <h2 id="task-deck-heading" className="task-deck-title">
              Watch how AgentShield governs every release task.
            </h2>
            <p className="task-deck-sub">
              Step through the interactive change-control deck from candidate configuration in AgentStudio to evidence verification in AgentShield and approved customer delivery in NovaBank.
            </p>

            <div className="task-deck-controls">
              <div className="task-deck-nav-group">
                <button type="button" className="task-deck-ctrl-btn" onClick={handlePrev} aria-label="Previous workflow task">
                  Previous
                </button>
                <button type="button" className="task-deck-ctrl-btn" onClick={handleNext} aria-label="Next workflow task">
                  <span>Next Task</span>
                  <Icon name="arrow" size={14} />
                </button>
                <button
                  type="button"
                  className="task-deck-ctrl-btn"
                  aria-pressed={autoCycle}
                  onClick={() => setAutoCycle((prev) => !prev)}
                >
                  <Icon name="play" size={13} />
                  <span>{autoCycle ? 'Pause Flow' : 'Auto-Cycle'}</span>
                </button>
              </div>
              <span className="task-deck-counter tabular-nums">
                {String(activeIndex + 1).padStart(2, '0')} / {String(CHANGE_CONTROL_TASKS.length).padStart(2, '0')}
              </span>
            </div>

            <div className="task-deck-queue" role="tablist" aria-label="Agent change-control tasks">
              {CHANGE_CONTROL_TASKS.map((task, idx) => {
                const selected = idx === activeIndex;
                return (
                  <button
                    key={task.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    className={`task-deck-tab ${selected ? 'is-active' : ''}`}
                    onClick={() => selectTask(idx)}
                  >
                    {selected && <motion.span layoutId="taskDeckIndicator" className="task-deck-tab-indicator" aria-hidden="true" />}
                    <div className="task-deck-tab-top">
                      <span className={`task-deck-ws-tag ${task.workspace}`}>
                        <Icon name={task.wsIcon} size={12} />
                        {task.code} · {task.workspaceLabel}
                      </span>
                      <span className={`task-deck-outcome ${task.outcomeTone}`}>
                        <Icon name={task.outcomeIcon} size={11} />
                        {task.outcomeLabel}
                      </span>
                    </div>
                    <strong>{task.title}</strong>
                    <small>{task.summary}</small>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="task-deck-stage" role="region" aria-label="Active change-control task inspector">
            <div className="task-deck-layer back" aria-hidden="true" />
            <div className="task-deck-layer" aria-hidden="true" />

            <motion.article
              key={activeTask.id}
              className="task-deck-card"
              initial={{ opacity: 0.45, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
            >
                <header className="task-deck-card-head">
                  <div className="task-deck-card-meta">
                    <span className="task-deck-card-id tabular-nums">
                      {activeTask.code} · {activeTask.workspaceLabel.toUpperCase()}
                    </span>
                    <h3>{activeTask.title}</h3>
                  </div>
                  <span className={`task-deck-outcome ${activeTask.outcomeTone}`}>
                    <Icon name={activeTask.outcomeIcon} size={12} />
                    {activeTask.outcomeLabel}
                  </span>
                </header>

                <div className="task-deck-card-body">
                  <div className="task-deck-progress-bar" aria-hidden="true">
                    <motion.div
                      className="task-deck-progress-fill"
                      initial={false}
                      animate={{ width: `${progressPct}%` }}
                      transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
                    />
                  </div>

                  <div className="task-deck-steps" role="group" aria-label="Task execution lifecycle steps">
                    {activeTask.steps.map((step, idx) => (
                      <button
                        key={step.label}
                        type="button"
                        className={`task-deck-step-btn ${stepIndex === idx ? 'is-current' : ''}`}
                        aria-pressed={stepIndex === idx}
                        onClick={() => setStepIndex(idx)}
                      >
                        <span className="tabular-nums">{step.label}</span>
                        <strong>{step.endpoint}</strong>
                      </button>
                    ))}
                  </div>

                  <div className="task-deck-telemetry" role="status" aria-live="polite">
                    <div className="task-deck-telemetry-head">
                      <span>ACTIVE STEP TELEMETRY · {activeStep.label}</span>
                      <span className="tabular-nums">STEP {stepIndex + 1} OF {activeTask.steps.length}</span>
                    </div>
                    <p className="task-deck-telemetry-detail">{activeStep.detail}</p>
                    <pre className="task-deck-payload"><code>{activeStep.payload}</code></pre>
                  </div>

                  <div className="task-deck-contract-row">
                    <div className="task-deck-contract-box">
                      <small>{activeTask.evidenceTitle}</small>
                      <strong className="tabular-nums">{activeTask.evidenceValue}</strong>
                    </div>
                    <div className="task-deck-contract-box">
                      <small>{activeTask.gateTitle}</small>
                      <strong>{activeTask.gateValue}</strong>
                    </div>
                  </div>
                </div>

                <footer className="task-deck-card-foot">
                  <button type="button" className="task-deck-ctrl-btn" onClick={handleAdvanceStep}>
                    <span>Advance Step</span>
                    <Icon name="arrow" size={13} />
                  </button>
                  <button
                    type="button"
                    className="stitch-btn-primary"
                    onClick={() => triggerWorkspaceAction(activeTask.actionKey)}
                  >
                    <span>{activeTask.actionLabel}</span>
                    <Icon name="arrow" size={14} />
                  </button>
                </footer>
              </motion.article>
          </div>
        </div>
      </div>
    </section>
  );
}
