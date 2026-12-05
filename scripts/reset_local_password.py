"""إعادة تعيين كلمة مرور حساب في قاعدة البيانات المحلية.

شغّله من جذر المشروع بعد تحميل DATABASE_URL:
    python scripts/reset_local_password.py
يطلب البريد وكلمة المرور الجديدة دون عرضها، ويلغي جلسات الحساب القديمة.
"""

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "artifacts" / "api-server"))

from python.auth import hash_password  # noqa: E402
from python.db import connection  # noqa: E402


def main() -> None:
    """طلب البريد وكلمة المرور الجديدة، ثم حفظ تجزئتها وحذف جلسات الحساب."""
    email = input("Email: ").strip().lower()
    password = getpass.getpass("New password: ")
    # نفس شروط التسجيل: 12 حرفًا على الأقل مع حروف وأرقام، وتطابق التكرار.
    valid = len(password) >= 12 and any(c.isalpha() for c in password) and any(c.isdigit() for c in password)
    if not valid or password != getpass.getpass("Repeat password: "):
        sys.exit("Passwords must match, be at least 12 characters, and include letters and numbers.")

    password_hash, salt = hash_password(password)
    # التحديث وحذف الجلسات في معاملة واحدة؛ يُجبر الحساب على تسجيل الدخول من جديد.
    with connection() as conn:
        row = conn.execute(
            "UPDATE users SET password_hash = %s, password_salt = %s WHERE email = %s RETURNING id",
            (password_hash, salt, email),
        ).fetchone()
        if not row:
            sys.exit(f"No account found for {email}.")
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (row["id"],))
    print(f"Password updated for {email}.")


if __name__ == "__main__":
    main()
