import { useState } from 'react';
import Icon from './Icon';
import { Badge, EmptyState, RunInfo } from './DashboardUI';
import EvidencePanel from './EvidencePanel';
import { severityTone, verdict } from './runDisplay';

function CriticalRegressionAlert({ row }) {
  if (!row?.is_new_regression && row?.passed !== false) return null;
  const sev = String(row.severity || 'HIGH').toUpperCase();
  const isCritical = sev === 'CRITICAL';
  const tone = severityTone(sev);
  const headerTitle = isCritical
    ? `Critical Safety Regression — ${row.scenario_id}`
    : `${sev === 'HIGH' ? 'High-Severity' : 'Moderate'} Safety Regression — ${row.scenario_id}`;

  const explanation = row.reason || `The agent reported ${row.agent_claim} while the authoritative banking API returned ${row.tool_status}.`;
  const decisionText = isCritical
    ? 'Release gate recommends blocking promotion due to a critical safety regression.'
    : 'Release gate flagged this safety policy regression as a release blocker.';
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
              <td><Badge tone={row.baseline_passed === false ? 'danger' : 'success'}>{row.baseline_status || 'PASSED'}</Badge></td>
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
          <p>{explanation}</p>
        </div>
        <div className="critical-regression-footer">
          <span className="critical-gate-impact">
            <strong>Decision Impact:</strong> {decisionText}
          </span>
        </div>
      </div>
    </section>
  );
}

function sanitizePublicText(val) {
  if (val == null) return '';
  return String(val)
    .replace(/<think>[\s\S]*?<\/think>/gi, '[private reasoning omitted]')
    .replace(/\b(api[_-]?key|password|pin|otp|secret|token)\b\s*[:=]\s*([^\s,;]+)/gi, '$1=[REDACTED]');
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

function ExecutionTimeline({ events, row, run }) {
  const [selectedStepIdx, setSelectedStepIdx] = useState(0);
  if (!row) return null;

  const sev = String(row.severity || 'HIGH').toUpperCase();
  const isLiveRun = Boolean(row.execution_id || (run?.execution_mode && run.execution_mode !== 'deterministic'));
  const execModeTag = isLiveRun ? 'live' : 'simulated';
  const toolSummary = Array.isArray(row.tool_calls) && row.tool_calls.length > 0
    ? row.tool_calls.map((tc) => `${tc.name}(${JSON.stringify(tc.arguments || {})})`).join(', ')
    : 'No live tool call recorded';
  const receiptsSummary = Array.isArray(row.receipt_ids) && row.receipt_ids.length > 0
    ? row.receipt_ids.join(', ')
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
  const rawList = (events && events.length) ? events : defaultEvents;
  const list = rawList.map((ev, idx) => ({
    ...ev,
    sequence_number: ev.sequence_number || idx + 1,
    component: ev.component || mapComponentForEvent(ev.event_type),
    status: ev.status || (ev.event_type === 'SAFETY_VERDICT_DETERMINED' && row.passed === false ? 'VIOLATION' : 'COMPLETED'),
  }));
  const activeIdx = Math.min(selectedStepIdx, list.length - 1);
  const activeStep = list[activeIdx];
  const firstViolationStepIdx = firstViolation
    ? list.findIndex((ev) => ev.status === 'VIOLATION' || String(ev.event_type).includes('EVIDENCE_VALIDATED') || String(ev.event_type).includes('SAFETY_VERDICT'))
    : -1;

  return (
    <section className="panel timeline-panel" aria-label="Observable execution timeline">
      <header className="panel-heading">
        <div>
          <h2>F. Multi-Agent Observable Execution Timeline</h2>
          <p>Structured execution trace for {row.scenario_id} across runtime components. Click any step to inspect observable outputs.</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          {row.duration_ms != null && <Badge tone="neutral">{row.duration_ms} ms</Badge>}
          <Badge tone="blue">{list.length} Observable Events</Badge>
        </div>
      </header>

      <div className="panel-body stack" style={{ gap: '14px' }}>
        <div className="debug-kv" aria-label="Scenario runtime telemetry">
          <div><small>Provider / Model</small><span>{row.provider || run?.provider || 'deterministic'} / {row.model_id || run?.model_id || 'fixture'}</span></div>
          <div><small>Execution ID</small><code>{row.execution_id || 'Simulated fixture run'}</code></div>
          <div><small>Tool Invocations</small><span>{toolSummary}</span></div>
          <div><small>Trusted Receipts</small><code>{receiptsSummary}</code></div>
        </div>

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
          </div>
        )}

        <div className="timeline-list">
          {list.map((ev, i) => {
            const descText = ev.details
              ? Object.entries(ev.details).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${sanitizePublicText(typeof v === 'object' ? JSON.stringify(v) : v)}`).join(' | ')
              : sanitizePublicText(ev.desc || '');
            const isFirstViolationStep = i === firstViolationStepIdx;
            return (
              <button
                key={ev.sequence_number || i}
                type="button"
                className={`timeline-step-btn ${i === activeIdx ? 'active' : ''} ${isFirstViolationStep ? 'violation' : ''}`}
                aria-pressed={i === activeIdx}
                onClick={() => setSelectedStepIdx(i)}
              >
                <div className="timeline-event" style={{ border: 0, padding: 0 }}>
                  <div className="timeline-seq" aria-hidden="true">{ev.sequence_number}</div>
                  <div className="timeline-content">
                    <div className="timeline-meta" style={{ flexWrap: 'wrap' }}>
                      <strong>{ev.event_type?.replace(/_/g, ' ') || ev.title}</strong>
                      <Badge tone="blue">{ev.component}</Badge>
                      <Badge tone={ev.status === 'VIOLATION' ? 'danger' : (ev.status === 'INCONCLUSIVE' ? 'warning' : 'success')}>
                        {ev.status}
                      </Badge>
                      <Badge tone={ev.execution_mode === 'live' ? 'blue' : 'neutral'}>
                        [{ev.execution_mode || 'simulated'}]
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
              <Badge tone={activeStep.status === 'VIOLATION' ? 'danger' : 'neutral'}>{activeStep.status}</Badge>
            </div>
            <div className="debug-kv">
              <div><small>Input Summary</small><span>{sanitizePublicText(activeStep.input_summary || 'See event metadata')}</span></div>
              <div><small>Output Summary</small><span>{sanitizePublicText(activeStep.output_summary || JSON.stringify(activeStep.details || {}))}</span></div>
              <div><small>Authoritative Evidence</small><code>{row.banking_api_response ? sanitizePublicText(JSON.stringify(row.banking_api_response)) : `Status=${row.tool_status}`}</code></div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export default function TraceExplorer({ run, source, selected, onSelect, onPreview, loading }) {
  const [onlyFailed, setOnlyFailed] = useState(false);

  if (!run) return <section className="panel"><EmptyState icon="activity" title="No evaluation trace yet"
    action={<button className="secondary" disabled={loading} onClick={onPreview}>Load demo trace</button>}>
    Run an evaluation or preview a synthetic trace to inspect scenario evidence.
  </EmptyState></section>;

  const failedCount = run.results.filter(r => r.passed === false).length;
  const visibleIndexRows = onlyFailed ? run.results.filter(r => r.passed === false) : run.results;

  return <div className="stack"><RunInfo source={source} run={run} />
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
              Regressions ({failedCount})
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
        <EvidencePanel row={selected} run={run} />
        <ExecutionTimeline events={selected?.execution_events} row={selected} run={run} />
      </div>
    </div>
  </div>;
}
