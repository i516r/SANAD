"""مرفقات رسائل المستخدم: التحقق منها، قراءة محتواها، وتجهيزها للنموذج اللغوي.

- الصور وملفات PDF تُرسل إلى النموذج اللغوي كما هي (يقرأها بصريًا: جداول، مخططات، مسح ضوئي).
- Word وExcel وPowerPoint (الصيغ الحديثة) ملفات ZIP تحوي XML؛ يُستخرج نصها هنا
  بمكتبات Python القياسية ويُرسل كنص منظم (عناوين، جداول، شرائح).
- الملفات النصية (txt/csv/md/json) تُرسل كنص.
محتوى المرفقات بيانات من المستخدم وليست تعليمات؛ الـ prompt في rag.py يوضح ذلك للنموذج.
"""

from __future__ import annotations

import base64
import binascii
import posixpath
import re
import warnings
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any
from xml.etree import ElementTree

from PIL import Image, ImageOps

MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024
# حدّ جسم الطلب: المرفقات مرمّزة base64 (أكبر بالثلث) مع هامش لبقية JSON.
MAX_REQUEST_BYTES = 30 * 1024 * 1024
# حدّ النص المستخرج من الملف الواحد حتى لا يتجاوز الطلب سياق النموذج.
MAX_TEXT_CHARS = 80_000
# حدّ ما يُفك ضغطه من ملف Office واحد (حماية من ملفات ZIP المتضخمة).
_MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
_MAX_SHEET_ROWS = 3000

# الصور التي يقبلها النموذج اللغوي مباشرة؛ بقية الصيغ (BMP/TIFF/ICO...) تُحوَّل إلى PNG أو JPEG.
_NATIVE_IMAGES = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif", "WEBP": "image/webp"}
_MAX_IMAGE_BYTES = 3_700_000
_MAX_IMAGE_EDGE = 2576

_OFFICE_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
_TEXT_TYPES = {
    "txt": "text/plain", "md": "text/markdown", "csv": "text/csv",
    "tsv": "text/tab-separated-values", "json": "application/json",
}
_LEGACY_OFFICE = {"doc", "xls", "ppt"}
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_UNSUPPORTED = "this file type is not supported. Attach PDF, Word, Excel, PowerPoint, text, or image files."

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class AttachmentError(Exception):
    """رفض مرفق برمز ثابت تترجمه الواجهة إلى رسالة واضحة للمستخدم."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Attachment:
    """مرفق جاهز للحفظ: kind يحدد طريقة إرساله إلى النموذج اللغوي (image / pdf / text)."""

    name: str
    kind: str
    media_type: str
    data: bytes
    extracted_text: str | None = None


# ---------- التحقق من الطلب ----------

def _clean_name(value: Any) -> str:
    """اسم ملف للعرض فقط: بلا مسار ولا محارف تحكم ولا علامات تكسر وسم الملف، وبطول محدود."""
    name = re.sub(r'[\x00-\x1f\x7f<>"]', "", str(value or "")).replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name[:160] or "file"


def prepare_attachments(raw: Any) -> list[Attachment]:
    """تحويل قائمة {name, data(base64)} القادمة من الواجهة إلى مرفقات مقروءة أو رفضها."""
    if raw is None:
        return []
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise AttachmentError("ATTACHMENT_UNREADABLE", "Attachments are not in the expected format.")
    if len(raw) > MAX_FILES:
        raise AttachmentError("ATTACHMENT_TOO_MANY", f"Attach up to {MAX_FILES} files per message.")
    prepared: list[Attachment] = []
    total = 0
    for item in raw:
        name = _clean_name(item.get("name"))
        encoded = item.get("data")
        if not isinstance(encoded, str) or not encoded:
            raise AttachmentError("ATTACHMENT_UNREADABLE", f"{name}: the file is empty.")
        # رفض الحجم قبل فك الترميز: كل 4 محارف base64 تمثل 3 بايتات.
        if len(encoded) > MAX_FILE_BYTES * 4 // 3 + 8:
            raise AttachmentError("ATTACHMENT_TOO_LARGE", f"{name}: files can be up to 10 MB each.")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise AttachmentError("ATTACHMENT_UNREADABLE", f"{name}: the file could not be read.") from exc
        total += len(data)
        if not data:
            raise AttachmentError("ATTACHMENT_UNREADABLE", f"{name}: the file is empty.")
        if len(data) > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise AttachmentError("ATTACHMENT_TOO_LARGE", f"{name}: files can be up to 10 MB each and 20 MB in total.")
        prepared.append(_prepare_one(name, data))
    return prepared


def _prepare_one(name: str, data: bytes) -> Attachment:
    """تحديد نوع الملف من امتداده ومحتواه الفعلي معًا ثم قراءته."""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if data[:1024].lstrip().startswith(b"%PDF"):
        if b"/Encrypt" in data:
            raise AttachmentError("ATTACHMENT_PROTECTED", f"{name}: password-protected PDF files cannot be read.")
        return Attachment(name, "pdf", "application/pdf", data)
    if data.startswith(_OLE_MAGIC) or extension in _LEGACY_OFFICE:
        raise AttachmentError(
            "ATTACHMENT_LEGACY",
            f"{name}: old Office formats (.doc, .xls, .ppt) are not supported. Save the file as .docx, .xlsx, or .pptx.",
        )
    if data.startswith(b"PK"):
        return _prepare_office(name, data)
    if extension in _TEXT_TYPES:
        return Attachment(name, "text", _TEXT_TYPES[extension], data, _limit(_decode_text(data)))
    return _prepare_image(name, data)


def _limit(text: str) -> str:
    """قص النص الطويل جدًا مع ملاحظة صريحة كي يعرف النموذج أن الملف لم يُرسل كاملًا."""
    text = text.strip()
    if len(text) <= MAX_TEXT_CHARS:
        return text
    return text[:MAX_TEXT_CHARS] + "\n\n[The rest of this file was cut because it is too long.]"


def _decode_text(data: bytes) -> str:
    """UTF-8 أولًا (أو UTF-16 إن بدأ الملف بعلامته)، ثم ترميز Windows العربي للملفات القديمة."""
    first = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    for encoding in (first, "cp1256"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ---------- الصور ----------

def _prepare_image(name: str, data: bytes) -> Attachment:
    """قبول أي صورة يفتحها Pillow؛ تُحفظ كما هي إن كانت مدعومة وحجمها مناسبًا، وإلا تُحوَّل بأعلى دقة ممكنة."""
    try:
        with warnings.catch_warnings():
            # صورة بأبعاد خيالية (decompression bomb) تُرفض بدل أن تستهلك الذاكرة.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(BytesIO(data))
            image.load()
    except Exception as exc:
        raise AttachmentError("ATTACHMENT_UNSUPPORTED", f"{name}: {_UNSUPPORTED}") from exc
    with image:
        media_type = _NATIVE_IMAGES.get((image.format or "").upper())
        rotated = image.getexif().get(0x0112, 1) != 1
        if media_type and not rotated and len(data) <= _MAX_IMAGE_BYTES and max(image.size) <= 8000:
            return Attachment(name, "image", media_type, data)
        # تطبيق اتجاه الكاميرا (EXIF) كي لا تصل الصورة مقلوبة، ثم تصغير الحافة الأطول إن لزم.
        picture = ImageOps.exif_transpose(image)
        has_alpha = picture.mode in {"RGBA", "LA", "PA"} or "transparency" in picture.info
        edge = _MAX_IMAGE_EDGE
        while True:
            resized = picture.copy()
            resized.thumbnail((edge, edge), Image.LANCZOS)
            output = BytesIO()
            if has_alpha:
                resized.convert("RGBA").save(output, "PNG", optimize=True)
            else:
                resized.convert("RGB").save(output, "JPEG", quality=92)
            if output.tell() <= _MAX_IMAGE_BYTES or edge <= 800:
                return Attachment(name, "image", "image/png" if has_alpha else "image/jpeg", output.getvalue())
            edge = int(edge * 0.8)


# ---------- ملفات Office (ZIP + XML) ----------

class _Package:
    """قراءة أجزاء XML من ملف Office مع حدّ إجمالي لما يُفك ضغطه."""

    def __init__(self, data: bytes) -> None:
        self._zip = zipfile.ZipFile(BytesIO(data))
        self._sizes = {info.filename: info.file_size for info in self._zip.infolist()}
        self._budget = _MAX_UNZIPPED_BYTES

    def has(self, path: str) -> bool:
        return path in self._sizes

    def xml(self, path: str | None) -> ElementTree.Element | None:
        """جذر XML للجزء المطلوب، أو None إن لم يوجد."""
        if not path or path not in self._sizes:
            return None
        self._budget -= self._sizes[path]
        if self._budget < 0:
            raise ValueError("Office file is too large after decompression")
        content = self._zip.read(path)
        # ملفات Office لا تحتوي DOCTYPE؛ وجوده علامة على محاولة هجوم XML.
        # يُفحص الجزء كاملًا، وترميز UTF-16 مرفوض لأنه يخفي الوسم عن هذا الفحص.
        if content[:2] in (b"\xff\xfe", b"\xfe\xff") or b"<!DOCTYPE" in content or b"<!ENTITY" in content:
            raise ValueError("Unexpected DTD in Office XML")
        return ElementTree.fromstring(content)

    def relationships(self, part: str, by_type: bool = False) -> dict[str, str]:
        """خريطة rId (أو نوع العلاقة عند by_type) إلى مسار الجزء المرتبط، مثل الورقة أو الشريحة."""
        folder, filename = posixpath.split(part)
        root = self.xml(posixpath.join(folder, "_rels", filename + ".rels"))
        links: dict[str, str] = {}
        for rel in root.iter(f"{_REL}Relationship") if root is not None else ():
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target", "")
            key = rel.get("Type", "").rsplit("/", 1)[-1] if by_type else rel.get("Id", "")
            links[key] = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
        return links


def _prepare_office(name: str, data: bytes) -> Attachment:
    """استخراج نص Word/Excel/PowerPoint بحسب محتوى الحزمة الفعلي لا الامتداد."""
    try:
        package = _Package(data)
        if package.has("word/document.xml"):
            text, kind = _docx_text(package), "docx"
        elif package.has("xl/workbook.xml"):
            text, kind = _xlsx_text(package), "xlsx"
        elif package.has("ppt/presentation.xml"):
            text, kind = _pptx_text(package), "pptx"
        else:
            raise AttachmentError("ATTACHMENT_UNSUPPORTED", f"{name}: {_UNSUPPORTED}")
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError("ATTACHMENT_UNREADABLE", f"{name}: the file is damaged or could not be read.") from exc
    return Attachment(name, "text", _OFFICE_TYPES[kind], data, _limit(text) or "[This file contains no readable text.]")


def _cell(text: str) -> str:
    """نص خلية جدول Markdown في سطر واحد."""
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _table(rows: list[list[str]]) -> str:
    """جدول Markdown؛ الصف الأول عنوان، والصفوف تُكمَّل لعدد الأعمدة نفسه."""
    rows = [row for row in rows if any(value.strip() for value in row)]
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    lines = ["| " + " | ".join(_cell(value) for value in row + [""] * (width - len(row))) + " |" for row in rows]
    lines.insert(1, "|" + " --- |" * width)
    return "\n".join(lines)


def _docx_paragraph(paragraph: ElementTree.Element) -> str:
    """نص فقرة Word مع علامة عنوان Markdown إن كان نمطها Heading، وشرطة إن كانت بند قائمة."""
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{_W}t":
            parts.append(node.text or "")
        elif node.tag == f"{_W}tab":
            parts.append("\t")
        elif node.tag in {f"{_W}br", f"{_W}cr"}:
            parts.append("\n")
    text = "".join(parts).strip()
    style = paragraph.find(f"{_W}pPr/{_W}pStyle")
    heading = re.fullmatch(r"[Hh]eading\s?(\d)", style.get(f"{_W}val", "")) if style is not None else None
    if text and heading:
        return "#" * min(int(heading.group(1)), 6) + " " + text
    if text and paragraph.find(f"{_W}pPr/{_W}numPr") is not None:
        return "- " + text
    return text


def _docx_block(container: ElementTree.Element) -> list[str]:
    """فقرات وجداول عنصر (جسم المستند أو خلية جدول) بترتيبها الأصلي."""
    blocks: list[str] = []
    for child in container:
        if child.tag == f"{_W}p":
            blocks.append(_docx_paragraph(child))
        elif child.tag == f"{_W}tbl":
            blocks.append(_table([
                [" ".join(part for part in _docx_block(cell) if part) for cell in row.findall(f"{_W}tc")]
                for row in child.findall(f"{_W}tr")
            ]))
        elif child.tag in {f"{_W}sdt", f"{_W}sdtContent", f"{_W}ins", f"{_W}smartTag", f"{_W}customXml"}:
            blocks.extend(_docx_block(child))
    return blocks


def _docx_text(package: _Package) -> str:
    """نص مستند Word: العناوين والفقرات والقوائم والجداول، ثم الحواشي إن وُجدت."""
    document = package.xml("word/document.xml")
    body = document.find(f"{_W}body") if document is not None else None
    blocks = _docx_block(body) if body is not None else []
    for part, label in (("word/footnotes.xml", "Footnotes"), ("word/endnotes.xml", "Endnotes")):
        notes = package.xml(part)
        lines = [text for note in notes for text in _docx_block(note) if text] if notes is not None else []
        if lines:
            blocks.extend([f"## {label}", *lines])
    return "\n\n".join(block for block in blocks if block)


# أرقام صيغ Excel الجاهزة التي تعني تاريخًا أو وقتًا.
_DATE_FORMAT_IDS = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}


def _is_date_format(code: str) -> bool:
    """هل صيغة الأرقام المخصصة تاريخ/وقت؟ (بعد حذف النصوص المقتبسة والأقسام بين أقواس)."""
    stripped = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code)
    return bool(re.search(r"[dmyhs]", stripped, re.IGNORECASE)) and "General" not in stripped


def _number(value: str, is_date: bool, epoch: datetime) -> str:
    """قيمة رقمية من Excel: تاريخ مقروء إن كانت الخلية منسقة كتاريخ، وإلا رقم بلا ضجيج الفاصلة العائمة."""
    try:
        number = float(value)
    except ValueError:
        return value
    if is_date and 0 <= number < 2_958_466:
        moment = epoch + timedelta(days=number)
        if number < 1:
            return moment.strftime("%H:%M:%S")
        return moment.strftime("%Y-%m-%d") if number.is_integer() else moment.strftime("%Y-%m-%d %H:%M")
    if number.is_integer() and abs(number) < 1e15:
        return str(int(number))
    return format(number, ".12g")


def _column_index(reference: str) -> int:
    """رقم العمود (من صفر) من مرجع خلية مثل C7."""
    index = 0
    for char in reference:
        if not char.isalpha():
            break
        index = index * 26 + (ord(char.upper()) - 64)
    return max(index - 1, 0)


def _rich_text(node: ElementTree.Element | None) -> str:
    """نص سلسلة Excel (قد تكون مقسمة إلى أجزاء منسقة)، دون نص النطق الصوتي (rPh)."""
    if node is None:
        return ""
    direct = [t.text or "" for t in node.findall(f"{_S}t")]
    runs = [t.text or "" for run in node.findall(f"{_S}r") for t in run.findall(f"{_S}t")]
    return "".join(direct + runs)


def _xlsx_text(package: _Package) -> str:
    """كل أوراق Excel كجداول Markdown، بقيم الخلايا المحسوبة والتواريخ المقروءة."""
    workbook = package.xml("xl/workbook.xml")
    if workbook is None:
        return ""
    links = package.relationships("xl/workbook.xml")
    properties = workbook.find(f"{_S}workbookPr")
    uses_1904 = properties is not None and properties.get("date1904") in {"1", "true"}
    epoch = datetime(1904, 1, 1) if uses_1904 else datetime(1899, 12, 30)

    shared_root = package.xml("xl/sharedStrings.xml")
    shared = [_rich_text(item) for item in shared_root.findall(f"{_S}si")] if shared_root is not None else []

    # لكل نمط خلية: هل صيغته تاريخ؟
    date_styles: list[bool] = []
    styles = package.xml("xl/styles.xml")
    if styles is not None:
        custom = {
            int(fmt.get("numFmtId", "0")): fmt.get("formatCode", "")
            for fmt in styles.iter(f"{_S}numFmt") if fmt.get("numFmtId", "").isdigit()
        }
        cell_formats = styles.find(f"{_S}cellXfs")
        for xf in cell_formats if cell_formats is not None else ():
            raw_id = xf.get("numFmtId", "0")
            format_id = int(raw_id) if raw_id.isdigit() else 0
            date_styles.append(_is_date_format(custom[format_id]) if format_id in custom else format_id in _DATE_FORMAT_IDS)

    sections: list[str] = []
    sheets = workbook.find(f"{_S}sheets")
    for sheet in sheets if sheets is not None else ():
        root = package.xml(links.get(sheet.get(f"{_R}id", "")))
        if root is None:
            continue
        rows: list[list[str]] = []
        truncated = False
        for row in root.iter(f"{_S}row"):
            values: list[str] = []
            for cell in row.findall(f"{_S}c"):
                column = _column_index(cell.get("r", "")) if cell.get("r") else len(values)
                if column > 200 or column < len(values):
                    continue
                kind = cell.get("t", "n")
                raw = cell.findtext(f"{_S}v") or ""
                if kind == "s":
                    text = shared[int(raw)] if raw.isdigit() and int(raw) < len(shared) else ""
                elif kind == "inlineStr":
                    text = _rich_text(cell.find(f"{_S}is"))
                elif kind == "b":
                    text = "TRUE" if raw == "1" else "FALSE"
                elif kind in {"str", "e", "d"}:
                    text = raw
                else:
                    style = cell.get("s", "0")
                    style_index = int(style) if style.isdigit() else 0
                    text = _number(raw, style_index < len(date_styles) and date_styles[style_index], epoch) if raw else ""
                values.extend([""] * (column - len(values)))
                values.append(text)
            if any(value.strip() for value in values):
                if len(rows) >= _MAX_SHEET_ROWS:
                    truncated = True
                    break
                rows.append(values)
        # حذف الأعمدة الفارغة تمامًا على طرفي الجدول.
        width = max((len(row) for row in rows), default=0)
        used = [i for i in range(width) if any(i < len(row) and row[i].strip() for row in rows)]
        if used:
            rows = [[row[i] if i < len(row) else "" for i in range(used[0], used[-1] + 1)] for row in rows]
        title = f"## Sheet: {sheet.get('name', '')}"
        if sheet.get("state") in {"hidden", "veryHidden"}:
            title += " (hidden)"
        body = _table(rows) or "(empty sheet)"
        if truncated:
            body += f"\n\n[Only the first {_MAX_SHEET_ROWS} rows of this sheet are included.]"
        sections.append(f"{title}\n\n{body}")
    return "\n\n".join(sections)


def _slide_lines(root: ElementTree.Element) -> list[str]:
    """نصوص شريحة: كل فقرة سطر، وجداول الشريحة كجداول Markdown."""
    table_paragraphs: set[ElementTree.Element] = set()
    tables: list[str] = []
    for table in root.iter(f"{_A}tbl"):
        tables.append(_table([
            [" ".join("".join(t.text or "" for t in p.iter(f"{_A}t")) for p in cell.iter(f"{_A}p")).strip()
             for cell in row.findall(f"{_A}tc")]
            for row in table.findall(f"{_A}tr")
        ]))
        table_paragraphs.update(table.iter(f"{_A}p"))
    lines: list[str] = []
    for paragraph in root.iter(f"{_A}p"):
        if paragraph in table_paragraphs:
            continue
        text = "".join(
            "\n" if node.tag == f"{_A}br" else (node.text or "")
            for node in paragraph.iter() if node.tag in {f"{_A}t", f"{_A}br"}
        ).strip()
        if text:
            lines.append(text)
    return lines + [table for table in tables if table]


def _is_notes_text(shape: ElementTree.Element) -> bool:
    """هل الشكل في صفحة الملاحظات نص ملاحظات فعلي (لا رقم شريحة أو تاريخ أو تذييل)؟"""
    placeholder = shape.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
    return placeholder is None or placeholder.get("type") not in {"sldNum", "sldImg", "dt", "ftr", "hdr"}


def _pptx_text(package: _Package) -> str:
    """نص العرض شريحة شريحة بترتيب العرض، مع ملاحظات المتحدث."""
    presentation = package.xml("ppt/presentation.xml")
    if presentation is None:
        return ""
    links = package.relationships("ppt/presentation.xml")
    sections: list[str] = []
    slide_ids = presentation.find(f"{_P}sldIdLst")
    for number, slide in enumerate(slide_ids if slide_ids is not None else (), start=1):
        path = links.get(slide.get(f"{_R}id", ""))
        root = package.xml(path)
        if root is None or path is None:
            continue
        lines = _slide_lines(root)
        section = f"## Slide {number}\n\n" + ("\n".join(lines) if lines else "(no text on this slide)")
        if root.find(f".//{_P}pic") is not None:
            section += "\n\n[This slide also contains pictures that were not read.]"
        notes_root = package.xml(package.relationships(path, by_type=True).get("notesSlide"))
        if notes_root is not None:
            notes = [line for shape in notes_root.iter(f"{_P}sp") if _is_notes_text(shape) for line in _slide_lines(shape)]
            if notes:
                section += "\n\nSpeaker notes:\n" + "\n".join(notes)
        sections.append(section)
    return "\n\n".join(sections)


# ---------- التجهيز للنموذج اللغوي ----------

def content_blocks(attachments: list[dict[str, Any]], include_binary: bool = True) -> list[dict[str, Any]]:
    """كتل محتوى رسالة النموذج اللغوي لمرفقات محفوظة (صفوف message_attachments).

    include_binary=False يستبدل الصور وملفات PDF بملاحظة نصية (لرسائل أقدم في السجل،
    حتى لا يُعاد إرسال الملفات الثقيلة مع كل سؤال جديد).
    """
    blocks: list[dict[str, Any]] = []
    for item in attachments:
        name, kind = item["name"], item["kind"]
        if kind == "text":
            blocks.append({
                "type": "text",
                "text": f'<attached_file name="{name}">\n{item.get("extracted_text") or ""}\n</attached_file>',
            })
        elif not include_binary:
            blocks.append({"type": "text", "text": f'[The user attached "{name}" earlier; it is not included again.]'})
        else:
            source = {
                "type": "base64",
                "media_type": item["media_type"],
                "data": base64.b64encode(bytes(item["data"])).decode("ascii"),
            }
            blocks.append({"type": "text", "text": f'Attached file "{name}":'})
            blocks.append({"type": "document" if kind == "pdf" else "image", "source": source})
    return blocks


def ensure_schema(conn: Any) -> None:
    """إنشاء جدول المرفقات إن لم يوجد (المخطط نفسه في lib/db/src/schema/attachments.ts)."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS message_attachments (
               id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
               message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
               name text NOT NULL,
               kind text NOT NULL,
               media_type text NOT NULL,
               size integer NOT NULL,
               position integer NOT NULL DEFAULT 0,
               data bytea NOT NULL,
               extracted_text text,
               created_at timestamptz NOT NULL DEFAULT now()
           )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS message_attachments_message_idx ON message_attachments (message_id)"
    )
