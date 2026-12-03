import { motion } from 'motion/react';
import Icon from './Icon';
import WorkspaceArtwork from './components/scenes/WorkspaceArtwork';

const workspaces = [
  {
    id: 'studio',
    name: 'AgentStudio',
    role: 'Development',
    description: 'Build, configure and version AI agents within a controlled development workspace.',
    features: ['Agent configuration', 'Version management', 'Workflow inspection'],
    cta: 'Open AgentStudio',
  },
  {
    id: 'shield',
    name: 'AgentShield',
    role: 'Release assurance',
    description: 'Evaluate agent behavior against trusted evidence and govern release decisions.',
    features: ['Safety evaluation', 'Evidence validation', 'Release governance'],
    cta: 'Open AgentShield',
  },
  {
    id: 'novabank',
    name: 'NovaBank',
    role: 'Synthetic banking',
    description: 'Observe the approved AI agent serving customers in a synthetic banking environment.',
    features: ['AI banking assistant', 'Synthetic transactions', 'Approved agent execution'],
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
          <p>Build AI agents, validate their behavior and verify approved releases in a connected banking environment.</p>
        </header>

        <div className="hub-grid">
          {workspaces.map(({ id, name, role, description, features, cta }, index) => (
            <motion.button
              key={id}
              className="hub-card"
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
                  <small>{role}</small>
                  {id === 'novabank' && <span className="hub-synthetic-tag">Synthetic</span>}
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
          <div className="hub-lifecycle-steps">
            <div className="hub-lifecycle-step">
              <strong>AgentStudio</strong>
              <span>Build and configure</span>
            </div>
            <span className="hub-lifecycle-arrow" aria-hidden="true">→</span>
            <div className="hub-lifecycle-step">
              <strong>AgentShield</strong>
              <span>Evaluate and authorize</span>
            </div>
            <span className="hub-lifecycle-arrow" aria-hidden="true">→</span>
            <div className="hub-lifecycle-step">
              <strong>NovaBank</strong>
              <span>Observe approved behavior</span>
            </div>
          </div>
          <p className="hub-lifecycle-note">
            Conceptual lifecycle · Promotion to NovaBank requires backend evaluation and explicit operator authorization.
          </p>
        </section>
      </main>
    </div>
  );
}
