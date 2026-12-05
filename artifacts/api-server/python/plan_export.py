"""تحويل الخطة العامة للمشروع (نص Markdown من المستشار) إلى ملف Word (.docx).

ملف docx أرشيف ZIP يضم ملفات XML، فنبنيه بمكتبات بايثون القياسية فقط دون أي
حزمة إضافية. المدعوم من Markdown هو ما يطلبه prompt الخطة: عناوين (#، ##، ###)،
فقرات، قوائم نقطية ومرقمة، جداول، ونص عريض (**). النص العربي يُكتب من اليمين لليسار.
"""

from __future__ import annotations

from io import BytesIO
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_FONT = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Arial"/>'

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)
_DOCUMENT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    "</Relationships>"
)


def _style(style_id: str, name: str, size: int, color: str, before: int, after: int, level: int | None = None) -> str:
    """نمط فقرة؛ أنماط العناوين تحمل مستوى المخطط كي تظهر في جزء التنقل وجدول المحتويات في Word."""
    outline = f'<w:outlineLvl w:val="{level}"/>' if level is not None else ""
    return (
        f'<w:style w:type="paragraph" w:styleId="{style_id}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/>'
        f'<w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="{after}"/>{outline}</w:pPr>'
        f'<w:rPr><w:b/><w:bCs/><w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>'
    )


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles xmlns:w="{_W}">'
    f'<w:docDefaults><w:rPrDefault><w:rPr>{_FONT}<w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    + _style("Title", "Title", 44, "1F3864", 0, 240)
    + _style("Heading1", "heading 1", 32, "1F3864", 360, 160, 0)
    + _style("Heading2", "heading 2", 26, "2E74B5", 240, 120, 1)
    + _style("Heading3", "heading 3", 23, "404040", 200, 80, 2)
    + "</w:styles>"
)

_ARABIC = re.compile("[؀-ۿ]")
_LATIN = re.compile("[A-Za-z]")
_BULLET = re.compile(r"^\s*[-*•]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
# محارف التحكم غير المسموحة في XML تجعل Word يرفض فتح الملف.
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def is_rtl(text: str) -> bool:
    """النص عربي في غالبه؟ يحدد اتجاه المستند كله."""
    return len(_ARABIC.findall(text)) > len(_LATIN.findall(text))


def _runs(text: str, rtl: bool, bold: bool = False) -> str:
    """تحويل نص سطر إلى runs مع دعم **العريض** وإزالة بقية رموز Markdown."""
    parts: list[str] = []
    for index, piece in enumerate(_BOLD.split(_INVALID_XML.sub("", text))):
        piece = piece.replace("`", "").replace("**", "")
        if not piece:
            continue
        # الأجزاء الفردية بعد split هي ما كان بين علامتي **.
        props = ("<w:b/><w:bCs/>" if bold or index % 2 else "") + ("<w:rtl/>" if rtl and _ARABIC.search(piece) else "")
        parts.append(f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(piece)}</w:t></w:r>')
    return "".join(parts)


def _paragraph(text: str, rtl: bool, style: str = "", indent: int = 0, bold: bool = False) -> str:
    props = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:bidi/>" if rtl else "")
    if indent:
        props += f'<w:ind w:start="{indent}" w:hanging="280"/>'
    return f"<w:p><w:pPr>{props}</w:pPr>{_runs(text, rtl, bold)}</w:p>"


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(rows: list[list[str]], rtl: bool) -> str:
    """جدول بحدود وصف عناوين مظلل؛ bidiVisual يجعل العمود الأول على اليمين في العربية."""
    columns = max(len(row) for row in rows)
    borders = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>'
        for side in ("top", "start", "bottom", "end", "insideH", "insideV")
    )
    out = [
        "<w:tbl><w:tblPr>" + ("<w:bidiVisual/>" if rtl else "")
        + f'<w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{borders}</w:tblBorders>'
        '<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:start w:w="100" w:type="dxa"/>'
        '<w:bottom w:w="60" w:type="dxa"/><w:end w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
    ]
    for number, row in enumerate(rows):
        header = number == 0
        out.append("<w:tr>" + ("<w:trPr><w:tblHeader/></w:trPr>" if header else ""))
        for cell in [*row, *[""] * (columns - len(row))]:
            shade = '<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="DEEAF6"/></w:tcPr>' if header else ""
            out.append(f"<w:tc>{shade}{_paragraph(cell, rtl, bold=header)}</w:tc>")
        out.append("</w:tr>")
    out.append("</w:tbl>")
    # Word يشترط فقرة بعد الجدول، وهي أيضًا الفاصل بينه وبين ما يليه.
    return "".join(out) + "<w:p/>"


def plan_title(markdown: str, fallback: str = "Project Plan") -> str:
    """عنوان الخطة: أول عنوان من المستوى الأول في النص."""
    for line in markdown.splitlines():
        match = _HEADING.match(line.strip())
        if match and len(match.group(1)) == 1:
            return match.group(2).replace("*", "").strip() or fallback
    return fallback


def markdown_to_docx(markdown: str) -> bytes:
    """بناء ملف Word كامل من نص Markdown وإعادته كبايتات جاهزة للتنزيل."""
    rtl = is_rtl(markdown)
    lines = markdown.replace("\r\n", "\n").split("\n")
    body: list[str] = []
    titled = False
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        stripped = line.strip()
        index += 1
        if not stripped or stripped.startswith("```") or re.fullmatch(r"[-*_]{3,}", stripped):
            continue
        heading = _HEADING.match(stripped)
        if heading:
            level = len(heading.group(1))
            text = heading.group(2).replace("**", "")
            if level == 1 and not titled:
                titled = True
                body.append(_paragraph(text, rtl, "Title"))
            else:
                # أول # هو عنوان المستند؛ ما بعده: ## قسم رئيسي، ### فرعي، وهكذا.
                body.append(_paragraph(text, rtl, f"Heading{min(max(level - 1, 1), 3)}"))
            continue
        if stripped.startswith("|") and index < len(lines) and _TABLE_RULE.match(lines[index]):
            rows = [_cells(stripped)]
            index += 1
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append(_cells(lines[index]))
                index += 1
            body.append(_table(rows, rtl))
            continue
        bullet, numbered = _BULLET.match(line), _NUMBERED.match(line)
        if bullet or numbered:
            # المسافة البادئة تحدد مستوى القائمة المتداخلة.
            depth = min((len(line) - len(line.lstrip())) // 2, 3)
            text = f"•\t{bullet.group(1)}" if bullet else f"{numbered.group(1)}.\t{numbered.group(2)}"
            body.append(_paragraph(text, rtl, indent=400 + 360 * depth))
            continue
        body.append(_paragraph(stripped, rtl))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W}"><w:body>{"".join(body)}'
        "<w:sectPr>" + ("<w:bidi/>" if rtl else "")
        + '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="708" w:footer="708" w:gutter="0"/>'
        "</w:sectPr></w:body></w:document>"
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES)
        archive.writestr("_rels/.rels", _RELS)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS)
        archive.writestr("word/styles.xml", _STYLES)
    return buffer.getvalue()
