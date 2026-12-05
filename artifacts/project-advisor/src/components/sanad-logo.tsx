type SanadLogoProps = { variant?: 'sidebar' | 'welcome' };

// رمز SANAD: حرف S من شريط مطوي. الأوجه والطيّات تأخذ ألوانها من CSS
// (--logo-face و--logo-fold) فينعكس اللونان تلقائيًا بين الوضع الداكن والفاتح.
export function SanadMark({ className = 'sanad-mark' }: { className?: string }) {
  return (
    <svg className={className} viewBox="17 12 66 76" aria-hidden="true" focusable="false">
      <g className="sanad-mark__fold" strokeWidth="2.4" strokeLinejoin="round">
        <path d="M30 18 L36 30 L36 44 L24 50 L24 30 Z" />
        <path d="M76 56 L64 56 L64 70 L70 82 L76 76 Z" />
      </g>
      <g className="sanad-mark__face" strokeWidth="2.4" strokeLinejoin="round">
        <path d="M30 18 H78 L72 30 H36 Z" />
        <path d="M24 50 L36 44 H70 L76 56 H30 Z" />
        <path d="M28 70 H64 L70 82 H22 Z" />
      </g>
    </svg>
  );
}

export function SanadLogo({ variant = 'sidebar' }: SanadLogoProps) {
  return (
    <span className={`sanad-lockup ${variant === 'welcome' ? 'welcome-lockup' : ''}`} role="img" aria-label="SANAD">
      <SanadMark />
      <span className="sanad-wordmark" aria-hidden="true">SANAD</span>
    </span>
  );
}
