import guardian from '../scenes/guardian.webp';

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
      <img src={guardian} alt="" />
    </div>
  );
}
