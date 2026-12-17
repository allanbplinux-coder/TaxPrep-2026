"""TextoDocx structured document exporters (.docx OpenXML and .pdf via PyMuPDF).

100% offline/local — zero network calls and zero external .docx dependencies.
"""
from __future__ import annotations

import base64
import io
import re
import textwrap
import zipfile
from html import unescape
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import pymupdf
from PIL import Image


_TAG_RE = re.compile(r"<(/?)(b|strong|i|em|u|a|br)\b([^>]*)>", re.IGNORECASE)
_HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", re.IGNORECASE | re.DOTALL)
_EMPTY_BLK_RE = re.compile(r"<(div|p)\b[^>]*>\s*(?:<br\s*/?>)?\s*</\1>", re.IGNORECASE)
_BETWEEN_BLK_RE = re.compile(r"</(?:div|p)>[ \t]*<(?:div|p)\b[^>]*>", re.IGNORECASE)
_OPEN_BLK_RE = re.compile(r"<(?:div|p)\b[^>]*>", re.IGNORECASE)
_CLOSE_BLK_RE = re.compile(r"</(?:div|p)>", re.IGNORECASE)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_NON_INLINE_TAG_RE = re.compile(r"<(?!/?(?:b|strong|i|em|u|a)\b)[^>]+>", re.IGNORECASE)


def _normalize_inline_html(html_text: str) -> str:
    """Convert WebView2/Chromium contenteditable block wrappers (<div>, <p>, <br>) into clean newlines."""
    s = (html_text or "").replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("&nbsp;", " ").replace("\u00a0", " ")
    # 1. Preserve empty line wrappers (e.g. <div><br></div>) as distinct newline sentinels
    s = _EMPTY_BLK_RE.sub("\x00EMPTYBLK\x00", s)
    # 2. Adjacent blocks on the same horizontal run become a single line break
    s = _BETWEEN_BLK_RE.sub("\n", s)
    # 3. Remaining opening block tags start a new line unless at the very start
    s = _OPEN_BLK_RE.sub(lambda m: "" if m.start() == 0 else "\n", s)
    # 4. Drop closing block tags
    s = _CLOSE_BLK_RE.sub("", s)
    # 5. Convert empty-block sentinels into actual blank-line newlines
    s = s.replace("\x00EMPTYBLK\x00", "\n")
    # 6. Convert explicit <br> into newlines
    s = _BR_RE.sub("\n", s)
    # 7. Strip any other stray HTML tags (<span>, <font>, etc.) while keeping b/strong/i/em/u/a
    s = _NON_INLINE_TAG_RE.sub("", s)
    return s


def _strip_html(html_text: str) -> str:
    txt = _normalize_inline_html(html_text)
    txt = re.sub(r"<[^>]+>", "", txt)
    return unescape(txt)


def _parse_inline_runs(html_text: str) -> list[dict[str, Any]]:
    """Parse sanitized inline HTML (b, i, u, a + newlines) into styled run dicts."""
    raw = _normalize_inline_html(html_text)
    runs: list[dict[str, Any]] = []
    bold = False
    italic = False
    underline = False
    href: str | None = None
    pos = 0

    for m in _TAG_RE.finditer(raw):
        if m.start() > pos:
            chunk = unescape(raw[pos:m.start()])
            if chunk:
                runs.append({
                    "text": chunk,
                    "bold": bold,
                    "italic": italic,
                    "underline": underline,
                    "href": href,
                })
        closing = bool(m.group(1))
        tag = m.group(2).lower()
        attrs = m.group(3) or ""
        if tag == "br" and not closing:
            runs.append({"text": "\n", "bold": bold, "italic": italic, "underline": underline, "href": href})
        elif tag in ("b", "strong"):
            bold = not closing
        elif tag in ("i", "em"):
            italic = not closing
        elif tag == "u":
            underline = not closing
        elif tag == "a":
            if closing:
                href = None
            else:
                hm = _HREF_RE.search(attrs)
                href = hm.group(1) if hm else None
        pos = m.end()

    if pos < len(raw):
        tail = unescape(raw[pos:])
        if tail:
            runs.append({"text": tail, "bold": bold, "italic": italic, "underline": underline, "href": href})

    return runs or [{"text": "", "bold": False, "italic": False, "underline": False, "href": None}]


def _decode_image_data_url(src: str) -> tuple[bytes, str, int, int] | None:
    """Decode base64 image data URL into (bytes, ext, width_px, height_px)."""
    m = _DATA_URL_RE.match((src or "").strip())
    if not m:
        return None
    ext = m.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"
    try:
        raw = base64.b64decode(m.group(2), validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
            if ext == "webp":
                buf = io.BytesIO()
                im.convert("RGB").save(buf, format="PNG")
                raw = buf.getvalue()
                ext = "png"
        return raw, ext, max(1, int(w)), max(1, int(h))
    except Exception:
        return None


def _w_run_xml(
    run: dict[str, Any],
    size_half_pt: int = 22,
    color_hex: str | None = None,
    force_italic: bool = False,
    force_bold: bool = False,
    font_name: str = "Arial",
    lang: str = "es-ES",
) -> str:
    safe_font = xml_escape(font_name or "Arial")
    rpr_parts = [
        f'<w:rFonts w:ascii="{safe_font}" w:hAnsi="{safe_font}" w:cs="{safe_font}"/>',
        f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>',
        f'<w:lang w:val="{xml_escape(lang)}"/>',
    ]
    if force_bold or run.get("bold"):
        rpr_parts.append("<w:b/>")
    if force_italic or run.get("italic"):
        rpr_parts.append("<w:i/>")
    if run.get("underline") or run.get("href"):
        rpr_parts.append('<w:u w:val="single"/>')
    if run.get("href"):
        rpr_parts.append('<w:color w:val="1D4ED8"/>')
    elif color_hex:
        rpr_parts.append(f'<w:color w:val="{color_hex}"/>')

    text = run.get("text", "")
    parts = text.split("\n")
    inner = []
    for idx, part in enumerate(parts):
        if idx > 0:
            inner.append("<w:br/>")
        inner.append(f'<w:t xml:space="preserve">{xml_escape(part)}</w:t>')
    return f"<w:r><w:rPr>{''.join(rpr_parts)}</w:rPr>{''.join(inner)}</w:r>"


def _jc_val(align: str) -> str:
    return {"left": "left", "center": "center", "right": "right", "justify": "both"}.get(align, "left")


def _spacing_line_val(spacing: str) -> int:
    return {"compact": 240, "normal": 276, "relaxed": 360}.get(spacing, 276)


def generate_textodocx_docx(doc_model: dict[str, Any], out_path: Path) -> Path:
    """Generate a valid OpenXML .docx file from a TextoDocx structured document dict."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    title = str(doc_model.get("title") or "").strip()
    lang = "es-ES" if str(doc_model.get("lang") or "es").lower().startswith("es") else "en-US"
    spacing_key = str(doc_model.get("spacing") or "normal")
    font_family = str(doc_model.get("fontFamily") or "Arial").strip() or "Arial"
    base_pt = max(9, min(28, int(doc_model.get("fontSize") or 11)))
    body_half_pt = base_pt * 2
    h1_half_pt = max(28, (base_pt + 6) * 2)
    h2_half_pt = max(24, (base_pt + 3) * 2)
    line_twips = _spacing_line_val(spacing_key)
    blocks = doc_model.get("blocks") or []

    media_files: list[tuple[str, bytes, str]] = []  # (rid, bytes, ext)
    body_xml: list[str] = []

    # Document Title Header (only if non-empty and not default untitled)
    if title:
        safe_font = xml_escape(font_family)
        body_xml.append(
            f'<w:p><w:pPr><w:spacing w:before="0" w:after="160" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="{safe_font}" w:hAnsi="{safe_font}" w:cs="{safe_font}"/><w:b/><w:sz w:val="40"/><w:szCs w:val="40"/><w:color w:val="0F172A"/><w:lang w:val="{lang}"/></w:rPr>'
            f'<w:t xml:space="preserve">{xml_escape(title)}</w:t></w:r></w:p>'
        )

    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("type") or "paragraph")
        align = _jc_val(str(blk.get("align") or "left"))
        content = str(blk.get("content") or "")

        if btype in ("h1", "h2", "subtitle"):
            sz = h1_half_pt if btype == "h1" else h2_half_pt
            col = "1E3A8A" if btype == "h1" else ("1D4ED8" if btype == "h2" else "334155")
            runs = _parse_inline_runs(content)
            runs_xml = "".join(_w_run_xml(r, size_half_pt=sz, color_hex=col, force_bold=(btype in ("h1", "h2")), font_name=font_family, lang=lang) for r in runs)
            body_xml.append(
                f'<w:p><w:pPr><w:jc w:val="{align}"/><w:spacing w:before="180" w:after="90" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{runs_xml}</w:p>'
            )
        elif btype == "quote":
            runs = _parse_inline_runs(content)
            runs_xml = "".join(_w_run_xml(r, size_half_pt=body_half_pt, color_hex="475569", force_italic=True, font_name=font_family, lang=lang) for r in runs)
            body_xml.append(
                '<w:p><w:pPr>'
                f'<w:jc w:val="{align}"/>'
                '<w:ind w:left="420"/>'
                '<w:pBdr><w:left w:val="single" w:sz="18" w:space="10" w:color="2563EB"/></w:pBdr>'
                f'<w:spacing w:before="100" w:after="120" w:line="{line_twips}" w:lineRule="auto"/>'
                f'</w:pPr>{runs_xml}</w:p>'
            )
        elif btype in ("ul", "ol"):
            raw_items = blk.get("items")
            if isinstance(raw_items, list):
                items = [str(x) for x in raw_items if str(x).strip()]
            else:
                items = [ln.strip() for ln in _strip_html(content).splitlines() if ln.strip()]
            for idx, item_txt in enumerate(items, start=1):
                prefix = f"{idx}. " if btype == "ol" else "•  "
                runs = _parse_inline_runs(item_txt)
                safe_font = xml_escape(font_family)
                prefix_xml = f'<w:r><w:rPr><w:rFonts w:ascii="{safe_font}" w:hAnsi="{safe_font}" w:cs="{safe_font}"/><w:b/><w:sz w:val="{body_half_pt}"/><w:szCs w:val="{body_half_pt}"/><w:lang w:val="{lang}"/></w:rPr><w:t xml:space="preserve">{xml_escape(prefix)}</w:t></w:r>'
                runs_xml = "".join(_w_run_xml(r, size_half_pt=body_half_pt, font_name=font_family, lang=lang) for r in runs)
                body_xml.append(
                    f'<w:p><w:pPr><w:jc w:val="{align}"/><w:ind w:left="360"/><w:spacing w:before="40" w:after="60" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{prefix_xml}{runs_xml}</w:p>'
                )
        elif btype == "table":
            rows = blk.get("rows") or []
            if isinstance(rows, list) and rows:
                t_rows_xml: list[str] = []
                for r_idx, row in enumerate(rows):
                    if not isinstance(row, list):
                        continue
                    cells_xml: list[str] = []
                    for cell in row:
                        cell_txt = _strip_html(str(cell or ""))
                        shd = '<w:shd w:val="clear" w:color="auto" w:fill="EFF6FF"/>' if r_idx == 0 else ""
                        b_tag = "<w:b/>" if r_idx == 0 else ""
                        safe_font = xml_escape(font_family)
                        cells_xml.append(
                            f'<w:tc><w:tcPr>{shd}<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar></w:tcPr>'
                            f'<w:p><w:r><w:rPr><w:rFonts w:ascii="{safe_font}" w:hAnsi="{safe_font}" w:cs="{safe_font}"/>{b_tag}<w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="{lang}"/></w:rPr><w:t xml:space="preserve">{xml_escape(cell_txt)}</w:t></w:r></w:p></w:tc>'
                        )
                    t_rows_xml.append(f"<w:tr>{''.join(cells_xml)}</w:tr>")
                body_xml.append(
                    '<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
                    '<w:tblBorders>'
                    '<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:left w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:right w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                    '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                    '</w:tblBorders></w:tblPr>'
                    f'{"".join(t_rows_xml)}</w:tbl>'
                )
        elif btype == "image":
            decoded = _decode_image_data_url(str(blk.get("src") or ""))
            if decoded:
                img_bytes, ext, w_px, h_px = decoded
                rid = f"rId{len(media_files) + 10}"
                media_files.append((rid, img_bytes, ext))
                width_pct = max(20, min(100, int(blk.get("widthPct") or 65)))
                printable_emu = 5943600  # 6.5 inches (Letter 8.5" - 2x1" margins)
                target_cx = int(printable_emu * (width_pct / 100.0))
                cx = min(printable_emu, target_cx)
                cy = int(cx * (h_px / max(1, w_px)))
                alt = xml_escape(str(blk.get("alt") or "Image"))
                doc_pr_id = len(media_files) + 1
                body_xml.append(
                    f'<w:p><w:pPr><w:jc w:val="{align}"/><w:spacing w:before="120" w:after="120"/></w:pPr>'
                    f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
                    f'<wp:extent cx="{cx}" cy="{cy}"/>'
                    f'<wp:docPr id="{doc_pr_id}" name="{alt}"/>'
                    '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                    '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                    f'<pic:nvPicPr><pic:cNvPr id="{doc_pr_id}" name="{alt}"/><pic:cNvPicPr/></pic:nvPicPr>'
                    f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                    f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                    '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
                )
        else:
            runs = _parse_inline_runs(content)
            runs_xml = "".join(_w_run_xml(r, size_half_pt=body_half_pt, font_name=font_family, lang=lang) for r in runs)
            body_xml.append(
                f'<w:p><w:pPr><w:jc w:val="{align}"/><w:spacing w:before="40" w:after="100" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{runs_xml}</w:p>'
            )

    safe_doc_font = xml_escape(font_family)
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        f'<w:rFonts w:ascii="{safe_doc_font}" w:hAnsi="{safe_doc_font}" w:cs="{safe_doc_font}"/>'
        f'<w:sz w:val="{body_half_pt}"/><w:szCs w:val="{body_half_pt}"/>'
        f'<w:lang w:val="{lang}"/>'
        '</w:rPr></w:rPrDefault></w:docDefaults>'
        '</w:styles>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        f'<w:body>{"".join(body_xml)}'
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>'
        '</w:body></w:document>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpg" ContentType="image/jpeg"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '</Types>'
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    doc_rels_items = (
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        + "".join(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image_{i}.{ext}"/>'
            for i, (rid, _, ext) in enumerate(media_files, start=1)
        )
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{doc_rels_items}</Relationships>'
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        for i, (_, img_bytes, ext) in enumerate(media_files, start=1):
            zf.writestr(f"word/media/image_{i}.{ext}", img_bytes)

    return out_path


def _pdf_safe_text(text: str) -> str:
    """Normalize punctuation outside WinAnsi Latin-1 so built-in PDF fonts never emit missing-glyph dots."""
    return (
        (text or "")
        .replace("\u2014", " - ")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2026", "...")
        .replace("\u20ac", "EUR")
        .replace("\u00a0", " ")
    )


_BUILTIN_FAMILIES: dict[str, dict[str, str]] = {
    "helv": {"reg": "helv", "bold": "hebo", "ital": "heit", "bi": "hebi"},
    "tiro": {"reg": "tiro", "bold": "tibo", "ital": "tiit", "bi": "tibi"},
}


class _PdfFontSet:
    """Built-in PDF font set using pymupdf.Font().text_length() for exact accented Latin-1 glyph metrics."""

    def __init__(self, family_name: str) -> None:
        fam_low = (family_name or "arial").strip().lower()
        builtin_key = "tiro" if ("georgia" in fam_low or "times" in fam_low) else "helv"
        self.font_names: dict[str, str] = dict(_BUILTIN_FAMILIES[builtin_key])
        self._font_objs: dict[str, pymupdf.Font] = {
            style: pymupdf.Font(bname) for style, bname in self.font_names.items()
        }

    def register_on_page(self, page: Any) -> None:
        _ = page

    @staticmethod
    def style_key(bold: bool, italic: bool) -> str:
        if bold and italic:
            return "bi"
        if bold:
            return "bold"
        if italic:
            return "ital"
        return "reg"

    def fontname(self, style: str) -> str:
        return self.font_names.get(style, self.font_names["reg"])

    def measure(self, style: str, text: str, fontsize: float) -> float:
        if not text:
            return 0.0
        fobj = self._font_objs.get(style, self._font_objs["reg"])
        return float(fobj.text_length(text, fontsize=fontsize))


def _wrap_text_pixels(text: str, fonts: _PdfFontSet, style: str, fontsize: float, max_width: float) -> list[str]:
    """Pixel-accurate word wrapping using embedded font metrics so text is never silently dropped."""
    clean = _pdf_safe_text(text)
    if not clean.strip():
        return [""]
    lines: list[str] = []
    for raw_line in clean.split("\n"):
        if not raw_line.strip():
            lines.append("")
            continue
        words = raw_line.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            if fonts.measure(style, candidate, fontsize) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                    current = ""
                if fonts.measure(style, word, fontsize) > max_width:
                    chunk = ""
                    for ch in word:
                        if chunk and fonts.measure(style, chunk + ch, fontsize) > max_width:
                            lines.append(chunk)
                            chunk = ch
                        else:
                            chunk += ch
                    current = chunk
                else:
                    current = word
        if current:
            lines.append(current)
    return lines or [""]


def _draw_aligned_line(
    page: Any,
    x0: float,
    x1: float,
    y_baseline: float,
    text: str,
    fonts: _PdfFontSet,
    style: str,
    fontsize: float,
    color: tuple[float, float, float],
    align: str = "left",
) -> None:
    if not text:
        return
    w = fonts.measure(style, text, fontsize)
    avail = max(1.0, x1 - x0)
    if align == "center":
        x = x0 + max(0.0, (avail - w) / 2.0)
    elif align == "right":
        x = max(x0, x1 - w)
    else:
        x = x0
    page.insert_text((x, y_baseline), text, fontsize=fontsize, fontname=fonts.fontname(style), color=color)


def _wrap_styled_runs_pixels(
    runs: list[dict[str, Any]],
    fonts: _PdfFontSet,
    fontsize: float,
    max_width: float,
    base_color: tuple[float, float, float],
    force_bold: bool = False,
    force_italic: bool = False,
) -> list[list[dict[str, Any]]]:
    """Wrap inline HTML runs into pixel-accurate visual lines preserving bold/italic/underline/href."""
    tokens: list[dict[str, Any]] = []
    for run in runs:
        raw = _pdf_safe_text(str(run.get("text") or ""))
        b = force_bold or bool(run.get("bold"))
        it = force_italic or bool(run.get("italic"))
        u = bool(run.get("underline")) or bool(run.get("href"))
        href = run.get("href")
        color = (0.11, 0.31, 0.85) if href else base_color
        style = _PdfFontSet.style_key(b, it)
        for seg_idx, seg in enumerate(raw.split("\n")):
            if seg_idx > 0:
                tokens.append({"newline": True})
            for part in re.findall(r"\S+|\s+", seg):
                tokens.append({
                    "text": part,
                    "style": style,
                    "underline": u,
                    "href": href,
                    "color": color,
                })

    lines: list[list[dict[str, Any]]] = []
    cur_line: list[dict[str, Any]] = []
    cur_w = 0.0

    for tok in tokens:
        if tok.get("newline"):
            lines.append(cur_line)
            cur_line = []
            cur_w = 0.0
            continue
        txt = tok["text"]
        if not cur_line and txt.isspace():
            continue
        w = fonts.measure(tok["style"], txt, fontsize)
        if cur_line and cur_w + w > max_width and not txt.isspace():
            lines.append(cur_line)
            cur_line = []
            cur_w = 0.0
        if not cur_line and w > max_width:
            chunk = ""
            for ch in txt:
                cw = fonts.measure(tok["style"], chunk + ch, fontsize)
                if chunk and cw > max_width:
                    lines.append([{**tok, "text": chunk}])
                    chunk = ch
                else:
                    chunk += ch
            if chunk:
                cur_line = [{**tok, "text": chunk}]
                cur_w = fonts.measure(tok["style"], chunk, fontsize)
        else:
            cur_line.append(tok)
            cur_w += w

    lines.append(cur_line)
    return lines or [[]]


def _draw_styled_line(
    page: Any,
    x0: float,
    x1: float,
    y_baseline: float,
    line_tokens: list[dict[str, Any]],
    fonts: _PdfFontSet,
    fontsize: float,
    align: str = "left",
) -> None:
    if not line_tokens:
        return
    # Trim trailing whitespace token for clean right/center alignment
    toks = list(line_tokens)
    while toks and toks[-1]["text"].isspace():
        toks.pop()
    if not toks:
        return

    # Merge adjacent tokens with identical visual style so accented glyphs & kerning render natively in one run
    merged: list[dict[str, Any]] = []
    for tk in toks:
        if (
            merged
            and merged[-1]["style"] == tk["style"]
            and merged[-1]["color"] == tk["color"]
            and merged[-1]["underline"] == tk["underline"]
            and merged[-1]["href"] == tk["href"]
        ):
            merged[-1]["text"] += tk["text"]
        else:
            merged.append(dict(tk))

    widths = [fonts.measure(tk["style"], tk["text"], fontsize) for tk in merged]
    total_w = sum(widths)
    avail = max(1.0, x1 - x0)
    if align == "center":
        x = x0 + max(0.0, (avail - total_w) / 2.0)
    elif align == "right":
        x = max(x0, x1 - total_w)
    else:
        x = x0

    for tk, w in zip(merged, widths):
        page.insert_text((x, y_baseline), tk["text"], fontsize=fontsize, fontname=fonts.fontname(tk["style"]), color=tk["color"])
        if tk.get("underline") and tk["text"].strip():
            page.draw_line((x, y_baseline + 1.5), (x + w, y_baseline + 1.5), color=tk["color"], width=0.65)
        if tk.get("href") and tk["text"].strip():
            try:
                link_rect = pymupdf.Rect(x, y_baseline - fontsize, x + w, y_baseline + 2.5)
                page.insert_link({"kind": pymupdf.LINK_URI, "from": link_rect, "uri": str(tk["href"])})
            except Exception:
                pass
        x += w


def generate_textodocx_pdf(doc_model: dict[str, Any], out_pdf: Path) -> Path:
    """Render a TextoDocx structured document model into US Letter (8.5x11\", 1\" margins) PDF with embedded TTF fonts."""
    out_pdf = Path(out_pdf)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    title = str(doc_model.get("title") or "").strip()
    spacing_key = str(doc_model.get("spacing") or "normal")
    font_family = str(doc_model.get("fontFamily") or "Arial")
    fonts = _PdfFontSet(font_family)
    body_fs = float(max(9, min(24, int(doc_model.get("fontSize") or 11))))
    line_mult = {"compact": 1.25, "normal": 1.45, "relaxed": 1.7}.get(spacing_key, 1.45)
    blocks = doc_model.get("blocks") or []

    pdf = pymupdf.open()
    page_w, page_h = 612.0, 792.0
    margin_x = 72.0  # Exact 1.0 inch matching .docx and on-screen page
    margin_y = 72.0  # Exact 1.0 inch top & bottom
    max_w = page_w - 2 * margin_x
    page = pdf.new_page(width=page_w, height=page_h)
    fonts.register_on_page(page)
    y = margin_y

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > page_h - margin_y:
            page = pdf.new_page(width=page_w, height=page_h)
            fonts.register_on_page(page)
            y = margin_y

    # Title (only render header when user provided a non-empty title)
    if title:
        title_lines = _wrap_text_pixels(title, fonts, "bold", 18.0, max_w)
        ensure_space(len(title_lines) * 24.0 + 16.0)
        for tl in title_lines:
            _draw_aligned_line(page, margin_x, page_w - margin_x, y + 16.0, tl, fonts, "bold", 18.0, (0.06, 0.09, 0.16), "left")
            y += 22.0
        y += 4.0
        page.draw_line((margin_x, y), (page_w - margin_x, y), color=(0.82, 0.86, 0.92), width=0.9)
        y += 16.0

    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("type") or "paragraph")
        align = str(blk.get("align") or "left")
        content = str(blk.get("content") or "")

        if btype in ("h1", "h2", "subtitle"):
            fs = max(15.0, body_fs + 5.0) if btype == "h1" else max(12.5, body_fs + 2.0)
            col = (0.11, 0.24, 0.55) if btype == "h1" else ((0.15, 0.35, 0.72) if btype == "h2" else (0.20, 0.25, 0.33))
            if not _strip_html(content).strip():
                continue
            runs = _parse_inline_runs(content)
            styled_lines = _wrap_styled_runs_pixels(runs, fonts, fs, max_w, col, force_bold=(btype in ("h1", "h2")))
            step = fs * line_mult
            ensure_space(len(styled_lines) * step + 10.0)
            y += 4.0
            for sl in styled_lines:
                _draw_styled_line(page, margin_x, page_w - margin_x, y + fs, sl, fonts, fs, align)
                y += step
            y += 4.0
        elif btype == "quote":
            if not _strip_html(content).strip():
                continue
            runs = _parse_inline_runs(content)
            styled_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w - 16.0, (0.28, 0.34, 0.42), force_italic=True)
            step = body_fs * line_mult
            block_h = len(styled_lines) * step + 6.0
            ensure_space(block_h + 8.0)
            page.draw_line((margin_x + 4, y + 2), (margin_x + 4, y + block_h - 2), color=(0.15, 0.39, 0.92), width=2.4)
            for sl in styled_lines:
                _draw_styled_line(page, margin_x + 14.0, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align)
                y += step
            y += 6.0
        elif btype in ("ul", "ol"):
            raw_items = blk.get("items")
            items = [str(x) for x in raw_items if _strip_html(str(x)).strip()] if isinstance(raw_items, list) else [
                ln.strip() for ln in _strip_html(content).splitlines() if ln.strip()
            ]
            step = body_fs * line_mult
            for idx, it in enumerate(items, start=1):
                prefix = f"{idx}." if btype == "ol" else "-"
                runs = _parse_inline_runs(it)
                styled_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w - 24.0, (0.08, 0.12, 0.2))
                ensure_space(len(styled_lines) * step + 4.0)
                page.insert_text((margin_x + 8, y + body_fs), prefix, fontsize=body_fs, fontname=fonts.fontname("bold"), color=(0.15, 0.39, 0.92))
                for sl in styled_lines:
                    _draw_styled_line(page, margin_x + 24.0, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align)
                    y += step
            y += 4.0
        elif btype == "table":
            rows = blk.get("rows") or []
            if isinstance(rows, list) and rows:
                cols = max((len(r) for r in rows if isinstance(r, list)), default=1)
                col_w = max_w / max(1, cols)
                cell_fs = 9.5
                cell_step = 12.5
                for r_idx, row in enumerate(rows):
                    if not isinstance(row, list):
                        continue
                    cell_style = "bold" if r_idx == 0 else "reg"
                    wrapped_cells: list[list[str]] = []
                    for c_idx in range(cols):
                        cell_txt = _strip_html(str(row[c_idx] if c_idx < len(row) else ""))
                        wrapped_cells.append(_wrap_text_pixels(cell_txt, fonts, cell_style, cell_fs, max(20.0, col_w - 10.0)))
                    max_lines = max((len(wc) for wc in wrapped_cells), default=1)
                    row_h = max(22.0, max_lines * cell_step + 8.0)
                    ensure_space(row_h + 2.0)
                    for c_idx in range(cols):
                        cell_rect = pymupdf.Rect(margin_x + c_idx * col_w, y, margin_x + (c_idx + 1) * col_w, y + row_h)
                        fill = (0.94, 0.96, 1.0) if r_idx == 0 else None
                        page.draw_rect(cell_rect, color=(0.78, 0.82, 0.88), fill=fill, width=0.6)
                        cy = y + 4.0 + cell_fs
                        for cln in wrapped_cells[c_idx]:
                            if cln:
                                page.insert_text((cell_rect.x0 + 5.0, cy), cln, fontsize=cell_fs, fontname=fonts.fontname(cell_style), color=(0.08, 0.12, 0.2))
                            cy += cell_step
                    y += row_h
                y += 8.0
        elif btype == "image":
            decoded = _decode_image_data_url(str(blk.get("src") or ""))
            if decoded:
                img_bytes, _, w_px, h_px = decoded
                width_pct = max(20, min(100, int(blk.get("widthPct") or 65)))
                disp_w = max_w * (width_pct / 100.0)
                disp_h = disp_w * (h_px / max(1, w_px))
                if disp_h > 460:
                    disp_h = 460
                    disp_w = disp_h * (w_px / max(1, h_px))
                ensure_space(disp_h + 12.0)
                x0 = margin_x + ((max_w - disp_w) / 2.0 if align == "center" else (max_w - disp_w if align == "right" else 0.0))
                page.insert_image(pymupdf.Rect(x0, y, x0 + disp_w, y + disp_h), stream=img_bytes)
                y += disp_h + 10.0
        else:
            runs = _parse_inline_runs(content)
            styled_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w, (0.08, 0.12, 0.2))
            step = body_fs * line_mult
            for sl in styled_lines:
                ensure_space(step + 2.0)
                _draw_styled_line(page, margin_x, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align)
                y += step
            y += 4.0

    try:
        pdf.subset_fonts()
    except Exception:
        pass
    pdf.save(str(out_pdf), garbage=3, deflate=True)
    pdf.close()
    return out_pdf


_SPELL_CACHE: dict[str, Any] = {}
_WORD_SUGG_CACHE: dict[tuple[str, str], list[str]] = {}
_URL_EMAIL_RE = re.compile(r"(?:https?://\S+|www\.\S+|\S+@\S+\.\S+)", re.IGNORECASE)
_WORD_TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:['’][A-Za-z]+)?")
_TAX_ALLOWLIST = {
    "irs", "ssn", "ein", "itin", "ptin", "agi", "magi", "cpa", "ctc", "actc",
    "eic", "eitc", "salt", "aptc", "ptc", "pdf", "docx", "zip", "usd", "usa",
    "taxprep", "textodocx", "onlyoffice", "webview", "microsoft", "windows",
    "schedule", "form", "bóveda", "contribuyente", "contribuyentes", "reembolso",
    "retención", "retenciones", "deducción", "deducciones", "exención", "exenciones",
    "dependiente", "dependientes", "declaración", "declaraciones", "hipoteca",
    "hipotecarios", "prórroga", "prórrogas", "empleador", "empleadores", "asalariado",
    "routing", "withholding", "dependents", "taxpayer", "taxpayers", "itemize",
    "itemized", "refund", "overtime", "aca", "hsa", "ira", "roth", "vli",
    # Common Spanish inflected forms used in tax letters
    "verificó", "verificaron", "declaró", "presentó", "adjuntó", "guardó",
    "envió", "revisó", "confirmó", "actualizó", "calculó", "solicitó", "recibió",
    # Common English contractions
    "don't", "doesn't", "didn't", "isn't", "aren't", "wasn't", "weren't",
    "haven't", "hasn't", "hadn't", "won't", "wouldn't", "can't", "couldn't",
    "shouldn't", "it's", "that's", "there's", "here's", "what's", "who's",
    "we've", "i've", "you've", "they've", "i'm", "you're", "we're", "they're",
    "i'll", "we'll", "you'll", "they'll", "he's", "she's", "let's",
}


def _get_spellchecker(lang: str) -> Any:
    key = "en" if str(lang or "es").lower().startswith("en") else "es"
    if key not in _SPELL_CACHE:
        from spellchecker import SpellChecker
        sc = SpellChecker(language=key)
        sc.word_frequency.load_words(_TAX_ALLOWLIST)
        _SPELL_CACHE[key] = sc
    return _SPELL_CACHE[key]


def check_textodocx_spelling(
    doc_model: dict[str, Any],
    lang: str | None = None,
    ignored_words: list[str] | None = None,
) -> dict[str, Any]:
    """Check spelling offline in ES or EN across all TextoDocx blocks and return clear corrections."""
    use_lang = "en" if str(lang or (doc_model or {}).get("lang") or "es").lower().startswith("en") else "es"
    sc = _get_spellchecker(use_lang)
    ignored = {str(w).strip().lower() for w in (ignored_words or []) if str(w).strip()}

    blocks = (doc_model or {}).get("blocks") or []
    issues: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()

    for blk in blocks:
        if not isinstance(blk, dict) or blk.get("type") == "image":
            continue
        blk_id = str(blk.get("id") or "")
        btype = str(blk.get("type") or "paragraph")
        if btype == "table":
            raw_txt = " ".join(str(c or "") for row in (blk.get("rows") or []) if isinstance(row, list) for c in row)
        elif btype in ("ul", "ol") and isinstance(blk.get("items"), list):
            raw_txt = " ".join(_strip_html(str(it or "")) for it in blk["items"])
        else:
            raw_txt = _strip_html(str(blk.get("content") or ""))

        cleaned_txt = _URL_EMAIL_RE.sub(" ", raw_txt)
        tokens = [tok for tok in _WORD_TOKEN_RE.findall(cleaned_txt) if len(tok) >= 2]
        if not tokens:
            continue
        # Skip ALL-CAPS acronyms (e.g. "W2G", "USA", "LLC")
        checkable = [tok for tok in tokens if not (tok.isupper() and len(tok) <= 6)]
        low_map: dict[str, str] = {}
        for tok in checkable:
            low = tok.replace("\u2019", "'").lower()
            if low in ignored:
                continue
            low_map.setdefault(low, tok)

        if not low_map:
            continue

        unknown = sc.unknown(list(low_map.keys()))
        for low in low_map:
            if low not in unknown:
                continue
            orig_word = low_map[low]
            pair_key = (blk_id, orig_word)
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            cache_key = (use_lang, low)
            cached_sugs = _WORD_SUGG_CACHE.get(cache_key)
            if cached_sugs is None:
                ed1 = sc.known(sc.edit_distance_1(low))
                cands = list(ed1) if ed1 else (list(sc.candidates(low) or []) if len(low) <= 9 else [])
                ranked = sorted((c for c in cands if c != low), key=lambda x: sc.word_frequency[x], reverse=True)
                cached_sugs = ranked[:4]
                _WORD_SUGG_CACHE[cache_key] = cached_sugs

            suggestions = list(cached_sugs)
            # Preserve capitalization if original word was capitalized
            if orig_word[0].isupper():
                suggestions = [s[0].upper() + s[1:] if s else s for s in suggestions]

            issues.append({
                "blockId": blk_id,
                "word": orig_word,
                "suggestions": suggestions,
            })
            if len(issues) >= 40:
                break
        if len(issues) >= 40:
            break

    return {"lang": use_lang, "issues": issues}

