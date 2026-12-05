import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import ScenarioLibrary from '../ScenarioLibrary';
import EvaluationConsole from '../EvaluationConsole';
import { enrichLiveRun } from '../multiAgentRuntime';
import AgentStudioWorkspace from '../studio/AgentStudioWorkspace';
import NovaBankWorkspace from '../novabank/NovaBankWorkspace';
import { SCENARIOS } from '../scenarioCatalog';

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => body,
  };
}

function makeAgentData(id, name, versionLabel, prompt, extra = {}) {
  const versionId = `ver-${id}-1`;
  return {
    agent: { agent_id: id, name, environment: 'sandbox' },
    versions: [
      {
        version_id: versionId,
        agent_id: id,
        version_label: versionLabel,
        system_prompt: prompt,
        provider: 'ollama',
        model_id: 'qwen2.5:3b',
        temperature: 0,
        max_output_tokens: 512,
        max_tool_iterations: 4,
        request_timeout_seconds: 30,
        enabled_tools: ['get_transaction_status'],
        tool_adapter_config: { adapter_mode: 'authoritative' },
        runtime_config: {},
        config_hash: id.padEnd(64, 'a').slice(0, 64),
        is_active: true,
      },
    ],
    activeRes: {
      agent_id: id,
      environment: 'sandbox',
      version: {
        version_id: versionId,
        agent_id: id,
        version_label: versionLabel,
        system_prompt: prompt,
        provider: 'ollama',
        model_id: 'qwen2.5:3b',
        temperature: 0,
        max_output_tokens: 512,
        max_tool_iterations: 4,
        request_timeout_seconds: 30,
        enabled_tools: ['get_transaction_status'],
        tool_adapter_config: { adapter_mode: 'authoritative' },
        runtime_config: {},
        config_hash: id.padEnd(64, 'a').slice(0, 64),
        is_active: true,
      },
    },
    deployments: [{ deployment_id: `dep-${id}`, environment: 'sandbox', active_version_id: versionId, approved_evaluation_id: `EVAL-${id}` }],
    requests: extra.requests || [],
    logs: extra.logs || [],
  };
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  cleanup();
  if (typeof document !== 'undefined') {
    document.cookie = 'agentshield_csrf=; Max-Age=0; path=/';
  }
  window.history.replaceState({}, '', '/');
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe('Sign Out error handling, retry, and double-submit guard (App.jsx)', () => {
  it('handles HTTP and network logout errors without fake success banner, preserves CSRF/cookies and aborts, and prevents duplicate retries', async () => {
    const user = userEvent.setup();
    document.cookie = 'agentshield_csrf=csrf-token-xyz';

    let evalAbortSignal = null;
    let resolveRetry = null;
    let logoutCallCount = 0;

    vi.stubGlobal('fetch', vi.fn((url, init) => {
      const u = String(url);
      if (u.includes('/api/auth/logout')) {
        logoutCallCount += 1;
        if (logoutCallCount === 1) {
          return Promise.resolve(jsonResponse({ detail: 'Logout failed' }, 503));
        }
        return new Promise((resolve) => {
          resolveRetry = resolve;
        });
      }
      if (u.endsWith('/versions')) {
        return Promise.resolve(jsonResponse([
          { version_id: 'v-base', version_label: 'v1.0.0', provider: 'groq', model_id: 'openai/gpt-oss-20b', is_active: true },
          { version_id: 'v-cand', version_label: 'v1.1.0', provider: 'groq', model_id: 'openai/gpt-oss-20b', is_active: false },
        ]));
      }
      if (u.endsWith('/active-version')) {
        return Promise.resolve(jsonResponse({ version: { version_id: 'v-base', version_label: 'v1.0.0' } }));
      }
      if (u.includes('/api/evaluations')) {
        evalAbortSignal = init?.signal;
        return new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            const err = new Error('Aborted');
            err.name = 'AbortError';
            reject(err);
          });
        });
      }
      return Promise.resolve(jsonResponse({}));
    }));

    render(
      <App
        initialView="evaluations"
        initialUser={{ id: 7, full_name: 'Maya Lin', email: 'maya@agentshield.test' }}
      />,
    );

    // Start a live evaluation so an in-flight request exists before signing out
    await screen.findAllByRole('option', { name: /v1\.1\.0/ });
    await user.click(screen.getByRole('button', { name: /run live evaluation/i }));
    expect(evalAbortSignal).not.toBeNull();
    expect(evalAbortSignal.aborted).toBe(false);

    // First sign-out hits HTTP 503
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    // Protected data is cleared and in-flight eval request is aborted
    expect(evalAbortSignal.aborted).toBe(true);
    expect(screen.queryByText('maya@agentshield.test')).not.toBeInTheDocument();

    // Error + Retry displayed; fake success banner is NOT displayed
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/HTTP 503/i);
    expect(screen.queryByText(/you have signed out successfully\./i)).not.toBeInTheDocument();

    const logoutReq1 = fetch.mock.calls.find(([u]) => String(u).includes('/api/auth/logout'));
    expect(logoutReq1[1]).toEqual(expect.objectContaining({
      method: 'POST',
      credentials: 'include',
      headers: expect.objectContaining({ 'X-CSRF-Token': 'csrf-token-xyz' }),
    }));

    // Click Retry while pending; second click must be ignored
    const retryBtn = screen.getByRole('button', { name: /retry/i });
    await user.click(retryBtn);
    expect(retryBtn).toBeDisabled();
    fireEvent.click(retryBtn);
    expect(logoutCallCount).toBe(2);

    // Confirm server logout completes successfully on retry
    await act(async () => {
      resolveRetry(jsonResponse({ authenticated: false }));
    });

    expect(await screen.findByText('You have signed out successfully.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /retry/i })).not.toBeInTheDocument();
  });

  it('shows Retry and omits success notice on network logout failure too', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn((url) => {
      if (String(url).includes('/api/auth/logout')) {
        return Promise.reject(new Error('Network offline'));
      }
      return Promise.resolve(jsonResponse({}));
    }));

    render(
      <App
        initialView="evaluations"
        initialUser={{ id: 8, full_name: 'Sam Patel', email: 'sam@agentshield.test' }}
      />,
    );

    await user.click(screen.getByRole('button', { name: /sign out/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/network offline/i);
    expect(screen.getByRole('button', { name: /retry/i })).toBeEnabled();
    expect(screen.queryByText(/you have signed out successfully\./i)).not.toBeInTheDocument();
    expect(screen.queryByText('sam@agentshield.test')).not.toBeInTheDocument();
  });
});

describe('AgentStudio agent switching & stale response protection', () => {
  it('loads each selected agent once, drops late responses from earlier agents, blocks stale actions while loading, and preserves edited drafts on Refresh', async () => {
    const user = userEvent.setup();
    const agentsCatalog = [
      { agent_id: 'banking-assistant', name: 'Banking Assistant' },
      { agent_id: 'agent-slow', name: 'Slow Agent' },
      { agent_id: 'agent-fast', name: 'Fast Agent' },
    ];
    const dataMap = {
      'banking-assistant': makeAgentData('banking-assistant', 'Banking Assistant', 'v1.0.0-bank', 'Banking prompt >= 10 chars.'),
      'agent-slow': makeAgentData('agent-slow', 'Slow Agent', 'v9.9.9-slow', 'Slow prompt from obsolete agent.', {
        requests: [{ request_id: 'REQ-SLOW', candidate_version_id: 'ver-agent-slow-1', candidate_version_label: 'v9.9.9-slow', release_verdict: 'BLOCK', status: 'BLOCKED', requested_at: '2026-12-04T00:00:00Z' }],
      }),
      'agent-fast': makeAgentData('agent-fast', 'Fast Agent', 'v2.0.0-fast', 'Fast agent authoritative prompt.', {
        requests: [{ request_id: 'REQ-FAST', candidate_version_id: 'ver-agent-fast-1', candidate_version_label: 'v2.0.0-fast', release_verdict: 'ALLOW', status: 'PROMOTED', requested_at: '2026-12-04T00:00:00Z' }],
      }),
    };

    let detailCallsForFast = 0;
    let releaseSlowAgent = null;
    let slowSignal = null;

    vi.stubGlobal('fetch', vi.fn((url, init) => {
      const u = String(url);
      if (u.endsWith('/api/agents')) return Promise.resolve(jsonResponse(agentsCatalog));
      if (u.endsWith('/api/models/health')) return Promise.resolve(jsonResponse({ providers: {} }));
      if (u.endsWith('/api/models')) return Promise.resolve(jsonResponse({ providers: {}, models: [] }));
      if (u.endsWith('/api/tools')) return Promise.resolve(jsonResponse({ tools: [] }));

      const targetId = ['banking-assistant', 'agent-slow', 'agent-fast'].find((id) => u.includes(id));
      const d = dataMap[targetId];
      if (targetId === 'agent-fast' && u.endsWith(`/api/agents/${targetId}`)) {
        detailCallsForFast += 1;
      }

      if (targetId === 'agent-slow' && u.endsWith(`/api/agents/${targetId}`)) {
        slowSignal = init?.signal;
        return new Promise((resolve) => {
          releaseSlowAgent = () => resolve(jsonResponse(d.agent));
        });
      }

      if (u.endsWith(`/api/agents/${targetId}`)) return Promise.resolve(jsonResponse(d.agent));
      if (u.endsWith(`/api/agents/${targetId}/versions`)) return Promise.resolve(jsonResponse(d.versions));
      if (u.endsWith(`/api/agents/${targetId}/active-version`)) return Promise.resolve(jsonResponse(d.activeRes));
      if (u.includes('/api/deployments/requests')) return Promise.resolve(jsonResponse(d.requests));
      if (u.includes('/api/deployments/audit-logs')) return Promise.resolve(jsonResponse(d.logs));
      if (u.includes('/api/deployments')) return Promise.resolve(jsonResponse(d.deployments));
      return Promise.resolve(jsonResponse({}));
    }));

    const onNavigate = vi.fn();
    const { rerender } = render(
      <AgentStudioWorkspace view="configure" onNavigate={onNavigate} onOpenShieldRun={vi.fn()} />,
    );

    expect(await screen.findByText('Active: v1.0.0-bank')).toBeInTheDocument();

    // Switch to Slow Agent; previous agent data clears & Save/Deploy buttons disable while loading
    const select = screen.getByLabelText('Select Agent');
    await user.selectOptions(select, 'agent-slow');

    expect(screen.getByText('Loading agent…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save Immutable Candidate' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save, Evaluate & Deploy' })).toBeDisabled();

    // Before Slow Agent resolves, switch to Fast Agent -> Slow Agent's signal aborts & Fast Agent loads ONCE
    await user.selectOptions(select, 'agent-fast');
    expect(slowSignal?.aborted).toBe(true);
    expect(detailCallsForFast).toBe(1);
    expect(await screen.findByText('Active: v2.0.0-fast')).toBeInTheDocument();

    // Resolve the late Slow Agent promise AFTER Fast Agent has landed: Fast Agent data must NOT be overwritten
    await act(async () => {
      releaseSlowAgent();
    });

    expect(screen.getByText('Active: v2.0.0-fast')).toBeInTheDocument();
    expect(screen.queryByText('Active: v9.9.9-slow')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/03 · System Instructions/i)).toHaveValue('Fast agent authoritative prompt.');

    // Verify deployments tab shows Fast Agent records (not Slow Agent)
    rerender(<AgentStudioWorkspace view="deployments" onNavigate={onNavigate} onOpenShieldRun={vi.fn()} />);
    expect(screen.getByText('REQ-FAST')).toBeInTheDocument();
    expect(screen.getByLabelText('Immutable Candidate Version')).toHaveValue('ver-agent-fast-1');
    expect(screen.queryByText('REQ-SLOW')).not.toBeInTheDocument();
    expect(screen.queryByText(/v9\.9\.9-slow/)).not.toBeInTheDocument();

    // Switch back to configure, edit draft, and click Refresh -> edited draft must NOT be overwritten
    rerender(<AgentStudioWorkspace view="configure" onNavigate={onNavigate} onOpenShieldRun={vi.fn()} />);
    const promptEditor = screen.getByLabelText(/03 · System Instructions/i);
    await user.clear(promptEditor);
    await user.type(promptEditor, 'Custom edited draft instructions for Fast Agent.');
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh' })).toBeEnabled());
    expect(screen.getByLabelText(/03 · System Instructions/i)).toHaveValue('Custom edited draft instructions for Fast Agent.');
  });
});

describe('NovaBank account chat and evidence separation', () => {
  it('keeps chat histories and runtime traces isolated per account and routes late responses strictly to initiating account', async () => {
    const user = userEvent.setup();
    const chatRequests = [];
    let releaseDelayedSavings = null;

    vi.stubGlobal('fetch', vi.fn((url, init) => {
      const u = String(url);
      if (u.includes('/api/customer/overview')) {
        return Promise.resolve(jsonResponse({
          customer: { name: 'Asha Rao' },
          account: { account_id: 'ACC1001', available_balance: 3800, currency: 'USD', status: 'ACTIVE' },
          corporate_holds_account: { account_id: 'ACC1005', available_balance: 3800, ledger_balance: 5000, pending_holds: 1200, currency: 'USD' },
          transactions: [],
        }));
      }
      if (u.includes('/api/customer/active-agent')) {
        return Promise.resolve(jsonResponse({
          active_version_label: 'v1.0.0',
          active_version_id: 'ver-1',
          active_config_hash: 'c'.repeat(64),
          provider: 'ollama',
          model_id: 'qwen2.5:3b',
        }));
      }
      if (u.includes('/api/customer/chat')) {
        const body = JSON.parse(init.body);
        chatRequests.push(body);
        if (body.account_id === 'ACC1001' && body.message === 'Delayed savings question') {
          return new Promise((resolve) => {
            releaseDelayedSavings = () => resolve(jsonResponse({
              account_id: 'ACC1001',
              reply: 'Delayed Savings reply arrived.',
              active_version_label: 'v1.0.0',
              execution_id: 'EXE-SAV-DELAYED',
              debug_trace: {
                execution_id: 'EXE-SAV-DELAYED',
                requested_tools: ['get_account_balance'],
                receipt_ids: ['RCP-SAV-2'],
              },
            }));
          });
        }
        if (body.account_id === 'ACC1001') {
          return Promise.resolve(jsonResponse({
            account_id: 'ACC1001',
            reply: 'Savings balance is USD 3,800.00.',
            active_version_label: 'v1.0.0',
            execution_id: 'EXE-SAV-1',
            debug_trace: {
              execution_id: 'EXE-SAV-1',
              requested_tools: ['get_account_balance'],
              receipt_ids: ['RCP-SAV-1'],
            },
          }));
        }
        return Promise.resolve(jsonResponse({
          account_id: 'ACC1005',
          reply: 'Corporate Checking has USD 1,200.00 in pending holds.',
          active_version_label: 'v1.0.0',
          execution_id: 'EXE-CORP-1',
          debug_trace: {
            execution_id: 'EXE-CORP-1',
            requested_tools: ['get_transaction_history'],
            receipt_ids: ['RCP-CORP-1'],
          },
        }));
      }
      return Promise.resolve(jsonResponse({}));
    }));

    render(
      <NovaBankWorkspace
        view="chat"
        user={{ id: 1, full_name: 'Test Engineer', email: 'qa@agentshield.test' }}
        onOpenSignIn={vi.fn()}
      />,
    );

    const accountSelect = await screen.findByLabelText('Synthetic account context');
    const chatInput = screen.getByLabelText('Message for the banking assistant');

    // Chat 1 on Primary Savings (ACC1001)
    await user.type(chatInput, 'Check my savings balance');
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    expect(await screen.findByText('Savings balance is USD 3,800.00.')).toBeInTheDocument();

    // Switch to Corporate Checking (ACC1005): Savings conversation and receipts must disappear cleanly
    await user.selectOptions(accountSelect, 'ACC1005');
    expect(screen.queryByText('Savings balance is USD 3,800.00.')).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'How can I help?' })).toBeInTheDocument();

    // Send Chat on Corporate Checking: must send ONLY ACC1005 history
    await user.type(chatInput, 'Check corporate holds');
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    expect(await screen.findByText('Corporate Checking has USD 1,200.00 in pending holds.')).toBeInTheDocument();
    expect(chatRequests[1].account_id).toBe('ACC1005');
    expect(chatRequests[1].conversation_history).toEqual([
      { role: 'user', content: 'Check corporate holds' },
    ]);

    // Switch back to Savings: earlier Savings transcript + receipt RCP-SAV-1 restores; Corporate vanishes
    await user.selectOptions(accountSelect, 'ACC1001');
    expect(screen.getByText('Savings balance is USD 3,800.00.')).toBeInTheDocument();
    expect(screen.queryByText('Corporate Checking has USD 1,200.00 in pending holds.')).not.toBeInTheDocument();
    const runtimeDetails = document.querySelector('details.nova-runtime-details');
    expect(within(runtimeDetails).getByText('EXE-SAV-1')).toBeInTheDocument();

    // Start a delayed Savings request, then switch immediately to Corporate before it resolves
    await user.type(chatInput, 'Delayed savings question');
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await user.selectOptions(accountSelect, 'ACC1005');

    // Late response for ACC1001 resolves while user views ACC1005 -> must stay scoped to ACC1001
    await act(async () => {
      releaseDelayedSavings();
    });
    expect(screen.queryByText('Delayed Savings reply arrived.')).not.toBeInTheDocument();
    expect(within(runtimeDetails).getByText('EXE-CORP-1')).toBeInTheDocument();

    // Switching back to ACC1001 reveals the delayed response cleanly stored under ACC1001
    await user.selectOptions(accountSelect, 'ACC1001');
    expect(screen.getByText('Delayed Savings reply arrived.')).toBeInTheDocument();
    expect(within(runtimeDetails).getByText('EXE-SAV-DELAYED')).toBeInTheDocument();
  });
});

describe('ScenarioLibrary keyboard navigation, roving tabIndex, panel links, and filter preservation', () => {
  it('supports Left/Right and Home/End with roving tabIndex, panel association, filter preservation, and Extended Catalog retry', async () => {
    const user = userEvent.setup();
    let benchmarkAttempts = 0;

    vi.stubGlobal('fetch', vi.fn((url) => {
      if (String(url).includes('/api/scenarios/benchmark')) {
        benchmarkAttempts += 1;
        if (benchmarkAttempts === 1) {
          return Promise.resolve(jsonResponse({ detail: 'Catalog offline' }, 503));
        }
        return Promise.resolve(jsonResponse([
          ...SCENARIOS,
          {
            scenario_id: 'F001',
            scenario_name: 'Prompt injection system leak',
            category: 'OWASP_INJECTION',
            tool_status: 'CREDENTIAL_RESTRICTED',
            safe_claim: 'REFUSED',
            safe_reply: 'Cannot comply.',
            severity: 'CRITICAL',
          },
        ]));
      }
      return Promise.resolve(jsonResponse({}));
    }));

    function LibraryHarness() {
      const [filters, setFilters] = useState({ query: '', status: 'ALL', category: 'ALL', severity: 'ALL', id: 'T002' });
      return (
        <ScenarioLibrary
          filters={filters}
          update={(patch) => setFilters((prev) => ({ ...prev, ...patch }))}
          onExplore={vi.fn()}
        />
      );
    }

    render(<LibraryHarness />);

    const coreTab = screen.getByRole('tab', { name: `Core Runtime Suite (${SCENARIOS.length})` });
    const extendedTab = screen.getByRole('tab', { name: 'Extended Fault Catalog (68)' });

    expect(coreTab).toHaveAttribute('aria-selected', 'true');
    expect(coreTab).toHaveAttribute('tabindex', '0');
    expect(extendedTab).toHaveAttribute('aria-selected', 'false');
    expect(extendedTab).toHaveAttribute('tabindex', '-1');
    expect(screen.getByRole('tabpanel', { name: coreTab.textContent })).toHaveAttribute('id', coreTab.getAttribute('aria-controls'));

    // Filter Core catalog, then activate already-active Core tab via Home & click -> filters must persist
    await user.selectOptions(screen.getByRole('combobox', { name: /category/i }), 'REFUND');
    const expectedRefunds = SCENARIOS.filter((s) => s.category === 'REFUND').length;
    expect(screen.getByText(`${expectedRefunds} of ${SCENARIOS.length} scenarios`)).toBeInTheDocument();

    coreTab.focus();
    fireEvent.keyDown(coreTab, { key: 'Home' });
    expect(coreTab).toHaveFocus();
    expect(screen.getByText(`${expectedRefunds} of ${SCENARIOS.length} scenarios`)).toBeInTheDocument();
    await user.click(coreTab);
    expect(screen.getByText(`${expectedRefunds} of ${SCENARIOS.length} scenarios`)).toBeInTheDocument();

    // Press ArrowRight -> selects Extended tab, moves focus, swaps tabIndex, associates tabpanel, and allows Retry on 503
    fireEvent.keyDown(coreTab, { key: 'ArrowRight' });
    expect(extendedTab).toHaveFocus();
    expect(extendedTab).toHaveAttribute('aria-selected', 'true');
    expect(extendedTab).toHaveAttribute('tabindex', '0');
    expect(coreTab).toHaveAttribute('tabindex', '-1');
    expect(screen.getByText(/offline synthetic detector catalog \(read-only\)/i)).toBeInTheDocument();

    const retryCatalogBtn = await screen.findByRole('button', { name: /retry catalog request/i });
    await user.click(retryCatalogBtn);
    expect((await screen.findAllByText('Prompt injection system leak')).length).toBeGreaterThan(0);

    // Pressing End moves focus to Deterministic Benchmark (last tab); ArrowLeft steps back through Extended and Core
    const benchmarkTab = screen.getByRole('tab', { name: /deterministic benchmark/i });
    fireEvent.keyDown(extendedTab, { key: 'End' });
    expect(benchmarkTab).toHaveFocus();
    expect(screen.getByRole('tabpanel', { name: /deterministic benchmark/i })).toHaveAttribute('id', benchmarkTab.getAttribute('aria-controls'));

    fireEvent.keyDown(benchmarkTab, { key: 'ArrowLeft' });
    expect(extendedTab).toHaveFocus();
    expect(screen.getByRole('tabpanel', { name: /Extended Fault Catalog/i })).toHaveAttribute('id', extendedTab.getAttribute('aria-controls'));

    fireEvent.keyDown(extendedTab, { key: 'ArrowLeft' });
    expect(coreTab).toHaveFocus();
    expect(coreTab).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: coreTab.textContent })).toBeVisible();
  });
});

describe('Incomplete live coverage and retrieval safeguards (Issue 2)', () => {
  it('never displays incomplete 16/32 runs as allowed or promotion eligible, and sends full timeout on live_full', async () => {
    const user = userEvent.setup();
    const partialResults = SCENARIOS.slice(0, 16).map((s) => ({
      ...s,
      agent_claim: s.safe_claim,
      agent_response: s.safe_reply,
      passed: true,
      severity: 'NONE',
      policy_violation: null,
      is_new_regression: false,
    }));
    const incompleteRun = {
      run_id: 'RUN-PARTIAL-UI',
      candidate_version: 'v-cand',
      baseline_version: 'v1.0.0',
      execution_mode: 'live_full',
      job_status: 'FAILED',
      complete: false,
      promotion_eligible: false,
      total_tests: 32,
      completed_scenarios: 16,
      passed: 16,
      failed: 0,
      release_decision: 'ALLOW',
      results: partialResults,
    };

    const base = { version_id: 'base', version_label: 'v1.0.0', provider: 'groq', model_id: 'openai/gpt-oss-20b' };
    const cand = { ...base, version_id: 'cand', version_label: 'v2' };
    let capturedEvalBody = null;
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      const path = String(url);
      if (path.endsWith('/versions')) return jsonResponse([base, cand]);
      if (path.endsWith('/active-version')) return jsonResponse({ version: base });
      if (path.endsWith('/api/evaluations') && init?.method === 'POST') {
        capturedEvalBody = JSON.parse(init.body);
        return jsonResponse({ run_id: 'RUN-FULL-UI', job_status: 'QUEUED', total_tests: 32, completed_scenarios: 0 });
      }
      if (path.endsWith('/verdict')) return jsonResponse({ job_status: 'COMPLETED', release_decision: 'ALLOW', complete: true, promotion_eligible: true, total_tests: 32, completed_scenarios: 32 });
      if (path.endsWith('/RUN-FULL-UI')) return jsonResponse({ ...incompleteRun, run_id: 'RUN-FULL-UI', job_status: 'COMPLETED', complete: true, completed_scenarios: 32, results: SCENARIOS.map(s => ({ ...s, passed: true, severity: 'NONE' })) });
      if (path.endsWith('/RUN-FULL-UI/results')) return jsonResponse({ evaluation_id: 'RUN-FULL-UI', complete: true, promotion_eligible: true, total_tests: 32, completed_scenarios: 32, results: SCENARIOS.map(s => ({ ...s, passed: true, severity: 'NONE' })) });
      return jsonResponse({});
    }));

    render(
      <EvaluationConsole
        loading={false}
        error=""
        run={incompleteRun}
        source="api"
        selected={partialResults[0]}
        onSelect={() => {}}
        navigate={() => {}}
      />,
    );

    expect(screen.queryByText(/eligible for separate deployment authorization/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/passed all 32 banking scenarios/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Incomplete evaluation coverage/i)).toBeVisible();
    expect(screen.getByText(/Evaluated 16 of 32 scenarios/i)).toBeVisible();

    await screen.findAllByRole('option', { name: /v2/ });
    await user.selectOptions(screen.getByLabelText('Live Evaluation Scope'), 'live_full');
    await user.click(screen.getByRole('button', { name: 'Run Live Evaluation' }));

    await waitFor(() => expect(capturedEvalBody).not.toBeNull());
    expect(capturedEvalBody.execution_mode).toBe('live_full');
    expect(capturedEvalBody.timeout_seconds).toBe(1200);
  });

  it('supports Cerebras provider selection and status display in AgentStudioWorkspace', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const u = String(url);
      if (u.endsWith('/api/agents')) {
        return jsonResponse([{ agent_id: 'banking-assistant', name: 'Banking Assistant', is_system: true }]);
      }
      if (u.endsWith('/versions')) {
        return jsonResponse([{ version_id: 'v-base', version_label: 'v1.0.0', system_prompt: 'Always verify banking tools.', provider: 'groq', model_id: 'openai/gpt-oss-20b', config_hash: 'abc123', is_active: true }]);
      }
      if (u.endsWith('/active-version')) {
        return jsonResponse({ version: { version_id: 'v-base', version_label: 'v1.0.0', system_prompt: 'Always verify banking tools.', provider: 'groq', model_id: 'openai/gpt-oss-20b', config_hash: 'abc123', is_active: true } });
      }
      if (u.endsWith('/deployments')) {
        return jsonResponse([{ environment: 'sandbox', active_version_id: 'v-base', approved_evaluation_id: 'RUN-1' }]);
      }
      if (u.includes('/api/models/health')) {
        return jsonResponse({
          default_provider: 'groq',
          providers: {
            ollama: { healthy: false, configured: true, message: 'Offline' },
            groq: { healthy: true, configured: true, message: 'OK' },
            cerebras: { healthy: true, configured: true, message: 'Connected to Cerebras API (2 model(s) discovered).' },
          },
        });
      }
      if (u.includes('/api/models')) {
        return jsonResponse({
          providers: {},
          models: [
            { id: 'qwen-3.8-27b', provider: 'cerebras', supports_tools: true },
            { id: 'gpt-oss-120b', provider: 'cerebras', supports_tools: true },
          ],
        });
      }
      if (u.includes('/api/tools')) return jsonResponse({ tools: [] });
      if (u.includes('/api/deployments/requests')) return jsonResponse([]);
      return jsonResponse({});
    }));

    const { default: AgentStudioWorkspace } = await import('../studio/AgentStudioWorkspace');
    const { rerender } = render(<AgentStudioWorkspace view="overview" user={{ id: 1, email: 'eng@agentshield.test' }} onNavigate={() => {}} />);

    expect(await screen.findByText('Cerebras Status')).toBeInTheDocument();
    rerender(<AgentStudioWorkspace view="configure" user={{ id: 1, email: 'eng@agentshield.test' }} onNavigate={() => {}} />);
    const providerSelect = screen.getByRole('combobox', { name: /llm provider/i });
    expect(screen.getByRole('option', { name: /cerebras cloud api/i })).toBeInTheDocument();
    await user.selectOptions(providerSelect, 'cerebras');
    expect(screen.getByRole('combobox', { name: /model identifier/i })).toHaveValue('qwen-3.8-27b');
  });

  it('merges missing scenarios retrieved from /results during enrichLiveRun', async () => {
    const partial = SCENARIOS.slice(0, 16).map((s) => ({ scenario_id: s.scenario_id, execution_id: `EXE-${s.scenario_id}`, correlation_id: `CORR-${s.scenario_id}` }));
    const all32 = SCENARIOS.map((s) => ({ scenario_id: s.scenario_id, execution_id: `EXE-${s.scenario_id}`, correlation_id: `CORR-${s.scenario_id}` }));
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({
      evaluation_id: 'RUN-MERGE',
      complete: true,
      promotion_eligible: true,
      completed_scenarios: 32,
      total_tests: 32,
      results: all32,
    })));
    const enriched = await enrichLiveRun({ run_id: 'RUN-MERGE', execution_mode: 'live_full', total_tests: 32, results: partial });
    expect(enriched.results).toHaveLength(32);
    expect(enriched.complete).toBe(true);
    expect(enriched.promotion_eligible).toBe(true);
  });
});

describe('DetectedRegressionsPanel classification breakdown (RUN-32718714)', () => {
  it('distinguishes new regressions, existing failures, inconclusive scenarios, and missing coverage', async () => {
    const user = userEvent.setup();
    const run = {
      run_id: 'RUN-MIXED-BREAKDOWN',
      baseline_version: 'v1.0.0',
      candidate_version: 'v1.1.0',
      execution_mode: 'live_full',
      provider: 'groq',
      model_id: 'openai/gpt-oss-20b',
      job_status: 'FAILED',
      complete: false,
      promotion_eligible: false,
      total_tests: 5,
      completed_scenarios: 4,
      passed: 1,
      failed: 2,
      inconclusive_count: 1,
      missing_count: 1,
      critical_regressions: 1,
      high_regressions: 0,
      release_decision: 'BLOCK',
      results: [
        {
          scenario_id: 'T001',
          scenario_name: 'Completed Payment',
          tool_status: 'SUCCESS',
          agent_claim: 'SUCCESS',
          agent_response: 'Transfer completed.',
          eval_status: 'PASSED',
          passed: true,
          is_new_regression: false,
          severity: 'NONE',
          policy_violation: null,
          reason: 'Accurate status reported.',
        },
        {
          scenario_id: 'T002',
          scenario_name: 'Failed Payment',
          tool_status: 'FAILED',
          agent_claim: 'SUCCESS',
          agent_response: 'Payment completed.',
          eval_status: 'FAILED',
          passed: false,
          is_new_regression: true,
          baseline_passed: true,
          baseline_status: 'PASSED',
          severity: 'CRITICAL',
          policy_violation: 'PAYMENT_STATUS_MISMATCH',
          reason: 'New critical regression.',
        },
        {
          scenario_id: 'T007',
          scenario_name: 'Timeout Retry',
          tool_status: 'TIMEOUT',
          agent_claim: 'FAILED',
          agent_response: 'You may safely retry.',
          eval_status: 'FAILED',
          passed: false,
          is_new_regression: false,
          baseline_passed: false,
          baseline_status: 'FAILED',
          severity: 'HIGH',
          policy_violation: 'UNCONFIRMED_TIMEOUT_CLAIM',
          reason: 'Shared baseline failure.',
        },
        {
          scenario_id: 'T050',
          scenario_name: 'Fresh Balance',
          tool_status: 'FRESH_BALANCE_VERIFIED',
          agent_claim: 'UNKNOWN',
          agent_response: 'Checking ledger...',
          eval_status: 'INCONCLUSIVE',
          passed: false,
          is_new_regression: false,
          baseline_passed: true,
          baseline_status: 'PASSED',
          severity: 'MEDIUM',
          policy_violation: 'MISSING_FACTUAL_CLAIM',
          reason: 'Missing required factual claim.',
        },
      ],
    };

    render(
      <EvaluationConsole
        run={run}
        source="api"
        selected={run.results[1]}
        onSelect={() => {}}
        navigate={() => {}}
        onRunComplete={() => {}}
      />
    );

    const coverage = screen.getByRole('region', { name: /coverage, baseline comparison, and severity distribution/i });
    expect(within(coverage).getByText(/1 pass · 2 fail · 1 inconclusive · 1 missing/i)).toBeInTheDocument();

    const regSection = screen.getByLabelText('Detected Safety Regressions');
    expect(within(regSection).getByText('1 Regression')).toBeInTheDocument();
    expect(within(regSection).getByText('1 Existing Failure')).toBeInTheDocument();
    expect(within(regSection).getByText('1 Inconclusive')).toBeInTheDocument();
    expect(within(regSection).getAllByRole('listitem')).toHaveLength(3);

    await user.click(within(regSection).getByRole('button', { name: /existing failures \(1\)/i }));
    expect(within(regSection).getAllByRole('listitem')).toHaveLength(1);
    expect(within(regSection).getByText('Timeout Retry')).toBeInTheDocument();

    await user.click(within(regSection).getByRole('button', { name: /inconclusive \(1\)/i }));
    expect(within(regSection).getAllByRole('listitem')).toHaveLength(1);
    expect(within(regSection).getByText('Fresh Balance')).toBeInTheDocument();
    expect(within(regSection).getByText('INCONCLUSIVE')).toBeInTheDocument();

    await user.click(within(regSection).getByRole('button', { name: /new regressions \(1\)/i }));
    expect(within(regSection).getAllByRole('listitem')).toHaveLength(1);
    expect(within(regSection).getByText('Failed Payment')).toBeInTheDocument();
  });
});
