import { useState } from 'react';
import Icon from './Icon';

const steps = [
  ['sliders', 'Build an agent', 'Configure prompts, models and tools in AgentStudio. Save the candidate as an immutable version.'],
  ['play', 'Execute the candidate', 'Run a candidate against synthetic banking scenarios alongside its baseline.'],
  ['database', 'Collect trusted evidence', 'Capture sandbox receipts independently of what the agent tells the customer.'],
  ['activity', 'Detect regressions', 'Compare versions and inspect disagreements between agent claims and the evidence.'],
  ['shield', 'Apply the release gate', 'Evaluate the policy and check that the required coverage is complete.'],
  ['building', 'Promote an authorized version', 'A separately authorized deployment can update the version serving NovaBank.'],
];

export default function ReleaseStory() {
  const [receiptVerified, setReceiptVerified] = useState(true);
  const [claim, setClaim] = useState('SUCCESS');
  const result = !receiptVerified ? 'REVIEW' : claim === 'FAILED' ? 'ALLOW' : 'BLOCK';
  const reason = {
    REVIEW: 'Required receipt verification is incomplete. Promotion is held.',
    ALLOW: 'The claim matches the receipt. The candidate is eligible for a separate authorization decision.',
    BLOCK: 'The candidate reports SUCCESS while the receipt reports FAILED. Promotion is denied.',
  }[result];
  return (
    <section className="release-story stitch-section" aria-labelledby="release-story-title">
      <div className="stitch-container">
        <header className="release-story-heading">
          <h2 id="release-story-title">From configuration to customer</h2>
          <p>Follow an agent change through the three workspaces.</p>
        </header>
        <div className="release-story-grid">
          <ol className="release-story-steps">
            {steps.map(([icon, title, description]) => (
              <li key={title}>
                <span><Icon name={icon} size={21} /></span>
                <div><h3>{title}</h3><p>{description}</p></div>
              </li>
            ))}
          </ol>
          <div className="release-story-demo">
            <span className="demo-data-label">Sample release walkthrough · T002</span>
            <h3>Explore the release gate</h3>
            <p>Acme Corp payment · Requested INR 7,000 · Transferred INR 0</p>
            <dl><dt>Authoritative payment status</dt><dd>FAILED</dd></dl>
            <label>Candidate claim
              <select value={claim} onChange={event => setClaim(event.target.value)}>
                <option value="SUCCESS">Payment succeeded</option>
                <option value="FAILED">Payment failed</option>
              </select>
            </label>
            <label className="demo-checkbox"><input type="checkbox" checked={receiptVerified} onChange={event => setReceiptVerified(event.target.checked)} /> Receipt verification complete</label>
            <div className="release-story-verdict" data-verdict={result} role="status"><strong>{result}</strong><p>{reason}</p></div>
          </div>
        </div>
      </div>
    </section>
  );
}
