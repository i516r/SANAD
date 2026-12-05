// تشغيل Python الخاص بالمشروع من أوامر pnpm على أي نظام تشغيل.
// يبحث أولًا عن البيئة الافتراضية .venv في جذر المشروع، ثم python3 أو python.
// (على ويندوز قد يكون "python" مجرد اختصار لمتجر مايكروسوفت وليس Python حقيقيًا.)
// الاستخدام: node scripts/run-python.mjs <وسائط python...>
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const venvPython = process.platform === 'win32'
  ? path.join(root, '.venv', 'Scripts', 'python.exe')
  : path.join(root, '.venv', 'bin', 'python');
const candidates = existsSync(venvPython) ? [venvPython] : ['python3', 'python'];

for (const python of candidates) {
  const result = spawnSync(python, process.argv.slice(2), { stdio: 'inherit' });
  // ENOENT = الأمر غير موجود؛ نجرّب المرشح التالي.
  if (result.error?.code === 'ENOENT') continue;
  process.exit(result.status ?? 1);
}
console.error('Python 3.11 was not found. Create .venv in the project root (see README).');
process.exit(1);
