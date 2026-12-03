import { lazy, useRef } from 'react';
import SceneViewport from './SceneViewport';
import EcosystemFallback from './EcosystemFallback';

const EcosystemScene = lazy(() => import('./EcosystemScene'));

export default function HeroScene() {
  const pointer = useRef({ x: 0, y: 0, active: false });
  return (
    <figure className="hero-scene" onPointerLeave={() => { pointer.current.active = false; }} onPointerMove={event => {
      if (event.pointerType !== 'mouse') return;
      const { left, top, width, height } = event.currentTarget.getBoundingClientRect();
      pointer.current = { x: (event.clientX - left) / width * 2 - 1, y: (event.clientY - top) / height * 2 - 1, active: true };
    }}>
      <div className="hero-scene-stage">
        <SceneViewport scene={EcosystemScene} pointerRef={pointer} nearViewport="0px" fallback={<EcosystemFallback />} />
        <div className="hero-scene-badges" aria-hidden="true">
          <span className="hero-mod-chip tl">AgentStudio</span>
          <span className="hero-mod-chip ml">Agent Runtime</span>
          <span className="hero-mod-chip bl">Evidence DB</span>
          <span className="hero-mod-chip tr">Evaluation Engine</span>
          <span className="hero-mod-chip mr">NovaBank</span>
          <span className="hero-mod-chip br">Release Governance</span>
        </div>
      </div>
      <figcaption><span>Conceptual architecture</span><span>Enterprise Intelligence Core</span></figcaption>
    </figure>
  );
}
