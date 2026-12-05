// إعداد اختبارات الواجهة (Playwright): يشغّل موقع Vite على المنفذ 4173 ثم يفتح
// المتصفح. على ويندوز يستخدم Microsoft Edge المثبّت فلا يلزم تنزيل متصفح؛
// ويمكن اختيار متصفح آخر بـ PLAYWRIGHT_CHANNEL (مثل chrome) أو بتركه فارغًا.
// التشغيل من جذر المشروع: node_modules\.bin\playwright test
import { defineConfig } from '@playwright/test';

const channel = process.env.PLAYWRIGHT_CHANNEL ?? (process.platform === 'win32' ? 'msedge' : undefined);

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:4173',
    browserName: 'chromium',
    channel: channel || undefined,
    trace: 'retain-on-failure',
  },
  webServer: {
    // تشغيل Vite مباشرة بمتغيرات بيئة مضبوطة هنا، فيعمل الأمر نفسه على ويندوز ولينكس.
    command: 'node node_modules/vite/bin/vite.js --config vite.config.ts --host 127.0.0.1',
    cwd: './artifacts/project-advisor',
    env: { PORT: '4173', BASE_PATH: '/' },
    url: 'http://127.0.0.1:4173/',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
