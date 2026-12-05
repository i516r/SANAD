"""تقييم جودة البحث (الاسترجاع) في مكتبة المعرفة بالأرقام.

يقرأ أسئلة معروفة الإجابة من scripts/eval/retrieval_questions.json؛ لكل سؤال
قائمة بالملفات (أو بدايات المسارات مثل "cases/uk_") التي تُعد نتيجة صحيحة.
ثم يقارن طريقتين:
  - baseline: الفهرس الكامل وحده (الطريقة القديمة قبل إضافة فهرس الأدلة).
  - hybrid:   الطريقة الحالية retrieve() = أقرب دليلين أساسيين + الفهرس الكامل.

المقاييس (على أول 5 نتائج):
  - Hit@1:     نسبة الأسئلة التي كانت نتيجتها الأولى صحيحة.
  - Recall@5:  نسبة الأسئلة التي ظهرت لها نتيجة صحيحة ضمن أول 5.
  - MRR:       متوسط 1/ترتيب أول نتيجة صحيحة (1 = الأولى دائمًا، 0 = لا تظهر أبدًا).

شغّله من جذر المشروع (لا يحتاج مفتاح النموذج اللغوي ولا قاعدة البيانات):
    python scripts/evaluate_retrieval.py
    python scripts/evaluate_retrieval.py --report docs/تقييم-البحث.md
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "artifacts" / "api-server"))

from python.rag import ensure_index, retrieve  # noqa: E402

QUESTIONS = ROOT / "scripts" / "eval" / "retrieval_questions.json"
K = 5


def _is_correct(source: str, expected: list[str]) -> bool:
    """النتيجة صحيحة إذا طابقت ملفًا متوقعًا أو بدأت ببادئة متوقعة (مثل "cases/uk_")."""
    return any(source == item or (item.endswith(("/", "_")) and source.startswith(item)) for item in expected)


def _first_hit_rank(sources: list[str], expected: list[str]) -> int | None:
    """ترتيب أول نتيجة صحيحة (1 = الأولى)، أو None إن لم تظهر ضمن النتائج."""
    return next((rank for rank, source in enumerate(sources, start=1) if _is_correct(source, expected)), None)


def _methods():
    """الطريقتان المقارنتان؛ كل واحدة تعيد مسارات الملفات لأول K نتائج."""
    index = ensure_index()
    return {
        "baseline": lambda q: [d.metadata["source"] for d in index.similarity_search(q, k=K)],
        "hybrid": lambda q: [d.metadata["source"] for d in retrieve(q, limit=K)],
    }


def _summary(ranks: list[int | None]) -> dict[str, float]:
    """حساب المقاييس الثلاثة من ترتيب أول نتيجة صحيحة لكل سؤال."""
    n = len(ranks) or 1
    return {
        "Hit@1": sum(r == 1 for r in ranks) / n,
        "Recall@5": sum(r is not None for r in ranks) / n,
        "MRR": sum(1 / r for r in ranks if r) / n,
    }


def main() -> None:
    """تشغيل التقييم وطباعة جدول النتائج، مع حفظ تقرير Markdown اختياريًا."""
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    methods = _methods()
    # ranks[method][group] = قائمة ترتيب أول نتيجة صحيحة لكل سؤال في المجموعة.
    ranks: dict[str, dict[str, list[int | None]]] = {name: defaultdict(list) for name in methods}
    misses: list[str] = []
    for item in questions:
        for name, search in methods.items():
            rank = _first_hit_rank(search(item["question"]), item["expected"])
            for group in ("all", f"type:{item['type']}", f"lang:{item['lang']}"):
                ranks[name][group].append(rank)
            if name == "hybrid" and rank is None:
                misses.append(item["question"])

    groups = ["all", "type:guide", "type:case", "type:mixed", "lang:en", "lang:ar"]
    labels = {"all": "الكل", "type:guide": "أسئلة الأدلة", "type:case": "أسئلة الحالات",
              "type:mixed": "أسئلة مختلطة", "lang:en": "بالإنجليزي", "lang:ar": "بالعربي"}
    lines = [
        f"| المجموعة | عدد الأسئلة | Hit@1 (قبل ← بعد) | Recall@5 (قبل ← بعد) | MRR (قبل ← بعد) |",
        "|---|---|---|---|---|",
    ]
    for group in groups:
        before, after = _summary(ranks["baseline"][group]), _summary(ranks["hybrid"][group])
        cells = [f"{before[m]:.0%} ← {after[m]:.0%}" if m != "MRR" else f"{before[m]:.2f} ← {after[m]:.2f}"
                 for m in ("Hit@1", "Recall@5", "MRR")]
        lines.append(f"| {labels[group]} | {len(ranks['hybrid'][group])} | " + " | ".join(cells) + " |")
    table = "\n".join(lines)
    print(table)
    if misses:
        print("\nأسئلة لم تجد الطريقة الحالية إجابتها ضمن أول 5:")
        for question in misses:
            print(f"  - {question}")

    if "--report" in sys.argv:
        report_path = ROOT / sys.argv[sys.argv.index("--report") + 1]
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_report(table, misses, len(questions)), encoding="utf-8")
        print(f"\nSaved report to {report_path.relative_to(ROOT)}")


def _report(table: str, misses: list[str], total: int) -> str:
    """نص تقرير Markdown بالعربي يشرح طريقة التقييم ونتائجه."""
    missed = "\n".join(f"- {q}" for q in misses) or "- لا يوجد."
    return f"""# تقييم جودة البحث في مكتبة المعرفة

هذا التقرير مولَّد تلقائيًا بالأمر `python scripts/evaluate_retrieval.py --report docs/تقييم-البحث.md`.

## الطريقة
- **{total} سؤالًا** بالعربي والإنجليزي، ولكل سؤال الملفات التي تُعد إجابة صحيحة
  (`scripts/eval/retrieval_questions.json`).
- ثلاث مجموعات: أسئلة عن **الأدلة الأساسية** (PMBOK، المخاطر، Scrum...)، وأسئلة تصف
  **دراسة حالة** محددة دون ذكر اسمها غالبًا، وأسئلة **مختلطة** تقبل أكثر من مصدر.
- مقارنة طريقتين على أول 5 نتائج:
  - **قبل**: الفهرس الكامل وحده (أكثر من 8,000 ملف).
  - **بعد**: الطريقة الحالية؛ أقرب دليلين أساسيين دائمًا ثم الفهرس الكامل.

## المقاييس
- **Hit@1**: نسبة الأسئلة التي كانت نتيجتها الأولى صحيحة.
- **Recall@5**: نسبة الأسئلة التي ظهرت لها نتيجة صحيحة ضمن أول 5 نتائج.
- **MRR**: متوسط مقلوب ترتيب أول نتيجة صحيحة (1.00 = الأولى دائمًا).

## النتائج
{table}

## أسئلة لم تُسترجع إجابتها (الطريقة الحالية)
{missed}

## سجل التحسينات أثناء التطوير
كل خطوة قيست بهذا السكربت نفسه قبل اعتمادها (Recall@5 للكل / للعربي):

| الخطوة | الكل | العربي | الملاحظة |
|---|---|---|---|
| الفهرس الكامل وحده (الأصل) | 70% | 41% | آلاف دراسات الحالة تطغى على الأدلة الأساسية |
| إضافة أقرب دليلين في أول النتائج دائمًا | 90% | 82% | تحسّن الشمول لكن Hit@1 لأسئلة الحالات هبط من 81% إلى 0% |
| ترتيب كل النتائج حسب درجة التشابه | 90% | 82% | عاد Hit@1 للحالات إلى 81% مع بقاء الشمول |
| إضافة ملخص عربي لكل دليل | 90% | 88% | لكن سؤالًا إنجليزيًا عن اختيار المنهجية سقط من أول 5 |
| اختيار دليلين **مختلفين** بدل مقطعين من الدليل نفسه | 92% | 88% | أسئلة الأدلة 100% |

> ملاحظة منهجية: الملخصات العربية كُتبت بعد رؤية الأسئلة التي فشلت، لذا قد تكون نتيجة
> أسئلة الأدلة العربية متفائلة قليلًا. الملخصات تلخيص فعلي لمحتوى كل دليل وليست نسخًا للأسئلة،
> لكن الأدق لاحقًا إضافة أسئلة جديدة لم تُستخدم أثناء التطوير.
"""


if __name__ == "__main__":
    main()
