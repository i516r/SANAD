# بناء صورة واحدة للمشروع: المرحلة الأولى تبني الواجهة (React)، والثانية تشغّل
# خادم FastAPI الذي يقدّم الواجهة المبنية والـ API معًا على المنفذ 8080.
# التشغيل الأسهل عبر docker compose (انظر docker-compose.yml).

# ---------- المرحلة 1: بناء الواجهة ----------
FROM node:24-slim AS web
WORKDIR /src
# نفس إصدار pnpm الذي أنشأ pnpm-lock.yaml (صيغة القفل تختلف بين الإصدارات).
RUN npm install -g pnpm@12.6.0
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml .npmrc tsconfig.base.json tsconfig.json ./
COPY lib ./lib
COPY artifacts/project-advisor ./artifacts/project-advisor
# تثبيت صارم يطابق pnpm-lock.yaml حرفيًا (نفس الإصدارات المختبرة محليًا).
RUN pnpm install --frozen-lockfile --filter @workspace/project-advisor...
RUN cd artifacts/project-advisor && PORT=8080 BASE_PATH=/ pnpm exec vite build --config vite.config.ts

# ---------- المرحلة 2: الخادم ----------
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    FASTEMBED_CACHE_PATH=/data/fastembed \
    STATIC_DIR=/app/web
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY artifacts/api-server ./artifacts/api-server
COPY scripts ./scripts
COPY --from=web /src/artifacts/project-advisor/dist/public /app/web
# فهرس البحث يُبنى داخل مجلد الكود؛ نربطه بمجلد بيانات دائم كي لا يُعاد بناؤه مع كل تشغيل.
RUN mkdir -p /data/rag_index && ln -s /data/rag_index artifacts/api-server/python/.rag_index
EXPOSE 8080
# إنشاء الجداول إن لم توجد، ثم تشغيل الخادم. أول تشغيل يحمّل نموذج التضمين ويبني الفهرس (قد يطول).
CMD ["sh", "-c", "python scripts/move_to_local_db.py && python -m uvicorn python.main:app --app-dir artifacts/api-server --host 0.0.0.0 --port 8080"]
