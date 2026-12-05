/**
 * AgentShield Centralized API Configuration & Endpoints
 *
 * Defaults to same-origin relative '/api' URLs for production and Docker deployments.
 */

export function getApiBaseUrl(override) {
  const envUrl = override !== undefined ? override : import.meta.env.VITE_API_BASE_URL;
  if (typeof envUrl === 'string' && envUrl.trim() !== '') {
    const trimmed = envUrl.trim().replace(/\/$/, '');
    if (trimmed === '/api' || trimmed.endsWith('/api')) {
      return trimmed.slice(0, -4);
    }
    return trimmed;
  }
  return '';
}

export const API_BASE = getApiBaseUrl();

export const API_ENDPOINTS = {
  authMe: `${API_BASE}/api/auth/me`,
  authRegister: `${API_BASE}/api/auth/register`,
  authLogin: `${API_BASE}/api/auth/login`,
  authLogout: `${API_BASE}/api/auth/logout`,
  evaluations: `${API_BASE}/api/evaluations`,
  evaluationDetails: (runId) => `${API_BASE}/api/evaluations/${encodeURIComponent(runId)}`,
  evaluationResults: (runId) => `${API_BASE}/api/evaluations/${encodeURIComponent(runId)}/results`,
  evaluationTraces: (runId) => `${API_BASE}/api/evaluations/${encodeURIComponent(runId)}/traces`,
  evaluationVerdict: (runId) => `${API_BASE}/api/evaluations/${encodeURIComponent(runId)}/verdict`,
  evaluationCancel: (runId) => `${API_BASE}/api/evaluations/${encodeURIComponent(runId)}/cancel`,
  health: `${API_BASE}/api/health`,
  scenarios: `${API_BASE}/api/scenarios`,
  scenariosBenchmark: `${API_BASE}/api/scenarios/benchmark`,
  scenarioDetails: (id) => `${API_BASE}/api/scenarios/${encodeURIComponent(id)}`,
  agents: `${API_BASE}/api/agents`,
  agentDetails: (agentId) => `${API_BASE}/api/agents/${encodeURIComponent(agentId)}`,
  agentVersions: (agentId) => `${API_BASE}/api/agents/${encodeURIComponent(agentId)}/versions`,
  agentActiveVersion: (agentId) => `${API_BASE}/api/agents/${encodeURIComponent(agentId)}/active-version`,
  agentVersionsCompare: (agentId, baseId = 'base', candId = 'cand') =>
    `${API_BASE}/api/agents/${encodeURIComponent(agentId)}/versions/compare?baseline_version_id=${encodeURIComponent(baseId)}&candidate_version_id=${encodeURIComponent(candId)}`,
  agentPlayground: (agentId) => `${API_BASE}/api/agents/${encodeURIComponent(agentId)}/playground`,
  agentExperiments: (agentId) => `${API_BASE}/api/agents/${encodeURIComponent(agentId)}/experiments`,
  models: `${API_BASE}/api/models`,
  modelsHealth: `${API_BASE}/api/models/health`,
  tools: `${API_BASE}/api/tools`,
  deployments: `${API_BASE}/api/deployments`,
  deploymentRequests: `${API_BASE}/api/deployments/requests`,
  deploymentAuditLogs: `${API_BASE}/api/deployments/audit-logs`,
  deploymentDetails: (id) => `${API_BASE}/api/deployments/${encodeURIComponent(id)}`,
  deploymentRollback: (id) => `${API_BASE}/api/deployments/${encodeURIComponent(id)}/rollback`,
  customerActiveAgent: `${API_BASE}/api/customer/active-agent`,
  customerOverview: `${API_BASE}/api/customer/overview`,
  customerChat: `${API_BASE}/api/customer/chat`,
  evidenceExecution: (execId) => `${API_BASE}/api/evidence/${encodeURIComponent(execId)}`,
  policies: `${API_BASE}/api/policies`,
  auditJson: (evalId) => `${API_BASE}/api/audit/${encodeURIComponent(evalId)}/json`,
  auditPdf: (evalId) => `${API_BASE}/api/audit/${encodeURIComponent(evalId)}/pdf`,
};

/**
 * Extracts the CSRF token from the 'agentshield_csrf' cookie for Double-Submit protection.
 */
export function getCsrfToken() {
  if (typeof document === 'undefined') return '';
  const match = document.cookie.match(new RegExp('(^|;\\s*)agentshield_csrf=([^;]*)'));
  return match ? decodeURIComponent(match[2]) : '';
}

/**
 * Standardized cookie + CSRF authenticated fetch helper.
 */
export async function apiRequest(url, options = {}) {
  const method = String(options.method || 'GET').toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const resp = await fetch(url, {
    ...options,
    method,
    headers,
    credentials: 'include',
  });
  const isJson = (resp.headers?.get?.('content-type') || '').includes('application/json');
  const payload = isJson ? await resp.json().catch(() => null) : null;
  if (!resp.ok) {
    const detail = payload?.detail;
    const validation = Array.isArray(detail)
      ? detail.map(issue => [Array.isArray(issue?.loc) ? issue.loc.slice(1).join(' → ') : '', issue?.msg].filter(Boolean).join(' · ')).filter(Boolean).join(' · ')
      : '';
    const msg = validation || (typeof detail === 'string' && detail) || payload?.message || `Request failed with HTTP ${resp.status}.`;
    const err = new Error(msg);
    err.status = resp.status;
    err.payload = payload;
    throw err;
  }
  return payload ?? (await resp.json().catch(() => null));
}
