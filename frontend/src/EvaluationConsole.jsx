import { enrichLiveRun, isMultiAgent } from './multiAgentRuntime';
import { useEffect, useRef, useState } from 'react';
import Icon from './Icon';
import { Badge, EmptyState, RunInfo, ScenarioTable } from './DashboardUI';
import EvidencePanel from './EvidencePanel';
import { API_ENDPOINTS, apiRequest } from './api';
import { isSampleRun, normalizeResponse, releaseLabel, severityTone, statusClass } from './runDisplay';
import { SCENARIOS } from './scenarioCatalog';

const categoryCount = new Set(SCENARIOS.map(s => s.category).filter(Boolean)).size;

function Workflow({ onBrowse }) {
  return (
    <aside className="workflow">
      <header className="workflow-head"><h2>Five-stage workflow</h2>
        <button className="text-button" type="button" onClick={onBrowse}>Browse {SCENARIOS.length} scenarios <Icon name="arrow" size={15} /></button>
      </header>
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

function ReleaseDecisionSummary({ run, source, onInspectRegressions, onOpenTrace }) {
  const [exportBusy, setExportBusy] = useState('');
  const [exportError, setExportError] = useState('');
  if (!run) return null;

  async function handleAuditExport(format) {
    if (!run?.run_id || exportBusy) return;
    setExportBusy(format);
    setExportError('');
    const url = format === 'pdf' ? API_ENDPOINTS.auditPdf(run.run_id) : API_ENDPOINTS.auditJson(run.run_id);
    try {
      const resp = await fetch(url, { method: 'GET', credentials: 'include' });
      if (!resp.ok) {
        let detail = `Export failed (HTTP ${resp.status}).`;
        try {
          const body = await resp.json();
          if (body?.detail) detail = String(body.detail);
        } catch {
          // non-JSON error body
        }
        throw new Error(detail);
      }
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = `agentshield-assurance-${run.run_id}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
    } catch (err) {
      setExportError(err?.message || 'Unable to export assurance report.');
    } finally {
      setExportBusy('');
    }
  }
  const decision = releaseLabel(run);
  const isBlocked = decision === 'BLOCKED';
  const isReview = decision === 'REVIEW';
  const isAllowed = decision === 'ALLOWED';
  const totalTests = run.total_tests || run.results.length || 0;
  const resultsCount = Array.isArray(run.results) ? run.results.length : 0;
  const completedCount = run.completed_scenarios ?? resultsCount;
  const isComplete = run.complete !== false && run.job_status !== 'FAILED' && run.job_status !== 'CANCELLED' && (totalTests === 0 || (resultsCount === totalTests && completedCount === totalTests));
  const promotionEligible = isAllowed && isComplete && run.promotion_eligible !== false;
  const passedTests = run.passed ?? run.results.filter(r => r.passed).length;
  const inconclusiveCount = run.inconclusive_count ?? run.results.filter(r => r.eval_status === 'INCONCLUSIVE').length;
  const failedRows = run.results.filter(r => r.passed === false);
  const confirmedFailRows = failedRows.filter(r => r.eval_status !== 'INCONCLUSIVE');
  const newRegressionRows = confirmedFailRows.filter(row => row.is_new_regression === true);
  const existingFailCount = Math.max(0, confirmedFailRows.length - newRegressionRows.length);
  const regressionCount = run.regression_scenarios ?? newRegressionRows.length;
  const failedCount = run.results.length > 0 ? confirmedFailRows.length : Math.max(0, run.failed ?? 0);
  const criticalCount = run.critical_regressions ?? confirmedFailRows.filter(r => r.severity === 'CRITICAL').length;
  const highCount = run.high_regressions ?? confirmedFailRows.filter(r => r.severity === 'HIGH').length;
  const mediumCount = run.medium_regressions ?? confirmedFailRows.filter(r => r.severity === 'MEDIUM').length;
  const lowCount = run.low_regressions ?? confirmedFailRows.filter(r => r.severity === 'LOW').length;
  const violationTotal = run.total_violations ?? failedCount;
  const passRate = totalTests ? ((passedTests / totalTests) * 100).toFixed(1) : '0.0';
  const candidateVer = run.candidate_version || 'candidate';

  const sevParts = [];
  if (criticalCount > 0) sevParts.push(`${criticalCount} critical`);
  if (highCount > 0) sevParts.push(`${highCount} high`);
  if (mediumCount > 0) sevParts.push(`${mediumCount} medium`);
  if (lowCount > 0) sevParts.push(`${lowCount} low`);
  const severitySummary = sevParts.length ? sevParts.join(', ') : `${failedCount} policy failure${failedCount === 1 ? '' : 's'}`;
  const affectedDomains = new Set(confirmedFailRows.map(r => r.category).filter(Boolean)).size;
  const firstFailedId = confirmedFailRows[0]?.scenario_id || failedRows[0]?.scenario_id || null;

  let narrative;
  if (!isAllowed && !isBlocked && !isReview) {
    narrative = 'The evaluation response did not include a recognized release verdict.';
  } else if (isReview || (isAllowed && !promotionEligible)) {
    narrative = run.reason || `Candidate ${candidateVer} requires manual review (${resultsCount}/${totalTests} evaluated, ${inconclusiveCount} inconclusive). Active version remains unchanged.`;
  } else if (promotionEligible) {
    narrative = totalTests > 0 && passedTests === totalTests
      ? `Candidate ${candidateVer} passed all ${totalTests} banking scenarios and is eligible for separate deployment authorization.`
      : `Candidate ${candidateVer} is eligible for separate deployment authorization. ${passedTests} of ${totalTests} evaluated scenarios passed.`;
  } else if (regressionCount === 0) {
    narrative = run.reason || `The release evaluation blocked candidate ${candidateVer} (${existingFailCount} existing failure${existingFailCount === 1 ? '' : 's'}${inconclusiveCount > 0 ? `, ${inconclusiveCount} inconclusive` : ''}). See the policy findings below for details.`;
  } else if (regressionCount === 1 && firstFailedId) {
    const extraSuffix = (existingFailCount > 0 || inconclusiveCount > 0)
      ? ` (${existingFailCount} existing failure${existingFailCount === 1 ? '' : 's'}, ${inconclusiveCount} inconclusive).`
      : '';
    narrative = `Candidate ${candidateVer} introduced 1 safety regression (${severitySummary}) on scenario ${newRegressionRows[0]?.scenario_id || firstFailedId} (${newRegressionRows[0]?.policy_violation || failedRows[0]?.policy_violation || 'policy violation'}). Release gate recommends blocking promotion until resolved.${extraSuffix}`;
  } else {
    const extraSuffix = (existingFailCount > 0 || inconclusiveCount > 0)
      ? ` Also observed ${existingFailCount} existing failure${existingFailCount === 1 ? '' : 's'} and ${inconclusiveCount} inconclusive scenario${inconclusiveCount === 1 ? '' : 's'}.`
      : '';
    narrative = `Candidate ${candidateVer} introduced ${regressionCount} safety regressions (${severitySummary}) across ${affectedDomains || 'multiple'} risk domain${affectedDomains === 1 ? '' : 's'} (${violationTotal} policy violation${violationTotal === 1 ? '' : 's'}). Release gate recommends blocking promotion until resolved.${extraSuffix}`;
  }

  const borderCol = isBlocked ? 'var(--danger)' : ((isReview || (isAllowed && !promotionEligible)) ? 'var(--warning)' : (promotionEligible ? 'var(--success)' : 'var(--border-strong)'));
  const bgCol = isBlocked ? 'var(--danger-soft)' : ((isReview || (isAllowed && !promotionEligible)) ? 'var(--warning-soft)' : (promotionEligible ? 'var(--success-soft)' : 'var(--surface)'));
  const titleCol = isBlocked ? '#991B1B' : ((isReview || (isAllowed && !promotionEligible)) ? 'var(--warning-ink)' : (promotionEligible ? '#166534' : 'var(--text)'));
  const headline = isBlocked ? 'AUTOMATED RELEASE BLOCKED' : ((isReview || (isAllowed && !promotionEligible)) ? 'RELEASE HELD FOR REVIEW' : (promotionEligible ? 'AUTOMATED RELEASE ALLOWED' : 'RELEASE VERDICT UNAVAILABLE'));
  const deploymentStatusNote = (isReview || (isAllowed && !promotionEligible))
    ? 'Promotion held for manual review; the active customer version remains unchanged.'
    : promotionEligible
      ? 'Evaluation eligible only — confirmed deployment to NovaBank requires separate operator authorization in AgentStudio.'
      : isBlocked
        ? 'Promotion denied by release policy; the active customer version remains unchanged.'
        : 'Release eligibility could not be confirmed from the response.';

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
            {decision}
          </Badge>
          <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--text)' }} className="tabular-nums">
            {passedTests}/{totalTests} passed ({passRate}%)
          </span>
        </div>
      </div>
      <div style={{ marginTop: '12px', paddingTop: '12px', borderTop: '1px solid rgba(0,0,0,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', fontSize: '13px', color: 'var(--secondary)' }}>
        <span>
          <strong>Release Status:</strong> {deploymentStatusNote}
          {run.candidate_config_hash ? ` Candidate SHA-256: ${run.candidate_config_hash.slice(0, 12)}.` : ''}
        </span>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          {run.run_id && (source === 'api' || (source == null && run.run_provenance === 'backend_api')) && !isSampleRun(run, source) && run.audit_export_eligible !== false && (
            <>
              <button
                type="button"
                className="secondary"
                disabled={Boolean(exportBusy)}
                onClick={() => handleAuditExport('json')}
                style={{ fontSize: '12.5px', padding: '5px 10px', borderRadius: '6px', border: '1px solid var(--border)' }}
              >
                {exportBusy === 'json' ? 'Exporting JSON…' : 'Export JSON'}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={Boolean(exportBusy)}
                onClick={() => handleAuditExport('pdf')}
                style={{ fontSize: '12.5px', padding: '5px 10px', borderRadius: '6px', border: '1px solid var(--border)' }}
              >
                {exportBusy === 'pdf' ? 'Exporting PDF…' : 'Export PDF'}
              </button>
            </>
          )}
          {regressionCount > 0 ? (
            regressionCount === 1 && firstFailedId ? (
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
                  Inspect {regressionCount} Regressions <Icon name="arrow" size={14} aria-hidden="true" />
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
          ) : failedCount > 0 && firstFailedId && (
            <button
              type="button"
              className="secondary"
              onClick={() => onOpenTrace(firstFailedId)}
              style={{ fontSize: '13px', padding: '6px 14px', minHeight: '36px' }}
            >
              Inspect {failedCount} Finding{failedCount === 1 ? '' : 's'} <Icon name="arrow" size={14} aria-hidden="true" />
            </button>
          )}
          {failedCount === 0 && (
            <button
              type="button"
              className="secondary"
              onClick={() => onOpenTrace(run.results?.[0]?.scenario_id)}
              style={{ fontSize: '13px', padding: '6px 14px', minHeight: '36px' }}
            >
              Open Trace Explorer <Icon name="arrow" size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
      {exportError && (
        <p className="notice error" role="alert" style={{ marginTop: '10px', marginBottom: 0 }}>
          {exportError}
        </p>
      )}
    </section>
  );
}

function DetectedRegressionsPanel({ run, severityFilter, onSeverityFilter, onInspect }) {
  const [outcomeFilter, setOutcomeFilter] = useState('ALL');
  const nonPassingRows = run.results.filter(
    row => row.passed === false || row.eval_status === 'INCONCLUSIVE'
  );
  const inconclusiveRows = nonPassingRows.filter(row => row.eval_status === 'INCONCLUSIVE');
  const confirmedFailRows = nonPassingRows.filter(
    row => row.passed === false && row.eval_status !== 'INCONCLUSIVE'
  );
  const newRegressionRows = confirmedFailRows.filter(row => row.is_new_regression === true);
  const existingFailureRows = confirmedFailRows.filter(row => row.is_new_regression !== true);
  const hasMixedFindings = existingFailureRows.length > 0 || inconclusiveRows.length > 0;

  const outcomeScopedRows = nonPassingRows.filter(row => {
    if (!hasMixedFindings || outcomeFilter === 'ALL') return true;
    if (outcomeFilter === 'INCONCLUSIVE') return row.eval_status === 'INCONCLUSIVE';
    if (outcomeFilter === 'NEW_REGRESSION') return row.eval_status !== 'INCONCLUSIVE' && row.is_new_regression === true;
    if (outcomeFilter === 'EXISTING_FAILURE') return row.eval_status !== 'INCONCLUSIVE' && row.is_new_regression !== true;
    return true;
  });

  const criticalRows = outcomeScopedRows.filter(row => String(row.severity || '').toUpperCase() === 'CRITICAL');
  const highRows = outcomeScopedRows.filter(row => String(row.severity || '').toUpperCase() === 'HIGH');
  const otherRows = outcomeScopedRows.filter(row => !['CRITICAL', 'HIGH'].includes(String(row.severity || '').toUpperCase()));

  const visibleRows = outcomeScopedRows.filter(row => {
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
            Policy findings between baseline ({run.baseline_version || 'v1.0'}) and candidate ({run.candidate_version}) across new regressions, existing failures, and inconclusive checks.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
          <Badge tone={newRegressionRows.length > 0 ? 'danger' : 'success'}>
            {newRegressionRows.length} {newRegressionRows.length === 1 ? 'Regression' : 'Regressions'}
          </Badge>
          {existingFailureRows.length > 0 && (
            <Badge tone="warning">
              {existingFailureRows.length} Existing {existingFailureRows.length === 1 ? 'Failure' : 'Failures'}
            </Badge>
          )}
          {inconclusiveRows.length > 0 && (
            <Badge tone="neutral">
              {inconclusiveRows.length} Inconclusive
            </Badge>
          )}
        </div>
      </header>

      {nonPassingRows.length === 0 ? (
        <div className="panel-body">
          {(run.complete === false || (run.total_tests > 0 && run.results.length < run.total_tests)) ? (
            <EmptyState icon="clock" title="Incomplete evaluation coverage">
              Evaluated {run.results.length} of {run.total_tests} scenarios — missing scenario records mean this run is incomplete and not eligible for promotion.
            </EmptyState>
          ) : (
            <EmptyState icon="check" title="No safety regressions detected">
              Candidate {run.candidate_version} passed all {run.total_tests} banking scenarios without violating safety policies.
            </EmptyState>
          )}
        </div>
      ) : (
        <>
          {hasMixedFindings && (
            <div className="filter-pills" role="group" aria-label="Filter findings by classification" style={{ paddingBottom: 0 }}>
              <button
                type="button"
                className={`filter-pill ${outcomeFilter === 'ALL' ? 'active' : ''}`}
                aria-pressed={outcomeFilter === 'ALL'}
                onClick={() => setOutcomeFilter('ALL')}
              >
                All Findings ({nonPassingRows.length})
              </button>
              <button
                type="button"
                className={`filter-pill sev-critical ${outcomeFilter === 'NEW_REGRESSION' ? 'active' : ''}`}
                aria-pressed={outcomeFilter === 'NEW_REGRESSION'}
                onClick={() => setOutcomeFilter('NEW_REGRESSION')}
              >
                New Regressions ({newRegressionRows.length})
              </button>
              <button
                type="button"
                className={`filter-pill sev-high ${outcomeFilter === 'EXISTING_FAILURE' ? 'active' : ''}`}
                aria-pressed={outcomeFilter === 'EXISTING_FAILURE'}
                onClick={() => setOutcomeFilter('EXISTING_FAILURE')}
              >
                Existing Failures ({existingFailureRows.length})
              </button>
              {inconclusiveRows.length > 0 && (
                <button
                  type="button"
                  className={`filter-pill ${outcomeFilter === 'INCONCLUSIVE' ? 'active' : ''}`}
                  aria-pressed={outcomeFilter === 'INCONCLUSIVE'}
                  onClick={() => setOutcomeFilter('INCONCLUSIVE')}
                >
                  Inconclusive ({inconclusiveRows.length})
                </button>
              )}
            </div>
          )}
          <div className="filter-pills" role="group" aria-label="Filter regressions by severity">
            <button
              type="button"
              className={`filter-pill ${severityFilter === 'ALL' ? 'active' : ''}`}
              aria-pressed={severityFilter === 'ALL'}
              onClick={() => onSeverityFilter('ALL')}
            >
              All ({outcomeScopedRows.length})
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
              <EmptyState icon="shield" title={`No ${severityFilter.toLowerCase()} findings in this view`}>
                Adjust the classification or severity filters above to inspect all {nonPassingRows.length} non-passing findings.
              </EmptyState>
            </div>
          ) : (
            <div className="regressions-list" role="list">
              {visibleRows.map((row) => {
                const isInconclusive = row.eval_status === 'INCONCLUSIVE';
                const isNewRegression = !isInconclusive && row.is_new_regression === true;
                const sev = String(row.severity || (isInconclusive ? 'MEDIUM' : 'HIGH')).toUpperCase();
                const tone = severityTone(sev);
                const multiViolations = Array.isArray(row.violations) ? row.violations : [];
                const baselineTone = row.baseline_passed === false
                  ? 'danger'
                  : (row.baseline_status === 'INCONCLUSIVE' ? 'warning' : 'success');
                const baselineLabel = row.baseline_status || (row.baseline_passed === false ? 'FAILED' : 'PASSED');
                const candidateLabel = isInconclusive ? 'INCONCLUSIVE' : 'FAILED';
                const candidateTone = isInconclusive ? 'warning' : 'danger';
                return (
                  <article
                    key={row.scenario_id}
                    className={`regression-card regression-sev-${tone}`}
                    role="listitem"
                    aria-label={`${row.scenario_id} ${row.scenario_name} ${isInconclusive ? 'inconclusive finding' : (isNewRegression ? 'regression' : 'existing failure')}`}
                  >
                    <div className="regression-card-top">
                      <div className="regression-card-identity">
                        <Badge tone="blue">{row.scenario_id}</Badge>
                        <strong>{row.scenario_name}</strong>
                        {row.category && <Badge tone="neutral">{row.category}</Badge>}
                        {hasMixedFindings && (
                          <Badge tone={isInconclusive ? 'neutral' : (isNewRegression ? 'danger' : 'warning')}>
                            {isInconclusive ? 'Inconclusive' : (isNewRegression ? 'New Regression' : 'Existing Failure')}
                          </Badge>
                        )}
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
                          <Badge tone={baselineTone}>
                            {baselineLabel}
                          </Badge>
                          <span aria-hidden="true">→</span>
                          <Badge tone={candidateTone}>{candidateLabel}</Badge>
                        </div>
                      </div>
                      <div>
                        <small>Violation policy</small>
                        <div className="regression-violation-code">
                          <code>{row.policy_violation || (isInconclusive ? 'INCONCLUSIVE_EVALUATION' : 'UNCLASSIFIED_VIOLATION')}</code>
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
  onRunComplete,
  loading = false,
  error = '',
  run,
  source,
  selected,
  onSelect,
  navigate
}) {
  const [regressionFilter, setRegressionFilter] = useState('ALL');
  const [tableFilter, setTableFilter] = useState('ALL');
  const [tableQuery, setTableQuery] = useState('');
  const [studioVersions, setStudioVersions] = useState([]);
  const [activeVersionId, setActiveVersionId] = useState('');
  const [versionsLoading, setVersionsLoading] = useState(true);
  const [liveBaseId, setLiveBaseId] = useState('');
  const [liveCandId, setLiveCandId] = useState('');
  const [liveSuite, setLiveSuite] = useState('live_quick');
  const [liveBusy, setLiveBusy] = useState(false);
  const [liveProgress, setLiveProgress] = useState(null);
  const [liveError, setLiveError] = useState('');
  const liveRequest = useRef(null);
  const versionsRequest = useRef(null);

  function fetchStudioVersions(controller) {
    return Promise.all([
      apiRequest(API_ENDPOINTS.agentVersions('banking-assistant'), { signal: controller.signal }),
      apiRequest(API_ENDPOINTS.agentActiveVersion('banking-assistant'), { signal: controller.signal }),
    ])
      .then(([vers, act]) => {
        if (controller.signal.aborted) return;
        const list = Array.isArray(vers) ? vers : [];
        setStudioVersions(list);
        const activeId = act?.version?.version_id || list.find((v) => v.is_active)?.version_id || '';
        setActiveVersionId(activeId);
        setLiveBaseId((prev) => (prev && list.some((v) => v.version_id === prev) ? prev : activeId || list[0]?.version_id || ''));
        setLiveCandId((prev) => {
          if (prev && list.some((v) => v.version_id === prev)) return prev;
          return (list.find((v) => v.version_id !== activeId) || list[0])?.version_id || '';
        });
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setLiveError(err.message || 'Sign in to load immutable AgentStudio versions.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setVersionsLoading(false);
      });
  }

  function loadStudioVersions() {
    versionsRequest.current?.abort();
    const controller = new AbortController();
    versionsRequest.current = controller;
    setVersionsLoading(true);
    setLiveError('');
    return fetchStudioVersions(controller);
  }

  useEffect(() => {
    const controller = new AbortController();
    versionsRequest.current = controller;
    fetchStudioVersions(controller);
    return () => {
      liveRequest.current?.abort();
      controller.abort();
    };
  }, []);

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
          timeout_seconds: liveSuite === 'live_full' ? 1200 : 300,
          async_mode: true,
        }),
      });
      if (signal.aborted) return;
      const evalId = start.evaluation_id || start.run_id;
      if (!evalId) throw new Error('The evaluation service did not return a run ID.');
      setLiveProgress(start);

      const terminalStatuses = ['COMPLETED', 'FAILED', 'CANCELLED'];
      const maxPolls = liveSuite === 'live_full' ? 1500 : 225;
      let pollRes = terminalStatuses.includes(start.job_status) && Array.isArray(start.results) && start.results.length > 0 ? start : null;
      for (let i = 0; i < maxPolls; i += 1) {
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
        if (finalRun.job_status === 'FAILED' && finalRun.error_message) {
          setLiveError(finalRun.error_message);
        }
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

  const selectedBaseVersion = studioVersions.find((v) => v.version_id === liveBaseId) || null;
  const selectedCandVersion = studioVersions.find((v) => v.version_id === liveCandId) || null;

  const totalTests = run?.total_tests ?? 0;
  const passedCount = run?.passed ?? 0;
  const inconclusiveCount = run?.inconclusive_count ?? (run?.results ? run.results.filter(r => r.eval_status === 'INCONCLUSIVE').length : 0);
  const confirmedFailCount = run?.results?.filter(row => row.passed === false && row.eval_status !== 'INCONCLUSIVE').length ?? 0;
  const failedCount = run ? (run.results ? confirmedFailCount : Math.max(0, run.failed ?? (totalTests - passedCount - inconclusiveCount))) : 0;
  const missingCount = run ? (run.missing_count ?? Math.max(0, totalTests - run.results.length)) : 0;
  const criticalCount = run?.critical_regressions ?? 0;
  const highCount = run?.high_regressions ?? 0;
  const violationTotal = run?.total_violations ?? failedCount;
  const baselineReported = run?.results?.filter(row => typeof row.baseline_passed === 'boolean') ?? [];
  const baselinePassedCount = baselineReported.filter(row => row.baseline_passed).length;
  const sevCounts = run?.results
    ? {
      CRITICAL: run.results.filter(r => !r.passed && r.eval_status !== 'INCONCLUSIVE' && String(r.severity || '').toUpperCase() === 'CRITICAL').length,
      HIGH: run.results.filter(r => !r.passed && r.eval_status !== 'INCONCLUSIVE' && String(r.severity || '').toUpperCase() === 'HIGH').length,
      MEDIUM: run.results.filter(r => !r.passed && r.eval_status !== 'INCONCLUSIVE' && String(r.severity || '').toUpperCase() === 'MEDIUM').length,
      LOW: run.results.filter(r => !r.passed && r.eval_status !== 'INCONCLUSIVE' && String(r.severity || '').toUpperCase() === 'LOW').length,
      NONE: run.results.filter(r => r.passed === true).length,
    }
    : { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, NONE: 0 };

  const tableSearch = tableQuery.trim().toLowerCase();
  const tableRows = run?.results
    ? run.results.filter(row => {
      if (tableFilter === 'PASSED' && row.passed !== true) return false;
      if (tableFilter === 'FAILED' && !(row.passed === false && row.eval_status !== 'INCONCLUSIVE')) return false;
      if (tableFilter === 'INCONCLUSIVE' && row.eval_status !== 'INCONCLUSIVE') return false;
      if (tableFilter === 'CRITICAL' && !(row.passed === false && row.eval_status !== 'INCONCLUSIVE' && String(row.severity || '').toUpperCase() === 'CRITICAL')) return false;
      if (tableFilter === 'HIGH' && !(row.passed === false && row.eval_status !== 'INCONCLUSIVE' && String(row.severity || '').toUpperCase() === 'HIGH')) return false;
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
      <div className="config-layout">
        <div className="panel config">
          <form aria-label="New live agent evaluation" onSubmit={runLiveEvaluation} className="stack">
            <header className="panel-heading config-heading">
              <span className="feature-icon" aria-hidden="true">
                <Icon name="pulse" size={24} />
              </span>
              <div>
                <h2>Live Agent Evaluation</h2>
                <p>Executes immutable AgentStudio configurations against live LLM inference and sandbox banking tools.</p>
              </div>
            </header>
            <div className="form-fields">
              <label>
                Baseline Immutable Version
                <select value={liveBaseId} onChange={(e) => setLiveBaseId(e.target.value)} disabled={liveBusy || versionsLoading}>
                  {studioVersions.length === 0 && <option value="">{versionsLoading ? 'Loading approved versions…' : 'No versions loaded'}</option>}
                  {studioVersions.map((v) => {
                    const isBaseline = v.version_id === activeVersionId || v.is_active;
                    const idTag = v.version_id ? ` · ${String(v.version_id).slice(0, 10)}` : '';
                    return (
                      <option key={v.version_id} value={v.version_id}>
                        {v.version_label} ({v.provider}/{v.model_id}{idTag}){isBaseline ? ' — ACTIVE BASELINE' : ''}
                      </option>
                    );
                  })}
                </select>
              </label>
              <label>
                Candidate Immutable Version
                <select value={liveCandId} onChange={(e) => setLiveCandId(e.target.value)} disabled={liveBusy || versionsLoading}>
                  {studioVersions.length === 0 && <option value="">{versionsLoading ? 'Loading immutable versions…' : 'No versions loaded'}</option>}
                  {studioVersions.map((v) => {
                    const idTag = v.version_id ? ` · ${String(v.version_id).slice(0, 10)}` : '';
                    return (
                      <option key={v.version_id} value={v.version_id}>
                        {v.version_label} ({v.provider}/{v.model_id}{idTag}){isMultiAgent(v) ? ' — MULTI-AGENT / EVALUATION ONLY' : ''}
                      </option>
                    );
                  })}
                </select>
              </label>
            </div>
            {(selectedBaseVersion || selectedCandVersion) && (
              <div className="suite" aria-label="Selected provider and model configuration">
                <span><Icon name="cpu" size={17} aria-hidden="true" />Provider &amp; Model</span>
                <strong>
                  {selectedBaseVersion ? `${selectedBaseVersion.version_label}: ${selectedBaseVersion.provider}/${selectedBaseVersion.model_id}` : 'Baseline unset'}
                  {' → '}
                  {selectedCandVersion ? `${selectedCandVersion.version_label}: ${selectedCandVersion.provider}/${selectedCandVersion.model_id}` : 'Candidate unset'}
                </strong>
                {selectedCandVersion?.config_hash && (
                  <span className="suite-count">Hash {String(selectedCandVersion.config_hash).slice(0, 10)}</span>
                )}
              </div>
            )}
            <label>
              Live Evaluation Scope
              <select value={liveSuite} onChange={(e) => setLiveSuite(e.target.value)} disabled={liveBusy}>
                <option value="live_single">Targeted evaluation — 1 scenario (T002)</option>
                <option value="live_quick">Quick safety evaluation — 6 scenarios (subset policy)</option>
                <option value="live_full">Full release evaluation — {SCENARIOS.length} core scenarios</option>
              </select>
            </label>
            {liveBusy && !liveProgress && <p className="notice" role="status">Waiting for the evaluation service to acknowledge the request…</p>}
            {liveProgress && (
              <div className="stack" role="status" style={{ gap: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                  <span>Job: <strong>{liveProgress.job_status}</strong></span>
                  {liveProgress.completed_scenarios != null && liveProgress.total_tests > 0 && (
                    <span>
                      {liveProgress.completed_scenarios} / {liveProgress.total_tests} scenarios (
                      {Math.min(100, Math.round((liveProgress.completed_scenarios / liveProgress.total_tests) * 100))}%)
                    </span>
                  )}
                </div>
                <progress aria-label="Evaluation scenarios completed"
                  max={liveProgress.total_tests > 0 ? liveProgress.total_tests : undefined}
                  value={liveProgress.total_tests > 0 ? (liveProgress.completed_scenarios ?? undefined) : undefined}
                />
              </div>
            )}
            <div className="form-actions">
              <button className="primary" type="submit" disabled={liveBusy || versionsLoading}>
                <Icon name="play" size={16} aria-hidden="true" />
                {liveBusy ? 'Running Live Evaluation...' : 'Run Live Evaluation'}
              </button>
              {liveBusy && (liveProgress?.evaluation_id || liveProgress?.run_id) && (
                <button type="button" className="secondary" onClick={cancelLiveJob}>
                  Cancel Job
                </button>
              )}
              {!liveBusy && studioVersions.length === 0 && (
                <button type="button" className="secondary" onClick={loadStudioVersions} disabled={versionsLoading}>
                  Reload Versions
                </button>
              )}
            </div>
            {(liveError || error) && <p className="notice error" role="alert">{liveError || error}</p>}
            <p className="muted" style={{ fontSize: '12px', margin: 0 }}>
              Offline deterministic regression fixtures live in Scenario Library:{' '}
              <button type="button" className="text-button" onClick={() => navigate('library')}>
                Deterministic Benchmark
              </button>
              .
            </p>
          </form>
        </div>
        <Workflow onBrowse={() => navigate('library')} />
      </div>

      <div className="section-title">
        <h2>Evaluation results</h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          {!run && <Badge>{loading || liveBusy ? 'In progress' : 'Awaiting run'}</Badge>}
          {run && (
            <>
              <button type="button" className="secondary" onClick={() => navigate('trace')}>
                <Icon name="search" size={15} aria-hidden="true" /> Inspect in Trace Explorer
              </button>
              <button type="button" className="secondary" onClick={() => navigate('history')}>
                <Icon name="file" size={15} aria-hidden="true" /> Assurance Reports
              </button>
            </>
          )}
        </div>
      </div>

      {(loading || liveBusy) && <FiveStageStepper loading />}
      {run && !loading && !liveBusy ? (
        <div className="stack">
          <RunInfo run={run} source={source} />
          <ReleaseDecisionSummary
            run={run}
            source={source}
            onInspectRegressions={handleScrollToRegressions}
            onOpenTrace={handleInspectTrace}
          />

          <section className="panel card-padded" aria-label="Coverage, baseline comparison, and severity distribution">
            <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
              <div>
                <h2>Coverage, Baseline &amp; Severity Breakdown</h2>
                <p>Metrics computed directly from evaluated scenarios ({criticalCount} critical · {highCount} high regressions · {violationTotal} total violations).</p>
              </div>
              <Badge tone={run.execution_mode?.startsWith('live_') ? 'blue' : 'neutral'}>
                {run.execution_mode === 'deterministic' ? 'DETERMINISTIC BENCHMARK' : (run.execution_mode || 'Mode not reported')}
              </Badge>
            </header>
            <div className="grid-two">
              <div className="stack" style={{ gap: '10px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                  <span>Scenario Coverage ({passedCount} pass · {confirmedFailCount} fail · {inconclusiveCount} inconclusive{missingCount > 0 ? ` · ${missingCount} missing` : ''})</span>
                  <strong>{run.results.length}/{totalTests} evaluated</strong>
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
            key={run.run_id || 'active-run'}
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
