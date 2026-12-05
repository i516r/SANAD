import { useEffect, useState } from 'react';
import { Link } from 'wouter';
import { Mail, Moon, Sun, X } from 'lucide-react';
import { WelcomeIdentity } from './WelcomeIdentity';
import type { Language } from '../lib/copy';

type Theme = 'dark' | 'light';

// بيانات المطور المعروضة في نافذة «حول المطور».
const DEVELOPER = {
  name: { ar: 'ريان عبدالرحمن حريصي', en: 'Rayan Abdulrahman Harisi' },
  email: 'sshhjob@gmail.com',
  handle: 'i516r',
};
const SOCIAL = [
  { label: 'X', url: `https://x.com/${DEVELOPER.handle}` },
  { label: 'Instagram', url: `https://instagram.com/${DEVELOPER.handle}` },
  { label: 'TikTok', url: `https://www.tiktok.com/@${DEVELOPER.handle}` },
  { label: 'Snapchat', url: `https://www.snapchat.com/add/${DEVELOPER.handle}` },
];

/**
 * نقطة الدخول العامة للزوار غير المسجلين. تتحكم اللغة في اتجاه المحتوى
 * ونصوص الترحيب (بلغة الواجهة فقط)؛ وتستخدم الروابط التنقل داخل التطبيق
 * للحفاظ على المسار الأساسي نفسه. في الأعلى مبدّلا اللغة والوضع النهاري/الليلي،
 * وفي الأسفل رابط صغير يفتح نافذة «حول المطور».
 */
export function GuestWelcome({ language, onLanguageChange, theme, onThemeChange }: {
  language: Language;
  onLanguageChange: (language: Language) => void;
  theme: Theme;
  onThemeChange: (theme: Theme) => void;
}) {
  const ar = language === 'ar';
  const [aboutOpen, setAboutOpen] = useState(false);
  const themeLabel = theme === 'dark' ? (ar ? 'الوضع النهاري' : 'Light mode') : (ar ? 'الوضع الليلي' : 'Dark mode');

  // Escape يغلق النافذة.
  useEffect(() => {
    if (!aboutOpen) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setAboutOpen(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [aboutOpen]);

  return <div className="app-shell guest-shell" lang={language} dir={ar ? 'rtl' : 'ltr'}>
    <main className="main-panel">
      <header className="topbar guest-topbar">
        <div className="guest-controls">
          <button type="button" className="theme-toggle" data-testid="button-welcome-theme" aria-label={themeLabel} title={themeLabel} onClick={() => onThemeChange(theme === 'dark' ? 'light' : 'dark')}>
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </button>
          <div className="language-toggle btn-group" role="group" aria-label={ar ? 'اللغة' : 'Language'}>
            <button type="button" className={language === 'en' ? 'selected' : ''} data-testid="button-welcome-language-en" aria-pressed={language === 'en'} onClick={() => onLanguageChange('en')}>{ar ? 'إنجليزي' : 'EN'}</button>
            <button type="button" className={language === 'ar' ? 'selected' : ''} data-testid="button-welcome-language-ar" aria-pressed={language === 'ar'} onClick={() => onLanguageChange('ar')}>{ar ? 'عربي' : 'AR'}</button>
          </div>
        </div>
      </header>
       <div className="content-scroll empty-scroll">
         <div className="content-inner container-fluid">
          <section className="welcome guest-welcome" aria-label={ar ? 'مرحبًا بك في سند' : 'Welcome to SANAD'}>
            <WelcomeIdentity language={language} />
             <div className="guest-actions d-flex flex-column flex-md-row">
               <Link href="/login" className="guest-action guest-action-primary btn" data-testid="link-welcome-login">
                <span>{ar ? 'تسجيل الدخول' : 'Log In'}</span>
              </Link>
               <Link href="/signup" className="guest-action guest-action-secondary btn" data-testid="link-welcome-signup">
                <span>{ar ? 'إنشاء حساب' : 'Sign Up'}</span>
              </Link>
            </div>
          </section>
        </div>
      </div>
      <footer className="guest-footer">
        <button type="button" className="developer-link" data-testid="button-about-developer" onClick={() => setAboutOpen(true)}>
          {ar ? 'حول المطور' : 'About the developer'}
        </button>
      </footer>
    </main>

    {aboutOpen && <div className="overlay" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setAboutOpen(false); }}>
      <div className="modal developer-modal" role="dialog" aria-modal="true" aria-labelledby="developer-title">
        <button type="button" className="modal-close" aria-label={ar ? 'إغلاق' : 'Close'} onClick={() => setAboutOpen(false)} autoFocus><X size={16} /></button>
        <div className="modal-kicker">{ar ? 'حول المطور' : 'ABOUT THE DEVELOPER'}</div>
        <h2 id="developer-title">{DEVELOPER.name[language]}</h2>
        <div className="modal-block">
          <h3>{ar ? 'البريد الإلكتروني' : 'Email'}</h3>
          <a className="developer-email" href={`mailto:${DEVELOPER.email}`} dir="ltr"><Mail size={14} /> {DEVELOPER.email}</a>
        </div>
        <div className="modal-block">
          <h3>{ar ? 'مواقع التواصل الاجتماعي' : 'Social media'}</h3>
          <p className="developer-handle"><bdi dir="ltr">@{DEVELOPER.handle}</bdi></p>
          <div className="developer-social">
            {SOCIAL.map(item => <a key={item.label} href={item.url} target="_blank" rel="noopener noreferrer">{item.label}</a>)}
          </div>
        </div>
      </div>
    </div>}
  </div>;
}
