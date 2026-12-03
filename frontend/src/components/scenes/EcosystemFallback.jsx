/**
 * Light-themed static SVG fallback for the Homepage Enterprise Intelligence Core.
 * Matches the bright #F5F7FF / #EEF2FF surface and connected module aesthetic when WebGL is unavailable or reduced motion is active.
 */
export default function EcosystemFallback() {
  return (
    <div className="ecosystem-fallback" data-testid="ecosystem-scene-fallback" aria-hidden="true">
      <svg viewBox="0 0 520 340" fill="none" xmlns="http://www.w3.org/2000/svg" className="ecosystem-fallback-svg">
        <defs>
          <radialGradient id="coreLightGlow" cx="50%" cy="50%" r="48%">
            <stop offset="0%" stopColor="#6366F1" stopOpacity="0.16" />
            <stop offset="55%" stopColor="#E0E7FF" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#F5F7FF" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="coreMetalBezel" x1="185" y1="95" x2="335" y2="245" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#CBD5E1" />
          </linearGradient>
          <linearGradient id="coreBlueGlass" x1="204" y1="114" x2="316" y2="226" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#EEF2FF" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#DBEAFE" stopOpacity="0.72" />
          </linearGradient>
        </defs>

        <rect width="520" height="340" rx="20" fill="#F5F7FF" />
        <circle cx="260" cy="170" r="154" fill="url(#coreLightGlow)" />

        {/* Curved Circuit Pathways */}
        <path d="M118 82 C164 82, 174 142, 200 156" stroke="#2563EB" strokeOpacity="0.55" strokeWidth="2" strokeDasharray="4 4" />
        <path d="M98 170 C142 170, 165 170, 198 170" stroke="#4F46E5" strokeOpacity="0.55" strokeWidth="2" strokeDasharray="4 4" />
        <path d="M126 258 C170 258, 176 198, 200 184" stroke="#14B8A6" strokeOpacity="0.6" strokeWidth="2" strokeDasharray="4 4" />
        <path d="M320 156 C355 142, 365 86, 404 86" stroke="#06B6D4" strokeOpacity="0.6" strokeWidth="2" strokeDasharray="4 4" />
        <path d="M320 184 C355 198, 365 254, 404 254" stroke="#4F46E5" strokeOpacity="0.55" strokeWidth="2" strokeDasharray="4 4" />
        <path d="M322 170 C365 170, 385 170, 412 170" stroke="#14B8A6" strokeWidth="2.4" />

        {/* Central Enterprise Intelligence Core */}
        <g>
          <rect x="194" y="104" width="132" height="132" rx="22" fill="url(#coreMetalBezel)" stroke="#CBD5E1" strokeWidth="1.5" />
          <rect x="208" y="118" width="104" height="104" rx="16" fill="url(#coreBlueGlass)" stroke="#60A5FA" strokeWidth="1.5" />
          <path
            d="M260 138 L282 147 V167 C282 182 272 194 260 199 C248 194 238 182 238 167 V147 L260 138 Z"
            fill="#60A5FA"
            fillOpacity="0.88"
          />
          <path d="M251 169 L257 175 L270 161" stroke="#FFFFFF" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        </g>

        {/* Connected Ecosystem Modules */}
        <g>
          <rect x="30" y="60" width="90" height="42" rx="10" fill="#FFFFFF" stroke="#2563EB" strokeOpacity="0.45" strokeWidth="1.25" />
          <text x="75" y="85" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">AgentStudio</text>
        </g>
        <g>
          <rect x="16" y="149" width="88" height="42" rx="10" fill="#FFFFFF" stroke="#4F46E5" strokeOpacity="0.45" strokeWidth="1.25" />
          <text x="60" y="174" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">AI Runtime</text>
        </g>
        <g>
          <rect x="38" y="236" width="94" height="42" rx="10" fill="#FFFFFF" stroke="#14B8A6" strokeOpacity="0.5" strokeWidth="1.25" />
          <text x="85" y="261" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">Evidence DB</text>
        </g>
        <g>
          <rect x="394" y="64" width="98" height="42" rx="10" fill="#FFFFFF" stroke="#06B6D4" strokeOpacity="0.5" strokeWidth="1.25" />
          <text x="443" y="89" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">Evaluation</text>
        </g>
        <g>
          <rect x="406" y="149" width="96" height="42" rx="10" fill="#FFFFFF" stroke="#14B8A6" strokeOpacity="0.6" strokeWidth="1.4" />
          <text x="454" y="174" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">NovaBank</text>
        </g>
        <g>
          <rect x="394" y="234" width="98" height="42" rx="10" fill="#FFFFFF" stroke="#4F46E5" strokeOpacity="0.45" strokeWidth="1.25" />
          <text x="443" y="259" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">Governance</text>
        </g>
      </svg>
    </div>
  );
}
