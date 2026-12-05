import { useState } from 'react';
import { Badge } from '../DashboardUI';
import { publicJson, publicText } from '../publicEvidence';
import { recordedMultiAgentEvents } from '../multiAgentRuntime';

export default function MultiAgentRecordedTrace({ trace, executionId, label }) {
  const events = recordedMultiAgentEvents(trace, executionId);
  const [step, setStep] = useState(0);
  const index = Math.min(step, events.length - 1);
  const current = events[index];
  const isSingleAgent = trace?.summary?.execution_mode === 'single_agent';
  const heading = label || (isSingleAgent ? 'Recorded single-agent execution' : 'Recorded multi-agent execution');
  if (!current) return <p className="notice" role="status">Authenticated runtime trace unavailable. No events have been inferred.</p>;
  return <section className="stack" aria-label={heading}>
    <div className="section-title"><h3>{heading}</h3>{!isSingleAgent && <Badge tone="warning">EVALUATION ONLY</Badge>}</div>
    <p>Server-recorded runtime events · {events.length} stages. This trace is not a deployment approval.</p>
    <div className="timeline-list">
      {events.map((event, i) => <button key={event.sequence} type="button" className={`timeline-step-btn ${index === i ? 'active' : ''}`}
        aria-pressed={index === i} onClick={() => setStep(i)}>
        <div className="timeline-event"><div className="timeline-seq">{event.sequence}</div>
          <div className="timeline-content"><div className="timeline-meta"><strong>{event.component}</strong>
            <Badge tone={event.status === 'FAILED' ? 'danger' : 'success'}>{event.status}</Badge></div>
            <p>{event.event_type.replace(/_/g, ' ')}</p></div></div>
      </button>)}
    </div>
    <div className="ma-inspector"><strong>Step {index + 1}: {current.component}</strong>
      <p>{publicText(current.timestamp || '')}</p><pre>{publicJson(current.details || {}, 2)}</pre></div>
    <div className="form-actions"><button type="button" className="secondary" disabled={index <= 0} onClick={() => setStep(index - 1)}>Previous event</button>
      <button type="button" className="secondary" disabled={index >= events.length - 1} onClick={() => setStep(index + 1)}>Next event</button></div>
  </section>;
}
