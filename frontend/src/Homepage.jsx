import { useState, useRef, useEffect } from 'react';
import { motion, AnimatePresence, MotionConfig } from 'motion/react';
import HeroScene from './components/scenes/HeroScene';
import ReleaseStory from './ReleaseStory';
import Icon from './Icon';
import './homepage.css';

const SUPPORTS_IN_VIEW = typeof IntersectionObserver !== 'undefined';

function getBentoMotionProps(delay = 0) {
  if (!SUPPORTS_IN_VIEW) {
    return { initial: false };
  }
  return {
    initial: { opacity: 0, y: 18 },
    whileInView: { opacity: 1, y: 0 },
    viewport: { once: true, amount: 0.16 },
    transition: { duration: 0.3, delay, ease: [0.16, 1, 0.3, 1] },
    whileHover: { y: -2 },
  };
}

function CapabilitiesGrid() {
  return (
    <div className="stitch-bento-grid">
      <motion.article className="stitch-bento-card col-6" {...getBentoMotionProps(0)}>
        <div className="stitch-bento-header">
          <div className="stitch-icon-badge indigo">
            <Icon name="shield" size={22} />
          </div>
          <h3 className="stitch-bento-title">Evidence-Based Safety Evaluation</h3>
          <p className="stitch-bento-desc">
            Verify natural-language agent responses against authoritative banking sandbox receipts before a candidate can qualify for release.
          </p>
        </div>
      </motion.article>

      <motion.article className="stitch-bento-card col-6" {...getBentoMotionProps(0.05)}>
        <div className="stitch-bento-header">
          <div className="stitch-icon-badge cyan">
            <Icon name="activity" size={22} />
          </div>
          <h3 className="stitch-bento-title">Version Regression Detection</h3>
          <p className="stitch-bento-desc">
            Compare baseline and candidate behavior across repeatable banking scenarios to surface net-new policy violations.
          </p>
        </div>
      </motion.article>

      <motion.article className="stitch-bento-card col-6" {...getBentoMotionProps(0.1)}>
        <div className="stitch-bento-header">
          <div className="stitch-icon-badge indigo">
            <Icon name="layers" size={22} />
          </div>
          <h3 className="stitch-bento-title">Execution Trace Explorer</h3>
          <p className="stitch-bento-desc">
            Inspect recorded runtime events, tool calls, receipt references, and sanitized model outputs for each scenario.
          </p>
        </div>
      </motion.article>

      <motion.article className="stitch-bento-card col-6" {...getBentoMotionProps(0.15)}>
        <div className="stitch-bento-header">
          <div className="stitch-icon-badge cyan">
            <Icon name="clock" size={22} />
          </div>
          <h3 className="stitch-bento-title">Release Governance &amp; History</h3>
          <p className="stitch-bento-desc">
            Separate evaluation verdicts (ALLOW, BLOCK, REVIEW) from operator-authorized promotion, with owner-scoped history and audit exports.
          </p>
        </div>
      </motion.article>
    </div>
  );
}

export default function Homepage({
  user,
  onOpenConsole,
  onOpenLibrary,
  onOpenHistory,
  onOpenStudio,
  onOpenNovaBank,
  onOpenSignIn,
  onOpenSecureSignIn,
  onOpenWorkspaces,
  onOpenSignUp,
  onSignOut,
  signOutNotice = '',
  signOutError = '',
  signOutPending = false,
  onRetrySignOut,
}) {
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const headerRef = useRef(null);
  const userMenuRef = useRef(null);
  const avatarBtnRef = useRef(null);
  const mobileToggleRef = useRef(null);

  // Close user dropdown menu on click outside or Escape key
  useEffect(() => {
    function handleClickOutside(event) {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target)) {
        setUserMenuOpen(false);
      }
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setUserMenuOpen(false);
        avatarBtnRef.current?.focus();
      }
    }
    if (userMenuOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      document.addEventListener('keydown', handleKeyDown);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [userMenuOpen]);

  // Close mobile drawer on click outside or Escape key and restore focus
  useEffect(() => {
    function handleClickOutside(event) {
      if (headerRef.current && !headerRef.current.contains(event.target)) {
        setMobileMenuOpen(false);
      }
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setMobileMenuOpen(false);
        mobileToggleRef.current?.focus();
      }
    }
    if (mobileMenuOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      document.addEventListener('keydown', handleKeyDown);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [mobileMenuOpen]);

  return (
    <MotionConfig reducedMotion="user">
    <div className="stitch-page">
      {/* SECTION A — STICKY ENTERPRISE NAVIGATION */}
      <header className="stitch-header" role="banner" ref={headerRef}>
        <div className="stitch-header-inner">
          {/* Brand Logo & Wordmark (Left) */}
          <div
            className="stitch-brand"
            tabIndex={0}
            role="link"
            onClick={onOpenConsole}
            onKeyDown={e => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onOpenConsole();
              }
            }}
          >
            <span className="stitch-brand-icon" aria-hidden="true">
              <Icon name="shield" size={22} />
            </span>
            <div className="stitch-brand-text">
              <span className="stitch-brand-name">AgentShield</span>
            </div>
          </div>

          {/* Desktop Navigation Links (Center) */}
          <nav className="stitch-nav" aria-label="Main Navigation">
            <a
              href="#"
              onClick={e => {
                e.preventDefault();
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
            >
              Home
            </a>
            <a href="#workspaces">Workspaces</a>
            <a href="#how-it-works">How It Works</a>
            <a href="#security">Security</a>
          </nav>

          {/* Right Action / Auth & Profile (Right) */}
          <div className="stitch-auth-actions">
            {user ? (
              <div className="stitch-user-menu-wrapper" ref={userMenuRef}>
                <button
                  type="button"
                  className="stitch-btn-primary stitch-btn-sm stitch-launch-nav-btn"
                  onClick={onOpenConsole}
                  aria-label="Launch Engine"
                >
                  <Icon name="play" size={13} />
                  <span>Launch Engine</span>
                </button>

                {/* Accessible User Avatar Dropdown */}
                <div className="stitch-dropdown-container">
                  <button
                    ref={avatarBtnRef}
                    type="button"
                    className="stitch-avatar-btn"
                    aria-label={`User account menu for ${user.full_name || user.email}`}
                    aria-haspopup="menu"
                    aria-expanded={userMenuOpen}
                    onClick={() => setUserMenuOpen(prev => !prev)}
                  >
                    <span className="stitch-user-avatar" aria-hidden="true">
                      {user.full_name ? user.full_name.charAt(0).toUpperCase() : 'U'}
                    </span>
                    <span className="stitch-avatar-name">{user.full_name || 'User'}</span>
                    <span className={`stitch-avatar-chevron ${userMenuOpen ? 'open' : ''}`} aria-hidden="true">
                      <Icon name="chevron" size={13} />
                    </span>
                  </button>

                  <AnimatePresence>
                    {userMenuOpen && (
                      <motion.div
                        className="stitch-account-dropdown"
                        role="menu"
                        aria-label="Account options"
                        initial={{ opacity: 0, y: -6, scale: 0.98 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={{ opacity: 0, y: -6, scale: 0.98 }}
                        transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
                      >
                        <div className="stitch-dropdown-user-info">
                          <div className="stitch-dropdown-avatar" aria-hidden="true">
                            {user.full_name ? user.full_name.charAt(0).toUpperCase() : 'U'}
                          </div>
                          <div className="stitch-dropdown-meta">
                            <strong className="stitch-dropdown-name">{user.full_name || 'AgentShield User'}</strong>
                            <small className="stitch-dropdown-email">{user.email}</small>
                          </div>
                        </div>
                        <div className="stitch-dropdown-divider" role="separator" />
                        <button
                          type="button"
                          role="menuitem"
                          className="stitch-dropdown-item danger"
                          onClick={() => {
                            setUserMenuOpen(false);
                            onSignOut();
                          }}
                        >
                          <Icon name="logout" size={15} />
                          <span>Sign Out</span>
                        </button>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              </div>
            ) : (
              <div className="stitch-guest-actions">
                <button
                  type="button"
                  className="stitch-btn-ghost"
                  onClick={onOpenSecureSignIn || onOpenSignIn}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  className="stitch-btn-gradient"
                  onClick={onOpenSignUp}
                >
                  Get Started
                </button>
              </div>
            )}

            {/* Accessible Mobile Hamburger Toggle */}
            <button
              ref={mobileToggleRef}
              type="button"
              className="stitch-mobile-toggle"
              aria-label={mobileMenuOpen ? 'Close Navigation Menu' : 'Open Navigation Menu'}
              aria-expanded={mobileMenuOpen}
              aria-controls="stitch-mobile-drawer"
              onClick={() => setMobileMenuOpen(prev => !prev)}
            >
              <Icon name={mobileMenuOpen ? 'close' : 'menu'} size={22} />
            </button>
          </div>
        </div>

        {/* Accessible Mobile Drawer */}
        <AnimatePresence>
          {mobileMenuOpen && (
            <motion.div
              id="stitch-mobile-drawer"
              className="stitch-mobile-drawer"
              role="navigation"
              aria-label="Mobile Navigation"
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            >
              <a
                href="#"
                className="stitch-drawer-link"
                onClick={e => {
                  e.preventDefault();
                  setMobileMenuOpen(false);
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}
              >
                Home
              </a>
              <a
                href="#workspaces"
                className="stitch-drawer-link"
                onClick={() => setMobileMenuOpen(false)}
              >
                Workspaces
              </a>
              <a
                href="#how-it-works"
                className="stitch-drawer-link"
                onClick={() => setMobileMenuOpen(false)}
              >
                How It Works
              </a>
              <a
                href="#security"
                className="stitch-drawer-link"
                onClick={() => setMobileMenuOpen(false)}
              >
                Security
              </a>

              <div className="stitch-mobile-auth">
                <button
                  type="button"
                  className="stitch-btn-primary stitch-mobile-launch-btn w-full"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    onOpenConsole();
                  }}
                >
                  <Icon name="play" size={15} />
                  <span>Launch Evaluation Engine</span>
                </button>

                {user ? (
                  <div className="stitch-mobile-user-card">
                    <div className="stitch-dropdown-user-info">
                      <div className="stitch-dropdown-avatar" aria-hidden="true">
                        {user.full_name ? user.full_name.charAt(0).toUpperCase() : 'U'}
                      </div>
                      <div className="stitch-dropdown-meta">
                        <strong className="stitch-dropdown-name">{user.full_name || 'AgentShield User'}</strong>
                        <small className="stitch-dropdown-email">{user.email}</small>
                      </div>
                    </div>
                    <div className="stitch-dropdown-divider" role="separator" />
                    <button
                      type="button"
                      className="stitch-dropdown-item danger w-full"
                      onClick={() => {
                        setMobileMenuOpen(false);
                        onSignOut();
                      }}
                    >
                      <Icon name="logout" size={15} />
                      <span>Sign Out</span>
                    </button>
                  </div>
                ) : (
                  <div className="stitch-mobile-guest-btns">
                    <button
                      type="button"
                      className="stitch-btn-ghost stitch-mobile-auth-btn w-full"
                      onClick={() => {
                        setMobileMenuOpen(false);
                        (onOpenSecureSignIn || onOpenSignIn)();
                      }}
                    >
                      Sign In
                    </button>
                    <button
                      type="button"
                      className="stitch-btn-gradient stitch-mobile-auth-btn w-full"
                      onClick={() => {
                        setMobileMenuOpen(false);
                        onOpenSignUp();
                      }}
                    >
                      Get Started
                    </button>
                  </div>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      {(signOutNotice || signOutError) && (
        <div className="stitch-container" style={{ paddingTop: '14px' }}>
          {signOutNotice && (
            <div className="notice" role="status" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', flexWrap: 'wrap' }}>
              <span>{signOutNotice}</span>
            </div>
          )}
          {signOutError && (
            <div className="notice error" role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', flexWrap: 'wrap' }}>
              <span>{signOutError}</span>
              {onRetrySignOut && (
                <button
                  type="button"
                  className="secondary"
                  disabled={signOutPending}
                  onClick={onRetrySignOut}
                  style={{ minHeight: '34px', padding: '5px 12px', fontSize: '13px' }}
                >
                  {signOutPending ? 'Retrying…' : 'Retry'}
                </button>
              )}
            </div>
          )}
        </div>
      )}

      <main className="stitch-main">
        {/* SECTION B — PREMIUM HERO */}
        <section className="stitch-hero" aria-label="Hero Section">
          <div className="stitch-ambient-glow" aria-hidden="true" />

          <div className="stitch-hero-content">
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
            >
              <span className="stitch-badge-pill">AI AGENT SAFETY &amp; RELEASE GOVERNANCE</span>
              {/* Editorial Hero Heading */}
              <h1 className="stitch-hero-title">
                Ship Safer <span className="hero-line">AI Agents.</span>{' '}
                <span className="stitch-gradient-text">With Evidence.</span>
              </h1>

              {/* Accessible Subheading for Screen Readers */}
              <h2 className="sr-only">Safe Change Control for AI Banking Agents</h2>

              {/* Supporting Copy */}
              <p className="stitch-hero-lead">
                Compare each agent update against its baseline, verify claims against banking evidence, and govern releases before customers are affected.
              </p>

              {/* Clean Single Primary CTA + Discovery Link */}
              <div className="stitch-hero-cta">
                <button
                  type="button"
                  className="stitch-btn-primary stitch-btn-lg"
                  onClick={onOpenConsole}
                  aria-label="Launch Evaluation Engine"
                >
                  <Icon name="bolt" size={18} />
                  <span>Launch Evaluation Engine</span>
                  <Icon name="arrow" size={15} />
                </button>

                <a href="#how-it-works" className="stitch-hero-secondary-link">
                  <span>Discover How It Works</span>
                  <Icon name="arrow" size={15} />
                </a>
                {user && onOpenWorkspaces && (
                  <button type="button" className="stitch-btn-ghost" onClick={onOpenWorkspaces}>
                    <Icon name="layers" size={15} /> Open workspaces
                  </button>
                )}
              </div>
              {(onOpenStudio || onOpenNovaBank) && (
                <div className="hero-workspace-links">
                  {onOpenStudio && (
                    <button type="button" className="stitch-btn-ghost" onClick={onOpenStudio}>
                      <Icon name="sliders" size={15} />
                      <span>Open AgentStudio</span>
                    </button>
                  )}
                  {onOpenNovaBank && (
                    <button type="button" className="stitch-btn-ghost" onClick={onOpenNovaBank}>
                      <Icon name="building" size={15} />
                      <span>Open NovaBank</span>
                    </button>
                  )}
                </div>
              )}
            </motion.div>

            {/* SECTION C — Clean Conceptual Engine Visual */}
            <motion.div
              initial={{ opacity: 0, y: 24 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.15, ease: [0.16, 1, 0.3, 1] }}
            >
              <HeroScene />
            </motion.div>
          </div>
        </section>

        <ReleaseStory />

        {/* THREE INTEGRATED WORKSPACES */}
        <section id="workspaces" className="stitch-section stitch-bg-alt" aria-labelledby="workspaces-heading">
          <div className="stitch-container">
            <div className="stitch-pipeline-header">
              <span className="stitch-badge-pill">UNIFIED CHANGE-CONTROL SUITE</span>
              <h2 id="workspaces-heading" className="stitch-pipeline-title">One platform. A controlled AI agent lifecycle.</h2>
              <p className="stitch-pipeline-subtitle">
                Build candidate agents in AgentStudio, evaluate releases in AgentShield, and serve approved versions through NovaBank.
              </p>
            </div>
            <div className="stitch-workspaces-grid">
              <article className="stitch-workspace-card">
                <div className="stitch-ws-head">
                  <span className="stitch-icon-badge indigo"><Icon name="sliders" size={20} /></span>
                  <span className="stitch-node-tag">1. DEVELOP</span>
                </div>
                <h3>AgentStudio</h3>
                <p>Build and configure AI agents. Edit system prompts, providers, and banking tools to create immutable candidate versions and request deployment.</p>
                {onOpenStudio && (
                  <button type="button" className="stitch-btn-ghost stitch-ws-btn" onClick={onOpenStudio}>
                    <span>Open AgentStudio</span>
                    <Icon name="arrow" size={14} />
                  </button>
                )}
              </article>

              <article className="stitch-workspace-card featured">
                <div className="stitch-ws-head">
                  <span className="stitch-icon-badge cyan"><Icon name="shield" size={20} /></span>
                  <span className="stitch-node-tag">2. EVALUATE &amp; GATE</span>
                </div>
                <h3>AgentShield</h3>
                <p>Evaluate, govern, and authorize AI releases. Inspect execution traces, compare claims against banking sandbox receipts, and enforce ALLOW, BLOCK, or REVIEW verdicts.</p>
                <button type="button" className="stitch-btn-ghost stitch-ws-btn" onClick={onOpenConsole}>
                  <span>Open AgentShield</span>
                  <Icon name="arrow" size={14} />
                </button>
              </article>

              <article className="stitch-workspace-card">
                <div className="stitch-ws-head">
                  <span className="stitch-icon-badge indigo"><Icon name="building" size={20} /></span>
                  <span className="stitch-node-tag">3. SERVE CUSTOMERS</span>
                </div>
                <h3>NovaBank</h3>
                <p>Observe the approved agent serving synthetic banking customers. Dynamically resolves only the server-approved active version with verifiable tool receipts.</p>
                {onOpenNovaBank && (
                  <button type="button" className="stitch-btn-ghost stitch-ws-btn" onClick={onOpenNovaBank}>
                    <span>Open NovaBank</span>
                    <Icon name="arrow" size={14} />
                  </button>
                )}
              </article>
            </div>
          </div>
        </section>

        {/* SECTION E — THE PROBLEM & COMPARISON */}
        <section id="comparison" className="stitch-section" aria-labelledby="comparison-heading">
          <div className="stitch-container">
            <div className="v3-editorial-problem">
              <div className="stitch-badge-pill">THE CHANGE-CONTROL IMPERATIVE</div>
              <h2 className="v3-editorial-title">An AI agent update should never be a blind release.</h2>
              <p className="v3-editorial-desc">
                In regulated financial workflows, a subtle prompt tweak or model swap can turn a failed payment into a confident hallucination. AgentShield replaces subjective spot-checks with verifiable evidence before customers are exposed.
              </p>
            </div>
            <div className="stitch-section-header text-center">
              <div className="stitch-badge-pill">CHANGE CONTROL EVOLUTION</div>
              <h2 id="comparison-heading" className="stitch-section-title">
                From Manual AI Testing to Evidence-Based Release Control
              </h2>
              <p className="stitch-section-desc">
                Why Financial AI Agents Fail Silently in Production: Ditch subjective chat spot-checks and unmonitored prompt updates. Switch to automated, deterministic change control.
              </p>
              <h3 className="sr-only">Why Financial AI Agents Fail Silently in Production</h3>
            </div>

            <div className="stitch-comparison-grid">
              {/* Left Card: Without AgentShield */}
              <div className="stitch-compare-card legacy">
                <div className="stitch-compare-header">
                  <div className="stitch-compare-title-row">
                    <div className="stitch-compare-icon-box danger">
                      <Icon name="close" size={20} />
                    </div>
                    <div>
                      <h3 className="stitch-compare-title">Without AgentShield</h3>
                      <p className="stitch-compare-subtitle">Manual QA Friction &amp; Blind Regressions</p>
                    </div>
                  </div>
                  <span className="stitch-chip danger">LEGACY QA</span>
                </div>

                <ul className="stitch-compare-list">
                  <li>
                    <span className="stitch-list-icon danger"><Icon name="close" size={16} /></span>
                    <div>
                      <strong>Manual retesting after agent changes</strong>
                      <p>Engineers spot-check conversations by hand, missing silent failure modes in edge banking cases.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon danger"><Icon name="close" size={16} /></span>
                    <div>
                      <strong>Difficult-to-reproduce failures</strong>
                      <p>Stochastic LLM responses make replicating claims and identifying regressions notoriously inconsistent.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon danger"><Icon name="close" size={16} /></span>
                    <div>
                      <strong>Overreliance on text-matching checks</strong>
                      <p>Brittle string assertions break whenever phrasing changes, yet fail to catch hallucinated successes.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon danger"><Icon name="close" size={16} /></span>
                    <div>
                      <strong>Limited comparison between versions</strong>
                      <p>No systematic baseline diffing to verify whether a prompt fix quietly broke 4 other banking workflows.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon danger"><Icon name="close" size={16} /></span>
                    <div>
                      <strong>Unclear release-readiness decisions</strong>
                      <p>Releases proceed based on subjective confidence rather than quantitative evidence and hard policy criteria.</p>
                    </div>
                  </li>
                </ul>

                <div className="stitch-compare-footer danger">
                  <span>Release Decision Basis</span>
                  <strong>Subjective &amp; High Risk</strong>
                </div>
              </div>

              {/* Right Card: With AgentShield */}
              <div className="stitch-compare-card active">
                <div className="stitch-compare-header">
                  <div className="stitch-compare-title-row">
                    <div className="stitch-compare-icon-box primary">
                      <Icon name="shield" size={20} />
                    </div>
                    <div>
                      <h3 className="stitch-compare-title">With AgentShield</h3>
                      <p className="stitch-compare-subtitle">Evidence-Based Safe Change Control</p>
                    </div>
                  </div>
                  <span className="stitch-chip cyan">EVIDENCE-FIRST</span>
                </div>

                <ul className="stitch-compare-list">
                  <li>
                    <span className="stitch-list-icon success"><Icon name="check" size={16} /></span>
                    <div>
                      <strong>Fixed, repeatable banking scenarios</strong>
                      <p>Repeatable scenario suites covering payments, OTP verification, pending holds, daily limits, and card locks.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon success"><Icon name="check" size={16} /></span>
                    <div>
                      <strong>Observable execution traces</strong>
                      <p>Full 9-step lifecycle recording: triggers, prompts, tools, raw payloads, claims, and policy verdicts.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon success"><Icon name="check" size={16} /></span>
                    <div>
                      <strong>Agent claims checked against API evidence</strong>
                      <p>An independent safety engine verifies natural language claims against authoritative banking tool outputs.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon success"><Icon name="check" size={16} /></span>
                    <div>
                      <strong>Baseline/candidate regression detection</strong>
                      <p>Automated comparative diff engine highlights net-new violations introduced by the candidate version.</p>
                    </div>
                  </li>
                  <li>
                    <span className="stitch-list-icon success"><Icon name="check" size={16} /></span>
                    <div>
                      <strong>Explicit ALLOW / BLOCK / REVIEW assessment</strong>
                      <p>Policy-driven release gate: ALLOW when all required scenarios pass cleanly, BLOCK on violations, or REVIEW when incomplete.</p>
                    </div>
                  </li>
                </ul>

                <div className="stitch-compare-footer success">
                  <span>Release Decision Basis</span>
                  <strong>Deterministic &amp; Audit-Ready</strong>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION F — CORE CAPABILITIES */}
        <section id="features" className="stitch-section stitch-bg-alt" aria-labelledby="features-heading">
          <div className="stitch-container">
            <div className="stitch-section-header text-center">
              <div className="stitch-badge-pill">CORE CAPABILITIES</div>
              <h2 id="features-heading" className="stitch-section-title">
                Engineered for Trustworthy AI Agent Changes
              </h2>
              <p className="stitch-section-desc">
                Every stage of evaluation is built for evidence verification and controlled release decisions.
              </p>
            </div>

            <CapabilitiesGrid />
          </div>
        </section>

        {/* SECTION G — TARGET USERS & PERSONAS */}
        <section id="personas" className="stitch-section" aria-labelledby="personas-heading">
          <div className="stitch-container">
            <div className="stitch-section-header text-center">
              <div className="stitch-badge-pill">ROLE-BASED GOVERNANCE</div>
              <h2 id="personas-heading" className="stitch-section-title">
                Built for Teams Responsible for AI Reliability
              </h2>
              <p className="stitch-section-desc">
                Built for Cross-Functional AI Governance: Align developers, QA testers, release managers, and compliance officers around verifiable evidence.
              </p>
              <h3 className="sr-only">Built for Cross-Functional AI Governance</h3>
            </div>

            <div className="stitch-personas-grid">
              <div className="stitch-persona-card">
                <div className="stitch-persona-badge">QA Engineers</div>
                <h3 className="stitch-persona-title">Automated Regression Suites</h3>
                <p className="stitch-persona-desc">
                  Run repeatable evaluation suites on every update to catch subtle claim shifts before human review or staging deployments.
                </p>
                <div className="stitch-persona-metric">
                  <span>Primary Value</span>
                  <strong>Deterministic Pass/Fail Testing</strong>
                </div>
              </div>

              <div className="stitch-persona-card">
                <div className="stitch-persona-badge">AI / Prompt Engineers</div>
                <h3 className="stitch-persona-title">Prompt &amp; Model Debugging</h3>
                <p className="stitch-persona-desc">
                  Isolate tool-calling hallucinations, compare candidate prompt versions against baseline traces, and pinpoint exact claim mismatches.
                </p>
                <div className="stitch-persona-metric">
                  <span>Primary Value</span>
                  <strong>Trace-Level Root Cause Analysis</strong>
                </div>
              </div>

              <div className="stitch-persona-card">
                <div className="stitch-persona-badge">Release Managers</div>
                <h3 className="stitch-persona-title">ALLOW / BLOCK / REVIEW</h3>
                <p className="stitch-persona-desc">
                  Make confident shipping decisions backed by deterministic ALLOW, BLOCK, and REVIEW verdicts, zero critical regressions, and quantitative pass rates.
                </p>
                <div className="stitch-persona-metric">
                  <span>Primary Value</span>
                  <strong>Definitive Release Decisions</strong>
                </div>
              </div>

              <div className="stitch-persona-card">
                <div className="stitch-persona-badge">Compliance &amp; Risk</div>
                <h3 className="stitch-persona-title">Regulatory Audit Proof</h3>
                <p className="stitch-persona-desc">
                  Inspect cryptographic and persistent audit trails proving that customer-facing agents strictly adhere to financial disclosure laws.
                </p>
                <div className="stitch-persona-metric">
                  <span>Primary Value</span>
                  <strong>Auditable Safety Evidence</strong>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION H — SECURITY SUMMARY */}
        <section id="security" className="stitch-section stitch-bg-alt" aria-labelledby="security-heading">
          <div className="stitch-container">
            <div className="stitch-section-header text-center">
              <div className="stitch-badge-pill">SECURITY &amp; DATA SCOPE</div>
              <h2 id="security-heading" className="stitch-section-title">
                Security &amp; Synthetic Data Boundaries
              </h2>
              <p className="stitch-section-desc">
                Access controls, owner-scoped evaluations, and synthetic test data keep governance checks isolated from customer funds.
              </p>
            </div>

            <div className="stitch-security-grid">
              <div className="stitch-security-card">
                <div className="stitch-sec-icon"><Icon name="shield" size={20} /></div>
                <h4>Authenticated Sessions &amp; CSRF</h4>
                <p>Protected authentication with opaque HttpOnly session tokens and CSRF validation on state-changing API calls.</p>
              </div>

              <div className="stitch-security-card">
                <div className="stitch-sec-icon"><Icon name="lock" size={20} /></div>
                <h4>Owner-Scoped Evaluation Isolation</h4>
                <p>Evaluation runs, release decisions, and recorded evidence traces are enforced per authenticated user boundary.</p>
              </div>

              <div className="stitch-security-card">
                <div className="stitch-sec-icon"><Icon name="check" size={20} /></div>
                <h4>Synthetic Banking Test Data</h4>
                <p>Evaluations execute against non-custodial mock accounts and synthetic transactions—never real customer accounts or funds.</p>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION I — FREQUENTLY ASKED QUESTIONS */}
        <section id="faq" className="stitch-section" aria-labelledby="faq-heading">
          <div className="stitch-container max-w-4xl">
            <div className="stitch-section-header text-center">
              <div className="stitch-badge-pill">COMMON QUESTIONS</div>
              <h2 id="faq-heading" className="stitch-section-title">
                Frequently Asked Questions
              </h2>
              <p className="stitch-section-desc">
                Everything you need to know about AgentShield&apos;s evaluation mechanics, data safety, and architecture.
              </p>
            </div>

            <div className="stitch-faq-list">
              <details className="stitch-faq-item">
                <summary>
                  <span>What does AgentShield test?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  AgentShield tests conversational AI banking agents across structured evaluation suites covering payments, OTP controls, pending holds, daily transfer limits, stale caches, and dispute filings. It verifies that natural-language agent claims truthfully match core banking API outputs.
                </div>
              </details>

              <details className="stitch-faq-item">
                <summary>
                  <span>How is AgentShield different from basic string-matching tests?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  Traditional string-matching tests check if an agent&apos;s output contains specific words, which breaks whenever phrasing changes. AgentShield executes actual banking tools, extracts structured claims (e.g. SUCCESS vs FAILED) from agent responses, and evaluates them with an independent rule-based safety engine against authoritative tool evidence.
                </div>
              </details>

              <details className="stitch-faq-item">
                <summary>
                  <span>Does AgentShield use real banking customer data?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  No. AgentShield strictly uses synthetic banking scenarios with mock customer IDs, simulated account balances, and non-custodial transactions. No real customer data, real bank accounts, or real funds are ever touched.
                </div>
              </details>

              <details className="stitch-faq-item">
                <summary>
                  <span>What happens when a critical regression is detected?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  Release policy automatically blocks promotion when the evaluator confirms a critical regression—such as a candidate claiming payment completion after the banking API returned a failure—and persists the mismatch evidence for audit review.
                </div>
              </details>

              <details className="stitch-faq-item">
                <summary>
                  <span>Can I review past evaluation results?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  Yes. Authenticated users have access to Evaluation History, which stores past server-backed evaluation runs, pass/fail counts, release verdicts, and scenario traces.
                </div>
              </details>

              <details className="stitch-faq-item">
                <summary>
                  <span>Can evaluations run without an external LLM?</span>
                  <Icon name="arrow" size={16} className="stitch-faq-icon" />
                </summary>
                <div className="stitch-faq-body">
                  Yes. AgentShield supports deterministic benchmark suites out of the box without requiring external model downloads or GPU hardware, and can also run live model evaluations when configured.
                </div>
              </details>
            </div>
          </div>
        </section>

        {/* SECTION J — FINAL CTA BANNER */}
        <section className="stitch-final-cta-section" aria-label="Final Call to Action">
          <div className="stitch-container">
            <div className="stitch-final-cta-card">
              <div className="stitch-final-cta-glow" aria-hidden="true" />
              <div className="stitch-final-cta-content">
                <div className="stitch-badge-pill white">START EVALUATING TODAY</div>
                <h2 className="stitch-final-cta-title">
                  Make every AI agent release an evidence-backed decision.
                </h2>
                <p className="stitch-final-cta-desc">
                  Evaluate agent changes, validate behavior against evidence, and identify release risks before deployment.
                </p>
                <div className="stitch-final-cta-actions">
                  <button
                    type="button"
                    className="stitch-btn-cta-primary"
                    onClick={onOpenConsole}
                    aria-label="Launch Evaluation Engine"
                  >
                    <span>Launch Evaluation Engine</span>
                    <Icon name="arrow" size={16} />
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* SECTION K — FOOTER */}
      <footer className="stitch-footer" role="contentinfo">
        <div className="stitch-container">
          <div className="stitch-footer-grid">
            {/* Brand Col */}
            <div className="stitch-footer-brand-col">
              <div className="stitch-brand">
                <span className="stitch-brand-icon" aria-hidden="true">
                  <Icon name="shield" size={20} />
                </span>
                <span className="stitch-brand-name">AgentShield</span>
              </div>
              <p className="stitch-footer-tagline">
                Safe Change Control for AI Agents in Regulated Financial Environments.
              </p>
              <div className="stitch-footer-pill">
                <span className="stitch-pill-pulse green" />
                <span>Deterministic Safety Engine</span>
              </div>
            </div>

            {/* Links Col 1: Product */}
            <div className="stitch-footer-col">
              <h4>Product</h4>
              <button type="button" className="stitch-footer-link" onClick={onOpenConsole}>Evaluation Console</button>
              <button type="button" className="stitch-footer-link" onClick={onOpenLibrary}>Scenario Library</button>
              <button type="button" className="stitch-footer-link" onClick={onOpenHistory || onOpenConsole}>Evaluation History</button>
              <a href="#how-it-works">Release Walkthrough</a>
              <a href="#workspaces">Workspaces</a>
              <a href="#comparison">Why AgentShield</a>
            </div>

            {/* Links Col 2: Governance */}
            <div className="stitch-footer-col">
              <h4>Governance</h4>
              <a href="#features">Capabilities</a>
              <a href="#personas">Role Governance</a>
              <a href="#security">Security</a>
              <a href="#faq">FAQ</a>
            </div>

            {/* Links Col 3: Disclosures */}
            <div className="stitch-footer-col">
              <h4>Disclosures</h4>
              <span>Synthetic Banking Test Data</span>
              <span>Mock Accounts Only</span>
              <span>Non-Custodial Testing</span>
              <span>ALLOW / BLOCK / REVIEW</span>
            </div>
          </div>

          <div className="stitch-footer-bottom">
            <p>
              &copy; 2026 AgentShield • Safe Change Control &amp; Release Governance for AI Agents.
            </p>
            <p className="stitch-footer-disclaimer">
              All simulated banking transactions, accounts, and balance records are synthetic and non-custodial.
            </p>
          </div>
        </div>
      </footer>
    </div>
    </MotionConfig>
  );
}
