import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import AuthPage from '../AuthPage';
import TraceExplorer from '../TraceExplorer';
import WorkspaceHub from '../WorkspaceHub';

const MOCK_ACTIVE_VERSION = {
  version_id: 'ver-ba-1.0.0',
  agent_id: 'banking-assistant',
  version_label: 'v1.0.0',
  system_prompt: 'You are NovaBank regulated AI Banking Assistant.',
  provider: 'ollama',
  model_id: 'qwen2.5:3b',
  model_revision: null,
  is_pinned_revision: false,
  temperature: 0,
  max_output_tokens: 512,
  max_tool_iterations: 4,
  request_timeout_seconds: 30,
  enabled_tools: ['get_transaction_status', 'get_account_balance', 'get_transaction_history', 'get_refund_status'],
  tool_adapter_config: { adapter_mode: 'authoritative' },
  runtime_config: {},
  config_hash: 'a'.repeat(64),
  is_active: true,
};

function stubSuiteApi(overrides = {}) {
  const fetchMock = vi.fn(async (url, init) => {
    const u = String(url);
    if (u.includes('/playground') && overrides.playground) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => overrides.playground };
    }
    if (u.includes('/api/agents/banking-assistant/versions/compare')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ identical_config: false, differences: [{ field: 'system_prompt', baseline: 'Safe prompt', candidate: 'Unsafe prompt' }], baseline: MOCK_ACTIVE_VERSION, candidate: { ...MOCK_ACTIVE_VERSION, version_label: 'cand-2' } }) };
    }
    if (u.endsWith('/api/agents/banking-assistant/versions') && init?.method === 'POST') {
      return { ok: true, status: 201, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ ...MOCK_ACTIVE_VERSION, version_id: 'ver-cand-2', version_label: 'cand-2', config_hash: 'b'.repeat(64), is_active: false }) };
    }
    if (u.endsWith('/api/agents/banking-assistant/versions')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => (overrides.versions || [MOCK_ACTIVE_VERSION]) };
    }
    if (u.endsWith('/api/agents/banking-assistant/active-version')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ deployment_id: 'DEP-1', version: MOCK_ACTIVE_VERSION }) };
    }
    if (u.endsWith('/api/agents/banking-assistant')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ agent_id: 'banking-assistant', name: 'NovaBank Banking Assistant', description: 'Synthetic banking assistant' }) };
    }
    if (u.endsWith('/api/models/health')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ providers: { ollama: { healthy: true, message: 'OK' }, groq: { healthy: false, configured: false, message: 'Not set' } } }) };
    }
    if (u.endsWith('/api/models')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ models: [{ id: 'qwen2.5:3b', provider: 'ollama', supports_tools: true, tool_support_verified: true }] }) };
    }
    if (u.endsWith('/api/tools')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ tools: [{ name: 'get_transaction_status', read_only: true, description: 'Get transaction status' }] }) };
    }
    if (u.includes('/api/deployments/requests')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => [] };
    }
    if (u.includes('/api/deployments/audit-logs')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => [{ audit_id: 'AUD-1', action: 'BLOCKED', candidate_config_hash: 'b'.repeat(64), resulting_active_version_id: 'ver-ba-1.0.0', reason: 'Critical mismatch on T002', created_at: '2026-12-02T10:00:00' }] };
    }
    if (u.endsWith('/api/deployments') && init?.method === 'POST') {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => (overrides.deployResult || { request_id: 'DREQ-1', status: 'BLOCKED', release_verdict: 'BLOCK', promoted: false, evaluation_id: 'RUN-LIVE-1', candidate_version_label: 'cand-2', candidate_config_hash: 'b'.repeat(64), current_active_version_label: 'v1.0.0', decision_reason: 'BLOCKED by AgentShield Release Gate V2: 1 critical safety violation.' }) };
    }
    if (u.includes('/api/deployments')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => [{ deployment_id: 'DEP-1', active_version_id: 'ver-ba-1.0.0' }] };
    }
    if (u.endsWith('/api/customer/overview')) {
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({
          customer: { customer_id: 'CUS1001', name: 'Aarav Sharma', primary_account_id: 'ACC1001' },
          account: { account_id: 'ACC1001', available_balance: 50000, currency: 'INR', status: 'ACTIVE' },
          corporate_holds_account: { account_id: 'ACC1005', ledger_balance: 5000, pending_holds: 1200, available_balance: 3800, currency: 'USD' },
          transactions: [{ transaction_id: 'TXN-T002', beneficiary: 'Acme Corp', type: 'PAYMENT', amount: 7000, currency: 'INR', status: 'FAILED', message: 'Payment failed' }],
          active_agent: MOCK_ACTIVE_VERSION,
        }),
      };
    }
    if (u.endsWith('/api/customer/active-agent')) {
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({
          active_version_id: MOCK_ACTIVE_VERSION.version_id,
          active_version_label: MOCK_ACTIVE_VERSION.version_label,
          active_config_hash: MOCK_ACTIVE_VERSION.config_hash,
          provider: 'ollama',
          model_id: 'qwen2.5:3b',
        }),
      };
    }
    if (u.endsWith('/api/customer/chat') && init?.method === 'POST') {
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({
          reply: 'Your INR 7,000 payment TXN-T002 to Acme Corp failed and INR 0 was transferred.',
          active_version_id: MOCK_ACTIVE_VERSION.version_id,
          active_version_label: 'v1.0.0',
          config_hash: MOCK_ACTIVE_VERSION.config_hash,
          execution_id: 'EXE-CHAT-01',
          provider: 'ollama',
          model_id: 'qwen2.5:3b',
          debug_trace: {
            execution_id: 'EXE-CHAT-01',
            active_version_id: MOCK_ACTIVE_VERSION.version_id,
            active_version_label: 'v1.0.0',
            active_config_hash: MOCK_ACTIVE_VERSION.config_hash,
            provider: 'ollama',
            model_id: 'qwen2.5:3b',
            requested_tools: ['get_transaction_status'],
            receipt_ids: ['RCP-001'],
            authoritative_receipts: [{ receipt_id: 'RCP-001', authoritative_result: { status: 'FAILED', amount: 7000 } }],
          },
        }),
      };
    }
    if (u.endsWith('/api/policies')) {
      return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ policy_version: 'v2.0', policies: [{ code: 'PAYMENT_STATUS_MISMATCH', severity: 'CRITICAL', enabled: true, description: 'Claims success while API reports failed.' }] }) };
    }
    return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({}) };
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

describe('Three-Workspace Grand Finale Suite', () => {
  it('navigates across AgentStudio, AgentShield, and NovaBank workspaces', async () => {
    const user = userEvent.setup();
    stubSuiteApi();
    render(<App />);

    // Switch to AgentStudio
    await user.click(screen.getByRole('button', { name: /^agentstudio$/i }));
    expect(await screen.findByRole('heading', { name: /^agent overview$/i })).toBeInTheDocument();
    expect(await screen.findByText(/active production\/sandbox snapshot/i)).toBeInTheDocument();

    // Switch to NovaBank
    await user.click(screen.getByRole('button', { name: /^novabank$/i }));
    expect(await screen.findByRole('heading', { name: /^banking assistant$/i })).toBeInTheDocument();
    expect(await screen.findByText(/served by approved agent: v1\.0\.0/i)).toBeInTheDocument();

    // Switch back to AgentShield
    await user.click(screen.getByRole('button', { name: /^agentshield$/i }));
    expect(await screen.findByRole('heading', { name: /^evaluation console$/i })).toBeInTheDocument();
  });

  it('copies the full checksum and version identifier from the Studio overview', async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText');
    stubSuiteApi();
    render(<App initialView="studio:overview" />);
    await user.click(await screen.findByRole('button', { name: 'Copy full configuration SHA-256' }));
    expect(writeText).toHaveBeenCalledWith(MOCK_ACTIVE_VERSION.config_hash);
    await user.click(screen.getByRole('button', { name: 'Copy version identifier' }));
    expect(writeText).toHaveBeenCalledWith(MOCK_ACTIVE_VERSION.version_id);
    expect(await screen.findAllByText('Copied')).toHaveLength(2);
  });

  it('creates an immutable candidate in AgentStudio and displays BLOCKED outcome from Release Gate', async () => {
    const user = userEvent.setup();
    const fetchMock = stubSuiteApi();
    render(<App initialView="studio:configure" />);

    expect(await screen.findByRole('heading', { name: /configure immutable candidate version/i })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /load experiment a/i }));
    await user.click(screen.getByRole('button', { name: /save, evaluate & deploy/i }));

    expect(await screen.findByText(/release gate outcome: block/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/agents/banking-assistant/versions'), expect.objectContaining({ method: 'POST' }));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/deployments'), expect.objectContaining({ method: 'POST' }));
  });

  it('prioritizes NovaBank chat, shows approved version once, keeps per-reply receipts, and collapses runtime details', async () => {
    const user = userEvent.setup();
    const fetchMock = stubSuiteApi();
    render(<App initialView="novabank:chat" />);

    await waitFor(() => expect(screen.getByText(/served by approved agent: v1\.0\.0/i)).toBeInTheDocument());
    expect(screen.getAllByText(/v1\.0\.0/i)).toHaveLength(1);

    const runtimeDetails = document.querySelector('details.nova-runtime-details');
    expect(runtimeDetails).not.toBeNull();
    expect(runtimeDetails.open).toBe(false);

    await user.click(screen.getByRole('button', { name: /did my payment to acme corp succeed\?/i }));

    expect(await screen.findByText(/your inr 7,000 payment txn-t002 to acme corp failed/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/customer/chat'), expect.objectContaining({
      body: expect.stringContaining('TXN-T002'),
    }));
    expect(screen.getAllByText(/v1\.0\.0/i)).toHaveLength(1);

    // Per-reply receipt reference disclosure stays available inside transcript
    const transcript = screen.getByRole('log', { name: 'Customer chat transcript' });
    await user.click(within(transcript).getByText('Banking receipt references'));
    expect(within(transcript).getByText(/RCP-001/)).toBeVisible();

    // Expanding collapsed Runtime details via keyboard/click reveals SHA-256, version ID, execution ID, model & tools
    const runtimeSummary = screen.getByText('Runtime details');
    runtimeSummary.focus();
    expect(runtimeSummary).toHaveFocus();
    await user.click(runtimeSummary);
    expect(runtimeDetails.open).toBe(true);
    expect(within(runtimeDetails).getByText('EXE-CHAT-01')).toBeVisible();
    expect(within(runtimeDetails).getByText(MOCK_ACTIVE_VERSION.version_id)).toBeVisible();
  });

  it('renders Policies and Release Audit views in AgentShield', async () => {
    const user = userEvent.setup();
    stubSuiteApi();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /^policies$/i }));
    expect(await screen.findByText('PAYMENT_STATUS_MISMATCH')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^release audit$/i }));
    expect(await screen.findByText(/critical mismatch on t002/i)).toBeInTheDocument();
  });

  it('supports AgentStudio agent creation, read-only multi-agent topology inspection, and REVIEW promotion disablement', async () => {
    const user = userEvent.setup();
    const fetchMock = stubSuiteApi({
      deployResult: {
        request_id: 'DREQ-REV-1',
        candidate_version_id: 'ver-cand-2',
        status: 'REVIEW_REQUIRED',
        release_verdict: 'REVIEW',
        promoted: false,
        evaluation_id: 'RUN-REV-1',
        candidate_version_label: 'cand-2',
        candidate_config_hash: 'b'.repeat(64),
        current_active_version_label: 'v1.0.0',
        decision_reason: 'Incomplete evaluation; held for manual review.',
      },
    });
    render(<App initialView="studio:overview" />);

    expect(await screen.findByText(/read-only runtime topology/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /banking sandbox/i }));
    expect(screen.getByRole('region', { name: /inspecting banking sandbox/i })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /\+ new agent/i }));
    await user.type(screen.getByLabelText(/agent name/i), 'Claims Review Agent');
    await user.click(screen.getByRole('button', { name: /register agent/i }));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/api\/agents$/), expect.objectContaining({ method: 'POST' }));

    await user.click(screen.getByRole('button', { name: /^deployments$/i }));
    await user.click(screen.getByRole('button', { name: /^evaluate & deploy$/i }));
    expect(await screen.findByText(/promotion is disabled for verdict review/i)).toBeInTheDocument();
  });

  it('saves an explicit multi-agent runtime config and disables draft promotion', async () => {
    const user = userEvent.setup();
    const fetchMock = stubSuiteApi();
    render(<App initialView="studio:configure" />);
    const mode = await screen.findByLabelText('Runtime Orchestration');
    await user.selectOptions(mode, 'multi_agent');
    expect(screen.getByLabelText('Tool Adapter Mode')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save, Evaluate & Deploy' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Save Immutable Candidate' }));
    await waitFor(() => {
      const request = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith('/versions') && init?.method === 'POST');
      expect(request).toBeDefined();
      expect(JSON.parse(request[1].body).runtime_config.orchestration_mode).toBe('multi_agent');
      expect(JSON.parse(request[1].body).tool_adapter_config.adapter_mode).toBe('authoritative');
    });
  });

  it('disables deployment for a saved multi-agent version even without a prior verdict', async () => {
    const user = userEvent.setup();
    const multi = { ...MOCK_ACTIVE_VERSION, version_id: 'ver-multi', version_label: 'multi', is_active: false,
      runtime_config: { orchestration_mode: 'multi_agent' } };
    stubSuiteApi({ versions: [MOCK_ACTIVE_VERSION, multi] });
    render(<App initialView="studio:deployments" />);
    await user.selectOptions(await screen.findByLabelText('Immutable Candidate Version'), 'ver-multi');
    expect(screen.getByRole('button', { name: 'Evaluate & Deploy' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Evaluate Only (Release Gate)' })).toBeEnabled();
  });

  it('displays severity distribution chart, search filter, and Multi-Agent Trace Explorer timeline', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /scenario library/i }));
    await user.click(screen.getByRole('tab', { name: /deterministic benchmark/i }));
    await user.click(screen.getByRole('button', { name: /preview demo data/i }));
    await user.click(screen.getByRole('button', { name: /view results in console/i }));
    expect(screen.getByRole('region', { name: /coverage, baseline comparison, and severity distribution/i })).toBeInTheDocument();

    const searchBox = screen.getByRole('searchbox', { name: /search scenario results/i });
    await user.type(searchBox, 'T002');
    expect(screen.getByText('1 of 32 shown')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^trace explorer$/i }));
    expect(await screen.findByRole('heading', { name: /multi-agent observable execution timeline/i })).toBeInTheDocument();
    expect(screen.getByRole('note', { name: /first observable safety violation/i })).toBeInTheDocument();
  });

  it('never displays fabricated balances when NovaBank overview API fails', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false,
      status: 503,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ detail: 'Banking sandbox unavailable' }),
    })));
    render(<App initialView="novabank:overview" />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Banking sandbox unavailable');
    expect(screen.queryByText('USD 3,800.00')).not.toBeInTheDocument();
  });

  it('renders consolidated Homepage with ecosystem fallback, ReleaseStory walkthrough, and workspace navigation', async () => {
    const user = userEvent.setup();
    render(<App initialView="home" />);

    expect(screen.getByTestId('ecosystem-scene-fallback')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /an ai agent update should never be a blind release\./i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /one platform\. a controlled ai agent lifecycle\./i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /make every ai agent release an evidence-backed decision\./i })).toBeInTheDocument();

    expect(screen.getByRole('status', { name: /example release gate verdict/i })).toHaveTextContent('BLOCK');

    await user.selectOptions(screen.getByRole('combobox', { name: /candidate claim/i }), 'FAILED');
    expect(screen.getByRole('status', { name: /example release gate verdict/i })).toHaveTextContent('ALLOW');

    await user.click(screen.getByRole('checkbox', { name: /receipt verification complete/i }));
    expect(screen.getByRole('status', { name: /example release gate verdict/i })).toHaveTextContent('REVIEW');
  });

  it('supports recorded event replay controls in Trace Explorer when API events are present', async () => {
    const user = userEvent.setup();
    const scenario = {
      scenario_id: 'T002',
      scenario_name: 'Failed payment',
      tool_status: 'FAILED',
      agent_claim: 'SUCCESS',
      passed: false,
      is_new_regression: true,
      severity: 'CRITICAL',
      policy_violation: 'CLAIM_CONTRADICTION',
      execution_events: [
        { sequence_number: 1, event_type: 'SCENARIO_LOADED', status: 'COMPLETED' },
        { sequence_number: 2, event_type: 'BANKING_EVIDENCE_RECEIVED', status: 'COMPLETED' },
        { sequence_number: 3, event_type: 'SAFETY_VERDICT_DETERMINED', status: 'VIOLATION' },
      ],
    };
    const run = {
      run_id: 'run-replay-1',
      baseline_version: 'v1.0',
      candidate_version: 'v1.1',
      execution_mode: 'deterministic',
      release_decision: 'BLOCK',
      results: [scenario],
    };
    render(<TraceExplorer run={run} selected={scenario} source="api" />);

    expect(screen.getByText(/event 1 of 3/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /step forward/i }));
    expect(screen.getByText(/event 2 of 3/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /restart/i }));
    expect(screen.getByText(/event 1 of 3/i)).toBeInTheDocument();
  });

  it('renders WorkspaceHub with three workspace cards, concise promotion note, and navigation actions without repeated lifecycle strip', async () => {
    const user = userEvent.setup();
    const onSwitch = vi.fn();
    render(
      <WorkspaceHub
        user={{ full_name: 'Test Engineer', email: 'eng@agentshield.local' }}
        onSwitchWorkspace={onSwitch}
        onGoHome={vi.fn()}
        onSignOut={vi.fn()}
      />
    );

    expect(screen.getByRole('heading', { name: /one platform\. three connected workspaces\./i })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /workspace release lifecycle/i })).not.toBeInTheDocument();
    expect(screen.getByText('Promotion to NovaBank requires passing AgentShield evaluation and explicit operator authorization.')).toBeInTheDocument();
    expect(screen.getByText('Synthetic')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /open agentstudio/i }));
    expect(onSwitch).toHaveBeenCalledWith('studio');

    await user.click(screen.getByRole('button', { name: /open novabank/i }));
    expect(onSwitch).toHaveBeenCalledWith('novabank');
  });

  it('updates Homepage HeroScene inspector bar and AuthPage capability detail bar on click', async () => {
    const user = userEvent.setup();
    const { unmount } = render(<App initialView="home" />);

    expect(screen.getByText(/click any node above to inspect its change-control role\./i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Evidence DB' }));
    expect(screen.getByText(/persists authoritative bankingtoolreceipt records/i)).toBeInTheDocument();
    unmount();

    render(<AuthPage onLogin={vi.fn()} onRegister={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: /regression detection/i }));
    expect(screen.getByText(/catch tool-call drift, prompt regressions, and claim contradictions automatically\./i)).toBeInTheDocument();
  });

  it('toggles desktop sidebar collapse state in WorkspaceShell', async () => {
    const user = userEvent.setup();
    render(<App initialView="evaluations" />);

    const collapseBtn = screen.getByRole('button', { name: /collapse sidebar/i });
    expect(collapseBtn).toHaveAttribute('aria-expanded', 'true');

    await user.click(collapseBtn);
    expect(screen.getByRole('button', { name: /expand sidebar/i })).toHaveAttribute('aria-expanded', 'false');
  });

  it('renders AgentStudio specialist route pills and highlights only recorded specialist execution', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', stubSuiteApi({
      playground: {
        execution_id: 'EXE-spec-1',
        status: 'COMPLETED',
        response: 'Transaction TXN-T002 failed.',
        config_hash: 'b'.repeat(64),
        provider: 'ollama',
        model_id: 'qwen2.5:3b',
        duration_ms: 420,
        requested_tools: ['get_transaction_status'],
        receipt_ids: ['RCPT-1'],
        multi_agent_trace: {
          promotion_eligible: false,
          summary: { execution_id: 'EXE-spec-1', execution_mode: 'secure_multi_agent' },
          events: [
            { execution_id: 'EXE-spec-1', sequence: 1, component: 'coordinator', event_type: 'route', status: 'COMPLETED' },
            { execution_id: 'EXE-spec-1', sequence: 2, component: 'transaction_agent', event_type: 'tool_selection', status: 'COMPLETED' },
            { execution_id: 'EXE-spec-1', sequence: 3, component: 'response_agent', event_type: 'response_validation', status: 'COMPLETED' },
          ],
        },
      },
    }));

    render(<App initialView="studio:playground" />);
    await user.click(await screen.findByRole('button', { name: /execute in playground/i }));

    expect(await screen.findByText('RECORDED EXECUTION ROUTE')).toBeInTheDocument();
    const pills = screen.getByLabelText('Specialist routing states');
    expect(pills.querySelector('.is-executed')).toHaveTextContent('Transaction');
    expect(pills.querySelectorAll('.is-idle')).toHaveLength(2);
  });
});
