"""PyMuPDF-free PDF creation and inspection helpers for automated tests."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Iterable, Sequence

import pypdf
import pypdfium2 as pdfium
from reportlab.pdfgen import canvas as rl_canvas


def make_text_pdf(
    path: Path | str,
    pages_text: str | Sequence[str],
    width: float = 612.0,
    height: float = 792.0,
    x: float = 40.0,
    y_top: float = 60.0,
    fontsize: float = 11.0,
) -> Path:
    """Create a simple digital PDF from one or more page strings using ReportLab."""
    dest = Path(path)
    pages = [pages_text] if isinstance(pages_text, str) else list(pages_text)
    c = rl_canvas.Canvas(str(dest), pagesize=(width, height))
    leading = max(fontsize * 1.35, 13.0)
    for idx, text in enumerate(pages):
        if idx > 0:
            c.showPage()
        c.setFont("Helvetica", fontsize)
        y = height - y_top
        for line in (text or "").splitlines():
            c.drawString(x, y, line)
            y -= leading
    c.save()
    return dest


def make_positioned_pdf(
    path: Path | str,
    items: Iterable[tuple[float, float, str, float]],
    width: float = 612.0,
    height: float = 792.0,
    rotate: int = 0,
) -> Path:
    """Create a PDF with top-down (x, y_top, text, fontsize) placements and optional rotation."""
    return make_multipage_positioned_pdf(path, [list(items)], width=width, height=height, rotate=rotate)


def make_multipage_positioned_pdf(
    path: Path | str,
    pages_items: Sequence[Iterable[tuple[float, float, str, float]]],
    width: float = 612.0,
    height: float = 792.0,
    rotate: int = 0,
) -> Path:
    """Create a multi-page PDF with top-down (x, y_top, text, fontsize) placements."""
    dest = Path(path)
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(width, height))
    for p_idx, items in enumerate(pages_items):
        if p_idx > 0:
            c.showPage()
        for x, y_top, text, fontsize in items:
            c.setFont("Helvetica", fontsize)
            y = height - y_top
            leading = max(fontsize * 1.35, 12.0)
            for line in (text or "").splitlines():
                c.drawString(x, y, line)
                y -= leading
    c.save()
    buf.seek(0)
    if rotate % 360 != 0:
        reader = pypdf.PdfReader(buf)
        writer = pypdf.PdfWriter()
        for src_pg in reader.pages:
            pg = writer.add_page(src_pg)
            pg.rotate(rotate)
        with open(dest, "wb") as f:
            writer.write(f)
    else:
        dest.write_bytes(buf.getvalue())
    return dest


def make_acroform_pdf(
    path: Path | str,
    text_items: Iterable[tuple[float, float, str, float]],
    fields: Iterable[tuple[str, tuple[float, float, float, float], str]],
    width: float = 612.0,
    height: float = 792.0,
) -> Path:
    """Create a PDF containing static text plus real AcroForm text /Widget fields."""
    dest = Path(path)
    c = rl_canvas.Canvas(str(dest), pagesize=(width, height))
    for x, y_top, text, fontsize in text_items:
        c.setFont("Helvetica", fontsize)
        c.drawString(x, height - y_top, text)
    for name, (x0, y0, x1, y1), value in fields:
        c.acroForm.textfield(
            name=name,
            value=value,
            x=x0,
            y=height - y1,
            width=max(4.0, x1 - x0),
            height=max(8.0, y1 - y0),
            fontName="Helvetica",
            fontSize=10,
            borderWidth=0,
        )
    c.save()
    return dest


def read_pdf_pages_text(path: Path | str) -> list[str]:
    """Extract text per page via pypdfium2."""
    doc = pdfium.PdfDocument(str(path))
    texts: list[str] = []
    try:
        for idx in range(len(doc)):
            page = doc[idx]
            tp = page.get_textpage()
            try:
                n = tp.count_chars()
                texts.append(tp.get_text_range(0, n) if n > 0 else "")
            finally:
                tp.close()
                page.close()
    finally:
        doc.close()
    return texts


def pdf_page_count(path: Path | str) -> int:
    doc = pdfium.PdfDocument(str(path))
    try:
        return len(doc)
    finally:
        doc.close()


def pdf_widget_count(path: Path | str) -> int:
    reader = pypdf.PdfReader(str(path))
    total = 0
    for pg in reader.pages:
        for ref in (pg.annotations or []):
            try:
                ann = ref.get_object()
                if str(ann.get("/Subtype") or "") == "/Widget":
                    total += 1
            except Exception:
                continue
    return total


def pdf_page_links(path: Path | str, page_index: int = 0) -> list[str]:
    reader = pypdf.PdfReader(str(path))
    pg = reader.pages[page_index]
    links: list[str] = []
    for ref in (pg.annotations or []):
        try:
            ann = ref.get_object()
            if str(ann.get("/Subtype") or "") != "/Link":
                continue
            action = ann.get("/A")
            if action is not None:
                action_obj = action.get_object() if hasattr(action, "get_object") else action
                uri = action_obj.get("/URI")
                if uri:
                    links.append(str(uri))
        except Exception:
            continue
    return links


def pdf_page_fonts(path: Path | str, page_index: int = 0) -> set[str]:
    reader = pypdf.PdfReader(str(path))
    pg = reader.pages[page_index]
    fonts: set[str] = set()
    res = pg.get("/Resources")
    if res is None:
        return fonts
    res_obj = res.get_object() if hasattr(res, "get_object") else res
    font_dict = res_obj.get("/Font")
    if font_dict is None:
        return fonts
    font_dict = font_dict.get_object() if hasattr(font_dict, "get_object") else font_dict
    for _k, v in font_dict.items():
        try:
            fobj = v.get_object() if hasattr(v, "get_object") else v
            bf = fobj.get("/BaseFont")
            if bf:
                fonts.add(str(bf).lstrip("/"))
        except Exception:
            continue
    return fonts


def pdf_page_min_char_x(path: Path | str, page_index: int = 0) -> float:
    doc = pdfium.PdfDocument(str(path))
    try:
        page = doc[page_index]
        tp = page.get_textpage()
        try:
            n = tp.count_chars()
            text = tp.get_text_range(0, n) if n > 0 else ""
            xs: list[float] = []
            for i, ch in enumerate(text):
                if ch.isspace():
                    continue
                left, _bottom, right, _top = tp.get_charbox(i)
                if right > left:
                    xs.append(float(left))
            return min(xs) if xs else 0.0
        finally:
            tp.close()
            page.close()
    finally:
        doc.close()


def pdf_page_image_count(path: Path | str, page_index: int = 0) -> int:
    reader = pypdf.PdfReader(str(path))
    return len(reader.pages[page_index].images)
