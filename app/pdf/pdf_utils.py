"""Shared 100% offline PDF reading/rendering helpers built on pypdfium2 + pypdf (zero PyMuPDF)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pypdf
import pypdfium2 as pdfium


def _to_visual_topdown(
    left: float,
    bottom: float,
    right: float,
    top: float,
    vis_w: float,
    vis_h: float,
    rotation: int,
) -> tuple[float, float, float, float]:
    """Convert PDF bottom-up user-space rect into visual top-down (x0, y0, x1, y1)."""
    rot = int(rotation or 0) % 360
    if rot == 90:
        x0, y0, x1, y1 = bottom, left, top, right
    elif rot == 180:
        x0, y0, x1, y1 = vis_w - right, bottom, vis_w - left, top
    elif rot == 270:
        x0, y0, x1, y1 = vis_w - top, vis_h - right, vis_w - bottom, vis_h - left
    else:
        x0, y0, x1, y1 = left, vis_h - top, right, vis_h - bottom
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def extract_page_text_and_words(
    page: pdfium.PdfPage,
) -> tuple[str, list[tuple[float, float, float, float, str]], float, float]:
    """Return (plain_text, topdown_words, visual_width, visual_height) for a pypdfium2 page."""
    vis_w, vis_h = page.get_size()
    vis_w = max(1.0, float(vis_w))
    vis_h = max(1.0, float(vis_h))
    rot = int(page.get_rotation() or 0) % 360

    tp = page.get_textpage()
    try:
        n_chars = tp.count_chars()
        if n_chars <= 0:
            return "", [], vis_w, vis_h
        full_text = tp.get_text_range(0, n_chars) or ""
        plain_text = full_text.replace("\r\n", "\n").replace("\r", "\n")

        words: list[tuple[float, float, float, float, str]] = []
        use_len = min(n_chars, len(full_text))

        cur_chars: list[str] = []
        cur_box: list[float] | None = None

        def flush_word() -> None:
            nonlocal cur_chars, cur_box
            if cur_chars and cur_box is not None:
                tok = "".join(cur_chars).strip()
                if tok:
                    x0, y0, x1, y1 = _to_visual_topdown(
                        cur_box[0], cur_box[1], cur_box[2], cur_box[3], vis_w, vis_h, rot
                    )
                    if x1 > x0 and y1 > y0:
                        words.append((x0, y0, x1, y1, tok))
            cur_chars = []
            cur_box = None

        for i in range(use_len):
            ch = full_text[i]
            if ch.isspace() or ch == "\x00":
                flush_word()
                continue
            try:
                l, b, r, t = tp.get_charbox(i)
            except Exception:
                continue
            if r <= l and t <= b:
                cur_chars.append(ch)
                continue
            if cur_box is None:
                cur_box = [float(l), float(b), float(r), float(t)]
            else:
                # Split word if PDFium didn't insert a space across a large horizontal/vertical jump
                prev_h = max(4.0, cur_box[3] - cur_box[1])
                same_line = abs(((b + t) / 2.0) - ((cur_box[1] + cur_box[3]) / 2.0)) <= prev_h * 0.85
                if not same_line or (l - cur_box[2]) > prev_h * 0.45 or (cur_box[0] - r) > prev_h * 0.45:
                    flush_word()
                    cur_box = [float(l), float(b), float(r), float(t)]
                else:
                    if l < cur_box[0]:
                        cur_box[0] = float(l)
                    if b < cur_box[1]:
                        cur_box[1] = float(b)
                    if r > cur_box[2]:
                        cur_box[2] = float(r)
                    if t > cur_box[3]:
                        cur_box[3] = float(t)
            cur_chars.append(ch)
        flush_word()
        return plain_text, words, vis_w, vis_h
    finally:
        tp.close()


def extract_pdf_widgets_topdown(
    pdf_source: Path | bytes,
) -> list[list[tuple[float, float, float, float, str, bool]]]:
    """Extract filled AcroForm widgets per page via pypdf in visual top-down coordinates."""
    try:
        reader = (
            pypdf.PdfReader(io.BytesIO(pdf_source))
            if isinstance(pdf_source, (bytes, bytearray))
            else pypdf.PdfReader(str(pdf_source))
        )
    except Exception:
        return []

    per_page: list[list[tuple[float, float, float, float, str, bool]]] = []
    for page in reader.pages:
        out: list[tuple[float, float, float, float, str, bool]] = []
        mb = page.mediabox
        pw = max(1.0, float(mb.width))
        ph = max(1.0, float(mb.height))
        rot = int(page.get("/Rotate") or 0) % 360
        vis_w, vis_h = (ph, pw) if rot in (90, 270) else (pw, ph)

        annots = page.annotations or []
        for annot_ref in annots:
            try:
                annot = annot_ref.get_object()
                if str(annot.get("/Subtype") or "") != "/Widget":
                    continue
                val_obj = annot.get("/V")
                ft_obj = annot.get("/FT")
                parent_ref = annot.get("/Parent")
                if val_obj is None and parent_ref is not None:
                    parent = parent_ref.get_object()
                    val_obj = parent.get("/V")
                    if ft_obj is None:
                        ft_obj = parent.get("/FT")
                if val_obj is None:
                    continue
                val = str(val_obj).strip()
                if val.startswith("/"):
                    val = val[1:]
                if not val:
                    continue
                if str(ft_obj or "") == "/Btn" and val.lower() in ("off", "no", "false", "0"):
                    continue
                rect = annot.get("/Rect")
                if not rect or len(rect) != 4:
                    continue
                rl, rb, rr, rt = (float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]))
                x0, y0, x1, y1 = _to_visual_topdown(rl, rb, rr, rt, vis_w, vis_h, rot)
                lines = [ln.strip() for ln in val.splitlines() if ln.strip()]
                if not lines:
                    continue
                step_y = max(8.0, (y1 - y0) / max(1, len(lines)))
                for idx, ln in enumerate(lines):
                    ly0 = y0 + idx * step_y
                    ly1 = min(y1, ly0 + step_y)
                    out.append((x0, ly0, x1, ly1, ln, True))
            except Exception:
                continue
        per_page.append(out)
    return per_page


def render_pdf_page_png_and_boxes(
    raw_pdf_bytes: bytes,
    page_index: int = 0,
    scale: float = 1.5,
) -> tuple[int, int, bytes, list[tuple[float, float, float, float, float, str]]]:
    """Render a PDF page to PNG bytes and normalized selectable text boxes using pypdfium2."""
    clamped_scale = max(0.6, min(3.0, float(scale or 1.5)))
    doc = pdfium.PdfDocument(raw_pdf_bytes)
    try:
        page_count = max(1, len(doc))
        safe_idx = max(0, min(int(page_index or 0), page_count - 1))
        page = doc[safe_idx]
        try:
            bitmap = page.render(scale=clamped_scale)
            try:
                pil_img = bitmap.to_pil()
                buf = io.BytesIO()
                pil_img.save(buf, format="PNG")
                png_bytes = buf.getvalue()
            finally:
                bitmap.close()

            _, raw_words, pw, ph = extract_page_text_and_words(page)
            raw_words.sort(key=lambda it: (round(it[1] / 3.0), it[0]))
            text_boxes = [
                (
                    round((x0 / pw) * 100.0, 3),
                    round((y0 / ph) * 100.0, 3),
                    round(((x1 - x0) / pw) * 100.0, 3),
                    round(((y1 - y0) / ph) * 100.0, 3),
                    round(((y1 - y0) / pw) * 84.0, 3),
                    txt,
                )
                for (x0, y0, x1, y1, txt) in raw_words
            ]
        finally:
            page.close()
    finally:
        doc.close()

    return page_count, safe_idx, png_bytes, text_boxes
