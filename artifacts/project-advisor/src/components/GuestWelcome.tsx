import { Link } from 'wouter';
import { Moon, Sun } from 'lucide-react';
import { WelcomeIdentity } from './WelcomeIdentity';
import type { Language } from '../lib/copy';

type Theme = 'dark' | 'light';

/**
 * نقطة الدخول العامة للزوار غير المسجلين. تتحكم اللغة في اتجاه المحتوى
 * ونصوص الترحيب (بلغة الواجهة فقط)؛ وتستخدم الروابط التنقل داخل التطبيق
 * للحفاظ على المسار الأساسي نفسه. في الأعلى مبدّلا اللغة والوضع النهاري/الليلي.
 */
export function GuestWelcome({ language, onLanguageChange, theme, onThemeChange }: {
  language: Language;
  onLanguageChange: (language: Language) => void;
  theme: Theme;
  onThemeChange: (theme: Theme) => void;
}) {
  const ar = language === 'ar';
  const themeLabel = theme === 'dark' ? (ar ? 'الوضع النهاري' : 'Light mode') : (ar ? 'الوضع الليلي' : 'Dark mode');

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
    </main>

  </div>;
}
