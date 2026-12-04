import { lazy } from 'react';
import Icon from './Icon';
import SceneViewport from './components/scenes/SceneViewport';
import { releaseLabel } from './runDisplay';

const GateScene = lazy(() => import('./components/scenes/ReleaseGateScene'));

const outcomes = {
  BLOCKED: { label: 'Promotion denied', color: '#C4374D', text: 'The release gate blocked this candidate.' },
  REVIEW: { label: 'Promotion held', color: '#AC680B', text: 'The release gate requires further review.' },
  ALLOWED: { label: 'Eligible for authorization', color: '#247455', text: 'The evaluation allows this candidate to be considered for deployment.' },
  PROMOTED: { label: 'Promotion confirmed', color: '#247455', text: 'The deployment service confirmed promotion to the approved customer environment.' },
  UNKNOWN: { label: 'Decision unavailable', color: '#5362A3', text: 'No release verdict was returned.' },
};

export default function ReleaseCheckpoint({ decision, reason, candidate, activeVersion, promoted, demonstration }) {
  const verdict = releaseLabel({ release_decision: decision });
  const state = promoted === true && !demonstration ? 'PROMOTED' : (outcomes[verdict] ? verdict : 'UNKNOWN');
  const outcome = outcomes[state];
  return (
    <section className="panel release-checkpoint" aria-label="Release checkpoint" data-state={state}>
      <div className="checkpoint-copy">
        {demonstration && <small className="demo-data-label">Sample preview data — not a live evaluation</small>}
        <h3>{outcome.label}</h3>
        <p>{outcome.text} {reason}</p>
      </div>
      <SceneViewport
        key={`${state}-${candidate}`}
        scene={GateScene}
        nearViewport="0px"
        color={outcome.color}
        promoted={state === 'PROMOTED'}
        fallback={
          <div className="checkpoint-static" style={{ '--gate-color': outcome.color }}>
            <Icon name="box" size={30} /><i /><Icon name="lock" size={38} /><i /><Icon name="building" size={30} />
          </div>
        }
      />
      <dl className="checkpoint-labels">
        <div><dt>Candidate version</dt><dd>{candidate || 'Unavailable'}</dd></div>
        <div><dt>AgentShield gate</dt><dd>Verdict · {verdict}</dd></div>
        <div><dt>Active customer version</dt><dd>{activeVersion || 'Not reported'}</dd></div>
      </dl>
    </section>
  );
}
