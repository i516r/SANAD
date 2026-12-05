"""فحص يدوي شامل لتكامل ترحيل SANAD؛ ينشئ حساب اختبار معزولًا ويحذفه.

شغّله من جذر مساحة العمل مع APP_BASE_URL وDATABASE_URL. يغطي المصادقة
والمحادثات والرد المدعوم بالمراجع ثم يحذف الحساب الذي أنشأه في كتلة finally.
"""

import json
import os
import ssl
import uuid

import httpx
import psycopg


def main() -> None:
    """تنفيذ الرحلة من إنشاء الحساب حتى تسجيل الدخول بعد الخروج."""
    base = os.environ['APP_BASE_URL'].rstrip('/')
    email = f"sanad-check-{uuid.uuid4().hex[:12]}@example.test"
    phone = "+1202" + str(int(uuid.uuid4().hex[:7], 16) % 10_000_000).zfill(7)
    password = "MigrationTest42LongEnough"
    user_id = None
    prompt = (
        "Create a risk register for a hospital records migration: include integration "
        "failures, data loss, vendor delays, likelihood, impact, owners, mitigation and contingency."
    )

    with httpx.Client(
        base_url=base,
        headers={"Origin": base},
        verify=ssl.get_default_verify_paths().cafile or True,
        timeout=105,
    ) as client:
        def check(method: str, path: str, expected: int, **kwargs):
            """إرسال طلب إلى API مع فحص رمز الحالة المتوقع وإظهار المسار عند الإخفاق."""
            response = client.request(method, "/api" + path, **kwargs)
            print(f"{method} {path}: {response.status_code}", flush=True)
            assert response.status_code == expected, response.text[:500]
            return response

        # يترك الاختبار الأثر الوحيد المؤقت في متغير user_id كي ينظف حسابه وحده.
        try:
            assert check("GET", "/healthz", 200).json() == {"status": "ok"}
            signup = check(
                "POST",
                "/auth/signup",
                201,
                json={"email": email, "phone": phone, "password": password},
            )
            user_id = signup.json()["user"]["id"]
            assert check("GET", "/auth/me", 200).json()["user"]["id"] == user_id
            conversation_id = check("POST", "/conversations", 201, json={}).json()["id"]
            assert check("GET", "/conversations", 200).json()[0]["id"] == conversation_id
            check("PATCH", f"/conversations/{conversation_id}", 200, json={"title": "Integration test"})
            message_id = str(uuid.uuid4())
            reply = check(
                "POST",
                f"/conversations/{conversation_id}/messages",
                200,
                json={"message": prompt, "clientMessageId": message_id},
            ).json()
            assert [item["role"] for item in reply["messages"]] == ["user", "assistant"]
            sources = reply["messages"][-1].get("sources", [])
            print("Retrieved references:", [item["title"] for item in sources], flush=True)
            assert sources and any("risk" in item["title"].lower() for item in sources)
            assert len(reply["messages"][-1]["content"]) > 30
            check("POST", f"/conversations/{conversation_id}/retry", 200, json={"messageId": message_id})
            check(
                "POST",
                f"/conversations/{conversation_id}/messages",
                200,
                json={"message": prompt, "clientMessageId": message_id},
            )
            # البث: سؤال متابعة يجب أن يصل على عدة أجزاء ثم حدث done بالمحادثة المحفوظة.
            events = []
            with client.stream(
                "POST", f"/api/conversations/{conversation_id}/messages/stream",
                json={"message": "Summarise that in three bullet points.", "clientMessageId": str(uuid.uuid4())},
            ) as stream:
                assert stream.status_code == 200, stream.read()[:500]
                events = [json.loads(line) for line in stream.iter_lines() if line.strip()]
            deltas = [event for event in events if event["type"] == "delta"]
            print(f"POST /conversations/{{id}}/messages/stream: {len(deltas)} deltas, last={events[-1]['type']}", flush=True)
            assert len(deltas) > 1 and events[-1]["type"] == "done"
            saved = events[-1]["conversation"]["messages"][-1]
            assert saved["role"] == "assistant" and saved["content"] == "".join(e["text"] for e in deltas).strip()
            assert all(source.get("excerpt") for source in saved.get("sources", []))
            check("DELETE", f"/conversations/{conversation_id}", 204)
            check("POST", "/auth/logout", 200)
            check("GET", "/auth/me", 401)
            check("POST", "/auth/login", 200, json={"email": email, "password": password})
            print("PASS: FastAPI + PostgreSQL + local FAISS + the LLM + sessions", flush=True)
        finally:
            if user_id:
                # حذف المستخدم يزيل بياناته التابعة بحسب قيود المخطط؛ لا يمس بيانات أخرى.
                with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
                    connection.execute("DELETE FROM users WHERE id = %s", (user_id,))
                print("Removed the isolated test account and its conversation data.", flush=True)


if __name__ == "__main__":
    main()