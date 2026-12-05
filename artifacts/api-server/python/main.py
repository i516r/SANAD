"""نقطة دخول FastAPI: تهيئة الخدمات، حدود الطلبات، والمسارات العامة."""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

# تحميل .env من جذر المشروع قبل أي قراءة للمتغيرات؛ قيمه تتقدم على متغيرات
# النظام كي لا يعمل الخادم بمفتاح قديم محفوظ في البيئة.
load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=True)

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .attachments import MAX_REQUEST_BYTES
from .attachments import ensure_schema as ensure_attachment_schema
from .auth import ensure_schema as ensure_auth_schema
from .auth import router as auth_router
from .conversations import router as conversations_router
from .db import connection
from .rag import ensure_guide_index, ensure_index


@asynccontextmanager
async def lifespan(_: FastAPI):
    """فحص PostgreSQL وبناء فهرس المعرفة قبل قبول الطلبات لتفادي خدمة جزئية."""
    # يفشل الإقلاع بوضوح بدل تشغيل API ببعض الوظائف دون قاعدة البيانات أو الفهرس.
    with connection() as conn:
        conn.execute("SELECT 1")
        # جدول المرفقات يُنشأ عند أول تشغيل إن لم يكن موجودًا.
        ensure_attachment_schema(conn)
        # وكذلك جدول رموز استعادة كلمة المرور.
        ensure_auth_schema(conn)
    await anyio.to_thread.run_sync(ensure_index)
    await anyio.to_thread.run_sync(ensure_guide_index)
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(auth_router)
app.include_router(conversations_router)


# مسارات إرسال الرسائل وحدها تحمل مرفقات؛ بقية الطلبات JSON صغير.
_MESSAGE_ROUTE = re.compile(r"^/api/conversations/[^/]+/messages(/stream)?$")
_MAX_JSON_BYTES = 64 * 1024
# سياسة محتوى صفحات الموقع: لا مصادر خارجية غير خطوط Google، ولا تضمين داخل إطارات.
_PAGE_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' blob: data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


def _body_too_large(request: Request) -> JSONResponse | None:
    """رفض الجسم الضخم من ترويسته قبل قراءته في الذاكرة؛ الجسم بلا طول معلن مرفوض."""
    is_message = bool(_MESSAGE_ROUTE.match(request.url.path))
    length = request.headers.get("content-length")
    if length is None:
        if "transfer-encoding" not in request.headers:
            return None
        return JSONResponse(status_code=411, content={"code": "INVALID_INPUT", "error": "Content-Length is required."})
    if length.isdigit() and int(length) <= (MAX_REQUEST_BYTES if is_message else _MAX_JSON_BYTES):
        return None
    if is_message:
        return JSONResponse(
            status_code=413,
            content={"code": "ATTACHMENT_TOO_LARGE", "error": "Files can be up to 10 MB each and 20 MB in total."},
        )
    return JSONResponse(status_code=413, content={"code": "INVALID_INPUT", "error": "The request is too large."})


@app.middleware("http")
async def same_origin_mutations(request: Request, call_next):
    """حماية الطلبات المغيّرة من CSRF بمقارنة Origin مع المضيف/البروتوكول الفعليين، وحدّ حجم الجسم."""
    if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
        too_large = _body_too_large(request)
        if too_large:
            return too_large
        origin = request.headers.get("origin")
        if not origin:
            return JSONResponse(
                status_code=403,
                content={"code": "FORBIDDEN", "error": "A same-origin request is required."},
            )
        try:
            parsed = urlsplit(origin)
            # عند وجود وكيل أمامي نستخدم أول قيمة أضافها الوكيل؛ وإلا نعتمد Host والـ scheme.
            expected_host = (
                request.headers.get("x-forwarded-host", "").split(",", 1)[0].strip()
                or request.headers.get("host", "")
            )
            expected_proto = (
                request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip()
                or request.url.scheme
            )
            if not parsed.netloc or parsed.netloc != expected_host or parsed.scheme != expected_proto:
                raise ValueError("origin mismatch")
        except (TypeError, ValueError):
            return JSONResponse(
                status_code=403,
                content={"code": "FORBIDDEN", "error": "A same-origin request is required."},
            )
    return await call_next(request)


# يُسجَّل أخيرًا ليكون الطبقة الخارجية، فتشمل ترويساته ردود الرفض أعلاه أيضًا.
@app.middleware("http")
async def security_headers(request: Request, call_next):
    """ترويسات الحماية لكل رد: منع تخمين النوع والتضمين في إطارات، وعدم تخزين ردود API."""
    response = await call_next(request)
    is_api = request.url.path.startswith("/api/")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'" if is_api else _PAGE_CSP)
    if is_api:
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/api/healthz")
def healthz() -> dict[str, str]:
    """فحص حيوية خفيف لا يجري استعلامات خارجية أثناء الطلب."""
    return {"status": "ok"}


@app.get("/api/advisor/status")
def advisor_status() -> dict[str, bool]:
    """إظهار وجود إعداد المفتاح فقط دون تسريب قيمته أو اختبار المزود."""
    return {"configured": bool((os.environ.get("LLM_API_KEY", "").strip() and os.environ.get("LLM_MODEL", "").strip()) or os.environ.get("LOCAL_MODEL", "").strip())}


@app.post("/api/chat")
async def legacy_chat() -> Response:
    """إيقاف نقطة الدردشة القديمة صراحةً وتوجيه العميل إلى المحادثات المصادق عليها."""
    return JSONResponse(
        status_code=410,
        content={"code": "UNAUTHORIZED", "error": "Legacy chat is disabled. Use authenticated conversations."},
    )


@app.exception_handler(StarletteHTTPException)
async def api_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """تثبيت رموز أخطاء API للمسارات والطرائق غير الموجودة مع إبقاء سلوك بقية التطبيق."""
    if request.url.path.startswith("/api"):
        if exc.status_code == 404:
            return JSONResponse(
                status_code=404,
                content={"code": "NOT_FOUND", "error": "Route not found."},
            )
        if exc.status_code == 405:
            return JSONResponse(
                status_code=405,
                content={"code": "INVALID_INPUT", "error": "Method not allowed."},
                headers=exc.headers,
            )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(Exception)
async def internal_error(_: Request, _exc: Exception) -> JSONResponse:
    """إرجاع خطأ داخلي عام؛ تفاصيل الاستثناء لا تصبح جزءًا من العقد ولا تصل للعميل."""
    # لا تُدرج تفاصيل الاستثناءات الداخلية في عقد API أو الاستجابة المرسلة للعميل.
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "error": "The request could not be completed."},
    )


# تقديم الواجهة المبنية (vite build) من نفس الخادم في وضع النشر (مثل Docker)، فيعمل
# الموقع والـ API على منفذ واحد. أثناء التطوير يقدّم Vite الواجهة ولا يلزم هذا الجزء.
_STATIC_DIR = Path(
    os.environ.get("STATIC_DIR")
    or Path(__file__).resolve().parents[2] / "project-advisor" / "dist" / "public"
).resolve()

if (_STATIC_DIR / "index.html").is_file():

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        """إرجاع ملف ثابت إن وُجد، وإلا index.html ليتولى React التنقل (SPA)."""
        if path == "api" or path.startswith("api/"):
            # مسارات API المجهولة تبقى أخطاء JSON موحدة بدل صفحة الموقع.
            raise StarletteHTTPException(status_code=404)
        requested = (_STATIC_DIR / path).resolve()
        # التحقق من بقاء المسار داخل مجلد الواجهة يمنع قراءة ملفات أخرى (../).
        if path and requested.is_file() and _STATIC_DIR in requested.parents:
            return FileResponse(requested)
        return FileResponse(_STATIC_DIR / "index.html")
