"""100% offline parser for digital IRS tax PDFs (W-2, 1099-INT/DIV/R/NEC/MISC/K, SSA-1099, 1098, 1095-A/B/C).

Supports:
1. Direct digital PDF text & coordinate parsing via PyMuPDF (no external subprocesses).
2. Graceful fallback (`needs_manual_review`) when a PDF has no selectable digital text.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf


SUPPORTED_DOC_TYPES = (
    "W-2",
    "W-2G",
    "1099-INT",
    "1099-DIV",
    "1099-R",
    "1099-NEC",
    "1099-MISC",
    "1099-K",
    "1099-B",
    "1099-DA",
    "1099-G",
    "1099-SA",
    "SSA-1099",
    "1098",
    "1098-VLI",
    "1098-E",
    "1098-T",
    "1095-A",
    "1095-B",
    "1095-C",
    "OTHER",
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


@dataclass
class ParsedDocumentResult:
    detected_type: str
    parse_status: str  # "parsed" | "ocr_parsed" | "needs_manual_review"
    confidence: float
    raw_text_preview: str
    extracted_fields: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_pdf_widgets(page: pymupdf.Page) -> list[tuple[float, float, float, float, str, bool]]:
    """Return filled AcroForm widget tokens as (x0, y0, x1, y1, text, is_widget)."""
    out: list[tuple[float, float, float, float, str, bool]] = []
    try:
        widgets = list(page.widgets() or [])
    except Exception:
        widgets = []
    for w in widgets:
        val = str(getattr(w, "field_value", "") or "").strip()
        if not val:
            continue
        ftype = str(getattr(w, "field_type_string", "") or "")
        if ftype == "CheckBox" and val.lower() in ("off", "no", "false", "0"):
            continue
        r = w.rect
        lines = [ln.strip() for ln in val.splitlines() if ln.strip()]
        if not lines:
            continue
        step_y = max(8.0, (r.y1 - r.y0) / max(1, len(lines)))
        for idx, ln in enumerate(lines):
            ly0 = r.y0 + idx * step_y
            ly1 = min(r.y1, ly0 + step_y)
            out.append((r.x0, ly0, r.x1, ly1, ln, True))
    return out


def _norm_tok(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _extract_pdf_page_layout(
    page: pymupdf.Page,
    textpage: Optional[pymupdf.TextPage] = None,
) -> tuple[list[tuple[float, float, float, float, str]], list[tuple[float, float, float, float, str, bool]]]:
    """Return (raw_words, merged_spans_and_widgets) for a PDF page."""
    raw_words = [
        (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
        for w in (page.get_text("words", textpage=textpage) or [])
    ]
    words = sorted(raw_words, key=lambda item: (item[1], item[0]))
    rows: list[list[tuple[float, float, float, float, str]]] = []
    for w in words:
        if not rows or abs(w[1] - rows[-1][0][1]) > 4.0:
            rows.append([w])
        else:
            rows[-1].append(w)

    spans: list[tuple[float, float, float, float, str, bool]] = []
    for row in rows:
        row.sort(key=lambda item: item[0])
        cur: list[Any] = []
        for x0, y0, x1, y1, txt in row:
            if not cur:
                cur = [x0, y0, x1, y1, txt]
                continue
            prev_h = max(6.0, cur[3] - cur[1])
            gap = x0 - cur[2]
            small_gap = (-1.5 <= gap <= max(6.5, prev_h * 0.65))
            if small_gap:
                cur[2] = max(cur[2], x1)
                cur[3] = max(cur[3], y1)
                cur[4] = f"{cur[4]} {txt}"
            else:
                spans.append((cur[0], cur[1], cur[2], cur[3], cur[4], False))
                cur = [x0, y0, x1, y1, txt]
        if cur:
            spans.append((cur[0], cur[1], cur[2], cur[3], cur[4], False))
    spans.extend(_extract_pdf_widgets(page))
    return raw_words, spans


def _extract_text_from_file(
    path: Path,
) -> tuple[str, bool, list[tuple[list[tuple[float, float, float, float, str]], list[tuple[float, float, float, float, str, bool]]]]]:
    """Return (text, used_ocr, per_page_layouts)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        doc = pymupdf.open(path)
        text_parts = []
        pages_layouts = []
        for page in doc:
            tp = page.get_textpage()
            t = page.get_text("text", textpage=tp).strip()
            rows, spans = _extract_pdf_page_layout(page, textpage=tp)
            pages_layouts.append((rows, spans))
            widget_vals = [sp[4] for sp in spans if sp[5]]
            if t or widget_vals:
                chunk = "\n".join([p for p in (t, "\n".join(widget_vals)) if p])
                text_parts.append(chunk)
        combined = "\n".join(text_parts).strip()
        doc.close()
        if len(combined) >= 40:
            return combined, False, pages_layouts
        return "", False, []

    if ext in {".txt", ".csv"}:
        return path.read_text(encoding="utf-8", errors="ignore"), False, []

    return "", False, []


def _detect_form_type(text: str, hint_type: Optional[str] = None) -> str:
    if hint_type and hint_type.upper() in SUPPORTED_DOC_TYPES and hint_type.upper() != "OTHER":
        return hint_type.upper()
    up = text.upper()
    if "SSA-1099" in up or "SOCIAL SECURITY BENEFIT STATEMENT" in up:
        return "SSA-1099"
    if "1095-A" in up or "HEALTH INSURANCE MARKETPLACE STATEMENT" in up:
        return "1095-A"
    if "1095-C" in up or "EMPLOYER-PROVIDED HEALTH INSURANCE OFFER" in up:
        return "1095-C"
    if "1095-B" in up or ("HEALTH COVERAGE" in up and "1095" in up):
        return "1095-B"
    if "1098-VLI" in up or "VEHICLE LOAN INTEREST" in up:
        return "1098-VLI"
    if "1098-E" in up or "STUDENT LOAN INTEREST STATEMENT" in up:
        return "1098-E"
    if "1098-T" in up or "TUITION STATEMENT" in up:
        return "1098-T"
    if (
        "FORM 1098" in up
        or "MORTGAGE INTEREST STATEMENT" in up
        or "MORTGAGE INTEREST RECEIVED FROM PAYER" in up
    ):
        return "1098"
    if "1099-NEC" in up or "NONEMPLOYEE COMPENSATION" in up:
        return "1099-NEC"
    if "1099-DA" in up or "DIGITAL ASSET PROCEEDS" in up:
        return "1099-DA"
    if "1099-B" in up or "PROCEEDS FROM BROKER" in up or "BARTER EXCHANGE TRANSACTIONS" in up:
        return "1099-B"
    if "1099-G" in up or "CERTAIN GOVERNMENT PAYMENTS" in up:
        return "1099-G"
    if "1099-SA" in up or "DISTRIBUTIONS FROM AN HSA" in up:
        return "1099-SA"
    if "1099-DIV" in up or "DIVIDENDS AND DISTRIBUTIONS" in up:
        return "1099-DIV"
    if "1099-INT" in up or "INTEREST INCOME" in up:
        return "1099-INT"
    if "1099-R" in up or "DISTRIBUTIONS FROM PENSIONS" in up:
        return "1099-R"
    if "1099-MISC" in up or "MISCELLANEOUS INFORMATION" in up:
        return "1099-MISC"
    if "1099-K" in up or "PAYMENT CARD AND THIRD PARTY" in up:
        return "1099-K"
    if "W-2G" in up or "CERTAIN GAMBLING WINNINGS" in up:
        return "W-2G"
    if "FORM W-2" in up or "WAGE AND TAX STATEMENT" in up or re.search(r"WAGES,\s*TIPS,\s*OTHER", up) or ("SOCIAL SECURITY WAGES" in up and "MEDICARE WAGES" in up):
        return "W-2"
    return "OTHER"


def classify_pdf_type_fast(path: Path, hint_type: Optional[str] = None) -> str:
    """Lightweight form-type tagger for manual reference PDFs (no OCR, no field extraction)."""
    if hint_type and hint_type.upper() in SUPPORTED_DOC_TYPES and hint_type.upper() != "OTHER":
        return hint_type.upper()
    if path.suffix.lower() == ".pdf" and path.exists():
        try:
            doc = pymupdf.open(path)
            txt = doc[0].get_text("text") if len(doc) > 0 else ""
            doc.close()
            detected = _detect_form_type(txt)
            if detected != "OTHER":
                return detected
        except Exception:
            pass
    stem_up = re.sub(r"[^A-Z0-9]+", "", path.stem.upper())
    for cand in (
        "1098VLI",
        "1098E",
        "1098T",
        "1095A",
        "1095B",
        "1095C",
        "1099NEC",
        "1099MISC",
        "1099DIV",
        "1099INT",
        "1099R",
        "1099K",
        "1099DA",
        "1099B",
        "1099G",
        "1099SA",
        "SSA1099",
        "1098",
        "W2G",
        "W2",
    ):
        if cand in stem_up:
            mapping = {
                "1098VLI": "1098-VLI",
                "1098E": "1098-E",
                "1098T": "1098-T",
                "1095A": "1095-A",
                "1095B": "1095-B",
                "1095C": "1095-C",
                "1099NEC": "1099-NEC",
                "1099MISC": "1099-MISC",
                "1099DIV": "1099-DIV",
                "1099INT": "1099-INT",
                "1099R": "1099-R",
                "1099K": "1099-K",
                "1099DA": "1099-DA",
                "1099B": "1099-B",
                "1099G": "1099-G",
                "1099SA": "1099-SA",
                "SSA1099": "SSA-1099",
                "1098": "1098",
                "W2G": "W-2G",
                "W2": "W-2",
            }
            return mapping[cand]
    return "OTHER"


_CAPTION_TAIL_RE = re.compile(
    r"^\s+(?:Wages|Federal|Social|Medicare|Dependent|Nonqualified|Interest|Ordinary|Qualified|Capital|"
    r"Foreign|Tax-?exempt|Gross|Taxable|Distribution|Nonemployee|Early|Mortgage|Points|Refund|"
    r"Outstanding|Property|Real\s+estate|Origination|Marketplace|Policy|Monthly|Annual|Vehicle|"
    r"Control|Employer|Employee|Box|State|Local|Other)\b",
    re.IGNORECASE,
)


def _find_money_after(patterns: list[str], text: str) -> Optional[float]:
    money_re = r"([\$]?)\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)(?![\d.,])(?!\s*%)"
    for pat in patterns:
        for m in re.finditer(pat + r"([^\d\n]{0,35})" + money_re, text, re.IGNORECASE | re.DOTALL):
            gap = m.group(1)
            currency_sym = m.group(2)
            raw = m.group(3).replace(",", "")
            tail = text[m.end() : m.end() + 45]
            if not currency_sym and "." not in raw and len(raw) <= 2 and _CAPTION_TAIL_RE.match(tail):
                continue
            if re.search(r"\b(?:box|line|item)\s*$", gap, re.IGNORECASE) and "." not in raw and len(raw) <= 2:
                continue
            if not currency_sym and "." not in raw and raw.isdigit() and 1 <= int(raw) <= 20:
                continue
            try:
                return float(raw)
            except ValueError:
                continue
    return None


def _find_ein_or_tin(text: str) -> str:
    m = re.search(r"\b(\d{2}-\d{7})\b", text)
    return m.group(1) if m else ""


def _is_w2_boilerplate(cand: str) -> bool:
    low = cand.lower().strip()
    if not low:
        return True
    if re.match(r"^(?:\d|(?:[a-f]\s+(?:control|employer|employee)|box|omb|form)\b)", low, re.I):
        return True
    if re.match(r"^\d{2}-\d{7}$", cand.strip()):
        return True
    return any(
        k in low
        for k in (
            "control number",
            "zip code",
            "street address",
            "city or town",
            "employee's",
            "employees",
            "employer's",
            "employers name",
            "last name",
            "first name",
            "suff.",
            "see instructions",
            "department of the treasury",
            "omb no",
        )
    )


_BOX_PREFIX_TOKS = {"1", "2", "3", "4", "5", "6", "7", "8", "10", "11", "12a", "13", "14", "18", "c", "d", "e"}


def _find_word_phrase_hits(
    raw_words: list[tuple[float, float, float, float, str]],
    phrase_words: tuple[str, ...],
    y_min: float = -1e9,
    y_max: float = 1e9,
    x_min: float = -1e9,
    x_max: float = 1e9,
) -> list[tuple[float, float, float, float, str, bool]]:
    """Find bounding boxes of consecutive words along each anchor's own baseline (immune to row-drift or merged tokens)."""
    target_joined = "".join(_norm_tok(p) for p in phrase_words)
    first_tok = _norm_tok(phrase_words[0])
    hits: list[tuple[float, float, float, float, str, bool]] = []
    seen_pos: set[tuple[int, int]] = set()
    for w0 in raw_words:
        if not (y_min <= w0[1] <= y_max and x_min <= w0[0] <= x_max):
            continue
        n0 = _norm_tok(w0[4])
        if not n0 or (n0 != first_tok and not n0.startswith(first_tok) and first_tok not in n0):
            continue
        yc0 = 0.5 * (w0[1] + w0[3])
        # Collect words on w0's own visual baseline (within +-5pt vertically) starting slightly left (for box prefix like "1")
        line_words = sorted(
            [w for w in raw_words if abs(0.5 * (w[1] + w[3]) - yc0) <= 5.0 and w[0] >= w0[0] - 28.0],
            key=lambda w: w[0],
        )
        idx0 = next((idx for idx, lw in enumerate(line_words) if lw is w0), -1)
        if idx0 < 0:
            continue
        joined = ""
        x1_end = w0[2]
        y0_box, y1_box = w0[1], w0[3]
        matched_end = -1
        for j in range(idx0, min(len(line_words), idx0 + len(phrase_words) + 4)):
            lw = line_words[j]
            if j > idx0 and (lw[0] - line_words[j - 1][2]) > 26.0:
                break
            nt = _norm_tok(lw[4])
            if not nt:
                continue
            joined += nt
            x1_end = max(x1_end, lw[2])
            y0_box = min(y0_box, lw[1])
            y1_box = max(y1_box, lw[3])
            if joined == target_joined or joined.endswith(target_joined) or target_joined in joined:
                matched_end = j
                break
            if len(joined) > len(target_joined) + 6:
                break
        if matched_end < 0:
            continue
        x0_box = w0[0]
        if idx0 > 0 and _norm_tok(line_words[idx0 - 1][4]) in _BOX_PREFIX_TOKS and (w0[0] - line_words[idx0 - 1][2]) <= 26.0:
            x0_box = line_words[idx0 - 1][0]
        pos_key = (round(x0_box / 2.0), round(y0_box / 2.0))
        if pos_key in seen_pos:
            continue
        seen_pos.add(pos_key)
        txt = " ".join(line_words[k][4] for k in range(idx0, matched_end + 1))
        hits.append((x0_box, y0_box, x1_end, y1_box, txt, False))
    hits.sort(key=lambda sp: (sp[1], sp[0]))
    return hits


def _find_word_phrase(
    raw_words: list[tuple[float, float, float, float, str]],
    phrase_words: tuple[str, ...],
    y_min: float = -1e9,
    y_max: float = 1e9,
    x_min: float = -1e9,
    x_max: float = 1e9,
) -> Optional[tuple[float, float, float, float, str, bool]]:
    hits = _find_word_phrase_hits(raw_words, phrase_words, y_min, y_max, x_min, x_max)
    return hits[0] if hits else None


def _extract_box_money_spatial(
    spans: list[tuple[float, float, float, float, str, bool]],
    anchor: tuple[float, float, float, float, str, bool],
    rx0: float,
    rx1: float,
    ry1: float,
) -> Optional[float]:
    ry0 = anchor[1] - 3.0
    cands: list[tuple[int, float, float]] = []
    money_tok = re.compile(r"^[\$]?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)$")
    inline_money = re.compile(r"[\$]?\s*([0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}|[0-9]+\.[0-9]{2}|[0-9]{1,3}(?:,[0-9]{3})+)$")
    for sp in spans:
        cx = 0.5 * (sp[0] + sp[2])
        cy = 0.5 * (sp[1] + sp[3])
        if not (rx0 <= cx <= rx1 and ry0 <= cy <= ry1):
            continue
        txt = sp[4].strip()
        if not sp[5] and abs(sp[1] - anchor[1]) <= 4.0 and (sp[0] <= anchor[2] + 4.0 or re.match(r"^\d{1,2}$", txt)):
            m_tail = inline_money.search(txt)
            if m_tail:
                val = float(m_tail.group(1).replace(",", ""))
                cands.append((1, sp[1], val))
            continue
        m = money_tok.match(txt)
        if not m:
            continue
        raw = m.group(1).replace(",", "")
        if not txt.startswith("$") and "." not in raw and len(raw) <= 2 and sp[1] <= anchor[1] + 5.0:
            continue
        val = float(raw)
        prio = 0 if (sp[5] or "." in raw or sp[1] > anchor[1] + 4.0) else 1
        cands.append((prio, sp[1], val))
    if not cands:
        return None
    cands.sort(key=lambda item: (item[0], item[1]))
    return cands[0][2]


def _parse_w2_spatial(
    pages_layouts: list[tuple[list[tuple[float, float, float, float, str]], list[tuple[float, float, float, float, str, bool]]]],
) -> tuple[dict[str, Any], bool]:
    """Extract W-2 fields using 2D box geometry & AcroForm widgets. Returns (fields, found_grid)."""
    for raw_words, spans in pages_layouts:
        box1_cands = _find_word_phrase_hits(raw_words, ("wages", "tips", "other"))
        for box1 in box1_cands:
            y_lo, y_hi = box1[1] - 180.0, box1[1] + 280.0
            x_lo, x_hi = box1[0] - 340.0, box1[0] + 400.0

            box2 = _find_word_phrase(raw_words, ("federal", "income", "tax", "withheld"), y_lo, y_hi, x_lo, x_hi)
            if not (box2 and abs(box2[1] - box1[1]) <= 18.0 and box2[0] > box1[0] + 25.0):
                continue

            box3 = _find_word_phrase(raw_words, ("social", "security", "wages"), y_lo, y_hi, x_lo, x_hi)
            box4 = _find_word_phrase(raw_words, ("social", "security", "tax", "withheld"), y_lo, y_hi, x_lo, x_hi)
            box5 = _find_word_phrase(raw_words, ("medicare", "wages", "and", "tips"), y_lo, y_hi, x_lo, x_hi)
            box6 = _find_word_phrase(raw_words, ("medicare", "tax", "withheld"), y_lo, y_hi, x_lo, x_hi)
            box7 = _find_word_phrase(raw_words, ("social", "security", "tips"), y_lo, y_hi, x_lo, x_hi)
            box8 = _find_word_phrase(raw_words, ("allocated", "tips"), y_lo, y_hi, x_lo, x_hi)
            box10 = _find_word_phrase(raw_words, ("dependent", "care", "benefits"), y_lo, y_hi, x_lo, x_hi)
            box11 = _find_word_phrase(raw_words, ("nonqualified", "plans"), y_lo, y_hi, x_lo, x_hi)
            box12a = _find_word_phrase(raw_words, ("12a",), y_lo, y_hi, x_lo, x_hi)
            box13 = _find_word_phrase(raw_words, ("statutory", "employee"), y_lo, y_hi, x_lo, x_hi)
            box14 = _find_word_phrase(raw_words, ("14", "other"), y_lo, y_hi, x_lo, x_hi)
            box18 = _find_word_phrase(raw_words, ("18", "local", "wages"), y_lo, y_hi, x_lo, x_hi)
            box_c = _find_word_phrase(raw_words, ("employers", "name"), y_lo, y_hi, x_lo, box1[0] - 4.0)
            box_d = _find_word_phrase(raw_words, ("control", "number"), y_lo, y_hi, x_lo, box1[0] - 4.0)
            box_e = _find_word_phrase(raw_words, ("employees", "first"), y_lo, y_hi, x_lo, box1[0] - 4.0)

            col1_x0 = box1[0] - 12.0
            col2_x0 = box2[0] - 6.0
            col1_x1 = col2_x0 - 1.0
            col2_x1 = col2_x0 + 220.0

            fields: dict[str, Any] = {}
            spec_list = [
                ("wages_box1", box1, col1_x0, col1_x1, box3),
                ("fed_withheld_box2", box2, col2_x0, col2_x1, box4),
                ("ss_wages_box3", box3, col1_x0, col1_x1, box5),
                ("ss_tax_box4", box4, col2_x0, col2_x1, box6),
                ("medicare_wages_box5", box5, col1_x0, col1_x1, box7),
                ("medicare_tax_box6", box6, col2_x0, col2_x1, box8),
                ("dependent_care_box10", box10, col2_x0, col2_x1, box12a),
                ("nonqualified_plan_box11", box11, col1_x0, col1_x1, box13),
            ]
            for fkey, anc, rx0, rx1, next_anc in spec_list:
                if not anc:
                    continue
                ry1 = (next_anc[1] - 2.0) if (next_anc and next_anc[1] > anc[1] + 10.0) else (anc[1] + 34.0)
                val = _extract_box_money_spatial(spans, anc, rx0, rx1, ry1)
                if val is not None:
                    fields[fkey] = val

            # Employer name inside Box c (above Box d / Box e, left of Box 1)
            if box_c:
                c_ry1_cands = [a[1] - 2.0 for a in (box_d, box_e) if a and a[1] > box_c[1] + 8.0]
                c_ry1 = min(c_ry1_cands) if c_ry1_cands else (box_c[1] + 65.0)
                c_lines = sorted(
                    [
                        sp for sp in spans
                        if (box_c[0] - 12.0) <= 0.5 * (sp[0] + sp[2]) <= col1_x0
                        and (box_c[3] - 1.5) < 0.5 * (sp[1] + sp[3]) <= c_ry1
                        and not _is_w2_boilerplate(sp[4])
                    ],
                    key=lambda sp: (sp[1], sp[0]),
                )
                if c_lines:
                    fields["employer_name"] = c_lines[0][4].strip()[:80]

            # Box 14 Other (e.g. "OBBB OT 716.49" for qualified overtime)
            if box14:
                b14_ry1 = (box18[1] - 2.0) if (box18 and box18[1] > box14[1] + 12.0) else (box14[1] + 75.0)
                b14_tokens = sorted(
                    [
                        sp for sp in spans
                        if col1_x0 <= 0.5 * (sp[0] + sp[2]) <= col2_x0
                        and (box14[1] + 4.0) < 0.5 * (sp[1] + sp[3]) <= b14_ry1
                    ],
                    key=lambda sp: (round(sp[1] / 4.0), sp[0]),
                )
                b14_text = " ".join(sp[4] for sp in b14_tokens)
                ot_m = re.search(
                    r"(?:OBBB\s*OT|QUALIFIED\s*OVERTIME|\bOVERTIME\b|\bOT\b)[^\d\n]{0,25}([\$]?\s*[0-9,]+(?:\.[0-9]{1,2})?)",
                    b14_text,
                    re.IGNORECASE,
                )
                if ot_m:
                    fields["qualified_overtime_tt"] = float(ot_m.group(1).replace("$", "").replace(",", "").strip())
                tips_m = re.search(
                    r"(?:OBBB\s*TIPS|QUALIFIED\s*TIPS|\bTIPS\b)[^\d\n]{0,25}([\$]?\s*[0-9,]+(?:\.[0-9]{1,2})?)",
                    b14_text,
                    re.IGNORECASE,
                )
                if tips_m:
                    fields["qualified_tips_tp"] = float(tips_m.group(1).replace("$", "").replace(",", "").strip())

            return fields, True
    return {}, False


def _parse_w2(text: str, pages_layouts: Optional[list[Any]] = None) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    ein = _find_ein_or_tin(text)
    if ein:
        fields["employer_ein"] = ein

    found_grid = False
    if pages_layouts:
        spatial_fields, found_grid = _parse_w2_spatial(pages_layouts)
        fields.update(spatial_fields)

    if not found_grid:
        # Fallback for single-column digital PDFs, OCR text, and .txt test inputs
        emp_m = re.search(
            r"(?:Employer(?:'|’)?s\s+name(?:,\s*address[^\n]*)?)([^\n]*(?:\n[^\n]+){0,4})",
            text,
            re.IGNORECASE,
        )
        if emp_m:
            for line in emp_m.group(1).splitlines()[1:]:
                cand = line.strip()
                if _is_w2_boilerplate(cand):
                    continue
                fields["employer_name"] = cand[:80]
                break

        box_map = {
            "wages_box1": [r"(?:Box\s*1\b|1\s+Wages,\s*tips,\s*other\s*(?:comp|compensation))"],
            "fed_withheld_box2": [r"(?:Box\s*2\b|2\s+Federal\s+income\s+tax\s+withheld)"],
            "ss_wages_box3": [r"(?:Box\s*3\b|3\s+Social\s+security\s+wages)"],
            "ss_tax_box4": [r"(?:Box\s*4\b|4\s+Social\s+security\s+tax\s+withheld)"],
            "medicare_wages_box5": [r"(?:Box\s*5\b|5\s+Medicare\s+wages\s+and\s+tips)"],
            "medicare_tax_box6": [r"(?:Box\s*6\b|6\s+Medicare\s+tax\s+withheld)"],
            "dependent_care_box10": [r"(?:Box\s*10\b|10\s+Dependent\s+care\s+benefits)"],
            "nonqualified_plan_box11": [r"(?:Box\s*11\b|11\s+Nonqualified\s+plans)"],
        }
        for key, pats in box_map.items():
            val = _find_money_after(pats, text)
            if val is not None:
                fields[key] = val

    # 2026 Box 12 codes (TP=tips, TT=overtime, II=medicaid waiver, Q=combat pay, T=adoption, TA=Trump account)
    for code, target_key in [
        ("TP", "qualified_tips_tp"),
        ("TT", "qualified_overtime_tt"),
        ("II", "medicaid_waiver_ii"),
        ("TA", "trump_account_ta"),
        ("Q", "combat_pay_q"),
        ("T", "adoption_benefits_t"),
    ]:
        m = re.search(rf"\b(?:12[a-d]?\s*)?{code}\s+[\$]?\s*([0-9,]+(?:\.[0-9]{{1,2}})?)", text)
        if m:
            try:
                fields[target_key] = float(m.group(1).replace(",", ""))
            except ValueError:
                pass

    # Box 14 OBBB Overtime / Tips fallback if not already populated
    if "qualified_overtime_tt" not in fields:
        ob_ot = re.search(
            r"\bOBBB\s*OT\b[^\d\n]{0,25}([\$]?\s*[0-9,]+(?:\.[0-9]{1,2})?)",
            text,
            re.IGNORECASE,
        )
        if ob_ot:
            try:
                fields["qualified_overtime_tt"] = float(ob_ot.group(1).replace("$", "").replace(",", "").strip())
            except ValueError:
                pass
    if "qualified_tips_tp" not in fields:
        ob_tp = re.search(
            r"\bOBBB\s*TIPS\b[^\d\n]{0,25}([\$]?\s*[0-9,]+(?:\.[0-9]{1,2})?)",
            text,
            re.IGNORECASE,
        )
        if ob_tp:
            try:
                fields["qualified_tips_tp"] = float(ob_tp.group(1).replace("$", "").replace(",", "").strip())
            except ValueError:
                pass

    # Box 14b TTOC code
    ttoc_m = re.search(r"\bTTOC[:\s-]*([A-Z0-9-]+)", text, re.IGNORECASE)
    if ttoc_m:
        fields["ttoc_box14b"] = ttoc_m.group(1).upper()

    if re.search(r"Retirement\s+plan\s*[:\[]?\s*(?:X|Yes|Checked)", text, re.IGNORECASE):
        fields["retirement_plan_box13"] = True
    if re.search(r"Statutory\s+employee\s*[:\[]?\s*(?:X|Yes|Checked)", text, re.IGNORECASE):
        fields["statutory_employee_box13"] = True

    return fields


def _parse_1099_int(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"PAYER(?:'|’)?S\s+name[^\n]*\n([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    for key, pats in {
        "interest_box1": [r"(?:Box\s*1\b|1\s+Interest\s+income)"],
        "early_withdrawal_penalty_box2": [r"(?:Box\s*2\b|2\s+Early\s+withdrawal\s+penalty)"],
        "us_savings_bond_box3": [r"(?:Box\s*3\b|3\s+Interest\s+on\s+U\.?S\.?\s+Savings)"],
        "fed_withheld_box4": [r"(?:Box\s*4\b|4\s+Federal\s+income\s+tax\s+withheld)"],
        "foreign_tax_paid_box6": [r"(?:Box\s*6\b|6\s+Foreign\s+tax\s+paid)"],
        "tax_exempt_interest_box8": [r"(?:Box\s*8\b|8\s+Tax-?exempt\s+interest)"],
    }.items():
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    return fields


def _parse_1099_div(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"PAYER(?:'|’)?S\s+name[^\n]*\n([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    for key, pats in {
        "ordinary_dividends_box1a": [r"(?:1a\s+Total\s+ordinary\s+dividends|Box\s*1a\b)"],
        "qualified_dividends_box1b": [r"(?:1b\s+Qualified\s+dividends|Box\s*1b\b)"],
        "capital_gain_dist_box2a": [r"(?:2a\s+Total\s+capital\s+gain|Box\s*2a\b)"],
        "fed_withheld_box4": [r"(?:Box\s*4\b|4\s+Federal\s+income\s+tax\s+withheld)"],
        "foreign_tax_paid_box7": [r"(?:Box\s*7\b|7\s+Foreign\s+tax\s+paid)"],
        "exempt_interest_dividends_box12": [r"(?:Box\s*12\b|12\s+Exempt-?interest\s+dividends)"],
    }.items():
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    return fields


def _parse_1099_r(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"PAYER(?:'|’)?S\s+name[^\n]*\n([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    if re.search(r"IRA/SEP/SIMPLE", text, re.IGNORECASE):
        fields["is_ira"] = True
    for key, pats in {
        "gross_distribution_box1": [r"(?:1\s+Gross\s+distribution|Box\s*1\b)"],
        "taxable_amount_box2a": [r"(?:2a\s+Taxable\s+amount|Box\s*2a\b)"],
        "fed_withheld_box4": [r"(?:4\s+Federal\s+income\s+tax\s+withheld|Box\s*4\b)"],
    }.items():
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    code_m = re.search(r"(?:7\s+Distribution\s+code(?:\(s\))?|Box\s*7\b)\s*[:\s]*([A-Z0-9]{1,2})", text, re.IGNORECASE)
    if code_m:
        fields["dist_code_box7"] = code_m.group(1).upper()
        if "G" in fields["dist_code_box7"]:
            fields["is_rollover"] = True
        if "1" in fields["dist_code_box7"]:
            fields["early_distribution_subject_to_10pct"] = True
    return fields


def _parse_1099_nec_misc_k(text: str, form_type: str) -> dict[str, Any]:
    fields: dict[str, Any] = {"form_type": form_type}
    ein = _find_ein_or_tin(text)
    if ein:
        fields["payer_tin"] = ein
    payer_m = re.search(r"(?:PAYER|FILER)(?:'|’)?S\s+name[^\n]*\n([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]

    if form_type == "1099-NEC":
        gross = _find_money_after([r"(?:1\s+Nonemployee\s+compensation|Box\s*1\b)"], text)
        tips = _find_money_after([r"(?:1b\b|Qualified\s+tips)"], text)
        ot = _find_money_after([r"(?:1d\b|Qualified\s+overtime)"], text)
    elif form_type == "1099-K":
        gross = _find_money_after([r"(?:1a\s+Gross\s+amount|Box\s*1a\b)"], text)
        tips = _find_money_after([r"(?:1c\b|Qualified\s+tips)"], text)
        ot = None
    else:
        gross = _find_money_after([r"(?:3\s+Other\s+income|1\s+Rents|2\s+Royalties|Box\s*3\b)"], text)
        tips = _find_money_after([r"(?:13a\b|Qualified\s+tips)"], text)
        ot = _find_money_after([r"(?:Box\s*14\b|Qualified\s+overtime)"], text)

    fed = _find_money_after([r"(?:4\s+Federal\s+income\s+tax\s+withheld|Box\s*4\b)"], text)
    if gross is not None:
        fields["nonemployee_comp_or_gross"] = gross
    if fed is not None:
        fields["fed_withheld"] = fed
    if tips is not None:
        fields["qualified_tips"] = tips
    if ot is not None:
        fields["qualified_overtime"] = ot
    return fields


def _parse_ssa_1099(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    b5 = _find_money_after([r"(?:Box\s*5\b|Net\s+Benefits\s+for\s+2026)"], text)
    b6 = _find_money_after([r"(?:Box\s*6\b|Voluntary\s+Federal\s+Income\s+Tax\s+Withheld)"], text)
    if b5 is not None:
        fields["ssa_1099_box5_total"] = b5
    if b6 is not None:
        fields["ssa_fed_withheld"] = b6
    return fields


def _parse_1098(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    tin = _find_ein_or_tin(text)
    if tin:
        fields["lender_tin"] = tin
    lender_m = re.search(
        r"(?:RECIPIENT(?:'|’)?S(?:/LENDER(?:'|’)?S)?|LENDER(?:'|’)?S)\s+name([^\n]*(?:\n[^\n]+){0,4})",
        text,
        re.IGNORECASE,
    )
    if lender_m:
        for line in lender_m.group(1).splitlines()[1:]:
            cand = line.strip()
            if not cand:
                continue
            low = cand.lower()
            if (
                re.match(r"^(?:\d|(?:box|omb|form)\b)", cand, re.I)
                or re.match(r"^\d{2}-\d{7}$", cand)
                or re.search(r"\btin\b", low)
                or any(
                    k in low
                    for k in (
                        "province",
                        "country",
                        "foreign postal",
                        "telephone",
                        "street address",
                        "city or town",
                        "recipient's",
                        "lender's",
                        "borrower's",
                        "payer's",
                        "account number",
                    )
                )
            ):
                continue
            fields["lender_name"] = cand[:80]
            break

    box_map = {
        "mortgage_interest_box1": [
            r"(?:1\s+Mortgage\s+interest\s+received(?:\s+from\s+payer\(?s\)?/?borrower\(?s\)?)?|Box\s*1\b)"
        ],
        "outstanding_principal_box2": [r"(?:2\s+Outstanding\s+mortgage\s+principal|Box\s*2\b)"],
        "refund_of_overpaid_interest_box4": [r"(?:4\s+Refund\s+of\s+overpaid\s+interest|Box\s*4\b)"],
        "mortgage_insurance_premiums_box5": [r"(?:5\s+Mortgage\s+insurance\s+premiums|Box\s*5\b)"],
        "points_paid_box6": [
            r"(?:6\s+Points\s+paid\s+on\s+purchase(?:\s+of\s+principal\s+residence)?|Box\s*6\b)"
        ],
        "property_taxes_box10": [
            r"(?:(?:Real\s+estate|Property)\s+tax(?:es)?(?:\s+paid)?|Box\s*10\s+(?:Other|Real\s+estate|Property))"
        ],
    }
    for key, pats in box_map.items():
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val

    orig_m = re.search(
        r"(?:3\s+Mortgage\s+origination\s+date|Box\s*3\b)[^\n\d]{0,35}(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if orig_m:
        raw_d = orig_m.group(1).strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", raw_d):
            fields["origination_date_box3"] = raw_d
        else:
            parts = re.split(r"[/-]", raw_d)
            if len(parts) == 3:
                mm, dd, yy = parts
                if len(yy) == 2:
                    yy = ("19" if int(yy) > 50 else "20") + yy
                fields["origination_date_box3"] = f"{int(yy):04d}-{int(mm):02d}-{int(dd):02d}"
    return fields


def _parse_1098_vli(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    vin_m = re.search(r"\b([A-HJ-NPR-Z0-9]{17})\b", text)
    if vin_m:
        fields["vin"] = vin_m.group(1)
    interest = _find_money_after([r"(?:Box\s*1\b|1\s+Vehicle\s+loan\s+interest\s+received)"], text)
    if interest is not None:
        fields["interest_paid_1098vli"] = interest
    return fields


_MONTH_NAMES_1095A = [
    ("21", "January"),
    ("22", "February"),
    ("23", "March"),
    ("24", "April"),
    ("25", "May"),
    ("26", "June"),
    ("27", "July"),
    ("28", "August"),
    ("29", "September"),
    ("30", "October"),
    ("31", "November"),
    ("32", "December"),
]


def _extract_three_money_vals(snippet: str) -> tuple[float, float, float] | None:
    nums = re.findall(r"[\$]?\s*([0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}|[0-9]+\.[0-9]{2}|[0-9]{1,3}(?:,[0-9]{3})+)", snippet)
    if len(nums) >= 3:
        vals = [float(n.replace(",", "")) for n in nums[:3]]
        return vals[0], vals[1], vals[2]
    return None


def _parse_1095_a(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    mkt_m = re.search(r"(?:Marketplace\s+identifier|1\s+Marketplace\s+identifier)[^\n:]{0,20}[:\s]+([A-Z0-9-]+)", text, re.I)
    if mkt_m:
        val = mkt_m.group(1).strip()[:32]
        if not re.match(r"^\d{1,2}$", val):
            fields["marketplace_id"] = val
    pol_m = re.search(r"(?:Marketplace-assigned\s+policy\s+number|2\s+Marketplace-assigned\s+policy)[^\n:]{0,20}[:\s]+([A-Z0-9-]+)", text, re.I)
    if pol_m:
        val = pol_m.group(1).strip()[:40]
        if not re.match(r"^\d{1,2}$", val):
            fields["policy_number"] = val
    cov_s = re.search(r"(?:Policy\s+start\s+date|4\s+Policy\s+start\s+date)[^\n\d]{0,20}(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text, re.I)
    if cov_s:
        fields["coverage_start_date"] = cov_s.group(1).strip()

    monthly_rows = [{"a": 0.0, "b": 0.0, "c": 0.0} for _ in range(12)]
    matched_any_month = False
    for idx, (line_no, mname) in enumerate(_MONTH_NAMES_1095A):
        m = re.search(
            rf"(?:\b{line_no}\s+{mname}\b|\b{mname}\b)([^\n]{{0,120}})",
            text,
            re.IGNORECASE,
        )
        if m:
            triple = _extract_three_money_vals(m.group(1))
            if triple:
                monthly_rows[idx] = {"a": triple[0], "b": triple[1], "c": triple[2]}
                matched_any_month = True

    ann_m = re.search(r"(?:\b33\s+Annual\s+Totals\b|Annual\s+Totals)([^\n]{0,120})", text, re.IGNORECASE)
    ann_triple = _extract_three_money_vals(ann_m.group(1)) if ann_m else None

    if not matched_any_month and ann_triple:
        monthly_rows = [
            {
                "a": round(ann_triple[0] / 12.0, 2),
                "b": round(ann_triple[1] / 12.0, 2),
                "c": round(ann_triple[2] / 12.0, 2),
            }
            for _ in range(12)
        ]

    ann_a = ann_triple[0] if (ann_triple and not matched_any_month) else round(sum(r["a"] for r in monthly_rows), 2)
    ann_b = ann_triple[1] if (ann_triple and not matched_any_month) else round(sum(r["b"] for r in monthly_rows), 2)
    ann_c = ann_triple[2] if (ann_triple and not matched_any_month) else round(sum(r["c"] for r in monthly_rows), 2)
    covered = sum(1 for r in monthly_rows if r["a"] > 0 or r["b"] > 0 or r["c"] > 0)

    if matched_any_month or ann_triple or "marketplace_id" in fields or "policy_number" in fields:
        fields["annual_enrollment_a"] = ann_a
        fields["annual_slcsp_b"] = ann_b
        fields["annual_aptc_c"] = ann_c
        fields["covered_months"] = covered if covered > 0 else 12
        fields["monthly_rows"] = monthly_rows
    return fields


def _parse_1099_b(text: str, is_da: bool = False) -> dict[str, Any]:
    def _to_amt(s: str) -> float:
        return float(s.replace("$", "").replace(",", "").strip())

    fields: dict[str, Any] = {}
    pm = re.search(r"(?:PAYER'S\s+name[^\n]*\n|Payer\s*:\s*)([^\n]+)", text, re.IGNORECASE)
    if pm:
        fields["payer_name"] = pm.group(1).strip()[:80]
    desc_pat = (
        r"(?:1b\s+(?:Name|Description)\s+of\s+(?:digital\s+asset|property)|1a\s+Description\s+of\s+property)"
        if is_da
        else r"1a\s+Description\s+of\s+property"
    )
    dm = re.search(rf"{desc_pat}[^\n:]*[:\s]+([^\n]+)", text, re.IGNORECASE)
    if dm:
        fields["description"] = dm.group(1).strip()[:80]
    if is_da:
        m_acq = re.search(r"(?:1d|1b)\s+Date\s+acquired[^\n\d]*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
        if m_acq:
            fields["date_acquired"] = m_acq.group(1).strip()
        m_sold = re.search(r"(?:1e|1c)\s+Date\s+sold(?:\s+or\s+disposed)?[^\n\d]*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
        if m_sold:
            fields["date_sold"] = m_sold.group(1).strip()
    proc_pat = r"(?:1f\s+Proceeds|1d\s+Proceeds|Proceeds\s*\(1[df]\))" if is_da else r"(?:1d\s+Proceeds|Proceeds\s*\(1d\))"
    m_proc = re.search(rf"{proc_pat}[^\d$\-]*\$?\s*([0-9,]+\.\d{{2}})", text, re.IGNORECASE)
    if m_proc:
        fields["proceeds"] = _to_amt(m_proc.group(1))
    basis_pat = (
        r"(?:1g\s+Cost\s+or\s+other\s+basis|1e\s+Cost\s+or\s+other\s+basis|Cost\s+or\s+other\s+basis)"
        if is_da
        else r"(?:1e\s+Cost\s+or\s+other\s+basis|Cost\s+or\s+other\s+basis)"
    )
    m_basis = re.search(rf"{basis_pat}[^\d$\-]*\$?\s*([0-9,]+\.\d{{2}})", text, re.IGNORECASE)
    if m_basis:
        fields["cost_basis"] = _to_amt(m_basis.group(1))
    wash_pat = r"(?:1i\s+Wash\s+sale[^\d$\-]*)" if is_da else r"(?:1g\s+Wash\s+sale[^\d$\-]*)"
    m_wash = re.search(rf"{wash_pat}(\$?\s*[0-9,]+\.\d{{2}})", text, re.IGNORECASE)
    if m_wash:
        fields["wash_sale_adj"] = _to_amt(m_wash.group(1))
    m_wh = re.search(r"4\s+Federal\s+income\s+tax\s+withheld[^\d$]*\$?\s*([0-9,]+\.\d{2})", text, re.IGNORECASE)
    if m_wh:
        fields["fed_withheld_box4"] = _to_amt(m_wh.group(1))
    up = text.upper()
    fields["term"] = "long" if ("LONG-TERM" in up or "LONG TERM" in up) else "short"
    fields["basis_reported_to_irs"] = "NONCOVERED" not in up and "NOT REPORTED TO IRS" not in up
    return fields


def _parse_1095_bc(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {"informational_only": True}
    tin = _find_ein_or_tin(text)
    if tin:
        fields["issuer_tin"] = tin
    emp_m = re.search(
        r"(?:Name\s+of\s+employer|Issuer\s+name|Name\s+of\s+provider)[^\n]*\n([^\n]+)",
        text,
        re.IGNORECASE,
    )
    if emp_m:
        cand = emp_m.group(1).strip()
        if cand and not re.match(r"^(?:\d|part|form)", cand, re.I):
            fields["issuer_or_employer"] = cand[:80]
    return fields


def _parse_1099_g(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"(?:PAYER.?S\s+name[^\n]*\n)([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    for key, pats in [
        ("unemployment_box1", [r"(?:^|\n|\b)1\s+Unemployment\s+compensation"]),
        ("state_local_refund_box2", [r"(?:^|\n|\b)2\s+State\s+or\s+local\s+income\s+tax"]),
        ("fed_withheld_box4", [r"(?:^|\n|\b)4\s+Federal\s+income\s+tax\s+withheld"]),
    ]:
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    return fields


def _parse_1098_e(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    lender_m = re.search(r"(?:RECIPIENT.?S/LENDER.?S\s+name[^\n]*\n)([^\n]+)", text, re.IGNORECASE)
    if lender_m:
        fields["lender_name"] = lender_m.group(1).strip()[:80]
    val = _find_money_after([r"(?:^|\n|\b)1\s+Student\s+loan\s+interest\s+received"], text)
    if val is not None:
        fields["student_loan_interest_box1"] = val
    return fields


def _parse_1098_t(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    school_m = re.search(r"(?:FILER.?S\s+name[^\n]*\n)([^\n]+)", text, re.IGNORECASE)
    if school_m:
        fields["school_name"] = school_m.group(1).strip()[:80]
    for key, pats in [
        ("tuition_payments_box1", [r"(?:^|\n|\b)1\s+Payments\s+received\s+for\s+qualified\s+tuition"]),
        ("scholarships_box5", [r"(?:^|\n|\b)5\s+Scholarships\s+or\s+grants"]),
    ]:
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    return fields


def _parse_w2g(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"(?:PAYER.?S\s+name[^\n]*\n)([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    for key, pats in [
        ("gambling_winnings_box1", [r"(?:^|\n|\b)1\s+(?:Reportable|Gross)\s+winnings"]),
        ("fed_withheld_box4", [r"(?:^|\n|\b)4\s+Federal\s+income\s+tax\s+withheld"]),
    ]:
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    return fields


def _parse_1099_sa(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    payer_m = re.search(r"(?:TRUSTEE.?S/PAYER.?S\s+name[^\n]*\n|PAYER.?S\s+name[^\n]*\n)([^\n]+)", text, re.IGNORECASE)
    if payer_m:
        fields["payer_name"] = payer_m.group(1).strip()[:80]
    for key, pats in [
        ("gross_distribution_box1", [r"(?:^|\n|\b)1\s+Gross\s+distribution"]),
        ("earnings_box2", [r"(?:^|\n|\b)2\s+Earnings\s+on\s+excess"]),
    ]:
        val = _find_money_after(pats, text)
        if val is not None:
            fields[key] = val
    code_m = re.search(r"(?:^|\n|\b)3\s+Distribution\s+code[^\w\n]{0,20}([0-9A-Za-z])", text, re.IGNORECASE)
    if code_m:
        fields["dist_code_box3"] = code_m.group(1).upper()
    return fields


def parse_tax_document(path: Path, hint_type: Optional[str] = None) -> ParsedDocumentResult:
    """Parse an attached local PDF, image, or text tax form completely offline."""
    src = Path(path)
    text, used_ocr, pages_spans = _extract_text_from_file(src)
    preview = text[:900].strip()

    if not text:
        return ParsedDocumentResult(
            detected_type=hint_type or "OTHER",
            parse_status="needs_manual_review",
            confidence=0.0,
            raw_text_preview="",
            extracted_fields={},
            notes=["Could not extract text automatically from this file; stored safely in vault for manual entry."],
        )

    ftype = _detect_form_type(text, hint_type)
    extracted: dict[str, Any] = {}
    if ftype == "W-2":
        extracted = _parse_w2(text, pages_spans)
    elif ftype == "W-2G":
        extracted = _parse_w2g(text)
    elif ftype == "1099-INT":
        extracted = _parse_1099_int(text)
    elif ftype == "1099-DIV":
        extracted = _parse_1099_div(text)
    elif ftype == "1099-R":
        extracted = _parse_1099_r(text)
    elif ftype in ("1099-NEC", "1099-MISC", "1099-K"):
        extracted = _parse_1099_nec_misc_k(text, ftype)
    elif ftype in ("1099-B", "1099-DA"):
        extracted = _parse_1099_b(text, is_da=(ftype == "1099-DA"))
    elif ftype == "1099-G":
        extracted = _parse_1099_g(text)
    elif ftype == "1099-SA":
        extracted = _parse_1099_sa(text)
    elif ftype == "SSA-1099":
        extracted = _parse_ssa_1099(text)
    elif ftype == "1098":
        extracted = _parse_1098(text)
    elif ftype == "1098-VLI":
        extracted = _parse_1098_vli(text)
    elif ftype == "1098-E":
        extracted = _parse_1098_e(text)
    elif ftype == "1098-T":
        extracted = _parse_1098_t(text)
    elif ftype == "1095-A":
        extracted = _parse_1095_a(text)
    elif ftype in ("1095-B", "1095-C"):
        extracted = _parse_1095_bc(text)

    if extracted:
        status = "ocr_parsed" if used_ocr else "parsed"
        conf = 0.75 if used_ocr else 0.92
        notes = ["OCR extracted locally via Windows WinRT." if used_ocr else "Digital PDF text extracted locally."]
    else:
        status = "needs_manual_review"
        conf = 0.2
        notes = ["Document recognized and stored in vault; please confirm or enter box amounts manually."]

    return ParsedDocumentResult(
        detected_type=ftype,
        parse_status=status,
        confidence=conf,
        raw_text_preview=preview,
        extracted_fields=extracted,
        notes=notes,
    )
