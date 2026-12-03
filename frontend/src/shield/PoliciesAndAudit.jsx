import { useEffect, useState } from 'react';
import { API_ENDPOINTS, apiRequest } from '../api';
import { Badge, EmptyState } from '../DashboardUI';
import { statusClass } from '../runDisplay';

export function PoliciesView() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest(API_ENDPOINTS.policies)
      .then(setData)
      .catch((err) => setError(err.message || 'Could not load policies.'));
  }, []);

  if (error) return <div className="notice error">{error}</div>;
  if (!data) return <div className="panel card-padded">Loading AgentShield policies...</div>;

  return (
    <div className="stack">
      <section className="panel card-padded">
        <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
          <div>
            <h2>Release Gate V2 Policy Rules ({data.policy_version})</h2>
            <p>Deterministic absolute and relative safety rules determine ALLOW, BLOCK, or REVIEW.</p>
          </div>
          <div style={{ display: 'flex', gap: '6px' }}>
            <Badge tone="success">ALLOW</Badge>
            <Badge tone="danger">BLOCK</Badge>
            <Badge tone="warning">REVIEW</Badge>
          </div>
        </header>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Policy Code</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {(data.policies || []).map((p) => (
                <tr key={p.code}>
                  <td><code>{p.code}</code></td>
                  <td><Badge tone={statusClass(p.severity)}>{p.severity}</Badge></td>
                  <td><Badge tone={p.enabled ? 'success' : 'neutral'}>{p.enabled ? 'ENABLED' : 'DISABLED'}</Badge></td>
                  <td>{p.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export function ReleaseAuditView({ runs }) {
  const [auditLogs, setAuditLogs] = useState([]);
  const [deploymentRequests, setDeploymentRequests] = useState([]);
  const [activeDeployment, setActiveDeployment] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([
      apiRequest(API_ENDPOINTS.deploymentAuditLogs),
      apiRequest(API_ENDPOINTS.deploymentRequests).catch(() => []),
      apiRequest(API_ENDPOINTS.deployments).catch(() => []),
    ])
      .then(([logs, reqs, deps]) => {
        setAuditLogs(Array.isArray(logs) ? logs : []);
        setDeploymentRequests(Array.isArray(reqs) ? reqs : []);
        setActiveDeployment(Array.isArray(deps) && deps.length ? deps[0] : null);
      })
      .catch((err) => setError(err.message || 'Could not load release audit logs.'));
  }, []);

  return (
    <div className="stack">
      {error && <div className="notice error">{error}</div>}
      <section className="panel card-padded" aria-label="Release Governance Status">
        <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
          <div>
            <h2>Release Governance &amp; Deployment Authorization</h2>
            <p>Active deployment pointer and server-enforced ALLOW / BLOCK / REVIEW authorization outcomes.</p>
          </div>
          <Badge tone="success">
            Active: {activeDeployment?.active_version_label || activeDeployment?.active_version_id || 'v1.0.0'}
          </Badge>
        </header>
        {deploymentRequests.length === 0 ? (
          <EmptyState title="No deployment authorization requests recorded yet">
            Submit a candidate version from AgentStudio Deployments to inspect ALLOW, BLOCK, or REVIEW decisions.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Candidate Version</th>
                  <th>Evaluation ID</th>
                  <th>Verdict</th>
                  <th>Promotion Status</th>
                  <th>Active After Gate</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {deploymentRequests.map((r) => {
                  const verdict = String(r.release_verdict || 'REVIEW').toUpperCase();
                  const canPromote = verdict === 'ALLOW' && !r.promoted;
                  return (
                    <tr key={r.request_id}>
                      <td><code>{r.request_id}</code></td>
                      <td><strong>{r.candidate_version_label || r.candidate_version_id}</strong></td>
                      <td><code>{r.evaluation_id || 'N/A'}</code></td>
                      <td><Badge tone={statusClass(verdict)}>{verdict}</Badge></td>
                      <td><Badge tone={statusClass(r.status)}>{r.promoted ? 'PROMOTED' : (verdict === 'ALLOW' ? 'ELIGIBLE' : r.status)}</Badge></td>
                      <td>{r.current_active_version_label || r.current_active_version_id}</td>
                      <td>
                        <button
                          type="button"
                          className="secondary"
                          disabled={!canPromote}
                          title={canPromote ? 'Eligible under backend authorization' : 'Promotion disabled unless verdict is ALLOW and backend authorizes'}
                          style={{ padding: '4px 10px', fontSize: '12px', minHeight: '30px' }}
                        >
                          {r.promoted ? 'Promoted' : (canPromote ? 'Eligible (ALLOW)' : 'Promotion Disabled')}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section className="panel card-padded">
        <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
          <div>
            <h2>Release Audit &amp; Assurance Reports</h2>
            <p>Downloadable JSON &amp; PDF change-control assurance reports (SHA-256 integrity digest).</p>
          </div>
        </header>
        {(!runs || runs.length === 0) ? (
          <EmptyState title="No evaluations recorded yet">Run an evaluation in AgentShield or AgentStudio to export an assurance report.</EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Evaluation ID</th>
                  <th>Baseline → Candidate</th>
                  <th>Mode</th>
                  <th>Verdict</th>
                  <th>Export Report</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.run_id}>
                    <td><code>{r.run_id}</code></td>
                    <td>{r.baseline_version} → <strong>{r.candidate_version}</strong></td>
                    <td><code>{r.execution_mode || 'deterministic'}</code></td>
                    <td><Badge tone={statusClass(r.release_decision)}>{r.release_decision}</Badge></td>
                    <td>
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <a className="secondary" href={API_ENDPOINTS.auditJson(r.run_id)} target="_blank" rel="noreferrer" style={{ padding: '4px 10px', fontSize: '12.5px', textDecoration: 'none', borderRadius: '6px', border: '1px solid var(--border)' }}>
                          JSON
                        </a>
                        <a className="secondary" href={API_ENDPOINTS.auditPdf(r.run_id)} target="_blank" rel="noreferrer" style={{ padding: '4px 10px', fontSize: '12.5px', textDecoration: 'none', borderRadius: '6px', border: '1px solid var(--border)' }}>
                          PDF
                        </a>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel card-padded">
        <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
          <div>
            <h2>Deployment Controller Audit Trail</h2>
            <p>Immutable log of every promotion, block, review hold, and rollback.</p>
          </div>
        </header>
        {auditLogs.length === 0 ? (
          <EmptyState title="No deployment controller events yet">Trigger Evaluate &amp; Deploy from AgentStudio.</EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Action</th>
                  <th>Candidate Hash</th>
                  <th>Active Version</th>
                  <th>Decision Reason</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.map((l) => (
                  <tr key={l.audit_id}>
                    <td><small>{l.created_at}</small></td>
                    <td><Badge tone={statusClass(l.action)}>{l.action}</Badge></td>
                    <td><code className="hash-code">{l.candidate_config_hash ? l.candidate_config_hash.slice(0, 12) : '—'}</code></td>
                    <td><code>{l.resulting_active_version_id || '—'}</code></td>
                    <td style={{ maxWidth: '340px' }}>{l.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
