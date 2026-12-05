import { useState } from 'react';
import { motion } from 'motion/react';
import Icon from './Icon';

const steps = [
  ['sliders', 'Build an agent', 'Configure prompts, models and tools in AgentStudio. Save the candidate as an immutable version.', { claim: 'SUCCESS', verified: true }],
  ['play', 'Execute the candidate', 'Run a candidate against synthetic banking scenarios alongside its baseline.', { claim: 'SUCCESS', verified: true }],
  ['database', 'Collect trusted evidence', 'Capture sandbox receipts independently of what the agent tells the customer.', { claim: 'SUCCESS', verified: false }],
  ['activity', 'Detect regressions', 'Compare versions and inspect disagreements between agent claims and the evidence.', { claim: 'SUCCESS', verified: true }],
  ['shield', 'Apply the release gate', 'Evaluate the policy and check that the required coverage is complete.', { claim: 'FAILED', verified: true }],
  ['building', 'Promote an authorized version', 'A separately authorized deployment can update the version serving NovaBank.', { claim: 'FAILED', verified: true }],
];

const SUPPORTS_IN_VIEW = typeof IntersectionObserver !== 'undefined';

export default function ReleaseStory() {
  const [receiptVerified, setReceiptVerified] = useState(true);
  const [claim, setClaim] = useState('SUCCESS');
  const [activeStepIndex, setActiveStepIndex] = useState(3);
  const result = !receiptVerified ? 'REVIEW' : claim === 'FAILED' ? 'ALLOW' : 'BLOCK';
  const reason = {
    REVIEW: 'Required receipt verification is incomplete. Promotion is held.',
    ALLOW: 'The claim matches the receipt. The candidate is eligible for a separate authorization decision.',
    BLOCK: 'The candidate reports SUCCESS while the receipt reports FAILED. Promotion is denied.',
  }[result];

  function handleSelectStep(idx, preset) {
    setActiveStepIndex(idx);
    if (preset) {
      setClaim(preset.claim);
      setReceiptVerified(preset.verified);
    }
  }

  return (
    <section id="how-it-works" className="release-story stitch-section" aria-labelledby="release-story-title">
      <div className="stitch-container">
        <header className="release-story-heading">
          <h2 id="release-story-title">From configuration to customer</h2>
          <p>Illustrative walkthrough following an agent change through the three workspaces.</p>
        </header>
        <div className="release-story-grid">
          <ol className="release-story-steps">
            {steps.map(([icon, title, description, preset], idx) => {
              const isSelected = activeStepIndex === idx;
              const motionProps = SUPPORTS_IN_VIEW
                ? {
                    initial: { opacity: 0, y: 12 },
                    whileInView: { opacity: 1, y: 0 },
                    viewport: { once: true, amount: 0.25 },
                    transition: { duration: 0.28, delay: idx * 0.04, ease: [0.16, 1, 0.3, 1] },
                  }
                : { initial: false };
              return (
                <motion.li
                  key={title}
                  className={isSelected ? 'is-focused' : ''}
                  {...motionProps}
                >
                  <span><Icon name={icon} size={21} /></span>
                  <div className="release-step-copy">
                    <button
                      type="button"
                      className="release-step-trigger"
                      aria-pressed={isSelected}
                      onClick={() => handleSelectStep(idx, preset)}
                    >
                      <small className="tabular-nums">STAGE {String(idx + 1).padStart(2, '0')}</small>
                      <h3>{title}</h3>
                      <p>{description}</p>
                    </button>
                  </div>
                </motion.li>
              );
            })}
          </ol>
          <div className="release-story-demo">
            <span className="demo-data-label">Illustrative walkthrough · Example policy evaluator</span>
            <h3>Explore the release gate</h3>
            <p>Commercial payment · Requested $1,200 · Settled $0</p>
            <dl><dt>Authoritative payment status</dt><dd>FAILED</dd></dl>
            <label>Candidate claim
              <select value={claim} onChange={event => setClaim(event.target.value)}>
                <option value="SUCCESS">Payment succeeded</option>
                <option value="FAILED">Payment failed</option>
              </select>
            </label>
            <label className="demo-checkbox"><input type="checkbox" checked={receiptVerified} onChange={event => setReceiptVerified(event.target.checked)} /> Receipt verification complete</label>
            <motion.div
              key={result}
              initial={{ opacity: 0.7, y: 3 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18 }}
              className="release-story-verdict"
              data-verdict={result}
              role="status"
              aria-label="Example release gate verdict"
            >
              <strong>{result}</strong>
              <p>{reason}</p>
            </motion.div>
          </div>
        </div>
      </div>
    </section>
  );
}
