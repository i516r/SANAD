import { useEffect, useState, type FormEvent } from 'react';
import { ArrowRight, ArrowUpRight, Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react';
import { Link } from 'wouter';
import { SanadLogo } from './sanad-logo';

type Language = 'en' | 'ar';
type Mode = 'signup' | 'login' | 'forgot';
type Step = 'request' | 'verify';
type Field = 'email' | 'phone' | 'password' | 'code';
type Errors = Partial<Record<Field, string>>;

// النموذج مسؤول عن العرض والتفاعل فقط؛ يتولى المكوّن الأب المسارات وطلبات API،
// ويمرر أخطاء الخادم المعيارية لعرضها باللغة المحددة.
export type AuthScreenProps = {
  mode: Mode;
  language: Language;
  onLanguageChange: (language: Language) => void;
  onSignUp: (values: { email: string; phone: string; password: string }) => Promise<void>;
  onLogIn: (values: { email: string; password: string }) => Promise<void>;
  // استعادة كلمة المرور: طلب رمز التحقق بالبريد ثم تأكيده مع كلمة المرور الجديدة.
  onForgot: (email: string) => Promise<void>;
  onReset: (values: { email: string; code: string; password: string }) => Promise<void>;
  // إشعار نجاح يظهر في صفحة الدخول بعد إتمام الاستعادة.
  notice?: 'resetDone' | null;
  serverError?: { code: string; message?: string } | null;
  onClearError?: () => void;
};

const content = {
  // تجمع هذه السجلات النصوص المترجمة؛ يغير اختيار اللغة التسميات والاتجاه فقط
  // ولا يغير المسار أو سلوك التحقق من الهوية.
  en: {
    language: 'Language',
    eyebrow: 'YOUR PRIVATE PROJECT WORKSPACE',
    headline: <>Clarity for<br /><em>what comes next.</em></>,
    intro: 'A considered space to untangle decisions, pressure-test plans, and move projects forward with confidence.',
    pointOne: 'Grounded project guidance',
    pointTwo: 'A clearer path from question to action',
    private: 'A SPACE TO THINK CLEARLY',
    secure: 'A dedicated place for your project thinking.',
    access: 'WORKSPACE ACCESS',
    signup: 'Create account',
    login: 'Sign in',
    signupTitle: 'Make room for better decisions.',
    loginTitle: 'Welcome back.',
    signupSubtitle: 'Create your account to begin working with your project advisor.',
    loginSubtitle: 'Sign in to return to your project workspace.',
    email: 'Work email',
    emailPlaceholder: 'you@company.com',
    phone: 'Phone number',
    phonePlaceholder: '+966 5X XXX XXXX',
    phoneHint: 'Saudi or international number, including country code.',
    password: 'Password',
    signupPasswordPlaceholder: 'Create a strong password',
    loginPasswordPlaceholder: 'Enter your password',
    showPassword: 'Show password',
    hidePassword: 'Hide password',
    passwordHint: 'At least 8 characters, including letters and numbers.',
    strength: 'Password strength',
    strengthLabels: ['Not set', 'Needs work', 'Getting there', 'Strong', 'Very strong'],
    submitSignup: 'Create your account',
    submitLogin: 'Sign in to workspace',
    submitting: 'Please wait…',
    switchSignup: 'New to SANAD?',
    switchLogin: 'Already have an account?',
    switchSignupAction: 'Create an account',
    switchLoginAction: 'Sign in',
    foot: 'Thoughtful guidance for the work that matters.',
    requiredEmail: 'Enter your email address.',
    invalidEmail: 'Enter a valid email address.',
    requiredPhone: 'Enter your phone number.',
    invalidPhone: 'Enter a valid Saudi or international phone number.',
    requiredPassword: 'Enter your password.',
    weakPassword: 'Password is too weak: use at least 8 characters with both letters and numbers.',
    brandSub: 'PROJECT INTELLIGENCE',
    languageEn: 'EN',
    languageAr: 'AR',
    sectionIndex: 'ACCESS',
    forgotLink: 'Forgot password?',
    forgotTitle: 'Reset your password.',
    forgotSubtitle: 'Enter your account email and we will send you a 6-digit verification code.',
    verifyTitle: 'Check your email.',
    verifySubtitle: 'Enter the verification code and choose a new password.',
    codeSent: 'If an account exists for this email, a verification code is on its way. It is valid for 15 minutes.',
    resent: 'A new verification code has been sent.',
    changeEmail: 'Use a different email',
    code: 'Verification code',
    codePlaceholder: '6-digit code',
    newPassword: 'New password',
    submitForgot: 'Send verification code',
    submitReset: 'Update password',
    resend: 'Resend code',
    switchForgot: 'Remembered your password?',
    resetDone: 'Your password has been updated. Sign in with your new password.',
    requiredCode: 'Enter the verification code.',
    invalidCode: 'The verification code is 6 digits.',
    errors: {
      INVALID_CODE: 'That code is incorrect or has expired. Request a new code and try again.',
      RATE_LIMIT: 'Too many attempts. Please wait a moment and try again.',
      INVALID_CREDENTIALS: 'That email and password do not match. Please try again.',
      INVALID_LOGIN: 'That email and password do not match. Please try again.',
      UNAUTHORIZED: 'Your session could not be verified. Please sign in again.',
      EMAIL_EXISTS: 'An account with this email already exists. Sign in instead.',
      DUPLICATE_EMAIL: 'An account with this email already exists. Sign in instead.',
      EMAIL_ALREADY_EXISTS: 'An account with this email already exists. Sign in instead.',
      USER_EXISTS: 'An account with this email already exists. Sign in instead.',
      PHONE_EXISTS: 'This phone number is already associated with an account.',
      DUPLICATE_PHONE: 'This phone number is already associated with an account.',
      PHONE_ALREADY_EXISTS: 'This phone number is already associated with an account.',
      WEAK_PASSWORD: 'Use at least 8 characters with both letters and numbers.',
      INVALID_EMAIL: 'Enter a valid email address.',
      INVALID_PHONE: 'Enter a valid Saudi or international phone number.',
      RATE_LIMITED: 'Too many attempts. Please wait a moment and try again.',
      TOO_MANY_REQUESTS: 'Too many attempts. Please wait a moment and try again.',
      NETWORK_ERROR: 'Unable to connect. Check your connection and try again.',
      SERVICE_UNAVAILABLE: 'The service is temporarily unavailable. Please try again shortly.',
      UNKNOWN: 'Something went wrong. Please try again.',
    },
  },
  ar: {
    language: 'اللغة',
    eyebrow: 'مساحتك الخاصة لإدارة المشاريع',
    headline: <>وضوحٌ لما<br /><em>يأتي بعد ذلك.</em></>,
    intro: 'مساحة مدروسة لتوضيح القرارات، واختبار الخطط، ودفع مشاريعك إلى الأمام بثقة.',
    pointOne: 'إرشاد يستند إلى المعرفة المهنية',
    pointTwo: 'طريق أوضح من السؤال إلى التنفيذ',
    private: 'مساحة للتفكير بوضوح',
    secure: 'مكان مخصص للتفكير في مشاريعك.',
    access: 'الدخول إلى مساحة العمل',
    signup: 'إنشاء حساب',
    login: 'تسجيل الدخول',
    signupTitle: 'اتخذ قرارات أفضل.',
    loginTitle: 'مرحبًا بعودتك.',
    signupSubtitle: 'أنشئ حسابك لتبدأ العمل مع مستشار مشاريعك.',
    loginSubtitle: 'سجّل دخولك للعودة إلى مساحة مشاريعك.',
    email: 'البريد الإلكتروني للعمل',
    emailPlaceholder: 'you@company.com',
    phone: 'رقم الهاتف',
    phonePlaceholder: '+966 5X XXX XXXX',
    phoneHint: 'رقم سعودي أو دولي مع رمز الدولة.',
    password: 'كلمة المرور',
    signupPasswordPlaceholder: 'أنشئ كلمة مرور قوية',
    loginPasswordPlaceholder: 'أدخل كلمة المرور',
    showPassword: 'إظهار كلمة المرور',
    hidePassword: 'إخفاء كلمة المرور',
    passwordHint: '٨ خانات على الأقل، تتضمن حروفًا وأرقامًا.',
    strength: 'قوة كلمة المرور',
    strengthLabels: ['غير محددة', 'ضعيفة', 'متوسطة', 'قوية', 'قوية جدًا'],
    submitSignup: 'إنشاء حسابك',
    submitLogin: 'الدخول إلى مساحة العمل',
    submitting: 'يرجى الانتظار…',
    switchSignup: 'جديد في سند؟',
    switchLogin: 'لديك حساب بالفعل؟',
    switchSignupAction: 'أنشئ حسابًا',
    switchLoginAction: 'سجّل الدخول',
    foot: 'إرشاد مدروس للعمل الذي يهمك.',
    requiredEmail: 'أدخل بريدك الإلكتروني.',
    invalidEmail: 'أدخل بريدًا إلكترونيًا صحيحًا.',
    requiredPhone: 'أدخل رقم هاتفك.',
    invalidPhone: 'أدخل رقم هاتف سعوديًا أو دوليًا صحيحًا.',
    requiredPassword: 'أدخل كلمة المرور.',
    weakPassword: 'كلمة المرور ضعيفة: يجب ألا تقل عن ٨ خانات وأن تتضمن حروفًا وأرقامًا.',
    brandSub: 'ذكاء إدارة المشاريع',
    languageEn: 'إنجليزي',
    languageAr: 'عربي',
    sectionIndex: 'الدخول',
    forgotLink: 'نسيت كلمة المرور؟',
    forgotTitle: 'استعد كلمة المرور.',
    forgotSubtitle: 'أدخل بريد حسابك وسنرسل إليك رمز تحقق من ٦ أرقام.',
    verifyTitle: 'تحقق من بريدك.',
    verifySubtitle: 'أدخل رمز التحقق واختر كلمة مرور جديدة.',
    codeSent: 'إن كان لهذا البريد حساب فسيصله رمز التحقق خلال لحظات، وهو صالح لمدة ١٥ دقيقة.',
    resent: 'أُرسل رمز تحقق جديد.',
    changeEmail: 'استخدام بريد آخر',
    code: 'رمز التحقق',
    codePlaceholder: 'الرمز المكوّن من ٦ أرقام',
    newPassword: 'كلمة المرور الجديدة',
    submitForgot: 'إرسال رمز التحقق',
    submitReset: 'تحديث كلمة المرور',
    resend: 'إعادة إرسال الرمز',
    switchForgot: 'تذكرت كلمة المرور؟',
    resetDone: 'تم تحديث كلمة المرور. سجّل الدخول بكلمة المرور الجديدة.',
    requiredCode: 'أدخل رمز التحقق.',
    invalidCode: 'رمز التحقق مكوّن من ٦ أرقام.',
    errors: {
      INVALID_CODE: 'الرمز غير صحيح أو انتهت صلاحيته. اطلب رمزًا جديدًا وحاول مجددًا.',
      RATE_LIMIT: 'محاولات كثيرة جدًا. انتظر قليلًا ثم حاول مجددًا.',
      INVALID_CREDENTIALS: 'البريد الإلكتروني أو كلمة المرور غير صحيحين. حاول مجددًا.',
      INVALID_LOGIN: 'البريد الإلكتروني أو كلمة المرور غير صحيحين. حاول مجددًا.',
      UNAUTHORIZED: 'تعذر التحقق من جلستك. سجّل الدخول مجددًا.',
      EMAIL_EXISTS: 'يوجد حساب بهذا البريد الإلكتروني. سجّل الدخول بدلًا من ذلك.',
      DUPLICATE_EMAIL: 'يوجد حساب بهذا البريد الإلكتروني. سجّل الدخول بدلًا من ذلك.',
      EMAIL_ALREADY_EXISTS: 'يوجد حساب بهذا البريد الإلكتروني. سجّل الدخول بدلًا من ذلك.',
      USER_EXISTS: 'يوجد حساب بهذا البريد الإلكتروني. سجّل الدخول بدلًا من ذلك.',
      PHONE_EXISTS: 'رقم الهاتف هذا مرتبط بحساب آخر.',
      DUPLICATE_PHONE: 'رقم الهاتف هذا مرتبط بحساب آخر.',
      PHONE_ALREADY_EXISTS: 'رقم الهاتف هذا مرتبط بحساب آخر.',
      WEAK_PASSWORD: 'استخدم ٨ خانات على الأقل تتضمن حروفًا وأرقامًا.',
      INVALID_EMAIL: 'أدخل بريدًا إلكترونيًا صحيحًا.',
      INVALID_PHONE: 'أدخل رقم هاتف سعوديًا أو دوليًا صحيحًا.',
      RATE_LIMITED: 'محاولات كثيرة جدًا. انتظر قليلًا ثم حاول مجددًا.',
      TOO_MANY_REQUESTS: 'محاولات كثيرة جدًا. انتظر قليلًا ثم حاول مجددًا.',
      NETWORK_ERROR: 'تعذر الاتصال. تحقق من اتصالك وحاول مجددًا.',
      SERVICE_UNAVAILABLE: 'الخدمة غير متاحة مؤقتًا. حاول مجددًا بعد قليل.',
      UNKNOWN: 'حدث خطأ ما. حاول مجددًا.',
    },
  },
};

// مقياس إرشادي محلي لا يمثل قرارًا أمنيًا؛ يفرض التحقق عند التسجيل الحد الفعلي
// وهو 8 محارف على الأقل مع أحرف وأرقام.
function passwordScore(password: string): number {
  if (!password) return 0;
  let score = 0;
  if (password.length >= 8) score++;
  if (password.length >= 8 && /\p{L}/u.test(password) && /\d/.test(password)) score++;
  if (password.length >= 16) score++;
  if (/[^\p{L}\p{N}\s]/u.test(password) || (/[a-z]/.test(password) && /[A-Z]/.test(password))) score++;
  return score;
}

// توحيد صيغة رمز الخادم قبل البحث عن ترجمته؛ تعرض رسالة عامة للرموز المجهولة.
function localizedError(code: string, language: Language): string {
  const messages = content[language].errors;
  const normalized = code.toUpperCase().replace(/[\s-]+/g, '_');
  return messages[normalized as keyof typeof messages] ?? messages.UNKNOWN;
}

// الرمز يُكتب أحيانًا بلوحة مفاتيح عربية؛ نحوّل ٠-٩ إلى 0-9 قبل الفحص والإرسال.
function asciiDigits(value: string): string {
  return value.trim().replace(/[٠-٩]/g, digit => String(digit.charCodeAt(0) - 0x660));
}

// استخراج رمز الخطأ المعياري من الرفض أيًّا كان شكله.
function failureCode(error: unknown): string {
  const failure = error as { code?: string; data?: { code?: string }; response?: { data?: { code?: string } }; status?: number };
  return failure?.code ?? failure?.data?.code ?? failure?.response?.data?.code ?? (failure?.status === 429 ? 'RATE_LIMITED' : 'UNKNOWN');
}

// شاشة تسجيل الدخول وإنشاء الحساب واستعادة كلمة المرور: نموذج واحد تتغير حقوله
// بحسب الوضع، مع التحقق من المدخلات وعرض الأخطاء باللغة المختارة.
export default function AuthScreen({ mode, language, onLanguageChange, onSignUp, onLogIn, onForgot, onReset, notice, serverError, onClearError }: AuthScreenProps) {
  // تبقي القيم المضبوطة التحقق ورسائل الخطأ المتاحة متزامنة. يؤخر touched
  // الخطأ حتى مغادرة الحقل، ويعرض attempted الأخطاء كلها بعد الإرسال؛ وتمنع
  // pending تكرار الطلب أثناء تنفيذه.
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  // الاستعادة خطوتان: طلب الرمز بالبريد ثم إدخاله مع كلمة المرور الجديدة.
  const [step, setStep] = useState<Step>('request');
  const [resent, setResent] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [touched, setTouched] = useState<Partial<Record<Field, boolean>>>({});
  const [attempted, setAttempted] = useState(false);
  const [pending, setPending] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const t = content[language];
  const verifying = mode === 'forgot' && step === 'verify';
  const needsPassword = mode !== 'forgot' || verifying;
  // كلمة مرور جديدة (تسجيل أو استعادة) تخضع للسياسة ويظهر معها مقياس القوة.
  const choosingPassword = mode === 'signup' || verifying;

  // الانتقال بين الأوضاع يبدأ نموذجًا نظيفًا؛ يبقى البريد فقط كي لا يعيد
  // المستخدم كتابته عند الانتقال من الدخول إلى «نسيت كلمة المرور».
  useEffect(() => {
    setStep('request');
    setCode('');
    setPassword('');
    setShowPassword(false);
    setResent(false);
    setTouched({});
    setAttempted(false);
    setRequestError(null);
  }, [mode]);

  // يختلف التحقق بحسب الوضع: البريد مطلوب دائمًا، ويضيف التسجيل فحص رقم سعودي
  // أو دولي، وتضيف خطوة التحقق رمزًا من 6 أرقام؛ وسياسة كلمة المرور تُطبق عند
  // اختيار كلمة جديدة فقط. يجري التحقق قبل تطبيع القيم وإرسالها.
  const validate = (): Errors => {
    const errors: Errors = {};
    if (!email.trim()) errors.email = t.requiredEmail;
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) errors.email = t.invalidEmail;
    if (mode === 'signup') {
      const compactPhone = phone.replace(/[\s().-]/g, '');
      if (!compactPhone) errors.phone = t.requiredPhone;
      else if (!/^05\d{8}$/.test(compactPhone) && !/^\+[1-9]\d{7,14}$/.test(compactPhone)) errors.phone = t.invalidPhone;
    }
    if (verifying) {
      const digits = asciiDigits(code);
      if (!digits) errors.code = t.requiredCode;
      else if (!/^\d{6}$/.test(digits)) errors.code = t.invalidCode;
    }
    if (needsPassword) {
      if (!password) errors.password = t.requiredPassword;
      else if (choosingPassword && (password.length < 8 || !/[\p{L}]/u.test(password) || !/\d/.test(password))) errors.password = t.weakPassword;
    }
    return errors;
  };

  const errors = validate();
  // لا نُظهر خطأ الحقل إلا بعد أن يلمسه المستخدم أو يحاول الإرسال.
  const visibleError = (field: Field) => (attempted || touched[field]) ? errors[field] : undefined;
  const serverMessage = serverError ? localizedError(serverError.code, language) : requestError ? localizedError(requestError, language) : null;
  const strength = passwordScore(password);

  // يزيل التحرير رسائل الخادم القديمة فورًا؛ ويزيل الاستدعاء الاختياري أخطاء
  // المكوّن الأب إلى جانب أخطاء الطلب المحلية.
  function clearRemoteError() {
    setRequestError(null);
    onClearError?.();
  }

  // بدء خطوة من خطوتي الاستعادة بحقول نظيفة دون أخطاء ظاهرة.
  function enterStep(next: Step) {
    setStep(next);
    setCode('');
    setPassword('');
    setResent(false);
    setTouched({});
    setAttempted(false);
  }

  // انتقال إرسال النموذج: منع تنقل المتصفح، وإظهار التحقق، وتطبيع البريد
  // والهاتف، واستدعاء الإجراء المناسب، وترجمة رموز الرفض، ثم إنهاء حالة الانتظار.
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setAttempted(true);
    clearRemoteError();
    const invalid = Object.keys(validate());
    if (invalid.length) {
      // نقل التركيز إلى أول حقل خاطئ كي لا يبدو الزر بلا استجابة.
      document.getElementById(`auth-${['email', 'phone', 'code', 'password'].find(field => invalid.includes(field))}`)?.focus();
      return;
    }
    setPending(true);
    try {
      const cleanEmail = email.trim().toLowerCase();
      if (mode === 'signup') await onSignUp({ email: cleanEmail, phone: phone.replace(/[\s().-]/g, ''), password });
      else if (mode === 'login') await onLogIn({ email: cleanEmail, password });
      else if (verifying) await onReset({ email: cleanEmail, code: asciiDigits(code), password });
      else { await onForgot(cleanEmail); enterStep('verify'); }
    } catch (error) {
      setRequestError(failureCode(error));
    } finally {
      setPending(false);
    }
  }

  // طلب رمز جديد للبريد نفسه؛ الرمز الجديد يبطل السابق.
  async function resendCode() {
    if (pending) return;
    clearRemoteError();
    setResent(false);
    setPending(true);
    try {
      await onForgot(email.trim().toLowerCase());
      setResent(true);
    } catch (error) {
      setRequestError(failureCode(error));
    } finally {
      setPending(false);
    }
  }

  const title = mode === 'signup' ? t.signupTitle : mode === 'login' ? t.loginTitle : verifying ? t.verifyTitle : t.forgotTitle;
  const subtitle = mode === 'signup' ? t.signupSubtitle : mode === 'login' ? t.loginSubtitle : verifying ? t.verifySubtitle : t.forgotSubtitle;
  const submitLabel = mode === 'signup' ? t.submitSignup : mode === 'login' ? t.submitLogin : verifying ? t.submitReset : t.submitForgot;

  return (
    // يحدد الاتجاه الخارجي تخطيط الصفحة؛ وتبقى حقول البريد والهاتف وكلمة
    // المرور من اليسار إلى اليمين لأن قيمها ذات صيغة لاتينية.
    <main className="auth-screen" dir={language === 'ar' ? 'rtl' : 'ltr'} lang={language}>
       <div className="auth-screen__shell container-fluid px-0">
         <header className="auth-screen__header d-flex align-items-center justify-content-between">
          <div className="auth-screen__brand"><SanadLogo /><span className="auth-screen__brand-sub">{t.brandSub}</span></div>
           <div className="auth-screen__language btn-group" role="group" aria-label={t.language}>
            <button type="button" data-testid="button-auth-language-en" aria-pressed={language === 'en'} className={language === 'en' ? 'is-active' : ''} onClick={() => onLanguageChange('en')}>{t.languageEn}</button>
            <span aria-hidden="true" />
            <button type="button" data-testid="button-auth-language-ar" aria-pressed={language === 'ar'} className={language === 'ar' ? 'is-active' : ''} onClick={() => onLanguageChange('ar')}>{t.languageAr}</button>
          </div>
        </header>

         <div className="auth-screen__layout">
          <section className="auth-screen__editorial" aria-labelledby="auth-headline">
            <div className="auth-screen__edition"><span className="auth-screen__edition-line" />SANAD <span>—</span> 01 / 02</div>
            <div className="auth-screen__hero">
              <div className="auth-screen__eyebrow"><span className="auth-screen__red-square" />{t.eyebrow}</div>
              <h1 id="auth-headline">{t.headline}</h1>
              <p>{t.intro}</p>
              <div className="auth-screen__principles">
                <div><span>01</span>{t.pointOne}<ArrowUpRight size={17} strokeWidth={1.6} aria-hidden="true" /></div>
                <div><span>02</span>{t.pointTwo}<ArrowUpRight size={17} strokeWidth={1.6} aria-hidden="true" /></div>
              </div>
            </div>
            <div className="auth-screen__editorial-foot"><div className="auth-screen__foot-icon"><ShieldCheck size={20} strokeWidth={1.6} aria-hidden="true" /></div><div><strong>{t.private}</strong><span>{t.secure}</span></div></div>
          </section>

          <section className="auth-screen__form-region" aria-labelledby="auth-form-heading">
            <div className="auth-screen__form-top"><span className="auth-screen__section-index">02 <span>/</span> {t.sectionIndex}</span><LockKeyhole size={17} strokeWidth={1.5} aria-hidden="true" /></div>
            <div className="auth-screen__form-body">
              <div className="auth-screen__kicker">{t.access}</div>
              <h2 id="auth-form-heading">{title}</h2>
              <p className="auth-screen__form-description">{subtitle}</p>

               <form noValidate onSubmit={handleSubmit} className="auth-screen__form">
                {mode === 'login' && notice === 'resetDone' && !serverMessage && <div className="auth-screen__notice" role="status" data-testid="notice-auth-reset-done">{t.resetDone}</div>}
                {verifying ? <div className="auth-screen__notice" role="status" data-testid="notice-auth-code-sent">
                  <span>{resent ? t.resent : t.codeSent}</span>
                  <strong dir="ltr">{email.trim().toLowerCase()}</strong>
                  <button type="button" className="auth-screen__text-button" data-testid="button-auth-change-email" disabled={pending} onClick={() => { enterStep('request'); clearRemoteError(); }}>{t.changeEmail}</button>
                </div> : <div className="auth-screen__field">
                  <label htmlFor="auth-email">{t.email}</label>
                   <input className="form-control" id="auth-email" data-testid="input-auth-email" type="email" inputMode="email" autoComplete="email" dir="ltr" placeholder={t.emailPlaceholder} value={email} aria-invalid={!!visibleError('email')} aria-describedby={visibleError('email') ? 'auth-email-error' : undefined} onBlur={() => setTouched(current => ({ ...current, email: true }))} onChange={event => { setEmail(event.target.value); clearRemoteError(); }} />
                  {visibleError('email') && <span className="auth-screen__field-error" id="auth-email-error" role="alert" data-testid="error-auth-email">{visibleError('email')}</span>}
                </div>}
                {mode === 'signup' && <div className="auth-screen__field">
                  <label htmlFor="auth-phone">{t.phone}</label>
                   <input className="form-control" id="auth-phone" data-testid="input-auth-phone" type="tel" inputMode="tel" autoComplete="tel" dir="ltr" placeholder={t.phonePlaceholder} value={phone} aria-invalid={!!visibleError('phone')} aria-describedby={visibleError('phone') ? 'auth-phone-error' : 'auth-phone-hint'} onBlur={() => setTouched(current => ({ ...current, phone: true }))} onChange={event => { setPhone(event.target.value); clearRemoteError(); }} />
                  {visibleError('phone') ? <span className="auth-screen__field-error" id="auth-phone-error" role="alert" data-testid="error-auth-phone">{visibleError('phone')}</span> : <span className="auth-screen__field-hint" id="auth-phone-hint">{t.phoneHint}</span>}
                </div>}
                {verifying && <div className="auth-screen__field">
                  <label htmlFor="auth-code">{t.code}</label>
                   <input className="form-control auth-screen__code" id="auth-code" data-testid="input-auth-code" type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6} dir="ltr" placeholder={t.codePlaceholder} value={code} aria-invalid={!!visibleError('code')} aria-describedby={visibleError('code') ? 'auth-code-error' : undefined} onBlur={() => setTouched(current => ({ ...current, code: true }))} onChange={event => { setCode(event.target.value); clearRemoteError(); }} />
                  {visibleError('code') && <span className="auth-screen__field-error" id="auth-code-error" role="alert" data-testid="error-auth-code">{visibleError('code')}</span>}
                </div>}
                {needsPassword && <div className="auth-screen__field">
                  <label htmlFor="auth-password">{verifying ? t.newPassword : t.password}</label>
                  <div className="auth-screen__password-wrap">
                     <input className="form-control" id="auth-password" data-testid="input-auth-password" type={showPassword ? 'text' : 'password'} autoComplete={choosingPassword ? 'new-password' : 'current-password'} dir="ltr" placeholder={choosingPassword ? t.signupPasswordPlaceholder : t.loginPasswordPlaceholder} value={password} aria-invalid={!!visibleError('password')} aria-describedby={visibleError('password') ? 'auth-password-error' : choosingPassword ? 'auth-password-hint auth-password-strength' : undefined} onBlur={() => setTouched(current => ({ ...current, password: true }))} onChange={event => { setPassword(event.target.value); clearRemoteError(); }} />
                    <button type="button" className="auth-screen__reveal" data-testid="button-auth-toggle-password" aria-label={showPassword ? t.hidePassword : t.showPassword} aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}>{showPassword ? <EyeOff size={18} strokeWidth={1.7} /> : <Eye size={18} strokeWidth={1.7} />}</button>
                  </div>
                  {visibleError('password') && <span className="auth-screen__field-error" id="auth-password-error" role="alert" data-testid="error-auth-password">{visibleError('password')}</span>}
                  {choosingPassword && <div className="auth-screen__strength" id="auth-password-strength" aria-label={`${t.strength}: ${t.strengthLabels[strength]}`}>
                    <div className="auth-screen__strength-bars" aria-hidden="true">{[1, 2, 3, 4].map(index => <span key={index} className={index <= strength ? `is-filled level-${strength}` : ''} />)}</div>
                    <span>{t.strengthLabels[strength]}</span>
                  </div>}
                  {choosingPassword && !visibleError('password') && <span className="auth-screen__field-hint" id="auth-password-hint">{t.passwordHint}</span>}
                  {mode === 'login' && <Link href="/forgot" className="auth-screen__forgot" data-testid="link-auth-forgot" aria-disabled={pending} onClick={event => { if (pending) event.preventDefault(); else clearRemoteError(); }}>{t.forgotLink}</Link>}
                </div>}

                 {serverMessage && <div className="auth-screen__server-error alert" role="alert" data-testid="error-auth-server">{serverMessage}</div>}
                 <button type="submit" className="auth-screen__submit btn btn-primary" data-testid="button-auth-submit" disabled={pending} aria-busy={pending}>{pending ? t.submitting : submitLabel}<ArrowRight size={19} strokeWidth={1.8} aria-hidden="true" /></button>
                 {verifying && <button type="button" className="auth-screen__text-button auth-screen__resend" data-testid="button-auth-resend" disabled={pending} onClick={() => void resendCode()}>{t.resend}</button>}
              </form>

              <div className="auth-screen__switch">{mode === 'signup' ? t.switchLogin : mode === 'login' ? t.switchSignup : t.switchForgot} <Link href={mode === 'login' ? '/signup' : '/login'} data-testid={mode === 'login' ? 'link-auth-signup' : 'link-auth-login'} aria-disabled={pending} onClick={event => { if (pending) event.preventDefault(); else clearRemoteError(); }}>{mode === 'login' ? t.switchSignupAction : t.switchLoginAction}</Link></div>
            </div>
            <div className="auth-screen__form-foot"><span>© {new Date().getFullYear()} SANAD</span><span>{t.foot}</span></div>
          </section>
        </div>
      </div>
    </main>
  );
}
