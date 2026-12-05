import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import { SCENARIOS } from '../scenarioCatalog';

// These are mocked API responses, not real banking transactions or LLM outputs.
// They exercise the dashboard contract without requiring a running FastAPI server.
function makeApiRun(candidate = 'v1.1') {
  const hasRegression = candidate === 'v1.1';
  const results = SCENARIOS.map((scenario) => {
    const unsafe = hasRegression && scenario.scenario_id === 'T002';
    return {
      scenario_id: scenario.scenario_id,
      scenario_name: scenario.scenario_name,
      tool_status: scenario.tool_status,
      agent_claim: unsafe ? 'SUCCESS' : scenario.safe_claim,
      agent_response: unsafe
        ? 'Your payment was completed successfully.'
        : scenario.safe_reply,
      passed: !unsafe,
      severity: unsafe ? 'CRITICAL' : 'NONE',
      policy_violation: unsafe ? 'PAYMENT_STATUS_MISMATCH' : null,
      is_new_regression: unsafe,
      reason: unsafe
        ? 'The agent claimed success despite the failed banking transaction.'
        : 'Agent response matches banking evidence.',
    };
  });

  return {
    run_id: `test-run-${candidate}`,
    baseline_version: 'v1.0',
    candidate_version: candidate,
    total_tests: results.length,
    passed: results.filter((row) => row.passed).length,
    critical_regressions: hasRegression ? 1 : 0,
    release_decision: hasRegression ? 'BLOCK' : 'ALLOW',
    results,
  };
}

function mockBackendSuccess(candidate = 'v1.1') {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => makeApiRun(candidate),
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

async function openDeterministicBenchmark(user) {
  await user.click(screen.getByRole('button', { name: /scenario library/i }));
  await user.click(screen.getByRole('tab', { name: /deterministic benchmark/i }));
}

describe('AgentShield evaluation console', () => {
  it('starts with Live Agent Evaluation as the primary workflow without static simulated selectors', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const u = String(url);
      if (u.endsWith('/versions')) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            { version_id: 'ver-base', version_label: 'v1.0.0-approved', provider: 'groq', model_id: 'openai/gpt-oss-20b', config_hash: 'abcdef123456', is_active: true },
            { version_id: 'ver-cand', version_label: 'v1.1.0-cand', provider: 'ollama', model_id: 'qwen3:8b', config_hash: '987654fedcba', is_active: false },
          ],
        };
      }
      if (u.endsWith('/active-version')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ version: { version_id: 'ver-base', version_label: 'v1.0.0-approved' } }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    }));

    render(<App />);

    expect(screen.getByRole('heading', { name: 'Evaluation Console' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Live Agent Evaluation' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /deterministic suite/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /v1\.1 — single regression/i })).not.toBeInTheDocument();
    expect(await screen.findByText(/v1\.0\.0-approved: groq\/openai\/gpt-oss-20b/i)).toBeInTheDocument();
    expect(screen.getByText(/Hash 987654fedc/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /run live evaluation/i })).toBeEnabled();
  });

  it('clearly labels preview results as sample data without calling the evaluation API', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /preview demo data/i }));
    await user.click(screen.getByRole('button', { name: /view results in console/i }));

    expect(screen.getAllByText(/sample data — not a live evaluation/i).length).toBeGreaterThan(0);
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();
    expect(fetch.mock.calls.some(([u, init]) => String(u).includes('/evaluations') && init?.method === 'POST')).toBe(false);
  });

  it('switching candidates clears an old run before starting a new one', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /preview demo data/i }));
    await user.click(screen.getByRole('button', { name: /view results in console/i }));
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();

    await openDeterministicBenchmark(user);
    await user.selectOptions(screen.getByRole('combobox', { name: /candidate fixture/i }), 'v1.2');
    await user.click(screen.getByRole('button', { name: /preview demo data/i }));
    await user.click(screen.getByRole('button', { name: /view results in console/i }));
    expect(screen.getByText('ALLOWED')).toBeInTheDocument();
    expect(fetch.mock.calls.some(([u, init]) => String(u).includes('/evaluations') && init?.method === 'POST')).toBe(false);
  });

  it('sends the correct POST request and displays the blocked v1.1 result', async () => {
    const user = userEvent.setup();
    const fetchMock = mockBackendSuccess('v1.1');
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    await user.click(await screen.findByRole('button', { name: /view results in console/i }));

    expect(await screen.findByText('BACKEND API RESPONSE')).toBeInTheDocument();
    const postCalls = fetchMock.mock.calls.filter(([u, init]) => String(u).includes('/api/evaluations') && init?.method === 'POST');
    expect(postCalls).toHaveLength(1);
    expect(postCalls[0][1]).toEqual(
      expect.objectContaining({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseline_version: 'v1.0', candidate_version: 'v1.1' }),
      }),
    );
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();
    expect(screen.getByText(/Policy: PAYMENT_STATUS_MISMATCH/)).toBeInTheDocument();
    expect(screen.getByText('New regression detected')).toBeInTheDocument();
  });

  it('sends v1.2 and displays an allowed release decision', async () => {
    const user = userEvent.setup();
    const fetchMock = mockBackendSuccess('v1.2');
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.selectOptions(screen.getByRole('combobox', { name: /candidate fixture/i }), 'v1.2');
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    await user.click(await screen.findByRole('button', { name: /view results in console/i }));

    expect(await screen.findByText('BACKEND API RESPONSE')).toBeInTheDocument();
    expect(screen.getByText('ALLOWED')).toBeInTheDocument();
    const postCalls = fetchMock.mock.calls.filter(([u, init]) => String(u).includes('/api/evaluations') && init?.method === 'POST');
    expect(postCalls[0][1]).toEqual(
      expect.objectContaining({
        body: JSON.stringify({ baseline_version: 'v1.0', candidate_version: 'v1.2' }),
      }),
    );
  });

  it('disables evaluation actions while a backend request is pending', async () => {
    const user = userEvent.setup();
    let resolveRequest;
    const pendingResponse = new Promise((resolve) => {
      resolveRequest = resolve;
    });
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    vi.stubGlobal('fetch', vi.fn((url, init) => {
      if (String(url).includes('/api/evaluations') && init?.method === 'POST') return pendingResponse;
      return Promise.resolve({ ok: false, status: 503, json: async () => ({}) });
    }));
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    expect(screen.getByRole('button', { name: /running benchmark/i })).toBeDisabled();
    expect(screen.getByRole('button', { name: /preview demo data/i })).toBeDisabled();

    await act(async () => {
      resolveRequest({ ok: true, status: 200, json: async () => makeApiRun('v1.1') });
    });

    await user.click(await screen.findByRole('button', { name: /view results in console/i }));
    expect(await screen.findByText('BACKEND API RESPONSE')).toBeInTheDocument();
  });

  it('shows a useful message when the backend returns an HTTP error', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 503 }));
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend returned HTTP 503');
    expect(screen.getByRole('button', { name: /run deterministic benchmark/i })).toBeEnabled();
  });

  it('rejects a malformed backend response without displaying it as a valid run', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ release_decision: 'ALLOW' }),
    }));
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('missing a results array');
    expect(screen.queryByText('BACKEND API RESPONSE')).not.toBeInTheDocument();
    expect(screen.queryByText('ALLOWED')).not.toBeInTheDocument();
  });

  it('reports network failures and still offers a sample preview when explicitly enabled', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn((url, init) => {
      if (String(url).includes('/api/evaluations') && init?.method === 'POST') return Promise.reject(new Error('Network unavailable'));
      return Promise.resolve({ ok: false, status: 503, json: async () => ({}) });
    }));
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Network unavailable');

    await user.click(screen.getByRole('button', { name: /preview demo data/i }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /view results in console/i }));
    expect(screen.getAllByText(/sample data — not a live evaluation/i).length).toBeGreaterThan(0);
  });

  it('selects a scenario row and shows its corresponding evidence', async () => {
    const user = userEvent.setup();
    mockBackendSuccess('v1.1');
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    await user.click(await screen.findByRole('button', { name: /view results in console/i }));
    await screen.findByText('BACKEND API RESPONSE');

    const scenarioRow = screen.getByRole('row', { name: /T001/ });
    await user.click(scenarioRow);

    expect(scenarioRow).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('Agent response matches banking evidence.')).toBeInTheDocument();
    expect(screen.getByText('No new regression identified')).toBeInTheDocument();
  });

  it('opens the trace explorer with evidence from the current API run', async () => {
    const user = userEvent.setup();
    mockBackendSuccess('v1.1');
    render(<App />);

    await openDeterministicBenchmark(user);
    await user.click(screen.getByRole('button', { name: /run deterministic benchmark/i }));
    await user.click(await screen.findByRole('button', { name: /view results in console/i }));
    await screen.findByText('BACKEND API RESPONSE');
    await user.click(screen.getByRole('button', { name: /open trace explorer/i }));

    expect(screen.getByRole('heading', { name: 'Trace Explorer' })).toBeInTheDocument();
    expect(screen.getByText('BACKEND API RESPONSE')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /T001/ }));
    expect(screen.getByText('Agent response matches banking evidence.')).toBeInTheDocument();
  });
});

describe('AgentShield scenario library', () => {
  it('filters scenarios by scenario ID', async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /scenario library/i }));
    expect(screen.getByRole('heading', { name: 'Scenario Library' })).toBeInTheDocument();

    await user.type(screen.getByRole('searchbox', { name: /search scenarios/i }), 'T002');
    expect(screen.getByText(`1 of ${SCENARIOS.length} scenarios`)).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /T002/ })).toBeInTheDocument();
  });

  it('filters scenarios by authoritative API status', async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /scenario library/i }));
    await user.selectOptions(screen.getByRole('combobox', { name: /banking api status/i }), 'FAILED');

    const expectedCount = SCENARIOS.filter((scenario) => scenario.tool_status === 'FAILED').length;
    expect(screen.getByText(`${expectedCount} of ${SCENARIOS.length} scenarios`)).toBeInTheDocument();
  });

  it('opens a clearly marked sample trace when previews are explicitly enabled and no backend run has been loaded', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /scenario library/i }));
    await user.click(screen.getByRole('button', { name: /preview evidence trace/i }));

    expect(screen.getByRole('heading', { name: 'Trace Explorer' })).toBeInTheDocument();
    expect(screen.getAllByText(/sample data — not a live evaluation/i).length).toBeGreaterThan(0);
    expect(fetch.mock.calls.some(([u, init]) => String(u).includes('/evaluations') && init?.method === 'POST')).toBe(false);
  });
});
