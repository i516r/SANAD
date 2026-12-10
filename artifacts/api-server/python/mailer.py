"""بريد استعادة كلمة المرور: قالب HTML بهوية الموقع وإرساله عبر SMTP.

الإرسال بمكتبات بايثون القياسية فقط (smtplib). إعدادات SMTP تُقرأ من .env؛
وإن غابت (التطوير المحلي) تُحفظ الرسالة كملف HTML في مجلد .outbox بدل إرسالها
كي يمكن معاينة التصميم وتجربة المسار دون خادم بريد.
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
import base64
from html import escape
from pathlib import Path

logger = logging.getLogger(__name__)

OUTBOX_DIR = Path(__file__).resolve().parents[1] / ".outbox"
# رمز SANAD في رأس الرسالة: يُرفق داخل البريد (cid) ويُضمَّن كـ data URI في نسخة .outbox.
LOGO_PATH = Path(__file__).resolve().parent / "assets" / "sanad-mark.png"
LOGO_CID = "sanad-mark"

_COPY = {
    "en": {
        "subject": "Your SANAD verification code",
        "tag": "PROJECT INTELLIGENCE",
        "kicker": "PASSWORD RESET",
        "title": "Reset your password.",
        "intro": "Use the verification code below to choose a new password for your SANAD account.",
        "code_label": "VERIFICATION CODE",
        "validity": "This code is valid for {minutes} minutes and can be used once.",
        "ignore": "If you did not request a password reset, you can safely ignore this email. Your password will stay the same.",
        "foot": "Thoughtful guidance for the work that matters.",
    },
    "ar": {
        "subject": "رمز التحقق الخاص بحسابك في سند",
        "tag": "ذكاء إدارة المشاريع",
        "kicker": "استعادة كلمة المرور",
        "title": "أعد تعيين كلمة المرور.",
        "intro": "استخدم رمز التحقق التالي لاختيار كلمة مرور جديدة لحسابك في سند.",
        "code_label": "رمز التحقق",
        "validity": "الرمز صالح لمدة {minutes} دقيقة ويُستخدم مرة واحدة.",
        "ignore": "إن لم تطلب استعادة كلمة المرور فتجاهل هذه الرسالة، وستبقى كلمة مرورك كما هي.",
        "foot": "إرشاد مدروس للعمل الذي يهمك.",
    },
}


def reset_email(code: str, language: str, minutes: int) -> tuple[str, str, str]:
    """إرجاع (العنوان، نسخة HTML، النسخة النصية) بلغة واحدة فقط حسب لغة الواجهة.

    التخطيط بجداول وأنماط مضمنة لأن برامج البريد لا تدعم CSS الحديث؛ والألوان
    هي ألوان صفحة الدخول في الموقع (خلفية سوداء، لوحة داكنة، أزرق العلامة).
    """
    arabic = language == "ar"
    t = _COPY["ar" if arabic else "en"]
    direction = "rtl" if arabic else "ltr"
    align = "right" if arabic else "left"
    font = "'IBM Plex Sans Arabic','Segoe UI',Tahoma,Arial,sans-serif" if arabic else "'DM Sans','Segoe UI',Helvetica,Arial,sans-serif"
    # تباعد الأحرف يشوّه اتصال الحروف العربية، فيُستخدم للإنجليزية فقط.
    spaced = "" if arabic else "letter-spacing:2px;"
    validity = t["validity"].format(minutes=minutes)
    year = datetime.now(timezone.utc).year
    html = f"""<!DOCTYPE html>
<html lang="{'ar' if arabic else 'en'}" dir="{direction}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="dark">
<title>{escape(t['subject'])}</title>
</head>
<body style="margin:0;padding:0;background:#000000;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#000000" style="background:#000000;">
<tr><td align="center" style="padding:36px 16px;">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" border="0" dir="{direction}" style="width:100%;max-width:560px;font-family:{font};">
<tr><td align="{align}" style="padding:0 6px 22px;">
<span style="font-family:'Segoe UI',Helvetica,Arial,sans-serif;font-size:26px;font-weight:800;letter-spacing:3px;color:#ffffff;"><img src="{{LOGO}}" width="30" height="30" alt="" style="vertical-align:-6px;border:0;">&nbsp;SANAD</span>
<div style="padding-top:5px;font-size:10px;font-weight:700;{spaced}color:#858990;">{escape(t['tag'])}</div>
</td></tr>
<tr><td bgcolor="#151416" style="background:#151416;border:1px solid #303234;border-top:3px solid #3d7fe0;border-radius:14px;padding:38px 34px 34px;text-align:{align};">
<div style="font-size:11px;font-weight:700;{spaced}color:#589bf1;">{escape(t['kicker'])}</div>
<h1 style="margin:14px 0 12px;font-size:28px;line-height:1.3;font-weight:700;color:#f4f4f6;">{escape(t['title'])}</h1>
<p style="margin:0 0 26px;font-size:14px;line-height:1.8;color:#b9bcc1;">{escape(t['intro'])}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td align="center" bgcolor="#1c2430" style="background:#1c2430;border:1px solid #3e669a;border-radius:11px;padding:20px 12px 22px;">
<div style="font-size:10px;font-weight:700;{spaced}color:#a0c9ff;">{escape(t['code_label'])}</div>
<div dir="ltr" style="padding-top:10px;font-family:Consolas,'Courier New',monospace;font-size:36px;font-weight:700;letter-spacing:10px;color:#ffffff;">{escape(code)}</div>
</td></tr>
</table>
<p style="margin:22px 0 0;font-size:13px;line-height:1.8;color:#b9bcc1;">{escape(validity)}</p>
<p style="margin:18px 0 0;padding-top:18px;border-top:1px solid #303234;font-size:12px;line-height:1.8;color:#858990;">{escape(t['ignore'])}</p>
</td></tr>
<tr><td align="center" style="padding:22px 6px 0;font-size:11px;line-height:1.7;color:#6f7379;">&copy; {year} SANAD &nbsp;&middot;&nbsp; {escape(t['foot'])}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""
    text = f"{t['title']}\n\n{t['intro']}\n\n{t['code_label']}: {code}\n\n{validity}\n\n{t['ignore']}\n\nSANAD"
    return t["subject"], html, text


def send_reset_code(email: str, code: str, language: str, minutes: int) -> None:
    """إرسال رمز التحقق إلى بريد المستخدم؛ الفشل يُسجَّل ولا يصل للعميل كي لا يُكشف وجود الحساب."""
    subject, html, text = reset_email(code, language, minutes)
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        # تطوير محلي دون SMTP: تُحفظ الرسالة في .outbox (مستثنى من Git) للمعاينة.
        try:
            OUTBOX_DIR.mkdir(exist_ok=True)
            path = OUTBOX_DIR / f"reset-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.html"
            logo = "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode()
            path.write_text(html.replace("{LOGO}", logo), encoding="utf-8")
            logger.warning("SMTP_HOST is not set; the reset email was saved to %s instead of being sent.", path)
        except OSError:
            logger.exception("Could not save the reset email to the outbox.")
        return
    try:
        port = int(os.environ.get("SMTP_PORT", "").strip() or 587)
        username = os.environ.get("SMTP_USER", "").strip()
        password = os.environ.get("SMTP_PASSWORD", "")
        sender = os.environ.get("SMTP_FROM", "").strip() or username
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr(("SANAD", sender))
        message["To"] = email
        message.set_content(text)
        # رابط عام للشعار (MAIL_LOGO_URL) يظهر في Gmail أفضل من الصورة المضمّنة؛ وبدونه تُضمَّن الصورة.
        logo_url = os.environ.get("MAIL_LOGO_URL", "").strip()
        if logo_url.startswith("https://"):
            message.add_alternative(html.replace("{LOGO}", escape(logo_url, quote=True)), subtype="html")
        else:
            message.add_alternative(html.replace("{LOGO}", f"cid:{LOGO_CID}"), subtype="html")
            message.get_payload()[1].add_related(LOGO_PATH.read_bytes(), "image", "png", cid=f"<{LOGO_CID}>")
        context = ssl.create_default_context()
        # المنفذ 465 يبدأ بـ TLS مباشرة؛ غيره (587 غالبًا) يرقّي الاتصال بـ STARTTLS.
        if port == 465:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=20)
        with server:
            if port != 465:
                server.starttls(context=context)
            if username:
                server.login(username, password)
            server.send_message(message)
    except Exception:
        logger.exception("The password reset email could not be sent.")
