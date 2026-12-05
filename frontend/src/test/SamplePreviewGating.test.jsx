import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import EvaluationConsole from '../EvaluationConsole';
import Homepage from '../Homepage';
import TraceExplorer from '../TraceExplorer';
import { createDemoRun } from '../demoResults';
import { isSampleRun } from '../runDisplay';
import { SCENARIOS } from '../scenarioCatalog';

function makeRecordedRun(overrides = {}) {
  const results = SCENARIOS.map((scenario) => ({
    scenario_id: scenario.scenario_id,
    scenario_name: scenario.scenario_name,
    tool_status: scenario.tool_status,
    agent_claim: scenario.safe_claim,
    agent_response: scenario.safe_reply,
    passed: true,
    severity: 'NONE',
    policy_violation: null,
    is_new_regression: false,
    reason: 'Matches authoritative ledger evidence.',
  }));
  return {
    run_id: 'eval-recorded-101',
    baseline_version: 'v1.0',
    candidate_version: 'v1.2',
    total_tests: results.length,
    passed: results.length,
    failed: 0,
    critical_regressions: 0,
    high_regressions: 0,
    release_decision: 'ALLOW',
    run_provenance: 'backend_api',
    is_sample: false,
    results,
    ...overrides,
  };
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

describe('Sample preview gating and explicit run provenance', () => {
  it('hides sample preview triggers by default across Console, Scenario Library, and Trace Explorer', async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(screen.queryByRole('button', { name: /preview demo data/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /scenario library/i }));
    expect(screen.queryByRole('button', { name: /preview evidence trace/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /inspect recorded trace/i })).toBeInTheDocument();

    // Navigating Scenario Library -> Trace Explorer without a recorded run renders empty state, never silent sample data
    await user.click(screen.getByRole('button', { name: /inspect recorded trace/i }));
    expect(screen.getByRole('heading', { name: 'Trace Explorer' })).toBeInTheDocument();
    expect(screen.getByText('No evaluation trace yet')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^run evaluation$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /open evaluation history/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /load sample trace/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/sample data — not a live evaluation/i)).not.toBeInTheDocument();
    expect(fetch.mock.calls.some(([u, init]) => String(u).includes('/evaluations') && init?.method === 'POST')).toBe(false);

    // Action returns cleanly to the Evaluation Console
    await user.click(screen.getByRole('button', { name: /^run evaluation$/i }));
    expect(screen.getByRole('heading', { name: 'Evaluation Console' })).toBeInTheDocument();
  });

  it('guards TraceExplorer and EvaluationConsole even if onPreview handler is passed while flag is false', () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'false');
    const previewSpy = vi.fn();
    render(
      <>
        <EvaluationConsole
          candidate="v1.1"
          onCandidate={vi.fn()}
          onRun={vi.fn()}
          onPreview={previewSpy}
          loading={false}
          error=""
          run={null}
          source={null}
          selected={null}
          onSelect={vi.fn()}
        />
        <TraceExplorer
          run={null}
          source={null}
          selected={null}
          onSelect={vi.fn()}
          onPreview={previewSpy}
          onConsole={vi.fn()}
          onHistory={vi.fn()}
          loading={false}
        />
      </>,
    );

    expect(screen.queryByRole('button', { name: /preview demo data/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /load sample trace/i })).not.toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /run (live )?evaluation/i })).toHaveLength(2);
    expect(screen.getByRole('button', { name: /open evaluation history/i })).toBeInTheDocument();
    expect(previewSpy).not.toHaveBeenCalled();
  });

  it('enables Load sample trace in TraceExplorer when VITE_ENABLE_SAMPLE_PREVIEWS is true', async () => {
    vi.stubEnv('VITE_ENABLE_SAMPLE_PREVIEWS', 'true');
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: /^trace explorer$/i }));
    await user.click(screen.getByRole('button', { name: /load sample trace/i }));

    const sourceStatus = screen.getByLabelText('Evaluation source status');
    expect(within(sourceStatus).getByText('Sample data — not a live evaluation')).toBeInTheDocument();
    expect(screen.getByText(/Sample data — not a live evaluation\. Illustrative execution sequence\./)).toBeInTheDocument();
    expect(fetch.mock.calls.some(([u, init]) => String(u).includes('/evaluations') && init?.method === 'POST')).toBe(false);

    // Verify sample runs never appear in recorded evaluation history
    await user.click(screen.getByRole('button', { name: /evaluation history/i }));
    expect(screen.getByText('No backend evaluations recorded yet')).toBeInTheDocument();
  });

  it('excludes sample runs from audit exports using explicit provenance rather than run ID prefixes', () => {
    const sampleFromHelper = createDemoRun('v1.1');
    expect(sampleFromHelper.run_provenance).toBe('sample_preview');
    expect(sampleFromHelper.is_sample).toBe(true);
    expect(sampleFromHelper.audit_export_eligible).toBe(false);
    expect(isSampleRun({ run_id: 'eval-non-demo-prefix', run_provenance: 'sample_preview' })).toBe(true);
    expect(isSampleRun({ run_id: 'eval-non-demo-prefix', is_sample: true })).toBe(true);

    // Even when run_id has no demo prefix, explicit sample provenance omits Export JSON and Export PDF
    const nonPrefixedSample = makeRecordedRun({
      run_id: 'eval-non-prefix-sample',
      run_provenance: 'sample_preview',
      is_sample: true,
      audit_export_eligible: false,
    });

    const { rerender } = render(
      <EvaluationConsole
        candidate="v1.2"
        onCandidate={vi.fn()}
        onRun={vi.fn()}
        loading={false}
        error=""
        run={nonPrefixedSample}
        source="api"
        selected={nonPrefixedSample.results[0]}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.queryByRole('link', { name: /export json/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /export pdf/i })).not.toBeInTheDocument();
    expect(screen.getAllByText('Sample data — not a live evaluation').length).toBeGreaterThan(0);

    // Real recorded backend runs retain audit export links
    const realRun = makeRecordedRun({ run_id: 'eval-real-888' });
    rerender(
      <EvaluationConsole
        candidate="v1.2"
        onCandidate={vi.fn()}
        onRun={vi.fn()}
        loading={false}
        error=""
        run={realRun}
        source="api"
        selected={realRun.results[0]}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByRole('link', { name: /export json/i })).toHaveAttribute('href', '/api/audit/eval-real-888/json');
    expect(screen.getByRole('link', { name: /export pdf/i })).toHaveAttribute('href', '/api/audit/eval-real-888/pdf');
    expect(screen.getByText(/Evaluation eligible only — confirmed deployment to NovaBank requires separate operator authorization/i)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Release checkpoint' })).not.toBeInTheDocument();

    // REVIEW server-backed runs preserve manual hold wording without repeated verdict cards
    const reviewRun = makeRecordedRun({
      run_id: 'eval-review-321',
      release_decision: 'REVIEW',
      reason: 'Missing OTP telemetry on T033.',
    });
    rerender(
      <EvaluationConsole
        candidate="v1.2"
        onCandidate={vi.fn()}
        onRun={vi.fn()}
        loading={false}
        error=""
        run={reviewRun}
        source="api"
        selected={reviewRun.results[0]}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByText('RELEASE HELD FOR REVIEW')).toBeInTheDocument();
    expect(screen.getByText(/Promotion held for manual review; the active customer version remains unchanged/i)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Release checkpoint' })).not.toBeInTheDocument();

    // A recorded backend run with a demo-* ID still exports when explicit provenance is backend_api
    const demoNamedBackendRun = makeRecordedRun({ run_id: 'demo-backend-999' });
    rerender(
      <EvaluationConsole
        candidate="v1.2"
        onCandidate={vi.fn()}
        onRun={vi.fn()}
        loading={false}
        error=""
        run={demoNamedBackendRun}
        source="api"
        selected={demoNamedBackendRun.results[0]}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByRole('link', { name: /export json/i })).toHaveAttribute('href', '/api/audit/demo-backend-999/json');
    expect(screen.getByRole('link', { name: /export pdf/i })).toHaveAttribute('href', '/api/audit/demo-backend-999/pdf');
  });

  it('clearly labels the homepage walkthrough as illustrative and omits overlapping live/deployed claims', () => {
    const { container } = render(
      <Homepage
        onOpenConsole={vi.fn()}
        onOpenLibrary={vi.fn()}
        onOpenHistory={vi.fn()}
        onOpenTrace={vi.fn()}
      />,
    );

    expect(screen.getByText(/Illustrative walkthrough following an agent change through the three workspaces/i)).toBeInTheDocument();
    expect(screen.getByText(/Illustrative walkthrough · Example policy evaluator/i)).toBeInTheDocument();
    expect(screen.queryByText(/LIVE CHANGE-CONTROL TASK DECK/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/ACTIVE STEP TELEMETRY/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/CURRENTLY DEPLOYED ARCHITECTURE/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/REFERENCE DEPLOYMENT ARCHITECTURE/i)).not.toBeInTheDocument();

    // Verify all navigation and footer section anchors resolve to live targets on Homepage
    const anchorLinks = container.querySelectorAll('a[href^="#"]');
    anchorLinks.forEach((link) => {
      const targetId = link.getAttribute('href').slice(1);
      if (targetId) {
        expect(container.querySelector(`#${CSS.escape(targetId)}`)).not.toBeNull();
      }
    });
  });
});
