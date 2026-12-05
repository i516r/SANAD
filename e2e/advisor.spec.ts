// اختبارات واجهة حقيقية في المتصفح (Playwright). خادم Python غير مطلوب:
// نعترض طلبات /api ونرد عليها من "خادم وهمي" صغير داخل الاختبار، فتبقى
// الاختبارات سريعة وثابتة ولا تستهلك مفتاح النموذج اللغوي.
import { expect, test, type Page, type Route } from '@playwright/test';

const user = { id: '11111111-1111-4111-8111-111111111111', email: 'member@example.com', phone: '+966512345678' };
type Message = { id: string; role: 'user' | 'assistant'; content: string; createdAt: number; sources?: object[] };
type Conversation = { id: string; title: string; createdAt: number; updatedAt: number; messages: Message[] };

// سلوك رد المستشار في كل اختبار: رد ناجح بأجزاء، أو خطأ.
type AdvisorBehaviour = { deltas: string[]; sources?: object[] } | { error: { code: string; error: string } };

// يثبّت خادمًا وهميًا لمسارات /api ويعيد سجلًا بالرسائل المرسلة.
// advisor: سلوك واحد لكل الطلبات، أو advisors: سلوك لكل طلب بالترتيب (الأخير يتكرر).
async function mockApi(page: Page, options: { signedIn: boolean; advisor?: AdvisorBehaviour; advisors?: AdvisorBehaviour[] }) {
  const conversations: Conversation[] = [];
  const behaviours = [...(options.advisors ?? [options.advisor ?? { deltas: ['OK'] }])];
  const nextBehaviour = () => (behaviours.length > 1 ? behaviours.shift()! : behaviours[0]);
  // يبني أسطر NDJSON للرد: أجزاء ثم المحادثة المحفوظة، أو حدث خطأ.
  const replyLines = (chat: Conversation) => {
    const advisor = nextBehaviour();
    const lines: object[] = [];
    if ('error' in advisor) lines.push({ type: 'error', ...advisor.error });
    else {
      advisor.deltas.forEach(text => lines.push({ type: 'delta', text }));
      chat.messages.push({ id: '33333333-3333-4333-8333-333333333333', role: 'assistant', content: advisor.deltas.join(''), createdAt: Date.now(), sources: advisor.sources });
      lines.push({ type: 'done', conversation: chat });
    }
    return lines.map(line => JSON.stringify(line)).join('\n') + '\n';
  };
  const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, json: body });
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api/, '');
    const method = request.method();
    if (path === '/auth/me') return options.signedIn ? json(route, { user }) : json(route, { code: 'UNAUTHORIZED', error: 'Sign in.' }, 401);
    if (path === '/advisor/status') return json(route, { configured: true });
    if (path === '/conversations' && method === 'GET') return json(route, conversations);
    if (path === '/conversations' && method === 'POST') {
      const chat: Conversation = { id: '22222222-2222-4222-8222-222222222222', title: '', createdAt: Date.now(), updatedAt: Date.now(), messages: [] };
      conversations.unshift(chat);
      return json(route, chat, 201);
    }
    const stream = path.match(/^\/conversations\/([^/]+)\/messages\/stream$/);
    if (stream && method === 'POST') {
      const body = request.postDataJSON() as { message: string; clientMessageId: string };
      const chat = conversations.find(item => item.id === stream[1])!;
      chat.title ||= body.message.slice(0, 80);
      chat.messages.push({ id: body.clientMessageId, role: 'user', content: body.message, createdAt: Date.now() });
      return route.fulfill({ status: 200, contentType: 'application/x-ndjson', body: replyLines(chat) });
    }
    const retry = path.match(/^\/conversations\/([^/]+)\/retry\/stream$/);
    if (retry && method === 'POST') {
      const chat = conversations.find(item => item.id === retry[1])!;
      return route.fulfill({ status: 200, contentType: 'application/x-ndjson', body: replyLines(chat) });
    }
    return json(route, { code: 'NOT_FOUND', error: 'Route not found.' }, 404);
  });
}

// كتابة سؤال في صندوق الرسائل وإرساله.
async function ask(page: Page, question: string) {
  await page.getByTestId('input-message').fill(question);
  await page.getByTestId('button-send-message').click();
}

test('a guest sees the welcome page and the login form validates the email', async ({ page }) => {
  await mockApi(page, { signedIn: false });
  await page.goto('/');
  await page.getByTestId('link-welcome-login').click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByTestId('input-auth-email').fill('not-an-email');
  await page.getByTestId('button-auth-submit').click();
  await expect(page.getByTestId('error-auth-email')).toBeVisible();
});

test('switching to Arabic flips the page to right-to-left', async ({ page }) => {
  await mockApi(page, { signedIn: false });
  await page.goto('/');
  await page.getByTestId('button-welcome-language-ar').click();
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
});

test('a streamed reply is shown with its sources, and a source reveals its excerpt', async ({ page }) => {
  await mockApi(page, {
    signedIn: true,
    advisor: {
      deltas: ['## Risk register\n', 'List each risk with an **owner** and a trigger.'],
      sources: [{ title: 'Risk Categories and Risk Register', category: 'Risk', excerpt: 'Record likelihood, impact, owner, and contingency for every risk.' }],
    },
  });
  await page.goto('/');
  await ask(page, 'How do I build a risk register?');
  const reply = page.getByTestId('message-33333333-3333-4333-8333-333333333333');
  await expect(reply).toContainText('List each risk with an owner and a trigger.');
  await expect(reply.getByRole('heading', { name: 'Risk register' })).toBeVisible();
  const source = page.getByTestId('button-source-33333333-3333-4333-8333-333333333333-0');
  await expect(source).toHaveText('Risk Categories and Risk Register');
  await expect(page.getByTestId('text-source-excerpt-33333333-3333-4333-8333-333333333333')).toHaveCount(0);
  await source.click();
  await expect(page.getByTestId('text-source-excerpt-33333333-3333-4333-8333-333333333333')).toContainText('Record likelihood, impact, owner');
  await expect(source).toHaveAttribute('aria-expanded', 'true');
});

test('an advisor failure keeps the question and offers a retry', async ({ page }) => {
  await mockApi(page, { signedIn: true, advisor: { error: { code: 'RATE_LIMIT', error: 'The advisor is busy.' } } });
  await page.goto('/');
  await ask(page, 'Plan my project');
  await expect(page.getByTestId('status-chat-error')).toBeVisible();
  await expect(page.getByTestId('button-retry-message')).toBeVisible();
  await expect(page.locator('.message.user').getByText('Plan my project')).toBeVisible();
});

test('retrying after a failure streams the reply', async ({ page }) => {
  await mockApi(page, {
    signedIn: true,
    advisors: [{ error: { code: 'UPSTREAM_ERROR', error: 'Failed.' } }, { deltas: ['Second ', 'attempt worked.'] }],
  });
  await page.goto('/');
  await ask(page, 'Plan my project');
  await page.getByTestId('button-retry-message').click();
  await expect(page.getByTestId('message-33333333-3333-4333-8333-333333333333')).toContainText('Second attempt worked.');
  await expect(page.getByTestId('status-chat-error')).toHaveCount(0);
});
