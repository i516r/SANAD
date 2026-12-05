import { SanadLogo } from './sanad-logo';
import { copy, type Language } from '../lib/copy';

// كتلة العلامة التجارية والتعريف المشتركة بين صفحة الترحيب العامة ومساحة
// العمل المسجلة الفارغة، للحفاظ على اتساق واجهتي البدء.
export function WelcomeIdentity({ language }: { language: Language }) {
  const t = copy[language];
  return <>
    <h1><SanadLogo variant="welcome" /></h1>
    <p className="welcome-description">{t.welcomeDescription}</p>
  </>;
}