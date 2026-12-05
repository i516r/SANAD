"""جلسات المستخدم وكلمات المرور ونقاط تسجيل الدخول وإنشاء الحساب.

تعتمد الجلسات على رمز عشوائي لا يُخزن نصه في قاعدة البيانات، وتُضبط حدود
محاولات المصادقة محليًا مع عدم الوثوق بعناوين الوكيل الممررة من العميل.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from starlette.background import BackgroundTask

from .db import connection
from .mailer import send_reset_code

router = APIRouter(prefix="/api")
SESSION_COOKIE = "sanad_session"
SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60
_WINDOW_SECONDS = 15 * 60
_MAX_IP_ATTEMPTS = 30
_MAX_ACCOUNT_ATTEMPTS = 8
_MAX_BUCKETS = 8192
RESET_CODE_MINUTES = 15
_MAX_RESET_ATTEMPTS = 5
# حد أعلى لطول كلمة المرور: scrypt يعالج المدخل كاملًا، فالنص الضخم وسيلة لإنهاك الخادم.
_MAX_PASSWORD_LENGTH = 128
_attempts: OrderedDict[str, tuple[int, float]] = OrderedDict()
_attempts_lock = threading.Lock()
_phone_separators = re.compile(r"[\s().-]")
_email_pattern = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_phone_pattern = re.compile(r"^\+[1-9]\d{7,14}$")


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """اشتقاق اعتماد scrypt متوافق مع Node وإرجاع البصمة والملح بصيغة hex."""
    salt = salt or secrets.token_bytes(16).hex()
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt.encode("utf-8"),
        n=16384, r=8, p=1, dklen=64,
    )
    return digest.hex(), salt


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    """التحقق بمقارنة ثابتة الزمن؛ الاعتمادات المخزنة التالفة تعامل كفشل دخول."""
    try:
        expected = bytes.fromhex(expected_hash)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt.encode("utf-8"),
            n=16384, r=8, p=1, dklen=64,
        )
    except (ValueError, TypeError):
        return False
    return len(expected) == len(actual) and hmac.compare_digest(expected, actual)


def token_digest(token: str) -> str:
    """تجزئة رمز الجلسة قبل التخزين، كي لا تحفظ قاعدة البيانات سر الجلسة القابل لإعادة الاستخدام."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# اعتماد وهمي يُتحقق منه عند غياب الحساب، كي لا يكشف زمن الرد وجود البريد من عدمه.
_DUMMY_HASH, _DUMMY_SALT = hash_password(secrets.token_hex(16))


def _error(status: int, code: str, message: str) -> JSONResponse:
    """صيغة خطأ موحدة بوضوح للعميل ورمز ثابت للمعالجة البرمجية."""
    return JSONResponse(status_code=status, content={"code": code, "error": message})


def _canonical_phone(value: str) -> str | None:
    """توحيد صيغ الهاتف الشائعة إلى E.164؛ تُقبل بادئة السعودية المحلية 05 صراحةً."""
    phone = _phone_separators.sub("", value.strip())
    if phone.startswith("00"):
        phone = "+" + phone[2:]
    if re.fullmatch(r"05\d{8}", phone):
        phone = "+966" + phone[1:]
    elif re.fullmatch(r"9665\d{8}", phone):
        phone = "+" + phone
    elif re.fullmatch(r"966\d{7,12}", phone):
        phone = "+" + phone
    return phone if _phone_pattern.fullmatch(phone) else None


def _valid_email(value: str) -> bool:
    """فحص شكلي محدود للبريد قبل أي استعلام أو حفظ."""
    return len(value) <= 320 and bool(_email_pattern.fullmatch(value))


def _strong_password(password: Any) -> bool:
    """سياسة كلمة المرور عند التسجيل والاستعادة: 8 محارف على الأقل (128 كحد أعلى) مع حروف وأرقام."""
    return (
        isinstance(password, str)
        and 8 <= len(password) <= _MAX_PASSWORD_LENGTH
        and any(unicodedata.category(c).startswith("L") for c in password)
        and any(unicodedata.category(c).startswith("N") for c in password)
    )


def _reset_code_digest(user_id: Any, code: str) -> str:
    """تجزئة رمز الاستعادة مع معرّف صاحبه؛ لا يُخزن الرمز نفسه في قاعدة البيانات."""
    return hashlib.sha256(f"{user_id}:{code}".encode("utf-8")).hexdigest()


def _ascii_digits(value: str) -> str:
    """تحويل الأرقام العربية (٠-٩) وغيرها إلى 0-9 كي يُقبل الرمز المكتوب بلوحة عربية."""
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in value.strip())


def ensure_schema(conn: Any) -> None:
    """إنشاء جدول رموز الاستعادة إن لم يوجد (المخطط نفسه في lib/db/src/schema/password-resets.ts).

    ويحذف عند كل إقلاع الجلسات والرموز المنتهية كي لا تتراكم في قاعدة البيانات.
    """
    conn.execute(
        """CREATE TABLE IF NOT EXISTS password_resets (
               user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
               code_hash text NOT NULL,
               attempts integer NOT NULL DEFAULT 0,
               expires_at timestamptz NOT NULL,
               created_at timestamptz NOT NULL DEFAULT now()
           )"""
    )
    conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
    conn.execute("DELETE FROM password_resets WHERE expires_at <= now()")


def _rate_limited(request: Request, email: str) -> bool:
    """تحديد محاولات IP والحساب بنافذة متحركة، مع حد أعلى لذاكرة الحاويات."""
    now = time.monotonic()
    peer = request.client.host if request.client else "unknown"
    try:
        peer_address = ipaddress.ip_address(peer)
        if isinstance(peer_address, ipaddress.IPv6Address) and peer_address.ipv4_mapped:
            peer_address = peer_address.ipv4_mapped
        trusted_proxy = peer_address.is_loopback
    except ValueError:
        trusted_proxy = False

    # لا نثق بـ X-Forwarded-For إلا إذا كان الاتصال من وكيل loopback؛ عند قفزة وكيل واحدة
    # تكون القيمة اليمنى هي عنوان العميل الذي أضافه الوكيل، لا القيم التي زوّرها العميل.
    ip = str(peer)
    if trusted_proxy:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        rightmost = forwarded_for.rsplit(",", 1)[-1].strip()
        try:
            ip = str(ipaddress.ip_address(rightmost))
        except ValueError:
            pass
    # المفتاح الحسابي مُجزأ فلا تُحفظ عناوين البريد كنص في جدول المحاولات داخل الذاكرة.
    account = hashlib.sha256(email.encode("utf-8")).hexdigest() if email else None
    keys = [f"ip:{ip}"] + ([f"account:{account}"] if account else [])
    counts: dict[str, int] = {}
    with _attempts_lock:
        for key in keys:
            count, reset = _attempts.get(key, (0, 0))
            if reset <= now:
                count, reset = 0, now + _WINDOW_SECONDS
            count += 1
            _attempts[key] = (count, reset)
            _attempts.move_to_end(key)
            counts[key] = count
        while len(_attempts) > _MAX_BUCKETS:
            _attempts.popitem(last=False)
        if len(_attempts) % 128 == 0:
            for key, (_, reset) in list(_attempts.items()):
                if reset <= now:
                    del _attempts[key]
    return counts[f"ip:{ip}"] > _MAX_IP_ATTEMPTS or (
        bool(account) and counts.get(f"account:{account}", 0) > _MAX_ACCOUNT_ATTEMPTS
    )


def _cookie_secure(request: Request) -> bool:
    """تحديد HTTPS من الطلب أو الوكيل الأمامي لضبط خاصية Secure خلف TLS المنهي."""
    forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip()
    return forwarded == "https" or request.url.scheme == "https"


def _set_cookie(request: Request, response: Response, token: str) -> None:
    """إصدار ملف ارتباط محدود بمسارات API وغير قابل لقراءة JavaScript."""
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_LIFETIME_SECONDS, path="/api",
        httponly=True, secure=_cookie_secure(request), samesite="lax",
    )


def _create_session(conn: Any, user_id: Any) -> str:
    """إنشاء رمز جلسة عشوائي وإيداع بصمته مع انتهاء صلاحية مطلق، ضمن معاملة المتصل."""
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    expires = datetime.now(timezone.utc) + timedelta(seconds=SESSION_LIFETIME_SECONDS)
    conn.execute(
        "INSERT INTO sessions (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
        (user_id, token_digest(token), expires),
    )
    return token


def _insert_user_and_session(
    email: str, phone: str, password_hash: str, salt: str,
) -> tuple[dict[str, Any], str]:
    """إنشاء الحساب والجلسة في معاملة واحدة؛ فشل إنشاء الجلسة يتراجع عن الحساب أيضًا."""
    with connection() as conn:
        user = conn.execute(
            """INSERT INTO users (email, phone, password_hash, password_salt)
               VALUES (%s, %s, %s, %s) RETURNING id, email, phone""",
            (email, phone, password_hash, salt),
        ).fetchone()
        return user, _create_session(conn, user["id"])


def _public(user: dict[str, Any]) -> dict[str, str]:
    """بيانات الحساب العامة فقط، دون بصمة كلمة المرور أو بيانات الجلسة."""
    return {"id": str(user["id"]), "email": user["email"], "phone": user["phone"]}


def _session_response(request: Request, user: dict[str, Any], token: str, status: int = 200) -> JSONResponse:
    """رد نجاح الدخول/التسجيل: بيانات الحساب مع ملف ارتباط الجلسة."""
    result = JSONResponse(status_code=status, content={"user": _public(user)})
    _set_cookie(request, result, token)
    return result


async def _auth_request(request: Request) -> tuple[dict[str, Any], str] | JSONResponse:
    """قراءة جسم طلب المصادقة وبريده بعد تطبيق حد المحاولات؛ يعيد (الجسم، البريد) أو رد الرفض."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    email = body.get("email", "")
    email = email.strip().lower() if isinstance(email, str) else ""
    # تطبيع NFKC لحد المحاولات يوحد تمثيلات Unicode دون تغيير قيمة البريد المخزنة.
    if _rate_limited(request, unicodedata.normalize("NFKC", email).lower()):
        return _error(429, "RATE_LIMIT", "Too many authentication attempts. Please try again later.")
    if not _valid_email(email):
        return _error(400, "INVALID_EMAIL", "Enter a valid email address.")
    return body, email


def current_user(request: Request) -> dict[str, Any] | JSONResponse:
    """مصادقة ملف الارتباط بمقارنة بصمته والتحقق من انتهاء الجلسة."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return _error(401, "UNAUTHORIZED", "Sign in to continue.")
    with connection() as conn:
        user = conn.execute(
            """SELECT u.id, u.email, u.phone
               FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = %s AND s.expires_at > %s LIMIT 1""",
            (token_digest(token), datetime.now(timezone.utc)),
        ).fetchone()
    if not user:
        return _error(401, "UNAUTHORIZED", "Sign in to continue.")
    return dict(user)


def require_user(user: dict[str, Any] | JSONResponse = Depends(current_user)) -> dict[str, Any]:
    """اعتماد FastAPI الذي يمرر المستخدم أو استجابة الرفض إلى المسار."""
    return user


@router.post("/auth/signup")
async def signup(request: Request) -> Response:
    """التحقق من بيانات الحساب، ثم حفظ المستخدم والجلسة ذريًا وإرسال ملف الارتباط."""
    parsed = await _auth_request(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    body, raw_email = parsed
    phone_input = body.get("phone", "")
    password = body.get("password", "")
    phone = _canonical_phone(phone_input) if isinstance(phone_input, str) else None
    if not phone or not isinstance(phone_input, str) or not 8 <= len(phone_input) <= 20:
        return _error(400, "INVALID_PHONE", "Enter a valid international phone number.")
    if not _strong_password(password):
        return _error(400, "WEAK_PASSWORD", "Password must be at least 8 characters and include letters and numbers.")
    password_hash, salt = hash_password(password)
    # فحص قيد uniqueness بالاسم يتيح رسالة مناسبة دون كشف أخطاء قاعدة البيانات عمومًا.
    try:
        user, token = _insert_user_and_session(raw_email, phone, password_hash, salt)
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            constraint = getattr(getattr(exc, "diag", None), "constraint_name", "")
            if constraint == "users_phone_unique":
                return _error(409, "DUPLICATE_PHONE", "That phone number is already registered.")
            if constraint == "users_email_unique":
                return _error(409, "DUPLICATE_EMAIL", "That email address is already registered.")
            return _error(409, "INVALID_INPUT", "Those account details cannot be used.")
        raise
    return _session_response(request, user, token, 201)


@router.post("/auth/login")
async def login(request: Request) -> Response:
    """تسجيل الدخول برسالة رفض موحدة تمنع تمييز البريد غير الموجود عن كلمة المرور الخاطئة."""
    parsed = await _auth_request(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    body, raw_email = parsed
    password = body.get("password", "")
    if not isinstance(password, str) or not password:
        return _error(400, "INVALID_INPUT", "Enter an email address and password.")
    with connection() as conn:
        user = conn.execute(
            "SELECT id, email, phone, password_hash, password_salt FROM users WHERE email = %s LIMIT 1",
            (raw_email,),
        ).fetchone()
    # التحقق يجري دائمًا (باعتماد وهمي عند غياب الحساب) ليتساوى زمن الرد في الحالتين.
    salt, expected = (user["password_salt"], user["password_hash"]) if user else (_DUMMY_SALT, _DUMMY_HASH)
    valid = len(password) <= _MAX_PASSWORD_LENGTH and verify_password(password, salt, expected)
    if not user or not valid:
        return _error(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")
    with connection() as conn:
        token = _create_session(conn, user["id"])
    return _session_response(request, user, token)


@router.post("/auth/logout")
async def logout(request: Request) -> Response:
    """إبطال الجلسة على الخادم ثم حذف ملف الارتباط من المتصفح."""
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_digest(token),))
    result = JSONResponse(content={"ok": True})
    result.delete_cookie(
        SESSION_COOKIE, path="/api", httponly=True, secure=_cookie_secure(request), samesite="lax",
    )
    return result


@router.post("/auth/forgot-password")
async def forgot_password(request: Request) -> Response:
    """إرسال رمز تحقق من 6 أرقام إلى بريد الحساب؛ الرد واحد سواء وُجد الحساب أم لا."""
    parsed = await _auth_request(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    body, raw_email = parsed
    language = "ar" if body.get("language") == "ar" else "en"
    code = f"{secrets.randbelow(10 ** 6):06d}"
    expires = datetime.now(timezone.utc) + timedelta(minutes=RESET_CODE_MINUTES)
    with connection() as conn:
        user = conn.execute("SELECT id FROM users WHERE email = %s LIMIT 1", (raw_email,)).fetchone()
        if user:
            # رمز واحد فعّال لكل حساب: الطلب الجديد يستبدل السابق ويصفّر المحاولات.
            conn.execute(
                """INSERT INTO password_resets (user_id, code_hash, attempts, expires_at)
                   VALUES (%s, %s, 0, %s)
                   ON CONFLICT (user_id) DO UPDATE
                   SET code_hash = EXCLUDED.code_hash, attempts = 0,
                       expires_at = EXCLUDED.expires_at, created_at = now()""",
                (user["id"], _reset_code_digest(user["id"], code), expires),
            )
    # الإرسال بعد الرد في الخلفية، فلا يكشف زمن الاستجابة وجود الحساب ولا ينتظر المستخدم خادم البريد.
    task = BackgroundTask(send_reset_code, raw_email, code, language, RESET_CODE_MINUTES) if user else None
    return JSONResponse(content={"ok": True}, background=task)


@router.post("/auth/reset-password")
async def reset_password(request: Request) -> Response:
    """التحقق من الرمز ثم تغيير كلمة المرور وإبطال الرمز وكل جلسات الحساب."""
    parsed = await _auth_request(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    body, raw_email = parsed
    code = body.get("code", "")
    code = _ascii_digits(code) if isinstance(code, str) and len(code) <= 32 else ""
    invalid = _error(400, "INVALID_CODE", "The verification code is incorrect or has expired.")
    if not re.fullmatch(r"\d{6}", code):
        return invalid
    password = body.get("password", "")
    if not _strong_password(password):
        return _error(400, "WEAK_PASSWORD", "Password must be at least 8 characters and include letters and numbers.")
    with connection() as conn:
        reset = conn.execute(
            """SELECT r.user_id, r.code_hash, r.attempts, r.expires_at
               FROM password_resets r JOIN users u ON u.id = r.user_id
               WHERE u.email = %s LIMIT 1 FOR UPDATE OF r""",
            (raw_email,),
        ).fetchone()
        if not reset:
            return invalid
        if reset["expires_at"] <= datetime.now(timezone.utc) or reset["attempts"] >= _MAX_RESET_ATTEMPTS:
            # رمز منتهٍ أو استُنفدت محاولاته: يُحذف ويلزم طلب رمز جديد.
            conn.execute("DELETE FROM password_resets WHERE user_id = %s", (reset["user_id"],))
            return invalid
        if not hmac.compare_digest(reset["code_hash"], _reset_code_digest(reset["user_id"], code)):
            conn.execute("UPDATE password_resets SET attempts = attempts + 1 WHERE user_id = %s", (reset["user_id"],))
            return invalid
        password_hash, salt = hash_password(password)
        conn.execute(
            "UPDATE users SET password_hash = %s, password_salt = %s WHERE id = %s",
            (password_hash, salt, reset["user_id"]),
        )
        conn.execute("DELETE FROM password_resets WHERE user_id = %s", (reset["user_id"],))
        # إبطال كل الجلسات القديمة: من يعرف كلمة المرور السابقة يفقد دخوله.
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (reset["user_id"],))
    return JSONResponse(content={"ok": True})


@router.get("/auth/me")
def me(user: dict[str, Any] = Depends(require_user)) -> Response:
    """إرجاع بيانات الحساب العامة فقط."""
    if isinstance(user, JSONResponse):
        return user
    return JSONResponse(content={"user": _public(user)})