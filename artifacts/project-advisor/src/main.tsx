import { createRoot } from 'react-dom/client';

import App from './App';
import { ErrorBoundary } from '@/components/error-boundary';

import 'bootstrap/dist/css/bootstrap.min.css';
import './components/auth-screen.css';
import './index.css';

// تركيب شجرة التطبيق ذات المسارات داخل حد أخطاء أخير. يُحمّل Bootstrap أولًا،
// ثم تضبط أنماط التطبيق عناصره لتتلاءم مع سمة SANAD الداكنة.
createRoot(document.getElementById('root')!, {
  // Keeps caught errors off reportError(), which would raise the dev overlay.
  onCaughtError: (error, errorInfo) => {
    console.error(error, errorInfo.componentStack);
  },
}).render(
  <ErrorBoundary>
    <App />
  </ErrorBoundary>,
);
