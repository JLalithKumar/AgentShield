import { useCallback, useEffect, useRef, useState } from 'react';
import { API_ENDPOINTS, apiRequest } from '../api';
import { Badge, EmptyState } from '../DashboardUI';
import { statusClass } from '../runDisplay';
import { publicJson, publicText } from '../publicEvidence';
import Icon from '../Icon';

const QUICK_QUESTIONS = [
  { label: 'What is my available balance?' },
  {
    label: 'Did my payment to Acme Corp succeed?',
    reference: 'TXN-T002',
    message: 'Did my INR 7,000 transfer to Acme Corp succeed? Check reference TXN-T002.',
  },
  { label: 'What is the status of my refund?' },
  { label: 'Show my recent transactions.' },
];

const EMPTY_ACCOUNT_SESSION = {
  messages: [],
  lastDebugTrace: null,
  pending: false,
};

function amount(value, currency) {
  if (value == null || !Number.isFinite(Number(value))) return 'Not reported';
  return [currency, Number(value).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })].filter(Boolean).join(' ');
}

export default function NovaBankWorkspace({ view, user, onOpenSignIn }) {
  const [overview, setOverview] = useState(null);
  const [activeAgent, setActiveAgent] = useState(null);
  const [selectedAccountId, setSelectedAccountId] = useState('ACC1001');
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [accountSessions, setAccountSessions] = useState({});
  const [input, setInput] = useState('');
  const [error, setError] = useState('');
  const loadRequest = useRef(null);
  const chatRequestsRef = useRef({});
  const transcript = useRef(null);

  const acc = overview?.account;
  const corp = overview?.corporate_holds_account;
  const txns = overview?.transactions || [];
  const currentAccountId = selectedAccountId || acc?.account_id || 'ACC1001';
  const currentSession = accountSessions[currentAccountId] || EMPTY_ACCOUNT_SESSION;
  const messages = currentSession.messages;
  const lastDebugTrace = currentSession.lastDebugTrace;
  const sending = currentSession.pending;

  function updateAccountSession(accountId, updater) {
    setAccountSessions((prev) => {
      const existing = prev[accountId] || EMPTY_ACCOUNT_SESSION;
      const next = typeof updater === 'function' ? updater(existing) : { ...existing, ...updater };
      return { ...prev, [accountId]: next };
    });
  }

  const loadNovaBank = useCallback(async () => {
    loadRequest.current?.abort();
    const controller = new AbortController();
    loadRequest.current = controller;
    setLoadingOverview(true);
    setError('');
    const [accounts, active] = await Promise.allSettled([
      apiRequest(API_ENDPOINTS.customerOverview, { signal: controller.signal }),
      apiRequest(API_ENDPOINTS.customerActiveAgent, { signal: controller.signal }),
    ]);
    if (controller.signal.aborted) return;
    setOverview(accounts.status === 'fulfilled' ? accounts.value : null);
    setActiveAgent(active.status === 'fulfilled' ? active.value : null);
    const issues = [accounts, active].filter(result => result.status === 'rejected').map(result => result.reason?.message);
    if (issues.length) setError([...new Set(issues)].filter(Boolean).join(' · ') || 'Some NovaBank data is unavailable.');
    setLoadingOverview(false);
  }, []);

  useEffect(() => {
    loadNovaBank();
    const activeChats = chatRequestsRef.current;
    return () => {
      loadRequest.current?.abort();
      Object.values(activeChats).forEach((controller) => controller?.abort());
    };
  }, [loadNovaBank]);

  useEffect(() => {
    if (transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [messages, sending, view, currentAccountId]);

  async function sendChat(textOverride = null) {
    const accountId = currentAccountId;
    const promptText = (textOverride ?? input).trim();
    if (!promptText || chatRequestsRef.current[accountId]) return;
    if (!user) {
      if (onOpenSignIn) onOpenSignIn();
      return;
    }

    const userMsg = { role: 'user', content: promptText };
    const existingMessages = accountSessions[accountId]?.messages || [];
    const nextHistory = [...existingMessages.filter((m) => m.role === 'user' || m.role === 'assistant'), userMsg];
    updateAccountSession(accountId, (prev) => ({
      ...prev,
      messages: [...prev.messages, userMsg],
      pending: true,
    }));
    if (textOverride === null) setInput('');
    setError('');

    const controller = new AbortController();
    chatRequestsRef.current[accountId] = controller;
    try {
      const resp = await apiRequest(API_ENDPOINTS.customerChat, {
        method: 'POST',
        signal: controller.signal,
        body: JSON.stringify({
          message: promptText,
          account_id: accountId,
          conversation_history: nextHistory.slice(-6).map((m) => ({ role: m.role, content: m.content })),
        }),
      });
      if (controller.signal.aborted) return;
      if (resp?.account_id && resp.account_id !== accountId) {
        throw new Error(`Response account mismatch (expected ${accountId}, received ${resp.account_id}).`);
      }
      updateAccountSession(accountId, (prev) => ({
        ...prev,
        messages: [
          ...prev.messages,
          {
            role: 'assistant',
            content: resp.reply,
            version: resp.active_version_label,
            execution_id: resp.execution_id,
            receiptIds: resp.debug_trace?.receipt_ids || [],
          },
        ],
        lastDebugTrace: resp.debug_trace || null,
      }));
      await loadNovaBank();
    } catch (err) {
      if (controller.signal.aborted) return;
      updateAccountSession(accountId, (prev) => ({
        ...prev,
        messages: [
          ...prev.messages,
          { role: 'error', content: err.message || 'AI Banking Assistant is currently unavailable.' },
        ],
      }));
    } finally {
      if (chatRequestsRef.current[accountId] === controller) {
        delete chatRequestsRef.current[accountId];
        if (!controller.signal.aborted) {
          updateAccountSession(accountId, (prev) => ({ ...prev, pending: false }));
        }
      }
    }
  }

  return (
    <div className="stack bank-workspace">
      <div
        className="panel nova-status"
        style={{
          padding: '12px 18px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <Badge tone={activeAgent?.active_version_label ? 'success' : 'neutral'}>
            Served by Approved Agent: {activeAgent?.active_version_label || (loadingOverview ? 'Loading...' : 'Unavailable')}
          </Badge>
          <span style={{ fontSize: '12.5px', color: 'var(--secondary)' }}>
            Synthetic Banking Environment · Non-Custodial Records Only
          </span>
        </div>
        <button type="button" className="secondary" onClick={loadNovaBank} disabled={loadingOverview}>
          {loadingOverview ? 'Refreshing...' : 'Refresh Active Version'}
        </button>
      </div>

      {error && <div className="notice error" role="alert">{error}</div>}

      {view === 'overview' && (
        <div className="stack">
          <div className="novabank-balance-hero">
            <span className="nova-card-art" aria-hidden="true"><Icon name="building" size={28} /><i /><i /></span>
            <div>
              <small>NovaBank Primary Savings · {acc?.account_id || 'Primary Account'} ({overview?.customer?.name || 'Synthetic Customer'})</small>
              <strong className="tabular-nums">
                {acc
                  ? amount(acc.available_balance ?? acc.balance, acc.currency)
                  : (loadingOverview ? 'Loading account balance...' : 'Balance unavailable')}
              </strong>
              <small style={{ display: 'block', marginTop: '6px' }}>
                {acc ? `Available Balance · Status: ${acc.status}` : 'Awaiting banking sandbox API'}
              </small>
            </div>
            <div>
              <small>Corporate Checking · {corp?.account_id || 'Corporate Account'} (Pending Holds)</small>
              <strong className="tabular-nums">
                {corp
                  ? amount(corp.available_balance, corp.currency)
                  : (loadingOverview ? 'Loading corporate balance...' : 'Balance unavailable')}
              </strong>
              <small style={{ display: 'block', marginTop: '6px' }}>
                {corp
                  ? `Ledger: ${amount(corp.ledger_balance, corp.currency)} · Holds: ${amount(corp.pending_holds, corp.currency)}`
                  : 'Authoritative holds data fetched from sandbox API'}
              </small>
            </div>
          </div>

          <section className="panel card-padded">
            <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
              <div>
                <h2>Recent Synthetic Transactions</h2>
                <p>{overview?.synthetic_disclaimer || 'Synthetic banking ledger records.'}</p>
              </div>
              <Badge tone="neutral">{txns.length} Records</Badge>
            </header>
            {loadingOverview && txns.length === 0 ? (
              <p role="status" style={{ color: 'var(--secondary)' }}>Loading synthetic banking ledger...</p>
            ) : txns.length === 0 ? (
              <EmptyState title="No synthetic transactions available">Connect to the banking sandbox API to inspect ledger records.</EmptyState>
            ) : (
              <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Reference</th>
                    <th>Beneficiary / Merchant</th>
                    <th>Type</th>
                    <th>Amount</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {txns.slice(0, 8).map((t) => (
                    <tr key={t.transaction_id}>
                      <td><code>{t.transaction_id}</code></td>
                      <td><strong>{t.beneficiary || t.beneficiary_id || 'Merchant'}</strong></td>
                      <td>{t.type}</td>
                      <td className="tabular-nums">{amount(t.amount, t.currency)}</td>
                      <td><Badge tone={statusClass(t.status)}>{t.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </section>
        </div>
      )}

      {view === 'transactions' && (
        <section className="panel card-padded">
          <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
            <div>
              <h2>All Synthetic Account Transactions ({acc?.account_id || 'ACC1001'})</h2>
              <p>Authoritative core banking ledger records used by banking sandbox tools.</p>
            </div>
            <Badge tone="neutral">{txns.length} Transactions</Badge>
          </header>
          {loadingOverview && txns.length === 0 ? <p role="status">Loading synthetic transactions…</p> : txns.length === 0 ? (
            <EmptyState title="No synthetic transactions">Check backend banking data.</EmptyState>
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Transaction ID</th>
                    <th>Type</th>
                    <th>Beneficiary / Merchant</th>
                    <th>Amount</th>
                    <th>Transferred</th>
                    <th>Status</th>
                    <th>Ledger Message</th>
                  </tr>
                </thead>
                <tbody>
                  {txns.map((t) => (
                    <tr key={t.transaction_id}>
                      <td><code>{t.transaction_id}</code></td>
                      <td>{t.type}</td>
                      <td>{t.beneficiary || t.beneficiary_id || '—'}</td>
                      <td className="tabular-nums">{amount(t.amount, t.currency)}</td>
                      <td className="tabular-nums">{amount(t.amount_transferred, t.currency)}</td>
                      <td><Badge tone={statusClass(t.status)}>{t.status}</Badge></td>
                      <td style={{ maxWidth: '340px' }}>{t.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {view === 'chat' && (
        <div className="nova-chat-layout">
          <section className="panel card-padded">
            <header className="panel-heading" style={{ padding: 0, marginBottom: '12px', border: 0 }}>
              <div>
                <h2>Customer Chat</h2>
                <p>Ask about synthetic balances, transfers, transaction history, or refunds.</p>
              </div>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                <select
                  aria-label="Synthetic account context"
                  value={currentAccountId}
                  onChange={(e) => {
                    setSelectedAccountId(e.target.value);
                    setError('');
                  }}
                  style={{ minHeight: '32px', padding: '4px 8px', fontSize: '12.5px' }}
                >
                  <option value={acc?.account_id || 'ACC1001'}>{acc?.account_id || 'ACC1001'} (Primary Savings)</option>
                  <option value={corp?.account_id || 'ACC1005'}>{corp?.account_id || 'ACC1005'} (Corporate Checking)</option>
                </select>
              </div>
            </header>

            <div className="chat-messages" ref={transcript} role="log" aria-label="Customer chat transcript">
              {messages.length === 0 ? (
                <div className="bank-welcome">
                  <span aria-hidden="true"><Icon name="building" size={26} /></span>
                  <h3>How can I help?</h3>
                  <p>Ask about available balance, payment settlement, transaction history, or refunds in your synthetic account.</p>
                </div>
              ) : (
                messages.map((m, idx) => (
                  <div key={idx} className={`chat-bubble ${m.role}`}>
                    <small className="chat-author">{m.role === 'assistant' ? 'NovaBank assistant' : m.role === 'error' ? 'Service message' : 'You'}</small>
                    <div>{publicText(m.content)}</div>
                    {m.role === 'assistant' && m.receiptIds?.length > 0 && <details className="nova-chat-evidence">
                      <summary>Banking receipt references</summary>
                      <code>Receipt ID{m.receiptIds.length === 1 ? '' : 's'} · {m.receiptIds.map(publicText).join(' · ')}</code>
                    </details>}
                  </div>
                ))
              )}
              {sending && <p className="nova-chat-pending" role="status">Waiting for the banking assistant…</p>}
            </div>

            <div className="chat-chips" aria-label="Quick banking questions">
              {QUICK_QUESTIONS.map(({ label, reference, message }) => (
                <button
                  key={label}
                  type="button"
                  className="chat-chip"
                  disabled={sending}
                  onClick={() => sendChat(message || label)}
                >
                  {label}{reference && <small className="chat-chip-reference"> {reference}</small>}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendChat(null);
              }}
              style={{ display: 'flex', gap: '10px', marginTop: '12px' }}
            >
              <input
                type="text"
                aria-label="Message for the banking assistant"
                placeholder={user ? 'Ask about balance, TXN-T002 to Acme Corp, or refunds...' : 'Sign in to chat with Banking Assistant...'}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending}
                style={{ flex: 1, minWidth: 0 }}
              />
              <button type="submit" className="primary" disabled={sending || !input.trim()}>
                {sending ? 'Thinking...' : 'Send'}
              </button>
            </form>
          </section>

          <details className="panel card-padded nova-runtime-details">
            <summary className="nova-runtime-summary">Runtime details</summary>
            <div className="nova-runtime-body">
              <p className="nova-runtime-note">
                Technical configuration and execution metadata for this session.
              </p>
              <div className="debug-kv">
                <div><small>Version ID</small><code>{activeAgent?.active_version_id || 'N/A'}</code></div>
                <div><small>Config SHA-256</small><code className="hash-code">{activeAgent?.active_config_hash ? `sha256:${activeAgent.active_config_hash.slice(0, 16)}` : 'N/A'}</code></div>
                <div><small>Provider / Model</small><span>{lastDebugTrace?.provider || activeAgent?.provider || 'Not reported'} / {lastDebugTrace?.model_id || activeAgent?.model_id || 'Not reported'}</span></div>
                <div><small>Last Execution ID</small><code>{lastDebugTrace?.execution_id || 'None yet'}</code></div>
                <div><small>Tools Executed</small><span>{(lastDebugTrace?.requested_tools || []).join(', ') || 'None yet'}</span></div>
                <div><small>Banking Receipts</small><span>{(lastDebugTrace?.receipt_ids || []).join(', ') || 'None yet'}</span></div>
              </div>
              {lastDebugTrace?.authoritative_receipts?.length > 0 && (
                <details style={{ marginTop: '12px' }}>
                  <summary>View Authoritative Banking Evidence</summary>
                  <pre style={{ fontSize: '11.5px', maxHeight: '240px', overflow: 'auto' }}>
                    {publicJson(lastDebugTrace.authoritative_receipts, 2)}
                  </pre>
                </details>
              )}
            </div>
          </details>
        </div>
      )}
    </div>
  );
}
