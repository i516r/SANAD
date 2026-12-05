"""اختبارات عقود API دون قاعدة PostgreSQL حية.

تستخدم بدائل صغيرة للاتصال لتثبيت حدود المصادقة والمعاملات والملكية،
وتختبر توافق scrypt وحدود الثقة في ترويسات الوكيل.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
from uuid import uuid4

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from starlette.requests import Request

from . import auth, conversations, rag
from . import main
from .main import app
from .rag import AdvisorFailure


class _NoopCursor:
    """مؤشر فارغ للاختبارات التي لا تحتاج صفوفًا من قاعدة البيانات."""

    def fetchone(self):
        return None


class _NoopConnection:
    """بديل اتصال أدنى لتجاوز استعلامات بدء التشغيل غير المهمة للاختبار."""

    def execute(self, *_args, **_kwargs):
        return _NoopCursor()


def _skip_expensive_lifespan(monkeypatch):
    """تجاوز فحص PostgreSQL وبناء FAISS حتى تظل اختبارات العقود مستقلة وسريعة."""
    @contextmanager
    def fake_connection():
        # اتصال وهمي يُستخدم بدل PostgreSQL الحقيقي.
        yield _NoopConnection()

    monkeypatch.setattr(main, "connection", fake_connection)
    monkeypatch.setattr(main, "ensure_index", lambda: None)
    monkeypatch.setattr(main, "ensure_guide_index", lambda: None)
    monkeypatch.setattr(auth, "connection", fake_connection)


def test_node_scrypt_password_compatibility():
    """تثبيت التوافق بين اشتقاق Python والاعتمادات التي ينتجها Node."""
    # بُصمة مرجعية محسوبة حتميًا بواسطة Node crypto.scrypt(password, salt, 64).
    salt = "00112233445566778899aabbccddeeff"
    digest, returned_salt = auth.hash_password("A compatible password 42", salt)
    assert returned_salt == salt
    assert digest == (
        "9ac2d66c7853c4fe5f65209e96bea5fe"
        "5a84fd1b5417ba369962a947d26b223b"
        "501313fa5690bbb92931a8a6a0d3d473"
        "e881d9151df39dde135d00a9efc2435d"
    )
    assert auth.verify_password("A compatible password 42", salt, digest)
    assert not auth.verify_password("wrong password", salt, digest)


def test_rate_limit_ignores_forged_forwarded_chain_for_untrusted_peer():
    """التأكد من أن العميل المباشر غير الموثوق لا يختار IP عبر X-Forwarded-For."""
    def make_request(forwarded_for):
        # بناء طلب HTTP وهمي من عنوان خارجي مع ترويسة X-Forwarded-For اختيارية.
        headers = []
        if forwarded_for is not None:
            headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
        return Request({
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": "/api/auth/login",
            "query_string": b"",
            "headers": headers,
            "client": ("8.8.8.8", 1234),
            "server": ("api.example", 80),
        })

    with auth._attempts_lock:
        auth._attempts.clear()
    try:
        auth._rate_limited(make_request("198.51.100.1, 203.0.113.10"), "")
        auth._rate_limited(make_request("192.0.2.55, 203.0.113.11"), "")
        assert auth._attempts["ip:8.8.8.8"][0] == 2
        assert "ip:198.51.100.1" not in auth._attempts
        assert "ip:192.0.2.55" not in auth._attempts
    finally:
        with auth._attempts_lock:
            auth._attempts.clear()


def test_rate_limit_trusts_only_rightmost_forwarded_address_from_local_proxy():
    """التحقق من قراءة عنوان العميل الذي أضافه الوكيل المحلي الموثوق فقط."""
    request = Request({
        "type": "http",
        "method": "POST",
        "scheme": "http",
        "path": "/api/auth/login",
        "query_string": b"",
        "headers": [(b"x-forwarded-for", b"198.51.100.7, 203.0.113.25")],
        "client": ("127.0.0.1", 1234),
        "server": ("api.example", 80),
    })
    with auth._attempts_lock:
        auth._attempts.clear()
    try:
        auth._rate_limited(request, "")
        assert auth._attempts["ip:203.0.113.25"][0] == 1
        assert "ip:198.51.100.7" not in auth._attempts
    finally:
        with auth._attempts_lock:
            auth._attempts.clear()


def test_authenticated_me_and_auth_requirement(monkeypatch):
    """فحص شكل /me في حالتي المصادقة وغياب الجلسة."""
    _skip_expensive_lifespan(monkeypatch)
    user = {"id": uuid4(), "email": "member@example.com", "phone": "+966512345678"}
    app.dependency_overrides[auth.current_user] = lambda: user
    try:
        with TestClient(app) as client:
            response = client.get("/api/auth/me")
            assert response.status_code == 200
            assert response.json() == {"user": {**user, "id": str(user["id"])}}
    finally:
        app.dependency_overrides.clear()

    with TestClient(app) as client:
        response = client.get("/api/auth/me")
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"


def test_login_sets_scoped_http_only_session_cookie(monkeypatch):
    """ضمان أن الدخول يصدر ملف ارتباط HTTP-only مقصورًا على واجهة API."""
    _skip_expensive_lifespan(monkeypatch)
    user_id = uuid4()
    salt = "00112233445566778899aabbccddeeff"
    password_hash, _ = auth.hash_password("A compatible password 42", salt)

    # قاعدة بيانات وهمية: تعيد المستخدم عند البحث بالبريد، ولا شيء لبقية الاستعلامات.
    class Cursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def execute(self, query, _params=()):
            if "FROM users WHERE email" in query:
                return Cursor({
                    "id": user_id,
                    "email": "member@example.com",
                    "phone": "+966512345678",
                    "password_hash": password_hash,
                    "password_salt": salt,
                })
            return Cursor()

    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(auth, "connection", fake_connection)
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login",
            json={"email": "MEMBER@example.com", "password": "A compatible password 42"},
            headers={"origin": "http://testserver"},
        )
    assert response.status_code == 200
    assert response.json()["user"] == {
        "id": str(user_id), "email": "member@example.com", "phone": "+966512345678",
    }
    cookie = response.headers["set-cookie"]
    assert "sanad_session=" in cookie
    assert "Path=/api" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_signup_session_insert_failure_rolls_back_user(monkeypatch):
    """تثبيت ذرية إنشاء الحساب والجلسة: لا يبقى حساب بلا جلسة عند فشل الإدراج."""
    _skip_expensive_lifespan(monkeypatch)
    user_id = uuid4()
    committed_users = []
    connection_count = 0

    # قاعدة بيانات وهمية تنجح في إدراج المستخدم ثم تفشل عمدًا في إدراج الجلسة،
    # وتحاكي المعاملة: لا يُعتمد المستخدم (commit) إلا إذا نجح كل شيء.
    class Cursor:
        def fetchone(self):
            return {
                "id": user_id,
                "email": "atomic@example.com",
                "phone": "+966512345678",
            }

    class FakeConnection:
        def __init__(self, staged_users):
            self.staged_users = staged_users

        def execute(self, query, _params=()):
            if "INSERT INTO users" in query:
                self.staged_users.append(user_id)
                return Cursor()
            if "INSERT INTO sessions" in query:
                raise RuntimeError("simulated session persistence failure")
            raise AssertionError(f"unexpected SQL: {query}")

    @contextmanager
    def transactional_connection():
        nonlocal connection_count
        connection_count += 1
        staged_users = []
        try:
            yield FakeConnection(staged_users)
        except Exception:
            staged_users.clear()
            raise
        else:
            committed_users.extend(staged_users)

    monkeypatch.setattr(auth, "connection", transactional_connection)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/auth/signup",
            json={
                "email": "atomic@example.com",
                "phone": "0512345678",
                "password": "A compatible password 42",
            },
            headers={"origin": "http://testserver"},
        )
    assert response.status_code == 500
    assert connection_count == 1
    assert committed_users == []


def test_conversation_contract_and_ownership(monkeypatch):
    """فحص شكل الإنشاء ومنع تعديل محادثة غير مملوكة أو بمعرّف غير صالح."""
    _skip_expensive_lifespan(monkeypatch)

    # قاعدة بيانات وهمية: تنشئ المحادثة، ولا تجد أي محادثة أخرى (كأنها لغير المستخدم).
    class EmptyCursor:
        def fetchone(self):
            return None

        def fetchall(self):
            return []

    class FakeConnection:
        def execute(self, *_args, **_kwargs):
            query = _args[0]
            if query.startswith("INSERT INTO conversations"):
                from datetime import datetime, timezone
                timestamp = datetime.now(timezone.utc)
                return type("Cursor", (), {
                    "fetchone": lambda self: {
                        "id": uuid4(), "user_id": user["id"], "title": "",
                        "created_at": timestamp, "updated_at": timestamp,
                    }
                })()
            return EmptyCursor()

    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(conversations, "connection", fake_connection)
    user = {"id": uuid4(), "email": "member@example.com", "phone": "+966512345678"}
    app.dependency_overrides[auth.current_user] = lambda: user
    try:
        with TestClient(app) as client:
            created = client.post("/api/conversations", headers={"origin": "http://testserver"})
            assert created.status_code == 201
            assert created.json()["title"] == ""
            assert created.json()["messages"] == []
            not_owned = client.patch(
                f"/api/conversations/{uuid4()}",
                json={"title": "Private"},
                headers={"origin": "http://testserver"},
            )
            assert not_owned.status_code == 404
            assert not_owned.json()["code"] == "NOT_FOUND"
            invalid = client.delete(
                "/api/conversations/not-a-uuid",
                headers={"origin": "http://testserver"},
            )
            assert invalid.status_code == 400
            assert invalid.json()["code"] == "INVALID_INPUT"
    finally:
        app.dependency_overrides.clear()


def test_mutations_require_same_origin(monkeypatch):
    """التأكد من رفض تغييرات المصدر المخالفة قبل الوصول إلى المسار."""
    _skip_expensive_lifespan(monkeypatch)
    with TestClient(app) as client:
        response = client.post("/api/chat")
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN"
        response = client.post("/api/chat", headers={"origin": "http://testserver"})
        assert response.status_code == 410
        assert response.json()["code"] == "UNAUTHORIZED"


def _stub_stream_flow(monkeypatch, user, process):
    """تجهيز مسار البث دون قاعدة بيانات: السؤال يُقبل، والتوليد تنفّذه process."""
    _skip_expensive_lifespan(monkeypatch)
    accepted = {"id": uuid4(), "role": "user", "content": "Plan?", "response_complete": False}
    monkeypatch.setattr(conversations, "_add_or_find_user_message", lambda *_args: (accepted, None))
    monkeypatch.setattr(conversations, "_process_unanswered", process)
    monkeypatch.setattr(
        conversations, "_load_conversation",
        lambda *_args: {"id": "c1", "title": "Plan?", "createdAt": 0, "updatedAt": 0, "messages": []},
    )
    app.dependency_overrides[auth.current_user] = lambda: user


def _read_stream(client, conversation_id):
    """إرسال سؤال لمسار البث وإرجاع الأحداث كقائمة كائنات."""
    response = client.post(
        f"/api/conversations/{conversation_id}/messages/stream",
        json={"message": "Plan?", "clientMessageId": str(uuid4())},
        headers={"origin": "http://testserver"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_stream_message_sends_deltas_then_saved_conversation(monkeypatch):
    """البث يرسل أجزاء الرد بالترتيب ثم المحادثة المحفوظة كحدث أخير."""
    async def process(_user_id, _conversation_id, _message_id, on_delta=None):
        on_delta("Start with ")
        on_delta("a charter.")
        return "completed"

    _stub_stream_flow(monkeypatch, {"id": uuid4(), "email": "m@example.com", "phone": "+966512345678"}, process)
    try:
        with TestClient(app) as client:
            events = _read_stream(client, uuid4())
    finally:
        app.dependency_overrides.clear()
    assert [event["type"] for event in events] == ["delta", "delta", "done"]
    assert "".join(event["text"] for event in events[:2]) == "Start with a charter."
    assert events[-1]["conversation"]["id"] == "c1"


def test_stream_message_reports_advisor_failure_as_event(monkeypatch):
    """فشل النموذج اللغوي أثناء البث يصل كحدث خطأ برمز ثابت، دون كشف تفاصيل داخلية."""
    async def process(*_args, **_kwargs):
        raise AdvisorFailure("RATE_LIMIT", "The advisor is busy. Please try again later.")

    _stub_stream_flow(monkeypatch, {"id": uuid4(), "email": "m@example.com", "phone": "+966512345678"}, process)
    try:
        with TestClient(app) as client:
            events = _read_stream(client, uuid4())
    finally:
        app.dependency_overrides.clear()
    assert events == [{"type": "error", "code": "RATE_LIMIT", "error": "The advisor is busy. Please try again later."}]


def test_retry_stream_generates_or_returns_saved_reply(monkeypatch):
    """إعادة المحاولة بالبث: تولّد الرد لسؤال غير مجاب، وتعيد done مباشرة لسؤال أُجيب."""
    async def process(_user_id, _conversation_id, _message_id, on_delta=None):
        on_delta("Retried.")
        return "completed"

    user = {"id": uuid4(), "email": "m@example.com", "phone": "+966512345678"}
    _stub_stream_flow(monkeypatch, user, process)
    conversation_id = uuid4()

    def post(client):
        response = client.post(
            f"/api/conversations/{conversation_id}/retry/stream",
            json={"messageId": str(uuid4())},
            headers={"origin": "http://testserver"},
        )
        assert response.status_code == 200
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    async def pending(*_args):
        return conversation_id, uuid4()

    async def answered(*_args):
        return conversation_id, None

    try:
        with TestClient(app) as client:
            monkeypatch.setattr(conversations, "_check_retry", pending)
            assert [event["type"] for event in post(client)] == ["delta", "done"]
            monkeypatch.setattr(conversations, "_check_retry", answered)
            assert [event["type"] for event in post(client)] == ["done"]
    finally:
        app.dependency_overrides.clear()


def test_sources_carry_short_excerpt_without_duplicates():
    """كل مصدر يظهر مرة واحدة مع مقتطف قصير نظيف من أول مقطع مطابق."""
    long_body = "# Risk Register\nCategory: Risk\n\n" + "Record owners and triggers. " * 40
    matches = [
        Document(page_content=long_body, metadata={"title": "Risk Register", "category": "Risk"}),
        Document(page_content="second chunk", metadata={"title": "Risk Register", "category": "Risk"}),
        Document(page_content="Short note", metadata={"title": "Scrum", "category": "Methodology"}),
    ]
    sources = rag._sources_from_matches(matches)
    assert [source["title"] for source in sources] == ["Risk Register", "Scrum"]
    assert sources[0]["excerpt"].startswith("Risk Register Record owners")
    assert "Category:" not in sources[0]["excerpt"]
    assert len(sources[0]["excerpt"]) <= 321 and sources[0]["excerpt"].endswith("…")
    assert sources[1]["excerpt"] == "Short note"

def test_plan_export_returns_word_document(monkeypatch):
    """تصدير الخطة يولّدها من رسائل المحادثة ويعيد ملف Word صالحًا باتجاه عربي."""
    from io import BytesIO
    from xml.dom import minidom
    from zipfile import ZipFile

    _skip_expensive_lifespan(monkeypatch)
    rows = [{"id": uuid4(), "role": "user", "content": "أخطط لمشروع تطبيق توصيل"}]

    class Cursor:
        def fetchone(self):
            return {"exists": 1}

        def fetchall(self):
            return rows

    class FakeConnection:
        def execute(self, *_args, **_kwargs):
            return Cursor()

    @contextmanager
    def fake_connection():
        yield FakeConnection()

    seen = {}

    async def fake_plan(history):
        seen["history"] = history
        return "# خطة مشروع التوصيل\n\n## البدء (Initiation)\n\n| الخطر | الأثر |\n|---|---|\n| تأخر المورد | عالٍ |\n"

    monkeypatch.setattr(conversations, "connection", fake_connection)
    monkeypatch.setattr(conversations, "_attachment_blocks", lambda _messages: {})
    monkeypatch.setattr(conversations, "plan_from_history", fake_plan)
    app.dependency_overrides[auth.current_user] = lambda: {"id": uuid4(), "email": "m@example.com", "phone": "+966512345678"}
    try:
        with TestClient(app) as client:
            response = client.post(f"/api/conversations/{uuid4()}/plan", headers={"origin": "http://testserver"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
    assert ".docx" in response.headers["content-disposition"]
    assert seen["history"][0]["content"] == "أخطط لمشروع تطبيق توصيل"
    archive = ZipFile(BytesIO(response.content))
    for name in archive.namelist():
        minidom.parseString(archive.read(name))
    document = archive.read("word/document.xml").decode("utf-8")
    assert "خطة مشروع التوصيل" in document and "<w:tbl>" in document and "<w:bidi/>" in document


def test_password_reset_code_flow(monkeypatch):
    """ضمان مسار الاستعادة: رمز بالبريد دون كشف وجود الحساب، ثم تغيير كلمة المرور وإبطال الجلسات."""
    _skip_expensive_lifespan(monkeypatch)
    auth._attempts.clear()
    user_id = uuid4()
    state = {"reset": None, "queries": []}
    sent = []

    class Cursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    # قاعدة بيانات وهمية تحفظ صف الرمز في الذاكرة وتسجل جمل التعديل.
    class FakeConnection:
        def execute(self, query, params=()):
            if "SELECT id FROM users WHERE email" in query:
                return Cursor({"id": user_id} if params[0] == "member@example.com" else None)
            if "INSERT INTO password_resets" in query:
                state["reset"] = {"user_id": params[0], "code_hash": params[1], "attempts": 0, "expires_at": params[2]}
            elif "FROM password_resets r JOIN users" in query:
                return Cursor(state["reset"] if params[0] == "member@example.com" else None)
            elif "SET attempts = attempts + 1" in query:
                state["reset"]["attempts"] += 1
            else:
                state["queries"].append(query)
            return Cursor()

    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(auth, "connection", fake_connection)
    monkeypatch.setattr(auth, "send_reset_code", lambda *args: sent.append(args))
    headers = {"origin": "http://testserver"}
    with TestClient(app) as client:
        # بريد بلا حساب: الرد نفسه دون إرسال أي رسالة.
        unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"}, headers=headers)
        assert unknown.status_code == 200 and unknown.json() == {"ok": True} and sent == []

        known = client.post("/api/auth/forgot-password", json={"email": "Member@example.com", "language": "ar"}, headers=headers)
        assert known.status_code == 200 and known.json() == {"ok": True}
        email, code, language, minutes = sent[0]
        assert email == "member@example.com" and language == "ar" and minutes == auth.RESET_CODE_MINUTES
        assert len(code) == 6 and code.isdigit()
        # لا يُخزن الرمز نفسه بل تجزئته.
        assert state["reset"]["code_hash"] == auth._reset_code_digest(user_id, code) != code

        wrong = "000000" if code != "000000" else "111111"
        body = {"email": "member@example.com", "password": "A brand new password 77"}
        rejected = client.post("/api/auth/reset-password", json={**body, "code": wrong}, headers=headers)
        assert rejected.status_code == 400 and rejected.json()["code"] == "INVALID_CODE"
        assert state["reset"]["attempts"] == 1
        weak = client.post("/api/auth/reset-password", json={"email": "member@example.com", "code": code, "password": "short"}, headers=headers)
        assert weak.status_code == 400 and weak.json()["code"] == "WEAK_PASSWORD"
        assert not state["queries"]

        # الرمز مكتوبًا بأرقام عربية يُقبل، وينتج عنه تحديث كلمة المرور وحذف الرمز والجلسات.
        arabic_code = code.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
        accepted = client.post("/api/auth/reset-password", json={**body, "code": arabic_code}, headers=headers)
        assert accepted.status_code == 200 and accepted.json() == {"ok": True}
    assert any("UPDATE users SET password_hash" in query for query in state["queries"])
    assert any("DELETE FROM password_resets" in query for query in state["queries"])
    assert any("DELETE FROM sessions" in query for query in state["queries"])
    auth._attempts.clear()


def test_reset_email_is_single_language_and_site_styled():
    """ضمان أن بريد الرمز بلغة واحدة فقط وبألوان الموقع."""
    from .mailer import reset_email

    subject_en, html_en, text_en = reset_email("482913", "en", 15)
    subject_ar, html_ar, _ = reset_email("482913", "ar", 15)
    assert "482913" in html_en and "482913" in text_en and "#3d7fe0" in html_en and "#151416" in html_en
    assert 'dir="rtl"' in html_ar and "رمز التحقق" in html_ar and "رمز التحقق" in subject_ar
    # لا حروف عربية في النسخة الإنجليزية.
    assert not any("\u0600" <= char <= "\u06ff" for char in subject_en + html_en + text_en)
    # ولا نص إنجليزي في العربية سوى اسم العلامة.
    assert "Reset your password" not in html_ar and "VERIFICATION CODE" not in html_ar
