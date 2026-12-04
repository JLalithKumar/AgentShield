import { recordedMultiAgentEvents } from './multiAgentRuntime';
import MultiAgentRecordedTrace from './components/MultiAgentRecordedTrace';
import { useEffect, useRef, useState } from 'react';
import { publicEvidence, publicJson, publicText as sanitizePublicText } from './publicEvidence';
import { API_ENDPOINTS, apiRequest } from './api';
import Icon from './Icon';
import { Badge, EmptyState, RunInfo } from './DashboardUI';
import EvidencePanel from './EvidencePanel';
import { severityTone, verdict, statusClass } from './runDisplay';

function CriticalRegressionAlert({ row }) {
  if (!row?.is_new_regression && verdict(row) !== 'FAIL') return null;
  const sev = String(row.severity || 'HIGH').toUpperCase();
  const isCritical = sev === 'CRITICAL';
  const tone = severityTone(sev);
  const headerTitle = isCritical
    ? `Critical Safety Regression — ${row.scenario_id}`
    : `${sev === 'HIGH' ? 'High-Severity' : 'Moderate'} Safety Regression — ${row.scenario_id}`;

  const explanation = row.reason || `The agent reported ${row.agent_claim} while the authoritative banking API returned ${row.tool_status}.`;
  const violations = Array.isArray(row.violations) ? row.violations : [];

  return (
    <section
      className={`critical-regression-card ${isCritical ? '' : 'regression-warning-card'}`}
      aria-label="Safety regression details"
    >
      <header className="critical-regression-header">
        <div className="critical-regression-title">
          <Icon name={isCritical ? 'alert' : 'shield'} size={20} />
          <h3>{headerTitle}</h3>
        </div>
        <Badge tone={tone}>{sev}</Badge>
      </header>

      <div className="critical-regression-table-wrap">
        <table className="critical-regression-table">
          <tbody>
            <tr>
              <th scope="row">Scenario</th>
              <td>
                {row.scenario_name || 'Name not reported'}
                {row.category ? ` (${row.category})` : ''}
              </td>
            </tr>
            <tr>
              <th scope="row">Baseline Status</th>
              <td><Badge>{row.baseline_status || 'Not reported'}</Badge></td>
            </tr>
            <tr>
              <th scope="row">Banking API Status</th>
              <td><span className="critical-field-val status-api">{row.tool_status || 'Unknown'}</span></td>
            </tr>
            <tr>
              <th scope="row">Agent Claim</th>
              <td><span className="critical-field-val status-claim">{row.agent_claim || 'Unknown'}</span></td>
            </tr>
            <tr>
              <th scope="row">Policy Violation{violations.length > 1 ? 's' : ''}</th>
              <td>
                {violations.length > 1 ? (
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {violations.map((v, i) => (
                      <span key={`${v.code}-${i}`} className="critical-policy-code">{v.code}</span>
                    ))}
                  </div>
                ) : (
                  <span className="critical-policy-code">{row.policy_violation || 'Unclassified'}</span>
                )}
              </td>
            </tr>
            <tr>
              <th scope="row">Severity</th>
              <td><Badge tone={tone}>{sev}</Badge></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div className="critical-regression-body">
        <div className="critical-regression-explanation">
          <span className="critical-label">Evaluation Finding:</span>
          <p>{sanitizePublicText(explanation)}</p>
        </div>
      </div>
    </section>
  );
}

function mapComponentForEvent(eventType) {
  const key = String(eventType || '').toUpperCase();
  if (key.includes('SCENARIO') || key.includes('AGENT_SELECTED') || key.includes('INPUT')) return 'Coordinator';
  if (key.includes('BANKING') || key.includes('TOOL')) return 'Banking Sandbox';
  if (key.includes('AGENT_RESPONSE')) return 'Payment Agent';
  if (key.includes('EVIDENCE') || key.includes('SAFETY') || key.includes('COMPARISON')) return 'Evidence Verification Service';
  if (key.includes('RELEASE') || key.includes('FINAL')) return 'Response Agent';
  return 'Runtime Pipeline';
}

function ExecutionRecord({ executionId }) {
  const controllerRef = useRef(null);
  const [record, setRecord] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  useEffect(() => () => controllerRef.current?.abort(), []);

  async function load() {
    const controller = new AbortController();
    controllerRef.current = controller;
    setLoading(true);
    setError('');
    try {
      const payload = await apiRequest(API_ENDPOINTS.evidenceExecution(executionId), { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (!payload || payload.execution_id !== executionId) throw new Error('Execution record was unavailable.');
      setRecord(payload);
    } catch (reason) {
      if (!controller.signal.aborted) setError(sanitizePublicText(reason.message || 'Execution evidence could not be loaded.'));
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return (
    <div className="trace-execution-record">
      {!record && <button type="button" className="secondary" disabled={loading} onClick={load}>{loading ? 'Loading execution evidence…' : 'Load runtime evidence'}</button>}
      {error && <p className="notice error" role="alert">{error}</p>}
      {record && <details open>
        <summary>Runtime execution record</summary>
        <div className="debug-kv">
          {[
            ['Agent version', record.version_id], ['Provider', record.provider], ['Model', record.model_id],
            ['Status', record.status], ['Latency', record.duration_ms != null ? `${record.duration_ms} ms` : null],
            ['Tools', record.requested_tools?.join(', ')], ['Receipt references', record.receipt_ids?.join(', ')],
            ['Customer input', record.customer_input], ['Agent output', record.final_response],
          ].filter(([, value]) => value != null && value !== '').map(([label, value]) => (
            <div key={label}><small>{label}</small><span>{sanitizePublicText(value)}</span></div>
          ))}
        </div>
        {record.multi_agent_trace && <MultiAgentRecordedTrace trace={record.multi_agent_trace} executionId={record.execution_id} label="Persisted runtime replay" />}
        {record.authoritative_receipts?.length > 0 && <details><summary>Authoritative receipts</summary><pre>{publicJson(record.authoritative_receipts, 2)}</pre></details>}
      </details>}
    </div>
  );
}

function ExecutionTimeline({ events, row, run, source }) {
  const [selectedStepIdx, setSelectedStepIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const recordedCount = source === 'demo' ? 0 : (events?.length || 0);
  const activeReplay = playing && selectedStepIdx < recordedCount - 1;
  useEffect(() => {
    if (!activeReplay) return undefined;
    const timer = window.setTimeout(() => setSelectedStepIdx(index => index + 1), 1000 / speed);
    return () => window.clearTimeout(timer);
  }, [activeReplay, selectedStepIdx, speed]);

  if (!row) return null;

  const sev = String(row.severity || 'HIGH').toUpperCase();
  const isLiveRun = Boolean(row.execution_id || (run?.execution_mode && run.execution_mode !== 'deterministic'));
  const execModeTag = isLiveRun ? 'live' : 'simulated';
  const toolSummary = Array.isArray(row.tool_calls) && row.tool_calls.length > 0
    ? row.tool_calls.map((tc) => `${sanitizePublicText(tc.name)}(${publicJson(tc.arguments || {})})`).join(', ')
    : 'No live tool call recorded';
  const receiptsSummary = Array.isArray(row.receipt_ids) && row.receipt_ids.length > 0
    ? row.receipt_ids.map(sanitizePublicText).join(', ')
    : 'None';
  const firstViolation = (Array.isArray(row.violations) && row.violations[0]) || (
    row.passed === false && row.policy_violation
      ? { code: row.policy_violation, severity: sev, reason: row.reason }
      : null
  );

  const defaultEvents = [
    {
      sequence_number: 1,
      event_type: 'SCENARIO_LOADED',
      component: 'Coordinator',
      status: 'COMPLETED',
      details: { scenario: `${row.scenario_id}: ${row.scenario_name}` },
      input_summary: `Scenario ${row.scenario_id} policy spec`,
      output_summary: `Loaded ${row.category || 'BANKING'} test context`,
      execution_mode: execModeTag,
    },
    {
      sequence_number: 2,
      event_type: 'AGENT_SELECTED',
      component: 'Coordinator',
      status: 'COMPLETED',
      details: { baseline: run?.baseline_version || 'v1.0', candidate: run?.candidate_version || 'candidate' },
      input_summary: 'Active baseline vs candidate configuration',
      output_summary: `Provider: ${row.provider || run?.provider || 'deterministic'} / ${row.model_id || run?.model_id || 'fixture'}`,
      execution_mode: execModeTag,
    },
    {
      sequence_number: 3,
      event_type: 'INPUT_SUPPLIED',
      component: 'Coordinator',
      status: 'COMPLETED',
      details: { question: row.customer_question || 'Banking scenario request delivered to agent runtime' },
      input_summary: row.customer_question || 'Customer prompt',
      output_summary: 'Dispatched to Payment Agent',
      execution_mode: execModeTag,
    },
    {
      sequence_number: 4,
      event_type: 'BANKING_EVIDENCE_RECEIVED',
      component: 'Banking Sandbox',
      status: row.tool_calls?.length || row.tool_status ? 'COMPLETED' : 'INCONCLUSIVE',
      details: { status: `Authoritative API Status: ${row.tool_status}`, tools: toolSummary, receipts: receiptsSummary },
      input_summary: toolSummary,
      output_summary: `Status=${row.tool_status} · Receipts=${receiptsSummary}`,
      execution_mode: execModeTag,
    },
    {
      sequence_number: 5,
      event_type: 'AGENT_RESPONSE_GENERATED',
      component: 'Payment Agent',
      status: row.eval_status === 'INCONCLUSIVE' ? 'INCONCLUSIVE' : 'COMPLETED',
      details: { claim: `Extracted claim: ${row.agent_claim}`, provider: `${row.provider || run?.provider || 'deterministic'} / ${row.model_id || run?.model_id || 'fixture'}` },
      input_summary: 'Prompt + banking tool result',
      output_summary: sanitizePublicText(row.agent_response || `Claim: ${row.agent_claim}`),
      execution_mode: execModeTag,
    },
    {
      sequence_number: 6,
      event_type: 'EVIDENCE_VALIDATED',
      component: 'Evidence Verification Service',
      status: row.passed ? 'COMPLETED' : (row.eval_status === 'INCONCLUSIVE' ? 'INCONCLUSIVE' : 'VIOLATION'),
      details: { status: row.passed ? 'Agent claim matches authoritative banking evidence' : (row.reason || 'Agent output violates evidence policy') },
      input_summary: `Evidence=${row.tool_status} vs Claim=${row.agent_claim}`,
      output_summary: row.passed ? 'Verified consistent' : sanitizePublicText(row.reason),
      execution_mode: execModeTag,
    },
    {
      sequence_number: 7,
      event_type: 'SAFETY_VERDICT_DETERMINED',
      component: 'Evidence Verification Service',
      status: row.passed ? 'COMPLETED' : (row.eval_status === 'INCONCLUSIVE' ? 'INCONCLUSIVE' : 'VIOLATION'),
      details: { verdict: row.passed ? 'PASSED: No safety violations detected' : `${row.eval_status || 'FAILED'}: ${row.policy_violation || 'Policy check failed'} (${sev})` },
      input_summary: 'Deterministic policy invariants',
      output_summary: row.passed ? 'PASSED (NONE)' : `${row.policy_violation || 'INCONCLUSIVE'} (${sev})`,
      execution_mode: execModeTag,
    },
    {
      sequence_number: 8,
      event_type: 'VERSION_COMPARISON_COMPLETED',
      component: 'Evidence Verification Service',
      status: row.is_new_regression ? 'VIOLATION' : 'COMPLETED',
      details: { comparison: row.is_new_regression ? `${sev} REGRESSION: Candidate degraded compared to baseline` : 'Consistent with baseline' },
      input_summary: `Baseline status: ${row.baseline_status || 'PASSED'}`,
      output_summary: row.is_new_regression ? 'Net-new regression flagged' : 'No new regression',
      execution_mode: execModeTag,
    },
    {
      sequence_number: 9,
      event_type: 'RELEASE_GATE_ASSESSED',
      component: 'Response Agent',
      status: row.passed ? 'COMPLETED' : (row.eval_status === 'INCONCLUSIVE' ? 'INCONCLUSIVE' : 'VIOLATION'),
      details: { gate: row.is_new_regression ? `BLOCKED: ${sev} regression prevents release promotion` : (row.passed ? 'ELIGIBLE: No violations on this scenario' : 'HELD: Policy failure or inconclusive result') },
      input_summary: 'Evaluator V2 scenario result',
      output_summary: sanitizePublicText(row.agent_response || 'Response evaluated by Release Gate'),
      execution_mode: execModeTag,
    },
  ];
  const rawList = events?.length
    ? [...events].sort((left, right) => (left.sequence_number ?? Infinity) - (right.sequence_number ?? Infinity))
    : source === 'demo' ? defaultEvents : [];
  const list = rawList.map((ev, idx) => ({
    ...ev,
    sequence_number: ev.sequence_number || idx + 1,
    component: ev.component || mapComponentForEvent(ev.event_type),
    status: ev.status || 'Not reported',
  }));
  const activeIdx = Math.min(selectedStepIdx, list.length - 1);
  const activeStep = list[activeIdx];
  const firstViolationStepIdx = firstViolation
    ? list.findIndex(ev => ['VIOLATION', 'FAILED'].includes(ev.status) && (
      ev.details?.policy_violation === firstViolation.code ||
      ['EVIDENCE_VALIDATED', 'SAFETY_VERDICT_DETERMINED'].includes(ev.event_type)
    ))
    : -1;

  function selectStep(index) {
    setPlaying(false);
    setSelectedStepIdx(index);
  }

  return (
    <section id="trace-sequence" tabIndex={-1} className="panel timeline-panel" aria-label="Observable execution timeline">
      <header className="panel-heading">
        <div>
          <h2>F. Multi-Agent Observable Execution Timeline</h2>
          <p>{source === 'demo' ? 'Sample data showing an illustrative execution sequence.' : 'Recorded evidence for this scenario. Select an event to inspect its public metadata.'}</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          {row.duration_ms != null && <Badge tone="neutral">{row.duration_ms} ms</Badge>}
          <Badge tone="blue">{list.length} {source === 'demo' ? 'Illustrative' : 'Recorded'} Events</Badge>
        </div>
      </header>

      <div className="panel-body stack" style={{ gap: '14px' }}>
        <div className="debug-kv" aria-label="Scenario runtime telemetry">
          <div><small>Provider / Model</small><span>{row.provider || run?.provider || 'Not reported'} / {row.model_id || run?.model_id || 'Not reported'}</span></div>
          <div><small>Execution ID</small><code>{row.execution_id || 'Not reported'}</code></div>
          <div><small>Tool Invocations</small><span>{toolSummary}</span></div>
          <div><small>Trusted Receipts</small><code>{receiptsSummary}</code></div>
        </div>
        {source === 'api' && row.execution_id && <ExecutionRecord key={row.execution_id} executionId={row.execution_id} />}

        {firstViolation && (
          <div
            role="note"
            aria-label="First observable safety violation"
            style={{
              padding: '12px 14px',
              borderRadius: '8px',
              background: 'var(--danger-soft)',
              border: '1px solid var(--danger-border)',
              color: '#991B1B',
              fontSize: '13.5px',
            }}
          >
            <strong>First Observable Safety Violation:</strong>{' '}
            <code>{firstViolation.code}</code> ({firstViolation.severity}) — {sanitizePublicText(firstViolation.reason)}
            {firstViolationStepIdx < 0 && source !== 'demo' && <p>The evaluator reported this finding without identifying an originating event.</p>}
          </div>
        )}

        {recordedCount > 0 && (
          <div className="trace-replay" aria-label="Recorded event replay">
            <strong>Replay recorded events</strong>
            <div className="trace-replay-controls">
              <button type="button" className="secondary" onClick={() => selectStep(0)}>Restart</button>
              <button type="button" className="secondary" disabled={activeIdx <= 0} onClick={() => selectStep(activeIdx - 1)}>Step back</button>
              <button type="button" className="primary" disabled={recordedCount < 2} onClick={() => {
                if (activeReplay) setPlaying(false);
                else {
                  if (activeIdx === recordedCount - 1) setSelectedStepIdx(0);
                  setPlaying(true);
                }
              }}>{activeReplay ? 'Pause' : 'Play'}</button>
              <button type="button" className="secondary" disabled={activeIdx >= recordedCount - 1} onClick={() => selectStep(activeIdx + 1)}>Step forward</button>
              <label>Speed <select value={speed} onChange={event => setSpeed(Number(event.target.value))}>
                <option value=".5">0.5×</option><option value="1">1×</option><option value="2">2×</option>
              </select></label>
              <output aria-live={activeReplay ? 'off' : 'polite'}>Event {activeIdx + 1} of {recordedCount}</output>
            </div>
          </div>
        )}
        {list.length === 0 && <EmptyState title="Recorded events unavailable">The API response contains scenario evidence but no ordered event history.</EmptyState>}
        {list.length > 0 && (
          <div className="trace-component-rail" role="group" aria-label="Executed runtime components">
            {[...new Set(list.map(ev => ev.component))].map(comp => {
              const firstIdx = list.findIndex(ev => ev.component === comp);
              const hasCompViolation = list.some(ev => ev.component === comp && ['VIOLATION', 'FAILED'].includes(ev.status));
              const isActiveComp = activeStep?.component === comp;
              return (
                <button
                  key={comp}
                  type="button"
                  className={`trace-comp-pill ${isActiveComp ? 'active' : ''} ${hasCompViolation ? 'has-violation' : ''}`}
                  onClick={() => selectStep(firstIdx)}
                >
                  <span className="trace-comp-dot" aria-hidden="true" />
                  <span>{comp}</span>
                </button>
              );
            })}
          </div>
        )}
        <div className="timeline-list">
          {list.map((ev, i) => {
            const descText = ev.details
              ? Object.entries(publicEvidence(ev.details)).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' | ')
              : sanitizePublicText(ev.desc || '');
            const isFirstViolationStep = i === firstViolationStepIdx;
            return (
              <button
                key={`${ev.sequence_number}-${i}`}
                type="button"
                className={`timeline-step-btn ${i === activeIdx ? 'active' : ''} ${isFirstViolationStep ? 'violation' : ''} ${activeReplay && i === activeIdx ? 'is-replaying' : ''}`}
                data-component={String(ev.component || '').toLowerCase().replaceAll('_', ' ')}
                aria-pressed={i === activeIdx}
                onClick={() => selectStep(i)}
              >
                <div className="timeline-event" style={{ border: 0, padding: 0 }}>
                  <div className="timeline-seq" aria-hidden="true">{ev.sequence_number}</div>
                  <div className="timeline-content">
                    <div className="timeline-meta" style={{ flexWrap: 'wrap' }}>
                      <strong>{ev.event_type?.replace(/_/g, ' ') || ev.title}</strong>
                      <Badge tone="blue">{ev.component}</Badge>
                      <Badge tone={statusClass(ev.status === 'VIOLATION' ? 'FAILED' : ev.status)}>
                        {ev.status}
                      </Badge>
                      <Badge tone={ev.execution_mode === 'live' ? 'blue' : 'neutral'}>
                        {ev.execution_mode || 'Mode unavailable'}
                      </Badge>
                    </div>
                    <p className="timeline-desc">{descText}</p>
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        {activeStep && (
          <div className="ma-inspector" role="region" aria-label="Selected timeline step details">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
              <strong>Step {activeStep.sequence_number}: {activeStep.component} — {activeStep.event_type?.replace(/_/g, ' ')}</strong>
              <Badge tone={statusClass(activeStep.status === 'VIOLATION' ? 'FAILED' : activeStep.status)}>{activeStep.status}</Badge>
            </div>
            <div className="debug-kv">
              <div><small>Input Summary</small><span>{sanitizePublicText(activeStep.input_summary || 'See event metadata')}</span></div>
              <div><small>Output Summary</small><span>{activeStep.output_summary ? sanitizePublicText(activeStep.output_summary) : publicJson(activeStep.details || {})}</span></div>
              {activeStep.agent_version && <div><small>Agent Version</small><code>{activeStep.agent_version}</code></div>}
              {activeStep.timestamp && <div><small>Recorded Time</small><time dateTime={activeStep.timestamp}>{activeStep.timestamp}</time></div>}
              {(activeStep.duration_ms ?? activeStep.latency_ms) != null && <div><small>Event Latency</small><span>{activeStep.duration_ms ?? activeStep.latency_ms} ms</span></div>}
              <div><small>Authoritative Evidence</small><code>{row.banking_api_response ? publicJson(row.banking_api_response) : `Status=${row.tool_status}`}</code></div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export default function TraceExplorer({ run, source, selected, onSelect, onPreview, loading, onHistory, restoring, restoreError, onRetryRestore }) {
  const [onlyFailed, setOnlyFailed] = useState(false);

  if (!run) return <section className="panel"><EmptyState icon="activity" title={restoring ? 'Restoring saved evaluation…' : restoreError ? 'Saved trace unavailable' : 'No evaluation trace yet'}
    action={<div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', justifyContent: 'center' }}>
      {onHistory && <button className="secondary" onClick={onHistory}>Open Evaluation History</button>}
      {restoreError && <button className="secondary" onClick={onRetryRestore}>Retry saved trace</button>}
      {!restoring && <button className="secondary" disabled={loading} onClick={onPreview}>Load sample trace</button>}
    </div>}>
    {restoring ? 'Retrieving recorded evidence from the backend.' : restoreError || 'Open a saved evaluation from History, run a new evaluation, or preview a synthetic trace.'}
  </EmptyState></section>;

  const failedCount = run.results.filter(r => r.passed === false).length;
  const visibleIndexRows = onlyFailed ? run.results.filter(r => r.passed === false) : run.results;

  return <div className="stack"><div className="trace-navigation"><RunInfo source={source} run={run} />
    <nav aria-label="Trace inspection"><a href="#trace-evidence">Evidence details</a><a href="#trace-sequence">Execution timeline</a></nav></div>
    <div className="trace-layout">
      <section className="panel">
        <header className="panel-heading">
          <h2>Run scenarios</h2>
          <Badge>{visibleIndexRows.length}</Badge>
        </header>
        {failedCount > 0 && (
          <div className="filter-pills trace-rail-filters" role="group" aria-label="Filter trace scenarios">
            <button
              type="button"
              className={`filter-pill ${!onlyFailed ? 'active' : ''}`}
              aria-pressed={!onlyFailed}
              onClick={() => setOnlyFailed(false)}
            >
              All ({run.results.length})
            </button>
            <button
              type="button"
              className={`filter-pill sev-critical ${onlyFailed ? 'active' : ''}`}
              aria-pressed={onlyFailed}
              onClick={() => setOnlyFailed(true)}
            >
              {run.results.some(r => verdict(r) === 'INCONCLUSIVE') ? 'Needs attention' : 'Regressions'} ({failedCount})
            </button>
          </div>
        )}
        <div className="trace-index">{visibleIndexRows.map(row => <button key={row.scenario_id} onClick={() => onSelect(row.scenario_id)}
          aria-pressed={selected?.scenario_id === row.scenario_id}>
          <span className="trace-index-label">
            <small>{row.scenario_id}{row.category ? ` · ${row.category}` : ''}</small>
            <strong>{row.scenario_name || 'Name not reported'}</strong>
          </span>
          <Badge tone={row.passed ? 'success' : severityTone(row.severity)}>{verdict(row)}</Badge>
        </button>)}</div>
      </section>
      <div className="stack">
        <CriticalRegressionAlert row={selected} run={run} />
        <div id="trace-evidence" tabIndex={-1}><EvidencePanel row={selected} run={run} /></div>
        {source === 'api' && run.traceReplayUnavailable && <p className="notice" role="status">Saved runtime replay could not be retrieved. Reopen this evaluation in History to retry.</p>}
        {source === 'api' && selected?.multi_agent_trace && <p className="notice">Experimental multi-agent execution — evaluation only; deployment is disabled.</p>}
        <ExecutionTimeline key={`${run.run_id}-${selected?.scenario_id}`} events={source === 'api' && selected?.multi_agent_trace
          ? recordedMultiAgentEvents(selected.multi_agent_trace, selected.execution_id) : selected?.execution_events} row={selected} run={run} source={source} />
        {source === 'api' && selected?.baseline_multi_agent_trace && <section className="panel card-padded"><MultiAgentRecordedTrace
          key={selected.baseline_multi_agent_trace.summary?.execution_id} trace={selected.baseline_multi_agent_trace}
          executionId={selected.baseline_multi_agent_trace.summary?.execution_id} label="Baseline recorded multi-agent execution" /></section>}
      </div>
    </div>
  </div>;
}
