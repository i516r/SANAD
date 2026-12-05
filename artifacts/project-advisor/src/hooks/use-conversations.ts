import { useCallback, useEffect, useRef, useState } from 'react';
import { privateRequest, RequestError, streamRequest } from '../lib/private-api';

// مصدر معرفي استند إليه الرد؛ excerpt مقتطف من النص المسترجع (غير موجود في الردود القديمة).
export type Source = { title: string; category: string; excerpt?: string };
// أحداث بث الرد القادمة من الخادم سطرًا سطرًا.
type StreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'done'; conversation: Conversation }
  | { type: 'error'; code: string; error: string };
// يحافظ العميل على شكل المحادثة والطوابع الزمنية الواردة من الخادم. تُنشأ
// معرّفات الرسائل قبل الإرسال كي تربط الواجهة التفاؤلية والمحاولات اللاحقة بالرسالة نفسها.
// مرفق رسالة: url محلي مؤقت للمعاينة قبل أن يعيد الخادم المعرّف المحفوظ.
export type Attachment = { id: string; name: string; kind: 'image' | 'pdf' | 'text'; size: number; url?: string };
// ملف مرفوع ضمن جسم الطلب بصيغة base64.
export type Upload = { name: string; data: string };

export type Message = {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  createdAt: number;
  sources?: Source[];
  attachments?: Attachment[];
};
export type Conversation = { id: string; title: string; createdAt: number; updatedAt: number; messages: Message[] };

// نموذج عرض فارغ عند عدم وجود محادثة؛ لا يُحفظ هذا النموذج على الخادم.
const empty: Conversation = { id: '', title: '', createdAt: 0, updatedAt: 0, messages: [] };
// توليد معرّف فريد (يُستخدم مثلًا لمعرّف الرسالة كي لا تُرسل مرتين).
export const uid = () => crypto.randomUUID();

/**
 * يدير التحميل والاختيار وتعديلات المحادثات المحفوظة على الخادم.
 * يمنع version استجابة تحديث قديمة من استبدال نتيجة أحدث لعملية أخرى
 * (مثل إنشاء محادثة أثناء استمرار التحديث).
 */
export function useConversations() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<Error | null>(null);
  const version = useRef(0);
  // إذا حُذفت المحادثة المختارة، استخدم أول محادثة متاحة أو نموذج العرض الفارغ.
  const currentId = conversations.some(c => c.id === activeId) ? activeId : conversations[0]?.id || '';
  const current = conversations.find(c => c.id === currentId) ?? empty;

  // لا تعتمد إلا نتيجة أحدث طلب تحديث؛ وتبقى الأخطاء متاحة لواجهة التحميل
  // وإعادة المحاولة في المكوّن الأب.
  const refresh = useCallback(async () => {
    const requestVersion = ++version.current;
    try {
      const rows = await privateRequest<Conversation[]>('/conversations');
      if (requestVersion === version.current) {
        setConversations(rows);
        setLoadError(null);
      }
      return rows;
    } catch (error) {
      if (requestVersion === version.current) setLoadError(error instanceof Error ? error : new Error('Unable to load conversations'));
      throw error;
    } finally {
      setIsLoading(false);
    }
  }, []);
  // تحميل المحادثات المحفوظة عند تركيب الخطاف. تتولى الواجهة عرض الخطأ؛ ويمنع
  // catch هنا رفضًا غير معالج من التأثير الذي لا ينتظر النتيجة مباشرة.
  useEffect(() => { void refresh().catch(() => {}); }, [refresh]);

  // أنشئ المحادثة على الخادم أولًا، ثم أضف السجل المعاد واختره لضمان وجود
  // معرّف دائم قبل إرسال الرسائل.
  const newChat = async () => {
    ++version.current;
    const chat = await privateRequest<Conversation>('/conversations', 'POST');
    setConversations(previous => [chat, ...previous]);
    setActiveId(chat.id);
    return chat.id;
  };
  // استبدل البيانات بالنسخة المرجعية من الخادم، وانقل المحادثة المحدثة إلى
  // بداية القائمة ليعكس الشريط الجانبي أحدث نشاط.
  const replaceChat = (updated: Conversation) => {
    ++version.current;
    setConversations(previous => [updated, ...previous.filter(chat => chat.id !== updated.id)]);
  };
  // الإضافة المحلية الفورية تجعل الإرسال سريع الاستجابة. يُشتق العنوان من
  // الرسالة الأولى فقط، ثم تحل بيانات الخادم محل هذا السجل المؤقت.
  const appendMessage = (id: string, message: Message, title?: string) => {
    ++version.current;
    setConversations(previous => previous.map(chat => chat.id === id ? {
      ...chat,
      title: chat.title || title?.slice(0, 48) || '',
      updatedAt: Date.now(),
      messages: [...chat.messages, message],
    } : chat));
  };
  // قراءة رد مبثوث: onDelta تستقبل كل جزء نصي فور وصوله، وعند الاكتمال تُستبدل
  // المحادثة بنسخة الخادم المحفوظة (هي المرجع للمحتوى والحالة والمصادر). خطأ البث يصبح RequestError.
  const streamReply = async (path: string, body: unknown, onDelta: (text: string) => void) => {
    const result: { updated: Conversation | null; failure: RequestError | null } = { updated: null, failure: null };
    await streamRequest<StreamEvent>(path, body, event => {
      if (event.type === 'delta') onDelta(event.text);
      else if (event.type === 'done') result.updated = event.conversation;
      else result.failure = new RequestError(event.code === 'IN_PROGRESS' ? 409 : 502, event.code, event.error);
    });
    if (result.failure) throw result.failure;
    if (!result.updated) throw new RequestError(0, 'NETWORK_ERROR', 'The connection was interrupted');
    replaceChat(result.updated);
    return result.updated;
  };
  // إرسال سؤال جديد مع بث الرد.
  const streamMessage = (id: string, message: string, clientMessageId: string, onDelta: (text: string) => void, attachments: Upload[] = []) =>
    streamReply(`/conversations/${encodeURIComponent(id)}/messages/stream`, attachments.length ? { message, clientMessageId, attachments } : { message, clientMessageId }, onDelta);
  // إعادة توليد رد سؤال محفوظ فشل رده، مع بث الرد أيضًا.
  const streamRetry = (id: string, messageId: string, onDelta: (text: string) => void) =>
    streamReply(`/conversations/${encodeURIComponent(id)}/retry/stream`, { messageId }, onDelta);
  // إعادة التسمية والحذف عمليتان على الخادم. يُنظف العنوان ويحدد طوله؛
  // ويحذف الإجراء الثاني الاختيار إذا كانت المحادثة النشطة هي المحذوفة.
  const renameChat = async (id: string, title: string) => {
    ++version.current;
    const updated = await privateRequest<Conversation>(`/conversations/${encodeURIComponent(id)}`, 'PATCH', { title: title.trim().slice(0, 80) });
    replaceChat(updated);
  };
  // حذف محادثة من الخادم ثم إزالتها من القائمة المعروضة.
  const deleteChat = async (id: string) => {
    ++version.current;
    await privateRequest<void>(`/conversations/${encodeURIComponent(id)}`, 'DELETE');
    setConversations(previous => previous.filter(chat => chat.id !== id));
    if (activeId === id) setActiveId('');
  };
  return { conversations, current, currentId, isLoading, loadError, refresh, setActiveId, newChat, appendMessage, streamMessage, streamRetry, deleteChat, renameChat };
}