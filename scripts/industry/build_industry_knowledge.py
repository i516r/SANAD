"""توليد قاعدة المعرفة القطاعية: أدلة القطاعات ودراسات حالة لمشاريع ناجحة وفاشلة.

يقرأ ملفات البيانات النصية في هذا المجلد (guides*.txt و cases*.txt) ويكتب ملفات
Markdown بالصيغة التي يفهرسها rag.py:
- دليل كل قطاع في جذر knowledge/ باسم sector-<slug>.md (يدخل فهرس الأدلة).
- كل دراسة حالة في knowledge/industry/<sector-slug>/<case-slug>.md.

التشغيل: python scripts/industry/build_industry_knowledge.py
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
KNOWLEDGE = HERE.parents[1] / "artifacts" / "api-server" / "python" / "knowledge"
NOTE = "Note: dates and figures are approximate and come from public reporting; verify them before quoting."


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def records(pattern: str) -> list[tuple[list[str], dict[str, str]]]:
    """كل سجل يبدأ بسطر === فيه حقول مفصولة بـ | ثم أسطر بصيغة مفتاح: قيمة."""
    found = []
    for path in sorted(HERE.glob(pattern)):
        for block in path.read_text(encoding="utf-8").split("\n=== ")[0:]:
            block = block.removeprefix("=== ").strip()
            if not block:
                continue
            head, *lines = block.splitlines()
            fields: dict[str, str] = {}
            for line in lines:
                key, sep, value = line.partition(": ")
                if sep and key.isupper() and len(key) <= 2:
                    fields[key] = value.strip()
                elif line.strip():
                    raise SystemExit(f"{path.name}: bad line in '{head}': {line[:60]}")
            found.append(([part.strip() for part in head.split("|")], fields))
    return found


def bullets(text: str) -> str:
    return "\n".join(f"- {item.strip()}" for item in text.split(";") if item.strip())


def build() -> None:
    sectors: dict[str, str] = {}
    for old in KNOWLEDGE.glob("sector-*.md"):
        old.unlink()
    for head, f in records("guides*.txt"):
        name = head[0]
        sectors[name] = slug(name)
        body = (
            f"# {name} Projects: Sector Guide\n"
            f"Category: Sector Guide - {name}\n"
            f"Arabic keywords: {f['AR']}\n\n"
            f"## How projects work in this sector\n{f['O']}\n\n"
            f"## Key terms a project manager must know\n{bullets(f['T'])}\n\n"
            f"## Typical KPIs and success measures\n{bullets(f['K'])}\n\n"
            f"## Typical risks\n{bullets(f['R'])}\n\n"
            f"## Proven practices and standards\n{bullets(f['P'])}\n\n"
            f"## Common failure patterns\n{bullets(f['F'])}\n\n"
            f"## Questions to ask at project start\n{bullets(f['Q'])}\n"
        )
        (KNOWLEDGE / f"sector-{sectors[name]}.md").write_text(body, encoding="utf-8", newline="\n")

    target = KNOWLEDGE / "industry"
    if target.exists():
        shutil.rmtree(target)
    count = 0
    for head, f in records("cases*.txt"):
        title, sector, outcome, country, period = head
        if sector not in sectors:
            raise SystemExit(f"Unknown sector '{sector}' in case '{title}'")
        why = {"Failure": "Why it failed", "Success": "Why it succeeded"}.get(outcome, "Key factors")
        body = (
            f"# {title} ({sector} case study)\n"
            f"Category: Case Study - {sector}\n"
            f"Outcome: {outcome}\n"
            f"Country: {country}\n"
            f"Period: {period}\n"
            f"Arabic keywords: {f['AR']}\n\n"
            f"## Summary\n{f['S']}\n\n"
            f"## What happened\n{f['H']}\n\n"
            f"## {why}\n{bullets(f['C'])}\n\n"
            f"## Lessons for project managers\n{bullets(f['L'])}\n\n"
            f"{NOTE}\n"
        )
        folder = target / sectors[sector]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{slug(title)}.md"
        if path.exists():
            raise SystemExit(f"Duplicate case: {title}")
        path.write_text(body, encoding="utf-8", newline="\n")
        count += 1
    print(f"sector guides: {len(sectors)}, cases: {count}")


if __name__ == "__main__":
    build()
