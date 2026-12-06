// الملف الرئيسي للواجهة: يحتوي شاشة المستشار (المحادثات والرسائل)، والتنقل بين
// صفحة الدخول وشاشة المستشار، وحفظ تفضيلات اللغة والوضع الليلي.
import { useEffect, useRef, useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Redirect, Route, Router, Switch, useLocation } from 'wouter';
import { useGetAdvisorStatus, getGetAdvisorStatusQueryKey } from '@workspace/api-client-react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowUp, Check, Clipboard, ClipboardList, FileDown, FileText, Layers3, LogOut, Menu, MessageSquare, Moon, MoreHorizontal, Plus, ShieldCheck, Sun, X } from 'lucide-react';
import { Button, Textarea } from './components/bootstrap-controls';
import { AdvisorMarkdown } from './components/advisor-markdown';
import { SanadLogo, SanadMark } from './components/sanad-logo';
import AuthScreen from './components/AuthScreen';
import { GuestWelcome } from './components/GuestWelcome';
import { WelcomeIdentity } from './components/WelcomeIdentity';
import NotFound from './pages/not-found';
import { useConversations, uid, type Message, type Upload } from './hooks/use-conversations';
import { downloadRequest, privateRequest, RequestError, type Account } from './lib/private-api';
import { copy, textDirection, type Language } from './lib/copy';

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });
const MotionButton = motion.create(Button);

// أنواع صريحة لحالة النوافذ وفشل الإرسال تربط كل انتقال بالمحادثة والرسالة
// المستهدفتين، وتمنع فقدان السياق أثناء تنفيذ العملية.
type Modal = 'about' | 'rename' | 'delete' | null;
type Failure = { chatId: string; messageId: string; text: string; uploads: Upload[]; persisted: boolean; error: string };

// حدود المرفقات مطابقة لحدود الخادم، وتُفحص هنا أولًا لتنبيه المستخدم مبكرًا.
const MAX_FILES = 5;
const MAX_FILE_BYTES = 10 * 1024 * 1024;
const MAX_TOTAL_BYTES = 20 * 1024 * 1024;
const ACCEPTED_FILES = '.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.tsv,.json,image/*';
const ATTACHMENT_ERRORS = {
  ATTACHMENT_TOO_MANY: 'tooManyFiles', ATTACHMENT_TOO_LARGE: 'fileTooLarge', ATTACHMENT_UNSUPPORTED: 'fileUnsupported',
  ATTACHMENT_LEGACY: 'fileLegacy', ATTACHMENT_PROTECTED: 'fileProtected', ATTACHMENT_UNREADABLE: 'fileUnreadable',
  ATTACHMENT_ERROR: 'attachmentError',
} as const;

// قراءة الملف وتحويله إلى base64 لإرساله ضمن جسم الطلب.
function readUpload(file: File): Promise<Upload> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, data: String(reader.result).split(',')[1] ?? '' });
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function fileKind(file: File): 'image' | 'pdf' | 'text' {
  if (file.type.startsWith('image/')) return 'image';
  return file.name.toLowerCase().endsWith('.pdf') ? 'pdf' : 'text';
}
type Theme = 'dark' | 'light';

// اللغة تفضيل للعرض فقط؛ لذلك لا ينبغي لتعذّر التخزين المحلي أن يمنع تشغيل التطبيق.
function readLanguage(): Language {
  try { return localStorage.getItem('project-advisor-language') === 'ar' ? 'ar' : 'en'; }
  catch { return 'en'; }
}

// المظهر كذلك تفضيل عرض فقط؛ يبقى الداكن هو الافتراضي عند تعذّر القراءة.
function readTheme(): Theme {
  try { return localStorage.getItem('project-advisor-theme') === 'light' ? 'light' : 'dark'; }
  catch { return 'dark'; }
}

// تحويل أخطاء إعداد المستشار والاتصال المعروفة إلى رسائل واضحة ومترجمة،
// مع إبقاء تفاصيل الخادم غير المعروفة خارج واجهة المستخدم.
// تسمية اختصار المحادثة الجديدة حسب النظام: ⌘ على أجهزة Apple وCtrl على غيرها.
const SHORTCUT_LABEL = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K';

function errorMessage(error: unknown, t: typeof copy.en | typeof copy.ar): string {
  const value = error as { data?: { code?: string; error?: string }; code?: string; message?: string; status?: number };
  const code = value?.data?.code ?? value?.code;
  const detail = `${value?.data?.error ?? ''} ${value?.message ?? ''}`.toLowerCase();
  if (code === 'KEY_MISSING' || detail.includes('llm_api_key') && (detail.includes('missing') || detail.includes('not configured'))) return t.missingKey;
  if (code === 'KEY_INVALID' || detail.includes('invalid') && detail.includes('key')) return t.invalidKey;
  if (code && code in ATTACHMENT_ERRORS) return t[ATTACHMENT_ERRORS[code as keyof typeof ATTACHMENT_ERRORS]];
  if (code === 'RATE_LIMIT' || value?.status === 429) return t.rateLimit;
  if (code === 'NETWORK_ERROR') return t.connectionError;
  if (value?.status && value.status >= 500 || detail.includes('network') || detail.includes('fetch')) return t.connectionError;
  return t.genericError;
}

// الشاشة الرئيسية بعد تسجيل الدخول: القائمة الجانبية للمحادثات، منطقة الرسائل،
// صندوق الكتابة، وأزرار اللغة والوضع الليلي وتسجيل الخروج.
function Advisor({ user, language, setLanguage, theme, setTheme, onLogout, onSessionExpired }: {
  user: Account; language: Language; setLanguage: (language: Language) => void;
  theme: Theme; setTheme: (theme: Theme) => void;
  onLogout: () => Promise<void>; onSessionExpired: () => void;
}) {
  // مساحة العمل بعد تسجيل الدخول: يتولى الخطاف حالة المحادثات، بينما تبقى
  // الحالات المؤقتة (المسودات والقوائم والنوافذ والانتظار والأخطاء) محلية.
  const reduceMotion = useReducedMotion();
  const t = copy[language];
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [modal, setModal] = useState<Modal>(null);
  const [menuId, setMenuId] = useState<string | null>(null);
  const [targetId, setTargetId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [draft, setDraft] = useState('');
  const [pendingChatId, setPendingChatId] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  // نص رد المستشار أثناء بثه (null = لا يوجد بث حاليًا).
  const [streamingText, setStreamingText] = useState<string | null>(null);
  // المصدر المفتوح لعرض مقتطفه: معرّف الرسالة ورقم المصدر فيها.
  const [openSource, setOpenSource] = useState<{ messageId: string; index: number } | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [operationError, setOperationError] = useState<string | null>(null);
  const [planBusy, setPlanBusy] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const { conversations, current, currentId, isLoading, loadError, refresh, setActiveId, newChat, appendMessage, streamMessage, streamRetry, deleteChat, renameChat } = useConversations();
  const status = useGetAdvisorStatus({ query: { queryKey: getGetAdvisorStatusQueryKey() } });
  const isPending = pendingChatId !== null;

  // قد يكشف أي طلب محمي انتهاء ملف الجلسة بعد التحقق الأولي؛ تُعالج جميع هذه
  // الحالات عبر مسار موحد لمسح الذاكرة المؤقتة وإنهاء الجلسة.
  useEffect(() => {
    if (loadError instanceof RequestError && loadError.status === 401) onSessionExpired();
  }, [loadError, onSessionExpired]);
  // توليد الخطة العامة للمشروع من المحادثة الحالية وتنزيلها كملف Word (قد يستغرق نحو دقيقة).
  async function exportPlan() {
    if (!currentId || planBusy) return;
    setPlanBusy(true);
    setOperationError(null);
    try {
      await downloadRequest(`/conversations/${encodeURIComponent(currentId)}/plan`, 'Project Plan.docx');
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) { onSessionExpired(); return; }
      setOperationError(error instanceof RequestError && error.status === 429 ? t.rateLimit : t.exportPlanError);
    } finally {
      setPlanBusy(false);
    }
  }
  // عرض خطأ عملية (إنشاء/حذف/تعديل)؛ إن كانت الجلسة منتهية (401) نعيد المستخدم لتسجيل الدخول.
  function showOperationError(error: unknown) {
    if (error instanceof RequestError && error.status === 401) { onSessionExpired(); return; }
    setOperationError(errorMessage(error, t));
  }

  // إنشاء محادثة فارغة عملية على الخادم. لا تُمسح المسودة والأخطاء إلا بعد
  // نجاحها، ثم يعاد تركيز لوحة المفاتيح إلى محرر الرسالة.
  async function startNewChat() {
    try {
      setOperationError(null);
      await newChat();
      setDraft('');
      setFailure(null);
      setSidebarOpen(false);
      window.requestAnimationFrame(() => textareaRef.current?.focus());
    } catch (error) { showOperationError(error); }
  }
  // زر تسجيل الخروج: يطلب الخروج من الخادم ويعرض رسالة إن فشل.
  async function handleLogout() {
    setLogoutError(null);
    try { await onLogout(); }
    catch { setLogoutError(t.logoutError); }
  }

  // إبقاء أحدث رسالة ظاهرة مع احترام تفضيل تقليل الحركة؛ تبدأ المحادثة الفارغة
  // المحددة حديثًا من أعلاها.
  useEffect(() => {
    if (current.messages.length === 0) {
      scrollRef.current?.scrollTo({ top: 0, behavior: 'instant' });
    } else {
      bottomRef.current?.scrollIntoView({ behavior: reduceMotion ? 'instant' : 'smooth', block: 'end' });
    }
  }, [currentId, current.messages.length, pendingChatId, failure, reduceMotion]);

  // اختصارات لوحة المفاتيح عامة؛ ينشئ المستمع أثناء العرض ويزال عند التنظيف.
  // يغلق Escape العناصر المؤقتة دون تعديل بيانات المحادثة.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        void startNewChat();
      }
      if (event.key === 'Escape') { setModal(null); setMenuId(null); setSidebarOpen(false); }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  // يشترك الإرسال وإعادة المحاولة في دورة واحدة: تحديد المحادثة قيد التنفيذ،
  // وإرسال الطلب، ثم مطابقة الفشل مع البيانات المحفوظة. لا يعني فشل الرد أن
  // رسالة المستخدم لم تُحفظ؛ لذا يحدّث السجل للتمييز بين سؤال محفوظ ومسودة.
  async function deliver(text: string, chatId: string, messageId: string, isRetry = false, uploads: Upload[] = []) {
    setPendingChatId(chatId);
    setFailure(null);
    try {
      // الإرسال الجديد وإعادة المحاولة كلاهما يُبث ليظهر الرد تدريجيًا.
      const onDelta = (delta: string) => setStreamingText(previous => (previous ?? '') + delta);
      const updated = isRetry
        ? await streamRetry(chatId, messageId, onDelta)
        : await streamMessage(chatId, text, messageId, onDelta, uploads);
      if (updated.messages.at(-1)?.role === 'user') {
        setFailure({ chatId, messageId, text, uploads, persisted: true, error: t.genericError });
      }
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) { onSessionExpired(); return; }
      try {
        const rows = await refresh();
        const chat = rows.find(item => item.id === chatId);
        const index = chat?.messages.findIndex(item => item.id === messageId) ?? -1;
        const persisted = index >= 0;
        if (persisted && chat?.messages.slice(index + 1).some(item => item.role === 'assistant')) {
          setFailure(null);
        } else {
          if (!persisted) setDraft(text);
          setFailure({ chatId, messageId, text, uploads, persisted, error: errorMessage(error, t) });
        }
      } catch {
        setFailure({ chatId, messageId, text, uploads, persisted: false, error: errorMessage(error, t) });
      }
    } finally {
      setPendingChatId(null);
      setStreamingText(null);
    }
  }

  // إضافة ملفات مختارة إلى الرسالة بعد فحص العدد والحجم.
  function addFiles(list: FileList | null) {
    if (!list?.length) return;
    const next = [...files, ...Array.from(list)];
    if (next.length > MAX_FILES) { setOperationError(t.tooManyFiles); return; }
    if (next.some(file => file.size > MAX_FILE_BYTES) || next.reduce((sum, file) => sum + file.size, 0) > MAX_TOTAL_BYTES) { setOperationError(t.fileTooLarge); return; }
    setFiles(next);
  }

  // تُضاف رسالة المستخدم تفاؤليًا لتظهر فورًا. يتيح المعرّف الثابت ربط المحاولة
  // اللاحقة بالرسالة ذاتها، ويُنشأ سجل المحادثة أولًا إذا كانت هذه أول رسالة.
  async function submit(text = draft) {
    const value = text.trim();
    const picked = files;
    if (!value && !picked.length || isPending || value.length > 12000) return;
    if (current.messages.at(-1)?.role === 'user') {
      setOperationError(t.unansweredMessage);
      return;
    }
    let uploads: Upload[] = [];
    try { uploads = await Promise.all(picked.map(readUpload)); }
    catch { setOperationError(t.fileUnreadable); return; }
    let chatId = currentId;
    if (!chatId) {
      setPendingChatId('creating');
      try { chatId = await newChat(); }
      catch (error) { showOperationError(error); setPendingChatId(null); return; }
    }
    const message: Message = { id: uid(), role: 'user', content: value, createdAt: Date.now() };
    if (picked.length) message.attachments = picked.map(file => ({
      id: uid(), name: file.name, kind: fileKind(file), size: file.size,
      url: fileKind(file) === 'image' ? URL.createObjectURL(file) : undefined,
    }));
    appendMessage(chatId, message, (value || picked[0].name).replace(/\s+/g, ' '));
    setDraft('');
    setFiles([]);
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    await deliver(value, chatId, message.id, false, uploads);
  }

  // تستخدم الرسالة المحفوظة التي لم تتلق ردًا نقطة إعادة المحاولة على الخادم.
  // أما إذا لم تُحفظ الرسالة أصلًا، فتعاد إضافتها وإرسالها بمعرّفها الأصلي.
  function retry() {
    if (!visibleFailure || isPending) return;
    const chat = conversations.find(item => item.id === visibleFailure.chatId);
    const message = chat?.messages.find(item => item.id === visibleFailure.messageId);
    if (visibleFailure.persisted && message) void deliver(message.content, visibleFailure.chatId, message.id, true);
    else {
      if (!message) appendMessage(visibleFailure.chatId, { id: visibleFailure.messageId, role: 'user', content: visibleFailure.text, createdAt: Date.now() }, visibleFailure.text);
      setDraft('');
      void deliver(visibleFailure.text, visibleFailure.chatId, visibleFailure.messageId, false, visibleFailure.uploads);
    }
  }

  // يعتمد الحافظة على صلاحيات المتصفح وسياقه؛ يظهر تأكيد وجيز للنسخ الناجح،
  // ولا يسبب غياب دعم الحافظة مشكلة في بقية الواجهة.
  async function copyMessage(message: Message) {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.id);
      window.setTimeout(() => setCopiedId(id => id === message.id ? null : id), 1800);
    } catch { /* clipboard not available in this context */ }
  }

  // تثبيت المحادثة المستهدفة وعنوانها عند فتح النافذة يمنع تطبيق الإجراء على
  // محادثة أخرى إذا تغير الاختيار في الشريط الجانبي.
  function openAction(type: 'rename' | 'delete', id: string) {
    setTargetId(id);
    setRenameValue(conversations.find(chat => chat.id === id)?.title || t.untitled);
    setModal(type);
    setMenuId(null);
  }

  const currentPending = pendingChatId === currentId;
  const unanswered = current.messages.at(-1);
  const visibleFailure = failure?.chatId === currentId ? failure
    : unanswered?.role === 'user' && !currentPending
      ? { chatId: currentId, messageId: unanswered.id, text: unanswered.content, uploads: [], persisted: true, error: t.unansweredMessage }
      : null;
  const suggestionIcons = [Layers3, FileText, ShieldCheck, ClipboardList];
  const orderedChats = [...conversations].sort((a, b) => b.updatedAt - a.updatedAt);
  const isEmpty = current.messages.length === 0;

  // تحميل المحادثات شرط لعرض مساحة العمل؛ عند الفشل نعرض إعادة المحاولة بدل
  // إظهار قائمة فارغة توحي خطأً بعدم وجود محادثات.
  if (isLoading || loadError) {
    return <div className="app-shell app-loading" role="status">
      <SanadLogo />
      <p>{isLoading ? t.checking : t.connectionError}</p>
      {loadError && <button type="button" onClick={() => void refresh().catch(showOperationError)}>{t.retry}</button>}
    </div>;
  }

  // محرر واحد مضبوط الحالة يستخدم في الترحيب والمحادثة. يتبع اتجاه النص أول
  // محرف ذي اتجاه واضح، ويرجع إلى لغة الواجهة حين يكون فارغًا؛ Enter للإرسال
  // وShift+Enter لإضافة سطر.
  function renderComposer() {
    return <div className="composer-container container-fluid">
      <div className="composer">
        {!!files.length && <div className="composer-files">
          {files.map((file, index) => <span className="file-chip" key={`${file.name}-${index}`}>
            <FileText size={14} /><span className="file-chip-name" dir="auto">{file.name}</span>
            <button type="button" className="file-chip-remove" aria-label={t.removeFile} onClick={() => setFiles(files.filter((_, item) => item !== index))}><X size={13} /></button>
          </span>)}
        </div>}
        <input ref={fileInputRef} type="file" hidden multiple accept={ACCEPTED_FILES} data-testid="input-attach" onChange={event => { addFiles(event.target.files); event.target.value = ''; }} />
        <MotionButton type="button" variant="default" whileTap={reduceMotion ? undefined : { scale: .94 }} className="attach-button" data-testid="button-attach" aria-label={t.attach} title={t.attach} disabled={isPending || !!visibleFailure} onClick={() => fileInputRef.current?.click()}><Plus size={20} strokeWidth={2.2} /></MotionButton>
        <Textarea
          className="composer-textarea border-0 bg-transparent shadow-none"
          ref={textareaRef}
          data-testid="input-message"
          aria-label={t.placeholder}
          placeholder={t.placeholder}
          value={draft}
          dir={draft ? textDirection(draft) : language === 'ar' ? 'rtl' : 'ltr'}
          rows={1}
          maxLength={12000}
          onChange={event => { setDraft(event.target.value); event.target.style.height = 'auto'; event.target.style.height = `${Math.min(event.target.scrollHeight, 150)}px`; }}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }}
        />
        <MotionButton type="button" variant="default" whileTap={reduceMotion ? undefined : { scale: .94 }} className="send-button" data-testid="button-send-message" aria-label={t.send} disabled={!draft.trim() && !files.length || isPending || !!visibleFailure} onClick={() => void submit()}><ArrowUp size={20} strokeWidth={2.2} /></MotionButton>
      </div>
      {!isEmpty && <div className="composer-note">{t.disclaimer}</div>}
    </div>;
  }

  return (
     <div className="app-shell">
      {/* طبقتان منفصلتان للقناع والدرج المتحرك؛ يتيح القناع الإغلاق بالنقر
          خارجه، ويتكيف اتجاه حركة الدرج مع اتجاه الكتابة. */}
      <AnimatePresence>{sidebarOpen && <motion.button type="button" className="sidebar-scrim" data-testid="button-close-sidebar" aria-label={t.close} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: reduceMotion ? 0 : .22 }} onClick={() => setSidebarOpen(false)} />}</AnimatePresence>
       <AnimatePresence>{sidebarOpen && <motion.aside className="sidebar d-flex flex-column" aria-label={t.recent} initial={{ x: reduceMotion ? 0 : language === 'ar' ? '100%' : '-100%' }} animate={{ x: 0 }} exit={{ x: reduceMotion ? 0 : language === 'ar' ? '100%' : '-100%' }} transition={{ duration: reduceMotion ? 0 : .3, ease: [0.22, 1, 0.36, 1] }}>
        <div className="sidebar-head">
          <div className="brand">
            <div><SanadLogo /><div className="brand-caption">{t.brandTag}</div></div>
          </div>
          <button className="sidebar-close" data-testid="button-close-menu" aria-label={t.close} onClick={() => setSidebarOpen(false)}><X size={17} /></button>
        </div>
          <MotionButton type="button" variant="default" whileTap={reduceMotion ? undefined : { scale: .97 }} className="new-chat" data-testid="button-new-chat" onClick={() => void startNewChat()}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 9 }}><Plus size={15} />{t.newChat}</span>
          <span className="shortcut">{SHORTCUT_LABEL}</span>
        </MotionButton>
        <div className="section-label">{t.recent}</div>
         <div className="chat-list list-group">
          {orderedChats.map(chat => (
            <motion.div key={chat.id} layout={!reduceMotion} whileHover={reduceMotion ? undefined : { x: language === 'ar' ? -2 : 2 }} transition={{ duration: .18 }} className={`chat-row ${chat.id === currentId ? 'active' : ''}`} data-testid={`row-chat-${chat.id}`}>
              <button className="chat-select" data-testid={`button-select-chat-${chat.id}`} onClick={() => { setActiveId(chat.id); setSidebarOpen(false); setMenuId(null); }}>
                <MessageSquare size={14} strokeWidth={1.7} style={{ flex: 'none' }} />
                <span dir={textDirection(chat.title || t.untitled)}>{chat.title || t.untitled}</span>
              </button>
              <div style={{ position: 'relative', flex: 'none' }}>
                <button className="chat-menu" data-testid={`button-chat-menu-${chat.id}`} aria-label={`${t.rename} / ${t.delete}`} onClick={() => setMenuId(menuId === chat.id ? null : chat.id)}><MoreHorizontal size={15} /></button>
                <AnimatePresence>{menuId === chat.id && (
                  <motion.div className="chat-popover" initial={{ opacity: 0, y: reduceMotion ? 0 : -5 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }} transition={{ duration: reduceMotion ? 0 : .16 }}>
                     <Button type="button" variant="ghost" className="side-foot-button" data-testid={`button-rename-chat-${chat.id}`} onClick={() => openAction('rename', chat.id)}>{t.rename}</Button>
                     <Button type="button" variant="ghost" className="side-foot-button destructive-action" data-testid={`button-delete-chat-${chat.id}`} onClick={() => openAction('delete', chat.id)}>{t.delete}</Button>
                  </motion.div>
                )}</AnimatePresence>
              </div>
            </motion.div>
          ))}
        </div>
         <div className="sidebar-footer">
           <div className="sidebar-bottom-row">
              <div className="sidebar-controls">
                <div className="language-toggle btn-group" role="group" aria-label={language === 'ar' ? 'اللغة' : 'Language'}><button type="button" className={language === 'en' ? 'selected' : ''} data-testid="button-language-en" aria-pressed={language === 'en'} onClick={() => setLanguage('en')}>{language === 'ar' ? 'إنجليزي' : 'EN'}</button><button type="button" className={language === 'ar' ? 'selected' : ''} data-testid="button-language-ar" aria-pressed={language === 'ar'} onClick={() => setLanguage('ar')}>{language === 'ar' ? 'عربي' : 'AR'}</button></div>
                <button type="button" className="theme-toggle" data-testid="button-theme-toggle" aria-label={theme === 'dark' ? t.lightTheme : t.darkTheme} title={theme === 'dark' ? t.lightTheme : t.darkTheme} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}</button>
              </div>
             <div className="status" data-testid="status-advisor"><span className={`status-dot ${status.data?.configured === false || status.isError ? 'warn' : ''}`} />{status.isLoading ? t.checking : status.isError ? t.statusError : status.data?.configured ? t.online : t.offline}</div>
           </div>
            <div className="account-row"><span className="account-email" dir="ltr" title={user.email}>{user.email}</span><button type="button" data-testid="button-logout" onClick={() => void handleLogout()}><LogOut size={15} />{t.logout}</button>{logoutError && <span className="account-error" role="alert">{logoutError}</span>}</div>
            <Button type="button" variant="ghost" className="side-foot-button" data-testid="button-about" onClick={() => { setModal('about'); setSidebarOpen(false); }}><FileText size={15} strokeWidth={1.6} />{t.settings}</Button>
          <div className="sidebar-note">{t.localNote}</div>
        </div>
       </motion.aside>}</AnimatePresence>

       <main className="main-panel d-flex flex-column">
         <header className="topbar d-flex align-items-center">
           <button className="mobile-menu" data-testid="button-open-menu" aria-label={t.menu} aria-expanded={sidebarOpen} onClick={() => setSidebarOpen(value => !value)}><Menu size={21} /></button>
            {!isEmpty && <SanadMark className="sanad-mark topbar-brand-icon" />}
           {!isEmpty && <div className="topbar-heading"><div className="top-title" data-testid="text-chat-title" dir={textDirection(current.title || t.untitled)}>{current.title || t.untitled}</div></div>}
           {!isEmpty && <button type="button" className="plan-export" data-testid="button-export-plan" title={t.exportPlanHint} disabled={planBusy || currentPending} aria-busy={planBusy} onClick={() => void exportPlan()}><FileDown size={16} strokeWidth={1.7} /><span>{planBusy ? t.exportPlanBusy : t.exportPlan}</span></button>}
        </header>

         <div className={`content-scroll ${isEmpty ? 'empty-scroll' : ''}`} ref={scrollRef}>
          <div className="content-inner">
            {/* تظهر أخطاء الحالة والعمليات خارج انتقال الترحيب/المحادثة كي لا
                تختفي رسالة الفشل عند تبديل محتوى المسار المتحرك. */}
            {operationError && <div className="error-card" role="alert">{operationError}<br /><button type="button" onClick={() => setOperationError(null)}>{t.close}</button></div>}
            {status.data?.configured === false && (
              <div className="error-card" role="status" data-testid="status-setup" style={{ margin: '25px 0 0' }}>
                <strong>{t.setupTitle}</strong><br />{t.setupMessage}<br />
                <button data-testid="button-retry-status" onClick={() => void status.refetch()}>{t.setupRetry}</button>
              </div>
            )}
            {status.isError && (
              <div className="error-card" role="status" data-testid="status-connection" style={{ margin: '25px 0 0' }}>
                {t.connectionError}<br /><button data-testid="button-retry-status" onClick={() => void status.refetch()}>{t.statusRetry}</button>
              </div>
            )}
            <AnimatePresence mode="wait" initial={false}>
            {/* تعرض المحادثة الفارغة اقتراحات للبدء، بينما تعرض المحادثة النشطة
                الرسائل ومصادر الإجابات وأدوات إعادة المحاولة. */}
            {current.messages.length === 0 ? (
              <motion.section key={`welcome-${currentId}`} className="welcome" initial={{ opacity: 0, y: reduceMotion ? 0 : 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: reduceMotion ? 0 : -8 }} transition={{ duration: reduceMotion ? 0 : .36, ease: 'easeOut' }}>
                  <WelcomeIdentity language={language} />
                 {renderComposer()}
                  {visibleFailure && <div className="error-card" role="alert" data-testid="status-chat-error">{visibleFailure.error}<br /><button data-testid="button-retry-message" onClick={retry}>{t.retry}</button></div>}
                 <div className="suggestions d-flex flex-wrap justify-content-center">
                  {t.suggestions.map((item, index) => {
                    const Icon = suggestionIcons[index];
                       return <MotionButton type="button" variant="outline" whileTap={reduceMotion ? undefined : { scale: .97 }} className="suggestion" key={index} data-testid={`button-suggestion-${index}`} disabled={isPending} onClick={() => submit(item.prompt)}>
                       <Icon size={15} strokeWidth={1.8} /><span>{item.title}</span>
                      </MotionButton>;
                  })}
                </div>
                 <div className="welcome-footer">{t.disclaimer}</div>
              </motion.section>
            ) : (
              <motion.div key={`chat-${currentId}`} className="chat-content" initial={{ opacity: 0, y: reduceMotion ? 0 : 9 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: reduceMotion ? 0 : .26 }}>
                <div className="day-divider">{new Date(current.messages[0].createdAt).toDateString() === new Date().toDateString() ? t.today : new Date(current.messages[0].createdAt).toLocaleDateString(language === 'ar' ? 'ar' : 'en', { month: 'long', day: 'numeric', year: 'numeric' })}</div>
                {current.messages.map(message => (
                   <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduceMotion ? 0 : .32, ease: 'easeOut' }} className={`message ${message.role}`} key={message.id} data-testid={`message-${message.id}`}>
                      {message.role === 'assistant' && <div className="message-avatar"><SanadMark className="sanad-mark message-avatar__mark" /></div>}
                    <div className="message-body">
                      <div className="message-bubble" dir={textDirection(message.content)}>
                        {/* يعرض Markdown المحدود رد المستشار؛ أما نص المستخدم
                            فيبقى حرفيًا مع الحفاظ على المسافات والأسطر. */}
                        {!!message.attachments?.length && <div className="message-attachments">
                          {message.attachments.map(file => {
                            const href = file.url ?? `/api/conversations/${encodeURIComponent(currentId ?? '')}/attachments/${encodeURIComponent(file.id)}`;
                            return file.kind === 'image'
                              ? <a key={file.id} href={href} target="_blank" rel="noreferrer" className="message-image"><img src={href} alt={file.name} loading="lazy" /></a>
                              : <a key={file.id} href={href} download={file.name} className="file-chip"><FileText size={14} /><span className="file-chip-name" dir="auto">{file.name}</span></a>;
                          })}
                        </div>}
                        {message.role === 'assistant' ? <AdvisorMarkdown content={message.content} /> : !!message.content && <span style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{message.content}</span>}
                        {/* المصادر: الضغط على مصدر له مقتطف يعرض النص الذي استند إليه الرد. */}
                        {message.role === 'assistant' && !!message.sources?.length && (() => {
                          const opened = openSource?.messageId === message.id ? message.sources[openSource.index] : undefined;
                          return <>
                            <div className="sources"><span className="source-label">{t.sources}</span>{message.sources.map((source, index) => source.excerpt
                              ? <button type="button" className={`source-pill${opened === source ? ' active' : ''}`} key={`${source.title}-${index}`} title={source.category} aria-expanded={opened === source} data-testid={`button-source-${message.id}-${index}`} onClick={() => setOpenSource(opened === source ? null : { messageId: message.id, index })}>{source.title}</button>
                              : <span className="source-pill" key={`${source.title}-${index}`} title={source.category}>{source.title}</span>)}</div>
                            {opened?.excerpt && <blockquote className="source-excerpt" dir="auto" data-testid={`text-source-excerpt-${message.id}`}><span className="source-excerpt-category">{opened.category}</span>{opened.excerpt}</blockquote>}
                          </>;
                        })()}
                      </div>
                      <div className="message-meta">
                        <span>{new Date(message.createdAt).toLocaleTimeString(language === 'ar' ? 'ar' : 'en', { hour: 'numeric', minute: '2-digit' })}</span>
                         <Button type="button" variant="ghost" size="sm" data-testid={`button-copy-message-${message.id}`} onClick={() => void copyMessage(message)} aria-label={copiedId === message.id ? t.copied : t.copy}>{copiedId === message.id ? <Check size={12} /> : <Clipboard size={12} />}{copiedId === message.id ? t.copied : t.copy}</Button>
                      </div>
                    </div>
                   </motion.div>
                ))}
                   {currentPending && <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : 8 }} animate={{ opacity: 1, y: 0 }} className="message" role="status" data-testid="status-generating"><div className="message-avatar"><SanadMark className="sanad-mark message-avatar__mark" /></div><div className="message-body"><div className="message-bubble" dir={streamingText ? textDirection(streamingText) : undefined}>{streamingText
                     /* أثناء البث يظهر النص كما وصل؛ وقبل أول جزء تظهر نقاط الكتابة. */
                     ? <div data-testid="text-streaming-reply"><AdvisorMarkdown content={streamingText} /></div>
                     : <div className="typing" aria-label={t.thinking}>{[0, 1, 2].map(index => <motion.span key={index} animate={reduceMotion ? undefined : { y: [0, -6, 0], opacity: [.4, 1, .4] }} transition={{ repeat: Infinity, duration: 1.2, delay: index * .16, ease: 'easeInOut' }} />)}</div>}</div><div className="message-meta">{t.thinking}</div></div></motion.div>}
                {visibleFailure && <div className="error-card" role="alert" data-testid="status-chat-error">{visibleFailure.error}<br /><button data-testid="button-retry-message" onClick={retry}>{t.retry}</button></div>}
               </motion.div>
            )}
            </AnimatePresence>
            <div ref={bottomRef} />
          </div>
        </div>

         {!isEmpty && <div className="composer-area">{renderComposer()}</div>}
      </main>

        {/* هيكل نافذة موحد للمعلومات وإعادة التسمية والحذف؛ النقر على الخلفية
            يغلق النافذة دون تنفيذ الإجراء. */}
        <AnimatePresence>{modal && <motion.div className="overlay" role="presentation" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: reduceMotion ? 0 : .2 }} onMouseDown={event => { if (event.target === event.currentTarget) setModal(null); }}>
         <motion.div className="modal" role="dialog" aria-modal="true" aria-label={modal === 'about' ? t.aboutTitle : modal === 'rename' ? t.renameTitle : t.deleteTitle} initial={{ opacity: 0, y: reduceMotion ? 0 : 14, scale: reduceMotion ? 1 : .98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: reduceMotion ? 0 : 8, scale: reduceMotion ? 1 : .98 }} transition={{ duration: reduceMotion ? 0 : .23 }}>
          <button className="modal-close" data-testid="button-close-modal" aria-label={t.close} onClick={() => setModal(null)}><X size={16} /></button>
          {modal === 'about' ? <>
            <div className="modal-kicker">{t.aboutKicker}</div>
            <h2>{t.aboutTitle}</h2>
            <p>{t.aboutIntro}</p>
            <div className="modal-block"><h3>{t.aboutRagTitle}</h3><p>{t.aboutRag}</p></div>
            <div className="modal-block"><h3>{t.aboutPrivacyTitle}</h3><p>{t.aboutPrivacy}</p></div>
            <div className="modal-block"><h3>{t.aboutCautionTitle}</h3><p>{t.aboutCaution}</p></div>
            <div className="modal-actions"><button data-testid="button-dismiss-about" onClick={() => setModal(null)}>{t.close}</button></div>
          </> : modal === 'rename' ? <>
            <div className="modal-kicker">{t.rename}</div><h2>{t.renameTitle}</h2><p>{t.renameHelp}</p>
              <input className="rename-input form-control" data-testid="input-rename-chat" aria-label={t.nameInput} value={renameValue} maxLength={80} onChange={event => setRenameValue(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && targetId && renameValue.trim()) { void renameChat(targetId, renameValue).then(() => setModal(null)).catch(showOperationError); } }} />
             <div className="modal-actions"><button data-testid="button-cancel-rename" onClick={() => setModal(null)}>{t.cancel}</button><button data-testid="button-save-rename" disabled={!renameValue.trim()} onClick={() => { if (targetId) void renameChat(targetId, renameValue).then(() => setModal(null)).catch(showOperationError); }}>{t.save}</button></div>
          </> : <>
            <div className="modal-kicker">{t.delete}</div><h2>{t.deleteTitle}</h2><p>{t.deleteHelp}</p>
             <div className="modal-actions"><button data-testid="button-cancel-delete" onClick={() => setModal(null)}>{t.cancel}</button><button className="danger" data-testid="button-confirm-delete" onClick={() => { if (targetId) void deleteChat(targetId).then(() => { if (failure?.chatId === targetId) setFailure(null); setModal(null); }).catch(showOperationError); }}>{t.delete}</button></div>
          </>}
         </motion.div>
       </motion.div>}</AnimatePresence>
    </div>
  );
}

// المتحكم بالتنقل: يحفظ اللغة والوضع، يتحقق هل المستخدم مسجّل،
// ويعرض صفحة الدخول/التسجيل أو شاشة المستشار حسب الحالة.
function AppRoutes() {
  const [location, navigate] = useLocation();
  const [language, setLanguage] = useState<Language>(readLanguage);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [user, setUser] = useState<Account | null | undefined>(undefined);
  const [authError, setAuthError] = useState<{ code: string; message?: string } | null>(null);
  const [resetDone, setResetDone] = useState(false);
  const [sessionError, setSessionError] = useState(false);

  // مزامنة لغة المستند واتجاهه مع التفضيل المحفوظ. يضبط RTL تخطيط الصفحة،
  // ويمكن للحقول أو الرسائل المختلطة تجاوز الاتجاه على مستوى العنصر.
  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr';
    try { localStorage.setItem('project-advisor-language', language); } catch { /* presentation preference only */ }
  }, [language]);
  // يُطبَّق المظهر على جذر المستند كي تشمل تجاوزات CSS كل الشاشات.
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('project-advisor-theme', theme); } catch { /* presentation preference only */ }
  }, [theme]);

  // تحديث عنوان المستند ووصفه بحسب المسار الحالي كي لا تبقى بيانات قديمة بعد
  // الانتقال بين صفحات الضيوف وتسجيل الدخول ومساحة العمل.
  useEffect(() => {
    const title = location === '/signup' ? (language === 'ar' ? 'إنشاء حساب | سند' : 'Sign up | SANAD')
      : location === '/login' ? (language === 'ar' ? 'تسجيل الدخول | سند' : 'Log in | SANAD')
        : location === '/forgot' ? (language === 'ar' ? 'استعادة كلمة المرور | سند' : 'Reset password | SANAD')
          : user === null ? (language === 'ar' ? 'مرحبًا بك | سند' : 'Welcome | SANAD')
            : (language === 'ar' ? 'سند | مستشار المشاريع' : 'SANAD | Project Advisor');
    document.title = title;
    document.querySelector('meta[name="description"]')?.setAttribute('content',
      location === '/signup' ? (language === 'ar' ? 'أنشئ مساحة عملك الخاصة للمشاريع في سند.' : 'Create your private SANAD project workspace.')
        : location === '/login' ? (language === 'ar' ? 'سجّل دخولك إلى مساحة عملك الخاصة للمشاريع في سند.' : 'Log in to your private SANAD project workspace.')
          : location === '/forgot' ? (language === 'ar' ? 'استعد كلمة مرور حسابك في سند برمز تحقق يصلك بالبريد.' : 'Reset your SANAD password with a code sent to your email.')
            : user === null ? (language === 'ar' ? 'مرحبًا بك في سند. سجّل دخولك أو أنشئ حسابًا لتبدأ.' : 'Welcome to SANAD. Log in or create an account to begin.')
              : (language === 'ar' ? 'إرشاد خاص لمشاريعك ومحادثات محفوظة مع سند.' : 'Private project guidance and saved conversations with SANAD.'));
  }, [location, language, user]);
  // إشعار نجاح الاستعادة يخص صفحة الدخول فقط ويزول عند مغادرتها.
  useEffect(() => { setAuthError(null); if (location !== '/login') setResetDone(false); }, [location]);

  // undefined تعني أن فحص الجلسة جارٍ، وnull تعني زائرًا مؤكدًا، وAccount تعني
  // جلسة صالحة. تبقي أخطاء الاتصال والخادم واجهة الانتظار مع إمكانية إعادة الفحص.
  async function checkSession() {
    try {
      const result = await privateRequest<{ user: Account }>('/auth/me');
      setUser(result.user);
      setSessionError(false);
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) { setUser(null); setSessionError(false); }
      else { setSessionError(true); }
    }
  }
  useEffect(() => { void checkSession(); }, []);

  // مسح استعلامات المستخدم قبل تبديل الهوية يمنع ظهور بيانات حساب في جلسة حساب آخر.
  const expireSession = () => { queryClient.clear(); setUser(null); setAuthError(null); navigate('/', { replace: true }); };

  // تشترك صفحتا الدخول والتسجيل في نقطة تنفيذ واحدة؛ يمسح النجاح ذاكرة الحساب
  // السابق وينقل المستخدم إلى مساحة العمل.
  async function authenticate(path: '/auth/login' | '/auth/signup', values: unknown) {
    setAuthError(null);
    try {
      const result = await privateRequest<{ user: Account }>(path, 'POST', values);
      queryClient.clear();
      setUser(result.user);
      navigate('/', { replace: true });
    } catch (error) {
      setAuthError(error instanceof RequestError ? { code: error.code, message: error.message } : { code: 'NETWORK_ERROR' });
    }
  }
  // استعادة كلمة المرور: يطلب الأول رمز تحقق يصل بالبريد بلغة الواجهة، ويؤكد
  // الثاني الرمز مع كلمة المرور الجديدة ثم ينقل إلى صفحة الدخول. الأخطاء تُرمى
  // إلى النموذج ليعرضها بلغته.
  async function requestReset(email: string) {
    await privateRequest<{ ok: boolean }>('/auth/forgot-password', 'POST', { email, language });
  }
  async function resetPassword(values: { email: string; code: string; password: string }) {
    await privateRequest<{ ok: boolean }>('/auth/reset-password', 'POST', values);
    setResetDone(true);
    navigate('/login', { replace: true });
  }
  // تسجيل الخروج: إلغاء الجلسة في الخادم ومسح البيانات المخزنة مؤقتًا في المتصفح.
  async function logout() {
    await privateRequest<{ ok: boolean }>('/auth/logout', 'POST');
    queryClient.clear();
    setUser(null);
    setAuthError(null);
    navigate('/', { replace: true });
  }
  return <QueryClientProvider client={queryClient}>
    {/* تختلف المسارات بحسب الجلسة: يرى الضيف الترحيب والدخول والتسجيل فقط،
        بينما يدخل المستخدم مساحة العمل وتعيد مسارات الدخول توجيهه إلى الجذر. */}
    {user === undefined ? <div className="app-shell app-loading" role="status"><SanadLogo /><p>{sessionError ? copy[language].connectionError : copy[language].checking}</p>{sessionError && <button type="button" onClick={() => void checkSession()}>{copy[language].retry}</button>}</div>
      : user === null ? <Switch>
          <Route path="/"><GuestWelcome language={language} onLanguageChange={setLanguage} theme={theme} onThemeChange={setTheme} /></Route>
          <Route path="/login"><AuthScreen mode="login" language={language} onLanguageChange={setLanguage} onSignUp={values => authenticate('/auth/signup', values)} onLogIn={values => authenticate('/auth/login', values)} onForgot={requestReset} onReset={resetPassword} notice={resetDone ? 'resetDone' : null} serverError={authError} onClearError={() => setAuthError(null)} /></Route>
          <Route path="/forgot"><AuthScreen mode="forgot" language={language} onLanguageChange={setLanguage} onSignUp={values => authenticate('/auth/signup', values)} onLogIn={values => authenticate('/auth/login', values)} onForgot={requestReset} onReset={resetPassword} notice={resetDone ? 'resetDone' : null} serverError={authError} onClearError={() => setAuthError(null)} /></Route>
          <Route path="/signup"><AuthScreen mode="signup" language={language} onLanguageChange={setLanguage} onSignUp={values => authenticate('/auth/signup', values)} onLogIn={values => authenticate('/auth/login', values)} onForgot={requestReset} onReset={resetPassword} notice={resetDone ? 'resetDone' : null} serverError={authError} onClearError={() => setAuthError(null)} /></Route>
          <Route><Redirect to="/" replace /></Route>
        </Switch>
        : <Switch>
          <Route path="/"><Advisor key={user.id} user={user} language={language} setLanguage={setLanguage} theme={theme} setTheme={setTheme} onLogout={logout} onSessionExpired={expireSession} /></Route>
          <Route path="/login"><Redirect to="/" replace /></Route>
          <Route path="/signup"><Redirect to="/" replace /></Route>
          <Route path="/forgot"><Redirect to="/" replace /></Route>
          <Route component={NotFound} />
        </Switch>}
  </QueryClientProvider>;
}

// المكوّن الجذري: يلفّ التطبيق بمزوّد React Query والموجّه (Router).
function App() {
  // يمثل BASE_URL مسار النشر الأساسي؛ تمريره إلى wouter يوحّد مسارات التنقل
  // مع عناوين الملفات الثابتة عند استضافة التطبيق تحت مسار فرعي.
  const base = import.meta.env.BASE_URL.replace(/\/$/, '');
  return <Router base={base || undefined}><AppRoutes /></Router>;
}

export default App;