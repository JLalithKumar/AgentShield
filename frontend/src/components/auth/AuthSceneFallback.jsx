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
      <svg className="auth-fallback-svg" viewBox="0 0 400 280" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <radialGradient id="authHalo" cx="50%" cy="54%" r="46%">
            <stop offset="0%" stopColor="#E0E7FF" stopOpacity="0.88" />
            <stop offset="60%" stopColor="#EEF2FF" stopOpacity="0.4" />
            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="authBody" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#334155" />
            <stop offset="55%" stopColor="#1E293B" />
            <stop offset="100%" stopColor="#0F172A" />
          </linearGradient>
          <linearGradient id="authPedestalRing" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#4F46E5" />
            <stop offset="50%" stopColor="#38BDF8" />
            <stop offset="100%" stopColor="#6366F1" />
          </linearGradient>
        </defs>

        <rect width="400" height="280" fill="url(#authHalo)" />

        {/* Subtle floor perspective ellipse */}
        <ellipse cx="200" cy="222" rx="145" ry="34" fill="#CBD5E1" fillOpacity="0.35" stroke="#94A3B8" strokeOpacity="0.45" strokeWidth="1" />

        {/* Anodized titanium & graphite pedestal platform */}
        <ellipse cx="200" cy="212" rx="92" ry="22" fill="#94A3B8" stroke="#64748B" strokeWidth="1.5" />
        <ellipse cx="200" cy="206" rx="82" ry="18" fill="#1E293B" stroke="url(#authPedestalRing)" strokeWidth="4" />

        {/* Soft protective optical enclosure arc */}
        <path d="M126 196 V94 C126 60, 274 60, 274 94 V196" fill="#E0F2FE" fillOpacity="0.22" stroke="#94A3B8" strokeWidth="1.2" />

        {/* Machined graphite guardian torso */}
        <path d="M164 156 C164 134, 236 134, 236 156 L228 198 C225 206, 175 206, 172 198 Z" fill="url(#authBody)" stroke="#94A3B8" strokeWidth="1.5" />
        <rect x="184" y="128" width="32" height="8" rx="4" fill="#818CF8" />

        {/* Chest shield emblem */}
        <path d="M200 154 L214 160 V170 C214 179 208 186 200 189 C192 186 186 179 186 170 V160 Z" fill="#38BDF8" stroke="#BAE6FD" strokeWidth="1.2" />

        {/* Machined graphite guardian head + obsidian visor + glowing cyan eyes */}
        <ellipse cx="152" cy="98" rx="7" ry="12" fill="#94A3B8" stroke="#64748B" strokeWidth="1" />
        <ellipse cx="248" cy="98" rx="7" ry="12" fill="#94A3B8" stroke="#64748B" strokeWidth="1" />
        <rect x="157" y="64" width="86" height="66" rx="33" fill="url(#authBody)" stroke="#94A3B8" strokeWidth="1.5" />
        <rect x="167" y="79" width="66" height="34" rx="17" fill="#020617" />
        <rect x="184" y="89" width="9" height="14" rx="4.5" fill="#38BDF8" />
        <rect x="207" y="89" width="9" height="14" rx="4.5" fill="#38BDF8" />
      </svg>
    </div>
  );
}
