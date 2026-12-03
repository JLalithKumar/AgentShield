/**
 * Three genuinely distinct, dark-navy cinematic SVG artworks for the Workspace Hub.
 * Uses lightweight SVG + CSS/Motion depth instead of mounting 3 simultaneous WebGL canvases.
 */
export default function WorkspaceArtwork({ id }) {
  if (id === 'studio') {
    return (
      <div className="hub-art hub-art--studio" aria-hidden="true">
        <svg viewBox="0 0 320 156" fill="none" className="hub-art-svg">
          <defs>
            <radialGradient id="studioGlow" cx="50%" cy="50%" r="55%">
              <stop offset="0%" stopColor="#6366F1" stopOpacity="0.28" />
              <stop offset="100%" stopColor="#0B1228" stopOpacity="0" />
            </radialGradient>
          </defs>
          <rect width="320" height="156" fill="#0B1228" />
          <circle cx="160" cy="78" r="95" fill="url(#studioGlow)" />
          <path d="M58 78 H132 M132 78 C156 78, 160 44, 194 44 H256 M132 78 C156 78, 160 112, 194 112 H256" stroke="#6366F1" strokeOpacity="0.7" strokeWidth="2" strokeDasharray="4 4" className="hub-art-flow" />
          <rect x="34" y="58" width="52" height="40" rx="9" fill="#18254A" stroke="#818CF8" strokeWidth="1.4" />
          <circle cx="60" cy="78" r="8" fill="#4F46E5" />
          <rect x="116" y="54" width="52" height="48" rx="10" fill="#1E1B4B" stroke="#38BDF8" strokeWidth="1.5" />
          <rect x="128" y="68" width="28" height="6" rx="3" fill="#38BDF8" />
          <rect x="128" y="80" width="20" height="5" rx="2.5" fill="#818CF8" />
          <rect x="218" y="28" width="66" height="32" rx="8" fill="#18254A" stroke="#A78BFA" strokeWidth="1.3" />
          <rect x="218" y="96" width="66" height="32" rx="8" fill="#18254A" stroke="#38BDF8" strokeWidth="1.3" />
          <circle cx="232" cy="44" r="4" fill="#A78BFA" />
          <circle cx="232" cy="112" r="4" fill="#38BDF8" />
        </svg>
      </div>
    );
  }

  if (id === 'shield') {
    return (
      <div className="hub-art hub-art--shield" aria-hidden="true">
        <svg viewBox="0 0 320 156" fill="none" className="hub-art-svg">
          <defs>
            <radialGradient id="shieldHubGlow" cx="50%" cy="50%" r="52%">
              <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.26" />
              <stop offset="100%" stopColor="#0B1228" stopOpacity="0" />
            </radialGradient>
          </defs>
          <rect width="320" height="156" fill="#0B1228" />
          <circle cx="160" cy="78" r="95" fill="url(#shieldHubGlow)" />
          {/* Evidence comparison bars */}
          <rect x="28" y="42" width="84" height="72" rx="10" fill="#18254A" stroke="#475569" strokeWidth="1.2" />
          <rect x="40" y="56" width="60" height="8" rx="4" fill="#38BDF8" fillOpacity="0.85" />
          <rect x="40" y="72" width="46" height="8" rx="4" fill="#6366F1" />
          <rect x="40" y="88" width="54" height="8" rx="4" fill="#34D399" />
          {/* Metallic AgentShield Checkpoint */}
          <path d="M160 32 L198 46 V78 C198 102 182 120 160 128 C138 120 122 102 122 78 V46 L160 32 Z" fill="#1E1B4B" stroke="#38BDF8" strokeWidth="1.8" />
          <path d="M148 79 L156 87 L174 68" stroke="#38BDF8" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          <line x1="126" y1="78" x2="194" y2="78" stroke="#38BDF8" strokeOpacity="0.5" strokeWidth="1.5" className="hub-art-scan" />
          {/* Release Policy Gate Output */}
          <rect x="216" y="50" width="76" height="56" rx="10" fill="#18254A" stroke="#38BDF8" strokeWidth="1.3" />
          <rect x="228" y="64" width="52" height="10" rx="5" fill="#2563EB" />
          <rect x="228" y="82" width="38" height="8" rx="4" fill="#34D399" />
        </svg>
      </div>
    );
  }

  return (
    <div className="hub-art hub-art--novabank" aria-hidden="true">
      <svg viewBox="0 0 320 156" fill="none" className="hub-art-svg">
        <defs>
          <radialGradient id="novaHubGlow" cx="50%" cy="50%" r="55%">
            <stop offset="0%" stopColor="#10B981" stopOpacity="0.25" />
            <stop offset="100%" stopColor="#0B1228" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="novaCard" x1="36" y1="36" x2="180" y2="120" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#1E293B" />
            <stop offset="100%" stopColor="#0F172A" />
          </linearGradient>
        </defs>
        <rect width="320" height="156" fill="#0B1228" />
        <circle cx="160" cy="78" r="95" fill="url(#novaHubGlow)" />
        {/* Metallic Banking Card */}
        <rect x="34" y="34" width="144" height="88" rx="12" fill="url(#novaCard)" stroke="#34D399" strokeOpacity="0.65" strokeWidth="1.4" />
        <rect x="48" y="50" width="24" height="18" rx="4" fill="#CBD5E1" />
        <circle cx="152" cy="58" r="9" fill="#10B981" fillOpacity="0.8" />
        <rect x="48" y="86" width="84" height="7" rx="3.5" fill="#94A3B8" />
        <rect x="48" y="100" width="54" height="6" rx="3" fill="#34D399" />
        {/* Digital Transaction Terminal */}
        <rect x="196" y="30" width="90" height="96" rx="12" fill="#18254A" stroke="#2DD4BF" strokeWidth="1.3" />
        <rect x="208" y="42" width="66" height="32" rx="6" fill="#064E3B" />
        <path d="M220 58 L228 65 L244 50" stroke="#34D399" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="208" y="84" width="66" height="8" rx="4" fill="#334155" />
        <rect x="208" y="100" width="44" height="8" rx="4" fill="#2DD4BF" />
      </svg>
    </div>
  );
}
