// إعداد Vite (أداة تشغيل وبناء الواجهة): المنفذ، المسار الأساسي، الاختصارات،
// مجلد البناء، ووكيل /api الذي يوجّه الطلبات لخادم FastAPI أثناء التطوير.
import path from 'path';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// المنفذ (PORT) إلزامي: يتوقف التشغيل برسالة واضحة إن لم يُحدَّد.
// The workspace supplies PORT so dev and preview bind to the assigned port
// rather than silently choosing Vite's default. Failing fast makes a missing
// runtime configuration visible instead of advertising an unreachable app.
const rawPort = process.env.PORT;

if (!rawPort) {
  throw new Error(
    'PORT environment variable is required but was not provided.',
  );
}

const port = Number(rawPort);

if (Number.isNaN(port) || port <= 0) {
  throw new Error(`Invalid PORT value: "${rawPort}"`);
}

// BASE_PATH is required because deployments may mount the SPA under a prefix.
// Vite uses it for generated asset URLs and import.meta.env.BASE_URL; App uses
// that same value as wouter's route base, keeping assets and navigation aligned.
const basePath = process.env.BASE_PATH;

if (!basePath) {
  throw new Error(
    'BASE_PATH environment variable is required but was not provided.',
  );
}

// إعداد اختياري للتطوير المحلي فقط: يرسل طلبات المتصفح النسبية إلى /api إلى
// خادم FastAPI المحلي عند تحديد LOCAL_API_PROXY. لا نغيّر Origin لأن حماية
// الطفرات في FastAPI تتحقق من تطابق Origin وHost؛ كما أن ترك المتغير فارغًا
// يُبقي الخادم دون أي وكيل.
const localApiProxy = process.env.LOCAL_API_PROXY;

export default defineConfig({
  base: basePath,
  plugins: [
    react(),
  ],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, 'src'),
    },
    dedupe: ['react', 'react-dom'],
  },
  root: path.resolve(import.meta.dirname),
  build: {
    outDir: path.resolve(import.meta.dirname, 'dist/public'),
    emptyOutDir: true,
  },
  server: {
    port,
    strictPort: true,
    host: '0.0.0.0',
    ...(localApiProxy ? {
      proxy: {
        '/api': {
          target: localApiProxy,
          changeOrigin: false,
        },
      },
    } : {}),
    fs: {
      strict: true,
    },
  },
  preview: {
    port,
    host: '0.0.0.0',
  },
});
