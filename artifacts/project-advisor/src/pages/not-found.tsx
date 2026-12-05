import { AlertCircle } from 'lucide-react';
import { Link } from 'wouter';

// صفحة احتياطية للمستخدم المسجل عند زيارة مسار غير معروف. يعود الرابط إلى
// جذر الموجه مع احترام المسار الأساسي للتطبيق.
export default function NotFound() {
  // لغة الواجهة مضبوطة على جذر المستند؛ تُعرض الصفحة بها فقط.
  const arabic = document.documentElement.lang === 'ar';
  return <main className="app-shell d-flex align-items-center justify-content-center p-4">
    <section className="card sanad-system-card w-100" style={{ maxWidth: 440 }}>
      <div className="card-body p-4">
        <AlertCircle size={28} aria-hidden="true" className="mb-3" />
        <h1 className="h3">{arabic ? 'الصفحة غير موجودة' : 'Page not found'}</h1>
        <p className="mb-4">{arabic ? 'هذه الصفحة ليست ضمن مساحة عملك.' : 'This page isn’t part of your workspace.'}</p>
        <Link href="/" className="btn sanad-system-button">{arabic ? 'العودة إلى مساحة العمل' : 'Return to workspace'}</Link>
      </div>
    </section>
  </main>;
}