import { useEffect, useState } from 'react';
import { API_ENDPOINTS, apiRequest } from '../api';
import { Badge, EmptyState } from '../DashboardUI';
import { statusClass } from '../runDisplay';
import { publicText } from '../publicEvidence';

export function PoliciesView() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest(API_ENDPOINTS.policies)
      .then(setData)
      .catch((err) => setError(err.message || 'Could not load policies.'));
  }, []);

  if (error) return <div className="notice error" role="alert">{error}</div>;
  if (!data) return <div className="panel card-padded" role="status">Loading AgentShield policies…</div>;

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
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Release gate policy rules">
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
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.allSettled([API_ENDPOINTS.deploymentAuditLogs, API_ENDPOINTS.deploymentRequests, API_ENDPOINTS.deployments]
      .map(url => apiRequest(url, { signal })))
      .then(([logs, requests, deployments]) => {
        if (signal.aborted) return;
        if (logs.status === 'fulfilled') setAuditLogs(Array.isArray(logs.value) ? logs.value : []);
        if (requests.status === 'fulfilled') setDeploymentRequests(Array.isArray(requests.value) ? requests.value : []);
        if (deployments.status === 'fulfilled') {
          const items = Array.isArray(deployments.value) ? deployments.value : [];
          setActiveDeployment(
            items.find(item => item.agent_id === 'banking-assistant' && item.environment !== 'sandbox')
            || items.find(item => item.agent_id === 'banking-assistant' && item.environment === 'sandbox')
            || items.find(item => item.agent_id === 'banking-assistant')
            || null
          );
        }
        const failed = [[logs, 'audit events'], [requests, 'deployment requests'], [deployments, 'active deployments']]
          .filter(([result]) => result.status === 'rejected').map(([, label]) => label);
        if (failed.length) setError(`Unavailable: ${failed.join(', ')}.`);
        setLoading(false);
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="stack">
      {error && <div className="notice error" role="alert">{error}</div>}
      {loading && <div className="route-loading" role="status">Loading deployment and audit records…</div>}
      <section className="panel card-padded" aria-label="Release Governance Status">
        <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
          <div>
            <h2>Release Governance &amp; Deployment Authorization</h2>
            <p>Active deployment pointer and server-enforced ALLOW / BLOCK / REVIEW authorization outcomes.</p>
          </div>
          <Badge tone={activeDeployment ? 'success' : 'neutral'}>
            Active: {activeDeployment?.active_version_label || activeDeployment?.active_version_id || 'Not reported'}
          </Badge>
        </header>
        {!loading && deploymentRequests.length === 0 ? (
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
                  <th>Decision</th>
                </tr>
              </thead>
              <tbody>
                {deploymentRequests.map((r) => {
                  const verdict = String(r.release_verdict || 'Not reported');
                  return (
                    <tr key={r.request_id}>
                      <td><code>{r.request_id}</code></td>
                      <td><strong>{r.candidate_version_label || r.candidate_version_id}</strong></td>
                      <td><code>{r.evaluation_id || 'N/A'}</code></td>
                      <td><Badge tone={statusClass(verdict)}>{verdict}</Badge></td>
                      <td><Badge tone={statusClass(r.status)}>{r.promoted ? 'PROMOTED' : (verdict === 'ALLOW' ? 'ELIGIBLE' : r.status)}</Badge></td>
                      <td>{r.current_active_version_label || r.current_active_version_id}</td>
                      <td>
                        {r.decided_at && <time dateTime={r.decided_at}>{new Date(r.decided_at).toLocaleString()}</time>}
                        <div>{publicText(r.decision_reason) || 'No reason reported'}</div>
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
                    <td><code>{r.execution_mode || 'Not reported'}</code></td>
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
        {!loading && auditLogs.length === 0 ? (
          <EmptyState title="No deployment controller events yet">Trigger Evaluate &amp; Deploy from AgentStudio.</EmptyState>
        ) : (
          <ol className="audit-timeline" aria-label="Deployment audit events">
            {auditLogs.map(log => (
              <li key={log.audit_id}>
                <div><Badge tone={statusClass(log.release_verdict || log.action)}>{log.action}</Badge>{log.created_at && <time dateTime={log.created_at}>{new Date(log.created_at).toLocaleString()}</time>}</div>
                <p>{publicText(log.reason) || 'No reason reported'}</p>
                <dl className="audit-metadata">
                  {log.evaluation_id && <div><dt>Evaluation</dt><dd>{log.evaluation_id}</dd></div>}
                  {log.environment && <div><dt>Environment</dt><dd>{log.environment}</dd></div>}
                  {log.candidate_version_id && <div><dt>Candidate</dt><dd>{log.candidate_version_id}</dd></div>}
                  {log.resulting_active_version_id && <div><dt>Active version</dt><dd>{log.resulting_active_version_id}</dd></div>}
                </dl>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
