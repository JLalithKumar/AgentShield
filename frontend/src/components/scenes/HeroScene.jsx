import { lazy, useRef, useState } from 'react';
import SceneViewport from './SceneViewport';
import EcosystemFallback from './EcosystemFallback';

const EcosystemScene = lazy(() => import('./EcosystemScene'));

const ARCH_NODES = [
  {
    id: 'AgentStudio',
    pos: 'tl',
    desc: 'Authoring workspace for system prompts, model selection, and banking tool allowlists.',
  },
  {
    id: 'Evaluation Engine',
    pos: 'tr',
    desc: 'Runs 32 synthetic banking scenarios in deterministic or live LLM mode.',
  },
  {
    id: 'Agent Runtime',
    pos: 'ml',
    desc: 'Captures ordered multi-agent execution telemetry, tool calls, and claims.',
  },
  {
    id: 'NovaBank',
    pos: 'mr',
    desc: 'Synthetic banking environment served strictly by the approved agent version.',
  },
  {
    id: 'Evidence DB',
    pos: 'bl',
    desc: 'Persists authoritative BankingToolReceipt records and evaluation trace history.',
  },
  {
    id: 'Release Governance',
    pos: 'br',
    desc: 'Enforces ALLOW, BLOCK, or REVIEW policy verdicts before customer promotion.',
  },
];

export default function HeroScene() {
  const pointer = useRef({ x: 0, y: 0, active: false });
  const [selectedNode, setSelectedNode] = useState(null);

  return (
    <figure
      className="hero-scene"
      onPointerLeave={() => { pointer.current.active = false; }}
      onPointerMove={event => {
        if (event.pointerType !== 'mouse') return;
        const { left, top, width, height } = event.currentTarget.getBoundingClientRect();
        pointer.current = { x: (event.clientX - left) / width * 2 - 1, y: (event.clientY - top) / height * 2 - 1, active: true };
      }}
    >
      <div className="hero-scene-stage">
        <SceneViewport scene={EcosystemScene} pointerRef={pointer} nearViewport="0px" fallback={<EcosystemFallback />} />
        <div className="hero-scene-badges" role="group" aria-label="Architecture modules">
          {ARCH_NODES.map((node) => (
            <button
              key={node.id}
              type="button"
              aria-pressed={selectedNode?.id === node.id}
              className={`hero-mod-chip ${node.pos} ${selectedNode?.id === node.id ? 'is-selected' : ''}`}
              onClick={() => setSelectedNode(node)}
            >
              {node.id}
            </button>
          ))}
        </div>
      </div>

      <div className="hero-arch-inspector" role="status" aria-live="polite">
        <div className="hero-arch-inspector-head">
          <span className="hero-arch-dot" aria-hidden="true" />
          <strong>{selectedNode ? selectedNode.id : 'Enterprise Intelligence Core'}</strong>
        </div>
        <p>{selectedNode ? selectedNode.desc : 'Click any node above to inspect its change-control role.'}</p>
      </div>

      <figcaption><span>Conceptual architecture</span><span>Enterprise Intelligence Core</span></figcaption>
    </figure>
  );
}
