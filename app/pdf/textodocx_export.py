"""TextoDocx document engine: OpenXML .docx writer & reader, PDF writer (ReportLab), and ES/EN offline spellchecker.

100% offline/local — zero network calls and zero external .docx dependencies.
"""
from __future__ import annotations

import base64
import io
import os
import re
import unicodedata
import uuid
import xml.etree.ElementTree as ET
import zipfile
from html import escape as html_escape
from html import unescape
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from app.config import get_dictionaries_dir

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

_TAG_RE = re.compile(r"<(/?)(b|strong|i|em|u|a|br)\b([^>]*)>", re.IGNORECASE)
_HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", re.IGNORECASE | re.DOTALL)
_EMPTY_BLK_RE = re.compile(r"<(div|p)\b[^>]*>\s*(?:<br\s*/?>)?\s*</\1>", re.IGNORECASE)
_BETWEEN_BLK_RE = re.compile(r"</(?:div|p)>[ \t]*<(?:div|p)\b[^>]*>", re.IGNORECASE)
_OPEN_BLK_RE = re.compile(r"<(?:div|p)\b[^>]*>", re.IGNORECASE)
_CLOSE_BLK_RE = re.compile(r"</(?:div|p)>", re.IGNORECASE)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_NON_INLINE_TAG_RE = re.compile(r"<(?!/?(?:b|strong|i|em|u|a)\b)[^>]+>", re.IGNORECASE)
_SAFE_URL_RE = re.compile(r"^(?:https?://|mailto:)", re.IGNORECASE)
_OL_PREFIX_RE = re.compile(r"^\s*\d+[.)]\s+")
_UL_PREFIX_RE = re.compile(r"^\s*[•●▪◦\-–—]\s+")

_SUPPORTED_FONTS = {
    "arial": "Arial",
    "calibri": "Calibri",
    "georgia": "Georgia",
    "times new roman": "Times New Roman",
}


def _new_block_id() -> str:
    return f"blk_{uuid.uuid4().hex[:10]}"


def _normalize_inline_html(html_text: str) -> str:
    """Convert WebView2/Chromium contenteditable block wrappers (<div>, <p>, <br>) into clean newlines."""
    s = (html_text or "").replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("&nbsp;", " ").replace("\u00a0", " ")
    s = _EMPTY_BLK_RE.sub("\x00EMPTYBLK\x00", s)
    s = _BETWEEN_BLK_RE.sub("\n", s)
    s = _OPEN_BLK_RE.sub(lambda m: "" if m.start() == 0 else "\n", s)
    s = _CLOSE_BLK_RE.sub("", s)
    s = s.replace("\x00EMPTYBLK\x00", "\n")
    s = _BR_RE.sub("\n", s)
    s = _NON_INLINE_TAG_RE.sub("", s)
    return s


def _strip_html(html_text: str) -> str:
    txt = _normalize_inline_html(html_text)
    txt = re.sub(r"<[^>]+>", "", txt)
    return unescape(txt)


def count_document_words(doc_model: dict[str, Any]) -> int:
    """Count total words across all text, list, table, and image side-text blocks."""
    parts: list[str] = []
    for blk in (doc_model or {}).get("blocks") or []:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("type") or "paragraph")
        if btype == "table":
            for row in blk.get("rows") or []:
                if isinstance(row, list):
                    parts.extend(_strip_html(str(c or "")) for c in row)
        elif btype in ("ul", "ol") and isinstance(blk.get("items"), list):
            parts.extend(_strip_html(str(it or "")) for it in blk["items"])
        else:
            content = str(blk.get("content") or "")
            if content:
                parts.append(_strip_html(content))
    joined = " ".join(parts).strip()
    return len(joined.split()) if joined else 0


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


def _jc_to_align(jc: str) -> str:
    return {"left": "left", "center": "center", "right": "right", "both": "justify", "distribute": "justify"}.get(
        (jc or "").lower(), "left"
    )


def _spacing_line_val(spacing: str) -> int:
    return {"compact": 240, "normal": 276, "relaxed": 360}.get(spacing, 276)


def _line_val_to_spacing(line_twips: int) -> str:
    if line_twips <= 252:
        return "compact"
    if line_twips >= 330:
        return "relaxed"
    return "normal"


def _compute_table_col_widths(rows: list[list[Any]], total_width: float) -> list[float]:
    """Compute balanced, content-proportional column widths that avoid cramped descriptions and wasted narrow columns."""
    cols = max((len(r) for r in rows if isinstance(r, list)), default=1)
    if cols <= 1:
        return [total_width]

    weights: list[float] = []
    for c_idx in range(cols):
        lengths: list[int] = []
        for r_idx, row in enumerate(rows):
            if not isinstance(row, list) or c_idx >= len(row):
                continue
            txt = _strip_html(str(row[c_idx] or "")).strip()
            if txt:
                # Header gets slight emphasis; body lengths reflect real content density
                lengths.append(len(txt) + (2 if r_idx == 0 else 0))
        if not lengths:
            weights.append(6.0)
            continue
        lengths.sort()
        # Use 80th-percentile-like representative length combined with max so one outlier doesn't crush peers
        p80 = lengths[min(len(lengths) - 1, int(round((len(lengths) - 1) * 0.8)))]
        rep = 0.65 * p80 + 0.35 * lengths[-1]
        # Sub-linear scaling keeps short columns (e.g. "01", "USD") compact while giving description columns plenty of room
        weights.append(max(4.5, rep ** 0.72))

    # Clamp each column share to sensible bounds [min_share, max_share]
    min_share = min(0.11, 0.75 / cols)
    max_share = min(0.62, max(0.38, 1.0 - min_share * (cols - 1)))
    total_w_sum = sum(weights) or 1.0
    shares = [w / total_w_sum for w in weights]

    for _ in range(4):
        clamped = [max(min_share, min(max_share, s)) for s in shares]
        s_sum = sum(clamped) or 1.0
        shares = [s / s_sum for s in clamped]

    return [total_width * s for s in shares]


def generate_textodocx_docx(doc_model: dict[str, Any], out_path: Path) -> Path:
    """Generate a valid OpenXML .docx file from a TextoDocx structured document dict."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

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
    hyperlink_rels: list[tuple[str, str]] = []  # (rid, url)
    body_xml: list[str] = []

    def render_runs_with_links(
        runs: list[dict[str, Any]],
        size_half_pt: int,
        color_hex: str | None = None,
        force_italic: bool = False,
        force_bold: bool = False,
    ) -> str:
        parts: list[str] = []
        for r in runs:
            href = str(r.get("href") or "").strip()
            run_xml = _w_run_xml(
                r,
                size_half_pt=size_half_pt,
                color_hex=color_hex,
                force_italic=force_italic,
                force_bold=force_bold,
                font_name=font_family,
                lang=lang,
            )
            if href and _SAFE_URL_RE.match(href):
                rid = f"rIdLink{len(hyperlink_rels) + 1}"
                hyperlink_rels.append((rid, href))
                parts.append(f'<w:hyperlink r:id="{rid}">{run_xml}</w:hyperlink>')
            else:
                parts.append(run_xml)
        return "".join(parts)

    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("type") or "paragraph")
        align = _jc_val(str(blk.get("align") or "left"))
        content = str(blk.get("content") or "")

        if btype in ("h1", "h2", "subtitle"):
            sz = h1_half_pt if btype == "h1" else h2_half_pt
            col = "1E3A8A" if btype == "h1" else ("1D4ED8" if btype == "h2" else "334155")
            style_id = {"h1": "Heading1", "h2": "Heading2", "subtitle": "Subtitle"}[btype]
            runs = _parse_inline_runs(content)
            runs_xml = render_runs_with_links(runs, size_half_pt=sz, color_hex=col, force_bold=(btype in ("h1", "h2")))
            body_xml.append(
                f'<w:p><w:pPr><w:pStyle w:val="{style_id}"/><w:jc w:val="{align}"/>'
                f'<w:spacing w:before="180" w:after="90" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{runs_xml}</w:p>'
            )
        elif btype == "quote":
            runs = _parse_inline_runs(content)
            runs_xml = render_runs_with_links(runs, size_half_pt=body_half_pt, color_hex="475569", force_italic=True)
            body_xml.append(
                '<w:p><w:pPr>'
                '<w:pStyle w:val="Quote"/>'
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
                prefix_xml = (
                    f'<w:r><w:rPr><w:rFonts w:ascii="{safe_font}" w:hAnsi="{safe_font}" w:cs="{safe_font}"/>'
                    f'<w:b/><w:sz w:val="{body_half_pt}"/><w:szCs w:val="{body_half_pt}"/><w:lang w:val="{lang}"/></w:rPr>'
                    f'<w:t xml:space="preserve">{xml_escape(prefix)}</w:t></w:r>'
                )
                runs_xml = render_runs_with_links(runs, size_half_pt=body_half_pt)
                body_xml.append(
                    f'<w:p><w:pPr><w:jc w:val="{align}"/><w:ind w:left="360"/>'
                    f'<w:spacing w:before="40" w:after="60" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{prefix_xml}{runs_xml}</w:p>'
                )
        elif btype == "table":
            rows = blk.get("rows") or []
            if isinstance(rows, list) and rows:
                cols = max((len(r) for r in rows if isinstance(r, list)), default=1)
                col_twips = [max(720, int(round(w))) for w in _compute_table_col_widths(rows, 9360.0)]
                grid_xml = "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{cw}"/>' for cw in col_twips) + "</w:tblGrid>"
                t_rows_xml: list[str] = []
                for r_idx, row in enumerate(rows):
                    if not isinstance(row, list):
                        continue
                    tr_pr = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if r_idx == 0 else "<w:trPr><w:cantSplit/></w:trPr>"
                    cells_xml: list[str] = []
                    for c_idx in range(cols):
                        raw_cell = str(row[c_idx] if c_idx < len(row) else "")
                        cell_runs = _parse_inline_runs(raw_cell)
                        cell_runs_xml = render_runs_with_links(
                            cell_runs,
                            size_half_pt=20,
                            force_bold=(r_idx == 0),
                        )
                        shd = '<w:shd w:val="clear" w:color="auto" w:fill="EFF6FF"/>' if r_idx == 0 else ""
                        cw = col_twips[c_idx] if c_idx < len(col_twips) else int(9360 / max(1, cols))
                        cells_xml.append(
                            f'<w:tc><w:tcPr><w:tcW w:w="{cw}" w:type="dxa"/>{shd}'
                            '<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
                            '<w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar></w:tcPr>'
                            f'<w:p>{cell_runs_xml}</w:p></w:tc>'
                        )
                    t_rows_xml.append(f"<w:tr>{tr_pr}{''.join(cells_xml)}</w:tr>")
                body_xml.append(
                    '<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
                    '<w:tblBorders>'
                    '<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:left w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:right w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
                    '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                    '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                    '</w:tblBorders></w:tblPr>'
                    f'{grid_xml}{"".join(t_rows_xml)}</w:tbl>'
                )
        elif btype == "image":
            decoded = _decode_image_data_url(str(blk.get("src") or ""))
            if decoded:
                img_bytes, ext, w_px, h_px = decoded
                rid = f"rId{len(media_files) + 10}"
                media_files.append((rid, img_bytes, ext))
                raw_align = str(blk.get("align") or "center").lower()
                if raw_align not in ("left", "center", "right"):
                    raw_align = "center"
                is_wrapped_side = raw_align in ("left", "right")
                max_pct = 75 if is_wrapped_side else 100
                width_pct = max(20, min(max_pct, int(blk.get("widthPct") or (42 if is_wrapped_side else 65))))
                printable_emu = 5943600  # 6.5 inches (Letter 8.5" - 2x1" margins)
                target_cx = int(printable_emu * (width_pct / 100.0))
                cx = min(printable_emu, target_cx)
                cy = int(cx * (h_px / max(1, w_px)))
                alt = xml_escape(str(blk.get("alt") or "Image"))
                doc_pr_id = len(media_files) + 1
                side_text_plain = _strip_html(content).strip()
                text_jc = _jc_val(str(blk.get("textAlign") or "left"))
                graphic_xml = (
                    '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                    '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                    f'<pic:nvPicPr><pic:cNvPr id="{doc_pr_id}" name="{alt}"/><pic:cNvPicPr/></pic:nvPicPr>'
                    f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                    f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                    '</pic:pic></a:graphicData></a:graphic>'
                )
                if is_wrapped_side and side_text_plain:
                    dist_l = "0" if raw_align == "left" else "182880"
                    dist_r = "182880" if raw_align == "left" else "0"
                    runs = _parse_inline_runs(content)
                    runs_xml = render_runs_with_links(runs, size_half_pt=body_half_pt)
                    anchor_xml = (
                        f'<w:r><w:drawing><wp:anchor distT="0" distB="91440" distL="{dist_l}" distR="{dist_r}" '
                        'simplePos="0" relativeHeight="251658240" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
                        '<wp:simplePos x="0" y="0"/>'
                        f'<wp:positionH relativeFrom="column"><wp:align>{raw_align}</wp:align></wp:positionH>'
                        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
                        f'<wp:extent cx="{cx}" cy="{cy}"/>'
                        '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
                        '<wp:wrapSquare wrapText="bothSides"/>'
                        f'<wp:docPr id="{doc_pr_id}" name="{alt}"/>'
                        '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                        f'{graphic_xml}</wp:anchor></w:drawing></w:r>'
                    )
                    body_xml.append(
                        f'<w:p><w:pPr><w:jc w:val="{text_jc}"/>'
                        f'<w:spacing w:before="80" w:after="120" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>'
                        f'{anchor_xml}{runs_xml}</w:p>'
                    )
                else:
                    body_xml.append(
                        f'<w:p><w:pPr><w:jc w:val="{_jc_val(raw_align)}"/><w:spacing w:before="120" w:after="120"/></w:pPr>'
                        f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
                        f'<wp:extent cx="{cx}" cy="{cy}"/>'
                        f'<wp:docPr id="{doc_pr_id}" name="{alt}"/>'
                        f'{graphic_xml}</wp:inline></w:drawing></w:r></w:p>'
                    )
                    if side_text_plain:
                        runs = _parse_inline_runs(content)
                        runs_xml = render_runs_with_links(runs, size_half_pt=body_half_pt)
                        body_xml.append(
                            f'<w:p><w:pPr><w:pStyle w:val="ImageCaption"/><w:jc w:val="{text_jc}"/>'
                            f'<w:spacing w:before="40" w:after="100" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{runs_xml}</w:p>'
                        )
        else:
            runs = _parse_inline_runs(content)
            runs_xml = render_runs_with_links(runs, size_half_pt=body_half_pt)
            body_xml.append(
                f'<w:p><w:pPr><w:jc w:val="{align}"/>'
                f'<w:spacing w:before="40" w:after="100" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>{runs_xml}</w:p>'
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
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        f'<w:rPr><w:b/><w:color w:val="1E3A8A"/><w:sz w:val="{h1_half_pt}"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
        f'<w:rPr><w:b/><w:color w:val="1D4ED8"/><w:sz w:val="{h2_half_pt}"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/>'
        f'<w:rPr><w:color w:val="334155"/><w:sz w:val="{h2_half_pt}"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/>'
        '<w:rPr><w:i/><w:color w:val="475569"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="ImageCaption"><w:name w:val="Image Caption"/>'
        '<w:rPr><w:color w:val="334155"/></w:rPr></w:style>'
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
        + "".join(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="{xml_escape(url)}" TargetMode="External"/>'
            for rid, url in hyperlink_rels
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


# ---------------------------------------------------------------------------
# Pure-Python OpenXML .docx Reader / Importer
# ---------------------------------------------------------------------------
def _w_tag(local: str) -> str:
    return f"{{{_W_NS}}}{local}"


def _r_tag(local: str) -> str:
    return f"{{{_R_NS}}}{local}"


def _wp_tag(local: str) -> str:
    return f"{{{_WP_NS}}}{local}"


def _a_tag(local: str) -> str:
    return f"{{{_A_NS}}}{local}"


def _bool_prop_enabled(parent: ET.Element | None, prop_name: str) -> bool:
    if parent is None:
        return False
    el = parent.find(_w_tag(prop_name))
    if el is None:
        return False
    val = (el.get(_w_tag("val")) or "true").strip().lower()
    return val not in ("0", "false", "none", "off")


def _parse_docx_styles_meta(zf: zipfile.ZipFile) -> tuple[str, int, str, dict[str, str]]:
    """Return (font_family, font_size_pt, lang, style_id_to_block_type)."""
    font_family = "Arial"
    font_size_pt = 11
    lang = "es"
    style_map: dict[str, str] = {}

    if "word/styles.xml" not in zf.namelist():
        return font_family, font_size_pt, lang, style_map

    try:
        root = ET.fromstring(zf.read("word/styles.xml"))
    except Exception:
        return font_family, font_size_pt, lang, style_map

    rpr_def = root.find(f".//{_w_tag('docDefaults')}/{_w_tag('rPrDefault')}/{_w_tag('rPr')}")
    if rpr_def is not None:
        rf = rpr_def.find(_w_tag("rFonts"))
        if rf is not None:
            raw_font = rf.get(_w_tag("ascii")) or rf.get(_w_tag("hAnsi")) or ""
            if raw_font.strip():
                font_family = _SUPPORTED_FONTS.get(raw_font.strip().lower(), raw_font.strip())
        sz = rpr_def.find(_w_tag("sz"))
        if sz is not None and sz.get(_w_tag("val")):
            try:
                font_size_pt = max(9, min(28, int(round(int(sz.get(_w_tag("val")) or "22") / 2))))
            except ValueError:
                pass
        lg = rpr_def.find(_w_tag("lang"))
        if lg is not None and lg.get(_w_tag("val")):
            lang = "en" if str(lg.get(_w_tag("val"))).lower().startswith("en") else "es"

    for st in root.findall(_w_tag("style")):
        sid = (st.get(_w_tag("styleId")) or "").strip()
        name_el = st.find(_w_tag("name"))
        sname = ((name_el.get(_w_tag("val")) if name_el is not None else "") or "").strip().lower()
        sid_low = sid.lower()
        if not sid:
            continue
        if sname in ("heading 1", "title", "título 1") or sid_low in ("heading1", "title", "ttulo1"):
            style_map[sid] = "h1"
        elif sname in ("heading 2", "heading 3", "título 2") or sid_low in ("heading2", "heading3", "ttulo2"):
            style_map[sid] = "h2"
        elif sname in ("subtitle", "subtítulo") or sid_low in ("subtitle", "subttulo"):
            style_map[sid] = "subtitle"
        elif "quote" in sname or "cita" in sname or "quote" in sid_low:
            style_map[sid] = "quote"

    return font_family, font_size_pt, lang, style_map


def _parse_docx_numbering(zf: zipfile.ZipFile) -> dict[str, str]:
    """Map numId -> 'ol' or 'ul' from word/numbering.xml if present."""
    num_to_kind: dict[str, str] = {}
    if "word/numbering.xml" not in zf.namelist():
        return num_to_kind
    try:
        root = ET.fromstring(zf.read("word/numbering.xml"))
    except Exception:
        return num_to_kind

    abstract_kind: dict[str, str] = {}
    for ab in root.findall(_w_tag("abstractNum")):
        ab_id = ab.get(_w_tag("abstractNumId")) or ""
        lvl = ab.find(_w_tag("lvl"))
        fmt_el = lvl.find(_w_tag("numFmt")) if lvl is not None else None
        fmt = (fmt_el.get(_w_tag("val")) if fmt_el is not None else "bullet") or "bullet"
        abstract_kind[ab_id] = "ul" if fmt.lower() == "bullet" else "ol"

    for num in root.findall(_w_tag("num")):
        nid = num.get(_w_tag("numId")) or ""
        ref = num.find(_w_tag("abstractNumId"))
        ref_id = ref.get(_w_tag("val")) if ref is not None else ""
        if nid:
            num_to_kind[nid] = abstract_kind.get(ref_id or "", "ul")
    return num_to_kind


def _parse_docx_rels(zf: zipfile.ZipFile) -> tuple[dict[str, str], dict[str, str]]:
    """Return (image_rid_to_zip_path, hyperlink_rid_to_url)."""
    img_rels: dict[str, str] = {}
    link_rels: dict[str, str] = {}
    rels_path = "word/_rels/document.xml.rels"
    if rels_path not in zf.namelist():
        return img_rels, link_rels
    try:
        root = ET.fromstring(zf.read(rels_path))
    except Exception:
        return img_rels, link_rels

    for rel in root.findall(f"{{{_PKG_REL_NS}}}Relationship"):
        rid = rel.get("Id") or ""
        rtype = (rel.get("Type") or "").lower()
        target = rel.get("Target") or ""
        if not rid or not target:
            continue
        if rtype.endswith("/image"):
            clean_target = target.lstrip("/")
            if not clean_target.startswith("word/"):
                clean_target = f"word/{clean_target}"
            img_rels[rid] = clean_target
        elif rtype.endswith("/hyperlink") and _SAFE_URL_RE.match(target.strip()):
            link_rels[rid] = target.strip()
    return img_rels, link_rels


def _extract_run_html(
    r_el: ET.Element,
    href: str | None = None,
    suppress_bold: bool = False,
    suppress_italic: bool = False,
) -> tuple[str, str]:
    """Return (inline_html, plain_text) for a single <w:r> element."""
    rpr = r_el.find(_w_tag("rPr"))
    is_bold = _bool_prop_enabled(rpr, "b") and not suppress_bold
    is_italic = _bool_prop_enabled(rpr, "i") and not suppress_italic
    is_underline = _bool_prop_enabled(rpr, "u") and not href

    pieces_html: list[str] = []
    pieces_plain: list[str] = []
    for child in r_el:
        tag = child.tag
        if tag == _w_tag("t") and child.text:
            pieces_html.append(html_escape(child.text, quote=False))
            pieces_plain.append(child.text)
        elif tag == _w_tag("tab"):
            pieces_html.append("    ")
            pieces_plain.append("    ")
        elif tag == _w_tag("br") or tag == _w_tag("cr"):
            pieces_html.append("<br>")
            pieces_plain.append("\n")

    inner_html = "".join(pieces_html)
    plain = "".join(pieces_plain)
    if not inner_html:
        return "", ""

    if is_underline:
        inner_html = f"<u>{inner_html}</u>"
    if is_italic:
        inner_html = f"<i>{inner_html}</i>"
    if is_bold:
        inner_html = f"<b>{inner_html}</b>"
    if href and _SAFE_URL_RE.match(href):
        inner_html = f'<a href="{html_escape(href, quote=True)}">{inner_html}</a>'
    return inner_html, plain


def _extract_paragraph_runs(
    p_el: ET.Element,
    link_rels: dict[str, str],
    suppress_bold: bool = False,
    suppress_italic: bool = False,
) -> tuple[str, str]:
    """Extract combined (inline_html, plain_text) from a <w:p> element."""
    html_parts: list[str] = []
    plain_parts: list[str] = []

    for child in p_el:
        if child.tag == _w_tag("r"):
            h, t = _extract_run_html(child, None, suppress_bold=suppress_bold, suppress_italic=suppress_italic)
            if h:
                html_parts.append(h)
                plain_parts.append(t)
        elif child.tag == _w_tag("hyperlink"):
            rid = child.get(_r_tag("id")) or ""
            href = link_rels.get(rid)
            for sub in child.findall(_w_tag("r")):
                h, t = _extract_run_html(sub, href, suppress_bold=suppress_bold, suppress_italic=suppress_italic)
                if h:
                    html_parts.append(h)
                    plain_parts.append(t)

    return "".join(html_parts), "".join(plain_parts)


def import_textodocx_docx(docx_path: Path) -> dict[str, Any]:
    """Parse an existing OpenXML .docx file into a TextoDocx structured document model."""
    src = Path(docx_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"DOCX file not found: {src}")

    max_uncompressed = 120 * 1024 * 1024  # 120 MB safety guard
    with zipfile.ZipFile(src, "r") as zf:
        total_size = sum(max(0, int(zi.file_size)) for zi in zf.infolist())
        if total_size > max_uncompressed:
            raise ValueError("DOCX archive exceeds safe uncompressed size limit.")
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid .docx file (missing word/document.xml).")

        font_family, font_size_pt, lang, style_map = _parse_docx_styles_meta(zf)
        num_map = _parse_docx_numbering(zf)
        img_rels, link_rels = _parse_docx_rels(zf)

        doc_root = ET.fromstring(zf.read("word/document.xml"))
        body = doc_root.find(_w_tag("body"))
        if body is None:
            raise ValueError("Invalid .docx file (missing document body).")

        base_half_pt = font_size_pt * 2
        detected_spacing = "normal"
        spacing_found = False
        blocks: list[dict[str, Any]] = []

        for child in body:
            if child.tag == _w_tag("tbl"):
                rows: list[list[str]] = []
                max_cols = 0
                for r_idx, tr in enumerate(child.findall(_w_tag("tr"))):
                    row_cells: list[str] = []
                    for tc in tr.findall(_w_tag("tc")):
                        cell_paras: list[str] = []
                        for cp in tc.findall(_w_tag("p")):
                            ch, pt = _extract_paragraph_runs(cp, link_rels, suppress_bold=(r_idx == 0))
                            if pt.strip():
                                cell_paras.append(ch.strip())
                        row_cells.append("<br>".join(cell_paras).strip())
                    if row_cells:
                        max_cols = max(max_cols, len(row_cells))
                        rows.append(row_cells)
                if rows and max_cols > 0:
                    norm_rows = [r + [""] * (max_cols - len(r)) for r in rows]
                    blocks.append({"id": _new_block_id(), "type": "table", "align": "left", "rows": norm_rows})
                continue

            if child.tag != _w_tag("p"):
                continue

            ppr = child.find(_w_tag("pPr"))
            jc_el = ppr.find(_w_tag("jc")) if ppr is not None else None
            align = _jc_to_align(jc_el.get(_w_tag("val")) if jc_el is not None else "left")

            if not spacing_found and ppr is not None:
                sp_el = ppr.find(_w_tag("spacing"))
                if sp_el is not None and sp_el.get(_w_tag("line")):
                    try:
                        detected_spacing = _line_val_to_spacing(int(sp_el.get(_w_tag("line")) or "276"))
                        spacing_found = True
                    except ValueError:
                        pass

            # Check for embedded drawing / image first (inline or floating anchor with side text)
            blip = child.find(f".//{_a_tag('blip')}")
            if blip is not None:
                embed_rid = blip.get(_r_tag("embed")) or ""
                media_zip_path = img_rels.get(embed_rid)
                if media_zip_path and media_zip_path in zf.namelist():
                    img_bytes = zf.read(media_zip_path)
                    ext = Path(media_zip_path).suffix.lower().lstrip(".")
                    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}.get(
                        ext, "image/png"
                    )
                    extent = child.find(f".//{_wp_tag('extent')}")
                    width_pct = 65
                    if extent is not None and extent.get("cx"):
                        try:
                            cx = int(extent.get("cx") or "0")
                            width_pct = max(20, min(100, int(round((cx / 5943600.0) * 100))))
                        except ValueError:
                            width_pct = 65
                    doc_pr = child.find(f".//{_wp_tag('docPr')}")
                    alt = (doc_pr.get("name") if doc_pr is not None else "") or Path(media_zip_path).name

                    img_align = align if align in ("left", "center", "right") else "center"
                    anchor = child.find(f".//{_wp_tag('anchor')}")
                    if anchor is not None:
                        pos_h = anchor.find(_wp_tag("positionH"))
                        align_el = pos_h.find(_wp_tag("align")) if pos_h is not None else None
                        if align_el is not None and (align_el.text or "").strip().lower() in ("left", "center", "right"):
                            img_align = (align_el.text or "").strip().lower()

                    side_html, side_plain = _extract_paragraph_runs(child, link_rels)
                    b64 = base64.b64encode(img_bytes).decode("ascii")
                    img_block: dict[str, Any] = {
                        "id": _new_block_id(),
                        "type": "image",
                        "align": img_align,
                        "textAlign": align,
                        "src": f"data:{mime};base64,{b64}",
                        "alt": alt,
                        "widthPct": width_pct,
                        "content": side_html if side_plain.strip() else "",
                    }
                    blocks.append(img_block)
                    continue

            # Determine paragraph block type
            btype = "paragraph"
            pstyle_el = ppr.find(_w_tag("pStyle")) if ppr is not None else None
            pstyle_id = (pstyle_el.get(_w_tag("val")) if pstyle_el is not None else "") or ""

            # Reattach centered image caption back onto the preceding image block for lossless round-trip
            if (
                pstyle_id.lower() in ("imagecaption", "caption")
                and blocks
                and blocks[-1].get("type") == "image"
                and blocks[-1].get("align") == "center"
                and not str(blocks[-1].get("content") or "").strip()
            ):
                cap_html, cap_plain = _extract_paragraph_runs(child, link_rels)
                if cap_plain.strip():
                    blocks[-1]["content"] = cap_html
                    blocks[-1]["textAlign"] = align
                    continue

            if pstyle_id in style_map:
                btype = style_map[pstyle_id]
            else:
                low_ps = pstyle_id.lower()
                if low_ps in ("heading1", "title", "ttulo1"):
                    btype = "h1"
                elif low_ps in ("heading2", "heading3", "ttulo2"):
                    btype = "h2"
                elif low_ps in ("subtitle", "subttulo"):
                    btype = "subtitle"
                elif "quote" in low_ps or "cita" in low_ps:
                    btype = "quote"

            # Native Word list via numPr
            num_pr = ppr.find(_w_tag("numPr")) if ppr is not None else None
            if num_pr is not None:
                nid_el = num_pr.find(_w_tag("numId"))
                nid = (nid_el.get(_w_tag("val")) if nid_el is not None else "") or ""
                btype = num_map.get(nid, "ul")

            # Quote border heuristic (TextoDocx quote export)
            if btype == "paragraph" and ppr is not None:
                pbdr = ppr.find(_w_tag("pBdr"))
                if pbdr is not None and pbdr.find(_w_tag("left")) is not None:
                    btype = "quote"

            # Inspect first non-empty run for language, heading size/color, or TextoDocx bullet/number prefix
            first_run = None
            for r_cand in child.findall(_w_tag("r")):
                t_cand = "".join(t.text or "" for t in r_cand.findall(_w_tag("t")))
                if t_cand.strip():
                    first_run = r_cand
                    break

            if first_run is not None:
                frpr = first_run.find(_w_tag("rPr"))
                if frpr is not None:
                    lg_el = frpr.find(_w_tag("lang"))
                    if lg_el is not None and lg_el.get(_w_tag("val")):
                        lang = "en" if str(lg_el.get(_w_tag("val"))).lower().startswith("en") else "es"
                    if btype == "paragraph":
                        sz_el = frpr.find(_w_tag("sz"))
                        col_el = frpr.find(_w_tag("color"))
                        r_sz = int(sz_el.get(_w_tag("val")) or str(base_half_pt)) if sz_el is not None else base_half_pt
                        r_col = (col_el.get(_w_tag("val")) if col_el is not None else "").upper()
                        r_bold = _bool_prop_enabled(frpr, "b")
                        if r_col == "1E3A8A" or (r_bold and r_sz >= base_half_pt + 10):
                            btype = "h1"
                        elif r_col == "1D4ED8" or (r_bold and r_sz >= base_half_pt + 5):
                            btype = "h2"
                        elif r_col == "334155" and r_sz >= base_half_pt + 4:
                            btype = "subtitle"

            # Check TextoDocx indented list convention (•  or 1. )
            ind_el = ppr.find(_w_tag("ind")) if ppr is not None else None
            ind_left = int(ind_el.get(_w_tag("left")) or "0") if (ind_el is not None and (ind_el.get(_w_tag("left")) or "").isdigit()) else 0
            suppress_b = btype in ("h1", "h2")
            suppress_i = btype == "quote"
            html_content, plain_text = _extract_paragraph_runs(
                child, link_rels, suppress_bold=suppress_b, suppress_italic=suppress_i
            )

            if btype == "paragraph" and ind_left >= 240:
                if _UL_PREFIX_RE.match(plain_text):
                    btype = "ul"
                    html_content = re.sub(r"^(?:<b>)?\s*[•●▪◦\-–—]\s+(?:</b>)?", "", html_content, count=1)
                elif _OL_PREFIX_RE.match(plain_text):
                    btype = "ol"
                    html_content = re.sub(r"^(?:<b>)?\s*\d+[.)]\s+(?:</b>)?", "", html_content, count=1)

            if btype in ("ul", "ol"):
                if blocks and blocks[-1]["type"] == btype and blocks[-1].get("align", "left") == align:
                    blocks[-1]["items"].append(html_content)
                else:
                    blocks.append({
                        "id": _new_block_id(),
                        "type": btype,
                        "align": align,
                        "items": [html_content],
                    })
            else:
                blocks.append({
                    "id": _new_block_id(),
                    "type": btype,
                    "align": align,
                    "content": html_content,
                })

    if not blocks:
        blocks = [{"id": _new_block_id(), "type": "paragraph", "align": "left", "content": ""}]

    return {
        "id": f"tdx_{uuid.uuid4().hex[:10]}",
        "title": src.stem,
        "lang": lang,
        "spacing": detected_spacing,
        "fontFamily": font_family if font_family in _SUPPORTED_FONTS.values() else "Arial",
        "fontSize": font_size_pt,
        "blocks": blocks,
    }


# ---------------------------------------------------------------------------
# PDF Renderer (US Letter 8.5" x 11", 1" margins)
# ---------------------------------------------------------------------------
_EM_DASH_SPACED_RE = re.compile(r"[ \t]*\u2014[ \t]*")


def _pdf_safe_text(text: str, unicode_capable: bool = False) -> str:
    s = (text or "").replace("\u00a0", " ")
    if unicode_capable:
        return s
    s = _EM_DASH_SPACED_RE.sub(" - ", s)
    return (
        s.replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2026", "...")
        .replace("\u20ac", "EUR")
    )


_BUILTIN_FAMILIES: dict[str, dict[str, str]] = {
    "helv": {
        "reg": "Helvetica",
        "bold": "Helvetica-Bold",
        "ital": "Helvetica-Oblique",
        "bi": "Helvetica-BoldOblique",
    },
    "tiro": {
        "reg": "Times-Roman",
        "bold": "Times-Bold",
        "ital": "Times-Italic",
        "bi": "Times-BoldItalic",
    },
}

_WINDOWS_TTF_SPECS: dict[str, dict[str, str]] = {
    "arial": {
        "reg": "arial.ttf",
        "bold": "arialbd.ttf",
        "ital": "ariali.ttf",
        "bi": "arialbi.ttf",
    },
    "calibri": {
        "reg": "calibri.ttf",
        "bold": "calibrib.ttf",
        "ital": "calibrii.ttf",
        "bi": "calibriz.ttf",
    },
    "georgia": {
        "reg": "georgia.ttf",
        "bold": "georgiab.ttf",
        "ital": "georgiai.ttf",
        "bi": "georgiaz.ttf",
    },
    "times new roman": {
        "reg": "times.ttf",
        "bold": "timesbd.ttf",
        "ital": "timesi.ttf",
        "bi": "timesbi.ttf",
    },
}

_REGISTERED_TTF_FAMILIES: dict[str, dict[str, str] | None] = {}


def _try_register_windows_ttf_family(fam_key: str) -> dict[str, str] | None:
    """Lazily register real Windows TrueType fonts (UTF-8 + € + — + •) with automatic fallback."""
    if fam_key in _REGISTERED_TTF_FAMILIES:
        return _REGISTERED_TTF_FAMILIES[fam_key]

    spec = _WINDOWS_TTF_SPECS.get(fam_key)
    if not spec:
        _REGISTERED_TTF_FAMILIES[fam_key] = None
        return None

    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if not fonts_dir.exists():
        _REGISTERED_TTF_FAMILIES[fam_key] = None
        return None

    tag = fam_key.replace(" ", "_")
    registered: dict[str, str] = {}
    try:
        for style, fname in spec.items():
            fpath = fonts_dir / fname
            if not fpath.is_file():
                _REGISTERED_TTF_FAMILIES[fam_key] = None
                return None
            rl_name = f"TdxTTF_{tag}_{style}"
            if rl_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(rl_name, str(fpath)))
            registered[style] = rl_name
    except Exception:
        _REGISTERED_TTF_FAMILIES[fam_key] = None
        return None

    _REGISTERED_TTF_FAMILIES[fam_key] = registered
    return registered


class _PdfFontSet:
    """TrueType Windows font set (Arial/Calibri/Georgia/Times New Roman) with ReportLab built-in fallback."""

    def __init__(self, family_name: str) -> None:
        fam_low = (family_name or "arial").strip().lower()
        canonical = "times new roman" if "times" in fam_low else (
            "georgia" if "georgia" in fam_low else ("calibri" if "calibri" in fam_low else "arial")
        )
        ttf_names = _try_register_windows_ttf_family(canonical)
        if ttf_names:
            self.font_names = dict(ttf_names)
            self.is_ttf = True
        else:
            builtin_key = "tiro" if canonical in ("georgia", "times new roman") else "helv"
            self.font_names = dict(_BUILTIN_FAMILIES[builtin_key])
            self.is_ttf = False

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
        return float(pdfmetrics.stringWidth(text, self.fontname(style), fontsize))


class _NumberedCanvas(rl_canvas.Canvas):
    """Canvas subclass that adds discreet centered page numbers when a document has 2 or more pages."""

    def __init__(self, *args: Any, footer_font: str = "Helvetica", footer_lang: str = "es", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._footer_font = footer_font
        self._footer_lang = "en" if str(footer_lang or "es").lower().startswith("en") else "es"

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        total = len(self._saved_page_states)
        for idx, state in enumerate(self._saved_page_states, start=1):
            self.__dict__.update(state)
            if total > 1:
                self._draw_page_footer(idx, total)
            super().showPage()
        super().save()

    def _draw_page_footer(self, page_num: int, total_pages: int) -> None:
        label = f"Page {page_num} of {total_pages}" if self._footer_lang == "en" else f"Página {page_num} de {total_pages}"
        self.saveState()
        self.setFillColorRGB(0.42, 0.48, 0.56)
        self.setFont(self._footer_font, 8.5)
        self.drawCentredString(self._pagesize[0] / 2.0, 34.0, label)
        self.restoreState()


def _wrap_styled_runs_pixels(
    runs: list[dict[str, Any]],
    fonts: _PdfFontSet,
    fontsize: float,
    max_width: float,
    base_color: tuple[float, float, float],
    force_bold: bool = False,
    force_italic: bool = False,
) -> list[tuple[list[dict[str, Any]], bool]]:
    """Wrap styled runs into (line_tokens, is_paragraph_end) tuples for true justification support."""
    tokens: list[dict[str, Any]] = []
    for run in runs:
        raw = _pdf_safe_text(str(run.get("text") or ""), unicode_capable=fonts.is_ttf)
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

    lines: list[tuple[list[dict[str, Any]], bool]] = []
    cur_line: list[dict[str, Any]] = []
    cur_w = 0.0

    for tok in tokens:
        if tok.get("newline"):
            lines.append((cur_line, True))
            cur_line = []
            cur_w = 0.0
            continue
        txt = tok["text"]
        if not cur_line and txt.isspace():
            continue
        w = fonts.measure(tok["style"], txt, fontsize)
        if cur_line and cur_w + w > max_width and not txt.isspace():
            lines.append((cur_line, False))
            cur_line = []
            cur_w = 0.0
        if not cur_line and w > max_width:
            chunk = ""
            for ch in txt:
                cw = fonts.measure(tok["style"], chunk + ch, fontsize)
                if chunk and cw > max_width:
                    lines.append(([{**tok, "text": chunk}], False))
                    chunk = ch
                else:
                    chunk += ch
            if chunk:
                cur_line = [{**tok, "text": chunk}]
                cur_w = fonts.measure(tok["style"], chunk, fontsize)
        else:
            cur_line.append(tok)
            cur_w += w

    lines.append((cur_line, True))
    return lines or [([], True)]


def _draw_styled_line(
    c: rl_canvas.Canvas,
    page_h: float,
    x0: float,
    x1: float,
    y_baseline: float,
    line_tokens: list[dict[str, Any]],
    fonts: _PdfFontSet,
    fontsize: float,
    align: str = "left",
    is_last_line: bool = True,
) -> None:
    if not line_tokens:
        return
    toks = list(line_tokens)
    while toks and toks[0]["text"].isspace():
        toks.pop(0)
    while toks and toks[-1]["text"].isspace():
        toks.pop()
    if not toks:
        return

    avail = max(1.0, x1 - x0)
    rl_base_y = page_h - y_baseline

    # True full justification for non-terminal lines with natural word spaces
    if align == "justify" and not is_last_line:
        space_indices = [i for i, tk in enumerate(toks) if tk["text"].isspace()]
        if space_indices:
            raw_widths = [fonts.measure(tk["style"], tk["text"], fontsize) for tk in toks]
            total_w = sum(raw_widths)
            extra = avail - total_w
            if 0.0 < extra <= avail * 0.48:
                extra_per_space = extra / len(space_indices)
                x = x0
                for idx, (tk, w) in enumerate(zip(toks, raw_widths)):
                    r, g, b = tk["color"]
                    if tk["text"].isspace():
                        adv = w + extra_per_space
                        if tk.get("underline"):
                            c.setStrokeColorRGB(r, g, b)
                            c.setLineWidth(0.65)
                            c.line(x, rl_base_y - 1.5, x + adv, rl_base_y - 1.5)
                        if tk.get("href"):
                            try:
                                c.linkURL(str(tk["href"]), (x, rl_base_y - 2.5, x + adv, rl_base_y + fontsize), relative=0)
                            except Exception:
                                pass
                        x += adv
                        continue
                    c.setFillColorRGB(r, g, b)
                    c.setFont(fonts.fontname(tk["style"]), fontsize)
                    c.drawString(x, rl_base_y, tk["text"])
                    if tk.get("underline") and tk["text"].strip():
                        c.setStrokeColorRGB(r, g, b)
                        c.setLineWidth(0.65)
                        c.line(x, rl_base_y - 1.5, x + w, rl_base_y - 1.5)
                    if tk.get("href") and tk["text"].strip():
                        try:
                            c.linkURL(str(tk["href"]), (x, rl_base_y - 2.5, x + w, rl_base_y + fontsize), relative=0)
                        except Exception:
                            pass
                    x += w
                return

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
    if align == "center":
        x = x0 + max(0.0, (avail - total_w) / 2.0)
    elif align == "right":
        x = max(x0, x1 - total_w)
    else:
        x = x0

    for tk, w in zip(merged, widths):
        r, g, b = tk["color"]
        c.setFillColorRGB(r, g, b)
        c.setFont(fonts.fontname(tk["style"]), fontsize)
        c.drawString(x, rl_base_y, tk["text"])
        if tk.get("underline") and tk["text"].strip():
            c.setStrokeColorRGB(r, g, b)
            c.setLineWidth(0.65)
            c.line(x, rl_base_y - 1.5, x + w, rl_base_y - 1.5)
        if tk.get("href") and tk["text"].strip():
            try:
                c.linkURL(
                    str(tk["href"]),
                    (x, rl_base_y - 2.5, x + w, rl_base_y + fontsize),
                    relative=0,
                )
            except Exception:
                pass
        x += w


def _estimate_next_block_min_height(
    blocks: list[Any],
    start_idx: int,
    max_w: float,
    body_fs: float,
    line_mult: float,
) -> float:
    """Estimate minimum height needed to keep a heading paired with the start of the following block."""
    for nxt in blocks[start_idx:]:
        if not isinstance(nxt, dict):
            continue
        ntype = str(nxt.get("type") or "paragraph")
        if ntype == "image":
            decoded = _decode_image_data_url(str(nxt.get("src") or ""))
            if not decoded:
                continue
            _, _, w_px, h_px = decoded
            raw_align = str(nxt.get("align") or "center")
            if raw_align not in ("left", "center", "right"):
                raw_align = "center"
            is_wrapped = raw_align in ("left", "right")
            max_pct = 75 if is_wrapped else 100
            width_pct = max(20, min(max_pct, int(nxt.get("widthPct") or (42 if is_wrapped else 65))))
            disp_w = max_w * (width_pct / 100.0)
            disp_h = min(460.0, disp_w * (h_px / max(1, w_px)))
            return min(disp_h + 18.0, 320.0)
        if ntype == "table":
            rows = nxt.get("rows") or []
            if rows:
                return 68.0
            continue
        if ntype in ("ul", "ol"):
            return body_fs * line_mult * 2.2 + 8.0
        if _strip_html(str(nxt.get("content") or "")).strip():
            return body_fs * line_mult * 2.2 + 8.0
    return 0.0


def _render_textodocx_pdf_to_canvas(doc_model: dict[str, Any], target: Any) -> None:
    """Core ReportLab PDF writer targeting either a file path string or an in-memory BytesIO stream."""
    spacing_key = str(doc_model.get("spacing") or "normal")
    font_family = str(doc_model.get("fontFamily") or "Arial")
    doc_lang = "en" if str(doc_model.get("lang") or "es").lower().startswith("en") else "es"
    fonts = _PdfFontSet(font_family)
    body_fs = float(max(9, min(24, int(doc_model.get("fontSize") or 11))))
    line_mult = {"compact": 1.25, "normal": 1.45, "relaxed": 1.7}.get(spacing_key, 1.45)
    blocks = doc_model.get("blocks") or []

    page_w, page_h = 612.0, 792.0
    margin_x = 72.0
    margin_y = 72.0
    max_w = page_w - 2 * margin_x

    c = _NumberedCanvas(
        target,
        pagesize=(page_w, page_h),
        pageCompression=1,
        footer_font=fonts.fontname("reg"),
        footer_lang=doc_lang,
    )
    c.setCreator("TextoDocx")
    page_num = 1
    y = margin_y

    def ensure_space(needed: float) -> bool:
        nonlocal page_num, y
        if y + needed > page_h - margin_y:
            c.showPage()
            page_num += 1
            y = margin_y
            return True
        return False

    for blk_idx, blk in enumerate(blocks):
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
            heading_h = len(styled_lines) * step + 10.0
            keep_next_h = _estimate_next_block_min_height(blocks, blk_idx + 1, max_w, body_fs, line_mult)
            usable_h = page_h - 2 * margin_y
            needed = heading_h + keep_next_h if (heading_h + keep_next_h) <= usable_h else heading_h
            ensure_space(needed)
            y += 4.0
            for sl, is_end in styled_lines:
                _draw_styled_line(c, page_h, margin_x, page_w - margin_x, y + fs, sl, fonts, fs, align, is_last_line=is_end)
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
            c.setStrokeColorRGB(0.15, 0.39, 0.92)
            c.setLineWidth(2.4)
            c.line(margin_x + 4, page_h - (y + 2), margin_x + 4, page_h - (y + block_h - 2))
            for sl, is_end in styled_lines:
                _draw_styled_line(c, page_h, margin_x + 14.0, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align, is_last_line=is_end)
                y += step
            y += 6.0
        elif btype in ("ul", "ol"):
            raw_items = blk.get("items")
            items = [str(x) for x in raw_items if _strip_html(str(x)).strip()] if isinstance(raw_items, list) else [
                ln.strip() for ln in _strip_html(content).splitlines() if ln.strip()
            ]
            step = body_fs * line_mult
            for idx, it in enumerate(items, start=1):
                prefix = f"{idx}." if btype == "ol" else "\u2022"
                runs = _parse_inline_runs(it)
                styled_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w - 24.0, (0.08, 0.12, 0.2))
                ensure_space(len(styled_lines) * step + 4.0)
                c.setFillColorRGB(0.15, 0.39, 0.92)
                c.setFont(fonts.fontname("bold"), body_fs)
                c.drawString(margin_x + 8, page_h - (y + body_fs), prefix)
                for sl, is_end in styled_lines:
                    _draw_styled_line(c, page_h, margin_x + 24.0, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align, is_last_line=is_end)
                    y += step
            y += 4.0
        elif btype == "table":
            rows = [r for r in (blk.get("rows") or []) if isinstance(r, list)]
            if rows:
                cols = max((len(r) for r in rows), default=1)
                col_widths = _compute_table_col_widths(rows, max_w)
                col_x = [margin_x]
                for cw in col_widths[:-1]:
                    col_x.append(col_x[-1] + cw)
                cell_fs = 9.5
                cell_step = 12.8
                base_col = (0.08, 0.12, 0.2)

                def prepare_table_row(row_vals: list[Any], is_header: bool) -> tuple[list[list[tuple[list[dict[str, Any]], bool]]], float]:
                    wrapped_cells: list[list[tuple[list[dict[str, Any]], bool]]] = []
                    for c_idx in range(cols):
                        raw_cell = str(row_vals[c_idx] if c_idx < len(row_vals) else "")
                        runs = _parse_inline_runs(raw_cell)
                        cw = col_widths[c_idx]
                        wrapped_cells.append(
                            _wrap_styled_runs_pixels(
                                runs,
                                fonts,
                                cell_fs,
                                max(24.0, cw - 10.0),
                                base_col,
                                force_bold=is_header,
                            )
                        )
                    max_lines = max((len(wc) for wc in wrapped_cells), default=1)
                    row_h = max(22.0, max_lines * cell_step + 8.0)
                    return wrapped_cells, row_h

                def draw_table_row(wrapped_cells: list[list[tuple[list[dict[str, Any]], bool]]], row_h: float, is_header: bool) -> None:
                    nonlocal y
                    for c_idx in range(cols):
                        cell_x0 = col_x[c_idx]
                        cw = col_widths[c_idx]
                        c.setStrokeColorRGB(0.78, 0.82, 0.88)
                        c.setLineWidth(0.6)
                        if is_header:
                            c.setFillColorRGB(0.94, 0.96, 1.0)
                            c.rect(cell_x0, page_h - (y + row_h), cw, row_h, stroke=1, fill=1)
                        else:
                            c.rect(cell_x0, page_h - (y + row_h), cw, row_h, stroke=1, fill=0)
                        cy = y + 4.0 + cell_fs
                        for sl, is_end in wrapped_cells[c_idx]:
                            _draw_styled_line(
                                c,
                                page_h,
                                cell_x0 + 5.0,
                                cell_x0 + cw - 5.0,
                                cy,
                                sl,
                                fonts,
                                cell_fs,
                                "left",
                                is_last_line=is_end,
                            )
                            cy += cell_step
                    y += row_h

                header_prepared = prepare_table_row(rows[0], is_header=True)
                for r_idx, row in enumerate(rows):
                    is_hdr = r_idx == 0
                    wrapped_cells, row_h = header_prepared if is_hdr else prepare_table_row(row, is_header=False)
                    if is_hdr and len(rows) > 1:
                        # Keep header together with at least the first body row
                        _, first_body_h = prepare_table_row(rows[1], is_header=False)
                        ensure_space(row_h + first_body_h + 4.0)
                        draw_table_row(wrapped_cells, row_h, is_header=True)
                    else:
                        crossed = ensure_space(row_h + 2.0)
                        if crossed and not is_hdr:
                            # Repeat header row automatically at top of continued page
                            draw_table_row(header_prepared[0], header_prepared[1], is_header=True)
                        draw_table_row(wrapped_cells, row_h, is_header=is_hdr)
                y += 8.0
        elif btype == "image":
            decoded = _decode_image_data_url(str(blk.get("src") or ""))
            if decoded:
                img_bytes, _, w_px, h_px = decoded
                raw_align = align if align in ("left", "center", "right") else "center"
                is_wrapped_side = raw_align in ("left", "right")
                max_pct = 75 if is_wrapped_side else 100
                width_pct = max(20, min(max_pct, int(blk.get("widthPct") or (42 if is_wrapped_side else 65))))
                disp_w = max_w * (width_pct / 100.0)
                disp_h = disp_w * (h_px / max(1, w_px))
                if disp_h > 460:
                    disp_h = 460
                    disp_w = disp_h * (w_px / max(1, h_px))

                side_plain = _strip_html(content).strip()
                text_align = str(blk.get("textAlign") or "left")

                # For centered images with a caption, keep image + caption together on the same page when they fit
                caption_lines: list[tuple[list[dict[str, Any]], bool]] = []
                caption_h = 0.0
                if not is_wrapped_side and side_plain:
                    runs = _parse_inline_runs(content)
                    caption_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w, (0.08, 0.12, 0.2))
                    caption_h = len(caption_lines) * (body_fs * line_mult) + 6.0

                usable_h = page_h - 2 * margin_y
                needed_img = disp_h + 12.0 + (caption_h if (disp_h + 12.0 + caption_h) <= usable_h else 0.0)
                ensure_space(needed_img)

                img_y0 = y
                img_y1 = y + disp_h
                x0 = margin_x + (
                    (max_w - disp_w) / 2.0
                    if raw_align == "center"
                    else (max_w - disp_w if raw_align == "right" else 0.0)
                )
                c.drawImage(
                    ImageReader(io.BytesIO(img_bytes)),
                    x0,
                    page_h - img_y1,
                    width=disp_w,
                    height=disp_h,
                    mask="auto",
                )

                if is_wrapped_side and side_plain:
                    gutter = 14.0
                    if raw_align == "left":
                        side_x0 = margin_x + disp_w + gutter
                        side_x1 = page_w - margin_x
                    else:
                        side_x0 = margin_x
                        side_x1 = page_w - margin_x - disp_w - gutter
                    side_w = max(48.0, side_x1 - side_x0)

                    runs = _parse_inline_runs(content)
                    tokens: list[dict[str, Any]] = []
                    base_col = (0.08, 0.12, 0.2)
                    for run in runs:
                        raw = _pdf_safe_text(str(run.get("text") or ""), unicode_capable=fonts.is_ttf)
                        b_flag = bool(run.get("bold"))
                        i_flag = bool(run.get("italic"))
                        u_flag = bool(run.get("underline")) or bool(run.get("href"))
                        href = run.get("href")
                        col = (0.11, 0.31, 0.85) if href else base_col
                        style = _PdfFontSet.style_key(b_flag, i_flag)
                        for seg_idx, seg in enumerate(raw.split("\n")):
                            if seg_idx > 0:
                                tokens.append({"newline": True})
                            for part in re.findall(r"\S+|\s+", seg):
                                tokens.append({
                                    "text": part,
                                    "style": style,
                                    "underline": u_flag,
                                    "href": href,
                                    "color": col,
                                })

                    step = body_fs * line_mult
                    img_page_num = page_num
                    cur_line: list[dict[str, Any]] = []
                    cur_w = 0.0

                    def _line_bounds() -> tuple[float, float, float]:
                        if page_num == img_page_num and y < img_y1 + 4.0:
                            return side_x0, side_x1, side_w
                        return margin_x, page_w - margin_x, max_w

                    def _flush_wrapped_line(is_last: bool = False) -> None:
                        nonlocal y, cur_line, cur_w
                        ensure_space(step + 2.0)
                        lx0, lx1, _ = _line_bounds()
                        _draw_styled_line(c, page_h, lx0, lx1, y + body_fs, cur_line, fonts, body_fs, text_align, is_last_line=is_last)
                        y += step
                        cur_line = []
                        cur_w = 0.0

                    for tok in tokens:
                        if tok.get("newline"):
                            _flush_wrapped_line(is_last=True)
                            continue
                        txt = tok["text"]
                        if not cur_line and txt.isspace():
                            continue
                        _, _, avail_w = _line_bounds()
                        tw = fonts.measure(tok["style"], txt, body_fs)
                        if cur_line and cur_w + tw > avail_w and not txt.isspace():
                            _flush_wrapped_line(is_last=False)
                            _, _, avail_w = _line_bounds()
                        if not cur_line and tw > avail_w:
                            chunk = ""
                            for ch in txt:
                                cw = fonts.measure(tok["style"], chunk + ch, body_fs)
                                if chunk and cw > avail_w:
                                    cur_line = [{**tok, "text": chunk}]
                                    _flush_wrapped_line(is_last=False)
                                    _, _, avail_w = _line_bounds()
                                    chunk = ch
                                else:
                                    chunk += ch
                            if chunk:
                                cur_line = [{**tok, "text": chunk}]
                                cur_w = fonts.measure(tok["style"], chunk, body_fs)
                        else:
                            cur_line.append(tok)
                            cur_w += tw

                    if cur_line:
                        _flush_wrapped_line(is_last=True)

                    if page_num == img_page_num:
                        y = max(y + 4.0, img_y1 + 10.0)
                    else:
                        y += 4.0
                else:
                    y = img_y1 + 10.0
                    if caption_lines:
                        step = body_fs * line_mult
                        for sl, is_end in caption_lines:
                            ensure_space(step + 2.0)
                            _draw_styled_line(c, page_h, margin_x, page_w - margin_x, y + body_fs, sl, fonts, body_fs, text_align, is_last_line=is_end)
                            y += step
                        y += 4.0
        else:
            runs = _parse_inline_runs(content)
            styled_lines = _wrap_styled_runs_pixels(runs, fonts, body_fs, max_w, (0.08, 0.12, 0.2))
            step = body_fs * line_mult
            for sl, is_end in styled_lines:
                ensure_space(step + 2.0)
                _draw_styled_line(c, page_h, margin_x, page_w - margin_x, y + body_fs, sl, fonts, body_fs, align, is_last_line=is_end)
                y += step
            y += 4.0

    c.save()


def generate_textodocx_pdf_bytes(doc_model: dict[str, Any]) -> bytes:
    """Render a TextoDocx structured document model into PDF bytes strictly in RAM (zero temp files)."""
    buf = io.BytesIO()
    _render_textodocx_pdf_to_canvas(doc_model or {}, buf)
    return buf.getvalue()


def generate_textodocx_pdf(doc_model: dict[str, Any], out_pdf: Path) -> Path:
    """Render a TextoDocx structured document model into US Letter (8.5x11\", 1\" margins) PDF via ReportLab."""
    out_pdf = Path(out_pdf)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    _render_textodocx_pdf_to_canvas(doc_model or {}, str(out_pdf))
    return out_pdf


# ---------------------------------------------------------------------------
# Offline PDF Viewer Renderer & Text Importer (pypdfium2 — Apache-2.0 / BSD)
# ---------------------------------------------------------------------------
def _render_pdfium_doc_page(
    doc: Any,
    page_index: int,
    scale: float,
    path_str: str,
    filename: str,
) -> dict[str, Any]:
    page_count = len(doc)
    if page_count <= 0:
        raise ValueError("PDF file contains no pages.")
    idx = max(0, min(page_count - 1, int(page_index or 0)))
    clamped_scale = max(0.6, min(3.0, float(scale or 1.5)))
    page = doc[idx]
    try:
        bitmap = page.render(scale=clamped_scale)
        try:
            pil_img = bitmap.to_pil()
            buf = io.BytesIO()
            pil_img.save(buf, format="PNG")
            img_w, img_h = pil_img.size
        finally:
            bitmap.close()

        tp = page.get_textpage()
        try:
            page_text = (tp.get_text_bounded() or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        finally:
            tp.close()
    finally:
        page.close()

    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "ok": True,
        "path": path_str,
        "filename": filename,
        "page_count": page_count,
        "page_index": idx,
        "width": int(img_w),
        "height": int(img_h),
        "image_src": f"data:image/png;base64,{b64}",
        "page_text": page_text,
    }


def render_textodocx_pdf_bytes_page(
    pdf_bytes: bytes,
    filename: str = "TextoDocx_Preview.pdf",
    page_index: int = 0,
    scale: float = 1.5,
) -> dict[str, Any]:
    """Render a single page from in-RAM PDF bytes into a PNG data URL (zero disk writes)."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        return _render_pdfium_doc_page(doc, page_index=page_index, scale=scale, path_str="", filename=filename)
    finally:
        doc.close()


def render_textodocx_pdf_page(
    pdf_path: Path,
    page_index: int = 0,
    scale: float = 1.5,
) -> dict[str, Any]:
    """Render a single page of a local PDF to a PNG data URL and extract its text."""
    import pypdfium2 as pdfium

    src = Path(pdf_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"PDF file not found: {src}")

    doc = pdfium.PdfDocument(str(src))
    try:
        return _render_pdfium_doc_page(
            doc,
            page_index=page_index,
            scale=scale,
            path_str=str(src.resolve()),
            filename=src.name,
        )
    finally:
        doc.close()


def import_textodocx_pdf(pdf_path: Path) -> dict[str, Any]:
    """Extract readable text from a local PDF into editable TextoDocx blocks."""
    import pypdfium2 as pdfium

    src = Path(pdf_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"PDF file not found: {src}")

    page_texts: list[str] = []
    doc = pdfium.PdfDocument(str(src))
    try:
        for i in range(len(doc)):
            page = doc[i]
            try:
                tp = page.get_textpage()
                try:
                    raw = (tp.get_text_bounded() or "").replace("\r\n", "\n").replace("\r", "\n")
                finally:
                    tp.close()
            finally:
                page.close()
            if raw.strip():
                page_texts.append(raw)
    finally:
        doc.close()

    blocks: list[dict[str, Any]] = []
    for p_txt in page_texts:
        raw_lines = [ln.rstrip() for ln in p_txt.split("\n")]
        para_buf: list[str] = []

        def flush_para() -> None:
            if not para_buf:
                return
            joined = " ".join(s.strip() for s in para_buf if s.strip()).strip()
            para_buf.clear()
            if joined:
                blocks.append({
                    "id": _new_block_id(),
                    "type": "paragraph",
                    "align": "left",
                    "content": html_escape(joined, quote=False),
                })

        for ln in raw_lines:
            stripped = ln.strip()
            if not stripped:
                flush_para()
                continue
            if _UL_PREFIX_RE.match(stripped):
                flush_para()
                item_txt = html_escape(_UL_PREFIX_RE.sub("", stripped, count=1).strip(), quote=False)
                if blocks and blocks[-1]["type"] == "ul":
                    blocks[-1]["items"].append(item_txt)
                else:
                    blocks.append({"id": _new_block_id(), "type": "ul", "align": "left", "items": [item_txt]})
                continue
            if _OL_PREFIX_RE.match(stripped):
                flush_para()
                item_txt = html_escape(_OL_PREFIX_RE.sub("", stripped, count=1).strip(), quote=False)
                if blocks and blocks[-1]["type"] == "ol":
                    blocks[-1]["items"].append(item_txt)
                else:
                    blocks.append({"id": _new_block_id(), "type": "ol", "align": "left", "items": [item_txt]})
                continue

            # Heuristic: short standalone first line without terminal punctuation -> heading
            if (
                not blocks
                and not para_buf
                and 3 <= len(stripped) <= 85
                and not stripped.endswith((".", ",", ";", ":"))
            ):
                blocks.append({
                    "id": _new_block_id(),
                    "type": "h1",
                    "align": "left",
                    "content": html_escape(stripped, quote=False),
                })
                continue

            para_buf.append(stripped)
            if stripped.endswith((".", "!", "?", ":")) and len(stripped) < 70:
                flush_para()

        flush_para()

    if not blocks:
        blocks = [{"id": _new_block_id(), "type": "paragraph", "align": "left", "content": ""}]

    return {
        "id": f"tdx_{uuid.uuid4().hex[:10]}",
        "title": src.stem,
        "lang": "es",
        "spacing": "normal",
        "fontFamily": "Arial",
        "fontSize": 11,
        "blocks": blocks,
    }


# ---------------------------------------------------------------------------
# Offline Bilingual ES / EN Spellchecker (Hunspell/Nuspell + Diacritic Engine)
# ---------------------------------------------------------------------------
_ENCHANT_DICTS: dict[str, Any] = {}
_ENCHANT_INIT_FAILED = False
_SPELL_CACHE: dict[str, Any] = {}
_WORD_SUGG_CACHE: dict[tuple[str, str], list[str]] = {}
_URL_EMAIL_RE = re.compile(r"(?:https?://\S+|www\.\S+|\S+@\S+\.\S+)", re.IGNORECASE)
_WORD_TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:['’][A-Za-z]+)?")
_ES_DIACRITIC_MAP: dict[str, tuple[str, ...]] = {
    "a": ("á",),
    "e": ("é",),
    "i": ("í",),
    "o": ("ó",),
    "u": ("ú", "ü"),
    "n": ("ñ",),
}
_COMMON_ALLOWLIST = {
    "irs", "ssn", "ein", "itin", "ptin", "agi", "magi", "cpa", "ctc", "actc",
    "eic", "eitc", "salt", "aptc", "ptc", "taxprep", "schedule", "form",
    "bóveda", "contribuyente", "contribuyentes", "reembolso", "retención",
    "retenciones", "deducción", "deducciones", "exención", "exenciones",
    "dependiente", "dependientes", "declaración", "declaraciones", "hipoteca",
    "hipotecarios", "prórroga", "prórrogas", "empleador", "empleadores",
    "asalariado", "routing", "withholding", "dependents", "taxpayer",
    "taxpayers", "itemize", "itemized", "refund", "overtime", "aca", "hsa",
    "ira", "roth", "vli",
    "pdf", "docx", "zip", "usd", "usa", "png", "jpg", "jpeg", "webp", "svg",
    "textodocx", "onlyoffice", "libreoffice", "webview", "microsoft", "windows",
    "macos", "linux", "github", "offline", "email", "online", "wifi", "app",
    "apps", "whatsapp", "excel", "powerpoint", "html", "css", "javascript",
    # Common Spanish & business vocabulary, prefixes, abbreviations & Latin honors
    "pingüino", "pingüinos", "entregable", "entregables", "portafolio", "currículum",
    "curriculum", "bilingüe", "bilingües", "facturación", "conciliación", "optimización",
    "multi", "post", "pre", "sub", "anti", "auto", "inter", "intra", "macro", "micro",
    "corp", "inc", "llc", "ltd", "ref", "tel", "ext", "sr", "sra", "srta", "dr", "dra",
    "lic", "ing", "prof", "núm", "pág", "págs", "etc", "aprox", "depto", "av", "blvd",
    "cta", "sla", "kpi", "kpis", "roi", "crm", "erp", "seo", "ux", "ui", "api", "sql",
    "cloud", "software", "hardware", "startup", "freelance", "cum", "laude", "magna", "summa",
    # Common Spanish inflected forms (extra safety for fallback mode)
    "verificó", "verificaron", "declaró", "presentó", "adjuntó", "guardó",
    "envió", "revisó", "confirmó", "actualizó", "calculó", "solicitó", "recibió",
    "organizó", "editó", "exportó", "importó", "archivó",
    # Common English contractions
    "don't", "doesn't", "didn't", "isn't", "aren't", "wasn't", "weren't",
    "haven't", "hasn't", "hadn't", "won't", "wouldn't", "can't", "couldn't",
    "shouldn't", "it's", "that's", "there's", "here's", "what's", "who's",
    "we've", "i've", "you've", "they've", "i'm", "you're", "we're", "they're",
    "i'll", "we'll", "you'll", "they'll", "he's", "she's", "let's",
}


def _strip_diacritics(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def _get_enchant_dict(lang: str) -> Any | None:
    """Load local offline Hunspell/Nuspell dictionary via pyenchant (ES or EN)."""
    global _ENCHANT_INIT_FAILED
    if _ENCHANT_INIT_FAILED:
        return None
    key = "en" if str(lang or "es").lower().startswith("en") else "es"
    if key in _ENCHANT_DICTS:
        return _ENCHANT_DICTS[key]

    try:
        dict_dir = get_dictionaries_dir()
        if dict_dir.exists():
            cur_dicpath = os.environ.get("DICPATH", "")
            parts = [p for p in cur_dicpath.split(os.pathsep) if p]
            if str(dict_dir) not in parts:
                os.environ["DICPATH"] = os.pathsep.join([str(dict_dir), *parts])

        import enchant

        candidates = ("en_US", "en") if key == "en" else ("es_ES", "es_ANY", "es")
        loaded = None
        for tag in candidates:
            if enchant.dict_exists(tag):
                loaded = enchant.Dict(tag)
                break
        if loaded is not None:
            for w in _COMMON_ALLOWLIST:
                try:
                    loaded.add_to_session(w)
                except Exception:
                    pass
            _ENCHANT_DICTS[key] = loaded
            return loaded
    except Exception:
        _ENCHANT_INIT_FAILED = True
    return None


def _get_spellchecker(lang: str) -> Any:
    key = "en" if str(lang or "es").lower().startswith("en") else "es"
    if key not in _SPELL_CACHE:
        from spellchecker import SpellChecker
        sc = SpellChecker(language=key)
        sc.word_frequency.load_words(_COMMON_ALLOWLIST)
        _SPELL_CACHE[key] = sc
    return _SPELL_CACHE[key]


def _spanish_diacritic_matches(word_low: str, check_fn: Any) -> list[str]:
    """Generate valid Spanish words obtained strictly by restoring accents (áéíóúü) or ñ."""
    matches: list[str] = []
    seen: set[str] = set()
    chars = list(word_low)
    n_positions: list[int] = []
    vowel_positions: list[int] = []

    for idx, ch in enumerate(chars):
        repls = _ES_DIACRITIC_MAP.get(ch)
        if not repls:
            continue
        if ch == "n":
            n_positions.append(idx)
        else:
            vowel_positions.append(idx)
        for rep in repls:
            cand = word_low[:idx] + rep + word_low[idx + 1 :]
            if cand != word_low and cand not in seen and check_fn(cand):
                seen.add(cand)
                matches.append(cand)

    # Also handle 2-diacritic restorations combining ñ + one accented vowel (e.g. "companias" -> "compañías")
    if n_positions and vowel_positions and len(word_low) <= 20:
        for ni in n_positions:
            with_tilde_n = word_low[:ni] + "ñ" + word_low[ni + 1 :]
            for vi in vowel_positions:
                for rep in _ES_DIACRITIC_MAP.get(chars[vi], ()):
                    cand = with_tilde_n[:vi] + rep + with_tilde_n[vi + 1 :]
                    if cand not in seen and check_fn(cand):
                        seen.add(cand)
                        matches.append(cand)

    return matches


def _suggest_words(use_lang: str, low: str, ench_dict: Any | None) -> list[str]:
    cache_key = (use_lang, low)
    cached = _WORD_SUGG_CACHE.get(cache_key)
    if cached is not None:
        return list(cached)

    if ench_dict is not None:
        raw_sugs = [s for s in (ench_dict.suggest(low) or []) if s and s.lower() != low]
        folded_low = _strip_diacritics(low)

        # Priority 1: Exact diacritic/tilde/ñ restorations (e.g. escribi -> escribí, nino -> niño)
        diacritic_first: list[str] = []
        seen_low: set[str] = {low}

        if use_lang == "es":
            for cand in _spanish_diacritic_matches(low, ench_dict.check):
                cl = cand.lower()
                if cl not in seen_low:
                    seen_low.add(cl)
                    diacritic_first.append(cand)

        for cand in raw_sugs:
            cl = cand.lower()
            if cl in seen_low:
                continue
            if _strip_diacritics(cl) == folded_low and " " not in cand and "-" not in cand:
                seen_low.add(cl)
                diacritic_first.append(cand)

        # Sort diacritic matches if multiple exist (e.g. envié vs envíe, habló vs hablo)
        # Prefer higher frequency in pyspellchecker if available, keeping natural order as tie-breaker
        if len(diacritic_first) > 1:
            try:
                sc_freq = _get_spellchecker(use_lang).word_frequency
                diacritic_first.sort(key=lambda w: sc_freq[w.lower()], reverse=True)
            except Exception:
                pass

        # Priority 2: Single-word morphological suggestions from Hunspell/Nuspell
        single_word: list[str] = []
        multi_word: list[str] = []
        for cand in raw_sugs:
            cl = cand.lower()
            if cl in seen_low:
                continue
            seen_low.add(cl)
            if " " in cand or "-" in cand:
                multi_word.append(cand)
            else:
                single_word.append(cand)

        final_sugs = (diacritic_first + single_word + multi_word)[:5]
        _WORD_SUGG_CACHE[cache_key] = final_sugs
        return list(final_sugs)

    # Graceful fallback to pyspellchecker if pyenchant is unavailable
    sc = _get_spellchecker(use_lang)
    ed1 = sc.known(sc.edit_distance_1(low))
    cands = list(ed1) if ed1 else (list(sc.candidates(low) or []) if len(low) <= 9 else [])
    ranked = sorted((c for c in cands if c != low), key=lambda x: sc.word_frequency[x], reverse=True)
    final_sugs = ranked[:5]
    _WORD_SUGG_CACHE[cache_key] = final_sugs
    return list(final_sugs)


def check_textodocx_spelling(
    doc_model: dict[str, Any],
    lang: str | None = None,
    ignored_words: list[str] | None = None,
) -> dict[str, Any]:
    """Check spelling offline in ES or EN across all TextoDocx blocks and return clear corrections."""
    use_lang = "en" if str(lang or (doc_model or {}).get("lang") or "es").lower().startswith("en") else "es"
    ench_dict = _get_enchant_dict(use_lang)
    sc_fallback = None if ench_dict is not None else _get_spellchecker(use_lang)
    ignored = {str(w).strip().lower() for w in (ignored_words or []) if str(w).strip()}

    blocks = (doc_model or {}).get("blocks") or []
    issues: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()

    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        blk_id = str(blk.get("id") or "")
        btype = str(blk.get("type") or "paragraph")
        if btype == "table":
            raw_txt = " ".join(_strip_html(str(c or "")) for row in (blk.get("rows") or []) if isinstance(row, list) for c in row)
        elif btype in ("ul", "ol") and isinstance(blk.get("items"), list):
            raw_txt = " ".join(_strip_html(str(it or "")) for it in blk["items"])
        else:
            raw_txt = _strip_html(str(blk.get("content") or ""))

        if not raw_txt.strip():
            continue

        cleaned_txt = _URL_EMAIL_RE.sub(" ", raw_txt)
        tokens = [tok for tok in _WORD_TOKEN_RE.findall(cleaned_txt) if len(tok) >= 2]
        if not tokens:
            continue
        checkable = [tok for tok in tokens if not (tok.isupper() and len(tok) <= 6)]
        low_map: dict[str, str] = {}
        for tok in checkable:
            low = tok.replace("\u2019", "'").lower()
            if low in ignored or low in _COMMON_ALLOWLIST:
                continue
            low_map.setdefault(low, tok)

        if not low_map:
            continue

        if ench_dict is not None:
            unknown_keys = [
                low
                for low, orig in low_map.items()
                if not (ench_dict.check(orig.replace("\u2019", "'")) or ench_dict.check(low))
            ]
        else:
            unknown_set = sc_fallback.unknown(list(low_map.keys())) if sc_fallback is not None else set()
            unknown_keys = [low for low in low_map if low in unknown_set]

        for low in unknown_keys:
            orig_word = low_map[low]
            pair_key = (blk_id, orig_word)
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            suggestions = _suggest_words(use_lang, low, ench_dict)
            if orig_word.isupper() and len(orig_word) > 1:
                suggestions = [s.upper() for s in suggestions]
            elif orig_word[0].isupper():
                suggestions = [s[0].upper() + s[1:] if s else s for s in suggestions]

            issues.append({
                "blockId": blk_id,
                "word": orig_word,
                "suggestions": suggestions,
            })
            if len(issues) >= 200:
                break
        if len(issues) >= 200:
            break

    return {"lang": use_lang, "issues": issues}
