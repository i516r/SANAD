"""تنظيف أخطاء الترميز في ملفات المعرفة (knowledge/**/*.md).

بعض دراسات الحالة استُخرجت من ملفات PDF أو صفحات ويب بترميز خاطئ، فظهرت فيها
رموز مثل "â€”" بدل "—"، ونقاط PDF خاصة، وعلامات اقتباس ومسافات غير مرئية.
هذه الرموز تشوّش البحث الدلالي وتظهر مشوّهة في الردود.

شغّله من جذر المشروع:
    python scripts/clean_knowledge_text.py          # يعرض ما سيتغير فقط
    python scripts/clean_knowledge_text.py --write  # يطبّق التعديلات
بعد التطبيق يُعاد بناء فهرس البحث تلقائيًا عند تشغيل السيرفر التالي.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "artifacts" / "api-server" / "python" / "knowledge"

# نص UTF-8 قُرئ خطأً بترميز Windows-1252: حرف بادئ (Â-ô) يتبعه رموز من نطاق 1252.
_MOJIBAKE = re.compile(r"[Â-ô][\u0080-¿ŒœŠšŸŽžƒˆ˜–—‘-„†-•…‰‹›€™]{1,3}")

# استبدالات مباشرة لرموز معروفة المعنى.
_REPLACEMENTS = {
    "": "•",   # نقطة تعداد من خط Symbol في PDF
    "": "•",
    "": "•",
    "": "•",
    "―": "“",   # "―" تُستخدم كعلامة اقتباس افتتاحية في ملفات البنك الدولي
    "‖": "”",   # "‖" تُستخدم كعلامة اقتباس ختامية
    "‟": "’",   # "‟" بدل الفاصلة العليا (Borrower‟s)
    "‚": ",",   # "‚" فاصلة سفلية بدل الفاصلة العادية
    "´": "’",   # "´" بدل الفاصلة العليا (country´s)
    "‐": "-",   # شرطة Unicode
    "‑": "-",   # شرطة غير قابلة للكسر
    " ": " ",   # مسافة غير قابلة للكسر
    " ": " ",   # مسافة ضيقة غير قابلة للكسر
    "​": "",    # مسافة صفرية غير مرئية
}


def _fix_mojibake(match: re.Match[str]) -> str:
    """إعادة ترميز المقطع المشوّه إلى أصله؛ يُترك كما هو إن لم يكن ترميزًا خاطئًا فعلًا."""
    text = match.group()
    try:
        return text.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def clean(text: str) -> str:
    """تطبيق كل الإصلاحات على نص ملف واحد."""
    text = _MOJIBAKE.sub(_fix_mojibake, text)
    for bad, good in _REPLACEMENTS.items():
        text = text.replace(bad, good)
    return text


def main() -> None:
    """فحص كل الملفات، وعرض ملخص التغييرات، وكتابتها فقط مع --write."""
    write = "--write" in sys.argv
    changed_files = 0
    removed = Counter()
    for path in sorted(KNOWLEDGE_DIR.rglob("*.md")):
        original = path.read_text(encoding="utf-8")
        cleaned = clean(original)
        if cleaned == original:
            continue
        changed_files += 1
        removed.update(ch for ch in original if ord(ch) > 0x7F and ch not in cleaned)
        if write:
            path.write_text(cleaned, encoding="utf-8", newline="")
    print(f"{'Updated' if write else 'Would update'} {changed_files} files.")
    for ch, count in removed.most_common(20):
        print(f"  U+{ord(ch):04X} ({ch!r}): {count}")


if __name__ == "__main__":
    main()
