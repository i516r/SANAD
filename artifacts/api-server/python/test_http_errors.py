"""اختبارات عقد أخطاء المسارات المجهولة والطرائق غير المدعومة في API."""

from fastapi.testclient import TestClient

from . import main


def test_unknown_api_path_uses_machine_readable_error(monkeypatch):
    """يحافظ المسار المجهول على رمز خطأ ثابت بدل استجابة FastAPI الافتراضية."""
    monkeypatch.setattr(main, "ensure_index", lambda: None)
    monkeypatch.setattr(main, "ensure_guide_index", lambda: None)
    monkeypatch.setattr(main, "connection", lambda: _NoopConnection())
    with TestClient(main.app) as client:
        response = client.get("/api/no-such-endpoint")
        assert response.status_code == 404
        assert response.json() == {"code": "NOT_FOUND", "error": "Route not found."}


def test_unsupported_api_method_uses_machine_readable_error(monkeypatch):
    """يثبت أسبقية حماية المصدر ثم صيغة 405 الموحدة عند إرسال Origin صالح."""
    monkeypatch.setattr(main, "ensure_index", lambda: None)
    monkeypatch.setattr(main, "ensure_guide_index", lambda: None)
    monkeypatch.setattr(main, "connection", lambda: _NoopConnection())
    with TestClient(main.app) as client:
        response = client.patch("/api/healthz")
        assert response.status_code == 403  # Same-origin protection still runs first.
        response = client.patch("/api/healthz", headers={"Origin": "http://testserver"})
        assert response.status_code == 405
        assert response.json() == {"code": "INVALID_INPUT", "error": "Method not allowed."}


class _NoopConnection:
    """بديل اتصال بدء التشغيل؛ هذه الاختبارات لا تقيس قاعدة البيانات."""

    # دوال فارغة تجعل الكائن يتصرف كاتصال حقيقي داخل with دون أي عمل فعلي.
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, *_args):
        return None

def test_oversized_json_body_is_rejected_before_reading(monkeypatch):
    """الجسم الأكبر من حد JSON يُرفض من ترويسة الطول قبل قراءته."""
    monkeypatch.setattr(main, "ensure_index", lambda: None)
    monkeypatch.setattr(main, "ensure_guide_index", lambda: None)
    monkeypatch.setattr(main, "connection", lambda: _NoopConnection())
    with TestClient(main.app) as client:
        response = client.post(
            "/api/auth/login", content=b"x" * (64 * 1024 + 1),
            headers={"origin": "http://testserver", "content-type": "application/json"},
        )
    assert response.status_code == 413
    assert response.json()["code"] == "INVALID_INPUT"


def test_responses_carry_security_headers(monkeypatch):
    """كل رد API يحمل ترويسات الحماية ويمنع التخزين المؤقت."""
    monkeypatch.setattr(main, "ensure_index", lambda: None)
    monkeypatch.setattr(main, "ensure_guide_index", lambda: None)
    monkeypatch.setattr(main, "connection", lambda: _NoopConnection())
    with TestClient(main.app) as client:
        response = client.get("/api/healthz")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
