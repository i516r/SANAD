"""حفظ محادثات المستخدمين ومزامنة توليد ردود المستشار.

كل استعلام يقيّد المحادثة بمالكها، ورسائل العميل قابلة لإعادة الإرسال
بمعرّف ثابت؛ وتمنع مطالبة lease متنازع عليها توليد ردين للمطالبة نفسها.
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Any, AsyncIterator, Callable
from uuid import UUID, uuid4

from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg.types.json import Jsonb

from .attachments import (
    MAX_TOTAL_BYTES, Attachment, AttachmentError, content_blocks, prepare_attachments,
)
from .auth import require_user
from .db import connection
from .plan_export import DOCX_MEDIA_TYPE, markdown_to_docx, plan_title
from .rag import AdvisorFailure, answer_from_history, plan_from_history

router = APIRouter(prefix="/api")
# مهلة كافية لطلب النموذج؛ انتهاءها يسمح لمحاولة لاحقة باستعادة مطالبة عالقة.
PROCESSING_LEASE = timedelta(minutes=2)
# مهام توليد الردود المبثوثة الجارية (انظر stream_message).
_background_tasks: set[asyncio.Task[None]] = set()
# حد توليد لكل مستخدم يحمي تكلفة النموذج من الإغراق بحساب واحد: عدد الردود والخطط في النافذة.
_GENERATION_WINDOW = 5 * 60
_MAX_REPLIES = 30
_MAX_PLANS = 5
_generations: dict[tuple[str, str], deque[float]] = {}
_UUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)


def _error(status: int, code: str, message: str) -> JSONResponse:
    """صيغة الخطأ الموحدة لعقود واجهة المحادثات."""
    return JSONResponse(status_code=status, content={"code": code, "error": message})


def _throttled(user_id: Any, kind: str, limit: int) -> JSONResponse | None:
    """تسجيل محاولة توليد للمستخدم، أو رد 429 إن تجاوز حدّه ضمن النافذة."""
    now = time.monotonic()
    times = _generations.setdefault((str(user_id), kind), deque())
    while times and times[0] <= now - _GENERATION_WINDOW:
        times.popleft()
    if len(times) >= limit:
        return _error(429, "RATE_LIMIT", "Too many requests. Please wait a few minutes and try again.")
    times.append(now)
    return None


def _uuid(value: Any) -> UUID | None:
    """قبول UUID نصي صحيح فقط قبل تمريره إلى استعلامات قاعدة البيانات."""
    if not isinstance(value, str) or not _UUID_PATTERN.fullmatch(value):
        return None
    try:
        return UUID(value)
    except (ValueError, AttributeError):
        return None


def _milliseconds(value: datetime) -> int:
    """تطبيع التاريخ إلى UTC عند غياب المنطقة الزمنية ثم تحويله لعقد الواجهة بالميلي ثانية."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.timestamp() * 1000)


def _present(conversation: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    """تحويل صفوف قاعدة البيانات إلى شكل API، مع إرفاق المصادر عند وجودها فقط."""
    presented_messages = []
    for message in messages:
        item: dict[str, Any] = {
            "id": str(message["id"]),
            "role": message["role"],
            "content": message["content"],
            "createdAt": _milliseconds(message["created_at"]),
        }
        if message.get("sources"):
            item["sources"] = message["sources"]
        if message.get("attachments"):
            item["attachments"] = message["attachments"]
        presented_messages.append(item)
    return {
        "id": str(conversation["id"]),
        "title": conversation["title"],
        "createdAt": _milliseconds(conversation["created_at"]),
        "updatedAt": _milliseconds(conversation["updated_at"]),
        "messages": presented_messages,
    }


def _attach_files(conn: Any, messages: list[dict[str, Any]]) -> None:
    """إضافة وصف المرفقات (الاسم والنوع والحجم دون المحتوى) إلى رسائل المستخدم التي تحملها."""
    ids = [message["id"] for message in messages if message["role"] == "user"]
    if not ids:
        return
    rows = conn.execute(
        """SELECT id, message_id, name, kind, size FROM message_attachments
           WHERE message_id = ANY(%s) ORDER BY position ASC""",
        (ids,),
    ).fetchall()
    by_message: dict[UUID, list[dict[str, Any]]] = {}
    for row in rows:
        by_message.setdefault(row["message_id"], []).append(
            {"id": str(row["id"]), "name": row["name"], "kind": row["kind"], "size": row["size"]}
        )
    for message in messages:
        if message["id"] in by_message:
            message["attachments"] = by_message[message["id"]]


def _load_conversation(user_id: UUID, conversation_id: UUID) -> dict[str, Any] | None:
    """تحميل المحادثة ورسائلها بعد التحقق من الملكية في شرط الاستعلام نفسه."""
    with connection() as conn:
        conversation = conn.execute(
            "SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = %s AND user_id = %s",
            (conversation_id, user_id),
        ).fetchone()
        if not conversation:
            return None
        messages = conn.execute(
            """SELECT id, role, content, sources, created_at, response_complete,
                      processing_token, processing_lease_until
               FROM messages WHERE conversation_id = %s ORDER BY created_at ASC, id ASC""",
            (conversation_id,),
        ).fetchall()
        _attach_files(conn, messages)
    return _present(conversation, messages)


@router.get("/conversations")
def list_conversations(user: dict[str, Any] = Depends(require_user)) -> Response:
    """سرد محادثات المالك ورسائلها باستعلام مجمّع بدل استعلام لكل محادثة."""
    if isinstance(user, JSONResponse):
        return user
    user_id = user["id"]
    with connection() as conn:
        conversations = conn.execute(
            """SELECT id, user_id, title, created_at, updated_at FROM conversations
               WHERE user_id = %s ORDER BY updated_at DESC""",
            (user_id,),
        ).fetchall()
        if not conversations:
            return JSONResponse(content=[])
        ids = [item["id"] for item in conversations]
        messages = conn.execute(
            """SELECT id, conversation_id, role, content, sources, created_at
               FROM messages WHERE conversation_id = ANY(%s)
               ORDER BY created_at ASC, id ASC""",
            (ids,),
        ).fetchall()
        _attach_files(conn, messages)
    by_conversation: dict[UUID, list[dict[str, Any]]] = {}
    for message in messages:
        by_conversation.setdefault(message["conversation_id"], []).append(message)
    return JSONResponse(content=[_present(item, by_conversation.get(item["id"], [])) for item in conversations])


@router.post("/conversations")
def create_conversation(user: dict[str, Any] = Depends(require_user)) -> Response:
    """إنشاء محادثة فارغة مرتبطة بالمستخدم المصادق عليه."""
    if isinstance(user, JSONResponse):
        return user
    with connection() as conn:
        conversation = conn.execute(
            "INSERT INTO conversations (user_id) VALUES (%s) RETURNING id, user_id, title, created_at, updated_at",
            (user["id"],),
        ).fetchone()
    return JSONResponse(status_code=201, content=_present(conversation, []))


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str, request: Request, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """تغيير عنوان محادثة مملوكة للمستخدم؛ لا يكشف وجود محادثة تخص مستخدمًا آخر."""
    if isinstance(user, JSONResponse):
        return user
    parsed_id = _uuid(conversation_id)
    try:
        body = await request.json()
    except Exception:
        body = None
    title = body.get("title") if isinstance(body, dict) else None
    if parsed_id is None or not isinstance(title, str) or not title.strip() or len(title) > 80:
        return _error(400, "INVALID_INPUT", "Enter a valid conversation title.")
    with connection() as conn:
        updated = conn.execute(
            """UPDATE conversations SET title = %s, updated_at = %s
               WHERE id = %s AND user_id = %s RETURNING id""",
            (title.strip(), datetime.now(timezone.utc), parsed_id, user["id"]),
        ).fetchone()
    if not updated:
        return _error(404, "NOT_FOUND", "Conversation not found.")
    result = _load_conversation(user["id"], parsed_id)
    return JSONResponse(content=result)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: dict[str, Any] = Depends(require_user)) -> Response:
    """حذف المحادثة بالمالك والمعرّف معًا؛ تعتمد إزالة الرسائل على علاقة قاعدة البيانات."""
    if isinstance(user, JSONResponse):
        return user
    parsed_id = _uuid(conversation_id)
    if parsed_id is None:
        return _error(400, "INVALID_INPUT", "Invalid conversation identifier.")
    with connection() as conn:
        deleted = conn.execute(
            "DELETE FROM conversations WHERE id = %s AND user_id = %s RETURNING id",
            (parsed_id, user["id"]),
        ).fetchone()
    if not deleted:
        return _error(404, "NOT_FOUND", "Conversation not found.")
    return Response(status_code=204)


@router.get("/conversations/{conversation_id}/attachments/{attachment_id}")
def get_attachment(
    conversation_id: str, attachment_id: str, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """محتوى مرفق لعرضه أو تنزيله؛ شرط الملكية في الاستعلام نفسه فلا يصل أحد لمرفقات غيره."""
    if isinstance(user, JSONResponse):
        return user
    parsed_id, parsed_attachment = _uuid(conversation_id), _uuid(attachment_id)
    if parsed_id is None or parsed_attachment is None:
        return _error(400, "INVALID_INPUT", "Invalid attachment identifier.")
    with connection() as conn:
        row = conn.execute(
            """SELECT a.name, a.kind, a.media_type, a.data FROM message_attachments a
               JOIN messages m ON m.id = a.message_id
               JOIN conversations c ON c.id = m.conversation_id
               WHERE a.id = %s AND c.id = %s AND c.user_id = %s""",
            (parsed_attachment, parsed_id, user["id"]),
        ).fetchone()
    if not row:
        return _error(404, "NOT_FOUND", "Attachment not found.")
    # الصور فقط تُعرض داخل الصفحة؛ بقية الملفات تُنزَّل ولا يفتحها المتصفح كصفحة من موقعنا.
    disposition = "inline" if row["kind"] == "image" else "attachment"
    return Response(
        content=bytes(row["data"]),
        media_type=row["media_type"],
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row['name'])}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=86400",
        },
    )


def _add_or_find_user_message(
    user_id: UUID, conversation_id: UUID, content: str, client_message_id: UUID | None,
    attachments: list[Attachment] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """إدراج مطالبة المستخدم أو إرجاع الموجودة بأمان عند إعادة الإرسال."""
    with connection() as conn:
        # قفل صف المحادثة يسلسل الكتابات المتزامنة، وفحص المالك يمنع الوصول العابر للحسابات.
        conversation = conn.execute(
            "SELECT id, title FROM conversations WHERE id = %s AND user_id = %s FOR UPDATE",
            (conversation_id, user_id),
        ).fetchone()
        if not conversation:
            return None, "NOT_FOUND"
        if client_message_id:
            # UUID من العميل مفتاح idempotency: لا يعاد استخدامه لمحتوى أو دور مختلف.
            existing = conn.execute(
                "SELECT id, role, content, response_complete FROM messages WHERE id = %s AND conversation_id = %s",
                (client_message_id, conversation_id),
            ).fetchone()
            if existing:
                if existing["role"] != "user" or existing["content"] != content:
                    return None, "IDEMPOTENCY_CONFLICT"
                return existing, None
        latest = conn.execute(
            """SELECT id, role, content, response_complete FROM messages
               WHERE conversation_id = %s ORDER BY created_at DESC, id DESC LIMIT 1""",
            (conversation_id,),
        ).fetchone()
        if latest and latest["role"] == "user" and not latest["response_complete"]:
            # لا تبدأ مطالبة جديدة قبل إكمال رد المطالبة السابقة أو استعادتها عبر retry.
            return None, "IN_PROGRESS"
        if client_message_id:
            created = conn.execute(
                """INSERT INTO messages (id, conversation_id, role, content)
                   VALUES (%s, %s, 'user', %s) ON CONFLICT (id) DO NOTHING
                   RETURNING id, role, content, response_complete""",
                (client_message_id, conversation_id, content),
            ).fetchone()
        else:
            created = conn.execute(
                """INSERT INTO messages (conversation_id, role, content)
                   VALUES (%s, 'user', %s) RETURNING id, role, content, response_complete""",
                (conversation_id, content),
            ).fetchone()
        if not created:
            return None, "IDEMPOTENCY_CONFLICT"
        # المرفقات تُحفظ في معاملة الرسالة نفسها: إما الرسالة بملفاتها كاملة أو لا شيء.
        for position, item in enumerate(attachments or []):
            conn.execute(
                """INSERT INTO message_attachments
                       (message_id, name, kind, media_type, size, position, data, extracted_text)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (created["id"], item.name, item.kind, item.media_type, len(item.data), position,
                 item.data, item.extracted_text),
            )
        # رسالة بملفات دون نص تأخذ المحادثة عنوانها من اسم أول ملف.
        title = content.strip()[:80] or (attachments[0].name[:80] if attachments else "")
        conn.execute(
            """UPDATE conversations SET updated_at = %s,
               title = CASE WHEN title = '' THEN %s ELSE title END
               WHERE id = %s AND user_id = %s""",
            (datetime.now(timezone.utc), title, conversation_id, user_id),
        )
        return created, None


def _claim_response(conversation_id: UUID, message_id: UUID) -> tuple[str, UUID | None]:
    """مطالبة ذرية برسالة غير مجابة عبر رمز ومدة lease تمنع العاملين المتزامنين."""
    now = datetime.now(timezone.utc)
    token = uuid4()
    with connection() as conn:
        # الشرط المحدث ذريًا هو نقطة التنافس؛ لا يمتلك الرسالة إلا عامل واحد أو lease منتهٍ.
        claimed = conn.execute(
            """UPDATE messages SET processing_token = %s, processing_lease_until = %s
               WHERE id = %s AND conversation_id = %s AND role = 'user'
                 AND response_complete = false
                 AND (processing_token IS NULL OR processing_lease_until <= %s)
               RETURNING id""",
            (token, now + PROCESSING_LEASE, message_id, conversation_id, now),
        ).fetchone()
        if claimed:
            return "claimed", token
        current = conn.execute(
            """SELECT response_complete FROM messages
               WHERE id = %s AND conversation_id = %s AND role = 'user'""",
            (message_id, conversation_id),
        ).fetchone()
    return ("completed" if current and current["response_complete"] else "in-progress"), None


# حدّ نصوص المرفقات المرسلة في الطلب الواحد (السؤال الحالي وسجله) حتى لا يتجاوز سياق النموذج.
_ATTACHMENT_TEXT_BUDGET = 250_000


def _attachment_blocks(messages: list[dict[str, Any]]) -> dict[UUID, list[dict[str, Any]]]:
    """كتل النموذج اللغوي لمرفقات الرسائل المعطاة (مرتبة زمنيًا)، بحسب معرّف الرسالة.

    الأحدث أولًا ضمن ميزانية: مرفقات السؤال الحالي تُرسل كاملة دائمًا، ومرفقات الأسئلة
    السابقة تُعاد ما دامت الميزانية تسمح (لأسئلة المتابعة عن الملف نفسه)، وما زاد يُذكر باسمه فقط.
    """
    ids = [message["id"] for message in messages if message["role"] == "user"]
    if not ids:
        return {}
    with connection() as conn:
        rows = conn.execute(
            """SELECT id, message_id, name, kind, media_type, size, extracted_text
               FROM message_attachments WHERE message_id = ANY(%s) ORDER BY position ASC""",
            (ids,),
        ).fetchall()
        if not rows:
            return {}
        by_message: dict[UUID, list[dict[str, Any]]] = {}
        for row in rows:
            by_message.setdefault(row["message_id"], []).append(row)
        binary_budget, text_budget = MAX_TOTAL_BYTES, _ATTACHMENT_TEXT_BUDGET
        wanted: list[UUID] = []
        for message_id in reversed(ids):
            for row in by_message.get(message_id, []):
                if row["kind"] == "text":
                    text_budget -= len(row["extracted_text"] or "")
                    if text_budget < 0:
                        row["extracted_text"] = "[This earlier file is no longer included in full.]"
                elif binary_budget >= row["size"]:
                    binary_budget -= row["size"]
                    wanted.append(row["id"])
        data = {
            row["id"]: row["data"] for row in conn.execute(
                "SELECT id, data FROM message_attachments WHERE id = ANY(%s)", (wanted,),
            ).fetchall()
        } if wanted else {}
    blocks: dict[UUID, list[dict[str, Any]]] = {}
    for message_id, items in by_message.items():
        blocks[message_id] = []
        for row in items:
            if row["kind"] == "text" or row["id"] in data:
                blocks[message_id] += content_blocks([{**row, "data": data.get(row["id"], b"")}])
            else:
                blocks[message_id] += content_blocks([row], include_binary=False)
    return blocks


async def _process_unanswered(
    user_id: UUID, conversation_id: UUID, message_id: UUID,
    on_delta: Callable[[str], None] | None = None,
) -> str:
    """توليد الإجابة ثم حفظها فقط إذا ظل رمز المطالبة ملكًا لهذه المحاولة.

    on_delta اختياري: يستقبل أجزاء الرد أثناء البث، والحفظ يبقى بعد اكتمال الرد فقط.
    """
    state, claim_token = _claim_response(conversation_id, message_id)
    if state != "claimed" or claim_token is None:
        return state
    try:
        with connection() as conn:
            history = conn.execute(
                """SELECT id, role, content, sources, created_at FROM messages
                   WHERE conversation_id = %s ORDER BY created_at ASC, id ASC""",
                (conversation_id,),
            ).fetchall()
        # نرسل السجل السابق للمطالبة فقط؛ تضمينها في history أيضًا يكرر نص السؤال.
        prompt_index = next(
            (index for index, message in enumerate(history)
             if message["id"] == message_id and message["role"] == "user"),
            -1,
        )
        if prompt_index < 0:
            raise RuntimeError("Persisted prompt message not found")
        prompt = history[prompt_index]
        # مرفقات السؤال وآخر 12 رسالة قبله فقط (النافذة نفسها التي يرسلها rag.py للنموذج).
        files = await asyncio.to_thread(_attachment_blocks, history[max(0, prompt_index - 12):prompt_index + 1])
        reply, sources = await answer_from_history(
            [{"role": item["role"], "content": item["content"], "attachments": files.get(item["id"], [])}
             for item in history[:prompt_index]],
            prompt["content"],
            on_delta,
            files.get(message_id, []),
        )
        # لا يُثبت الرد إلا إن لم تستولِ محاولة أخرى على lease أثناء انتظار النموذج اللغوي.
        with connection() as conn:
            claimed = conn.execute(
                """UPDATE messages SET response_complete = true, processing_token = NULL,
                           processing_lease_until = NULL
                   WHERE id = %s AND conversation_id = %s AND processing_token = %s
                     AND response_complete = false RETURNING id""",
                (message_id, conversation_id, claim_token),
            ).fetchone()
            if not claimed:
                return "in-progress"
            conn.execute(
                """INSERT INTO messages (conversation_id, role, content, sources)
                   VALUES (%s, 'assistant', %s, %s)""",
                (conversation_id, reply, Jsonb(sources)),
            )
            conn.execute(
                """UPDATE conversations SET updated_at = %s
                   WHERE id = %s AND user_id = %s""",
                (datetime.now(timezone.utc), conversation_id, user_id),
            )
        return "completed"
    except Exception:
        # إخلاء lease الخاصة بهذه المحاولة يتيح إعادة المحاولة فورًا بعد فشل المزود.
        with connection() as conn:
            conn.execute(
                """UPDATE messages SET processing_token = NULL, processing_lease_until = NULL
                   WHERE id = %s AND conversation_id = %s AND processing_token = %s""",
                (message_id, conversation_id, claim_token),
            )
        raise


def _advisor_error_details(exc: Exception) -> tuple[str, str]:
    """رمز ورسالة آمنان لخطأ المستشار؛ تفاصيل الأخطاء غير المعروفة لا تصل للعميل."""
    if isinstance(exc, AdvisorFailure):
        return exc.code, str(exc)
    return "UPSTREAM_ERROR", "The advisor could not complete this request. Please try again later."


def _advisor_error(exc: Exception) -> JSONResponse:
    """تحويل أخطاء المستشار إلى عقد 502 آمن مع الحفاظ على رمزه المعروف."""
    return _error(502, *_advisor_error_details(exc))


@router.post("/conversations/{conversation_id}/plan")
async def export_plan(conversation_id: str, user: dict[str, Any] = Depends(require_user)) -> Response:
    """توليد الخطة العامة للمشروع من المحادثة وتنزيلها كملف Word."""
    if isinstance(user, JSONResponse):
        return user
    parsed_id = _uuid(conversation_id)
    if parsed_id is None:
        return _error(400, "INVALID_INPUT", "Invalid conversation identifier.")

    def load() -> list[dict[str, Any]] | None:
        with connection() as conn:
            owned = conn.execute(
                "SELECT 1 FROM conversations WHERE id = %s AND user_id = %s", (parsed_id, user["id"]),
            ).fetchone()
            if not owned:
                return None
            return conn.execute(
                """SELECT id, role, content FROM messages
                   WHERE conversation_id = %s ORDER BY created_at ASC, id ASC""",
                (parsed_id,),
            ).fetchall()

    history = await asyncio.to_thread(load)
    if history is None:
        return _error(404, "NOT_FOUND", "Conversation not found.")
    if not history:
        return _error(400, "INVALID_INPUT", "Describe your project in the conversation first.")
    limited = _throttled(user["id"], "plan", _MAX_PLANS)
    if limited:
        return limited
    try:
        # النافذة نفسها التي يرسلها plan_from_history للنموذج (آخر 20 رسالة) مع مرفقاتها.
        recent = history[-20:]
        files = await asyncio.to_thread(_attachment_blocks, recent)
        plan = await plan_from_history(
            [{"role": item["role"], "content": item["content"], "attachments": files.get(item["id"], [])}
             for item in recent]
        )
        document = await asyncio.to_thread(markdown_to_docx, plan)
    except Exception as exc:
        return _advisor_error(exc)
    # اسم الملف من عنوان الخطة بعد حذف ما لا يصلح في أسماء الملفات.
    name = re.sub(r'[\\/:*?"<>|\r\n]+', " ", plan_title(plan)).strip()[:80] or "Project Plan"
    return Response(
        content=document,
        media_type=DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.docx",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


async def _accept_message(
    conversation_id: str, request: Request, user: dict[str, Any],
) -> tuple[UUID, dict[str, Any]] | JSONResponse:
    """التحقق من الطلب وحفظ سؤال المستخدم (أو إيجاده عند إعادة الإرسال).

    يعيد (معرّف المحادثة، رسالة المستخدم) عند النجاح، أو رد خطأ جاهزًا.
    """
    parsed_id = _uuid(conversation_id)
    # حجم الجسم محدود مسبقًا في main.py قبل قراءته في الذاكرة.
    limited = _throttled(user["id"], "reply", _MAX_REPLIES)
    if limited:
        return limited
    try:
        body = await request.json()
    except Exception:
        body = None
    content = body.get("message") if isinstance(body, dict) else None
    raw_files = body.get("attachments") if isinstance(body, dict) else None
    client_id_value = body.get("clientMessageId") if isinstance(body, dict) else None
    client_id = None if client_id_value is None else _uuid(client_id_value)
    # النص إلزامي إلا إذا أُرفقت ملفات؛ حينها يكفي الملف وحده.
    if (parsed_id is None or not isinstance(content, str) or len(content) > 12000
            or not (content.strip() or raw_files) or (client_id_value is not None and client_id is None)):
        return _error(400, "INVALID_INPUT", "Enter a valid message (up to 12,000 characters).")
    try:
        # قراءة الملفات (فك الضغط، معالجة الصور) في خيط جانبي كي لا تتوقف بقية الطلبات.
        prepared = await asyncio.to_thread(prepare_attachments, raw_files)
    except AttachmentError as exc:
        return _error(400, exc.code, str(exc))
    accepted, error = _add_or_find_user_message(user["id"], parsed_id, content, client_id, prepared)
    if error == "NOT_FOUND":
        return _error(404, "NOT_FOUND", "Conversation not found.")
    if error == "IDEMPOTENCY_CONFLICT":
        return _error(409, "IDEMPOTENCY_CONFLICT", "The client message identifier is already in use.")
    if error == "IN_PROGRESS" or accepted is None:
        return _error(409, "IN_PROGRESS", "A response for this conversation is already in progress.")
    return parsed_id, accepted


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: str, request: Request, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """استقبال مطالبة جديدة أو إعادة إرسال idempotent ثم معالجة الرد وإرجاع السجل الكامل."""
    if isinstance(user, JSONResponse):
        return user
    result = await _accept_message(conversation_id, request, user)
    if isinstance(result, JSONResponse):
        return result
    parsed_id, accepted = result
    try:
        state = await _process_unanswered(user["id"], parsed_id, accepted["id"])
    except Exception as exc:
        return _advisor_error(exc)
    if state == "in-progress":
        return _error(409, "IN_PROGRESS", "A response for this message is already in progress.")
    return JSONResponse(content=_load_conversation(user["id"], parsed_id))


@router.post("/conversations/{conversation_id}/messages/stream")
async def stream_message(
    conversation_id: str, request: Request, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """مثل send_message لكن الرد يُبث للواجهة جزءًا جزءًا أثناء كتابته.

    الرد بصيغة NDJSON (كائن JSON في كل سطر):
      {"type": "delta", "text": "..."}              جزء جديد من نص الرد
      {"type": "done", "conversation": {...}}        اكتمل الرد وحُفظ؛ المحادثة كاملة
      {"type": "error", "code": "...", "error": "..."} فشل التوليد؛ السؤال يبقى محفوظًا
    أخطاء التحقق (400/401/404/409) قبل بدء البث ترجع JSON عاديًا كبقية المسارات.
    """
    if isinstance(user, JSONResponse):
        return user
    result = await _accept_message(conversation_id, request, user)
    if isinstance(result, JSONResponse):
        return result
    parsed_id, accepted = result
    return _stream_reply(user["id"], parsed_id, accepted["id"])


def _ndjson(events: AsyncIterator[str]) -> StreamingResponse:
    """رد HTTP يبث أسطر NDJSON دون تخزين مؤقت في الوكلاء."""
    return StreamingResponse(
        events,
        media_type="application/x-ndjson",
        # منع التخزين المؤقت في الوكلاء كي تصل الأجزاء فور كتابتها.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _stream_reply(user_id: UUID, conversation_id: UUID, message_id: UUID) -> StreamingResponse:
    """توليد رد سؤال محفوظ وبثه كأحداث delta ثم done أو error (يستخدمه الإرسال وإعادة المحاولة)."""
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def generate() -> None:
        """تشغيل التوليد ووضع أحداثه في الطابور؛ لا يرمي أي استثناء."""
        try:
            state = await _process_unanswered(
                user_id, conversation_id, message_id,
                lambda text: queue.put_nowait({"type": "delta", "text": text}),
            )
            if state == "in-progress":
                event = {"type": "error", "code": "IN_PROGRESS",
                         "error": "A response for this message is already in progress."}
            else:
                event = {"type": "done", "conversation": _load_conversation(user_id, conversation_id)}
        except Exception as exc:
            code, message = _advisor_error_details(exc)
            event = {"type": "error", "code": code, "error": message}
        queue.put_nowait(event)
        queue.put_nowait(None)

    async def events() -> AsyncIterator[str]:
        """قراءة الطابور وإرسال كل حدث كسطر JSON حتى النهاية."""
        # التوليد يعمل كمهمة مستقلة: لو أغلق المستخدم الصفحة يكتمل الرد ويُحفظ رغم ذلك.
        # نحتفظ بمرجع للمهمة حتى لا يحذفها جامع القمامة قبل انتهائها.
        task = asyncio.create_task(generate())
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
        while (item := await queue.get()) is not None:
            yield json.dumps(item, ensure_ascii=False) + "\n"
        await task

    return _ndjson(events())


async def _check_retry(
    conversation_id: str, request: Request, user: dict[str, Any],
) -> tuple[UUID, UUID | None] | JSONResponse:
    """التحقق من طلب إعادة المحاولة.

    يعيد (معرّف المحادثة، معرّف السؤال المطلوب توليد رده)، والمعرّف None يعني أن
    السؤال أُجيب مسبقًا (نجاح idempotent)، أو رد خطأ جاهزًا.
    """
    parsed_id = _uuid(conversation_id)
    limited = _throttled(user["id"], "reply", _MAX_REPLIES)
    if limited:
        return limited
    try:
        body = await request.json()
    except Exception:
        body = None
    message_id_value = body.get("messageId") if isinstance(body, dict) else None
    message_id = _uuid(message_id_value)
    if parsed_id is None or message_id is None:
        return _error(400, "INVALID_INPUT", "Enter a valid message identifier.")
    with connection() as conn:
        conversation = conn.execute(
            "SELECT id FROM conversations WHERE id = %s AND user_id = %s",
            (parsed_id, user["id"]),
        ).fetchone()
        if not conversation:
            return _error(404, "NOT_FOUND", "Conversation not found.")
        messages = conn.execute(
            """SELECT id, role, content, sources, created_at, response_complete
               FROM messages WHERE conversation_id = %s
               ORDER BY created_at DESC, id DESC""",
            (parsed_id,),
        ).fetchall()
    # التحقق من كون الرسالة الأخيرة غير المجابة يمنع استبدال تاريخ سابق بإعادة محاولة قديمة.
    requested = next((item for item in messages if item["id"] == message_id), None)
    if not requested:
        return _error(404, "NOT_FOUND", "Message not found.")
    latest = messages[0] if messages else None
    if requested["response_complete"] and latest and latest["role"] == "assistant":
        chronological = list(reversed(messages))
        latest_user = chronological[-2] if len(chronological) >= 2 else None
        if latest_user and latest_user["id"] == requested["id"] and latest_user["role"] == "user":
            return parsed_id, None
    if not latest or latest["id"] != requested["id"] or latest["role"] != "user" or latest["response_complete"]:
        return _error(400, "INVALID_INPUT", "Only the latest unanswered user message can be retried.")
    return parsed_id, latest["id"]


@router.post("/conversations/{conversation_id}/retry")
async def retry_message(
    conversation_id: str, request: Request, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """إعادة معالجة أحدث مطالبة مستخدم غير مجابة؛ المكتمل يعاد كنجاح idempotent."""
    if isinstance(user, JSONResponse):
        return user
    result = await _check_retry(conversation_id, request, user)
    if isinstance(result, JSONResponse):
        return result
    parsed_id, message_id = result
    if message_id is not None:
        try:
            state = await _process_unanswered(user["id"], parsed_id, message_id)
        except Exception as exc:
            return _advisor_error(exc)
        if state == "in-progress":
            return _error(409, "IN_PROGRESS", "A response for this message is already in progress.")
    return JSONResponse(content=_load_conversation(user["id"], parsed_id))


@router.post("/conversations/{conversation_id}/retry/stream")
async def retry_message_stream(
    conversation_id: str, request: Request, user: dict[str, Any] = Depends(require_user),
) -> Response:
    """مثل retry لكن الرد يُبث بنفس أحداث stream_message (delta ثم done أو error)."""
    if isinstance(user, JSONResponse):
        return user
    result = await _check_retry(conversation_id, request, user)
    if isinstance(result, JSONResponse):
        return result
    parsed_id, message_id = result
    if message_id is not None:
        return _stream_reply(user["id"], parsed_id, message_id)

    async def already_answered() -> AsyncIterator[str]:
        """السؤال أُجيب مسبقًا: حدث done واحد بالمحادثة المحفوظة."""
        yield json.dumps({"type": "done", "conversation": _load_conversation(user["id"], parsed_id)}, ensure_ascii=False) + "\n"

    return _ndjson(already_answered())