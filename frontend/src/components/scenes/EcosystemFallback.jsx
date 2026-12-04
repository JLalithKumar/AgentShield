export default function EcosystemFallback() {
  return (
    <div className="ecosystem-fallback" data-testid="ecosystem-scene-fallback" aria-hidden="true">
      <svg viewBox="0 0 640 360" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <radialGradient id="ecoGlow" cx="50%" cy="50%" r="48%">
            <stop offset="0%" stopColor="#E0E7FF" stopOpacity="0.9" />
            <stop offset="55%" stopColor="#EEF2FF" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#F8FAFC" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="coreDeck" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#EEF2FF" />
          </linearGradient>
          <linearGradient id="shieldCore" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#4F46E5" />
            <stop offset="100%" stopColor="#0EA5E9" />
          </linearGradient>
        </defs>

        <rect width="640" height="360" fill="url(#ecoGlow)" />

        {/* Subtle technical reference grid */}
        <g stroke="#CBD5E1" strokeOpacity="0.42" strokeWidth="1">
          <path d="M120 180 L320 75 L520 180 L320 285 Z" />
          <path d="M170 180 L320 102 L470 180 L320 258 Z" strokeDasharray="4 4" />
        </g>

        {/* Energy pathways */}
        <g strokeWidth="2.5" strokeLinecap="round">
          <path d="M150 110 C215 128, 235 152, 265 164" stroke="#6366F1" strokeOpacity="0.7" />
          <path d="M115 186 C185 186, 220 184, 262 182" stroke="#4F46E5" strokeOpacity="0.7" />
          <path d="M165 256 C220 232, 240 208, 272 198" stroke="#14B8A6" strokeOpacity="0.7" />
          <path d="M475 102 C415 122, 395 150, 372 164" stroke="#0EA5E9" strokeOpacity="0.7" />
          <path d="M522 186 C452 186, 412 184, 378 182" stroke="#14B8A6" strokeOpacity="0.7" />
          <path d="M470 256 C418 232, 398 208, 368 198" stroke="#6366F1" strokeOpacity="0.7" />
        </g>

        {/* Peripheral brushed-graphite module tiles on light porcelain canvas */}
        {[
          [116, 92, '#6366F1'],
          [78, 168, '#4F46E5'],
          [130, 240, '#14B8A6'],
          [444, 84, '#0EA5E9'],
          [490, 168, '#14B8A6'],
          [436, 240, '#6366F1'],
        ].map(([x, y, accent], i) => (
          <g key={i} transform={`translate(${x}, ${y})`}>
            <rect width="68" height="36" rx="9" fill="#334155" stroke="#94A3B8" strokeWidth="1.4" />
            <rect x="8" y="7" width="52" height="12" rx="4" fill="#1E293B" />
            <rect x="14" y="25" width="40" height="3.5" rx="2" fill={accent} />
          </g>
        ))}

        {/* Central Machined Graphite Enterprise Intelligence Core */}
        <g transform="translate(248, 124)">
          <rect x="0" y="9" width="144" height="104" rx="20" fill="#1E293B" fillOpacity="0.24" />
          <rect x="4" y="0" width="136" height="104" rx="18" fill="#1E293B" stroke="#94A3B8" strokeWidth="1.6" />
          <rect x="18" y="14" width="108" height="76" rx="12" fill="#0F172A" stroke="#6366F1" strokeWidth="1.5" />
          <path
            d="M72 28 L94 37 V53 C94 67.5 84.5 79.5 72 84 C59.5 79.5 50 67.5 50 53 V37 L72 28 Z"
            fill="url(#shieldCore)"
            fillOpacity="0.96"
          />
          <path d="M63 54 L69.5 60.5 L82 47" stroke="#FFFFFF" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
        </g>
      </svg>
    </div>
  );
}
