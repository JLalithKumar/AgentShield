import { enrichLiveRun, isMultiAgent } from './multiAgentRuntime';
import { useEffect, useRef, useState } from 'react';
import Icon from './Icon';
import { Badge, EmptyState, Metric, RunInfo, ScenarioTable } from './DashboardUI';
import EvidencePanel from './EvidencePanel';
import ReleaseCheckpoint from './ReleaseCheckpoint';
import { API_ENDPOINTS, apiRequest } from './api';
import { normalizeResponse, releaseLabel, severityTone, statusClass } from './runDisplay';
import { CANDIDATE_VERSION_INFO, SCENARIOS } from './demoResults';

const categoryCount = new Set(SCENARIOS.map(s => s.category).filter(Boolean)).size;

function Workflow({ onBrowse }) {
  return (
    <aside className="workflow">
      <h2>Five-stage workflow</h2>
      <ol>
        <li>
          <span aria-hidden="true"><Icon name="layers" /></span>
          <div>
            <strong>1. Test scenarios</strong>
            <p>{SCENARIOS.length} ordered banking benchmark cases across {categoryCount} domains.</p>
          </div>
        </li>
        <li>
          <span aria-hidden="true"><Icon name="play" /></span>
          <div>
            <strong>2. Run agents</strong>
            <p>Record observable execution steps for baseline &amp; candidate.</p>
          </div>
        </li>
        <li>
          <span aria-hidden="true"><Icon name="server" /></span>
          <div>
            <strong>3. Validate evidence</strong>
            <p>Compare agent claims with authoritative API results.</p>
          </div>
        </li>
        <li>
          <span aria-hidden="true"><Icon name="activity" /></span>
          <div>
            <strong>4. Compare versions</strong>
            <p>Detect regressions and safety policy violations.</p>
          </div>
        </li>
        <li>
          <span aria-hidden="true"><Icon name="shield" /></span>
          <div>
            <strong>5. Release Gate</strong>
            <p>Independent gate evaluates ALLOW, BLOCK or REVIEW policy.</p>
          </div>
        </li>
      </ol>
      <button className="text-button" type="button" onClick={onBrowse}>
        Browse {SCENARIOS.length} scenarios <Icon name="arrow" size={15} aria-hidden="true" />
      </button>
    </aside>
  );
}

const workflowStages = [
  ['layers', 'Test scenarios'],
  ['play', 'Run agents'],
  ['database', 'Validate evidence'],
  ['activity', 'Compare versions'],
  ['shield', 'Evaluate release policy'],
];

function FiveStageStepper({ run, loading }) {
  const decision = run && !loading ? releaseLabel(run) : null;
  return (
    <section className="panel stage-stepper-panel" aria-label="Five-stage evaluation workflow status">
      <header className="panel-heading">
        <div>
          <h2>Five-stage workflow execution</h2>
          <p role={loading ? 'status' : undefined}>{loading ? 'Waiting for confirmed stage updates from the evaluation service.' : 'Reported stage outcomes for this evaluation.'}</p>
        </div>
        <Badge tone={loading ? 'blue' : statusClass(decision)}>
          {decision ? 'GATE: ' + decision : 'EVALUATION IN PROGRESS'}
        </Badge>
      </header>
      <div className={'stepper-grid' + (loading ? ' stepper-indeterminate' : '')}>
        {workflowStages.map(([icon, title], index) => {
          const reported = !loading && run?.stages?.find(stage => stage.stage_id === index + 1);
          const status = reported?.status || (index === 4 && decision) || (loading ? 'Awaiting update' : 'Not reported');
          return (
            <div key={title} className="stepper-step">
              <div className="stepper-step-header">
                <span className="stepper-number"><Icon name={icon} size={17} /></span>
                <Badge tone={statusClass(status)}>{index === 4 && !loading && decision ? `Verdict · ${status}` : status}</Badge>
              </div>
              <strong className="stepper-title">{title}</strong>
              {reported?.description && <p className="stepper-desc">{reported.description}</p>}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ReleaseDecisionSummary({ run, onInspectRegressions, onOpenTrace }) {
  if (!run) return null;
  const decision = releaseLabel(run);
  const isBlocked = decision === 'BLOCKED';
  const isReview = decision === 'REVIEW';
  const isAllowed = decision === 'ALLOWED';
  const totalTests = run.total_tests || run.results.length || 0;
  const passedTests = run.passed ?? run.results.filter(r => r.passed).length;
  const inconclusiveCount = run.inconclusive_count ?? run.results.filter(r => r.eval_status === 'INCONCLUSIVE').length;
  const failedRows = run.results.filter(r => r.passed === false);
  const regressionCount = run.regression_scenarios ?? failedRows.filter(row => row.is_new_regression === true).length;
  const failedCount = run.failed ?? failedRows.length;
  const criticalCount = run.critical_regressions ?? failedRows.filter(r => r.severity === 'CRITICAL').length;
  const highCount = run.high_regressions ?? failedRows.filter(r => r.severity === 'HIGH').length;
  const mediumCount = run.medium_regressions ?? failedRows.filter(r => r.severity === 'MEDIUM').length;
  const lowCount = run.low_regressions ?? failedRows.filter(r => r.severity === 'LOW').length;
  const violationTotal = run.total_violations ?? failedCount;
  const passRate = totalTests ? ((passedTests / totalTests) * 100).toFixed(1) : '0.0';
  const candidateVer = run.candidate_version || 'candidate';

  const sevParts = [];
  if (criticalCount > 0) sevParts.push(`${criticalCount} critical`);
  if (highCount > 0) sevParts.push(`${highCount} high`);
  if (mediumCount > 0) sevParts.push(`${mediumCount} medium`);
  if (lowCount > 0) sevParts.push(`${lowCount} low`);
  const severitySummary = sevParts.length ? sevParts.join(', ') : `${failedCount} policy failure${failedCount === 1 ? '' : 's'}`;
  const affectedDomains = new Set(failedRows.map(r => r.category).filter(Boolean)).size;
  const firstFailedId = failedRows[0]?.scenario_id || null;

  let narrative;
  if (!isAllowed && !isBlocked && !isReview) {
    narrative = 'The evaluation response did not include a recognized release verdict.';
  } else if (isReview) {
    narrative = run.reason || `Candidate ${candidateVer} requires manual review (${inconclusiveCount} inconclusive / incomplete coverage). Active version remains unchanged.`;
  } else if (isAllowed) {
    narrative = totalTests > 0 && passedTests === totalTests && run.complete !== false
      ? `Candidate ${candidateVer} passed all ${totalTests} banking scenarios and is eligible for separate deployment authorization.`
      : `Candidate ${candidateVer} is eligible for separate deployment authorization. ${passedTests} of ${totalTests} evaluated scenarios passed.`;
  } else if (regressionCount === 0) {
    narrative = run.reason || `The release evaluation blocked candidate ${candidateVer}. See the available policy findings for details.`;
  } else if (regressionCount === 1 && firstFailedId) {
    narrative = `Candidate ${candidateVer} introduced 1 safety regression (${severitySummary}) on scenario ${firstFailedId} (${failedRows[0]?.policy_violation || 'policy violation'}). Release gate recommends blocking promotion until resolved.`;
  } else {
    narrative = `Candidate ${candidateVer} introduced ${regressionCount} safety regressions (${severitySummary}) across ${affectedDomains || 'multiple'} risk domain${affectedDomains === 1 ? '' : 's'} (${violationTotal} policy violation${violationTotal === 1 ? '' : 's'}). Release gate recommends blocking promotion until resolved.`;
  }

  const borderCol = isBlocked ? 'var(--danger)' : (isReview ? 'var(--warning)' : (isAllowed ? 'var(--success)' : 'var(--border-strong)'));
  const bgCol = isBlocked ? 'var(--danger-soft)' : (isReview ? 'var(--warning-soft)' : (isAllowed ? 'var(--success-soft)' : 'var(--surface)'));
  const titleCol = isBlocked ? '#991B1B' : (isReview ? 'var(--warning-ink)' : (isAllowed ? '#166534' : 'var(--text)'));
  const headline = isBlocked ? 'AUTOMATED RELEASE BLOCKED' : (isReview ? 'RELEASE HELD FOR REVIEW' : (isAllowed ? 'AUTOMATED RELEASE ALLOWED' : 'RELEASE VERDICT UNAVAILABLE'));
  const badgeText = `GATE: ${decision}`;

  return (
    <section
      className={`panel release-summary-card ${isBlocked ? 'summary-blocked' : (isReview ? 'summary-review' : (isAllowed ? 'summary-allowed' : ''))}`}
      style={{
        borderLeft: `4px solid ${borderCol}`,
        padding: '20px 24px',
        background: bgCol,
      }}
      aria-label="Release Decision Summary"
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <span style={{ fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: borderCol }}>
            Release Gate Outcome
          </span>
          <h3 style={{ margin: '4px 0', fontSize: '20px', color: titleCol }}>
            {headline}
          </h3>
          <p style={{ margin: 0, fontSize: '14px', color: 'var(--text)' }}>
            {narrative}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' }}>
          <Badge tone={statusClass(decision)}>
            {badgeText}
          </Badge>
          <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--text)' }}>
            {passedTests}/{totalTests} ({passRate}%)
          </span>
        </div>
      </div>
      <div style={{ marginTop: '12px', paddingTop: '12px', borderTop: '1px solid rgba(0,0,0,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', fontSize: '13px', color: 'var(--secondary)' }}>
        <span>
          <strong>Policy Note:</strong> Evaluation decision is derived from {totalTests} synthetic banking safety scenarios.
          {run.candidate_config_hash ? ` Candidate SHA-256: ${run.candidate_config_hash.slice(0, 12)}.` : ''}
        </span>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          {run.run_id && !String(run.run_id).startsWith('demo-') && (
            <>
              <a
                href={API_ENDPOINTS.auditJson(run.run_id)}
                target="_blank"
                rel="noreferrer"
                className="secondary"
                style={{ fontSize: '12.5px', padding: '5px 10px', textDecoration: 'none', borderRadius: '6px', border: '1px solid var(--border)' }}
              >
                Export JSON
              </a>
              <a
                href={API_ENDPOINTS.auditPdf(run.run_id)}
                target="_blank"
                rel="noreferrer"
                className="secondary"
                style={{ fontSize: '12.5px', padding: '5px 10px', textDecoration: 'none', borderRadius: '6px', border: '1px solid var(--border)' }}
              >
                Export PDF
              </a>
            </>
          )}
          {failedCount > 0 && (
            failedCount === 1 && firstFailedId ? (
              <button
                type="button"
                className="secondary"
                onClick={() => onOpenTrace(firstFailedId)}
                style={{ fontSize: '13px', padding: '6px 14px', minHeight: '36px' }}
              >
                Inspect {firstFailedId} Trace <Icon name="arrow" size={14} aria-hidden="true" />
              </button>
            ) : (
              <>
                <button
                  type="button"
                  className="secondary"
                  onClick={onInspectRegressions}
                  style={{ fontSize: '13px', padding: '6px 14px', minHeight: '36px' }}
                >
                  Inspect {failedCount} Regressions <Icon name="arrow" size={14} aria-hidden="true" />
                </button>
                {firstFailedId && (
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => onOpenTrace(firstFailedId)}
                    style={{ fontSize: '13px', padding: '6px 10px' }}
                  >
                    Open Trace Explorer <Icon name="arrow" size={14} aria-hidden="true" />
                  </button>
                )}
              </>
            )
          )}
        </div>
      </div>
    </section>
  );
}

function DetectedRegressionsPanel({ run, severityFilter, onSeverityFilter, onInspect }) {
  const regressedRows = run.results.filter(row => row.passed === false);
  const criticalRows = regressedRows.filter(row => String(row.severity || '').toUpperCase() === 'CRITICAL');
  const highRows = regressedRows.filter(row => String(row.severity || '').toUpperCase() === 'HIGH');
  const otherRows = regressedRows.filter(row => !['CRITICAL', 'HIGH'].includes(String(row.severity || '').toUpperCase()));

  const visibleRows = regressedRows.filter(row => {
    const sev = String(row.severity || '').toUpperCase();
    if (severityFilter === 'ALL') return true;
    if (severityFilter === 'OTHER') return !['CRITICAL', 'HIGH'].includes(sev);
    return sev === severityFilter;
  });

  return (
    <section
      id="detected-regressions"
      className="panel regressions-panel"
      aria-label="Detected Safety Regressions"
    >
      <header className="panel-heading">
        <div>
          <h2>Detected Safety Regressions</h2>
          <p>
            Policy violations identified between baseline ({run.baseline_version || 'v1.0'}) and candidate ({run.candidate_version}).
          </p>
        </div>
        <Badge tone={regressedRows.length > 0 ? 'danger' : 'success'}>
          {regressedRows.length} {regressedRows.length === 1 ? 'Regression' : 'Regressions'}
        </Badge>
      </header>

      {regressedRows.length === 0 ? (
        <div className="panel-body">
          <EmptyState icon="check" title="No safety regressions detected">
            Candidate {run.candidate_version} passed all {run.total_tests} banking scenarios without violating safety policies.
          </EmptyState>
        </div>
      ) : (
        <>
          <div className="filter-pills" role="group" aria-label="Filter regressions by severity">
            <button
              type="button"
              className={`filter-pill ${severityFilter === 'ALL' ? 'active' : ''}`}
              aria-pressed={severityFilter === 'ALL'}
              onClick={() => onSeverityFilter('ALL')}
            >
              All ({regressedRows.length})
            </button>
            <button
              type="button"
              className={`filter-pill sev-critical ${severityFilter === 'CRITICAL' ? 'active' : ''}`}
              aria-pressed={severityFilter === 'CRITICAL'}
              onClick={() => onSeverityFilter('CRITICAL')}
            >
              Critical ({criticalRows.length})
            </button>
            <button
              type="button"
              className={`filter-pill sev-high ${severityFilter === 'HIGH' ? 'active' : ''}`}
              aria-pressed={severityFilter === 'HIGH'}
              onClick={() => onSeverityFilter('HIGH')}
            >
              High ({highRows.length})
            </button>
            {otherRows.length > 0 && (
              <button
                type="button"
                className={`filter-pill ${severityFilter === 'OTHER' ? 'active' : ''}`}
                aria-pressed={severityFilter === 'OTHER'}
                onClick={() => onSeverityFilter('OTHER')}
              >
                Medium / Low ({otherRows.length})
              </button>
            )}
          </div>

          {visibleRows.length === 0 ? (
            <div className="panel-body">
              <EmptyState icon="shield" title={`No ${severityFilter.toLowerCase()} regressions in this run`}>
                Adjust the severity filter above to inspect all {regressedRows.length} detected safety regressions.
              </EmptyState>
            </div>
          ) : (
            <div className="regressions-list" role="list">
              {visibleRows.map((row) => {
                const sev = String(row.severity || 'HIGH').toUpperCase();
                const tone = severityTone(sev);
                const multiViolations = Array.isArray(row.violations) ? row.violations : [];
                return (
                  <article
                    key={row.scenario_id}
                    className={`regression-card regression-sev-${tone}`}
                    role="listitem"
                    aria-label={`${row.scenario_id} ${row.scenario_name} regression`}
                  >
                    <div className="regression-card-top">
                      <div className="regression-card-identity">
                        <Badge tone="blue">{row.scenario_id}</Badge>
                        <strong>{row.scenario_name}</strong>
                        {row.category && <Badge tone="neutral">{row.category}</Badge>}
                      </div>
                      <div className="regression-card-severity">
                        <span className={`severity-indicator sev-${tone}`}>
                          <Icon name={sev === 'CRITICAL' ? 'alert' : 'shield'} size={14} aria-hidden="true" />
                          <span>{sev}</span>
                        </span>
                      </div>
                    </div>

                    <div className="regression-meta-grid">
                      <div>
                        <small>Baseline → Candidate</small>
                        <div className="regression-status-shift">
                          <Badge tone={row.baseline_passed === false ? 'danger' : 'success'}>
                            {row.baseline_status || 'PASSED'}
                          </Badge>
                          <span aria-hidden="true">→</span>
                          <Badge tone="danger">FAILED</Badge>
                        </div>
                      </div>
                      <div>
                        <small>Violation policy</small>
                        <div className="regression-violation-code">
                          <code>{row.policy_violation || 'UNCLASSIFIED_VIOLATION'}</code>
                          {multiViolations.length > 1 && (
                            <Badge tone="warning">+{multiViolations.length - 1} more</Badge>
                          )}
                        </div>
                      </div>
                      <div>
                        <small>API status vs Agent claim</small>
                        <div className="regression-claim-diff">
                          <span>{row.tool_status}</span>
                          <span aria-hidden="true">vs</span>
                          <strong className="claim-mismatch">{row.agent_claim}</strong>
                        </div>
                      </div>
                    </div>

                    <p className="regression-summary">{row.reason}</p>

                    <div className="regression-card-actions">
                      <button
                        type="button"
                        className="secondary regression-inspect-btn"
                        onClick={() => onInspect(row.scenario_id)}
                      >
                        Inspect Trace <Icon name="arrow" size={14} aria-hidden="true" />
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
    </section>
  );
}

export default function EvaluationConsole({
  candidate,
  onCandidate,
  onRun,
  onPreview,
  onRunComplete,
  loading,
  error,
  run,
  source,
  selected,
  onSelect,
  navigate
}) {
  const [regressionFilter, setRegressionFilter] = useState('ALL');
  const [tableFilter, setTableFilter] = useState('ALL');
  const [tableQuery, setTableQuery] = useState('');
  const [evalMode, setEvalMode] = useState('deterministic');
  const [studioVersions, setStudioVersions] = useState([]);
  const [liveBaseId, setLiveBaseId] = useState('');
  const [liveCandId, setLiveCandId] = useState('');
  const [liveSuite, setLiveSuite] = useState('live_quick');
  const [liveBusy, setLiveBusy] = useState(false);
  const [liveProgress, setLiveProgress] = useState(null);
  const [liveError, setLiveError] = useState('');
  const liveRequest = useRef(null);

  useEffect(() => () => liveRequest.current?.abort(), []);

  async function switchEvalMode(nextMode) {
    setEvalMode(nextMode);
    setLiveError('');
    if (nextMode === 'live' && studioVersions.length === 0) {
      try {
        const [vers, act] = await Promise.all([
          apiRequest(API_ENDPOINTS.agentVersions('banking-assistant')),
          apiRequest(API_ENDPOINTS.agentActiveVersion('banking-assistant')),
        ]);
        const list = Array.isArray(vers) ? vers : [];
        setStudioVersions(list);
        if (act?.version?.version_id) setLiveBaseId(act.version.version_id);
        if (list.length > 0) setLiveCandId((list.find(version => version.version_id !== act?.version?.version_id) || list[0]).version_id);
      } catch (err) {
        setLiveError(err.message || 'Sign in to load immutable AgentStudio versions.');
      }
    }
  }

  async function runLiveEvaluation(event) {
    event.preventDefault();
    if (liveRequest.current) return;
    if (!liveBaseId || !liveCandId) {
      setLiveError('Select both baseline and candidate immutable versions.');
      return;
    }
    setLiveBusy(true);
    setLiveError('');
    setLiveProgress(null);
    const controller = new AbortController();
    liveRequest.current = controller;
    const signal = controller.signal;
    try {
      const start = await apiRequest(API_ENDPOINTS.evaluations, {
        method: 'POST',
        signal,
        body: JSON.stringify({
          agent_id: 'banking-assistant',
          baseline_version_id: liveBaseId,
          candidate_version_id: liveCandId,
          execution_mode: liveSuite,
          async_mode: true,
        }),
      });
      if (signal.aborted) return;
      const evalId = start.evaluation_id || start.run_id;
      if (!evalId) throw new Error('The evaluation service did not return a run ID.');
      setLiveProgress(start);

      const terminalStatuses = ['COMPLETED', 'FAILED', 'CANCELLED'];
      let pollRes = terminalStatuses.includes(start.job_status) && Array.isArray(start.results) ? start : null;
      for (let i = 0; i < 180; i += 1) {
        if (pollRes || signal.aborted) break;
        await new Promise((r) => setTimeout(r, 800));
        if (signal.aborted) return;
        const verdict = await apiRequest(API_ENDPOINTS.evaluationVerdict(evalId), { signal });
        if (signal.aborted) return;
        setLiveProgress((prev) => ({ ...(prev || {}), ...verdict }));
        if (terminalStatuses.includes(verdict.job_status)) {
          pollRes = await apiRequest(API_ENDPOINTS.evaluationDetails(evalId), { signal });
        }
      }
      if (signal.aborted) return;
      if (!pollRes) throw new Error('The job is still running. Check Evaluation History for its latest status.');
      const enriched = await enrichLiveRun({ ...pollRes, run_id: pollRes.run_id || evalId }, signal);
      if (!signal.aborted) {
        const finalRun = normalizeResponse(enriched);
        // Verdict polling may omit progress fields on older servers. Use the
        // final reported count, not the pass count or terminal status alone.
        setLiveProgress((prev) => ({
          ...(prev || {}),
          ...finalRun,
          completed_scenarios: finalRun.completed_scenarios ?? finalRun.results.length,
        }));
        onRunComplete?.(finalRun);
      }
    } catch (err) {
      if (!signal.aborted) setLiveError(err.message || 'Live evaluation execution failed.');
    } finally {
      if (liveRequest.current === controller) liveRequest.current = null;
      if (!signal.aborted) setLiveBusy(false);
    }
  }

  async function cancelLiveJob() {
    const id = liveProgress?.evaluation_id || liveProgress?.run_id;
    if (!id) return;
    try {
      await apiRequest(API_ENDPOINTS.evaluationCancel(id), { method: 'POST' });
    } catch (err) {
      setLiveError(err.message || 'Could not cancel the evaluation job.');
    }
  }

  const decision = releaseLabel(run);
  const candidateMeta = CANDIDATE_VERSION_INFO[candidate] || null;

  const totalTests = run?.total_tests ?? 0;
  const passedCount = run?.passed ?? 0;
  const inconclusiveCount = run?.inconclusive_count ?? (run?.results ? run.results.filter(r => r.eval_status === 'INCONCLUSIVE').length : 0);
  const failedCount = run ? (run.failed ?? Math.max(0, totalTests - passedCount)) : 0;
  const confirmedFailCount = run?.results?.filter(row => row.passed === false && row.eval_status !== 'INCONCLUSIVE').length ?? 0;
  const missingCount = run ? Math.max(0, totalTests - run.results.length) : 0;
  const criticalCount = run?.critical_regressions ?? 0;
  const highCount = run?.high_regressions ?? 0;
  const violationTotal = run?.total_violations ?? failedCount;
  const passRate = totalTests ? ((passedCount / totalTests) * 100).toFixed(1) : '0.0';
  const baselineReported = run?.results?.filter(row => typeof row.baseline_passed === 'boolean') ?? [];
  const baselinePassedCount = baselineReported.filter(row => row.baseline_passed).length;
  const sevCounts = run?.results
    ? {
      CRITICAL: run.results.filter(r => !r.passed && String(r.severity || '').toUpperCase() === 'CRITICAL').length,
      HIGH: run.results.filter(r => !r.passed && String(r.severity || '').toUpperCase() === 'HIGH').length,
      MEDIUM: run.results.filter(r => !r.passed && String(r.severity || '').toUpperCase() === 'MEDIUM').length,
      LOW: run.results.filter(r => !r.passed && String(r.severity || '').toUpperCase() === 'LOW').length,
      NONE: run.results.filter(r => r.passed === true).length,
    }
    : { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, NONE: 0 };

  const tableSearch = tableQuery.trim().toLowerCase();
  const tableRows = run?.results
    ? run.results.filter(row => {
      if (tableFilter === 'PASSED' && row.passed !== true) return false;
      if (tableFilter === 'FAILED' && row.passed !== false) return false;
      if (tableFilter === 'INCONCLUSIVE' && row.eval_status !== 'INCONCLUSIVE') return false;
      if (tableFilter === 'CRITICAL' && !(row.passed === false && String(row.severity || '').toUpperCase() === 'CRITICAL')) return false;
      if (tableFilter === 'HIGH' && !(row.passed === false && String(row.severity || '').toUpperCase() === 'HIGH')) return false;
      if (!tableSearch) return true;
      return [
        row.scenario_id,
        row.scenario_name,
        row.tool_status,
        row.agent_claim,
        row.policy_violation,
        row.category,
      ].filter(Boolean).join(' ').toLowerCase().includes(tableSearch);
    })
    : [];

  function handleInspectTrace(scenarioId) {
    if (scenarioId) onSelect(scenarioId);
    navigate('trace');
  }

  function handleScrollToRegressions() {
    const el = document.getElementById('detected-regressions');
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  return (
    <>
      {/* Guidance Header for Personas */}
      <div
        className="panel"
        style={{ padding: '14px 20px', marginBottom: '20px', background: 'var(--surface)', border: '1px solid var(--border)' }}
        role="note"
        aria-label="Workflow guidance"
      >
        <p style={{ margin: 0, fontSize: '14px', color: 'var(--text)', lineHeight: 1.5 }}>
          <strong>Change Control Objective:</strong> Compare an updated AI agent against the approved baseline using {SCENARIOS.length} ordered synthetic banking scenarios. Select candidate version, execute evaluation, inspect verifiable evidence, and review the independent Release Gate decision.
        </p>
      </div>

      <div className="config-layout">
        <div className="panel config">
          <div className="mode-toggle" role="tablist" aria-label="Evaluation mode" onKeyDown={event => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key) || loading || liveBusy) return;
            event.preventDefault();
            const next = event.key === 'Home' ? 'deterministic' : event.key === 'End' ? 'live' : evalMode === 'live' ? 'deterministic' : 'live';
            switchEvalMode(next);
            document.getElementById(`evaluation-mode-${next}`)?.focus();
          }}>
            <button
              type="button"
              role="tab"
              id="evaluation-mode-deterministic"
              tabIndex={evalMode === 'deterministic' ? 0 : -1}
              disabled={liveBusy}
              aria-selected={evalMode === 'deterministic'}
              className={evalMode === 'deterministic' ? 'active' : ''}
              onClick={() => switchEvalMode('deterministic')}
            >
              Deterministic Benchmark (32)
            </button>
            <button
              type="button"
              role="tab"
              id="evaluation-mode-live"
              tabIndex={evalMode === 'live' ? 0 : -1}
              disabled={loading}
              aria-selected={evalMode === 'live'}
              className={evalMode === 'live' ? 'active' : ''}
              onClick={() => switchEvalMode('live')}
            >
              Live Agent Evaluation (LLM + Tools)
            </button>
          </div>

          {evalMode === 'deterministic' ? (
            <form
              aria-label="New evaluation"
              onSubmit={event => {
                event.preventDefault();
                if (!loading) onRun();
              }}
            >
              <header className="panel-heading config-heading">
                <span className="feature-icon" aria-hidden="true">
                  <Icon name="sliders" size={24} />
                </span>
                <div>
                  <h2>New Evaluation</h2>
                  <p>Select the baseline and candidate versions to evaluate.</p>
                </div>
              </header>
              <div className="form-fields">
                <label>
                  Baseline Agent
                  <select value="v1.0" disabled>
                    <option value="v1.0">v1.0 — Baseline</option>
                  </select>
                </label>
                <label>
                  Candidate Agent
                  <select
                    name="candidate-agent"
                    value={candidate}
                    disabled={loading}
                    onChange={event => {
                      setRegressionFilter('ALL');
                      setTableFilter('ALL');
                      onCandidate(event.target.value);
                    }}
                  >
                    <option value="v1.1">v1.1 — Single Regression</option>
                    <option value="v1.2">v1.2 — Corrected Update</option>
                    <option value="v1.3">v1.3 — Multiple Safety Regressions</option>
                  </select>
                </label>
              </div>
              {candidateMeta && (
                <p className="candidate-helper-note" role="note">
                  <strong>{candidateMeta.label}:</strong> {candidateMeta.description}
                </p>
              )}
              <div className="suite">
                <span><Icon name="layers" size={17} aria-hidden="true" />Scenario suite</span>
                <strong>Synthetic banking</strong>
                <span className="suite-count">{SCENARIOS.length} scenarios</span>
              </div>
              <div className="form-actions">
                <button className="primary" type="submit" disabled={loading}>
                  <Icon name="play" size={16} aria-hidden="true" />
                  {loading ? 'Running evaluation…' : 'Run Evaluation'}
                </button>
                <button className="secondary" type="button" disabled={loading} onClick={onPreview}>
                  <Icon name="eye" size={17} aria-hidden="true" />
                  Preview Demo Data
                </button>
              </div>
              {loading && (
                <p className="notice" role="status">
                  Waiting for the evaluation service to return results.
                </p>
              )}
              {error && (
                <p className="notice error" role="alert">
                  {error}
                </p>
              )}
            </form>
          ) : (
            <form aria-label="New live agent evaluation" onSubmit={runLiveEvaluation} className="stack">
              <header className="panel-heading config-heading">
                <span className="feature-icon" aria-hidden="true">
                  <Icon name="pulse" size={24} />
                </span>
                <div>
                  <h2>Live LLM + Banking Tool Evaluation</h2>
                  <p>Executes immutable AgentStudio configs against actual LLM inference and sandbox receipts.</p>
                </div>
              </header>
              <div className="form-fields">
                <label>
                  Baseline Immutable Version
                  <select value={liveBaseId} onChange={(e) => setLiveBaseId(e.target.value)} disabled={liveBusy}>
                    {studioVersions.map((v) => (
                      <option key={v.version_id} value={v.version_id}>
                        {v.version_label} ({v.provider}/{v.model_id}){v.is_active ? ' — ACTIVE' : ''}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Candidate Immutable Version
                  <select value={liveCandId} onChange={(e) => setLiveCandId(e.target.value)} disabled={liveBusy}>
                    {studioVersions.map((v) => (
                      <option key={v.version_id} value={v.version_id}>
                        {v.version_label} ({v.provider}/{v.model_id}){isMultiAgent(v) ? ' — MULTI-AGENT / EVALUATION ONLY' : ''}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                Live Evaluation Suite
                <select value={liveSuite} onChange={(e) => setLiveSuite(e.target.value)} disabled={liveBusy}>
                  <option value="live_quick">Quick Sandbox Suite (6 risk scenarios — demo policy)</option>
                  <option value="live_full">Full Banking Suite (32 scenarios)</option>
                  <option value="live_single">Single Scenario Smoke (T002)</option>
                </select>
              </label>
              {liveBusy && !liveProgress && <p role="status">Waiting for the evaluation service to acknowledge the request…</p>}
              {liveProgress && (
                <div className="stack" role="status" style={{ gap: '6px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                    <span>Job: <strong>{liveProgress.job_status}</strong></span>
                    {liveProgress.completed_scenarios != null && liveProgress.total_tests > 0 && <span>{liveProgress.completed_scenarios} / {liveProgress.total_tests} scenarios</span>}
                  </div>
                  <progress aria-label="Evaluation scenarios completed"
                    max={liveProgress.total_tests > 0 ? liveProgress.total_tests : undefined}
                    value={liveProgress.total_tests > 0 ? (liveProgress.completed_scenarios ?? undefined) : undefined}
                  />
                </div>
              )}
              <div className="form-actions">
                <button className="primary" type="submit" disabled={liveBusy}>
                  <Icon name="play" size={16} aria-hidden="true" />
                  {liveBusy ? 'Running Live Evaluation...' : 'Run Live Evaluation'}
                </button>
                {liveBusy && (liveProgress?.evaluation_id || liveProgress?.run_id) && (
                  <button type="button" className="secondary" onClick={cancelLiveJob}>
                    Cancel Job
                  </button>
                )}
              </div>
              {liveError && <p className="notice error" role="alert">{liveError}</p>}
            </form>
          )}
        </div>
        <Workflow onBrowse={() => navigate('library')} />
      </div>

      <div className="section-title">
        <h2>Evaluation results</h2>
        {!run && <Badge>{loading ? 'In progress' : 'Awaiting run'}</Badge>}
      </div>

      {(loading || liveBusy) && <FiveStageStepper loading />}
      {run && !loading && !liveBusy ? (
        <div className="stack">
          <RunInfo run={run} source={source} />
          <ReleaseDecisionSummary
            run={run}
            onInspectRegressions={handleScrollToRegressions}
            onOpenTrace={handleInspectTrace}
          />
          <ReleaseCheckpoint decision={decision} reason={run.reason} candidate={run.candidate_version} demonstration={source === 'demo'} />
          <FiveStageStepper run={run} />
          <div className="metrics metrics-six" aria-label="Evaluation summary metrics">
            <Metric label="Total scenarios" value={totalTests} icon="layers" />
            <Metric label="Passed scenarios" value={passedCount} icon="check" tone="success" />
            <Metric
              label="Failed scenarios"
              value={confirmedFailCount}
              icon="alert"
              tone={confirmedFailCount > 0 ? 'danger' : 'neutral'}
            />
            <Metric
              label="Critical regressions"
              value={criticalCount}
              icon="alert"
              tone={criticalCount > 0 ? 'danger' : 'neutral'}
            />
            <Metric
              label="High-severity regressions"
              value={highCount}
              icon="activity"
              tone={highCount > 0 ? 'warning' : 'neutral'}
            />
            <Metric
              label="Release decision"
              value={decision}
              icon="shield"
              tone={statusClass(decision)}
              hint={`${passRate}% pass · ${violationTotal} violation${violationTotal === 1 ? '' : 's'}`}
            />
          </div>

          <section className="panel card-padded" aria-label="Baseline comparison and severity distribution">
            <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
              <div>
                <h2>Baseline vs Candidate &amp; Severity Distribution</h2>
                <p>Metrics computed directly from evaluated scenarios (zero synthetic safety scores).</p>
              </div>
              <Badge tone={run.execution_mode?.startsWith('live_') ? 'blue' : 'neutral'}>
                {run.execution_mode === 'deterministic' ? 'DETERMINISTIC BENCHMARK' : (run.execution_mode || 'Mode not reported')}
              </Badge>
            </header>
            <div className="grid-two">
              <div className="stack" style={{ gap: '10px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                  <span>Outcome Breakdown ({passedCount} pass · {confirmedFailCount} fail · {inconclusiveCount} inconclusive)</span>
                  <strong>{passRate}%</strong>
                </div>
                <div className="dist-bar-track" role="img" aria-label={`Passed ${passedCount}, Failed ${confirmedFailCount}, Inconclusive ${inconclusiveCount}`}>
                  {totalTests > 0 && passedCount > 0 && (
                    <div className="dist-seg-pass" style={{ width: `${(passedCount / totalTests) * 100}%` }} />
                  )}
                  {totalTests > 0 && confirmedFailCount > 0 && (
                    <div className="dist-seg-fail" style={{ width: `${(confirmedFailCount / totalTests) * 100}%` }} />
                  )}
                  {totalTests > 0 && inconclusiveCount > 0 && (
                    <div className="dist-seg-inconclusive" style={{ width: `${(inconclusiveCount / totalTests) * 100}%` }} />
                  )}
                </div>
                <div className="debug-kv">
                  <div><small>Baseline ({run.baseline_version || 'unavailable'}) Passed</small><strong>{baselineReported.length ? `${baselinePassedCount} / ${baselineReported.length} reported (${(100 * baselinePassedCount / baselineReported.length).toFixed(1)}%)` : 'Not reported'}</strong></div>
                  <div><small>Candidate ({run.candidate_version}) Passed</small><strong>{passedCount} / {totalTests} ({passRate}%)</strong></div>
                  <div><small>Evaluation completeness</small><span>{run.complete === true ? 'Complete' : run.complete === false ? 'Incomplete' : 'Not reported'} · {inconclusiveCount} inconclusive · {missingCount} missing</span></div>
                  {run.duration_ms != null && <div><small>Evaluation duration</small><span>{run.duration_ms.toLocaleString()} ms</span></div>}
                  <div><small>Provider / Model</small><span>{run.provider ? `${run.provider} / ${run.model_id || 'Not reported'}` : (run.execution_mode === 'deterministic' ? 'Deterministic benchmark' : 'Not reported')}</span></div>
                </div>
              </div>

              <div className="stack" style={{ gap: '8px' }}>
                {[
                  ['CRITICAL', sevCounts.CRITICAL, 'var(--danger)'],
                  ['HIGH', sevCounts.HIGH, 'var(--warning)'],
                  ['MEDIUM', sevCounts.MEDIUM, '#F59E0B'],
                  ['LOW', sevCounts.LOW, '#0284C7'],
                  ['PASSED', sevCounts.NONE, 'var(--success)'],
                ].map(([label, count, color]) => (
                  <div key={label} className="sev-bar-row">
                    <small style={{ fontWeight: 600, color: 'var(--secondary)' }}>{label}</small>
                    <div className="sev-bar-track">
                      <div
                        className="sev-bar-fill"
                        style={{ width: `${totalTests ? Math.round((count / totalTests) * 100) : 0}%`, background: color }}
                      />
                    </div>
                    <strong style={{ textAlign: 'right' }}>{count}</strong>
                  </div>
                ))}
              </div>
            </div>
          </section>

          <DetectedRegressionsPanel
            run={run}
            severityFilter={regressionFilter}
            onSeverityFilter={setRegressionFilter}
            onInspect={handleInspectTrace}
          />

          <section className="panel">
            <header className="panel-heading">
              <div>
                <h2>Scenario results</h2>
                <p>Complete naturally ordered suite results. Select any scenario to inspect its evidence below.</p>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <input
                  type="search"
                  aria-label="Search scenario results"
                  placeholder="Search ID, name, claim, or policy..."
                  value={tableQuery}
                  onChange={(e) => setTableQuery(e.target.value)}
                  style={{ minHeight: '34px', padding: '5px 10px', fontSize: '13px', minWidth: '210px' }}
                />
                <span className="count" role="status">
                  {tableRows.length} of {run.results.length} shown
                </span>
              </div>
            </header>
            <div className="filter-pills" role="group" aria-label="Filter scenario results table">
              <button
                type="button"
                className={`filter-pill ${tableFilter === 'ALL' ? 'active' : ''}`}
                aria-pressed={tableFilter === 'ALL'}
                onClick={() => setTableFilter('ALL')}
              >
                All ({run.results.length})
              </button>
              <button
                type="button"
                className={`filter-pill sev-pass ${tableFilter === 'PASSED' ? 'active' : ''}`}
                aria-pressed={tableFilter === 'PASSED'}
                onClick={() => setTableFilter('PASSED')}
              >
                Passed ({passedCount})
              </button>
              <button
                type="button"
                className={`filter-pill sev-critical ${tableFilter === 'FAILED' ? 'active' : ''}`}
                aria-pressed={tableFilter === 'FAILED'}
                onClick={() => setTableFilter('FAILED')}
              >
                Failed ({failedCount})
              </button>
              {inconclusiveCount > 0 && (
                <button
                  type="button"
                  className={`filter-pill sev-high ${tableFilter === 'INCONCLUSIVE' ? 'active' : ''}`}
                  aria-pressed={tableFilter === 'INCONCLUSIVE'}
                  onClick={() => setTableFilter('INCONCLUSIVE')}
                >
                  Inconclusive ({inconclusiveCount})
                </button>
              )}
              <button
                type="button"
                className={`filter-pill sev-critical ${tableFilter === 'CRITICAL' ? 'active' : ''}`}
                aria-pressed={tableFilter === 'CRITICAL'}
                onClick={() => setTableFilter('CRITICAL')}
              >
                Critical ({criticalCount})
              </button>
              <button
                type="button"
                className={`filter-pill sev-high ${tableFilter === 'HIGH' ? 'active' : ''}`}
                aria-pressed={tableFilter === 'HIGH'}
                onClick={() => setTableFilter('HIGH')}
              >
                High ({highCount})
              </button>
            </div>
            <ScenarioTable
              rows={tableRows}
              results
              selectedId={selected?.scenario_id}
              onSelect={onSelect}
            />
          </section>
          <EvidencePanel row={selected} run={run} onOpen={() => navigate('trace')} />
        </div>
      ) : (
        <section className="panel">
          <EmptyState
            icon="file"
            title={loading ? 'Evaluation in progress' : 'Ready for your first evaluation'}
          >
            {loading
              ? 'Results will appear when the run finishes.'
              : 'Run an evaluation to see scenario results, evidence, and the release decision.'}
          </EmptyState>
        </section>
      )}
    </>
  );
}
