import {
  Component,
  type ComponentType,
  type ErrorInfo,
  type ReactNode,
} from 'react';

export interface ErrorFallbackProps {
  error: Error;
  resetError: () => void;
}

// يلتقط حد الأخطاء الصفي أخطاء العرض ودورة الحياة، لا الوعود المرفوضة من
// معالجات الأحداث؛ ويدعم resetKey التعافي عند تغير المسار المالك.
interface ErrorBoundaryProps {
  children: ReactNode;
  FallbackComponent?: ComponentType<ErrorFallbackProps>;
  /** Changing this clears a caught error. Pass the route to recover on navigation. */
  resetKey?: unknown;
}

interface ErrorBoundaryState {
  error: Error | null;
}

function toError(value: unknown): Error {
  // توحيد القيم المرمية غير Error كي تحصل الواجهة والسجلات على رسالة متسقة،
  // حتى عند فشل تحويل القيمة إلى JSON.
  if (value instanceof Error) {
    return value;
  }
  if (typeof value === 'string') {
    return new Error(value);
  }
  try {
    return new Error(JSON.stringify(value));
  } catch {
    return new Error(String(value));
  }
}

// الشاشة الافتراضية عند حدوث خطأ غير متوقع في الواجهة، مع زر للمحاولة مجددًا.
function DefaultFallback({ error, resetError }: ErrorFallbackProps) {
  // لغة الواجهة مضبوطة على جذر المستند؛ تُعرض الرسالة بها فقط.
  const arabic = document.documentElement.lang === 'ar';
  return (
    <div className="app-shell d-flex align-items-center justify-content-center p-4">
      <div className="card sanad-system-card w-100 text-center" style={{ maxWidth: 480 }}>
       <div className="card-body p-4">
        <h1 className="h3">
          {arabic ? 'حدث خطأ ما' : 'Something went wrong'}
        </h1>
        <p className="mt-2">
          {arabic ? 'حدث خطأ في هذا الجزء من التطبيق، وبقية التطبيق تعمل كالمعتاد.' : 'This part of the app hit an error. The rest of the app is still running.'}
        </p>
        {/* Dev only: messages can carry API responses and other internals. */}
        {import.meta.env.DEV ? (
          <pre className="mt-4 overflow-auto rounded p-3 text-start small">
            {error.message || String(error)}
          </pre>
        ) : null}
        <button
          type="button"
          onClick={resetError}
          className="btn sanad-system-button mt-3"
        >
          {arabic ? 'إعادة المحاولة' : 'Try again'}
        </button>
       </div>
      </div>
    </div>
  );
}

export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  // يستدعي React هذا الانتقال عند رمي عنصر تابع خطأ أثناء العرض، لاستبدال
  // الجزء المعطوب بواجهة الاسترداد.
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { error: toError(error) };
  }

  componentDidCatch(error: unknown, info: ErrorInfo): void {
    console.error(
      'ErrorBoundary caught an error:',
      toError(error),
      info.componentStack,
    );
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps): void {
    // عند تغير مفتاح الاسترداد، اسمح بعرض الشجرة مجددًا بدل إبقاء حد الأخطاء
    // عالقًا على الخطأ السابق.
    if (
      this.state.error !== null &&
      prevProps.resetKey !== this.props.resetKey
    ) {
      this.resetError();
    }
  }

  resetError = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (error === null) {
      return this.props.children;
    }
    const Fallback = this.props.FallbackComponent ?? DefaultFallback;
    return <Fallback error={error} resetError={this.resetError} />;
  }
}
