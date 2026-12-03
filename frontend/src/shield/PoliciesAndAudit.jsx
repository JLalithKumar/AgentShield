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
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest(API_ENDPOINTS.deploymentAuditLogs)
      .then((d) => setAuditLogs(Array.isArray(d) ? d : []))
      .catch((err) => setError(err.message || 'Could not load release audit logs.'));
  }, []);

  return (
    <div className="stack">
      {error && <div className="notice error">{error}</div>}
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
