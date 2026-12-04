import architecture from './architecture.webp';

export default function EcosystemFallback() {
  return <div className="ecosystem-fallback" data-testid="ecosystem-scene-fallback" aria-hidden="true">
    <img src={architecture} alt="" />
  </div>;
}
