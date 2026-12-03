import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import ReleaseCheckpoint from '../ReleaseCheckpoint';
import TraceExplorer from '../TraceExplorer';
import HeroScene from '../components/scenes/HeroScene';

afterEach(() => {
  cleanup();
  window.history.replaceState({}, '', '/');
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const scenario = {
  scenario_id: 'T002', scenario_name: 'Failed payment', passed: false, severity: 'CRITICAL',
  tool_status: 'FAILED', agent_claim: 'SUCCESS', policy_violation: 'PAYMENT_STATUS_MISMATCH',
  extracted_claims: { amount_transferred: 7000, currency: 'INR', beneficiary: 'Acme Corp', reference: 'TXN-T003' },
  banking_api_response: { amount_transferred: 0, currency: 'INR', beneficiary: 'Acme Corp', transaction_id: 'TXN-T002', meta: { api_key: 'private-key' } },
  agent_response: '<think>internal scratchpad content</think>The payment succeeded.',
};

const events = [
  { sequence_number: 2, event_type: 'SAFETY_VERDICT_DETERMINED', status: 'VIOLATION', details: { policy_violation: 'PAYMENT_STATUS_MISMATCH', token: 'hidden-token' } },
  { sequence_number: 1, event_type: 'BANKING_EVIDENCE_RECEIVED', status: 'COMPLETED', agent_version: 'v1.2', details: { result: 'FAILED' } },
];

describe('Grand Finale interaction regressions', () => {
  it('navigates from the authenticated hub to each workspace entry point', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 503, json: async () => ({}) })));
    render(<App initialView="workspaces" />);
    for (const [workspace, path] of [['AgentStudio', '/studio/overview'], ['AgentShield', '/app/evaluations'], ['NovaBank', '/novabank/chat']]) {
      await user.click(within(screen.getByRole('main')).getByRole('button', { name: new RegExp(workspace) }));
      expect(window.location.pathname).toBe(path);
      await user.click(screen.getByRole('button', { name: 'Workspaces' }));
      expect(screen.getByRole('heading', { name: 'Workspaces' })).toBeInTheDocument();
    }
  });

  it('separates eligibility, a review hold and server-confirmed promotion', () => {
    const { rerender } = render(<ReleaseCheckpoint decision="ALLOW" candidate="v2" activeVersion="v1" />);
    const checkpoint = screen.getByRole('region', { name: 'Release checkpoint' });
    expect(checkpoint).toHaveAttribute('data-state', 'ALLOWED');
    expect(within(checkpoint).getByText('v1')).toBeVisible();
    rerender(<ReleaseCheckpoint decision="REVIEW" candidate="v2" activeVersion="v1" />);
    expect(checkpoint).toHaveAttribute('data-state', 'REVIEW');
    expect(within(checkpoint).getByText('Promotion held')).toBeVisible();
    rerender(<ReleaseCheckpoint decision="ALLOW" candidate="v2" activeVersion="v2" promoted />);
    expect(checkpoint).toHaveAttribute('data-state', 'PROMOTED');
    expect(within(checkpoint).getByText('Promotion confirmed')).toBeVisible();
  });

  it('replays ordered recorded events and redacts secret fields and private reasoning', async () => {
    const user = userEvent.setup();
    const row = { ...scenario, execution_events: events };
    const run = { run_id: 'run-test', release_decision: 'BLOCK', results: [row] };
    render(<TraceExplorer run={run} selected={row} source="api" />);
    const inspector = screen.getByRole('region', { name: 'Selected timeline step details' });
    expect(within(inspector).getByText(/step 1: banking sandbox/i)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Step forward' }));
    expect(within(inspector).getByText(/step 2: evidence verification service/i)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Step back' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Speed' }), '2');
    await user.click(screen.getByRole('button', { name: 'Play', exact: true }));
    expect(screen.getByRole('button', { name: 'Pause' })).toBeVisible();
    expect(await within(inspector).findByText(/step 2: evidence verification service/i)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Restart' }));
    expect(within(inspector).getByText(/step 1: banking sandbox/i)).toBeVisible();
    await user.click(screen.getByText('View raw evidence returned by API'));
    expect(screen.getByText(/"api_key": "\[REDACTED\]"/)).toBeVisible();
    expect(document.body).not.toHaveTextContent(/internal scratchpad content|private-key|hidden-token/);
    const comparison = screen.getByRole('region', { name: 'Banking evidence and agent claim comparison' });
    expect(within(within(comparison).getByRole('row', { name: /transferred amount/i })).getByText('Mismatch')).toBeVisible();
  });

  it('keeps replay unavailable when a saved result supplies evidence without events', () => {
    const run = { run_id: 'saved-run', release_decision: 'BLOCK', results: [scenario] };
    render(<TraceExplorer run={run} selected={scenario} source="api" />);
    expect(screen.getByText('Recorded events unavailable')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Play', exact: true })).not.toBeInTheDocument();
  });

  it('renders the static homepage ecosystem for reduced motion and when WebGL is unavailable', () => {
    const getContext = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
    vi.stubGlobal('WebGL2RenderingContext', function WebGL2RenderingContext() {});
    vi.stubGlobal('matchMedia', vi.fn(query => ({
      matches: query.includes('prefers-reduced-motion'), addEventListener: vi.fn(), removeEventListener: vi.fn(),
    })));
    const { unmount } = render(<HeroScene />);
    expect(screen.getByTestId('ecosystem-scene-fallback')).toBeInTheDocument();
    expect(getContext).not.toHaveBeenCalled();
    unmount();
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    render(<HeroScene />);
    expect(screen.getByTestId('ecosystem-scene-fallback')).toBeInTheDocument();
    expect(getContext).toHaveBeenCalledWith('webgl2', expect.any(Object));
  });
});
