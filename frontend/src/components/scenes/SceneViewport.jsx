import { Component, Suspense, useEffect, useRef, useState } from 'react';
import useMediaMatches from './useMediaMatches';

let supportsWebGL;
function canRenderScene() {
  if (supportsWebGL !== undefined) return supportsWebGL;
  if (typeof window.WebGL2RenderingContext !== 'function') return false;
  try {
    const context = document.createElement('canvas').getContext('webgl2', { powerPreference: 'low-power' });
    context?.getExtension('WEBGL_lose_context')?.loseContext();
    supportsWebGL = Boolean(context);
  } catch {
    supportsWebGL = false;
  }
  return supportsWebGL;
}

export class SceneErrorBoundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

function SceneContent({ scene: Scene, fallback, ...props }) {
  const [ready, setReady] = useState(false);
  return (
    <>
      {!ready && fallback}
      <div className="scene-live" style={{ visibility: ready ? 'visible' : 'hidden' }}>
        <Scene {...props} onReady={() => setReady(true)} />
      </div>
    </>
  );
}

export default function SceneViewport({ scene: Scene, fallback, nearViewport = '100px', ...props }) {
  const root = useRef(null);
  const reduced = useMediaMatches('(prefers-reduced-motion: reduce)');
  const [visibility, setVisibility] = useState(() => ({ visible: typeof IntersectionObserver === 'undefined', visited: typeof IntersectionObserver === 'undefined' }));
  const [hidden, setHidden] = useState(() => document.hidden);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!root.current || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver(([entry]) => {
      setVisibility(previous => ({ visible: entry.isIntersecting, visited: previous.visited || entry.isIntersecting }));
    }, { rootMargin: nearViewport });
    observer.observe(root.current);
    return () => observer.disconnect();
  }, [nearViewport]);

  useEffect(() => {
    const update = () => setHidden(document.hidden);
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);

  useEffect(() => {
    const node = root.current;
    const handleContextLost = () => setFailed(true);
    node.addEventListener('webglcontextlost', handleContextLost, true);
    return () => node.removeEventListener('webglcontextlost', handleContextLost, true);
  }, []);

  const canMount = !reduced && visibility.visited && !failed;
  return (
    <div className="scene-viewport" ref={root} aria-hidden="true">
      {canMount && canRenderScene() ? (
        <SceneErrorBoundary fallback={fallback}>
          <Suspense fallback={fallback}>
            <SceneContent scene={Scene} fallback={fallback} {...props} paused={!visibility.visible || hidden} />
          </Suspense>
        </SceneErrorBoundary>
      ) : fallback}
    </div>
  );
}
