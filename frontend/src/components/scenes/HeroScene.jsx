import { lazy, useRef, useState } from 'react';
import SceneViewport from './SceneViewport';
import EcosystemFallback from './EcosystemFallback';
import './architecture.css';

const EcosystemScene = lazy(() => import('./EcosystemScene'));

const ARCH_NODES = [
  {
    id: 'AgentStudio',
    pos: 'tl',
    key: "studio",
    desc: 'Authoring workspace for system prompts, model selection, and banking tool allowlists.',
  },
  {
    id: 'Evaluation Engine',
    pos: 'tr',
    key: "evaluation",
    desc: 'Executes deterministic or live LLM scenario suites against banking tools.',
  },
  {
    id: 'Agent Runtime',
    pos: 'ml',
    key: "runtime",
    desc: 'Captures ordered multi-agent execution telemetry, tool calls, and claims.',
  },
  {
    id: 'NovaBank',
    pos: 'mr',
    key: "novabank",
    desc: 'Synthetic banking environment served strictly by the approved agent version.',
  },
  {
    id: 'Evidence DB',
    pos: 'bl',
    key: "evidence",
    desc: 'Persists authoritative BankingToolReceipt records and evaluation trace history.',
  },
  {
    id: 'Release Governance',
    pos: 'br',
    key: "governance",
    desc: 'Enforces ALLOW, BLOCK, or REVIEW policy verdicts before customer promotion.',
  },
];

export default function HeroScene() {
  const pointer = useRef({ x: 0, y: 0, active: false });
  const markers = useRef({});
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
      <figcaption><span>Conceptual architecture</span><strong>Enterprise Intelligence Core</strong></figcaption>
      <div className="hero-scene-stage">
        <SceneViewport scene={EcosystemScene} pointerRef={pointer} markers={markers} selected={selectedNode?.key} onInspect={key => setSelectedNode(ARCH_NODES.find(node => node.key === key))} nearViewport="0px" fallback={<EcosystemFallback />} />
        <div className="hero-scene-badges" role="group" aria-label="Architecture modules">
          {ARCH_NODES.map((node) => (
            <button
              key={node.id}
              ref={button => { markers.current[node.key] = button; }}
              type="button"
              aria-pressed={selectedNode?.id === node.id}
              className={`hero-mod-chip ${node.pos} ${selectedNode?.id === node.id ? 'is-selected' : ''}`}
              onClick={() => setSelectedNode(node)}
              onMouseEnter={() => setSelectedNode(node)}
            >
              {node.id}
            </button>
          ))}
        </div>
      </div>

      <div className="hero-arch-inspector" role="status" aria-live="polite">
        <div className="hero-arch-inspector-head">
          <span className="hero-arch-dot" aria-hidden="true" />
          <strong>{selectedNode ? selectedNode.id : 'Inspect a subsystem'}</strong>
        </div>
        <p>{selectedNode ? selectedNode.desc : 'Click any node above to inspect its change-control role.'}</p>
      </div>


    </figure>
  );
}
