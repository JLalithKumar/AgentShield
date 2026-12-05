import { useRef, useState } from 'react';
import Icon from './Icon';
import WorkspaceArtwork from './components/scenes/WorkspaceArtwork';
import './workspace-design.css';
import { SCENARIOS } from './scenarioCatalog';

const categoryTotal = new Set(SCENARIOS.map(s => s.category).filter(Boolean)).size;

const WORKSPACE_PAGES = {
  studio: {
    overview: ['Agent Overview', 'command', 'Agent Overview', 'Inspect active configuration, approved versions, and deployment readiness.'],
    configure: ['Configure Agent', 'sliders', 'Configure Agent', 'Edit prompts, model providers, and tool bindings to save immutable candidate versions.'],
    models: ['Models and Tools', 'server', 'Models & Banking Tools', 'Inspect Ollama and Groq provider health, discovered models, and allowlisted banking tools.'],
    playground: ['Playground', 'play', 'Agent Playground', 'Run live inference against immutable candidate versions and banking receipts.'],
    versions: ['Versions', 'branch', 'Immutable Versions', 'Browse SHA-256 agent snapshots, clone drafts, and compare configuration diffs.'],
    deployments: ['Deployments', 'shield', 'Controlled Deployments', 'Submit candidates to Release Gate V2, track approvals, and perform rollbacks.'],
  },
  shield: {
    evaluations: [
      'Evaluation Console',
      'command',
      'Evaluation Console',
      'Compare agent candidates against baselines, verify banking evidence, and review release verdicts.',
    ],
    library: [
      'Scenario Library',
      'layers',
      'Scenario Library',
      `Explore ${SCENARIOS.length} banking scenarios across ${categoryTotal} functional domains with expected claims and API outcomes.`,
    ],
    trace: [
      'Trace Explorer',
      'activity',
      'Trace Explorer',
      'Compare agent claims against banking receipts across observable execution steps.',
    ],
    history: [
      'Evaluation History',
      'clock',
      'Evaluation History',
      'Inspect persisted evaluation runs and recorded release evidence.',
    ],
    policies: [
      'Policies',
      'lock',
      'Safety Policies',
      'Review Release Gate V2 deterministic rules governing ALLOW, BLOCK, and REVIEW verdicts.',
    ],
    audit: [
      'Release Audit',
      'file',
      'Release Audit & Reports',
      'Review deployment authorization logs and export JSON or PDF Release Assurance Reports.',
    ],
  },
  novabank: {
    overview: ['Account Overview', 'building', 'Account Overview', 'Synthetic retail and corporate banking balances backed by the non-custodial ledger.'],
    transactions: ['Transactions', 'layers', 'Synthetic Transactions', 'Non-custodial synthetic ledger records inspected by approved banking tools.'],
    chat: ['Banking Assistant', 'pulse', 'Banking Assistant', 'Customer-facing assistant served exclusively by the currently approved agent version.'],
  },
};

const WORKSPACES = [
  { id: 'studio', label: 'AgentStudio', sub: 'Development', href: '/studio/overview' },
  { id: 'shield', label: 'AgentShield', sub: 'Safety & Gate', href: '/app/evaluations' },
  { id: 'novabank', label: 'NovaBank', sub: 'Banking App', href: '/novabank/chat' },
];

export default function WorkspaceShell({
  workspace = 'shield',
  onSwitchWorkspace,
  view,
  navigate,
  historyCount,
  user,
  onOpenSignIn,
  onSignOut,
  onGoHome,
  onOpenWorkspaces,
  children,
}) {
  const [expanded, setExpanded] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const toggle = useRef(null);
  const pages = WORKSPACE_PAGES[workspace] || WORKSPACE_PAGES.shield;
  const fallbackKey = Object.keys(pages)[0];
  const [label, , title, description] = pages[view] || pages[fallbackKey];
  const product = { studio: 'Agent workbench', shield: 'Release assurance', novabank: 'Synthetic banking' }[workspace];
  const activeWsMeta = WORKSPACES.find((w) => w.id === workspace) || WORKSPACES[1];

  function choose(id) {
    setExpanded(false);
    navigate(id);
  }

  return (
    <div
      data-product={workspace} data-view={view}
      className={`workspace ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}
      onKeyDown={event => {
        if (expanded && event.key === 'Escape') {
          setExpanded(false);
          toggle.current?.focus();
        }
      }}
    >
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="sidebar" aria-label="Application navigation">
        <div className="brand-row">
          <button
            type="button"
            className="brand"
            onClick={onGoHome}
            title="Return to homepage"
          >
            <span className="brand-mark" aria-hidden="true">
              <Icon name={workspace === 'novabank' ? 'building' : (workspace === 'studio' ? 'sliders' : 'shield')} size={26} />
            </span>
            <span>
              <strong>{activeWsMeta.label}</strong>
              <small>{product}</small>
            </span>
          </button>
          <button
            ref={toggle}
            type="button"
            className="menu-toggle"
            aria-label={expanded ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={expanded}
            aria-controls="sidebar-content"
            onClick={() => setExpanded(!expanded)}
          >
            <Icon name={expanded ? 'close' : 'menu'} />
          </button>
        </div>
        <div id="sidebar-content" className={`sidebar-content ${expanded ? 'expanded' : ''}`}>
          <div className="workspace-card" role="region" aria-label="Current Workspace">
            <span className="workspace-avatar" aria-hidden="true">
              {user ? (user.full_name ? user.full_name.charAt(0).toUpperCase() : 'U') : 'AS'}
            </span>
            <div>
              <small>{user ? 'Logged in as' : 'Session'}</small>
              <strong>{user ? user.full_name : 'Guest Access'}</strong>
            </div>
          </div>
          {onSwitchWorkspace && expanded && (
            <div className="mobile-ws-picker" role="group" aria-label="Switch workspace">
              {WORKSPACES.map((ws) => (
                <button
                  key={`mobile-${ws.id}`}
                  type="button"
                  className={`mobile-ws-btn ${workspace === ws.id ? 'active' : ''}`}
                  aria-pressed={workspace === ws.id}
                  onClick={() => {
                    setExpanded(false);
                    onSwitchWorkspace(ws.id);
                  }}
                >
                  {ws.label}
                </button>
              ))}
            </div>
          )}
          <nav aria-label="Primary navigation">
            {onOpenWorkspaces && <button type="button" onClick={onOpenWorkspaces}><Icon name="layers" size={19} /> Workspaces</button>}
            {onGoHome && (
              <button
                type="button"
                onClick={onGoHome}
                aria-label="AgentShield Home"
              >
                <Icon name="arrow" size={19} aria-hidden="true" style={{ transform: 'rotate(180deg)' }} />
                <span>AgentShield Home</span>
              </button>
            )}
            <small className="rail-section">{product}</small>
            {Object.entries(pages).map(([id, [name, icon]]) => (
              <button
                key={id}
                type="button"
                title={sidebarCollapsed ? name : undefined}
                onClick={() => choose(id)}
                aria-label={name}
                aria-current={id === view ? 'page' : undefined}
              >
                <Icon name={icon} size={19} aria-hidden="true" />
                <span>{name}</span>
                {workspace === 'shield' && id === 'history' && historyCount > 0 && (
                  <span className="nav-count" aria-label={`${historyCount} recorded runs`}>
                    {historyCount}
                  </span>
                )}
              </button>
            ))}
          </nav>
          <footer className="sidebar-footer">
            <Icon name={workspace === 'novabank' ? 'building' : 'shield'} size={20} aria-hidden="true" />
            <div>
              <strong>AgentShield Platform</strong>
              <small>{product}</small>
            </div>
          </footer>
        </div>
      </aside>
      <div className="stage">
        <header className="topbar" role="banner">
          <div className="topbar-navigation">
            <button
              type="button"
              className="secondary sidebar-collapse-btn"
              aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-expanded={!sidebarCollapsed}
              onClick={() => setSidebarCollapsed(prev => !prev)}
              title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              <Icon name="chevron" size={14} aria-hidden="true" style={{ transform: sidebarCollapsed ? 'none' : 'rotate(180deg)' }} />
            </button>
            <nav className="breadcrumb" aria-label="Breadcrumb">
              <Icon name="command" size={15} aria-hidden="true" />
              <span>{activeWsMeta.label}</span>
              <Icon name="chevron" size={13} aria-hidden="true" />
              <strong aria-current="location">{label}</strong>
            </nav>

            {onSwitchWorkspace && (
              <nav className="workspace-switcher" aria-label="Enterprise workspaces">
                {WORKSPACES.map((ws) => (
                  <span key={ws.id} className="workspace-switcher-item">
                    <button
                      type="button"
                      className={`workspace-tab ${workspace === ws.id ? 'active' : ''}`}
                      aria-pressed={workspace === ws.id}
                      onClick={() => onSwitchWorkspace(ws.id)}
                    >
                      {ws.label}
                    </button>
                    <a
                      href={ws.href}
                      target="_blank"
                      rel="noreferrer"
                      className="workspace-tab-ext"
                      title={`Open ${ws.label} in new browser tab`}
                      aria-label={`Open ${ws.label} in new tab`}
                    >
                      ↗
                    </a>
                  </span>
                ))}
              </nav>
            )}
          </div>

          <div className="topbar-actions">
            <div className="environment" role="status" aria-label="System environment" data-ws={workspace}>
              <span>{workspace === 'novabank' ? 'Synthetic Banking' : 'Controlled Sandbox'}</span>
            </div>

            {user ? (
              <div className="topbar-user">
                <details className="workspace-profile">
                  <summary aria-label="Account details"><span className="topbar-user-email">{user.email}</span><Icon name="chevron" size={13} /></summary>
                  <div><strong>{user.full_name || 'AgentShield user'}</strong>{user.role && <small>{user.role}</small>}</div>
                </details>
                <button
                  type="button"
                  className="secondary topbar-auth-btn"
                  onClick={onSignOut}
                >
                  Sign Out
                </button>
              </div>
            ) : (
              onOpenSignIn && (
                <button
                  type="button"
                  className="secondary topbar-auth-btn"
                  onClick={onOpenSignIn}
                >
                  Sign In
                </button>
              )
            )}
          </div>
        </header>
        <main className="content" id="main-content" tabIndex={-1}>
          <header className="page-heading workspace-page-heading" key={`${workspace}-${view}`}>
            <div className="workspace-intro">
              <span className="workspace-kind">{product}</span>
              <h1 aria-label={title}>{title.includes(' — ') ? title.split(' — ')[1] : title}</h1>
              <p>{description}</p>
            </div>
            <div className="workspace-heading-art" aria-hidden="true"><WorkspaceArtwork id={workspace} /></div>
          </header>
          {children}
        </main>
      </div>
    </div>
  );
}
