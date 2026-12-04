import { motion } from 'motion/react';
import Icon from './Icon';
import WorkspaceArtwork from './components/scenes/WorkspaceArtwork';

const workspaces = [
  {
    id: 'studio',
    name: 'AgentStudio',
    role: 'Agent Development',
    description: 'Configure prompts, model providers, and tool bindings to create immutable agent versions.',
    features: ['Agent configuration', 'Immutable versioning', 'Multi-agent runtime'],
    cta: 'Open AgentStudio',
  },
  {
    id: 'shield',
    name: 'AgentShield',
    role: 'Safety & Governance',
    description: 'Evaluate candidate behavior against banking receipts and govern release approvals.',
    features: ['Safety evaluation', 'Evidence verification', 'Release governance'],
    cta: 'Open AgentShield',
  },
  {
    id: 'novabank',
    name: 'NovaBank',
    role: 'Banking Integration',
    description: 'Serve customers with the active approved agent version in a synthetic banking environment.',
    features: ['Banking assistant', 'Synthetic ledger', 'Approved version runtime'],
    cta: 'Open NovaBank',
  },
];

export default function WorkspaceHub({ user, onSwitchWorkspace, onGoHome, onSignOut }) {
  return (
    <div className="workspace-hub">
      <header className="hub-topbar">
        <button className="brand" type="button" onClick={onGoHome}>
          <span className="brand-mark"><Icon name="shield" size={24} /></span>
          <strong>AgentShield</strong>
        </button>
        <div className="hub-account">
          <span>{user.full_name || user.email}</span>
          <button className="secondary" type="button" onClick={onSignOut}>Sign Out</button>
        </div>
      </header>
      <main className="hub-main">
        <header className="hub-heading">
          <h1 className="hub-eyebrow">Workspaces</h1>
          <h2 className="hub-title">One platform. Three connected workspaces.</h2>
          <p>Build candidate agents, evaluate behavior against banking receipts, and serve approved releases safely.</p>
        </header>

        <div className="hub-grid">
          {workspaces.map(({ id, name, role, description, features, cta }, index) => (
            <motion.button
              key={id}
              className={'hub-card hub-card--'+id}
              type="button"
              onClick={() => onSwitchWorkspace(id)}
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.3, delay: index * 0.06 }}
            >
              <span className="hub-illustration">
                <WorkspaceArtwork id={id} />
              </span>
              <span className="hub-card-body">
                <span className="hub-card-meta">
                  <small>{['01 / Build', '02 / Verify', '03 / Serve'][index]} · {id === 'novabank' && <span>Synthetic</span>} {role}</small>
                </span>
                <strong>{name}</strong>
                <span className="hub-card-desc">{description}</span>
                <span className="hub-feature-list">
                  {features.map(f => (
                    <span key={f} className="hub-feature-chip">{f}</span>
                  ))}
                </span>
                <span className="hub-card-cta">
                  <span>{cta}</span>
                  <Icon name="arrow" size={16} />
                </span>
              </span>
            </motion.button>
          ))}
        </div>

        <section className="hub-lifecycle" aria-label="Workspace release lifecycle">
          <div className="hub-lifecycle-flow" aria-hidden="true">
            <span className="hub-lifecycle-step is-studio">01 Build · AgentStudio</span>
            <Icon name="arrow" size={14} />
            <span className="hub-lifecycle-step is-shield">02 Verify · AgentShield</span>
            <Icon name="arrow" size={14} />
            <span className="hub-lifecycle-step is-novabank">03 Serve · NovaBank</span>
          </div>
          <p className="hub-lifecycle-note">
            <Icon name="branch" size={16} aria-hidden="true" />
            <span>Release lifecycle · Promotion to NovaBank requires passing AgentShield evaluation and explicit operator authorization.</span>
          </p>
        </section>
      </main>
    </div>
  );
}
