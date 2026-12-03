/**
 * Light-themed static SVG illustration of the AI Guardian.
 * Used during lazy load, reduced motion, or when WebGL2 is unavailable.
 */
export default function AuthSceneFallback({ variant = 'desktop', reason = 'static' }) {
  if (variant === 'compact') {
    return (
      <div className="auth-compact-shield" aria-hidden="true">
        <svg viewBox="0 0 48 48" width="44" height="44" fill="none">
          <circle cx="24" cy="24" r="21" fill="#EEF2FF" stroke="#4F46E5" strokeOpacity="0.4" strokeWidth="1.5" />
          <rect x="13" y="13" width="22" height="16" rx="8" fill="#FFFFFF" stroke="#94A3B8" strokeWidth="1.2" />
          <rect x="16" y="17" width="16" height="8" rx="4" fill="#0F172A" />
          <circle cx="20.5" cy="21" r="1.8" fill="#06B6D4" />
          <circle cx="27.5" cy="21" r="1.8" fill="#06B6D4" />
          <path d="M16 33 C16 30, 32 30, 32 33 V36 H16 Z" fill="#4F46E5" />
        </svg>
      </div>
    );
  }

  return (
    <div
      className="auth-scene-fallback"
      data-testid="auth-scene-fallback"
      data-fallback-reason={reason}
      aria-hidden="true"
    >
      <svg
        className="auth-fallback-svg"
        viewBox="0 0 420 340"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          <radialGradient id="guardianLightGlow" cx="50%" cy="48%" r="46%">
            <stop offset="0%" stopColor="#6366F1" stopOpacity="0.14" />
            <stop offset="60%" stopColor="#E0E7FF" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#F5F7FF" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="guardianWhiteCeramic" x1="160" y1="74" x2="260" y2="250" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#E2E8F0" />
          </linearGradient>
          <linearGradient id="guardianLightGlass" x1="120" y1="60" x2="300" y2="270" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#DBEAFE" stopOpacity="0.48" />
            <stop offset="100%" stopColor="#EEF2FF" stopOpacity="0.18" />
          </linearGradient>
        </defs>

        <circle cx="210" cy="166" r="142" fill="url(#guardianLightGlow)" />

        {/* Translucent Protective Enclosure */}
        <path
          d="M126 264 V142 C126 95 164 58 210 58 C256 58 294 95 294 142 V264"
          fill="url(#guardianLightGlass)"
          stroke="#6366F1"
          strokeOpacity="0.38"
          strokeWidth="1.5"
        />

        {/* Light Metallic Circular Platform */}
        <ellipse cx="210" cy="272" rx="94" ry="16" fill="#CBD5E1" stroke="#94A3B8" strokeWidth="1.2" />
        <ellipse cx="210" cy="268" rx="76" ry="12" fill="#EEF2FF" stroke="#6366F1" strokeWidth="2.2" />

        {/* White Ceramic Torso */}
        <path
          d="M164 254 C164 206 182 184 210 184 C238 184 256 206 256 254 C256 260 164 260 164 254 Z"
          fill="url(#guardianWhiteCeramic)"
          stroke="#CBD5E1"
          strokeWidth="1.3"
        />
        <path
          d="M210 204 L222 209 V220 C222 228 217 234 210 237 C203 234 198 228 198 220 V209 L210 204 Z"
          fill="#60A5FA"
        />
        <rect x="190" y="175" width="40" height="10" rx="5" fill="#93C5FD" />

        {/* Ceramic Head, Silver Temple Pods & Glossy Dark Visor */}
        <rect x="158" y="94" width="104" height="78" rx="38" fill="url(#guardianWhiteCeramic)" stroke="#94A3B8" strokeWidth="1.3" />
        <rect x="148" y="122" width="12" height="24" rx="6" fill="#CBD5E1" stroke="#4F46E5" strokeWidth="1.1" />
        <rect x="260" y="122" width="12" height="24" rx="6" fill="#CBD5E1" stroke="#4F46E5" strokeWidth="1.1" />
        <rect x="171" y="112" width="78" height="42" rx="21" fill="#0F172A" />

        {/* Soft-Cyan Illuminated Eyes */}
        <rect x="188" y="126" width="12" height="15" rx="6" fill="#38BDF8" />
        <rect x="220" y="126" width="12" height="15" rx="6" fill="#38BDF8" />
      </svg>
    </div>
  );
}
