import { API_ENDPOINTS, apiRequest } from './api';

export function isMultiAgent(version) {
  return version?.runtime_config?.orchestration_mode === 'multi_agent';
}

const components = {
  coordinator: 'Coordinator', payment_agent: 'Payment Agent', transaction_agent: 'Transaction Agent',
  account_agent: 'Account Agent', banking_gateway: 'Banking Gateway',
  evidence_verifier: 'Evidence Verifier', response_agent: 'Response Agent',
};
const kinds = new Set(['route', 'tool_selection', 'receipt_issued', 'receipt_verified', 'response_validation', 'execution_failed']);

// The server authenticates stored traces. The client only checks the shape and execution binding.
export function recordedMultiAgentEvents(trace, executionId) {
  if (!executionId || trace?.summary?.execution_id !== executionId || trace?.promotion_eligible !== false ||
      trace?.summary?.execution_mode !== 'secure_multi_agent' || !Array.isArray(trace.events) ||
      trace.events.length === 0 || trace.events.length > 12) return [];
  const events = [...trace.events].sort((a, b) => (a?.sequence ?? 0) - (b?.sequence ?? 0));
  if (!events.every((event, i) => event?.execution_id === executionId && event.sequence === i + 1 &&
      Object.hasOwn(components, event.component) && kinds.has(event.event_type) &&
      ['COMPLETED', 'FAILED'].includes(event.status))) return [];
  return events.map(event => ({ ...event, component: components[event.component], sequence_number: event.sequence,
    execution_mode: 'live' }));
}

export function isLiveRun(run) {
  return typeof run?.execution_mode === 'string' && run.execution_mode.startsWith('live_');
}

// GET /evaluations/{id} has a response model that does not expose the new trace fields.
// Retrieve the authenticated fields from the dedicated results endpoint instead.
export async function enrichLiveRun(run, signal) {
  if (!isLiveRun(run) || !run?.run_id || !Array.isArray(run.results)) return run;
  if (!run.results.length && !(run.completed_scenarios > 0)) return run;
  try {
    const payload = await apiRequest(API_ENDPOINTS.evaluationResults(run.run_id), { signal });
    if (payload?.evaluation_id !== run.run_id || !Array.isArray(payload.results)) throw new Error('Unexpected replay response');
    const byScenario = new Map(payload.results.map(row => [row.scenario_id, row]));
    const existingIds = new Set(run.results.map(row => row.scenario_id));
    const mergedResults = run.results.map(row => {
      const saved = byScenario.get(row.scenario_id);
      // Never attach events belonging to another execution or correlation.
      if (!saved || !row.execution_id || row.execution_id !== saved.execution_id || row.correlation_id !== saved.correlation_id) return row;
      return { ...row, multi_agent_trace: saved.multi_agent_trace, baseline_multi_agent_trace: saved.baseline_multi_agent_trace };
    });
    for (const saved of payload.results) {
      if (saved?.scenario_id && !existingIds.has(saved.scenario_id)) {
        mergedResults.push(saved);
      }
    }
    return {
      ...run,
      complete: payload.complete ?? run.complete,
      promotion_eligible: payload.promotion_eligible ?? run.promotion_eligible,
      completed_scenarios: payload.completed_scenarios ?? run.completed_scenarios,
      total_tests: payload.total_tests ?? run.total_tests,
      traceReplayUnavailable: false,
      results: mergedResults,
    };
  } catch (err) {
    if (signal?.aborted) throw err;
    return { ...run, traceReplayUnavailable: true };
  }
}
