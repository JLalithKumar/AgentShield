import { useState } from 'react';
import Icon from './Icon';
import { Badge, EmptyState, Metric } from './DashboardUI';
import { releaseLabel } from './runDisplay';

export default function EvaluationHistory({ runs, onOpen, onConsole, onRetry, loading, error, user }) {
  const [query, setQuery] = useState('');
  const [verdictFilter, setVerdictFilter] = useState('');
  const [mode, setMode] = useState('');
  const search = query.trim().toLowerCase();
  const modes = [...new Set(runs.map(run => run.execution_mode).filter(Boolean))].sort();
  const visible = runs.filter(run => (
    (!mode || mode === run.execution_mode) &&
    (!verdictFilter || verdictFilter === releaseLabel(run)) &&
    [run.run_id, run.baseline_version, run.candidate_version].filter(Boolean).join(' ').toLowerCase().includes(search)
  ));
  return (
    <div className="stack">
      <div className="metrics history-metrics">
        <Metric label="Total runs" value={runs.length} icon="clock" />
        <Metric
          label="Allowed releases"
          value={runs.filter(run => releaseLabel(run) === 'ALLOWED').length}
          icon="check"
          tone="success"
        />
        <Metric
          label="Blocked releases"
          value={runs.filter(run => releaseLabel(run) === 'BLOCKED').length}
          icon="shield"
          tone="danger"
        />
      </div>

      <section className="panel">
        <header className="panel-heading">
          <div>
            <h2>{user ? 'My Evaluation History' : 'Recent evaluations'}</h2>
            <p>
              {user
                ? `Saved evaluation runs for ${user.email || user.full_name}.`
                : 'Historical evaluation runs recorded in the database audit log.'}
            </p>
          </div>
          <Badge>{visible.length} records</Badge>
        </header>

        {error && (
          <div className="alert-banner" role="alert" style={{ margin: '16px 20px', padding: '12px 16px', background: '#FEF2F2', border: '1px solid #FECACA', borderRadius: '8px', color: '#991B1B', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Icon name="shield" size={18} />
            <span>{error}</span>
            {onRetry && <button type="button" className="secondary" onClick={onRetry}>Retry history</button>}
          </div>
        )}

        {runs.length > 0 && (
          <div className="filters filters-three">
            <label>Search evaluations<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Run or version" /></label>
            <label>Execution mode<select value={mode} onChange={event => setMode(event.target.value)}>
              <option value="">All modes</option>
              {modes.map(item => <option key={item} value={item}>{item}</option>)}
            </select></label>
            <label>Release verdict<select value={verdictFilter} onChange={event => setVerdictFilter(event.target.value)}>
              <option value="">All verdicts</option>
              <option>ALLOWED</option><option>BLOCKED</option><option>REVIEW</option>
            </select></label>
          </div>
        )}
        {loading && (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-secondary)' }}>
            <Icon name="clock" size={24} />
            <p role="status">Loading evaluation records…</p>
          </div>
        )}
        {visible.length ? (
          <div
            className="table-scroll"
            tabIndex={0}
            role="region"
            aria-label="Scrollable evaluation history"
          >
            <table>
              <thead>
                <tr>
                  {['Run ID', 'Candidate version', 'Baseline version', 'Execution mode', 'Passed', 'Critical', 'High', 'Release decision', 'Recorded time', 'Action'].map(label => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((run, index) => (
                  <tr key={`${run.run_id}-${index}`}>
                    <td>{run.run_id || 'Unnamed run'}</td>
                    <td>{run.candidate_version}</td>
                    <td>{run.baseline_version || 'Not reported'}</td>
                    <td>{run.execution_mode || 'Not reported'}</td>
                    <td>{run.passed} / {run.total_tests}</td>
                    <td>{run.critical_regressions ?? 'Unknown'}</td>
                    <td>{run.high_regressions ?? 0}</td>
                    <td><Badge>{releaseLabel(run)}</Badge></td>
                    <td>{run.recorded_at && Number.isFinite(Date.parse(run.recorded_at))
                      ? <time dateTime={run.recorded_at}>{new Date(run.recorded_at).toLocaleString()}</time>
                      : 'Not reported'}</td>
                    <td>
                      <button
                        className="text-button"
                        type="button"
                        disabled={loading}
                        aria-label={`View trace for ${run.run_id || run.candidate_version}`}
                        onClick={() => onOpen(run)}
                      >
                        View Trace <Icon name="arrow" size={15} />
                      </button>
                      <details className="history-row-details">
                        <summary>Run details</summary>
                        <div>
                          <span>{run.complete === true ? 'Complete' : run.complete === false ? 'Incomplete' : run.job_status || 'Completeness not reported'}</span>
                          {run.completed_scenarios != null && <span>{run.completed_scenarios} / {run.total_tests} completed</span>}
                          {run.inconclusive_count != null && <span>{run.inconclusive_count} inconclusive</span>}
                        </div>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : !loading && runs.length > 0 ? (
          <EmptyState icon="search" title="No evaluations match these filters">Try another run ID, mode or verdict.</EmptyState>
        ) : !loading && !error && (
          <EmptyState
            icon="clock"
            title="No backend evaluations recorded yet"
            action={
              <button className="secondary" type="button" onClick={onConsole}>
                Go to Evaluation Console
              </button>
            }
          >
            {user
              ? 'Complete an evaluation to record it in your evaluation history.'
              : 'Complete an evaluation to add it to this session.'}
          </EmptyState>
        )}
      </section>
    </div>
  );
}
