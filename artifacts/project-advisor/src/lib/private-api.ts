export type Account = { id: string; email: string; phone: string };
export type ApiFailure = { code?: string; error?: string };

/** خطأ موحد يحمل حالة HTTP ورمزًا آليًا ثابتًا لاستخدامه في الواجهة. */
export class RequestError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
    this.name = 'RequestError';
  }
}

/**
 * عميل JSON للمسارات الخاصة على النطاق نفسه. تُرفق ملفات تعريف الارتباط
 * للتحقق من الجلسة؛ وتتحول أخطاء الاتصال أو استجابات HTTP غير الناجحة إلى
 * RequestError كي تميز الواجهة بين 401 ورموز API المعروفة وانقطاع الشبكة.
 * استجابة 204 لا تحتوي على جسم JSON عمدًا.
 */
export async function privateRequest<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await send(path, method, body);
  if (response.status === 204) return undefined as T;
  if (!response.ok) throw await failure(response);
  return await response.json().catch(() => null) as T;
}

/** طلب fetch على النطاق نفسه مع ملف ارتباط الجلسة؛ انقطاع الشبكة يصبح NETWORK_ERROR. */
async function send(path: string, method: string, body?: unknown): Promise<Response> {
  try {
    return await fetch(`/api${path}`, {
      method,
      credentials: 'include',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new RequestError(0, 'NETWORK_ERROR', 'Unable to reach the server');
  }
}

/** تحويل استجابة غير ناجحة إلى RequestError برمز الخادم ورسالته إن وُجدا. */
async function failure(response: Response): Promise<RequestError> {
  const payload = await response.json().catch(() => null) as ApiFailure | null;
  return new RequestError(response.status, payload?.code || 'REQUEST_FAILED', payload?.error || response.statusText);
}

/**
 * طلب POST لمسار يبث رده بصيغة NDJSON (كائن JSON في كل سطر)، مثل بث رد المستشار.
 * يستدعي onEvent مع كل كائن فور وصوله. أخطاء ما قبل البث (400/401/409...) تصل
 * كـ JSON عادي فتتحول إلى RequestError مثل privateRequest.
 */
export async function streamRequest<E>(path: string, body: unknown, onEvent: (event: E) => void): Promise<void> {
  const response = await send(path, 'POST', body);
  if (!response.ok || !response.body) throw await failure(response);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffered = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      // قد يصل السطر مقسومًا على دفعتين؛ نعالج الأسطر المكتملة ونُبقي الباقي.
      buffered += decoder.decode(value, { stream: true });
      const lines = buffered.split('\n');
      buffered = lines.pop() ?? '';
      for (const line of lines) if (line.trim()) onEvent(JSON.parse(line) as E);
    }
  } catch (error) {
    if (error instanceof SyntaxError) throw error;
    throw new RequestError(0, 'NETWORK_ERROR', 'The connection was interrupted');
  }
  if (buffered.trim()) onEvent(JSON.parse(buffered) as E);
}

/**
 * طلب POST يعيد ملفًا (مثل خطة المشروع بصيغة Word) ثم يحفظه عبر تنزيل المتصفح.
 * اسم الملف يؤخذ من ترويسة Content-Disposition، وfallbackName بديل إن غابت.
 */
export async function downloadRequest(path: string, fallbackName: string): Promise<void> {
  const response = await send(path, 'POST');
  if (!response.ok) throw await failure(response);
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(response.headers.get('Content-Disposition') ?? '')?.[1];
  let name = fallbackName;
  try { if (encoded) name = decodeURIComponent(encoded); } catch { /* يبقى الاسم البديل */ }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
