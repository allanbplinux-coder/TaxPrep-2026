"""Official 2026 IRS PDF form overlay engine using ReportLab + pypdf (zero PyMuPDF)."""
from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pypdf
from PIL import Image
from pypdf.generic import ArrayObject, NameObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas as rl_canvas

from app.config import TEMPLATES_DIR
from app.engine import (
    build_form_8949_pages,
    calculate_1040es,
    calculate_4868,
    calculate_9465,
    calculate_return,
    calculate_w4,
)
from app.engine.form_1040 import Form1040Result
from app.engine.models import FilingStatus, TaxReturnInput, age_at_end_of_year
from .field_maps import (
    F1040ES_WS_TEXT,
    F1040_CHECKS,
    F1040_DEP_CHECKS,
    F1040_DEP_COLS_X0,
    F1040_DEP_ROWS_Y,
    F1040_TEXT,
    F4868_CHECKS,
    F4868_TEXT,
    F8962_CHECKS,
    F8962_TABLE_COLS_X,
    F8962_TEXT,
    F9465_CHECKS,
    F9465_TEXT,
    FW4_CHECKS,
    FW4_TEXT,
    SCH1A_CHECKS,
    SCH1A_TEXT,
    SCH1_CHECKS,
    SCH1_TEXT,
    SCH2_TEXT,
    SCH3A_CHECKS,
    SCH3A_TEXT,
    SCH3_TEXT,
    SCH8812_CHECKS,
    SCH8812_TEXT,
    SCHA_CHECKS,
    SCHA_TEXT,
    SCHB_CHECKS,
    SCHB_PART1_ROWS,
    SCHB_PART2_ROWS,
    SCHB_TEXT,
    SCHC_CHECKS,
    SCHC_TEXT,
    SCHD_CHECKS,
    SCHD_TEXT,
    SCHEIC_CHILD_COLS,
    SCHEIC_TEXT,
    SCHSE_TEXT,
    CheckSpec,
    FieldSpec,
    format_amount,
    format_ssn,
    get_1040es_voucher_specs,
    get_f8949_specs,
)

FormKind = Literal[
    "1040",
    "schedule_a",
    "schedule_b",
    "schedule_1",
    "schedule_1a",
    "schedule_2",
    "schedule_3",
    "schedule_3a",
    "schedule_c",
    "schedule_se",
    "schedule_d",
    "8949",
    "schedule_eic",
    "schedule_8812",
    "8962",
    "w4",
    "w4_secondary",
    "1040es",
    "4868",
    "9465",
]

TEMPLATE_FILES: dict[FormKind, str] = {
    "1040": "form_1040_2026.pdf",
    "schedule_a": "schedule_a_2026.pdf",
    "schedule_b": "schedule_b_2026.pdf",
    "schedule_1": "schedule_1_2026.pdf",
    "schedule_1a": "schedule_1a_2026.pdf",
    "schedule_2": "schedule_2_2026.pdf",
    "schedule_3": "schedule_3_2026.pdf",
    "schedule_3a": "schedule_3a_2026.pdf",
    "schedule_c": "schedule_c_2026.pdf",
    "schedule_se": "schedule_se_2026.pdf",
    "schedule_d": "schedule_d_2026.pdf",
    "8949": "form_8949_2026.pdf",
    "schedule_eic": "schedule_eic_2026.pdf",
    "schedule_8812": "schedule_8812_2026.pdf",
    "8962": "form_8962_2026.pdf",
    "w4": "form_w4_2026.pdf",
    "w4_secondary": "form_w4_2026.pdf",
    "1040es": "form_1040es_2026.pdf",
    "4868": "form_4868_2026.pdf",
    "9465": "form_9465_2026.pdf",
}

INK_COLOR = (0.04, 0.11, 0.25)  # Deep crisp IRS-form navy-black ink


class _PdfOverlayDoc:
    """Lightweight in-memory PDF overlay accumulator rendered via ReportLab and merged via pypdf."""

    def __init__(
        self,
        template_bytes: bytes | None = None,
        page_indices: list[int] | None = None,
    ) -> None:
        self.template_bytes: bytes | None = template_bytes
        self.pages: list[tuple[bytes, int, float, float]] = []
        self.ops: list[list[tuple[Any, ...]]] = []
        if template_bytes is not None:
            reader = pypdf.PdfReader(io.BytesIO(template_bytes))
            indices = list(range(len(reader.pages))) if page_indices is None else list(page_indices)
            for idx in indices:
                mb = reader.pages[idx].mediabox
                pw = max(1.0, float(mb.width))
                ph = max(1.0, float(mb.height))
                self.pages.append((template_bytes, idx, pw, ph))
                self.ops.append([])

    def add_text(
        self,
        page_idx: int,
        x: float,
        y_baseline: float,
        text: str,
        fontname: str,
        fontsize: float,
        color: tuple[float, float, float],
    ) -> None:
        self.ops[page_idx].append(("text", float(x), float(y_baseline), str(text), str(fontname), float(fontsize), color))

    def add_image(
        self,
        page_idx: int,
        x0: float,
        y_top: float,
        x1: float,
        y_bottom: float,
        raw_bytes: bytes,
    ) -> None:
        self.ops[page_idx].append(("image", float(x0), float(y_top), float(x1), float(y_bottom), raw_bytes))

    def append_doc(self, other: _PdfOverlayDoc) -> None:
        self.pages.extend(other.pages)
        self.ops.extend(other.ops)

    def write_to_writer(self, writer: pypdf.PdfWriter) -> None:
        for (tpl_bytes, tpl_page_idx, pw, ph), page_ops in zip(self.pages, self.ops):
            src_reader = pypdf.PdfReader(io.BytesIO(tpl_bytes))
            dest_page = writer.add_page(src_reader.pages[tpl_page_idx])

            # Flatten/strip empty interactive AcroForm widget boxes (keeps non-widget links)
            annots = dest_page.get("/Annots")
            if annots is not None:
                try:
                    annot_list = annots.get_object()
                    kept = ArrayObject()
                    for ref in annot_list:
                        obj = ref.get_object()
                        if str(obj.get("/Subtype") or "") != "/Widget":
                            kept.append(ref)
                    if len(kept) > 0:
                        dest_page[NameObject("/Annots")] = kept
                    else:
                        del dest_page[NameObject("/Annots")]
                except Exception:
                    pass

            if page_ops:
                buf = io.BytesIO()
                c = rl_canvas.Canvas(buf, pagesize=(pw, ph), pageCompression=1)
                for op in page_ops:
                    kind = op[0]
                    if kind == "text":
                        _, x, y_base, txt, fname, fsize, col = op
                        c.setFillColorRGB(col[0], col[1], col[2])
                        c.setFont(fname, fsize)
                        c.drawString(x, ph - y_base, txt)
                    elif kind == "image":
                        _, x0, y_top, x1, y_bottom, raw_bytes = op
                        box_w = max(1.0, x1 - x0)
                        box_h = max(1.0, y_bottom - y_top)
                        try:
                            with Image.open(io.BytesIO(raw_bytes)) as im:
                                iw_px, ih_px = im.size
                            scale = min(box_w / max(1, iw_px), box_h / max(1, ih_px))
                            draw_w = iw_px * scale
                            draw_h = ih_px * scale
                            dx = x0 + (box_w - draw_w) / 2.0
                            dy_top = y_top + (box_h - draw_h) / 2.0
                            c.drawImage(
                                ImageReader(io.BytesIO(raw_bytes)),
                                dx,
                                ph - (dy_top + draw_h),
                                width=draw_w,
                                height=draw_h,
                                mask="auto",
                            )
                        except Exception:
                            pass
                c.save()
                buf.seek(0)
                ov_reader = pypdf.PdfReader(buf)
                dest_page.merge_page(ov_reader.pages[0])


def _draw_text(doc: _PdfOverlayDoc, spec: FieldSpec, text: str) -> None:
    if not text:
        return
    fsize = spec.font_size
    tw = float(pdfmetrics.stringWidth(text, "Helvetica", fsize))
    max_w = max(10.0, (spec.x1 - spec.x0) - 2.0)
    if tw > max_w:
        fsize = max(5.5, fsize * (max_w / tw))
        tw = float(pdfmetrics.stringWidth(text, "Helvetica", fsize))

    if spec.align == "right":
        x = spec.x1 - tw - 1.5
    elif spec.align == "center":
        x = spec.x0 + max(0.0, ((spec.x1 - spec.x0) - tw) / 2.0)
    else:
        x = spec.x0 + 1.5

    # Position baseline cleanly inside [y_top, y_top + height]
    y_baseline = spec.y_top + min(spec.height - 1.5, (spec.height + fsize * 0.72) / 2.0)
    doc.add_text(spec.page, x, y_baseline, text, "Helvetica", fsize, INK_COLOR)


def _draw_check(doc: _PdfOverlayDoc, spec: CheckSpec, checked: bool = True) -> None:
    if not checked:
        return
    fsize = 8.5
    tw = float(pdfmetrics.stringWidth("X", "Helvetica", fsize))
    x = spec.x0 + ((spec.x1 - spec.x0) - tw) / 2.0
    y_baseline = spec.y0 + ((spec.y1 - spec.y0) + fsize * 0.72) / 2.0
    doc.add_text(spec.page, x, y_baseline, "X", "Helvetica", fsize, INK_COLOR)


def _draw_comb(
    doc: _PdfOverlayDoc,
    page_idx: int,
    x0: float,
    y_top: float,
    step: float,
    box_w: float,
    height: float,
    value: str,
    max_chars: int,
    font_size: float = 9.0,
) -> None:
    clean = (value or "").strip()
    for i, ch in enumerate(clean[:max_chars]):
        cx0 = x0 + i * step
        _draw_text(doc, FieldSpec(page_idx, cx0, y_top, cx0 + box_w, height, "center", font_size), ch)


def _draw_ssn_segments(
    doc: _PdfOverlayDoc,
    page_idx: int,
    seg_ranges: tuple[tuple[float, float], tuple[float, float], tuple[float, float]],
    y_top: float,
    height: float,
    ssn: str,
    font_size: float = 9.0,
) -> None:
    digits = "".join(ch for ch in (ssn or "") if ch.isdigit())
    if len(digits) == 9:
        parts = (digits[:3], digits[3:5], digits[5:])
        for (sx0, sx1), part in zip(seg_ranges, parts):
            _draw_text(doc, FieldSpec(page_idx, sx0, y_top, sx1, height, "center", font_size), part)
    elif ssn.strip():
        _draw_text(doc, FieldSpec(page_idx, seg_ranges[0][0], y_top, seg_ranges[2][1], height, "center", font_size), ssn.strip())


def _format_sign_date(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return f"{s[5:7]}/{s[8:10]}/{s[:4]}"
    return s


def _draw_signature(
    doc: _PdfOverlayDoc,
    page_idx: int,
    x0: float,
    y_top: float,
    x1: float,
    y_bottom: float,
    image_data_url: str,
    typed_text: str,
) -> None:
    img_str = (image_data_url or "").strip()
    if img_str.startswith("data:image/") and "base64," in img_str:
        try:
            raw_bytes = base64.b64decode(img_str.split("base64,", 1)[1])
            if raw_bytes:
                doc.add_image(page_idx, x0, y_top, x1, y_bottom, raw_bytes)
                return
        except Exception:
            pass
    txt = (typed_text or "").strip()
    if txt:
        fsize = 12.0
        tw = float(pdfmetrics.stringWidth(txt, "Times-Italic", fsize))
        max_w = max(20.0, (x1 - x0) - 4.0)
        if tw > max_w:
            fsize = max(7.5, fsize * (max_w / tw))
        y_base = y_bottom - 2.5
        doc.add_text(page_idx, x0 + 3.0, y_base, txt, "Times-Italic", fsize, INK_COLOR)


def _header_name_ssn(inp: TaxReturnInput) -> tuple[str, str]:
    tp_name = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial} {inp.taxpayer.full_last_name}".replace("  ", " ").strip()
    if inp.filing_status == FilingStatus.MFJ:
        sp_name = f"{inp.spouse.first_name} {inp.spouse.middle_initial} {inp.spouse.full_last_name}".replace("  ", " ").strip()
        if sp_name:
            name = f"{tp_name} & {sp_name}"
        else:
            name = tp_name
    else:
        name = tp_name
    return name, format_ssn(inp.taxpayer.ssn)


def _fill_form_1040(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)

    tp_first = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial}".strip()
    sp_first = f"{inp.spouse.first_name} {inp.spouse.middle_initial}".strip()
    is_mfj = inp.filing_status == FilingStatus.MFJ

    _draw_text(doc, F1040_TEXT["tp_first_mi"], tp_first)
    _draw_text(doc, F1040_TEXT["tp_last"], inp.taxpayer.full_last_name)
    _draw_ssn_segments(doc, 0, ((468.5, 500.2), (501.0, 522.0), (522.8, 575.5)), 94.0, 14.0, inp.taxpayer.ssn, 9.5)
    if is_mfj:
        _draw_text(doc, F1040_TEXT["sp_first_mi"], sp_first)
        _draw_text(doc, F1040_TEXT["sp_last"], inp.spouse.full_last_name)
        _draw_ssn_segments(doc, 0, ((468.5, 500.2), (501.0, 522.0), (522.8, 575.5)), 118.0, 14.0, inp.spouse.ssn, 9.5)
    elif inp.filing_status == FilingStatus.MFS and inp.spouse.ssn:
        _draw_ssn_segments(doc, 0, ((468.5, 500.2), (501.0, 522.0), (522.8, 575.5)), 118.0, 14.0, inp.spouse.ssn, 9.5)

    _draw_text(doc, F1040_TEXT["street"], inp.street_address)
    _draw_text(doc, F1040_TEXT["apt"], inp.apt_no)
    _draw_text(doc, F1040_TEXT["city"], inp.city)
    _draw_text(doc, F1040_TEXT["state"], inp.state.upper()[:2])
    _draw_text(doc, F1040_TEXT["zip"], inp.zip_code)
    _draw_text(doc, F1040_TEXT["foreign_country"], inp.foreign_country)
    _draw_text(doc, F1040_TEXT["foreign_province"], inp.foreign_province)
    _draw_text(doc, F1040_TEXT["foreign_postal"], inp.foreign_postal)

    _draw_check(doc, F1040_CHECKS["main_home_us"], inp.main_home_in_us_over_half_2026)
    _draw_check(doc, F1040_CHECKS["pres_tp"], inp.taxpayer.presidential_fund)
    _draw_check(doc, F1040_CHECKS["pres_sp"], is_mfj and inp.spouse.presidential_fund)

    fs_map = {
        FilingStatus.SINGLE: "fs_single",
        FilingStatus.MFJ: "fs_mfj",
        FilingStatus.MFS: "fs_mfs",
        FilingStatus.HOH: "fs_hoh",
        FilingStatus.QSS: "fs_qss",
    }
    _draw_check(doc, F1040_CHECKS[fs_map[inp.filing_status]], True)
    if inp.filing_status == FilingStatus.MFS:
        _draw_text(doc, F1040_TEXT["mfs_spouse_name"], inp.mfs_spouse_name or f"{sp_first} {inp.spouse.full_last_name}".strip())
    if inp.filing_status in (FilingStatus.HOH, FilingStatus.QSS) and inp.hoh_or_qss_nondependent_child_name:
        _draw_text(doc, F1040_TEXT["hoh_child_name"], inp.hoh_or_qss_nondependent_child_name)
    if inp.elect_nra_spouse_resident:
        _draw_check(doc, F1040_CHECKS["elect_nra"], True)
        _draw_text(doc, F1040_TEXT["nra_spouse_name"], inp.nra_spouse_name)

    _draw_check(doc, F1040_CHECKS["digital_yes"], inp.digital_assets_yes)
    _draw_check(doc, F1040_CHECKS["digital_no"], not inp.digital_assets_yes)
    _draw_check(doc, F1040_CHECKS["auth_tp_yes"], inp.taxpayer.is_us_citizen_or_authorized)
    _draw_check(doc, F1040_CHECKS["auth_tp_no"], not inp.taxpayer.is_us_citizen_or_authorized)
    if is_mfj:
        _draw_check(doc, F1040_CHECKS["auth_sp_yes"], inp.spouse.is_us_citizen_or_authorized)
        _draw_check(doc, F1040_CHECKS["auth_sp_no"], not inp.spouse.is_us_citizen_or_authorized)

    _draw_check(doc, F1040_CHECKS["deps_over_4"], inp.dependents_over_4 or len(inp.dependents) > 4)
    _draw_check(doc, F1040_CHECKS["sep_spouses_eic"], inp.separated_spouses_eic_rule)

    # Dependents table (first 4)
    for idx, dep in enumerate(inp.dependents[:4]):
        x0 = F1040_DEP_COLS_X0[idx]
        col_base = x0 - 1.5
        x1 = x0 + 104.0
        _draw_text(doc, FieldSpec(0, x0, F1040_DEP_ROWS_Y["first_name"], x1, 10.5, "left", 8.0), dep.first_name)
        _draw_text(doc, FieldSpec(0, x0, F1040_DEP_ROWS_Y["last_name"], x1, 10.5, "left", 8.0), dep.full_last_name)
        _draw_ssn_segments(
            doc,
            0,
            ((col_base + 1.0, col_base + 35.8), (col_base + 36.8, col_base + 60.1), (col_base + 61.1, col_base + 107.0)),
            F1040_DEP_ROWS_Y["ssn"],
            10.5,
            dep.ssn,
            8.0,
        )
        _draw_text(doc, FieldSpec(0, x0, F1040_DEP_ROWS_Y["relationship"], x1, 10.5, "left", 8.0), dep.relationship)
        d_summary = res.dependent_summary[idx] if idx < len(res.dependent_summary) else {}
        checks = F1040_DEP_CHECKS[idx]
        _draw_check(doc, checks["lived_yes"], dep.lived_with_taxpayer_more_than_half_2026)
        _draw_check(doc, checks["in_us"], dep.lived_in_us_more_than_half_2026)
        _draw_check(doc, checks["student"], dep.full_time_student)
        _draw_check(doc, checks["disabled"], dep.permanently_totally_disabled)
        _draw_check(doc, checks["ctc"], bool(d_summary.get("ctc", dep.qualifies_ctc)))
        _draw_check(doc, checks["odc"], bool(d_summary.get("odc", dep.qualifies_odc)))

    # Income amounts (Page 0)
    vals_p0 = {
        "1a": amt(res.line_1a_w2_wages),
        "1b": amt(res.line_1b_household_wages),
        "1c": amt(res.line_1c_unreported_tips),
        "1d": amt(res.line_1d_medicaid_waiver),
        "1e": amt(res.line_1e_dep_care),
        "1f": amt(res.line_1f_adoption),
        "1g": amt(res.line_1g_form8919),
        "1h": amt(res.line_1h_other_earned),
        "1i": amt(res.line_1i_combat_pay_elected),
        "1z": amt(res.line_1z_total_wages, z=True),
        "2a": amt(res.line_2a_tax_exempt_interest),
        "2b": amt(res.line_2b_taxable_interest),
        "3a": amt(res.line_3a_qualified_dividends),
        "3b": amt(res.line_3b_ordinary_dividends),
        "4a": amt(res.line_4a_ira_gross),
        "4b": amt(res.line_4b_ira_taxable),
        "5a": amt(res.line_5a_pension_gross),
        "5b": amt(res.line_5b_pension_taxable),
        "6a": amt(res.line_6a_ss_gross),
        "6b": amt(res.line_6b_ss_taxable),
        "7a": amt(res.line_7a_cap_gain_or_loss),
        "8": amt(res.line_8_additional_income),
        "9": amt(res.line_9_total_income, z=True),
        "10": amt(res.line_10_adjustments),
        "11a": amt(res.line_11a_agi, z=True),
    }
    for k, v in vals_p0.items():
        _draw_text(doc, F1040_TEXT[k], v)

    _draw_check(doc, F1040_CHECKS["4c_rollover"], res.line_4c_flags.get("rollover", False))
    _draw_check(doc, F1040_CHECKS["4c_qcd"], res.line_4c_flags.get("qcd", False))
    _draw_check(doc, F1040_CHECKS["4c_hfd"], res.line_4c_flags.get("hfd", False))
    _draw_check(doc, F1040_CHECKS["5c_rollover"], res.line_5c_flags.get("rollover", False))
    _draw_check(doc, F1040_CHECKS["5c_pso"], res.line_5c_flags.get("pso", False))
    _draw_check(doc, F1040_CHECKS["6c_lump_sum"], res.line_6c_lump_sum_election)
    _draw_check(doc, F1040_CHECKS["6d_mfs_apart"], inp.filing_status == FilingStatus.MFS and inp.mfs_lived_apart_all_year)
    _draw_check(doc, F1040_CHECKS["7b_no_sch_d"], res.line_7b_sch_d_not_required and res.line_7a_cap_gain_or_loss != 0)

    # Page 1 checkboxes
    sd = res.std_ded_detail
    _draw_check(doc, F1040_CHECKS["12a_tp_dep"], inp.taxpayer.can_be_claimed_as_dependent)
    _draw_check(doc, F1040_CHECKS["12a_sp_dep"], is_mfj and inp.spouse.can_be_claimed_as_dependent)
    _draw_check(doc, F1040_CHECKS["12b_sp_item"], inp.filing_status == FilingStatus.MFS and inp.mfs_spouse_itemizes)
    _draw_check(doc, F1040_CHECKS["12c_dual"], inp.taxpayer.is_nonresident_or_dual_status)
    _draw_check(doc, F1040_CHECKS["12d_tp_65"], sd.box_taxpayer_65)
    _draw_check(doc, F1040_CHECKS["12d_tp_blind"], sd.box_taxpayer_blind)
    _draw_check(doc, F1040_CHECKS["12d_sp_65"], sd.box_spouse_65)
    _draw_check(doc, F1040_CHECKS["12d_sp_blind"], sd.box_spouse_blind)
    _draw_check(doc, F1040_CHECKS["27c_no_eic"], res.line_27c_no_eic)

    if res.line_35a_refund > 0 and inp.routing_number and inp.account_number:
        _draw_comb(doc, 1, 180.0, 547.0, 14.4, 14.4, 11.5, "".join(c for c in inp.routing_number if c.isdigit()), 9, 9.0)
        _draw_comb(doc, 1, 180.0, 559.0, 14.4, 14.4, 11.5, inp.account_number.strip(), 17, 9.0)
        _draw_check(doc, F1040_CHECKS["35c_checking"], inp.account_type == "checking")
        _draw_check(doc, F1040_CHECKS["35c_savings"], inp.account_type == "savings")

    _draw_check(doc, F1040_CHECKS["designee_yes"], inp.third_party_designee)
    _draw_check(doc, F1040_CHECKS["designee_no"], not inp.third_party_designee)
    if inp.third_party_designee:
        _draw_text(doc, F1040_TEXT["designee_name"], inp.third_party_name)
        _draw_text(doc, F1040_TEXT["designee_phone"], inp.third_party_phone)
        _draw_comb(doc, 1, 504.0, 623.0, 14.4, 14.4, 11.5, inp.third_party_pin.strip(), 5, 9.0)

    _draw_signature(
        doc,
        1,
        94.0,
        661.5,
        256.0,
        677.2,
        inp.tp_signature_image,
        inp.tp_signature_text,
    )
    _draw_text(doc, F1040_TEXT["tp_sign_date"], _format_sign_date(inp.tp_signature_date))
    _draw_text(doc, F1040_TEXT["tp_occupation"], inp.taxpayer.occupation)
    _draw_comb(doc, 1, 504.0, 665.0, 12.0, 12.0, 10.5, inp.taxpayer.ip_pin.strip(), 6, 8.5)
    if is_mfj:
        _draw_signature(
            doc,
            1,
            94.0,
            685.5,
            256.0,
            701.2,
            inp.sp_signature_image,
            inp.sp_signature_text,
        )
        _draw_text(doc, F1040_TEXT["sp_sign_date"], _format_sign_date(inp.sp_signature_date))
        _draw_text(doc, F1040_TEXT["sp_occupation"], inp.spouse.occupation)
        _draw_comb(doc, 1, 504.0, 689.0, 12.0, 12.0, 10.5, inp.spouse.ip_pin.strip(), 6, 8.5)
    _draw_text(doc, F1040_TEXT["phone"], inp.daytime_phone)
    _draw_text(doc, F1040_TEXT["email"], inp.email)

    vals_p1 = {
        "11b": amt(res.line_11b_agi, z=True),
        "12e": amt(res.line_12e_deduction, z=True),
        "12f": amt(res.line_12f_non_itemizer_charity),
        "13a": amt(res.line_13a_sch1a_deductions),
        "13b": amt(res.line_13b_qbi_deduction),
        "14": amt(res.line_14_total_deductions, z=True),
        "15": amt(res.line_15_taxable_income, z=True),
        "16": amt(res.line_16_tax, z=True),
        "17": amt(res.line_17_sch2_part1),
        "18": amt(res.line_18_tax_plus_additions, z=True),
        "19": amt(res.line_19_ctc_odc),
        "20": amt(res.line_20_sch3_part1),
        "21": amt(res.line_21_total_nonrefundable_credits),
        "22": amt(res.line_22_tax_after_credits, z=True),
        "23": amt(res.line_23_sch2_part2),
        "24a": amt(res.line_24a_total_tax, z=True),
        "24b": amt(res.line_24b_form1062),
        "24c": amt(res.line_24c_total_tax_with_1062, z=True),
        "25a": amt(res.line_25a_w2_withholding),
        "25b": amt(res.line_25b_1099_withholding),
        "25c": amt(res.line_25c_other_withholding),
        "25d": amt(res.line_25d_total_withholding, z=True),
        "26": amt(res.line_26_estimated_payments),
        "27a": amt(res.line_27a_eic),
        "28": amt(res.line_28_actc),
        "29": amt(res.line_29_aotc),
        "30": amt(res.line_30_adoption_refundable),
        "31": amt(res.line_31_sch3_part2),
        "32a": amt(res.line_32a_total_other_payments),
        "32b": amt(res.line_32b_sch3a_disallowed),
        "32c": amt(res.line_32c_net_other_payments),
        "33": amt(res.line_33_total_payments, z=True),
        "34": amt(res.line_34_overpaid),
        "35a": amt(res.line_35a_refund),
        "36": amt(res.line_36_applied_2027),
        "37": amt(res.line_37_amount_owed),
        "38": amt(res.line_38_estimated_penalty),
    }
    for k, v in vals_p1.items():
        _draw_text(doc, F1040_TEXT[k], v)


def _fill_schedule_a(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    sa = res.schedule_a
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, SCHA_TEXT["header_name"], name)
    _draw_text(doc, SCHA_TEXT["header_ssn"], ssn)

    vals = {
        "1": amt(sa.line_1_medical_expenses),
        "2": amt(sa.line_2_agi) if sa.line_1_medical_expenses > 0 else "",
        "3": amt(sa.line_3_agi_7_5_pct) if sa.line_1_medical_expenses > 0 else "",
        "4": amt(sa.line_4_deductible_medical),
        "5a": amt(sa.line_5a_state_local_tax),
        "5b": amt(sa.line_5b_real_estate_tax),
        "5c": amt(sa.line_5c_personal_property_tax),
        "5d": amt(sa.line_5d_salt_subtotal),
        "5e": amt(sa.line_5e_salt_limited),
        "6": amt(sa.line_6_other_taxes),
        "7": amt(sa.line_7_total_taxes),
        "8a": amt(sa.line_8a_form_1098_interest_points),
        "8b": amt(sa.line_8b_not_1098_interest),
        "8c": amt(sa.line_8c_not_1098_points),
        "8d": amt(sa.line_8d_mortgage_insurance),
        "8e": amt(sa.line_8e_total_home_mortgage),
        "9": amt(sa.line_9_investment_interest),
        "10": amt(sa.line_10_total_interest),
        "11": amt(sa.line_11_cash_charity),
        "12": amt(sa.line_12_noncash_charity),
        "13": amt(sa.line_13_charity_after_floor),
        "14": amt(sa.line_14_carryover),
        "15": amt(sa.line_15_total_charity),
        "16": amt(sa.line_16_casualty_loss),
        "17b": amt(sa.line_17b_net_disaster_loss),
        "17d": amt(inp.sch_a_other_deductions_17z),
        "17z": amt(sa.line_17z_other_total),
        "18": amt(sa.line_18_total_itemized, z=sa.line_18_total_itemized > 0),
    }
    for k, v in vals.items():
        _draw_text(doc, SCHA_TEXT[k], v)

    _draw_text(doc, SCHA_TEXT["6_desc"], inp.sch_a_other_taxes_desc)
    _draw_text(doc, SCHA_TEXT["8b_desc"], inp.sch_a_mortgage_not_1098_recipient)
    _draw_check(doc, SCHA_CHECKS["5a_sales_tax"], sa.line_5a_elect_sales_tax)
    _draw_check(doc, SCHA_CHECKS["8_not_all_home"], sa.line_8_not_all_home_purchase_flag)
    _draw_check(doc, SCHA_CHECKS["18_yes"], sa.line_18_over_384350_flag)
    _draw_check(doc, SCHA_CHECKS["18_no"], not sa.line_18_over_384350_flag)
    _draw_check(doc, SCHA_CHECKS["19_elect"], res.std_ded_detail.elected_itemized_under_standard)


def _fill_schedule_1(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s = res.schedule_1
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, SCH1_TEXT["header_name"], name)
    _draw_text(doc, SCH1_TEXT["header_ssn"], ssn)

    vals = {
        "top_1099k": amt(s.top_1099k_error_or_loss),
        "1": amt(s.line_1_taxable_refunds),
        "2a": amt(s.line_2a_alimony_received),
        "3": amt(s.line_3_business_income),
        "4": amt(s.line_4_other_gains),
        "5": amt(s.line_5_rental_royalties_sch_e),
        "6": amt(s.line_6_farm_income),
        "7_repaid": amt(s.line_7_repaid),
        "7": amt(s.line_7_unemployment),
        "8a": amt(abs(s.line_8a_nol)) if s.line_8a_nol < 0 else "",
        "8b": amt(s.line_8b_gambling),
        "8c": amt(s.line_8c_canceled_debt),
        "8d": amt(abs(s.line_8d_form2555)) if s.line_8d_form2555 < 0 else "",
        "8e": amt(s.line_8e_form8853),
        "8f": amt(s.line_8f_form8889),
        "8g": amt(s.line_8g_alaska_pfd) if hasattr(s, "line_8g_alaska_pfd") else amt(inp.sch1_alaska_pfd),
        "8h": amt(s.line_8h_jury_duty),
        "8i": amt(s.line_8i_prizes),
        "8j": amt(s.line_8j_hobby),
        "8k": amt(s.line_8k_stock_options),
        "8l": amt(s.line_8l_personal_prop),
        "8m": amt(s.line_8m_olympic),
        "8r": amt(s.line_8r_scholarships),
        "8s": amt(abs(s.line_8s_medicaid_nontaxable)) if s.line_8s_medicaid_nontaxable < 0 else "",
        "8t": amt(s.line_8t_nonqualified_comp),
        "8v": amt(s.line_8v_digital_assets),
        "8z": amt(s.line_8z_other),
        "9": amt(s.line_9_total_other_income),
        "10": amt(s.line_10_additional_income, z=s.line_10_additional_income != 0),
        "11": amt(s.line_11_educator_expenses),
        "12": amt(s.line_12_reservist_2106),
        "13": amt(s.line_13_hsa_8889),
        "14": amt(s.line_14_moving_3903),
        "15": amt(s.line_15_se_tax_deduction),
        "16": amt(s.line_16_se_retirement),
        "17": amt(s.line_17_se_health_insurance),
        "18": amt(s.line_18_early_withdrawal_penalty),
        "19a": amt(s.line_19a_alimony_paid),
        "20": amt(s.line_20_ira_deduction),
        "21": amt(s.line_21_student_loan_interest),
        "23": amt(s.line_23_archer_msa),
        "24a": amt(s.line_24a_jury_duty),
        "24b": amt(s.line_24b_personal_prop_exp),
        "24z": amt(s.line_24z_other),
        "25": amt(s.line_25_total_other_adjustments),
        "26": amt(s.line_26_total_adjustments, z=s.line_26_total_adjustments != 0),
    }
    for k, v in vals.items():
        _draw_text(doc, SCH1_TEXT[k], v)

    _draw_text(doc, SCH1_TEXT["2b_date"], s.line_2b_date)
    _draw_text(doc, SCH1_TEXT["8z_desc"], inp.sch1_other_income_8z_desc)
    _draw_text(doc, SCH1_TEXT["19b_ssn"], format_ssn(s.line_19b_ssn))
    _draw_text(doc, SCH1_TEXT["19c_date"], s.line_19c_date)
    _draw_text(doc, SCH1_TEXT["24z_desc"], inp.sch1_other_adj_24z_desc)
    _draw_check(doc, SCH1_CHECKS["20_mfs_apart"], s.line_20_mfs_lived_apart)


def _fill_schedule_1a(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s = res.schedule_1a
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, SCH1A_TEXT["header_name"], name)
    _draw_text(doc, SCH1A_TEXT["header_ssn"], ssn)

    # Part I
    _draw_text(doc, SCH1A_TEXT["1"], amt(s.line_1_agi, z=True))
    _draw_text(doc, SCH1A_TEXT["2a"], amt(inp.sch1_excluded_puerto_rico_income))
    _draw_text(doc, SCH1A_TEXT["2b"], amt(inp.sch1_form2555_exclusion))
    _draw_text(doc, SCH1A_TEXT["2c"], amt(inp.sch1_form2555_housing_excl))
    _draw_text(doc, SCH1A_TEXT["2d"], amt(inp.sch1_form4563_exclusion))
    _draw_text(doc, SCH1A_TEXT["2e"], amt(s.line_2e_addbacks))
    _draw_text(doc, SCH1A_TEXT["3"], amt(s.line_3_magi, z=True))

    # Part II Tips rows (4a-4e on page 0 at y=312 + idx*12)
    for idx, row in enumerate(s.tips_w2_rows[:5]):
        y = 312.0 + idx * 12.0
        _draw_text(doc, FieldSpec(0, 66, y, 286, 11.5, "left", 8.0), row.get("employer", ""))
        _draw_text(doc, FieldSpec(0, 290, y, 358, 11.5, "center", 8.0), row.get("ein", ""))
        _draw_text(doc, FieldSpec(0, 362, y, 430, 11.5, "right", 8.0), amt(row.get("col_iii", 0.0)))
        _draw_text(doc, FieldSpec(0, 434, y, 502, 11.5, "right", 8.0), amt(row.get("col_iv", 0.0)))
        _draw_text(doc, FieldSpec(0, 506, y, 573, 11.5, "right", 8.5), amt(row.get("col_v", 0.0)))
    for idx, row in enumerate(s.tips_biz_rows[:5]):
        y1 = 450.0 + idx * 12.0
        _draw_text(doc, FieldSpec(0, 66, y1, 286, 11.5, "left", 8.0), row.get("business", ""))
        _draw_text(doc, FieldSpec(0, 290, y1, 358, 11.5, "center", 8.0), row.get("ein", ""))
        _draw_text(doc, FieldSpec(0, 362, y1, 430, 11.5, "right", 8.0), amt(row.get("net_profit", 0.0)))
        _draw_text(doc, FieldSpec(0, 434, y1, 502, 11.5, "right", 8.0), amt(row.get("allocable_ded", 0.0)))
        _draw_text(doc, FieldSpec(0, 506, y1, 573, 11.5, "right", 8.5), amt(row.get("net_limit", 0.0)))
        y2 = 570.0 + idx * 12.0
        _draw_text(doc, FieldSpec(0, 66, y2, 121, 11.5, "left", 7.5), row.get("payer_tin", ""))
        _draw_text(doc, FieldSpec(0, 124, y2, 185, 11.5, "right", 8.0), amt(row.get("tips", 0.0)))
        _draw_text(doc, FieldSpec(0, 434, y2, 502, 11.5, "right", 8.0), amt(row.get("tips", 0.0)))
        _draw_text(doc, FieldSpec(0, 506, y2, 573, 11.5, "right", 8.5), amt(row.get("allowed", 0.0)))

    _draw_text(doc, SCH1A_TEXT["5"], amt(s.line_5_emp_tips))
    _draw_text(doc, SCH1A_TEXT["7"], amt(s.line_7_biz_tips))
    _draw_text(doc, SCH1A_TEXT["8"], amt(s.line_8_total_tips))
    _draw_text(doc, SCH1A_TEXT["9"], amt(s.line_9_capped_tips))
    if s.line_8_total_tips > 0:
        excess_t = max(0.0, s.line_3_magi - (300_000.0 if inp.filing_status == FilingStatus.MFJ else 150_000.0))
        steps_t = int(excess_t // 1_000.0)
        _draw_text(doc, SCH1A_TEXT["10"], amt(s.line_3_magi))
        _draw_text(doc, SCH1A_TEXT["11"], amt(300_000.0 if inp.filing_status == FilingStatus.MFJ else 150_000.0))
        _draw_text(doc, SCH1A_TEXT["12"], amt(excess_t) if excess_t > 0 else "")
        _draw_text(doc, SCH1A_TEXT["13"], str(steps_t) if excess_t > 0 else "")
        _draw_text(doc, SCH1A_TEXT["14"], amt(steps_t * 100.0) if excess_t > 0 else "")
    _draw_text(doc, SCH1A_TEXT["15"], amt(s.line_15_tips_deduction))

    # Part III Overtime rows (page 1)
    for idx, row in enumerate(s.ot_w2_rows[:5]):
        y = 150.0 + idx * 12.0
        _draw_text(doc, FieldSpec(1, 66, y, 430, 11.5, "left", 8.0), row.get("employer", ""))
        _draw_text(doc, FieldSpec(1, 434, y, 502, 11.5, "center", 8.0), row.get("ein", ""))
        _draw_text(doc, FieldSpec(1, 506, y, 573, 11.5, "right", 8.5), amt(row.get("overtime", 0.0)))
    for idx, row in enumerate(s.ot_1099_rows[:5]):
        y = 288.0 + idx * 12.0
        _draw_text(doc, FieldSpec(1, 66, y, 358, 11.5, "left", 8.0), row.get("business", ""))
        _draw_text(doc, FieldSpec(1, 362, y, 430, 11.5, "center", 8.0), row.get("ein", ""))
        _draw_text(doc, FieldSpec(1, 434, y, 502, 11.5, "center", 8.0), row.get("payer_tin", ""))
        _draw_text(doc, FieldSpec(1, 506, y, 573, 11.5, "right", 8.5), amt(row.get("overtime", 0.0)))

    _draw_text(doc, SCH1A_TEXT["17"], amt(s.line_17_emp_ot))
    _draw_text(doc, SCH1A_TEXT["19"], amt(s.line_19_1099_ot))
    _draw_text(doc, SCH1A_TEXT["20"], amt(s.line_20_total_ot))
    _draw_text(doc, SCH1A_TEXT["21"], amt(s.line_21_capped_ot))
    if s.line_20_total_ot > 0:
        excess_o = max(0.0, s.line_3_magi - (300_000.0 if inp.filing_status == FilingStatus.MFJ else 150_000.0))
        steps_o = int(excess_o // 1_000.0)
        _draw_text(doc, SCH1A_TEXT["22"], amt(s.line_3_magi))
        _draw_text(doc, SCH1A_TEXT["23"], amt(300_000.0 if inp.filing_status == FilingStatus.MFJ else 150_000.0))
        _draw_text(doc, SCH1A_TEXT["24"], amt(excess_o) if excess_o > 0 else "")
        _draw_text(doc, SCH1A_TEXT["25"], str(steps_o) if excess_o > 0 else "")
        _draw_text(doc, SCH1A_TEXT["26"], amt(steps_o * 100.0) if excess_o > 0 else "")
    _draw_text(doc, SCH1A_TEXT["27"], amt(s.line_27_overtime_deduction))

    # Part IV Car Loan Interest (Page 2)
    for idx, vrow in enumerate(s.vehicle_rows[:2]):
        prefix = "28a" if idx == 0 else "28b"
        y_vin = 154.0 if idx == 0 else 238.0
        _draw_comb(doc, 2, 109.0, y_vin, 16.0, 14.0, 12.0, vrow.get("vin", ""), 17, 8.5)
        _draw_text(doc, SCH1A_TEXT[f"{prefix}_ded"], amt(vrow.get("deducted_elsewhere", 0.0)))
        _draw_text(doc, SCH1A_TEXT[f"{prefix}_int"], amt(vrow.get("sch1a_interest", 0.0)))
        _draw_check(doc, SCH1A_CHECKS[f"{prefix}_orig_yes"], True)
        _draw_check(doc, SCH1A_CHECKS[f"{prefix}_us_yes"], True)

    _draw_text(doc, SCH1A_TEXT["29"], amt(s.line_29_total_car_interest))
    _draw_text(doc, SCH1A_TEXT["30"], amt(s.line_30_capped_car_interest))
    if s.line_29_total_car_interest > 0:
        import math
        c_thresh = 200_000.0 if inp.filing_status == FilingStatus.MFJ else 100_000.0
        excess_c = max(0.0, s.line_3_magi - c_thresh)
        steps_c = math.ceil(excess_c / 1_000.0) if excess_c > 0 else 0
        _draw_text(doc, SCH1A_TEXT["31"], amt(s.line_3_magi))
        _draw_text(doc, SCH1A_TEXT["32"], amt(c_thresh))
        _draw_text(doc, SCH1A_TEXT["33"], amt(excess_c) if excess_c > 0 else "")
        _draw_text(doc, SCH1A_TEXT["34"], str(steps_c) if excess_c > 0 else "")
        _draw_text(doc, SCH1A_TEXT["35"], amt(steps_c * 200.0) if excess_c > 0 else "")
    _draw_text(doc, SCH1A_TEXT["36"], amt(s.line_36_car_interest_deduction))

    # Part V Seniors & Part VI
    if s.line_43_senior_deduction > 0 or inp.taxpayer.is_65_or_older or (inp.filing_status == FilingStatus.MFJ and inp.spouse.is_65_or_older):
        s_thresh = 150_000.0 if inp.filing_status == FilingStatus.MFJ else 75_000.0
        excess_s = max(0.0, s.line_3_magi - s_thresh)
        _draw_text(doc, SCH1A_TEXT["37"], amt(s.line_3_magi))
        _draw_text(doc, SCH1A_TEXT["38"], amt(s_thresh))
        _draw_text(doc, SCH1A_TEXT["39"], amt(excess_s))
        _draw_text(doc, SCH1A_TEXT["40"], amt(round(excess_s * 0.06, 2)))
        _draw_text(doc, SCH1A_TEXT["41"], amt(s.line_41_senior_per_person))
        _draw_text(doc, SCH1A_TEXT["42a"], amt(s.line_42a_taxpayer_senior))
        _draw_text(doc, SCH1A_TEXT["42b"], amt(s.line_42b_spouse_senior))
    _draw_text(doc, SCH1A_TEXT["43"], amt(s.line_43_senior_deduction))
    _draw_text(doc, SCH1A_TEXT["44"], amt(s.line_44_total_additional_deductions, z=True))


def _fill_schedule_2(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s = res.schedule_2
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, SCH2_TEXT["header_name"], name)
    _draw_text(doc, SCH2_TEXT["header_ssn"], ssn)

    vals = {
        "1a": amt(s.line_1a_excess_aptc),
        "1z": amt(s.line_1z_total_additions),
        "2": amt(s.line_2_amt),
        "3": amt(s.line_3_to_1040_line17, z=s.line_3_to_1040_line17 != 0),
        "4": amt(s.line_4_se_tax),
        "5": amt(s.line_5_early_ira_tax),
        "6": amt(s.line_6_niit),
        "11": amt(s.line_11_addl_medicare_se),
        "13z": amt(s.line_13z_other),
        "14": amt(s.line_13z_other),
        "15": amt(s.line_15_section_a_total),
        "16a": amt(s.line_16a_unreported_tip_tax),
        "16c": amt(s.line_16a_unreported_tip_tax),
        "17a": amt(s.line_17a_household_emp_tax),
        "17b": amt(s.line_17b_addl_medicare_wages),
        "17d": amt(s.line_17a_household_emp_tax + s.line_17b_addl_medicare_wages),
        "20": amt(s.line_20_section_b_total),
        "21": amt(s.line_21_to_1040_line23, z=s.line_21_to_1040_line23 != 0),
    }
    for k, v in vals.items():
        _draw_text(doc, SCH2_TEXT[k], v)


def _fill_schedule_3(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s = res.schedule_3
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, SCH3_TEXT["header_name"], name)
    _draw_text(doc, SCH3_TEXT["header_ssn"], ssn)

    vals = {
        "1": amt(s.line_1_foreign_tax_credit),
        "2": amt(s.line_2_child_dep_care),
        "3": amt(s.line_3_education_nonref),
        "4": amt(s.line_4_savers_credit),
        "6z": amt(s.line_7_other_nonref),
        "7": amt(s.line_7_other_nonref),
        "8": amt(s.line_8_to_1040_line20, z=s.line_8_to_1040_line20 != 0),
        "9": amt(s.line_9_net_ptc),
        "10": amt(s.line_10_extension_payment),
        "11": amt(s.line_11_excess_ss_withheld),
        "12": amt(s.line_12_fuel_tax_credit),
        "13z": amt(s.line_14_other_refundable),
        "14": amt(s.line_14_other_refundable),
        "15": amt(s.line_15_to_1040_line31, z=s.line_15_to_1040_line31 != 0),
    }
    for k, v in vals.items():
        _draw_text(doc, SCH3_TEXT[k], v)


def _fill_form_8962(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    f = res.form_8962
    r_whole = inp.round_whole_dollars
    amt = lambda v, z=False: format_amount(v, r_whole, z)
    name, ssn = _header_name_ssn(inp)
    _draw_text(doc, F8962_TEXT["header_name"], name)
    _draw_text(doc, F8962_TEXT["header_ssn"], ssn)
    _draw_check(doc, F8962_CHECKS["A_mfs"], f.line_a_mfs_exception)

    _draw_text(doc, F8962_TEXT["1"], str(f.line_1_family_size))
    _draw_text(doc, F8962_TEXT["2a"], amt(f.line_2a_taxpayer_magi, z=True))
    _draw_text(doc, F8962_TEXT["2b"], amt(f.line_2b_dependents_magi))
    _draw_text(doc, F8962_TEXT["3"], amt(f.line_3_household_income, z=True))

    _draw_check(doc, F8962_CHECKS["4a_ak"], f.fpl_table_used == "alaska")
    _draw_check(doc, F8962_CHECKS["4b_hi"], f.fpl_table_used == "hawaii")
    _draw_check(doc, F8962_CHECKS["4c_48"], f.fpl_table_used == "48_states")
    _draw_text(doc, F8962_TEXT["4"], amt(f.line_4_fpl_amount, z=True))
    _draw_text(doc, F8962_TEXT["5"], str(f.line_5_fpl_pct))

    _draw_check(doc, F8962_CHECKS["6_yes"], f.line_6_over_400_pct)
    _draw_check(doc, F8962_CHECKS["6_no"], not f.line_6_over_400_pct)
    if not f.line_6_over_400_pct and not f.mfs_ineligible:
        _draw_text(doc, F8962_TEXT["7"], f"{f.line_7_applicable_figure:.4f}")
        _draw_text(doc, F8962_TEXT["8a"], amt(f.line_8a_annual_contribution, z=True))
        _draw_text(doc, F8962_TEXT["8b"], amt(f.line_8b_monthly_contribution, z=True))

    _draw_check(doc, F8962_CHECKS["9_yes"], f.line_9_allocation_or_marriage)
    _draw_check(doc, F8962_CHECKS["9_no"], not f.line_9_allocation_or_marriage)
    _draw_check(doc, F8962_CHECKS["10_yes"], f.line_10_all_months_equal)
    _draw_check(doc, F8962_CHECKS["10_no"], not f.line_10_all_months_equal)

    def _draw_pt2_row(y_top: float, row_obj) -> None:
        row_vals = [
            row_obj.col_a_enrollment,
            row_obj.col_b_slcsp,
            row_obj.col_c_contribution,
            row_obj.col_d_max_assist,
            row_obj.col_e_ptc_allowed,
            row_obj.col_f_aptc_paid,
        ]
        for col_idx, val in enumerate(row_vals):
            x0, x1 = F8962_TABLE_COLS_X[col_idx]
            _draw_text(doc, FieldSpec(0, x0, y_top, x1, 11.0, "right", 8.5), amt(val, z=(col_idx in (3, 4) and val == 0)))

    if f.line_10_all_months_equal and f.line_11_annual_row is not None:
        _draw_pt2_row(420.5, f.line_11_annual_row)
    else:
        for idx, mrow in enumerate(f.monthly_rows[:12]):
            if mrow.col_a_enrollment or mrow.col_b_slcsp or mrow.col_f_aptc_paid:
                _draw_pt2_row(480.5 + idx * 12.0, mrow)

    _draw_text(doc, F8962_TEXT["24"], amt(f.line_24_total_ptc, z=True))
    _draw_text(doc, F8962_TEXT["25"], amt(f.line_25_total_aptc, z=True))
    if f.line_26_net_ptc_to_sch3_9 > 0:
        _draw_text(doc, F8962_TEXT["26"], amt(f.line_26_net_ptc_to_sch3_9))
    elif abs(f.line_24_total_ptc - f.line_25_total_aptc) < 0.005 and f.has_1095a:
        _draw_text(doc, F8962_TEXT["26"], "0")
    if f.line_27_excess_aptc_to_sch2_1a > 0:
        _draw_text(doc, F8962_TEXT["27"], amt(f.line_27_excess_aptc_to_sch2_1a))


def _fill_form_w4(doc: _PdfOverlayDoc, inp: TaxReturnInput, secondary_job: bool = False) -> None:
    w4 = calculate_w4(inp)
    amt = lambda v, z=False: format_amount(v, whole_dollars=False if (v % 1) else True, show_zero=z)

    tp_first = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial}".strip()
    csz = ", ".join(p for p in [inp.city, f"{inp.state.upper()[:2]} {inp.zip_code}".strip()] if p)
    _draw_text(doc, FW4_TEXT["first_mi"], tp_first)
    _draw_text(doc, FW4_TEXT["last"], inp.taxpayer.full_last_name)
    _draw_text(doc, FW4_TEXT["ssn"], format_ssn(inp.taxpayer.ssn))
    _draw_text(doc, FW4_TEXT["address"], f"{inp.street_address} {inp.apt_no}".strip())
    _draw_text(doc, FW4_TEXT["city_state_zip"], csz)

    if w4.step1_filing_status in (FilingStatus.MFJ, FilingStatus.QSS):
        _draw_check(doc, FW4_CHECKS["mfj_qss"], True)
    elif w4.step1_filing_status == FilingStatus.HOH:
        _draw_check(doc, FW4_CHECKS["hoh"], True)
    else:
        _draw_check(doc, FW4_CHECKS["single_mfs"], True)

    if w4.exempt_written and not secondary_job:
        # 2026 Form W-4 Page 2: check the Exempt box and leave Steps 2, 3, and 4 blank.
        _draw_check(doc, FW4_CHECKS["exempt"], True)
    elif secondary_job:
        # IRS Multiple Jobs rule: apply Steps 3 and 4(b) ONLY on the highest-paying job;
        # leave Steps 3 and 4 blank on secondary-job W-4s (keep Step 2(c) if selected).
        _draw_check(doc, FW4_CHECKS["step2c"], w4.step2_checkbox)
        if w4.nra_note_text:
            _draw_text(doc, FW4_TEXT["nra_note"], w4.nra_note_text)
    else:
        _draw_check(doc, FW4_CHECKS["step2c"], w4.step2_checkbox)
        _draw_text(doc, FW4_TEXT["3a"], amt(w4.step3_qualifying_children_credit))
        _draw_text(doc, FW4_TEXT["3b"], amt(w4.step3_other_dependents_credit))
        _draw_text(doc, FW4_TEXT["3_total"], amt(w4.step3_total))
        _draw_text(doc, FW4_TEXT["4a"], amt(w4.step4a_other_income))
        _draw_text(doc, FW4_TEXT["4b"], amt(w4.step4b_deductions))
        _draw_text(doc, FW4_TEXT["4c"], amt(w4.step4c_extra_withholding_per_period))
        if w4.nra_note_text:
            _draw_text(doc, FW4_TEXT["nra_note"], w4.nra_note_text)

    _draw_signature(
        doc,
        0,
        104.0,
        681.5,
        340.0,
        701.0,
        inp.tp_signature_image,
        inp.tp_signature_text,
    )
    _draw_text(doc, FW4_TEXT["emp_sign_date"], _format_sign_date(inp.tp_signature_date))


def _fill_form_1040es(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    es = calculate_1040es(inp, res)
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    ws_vals = {
        "1": amt(es.line_1_expected_agi, z=True),
        "2a": amt(es.line_2a_deductions, z=True),
        "2b": amt(es.line_2b_qbi_deduction),
        "2c": amt(es.line_2c_sch1a_deduction),
        "2d": amt(es.line_2d_total_deductions, z=True),
        "3": amt(es.line_3_taxable_income, z=True),
        "4": amt(es.line_4_tax, z=True),
        "5": amt(es.line_5_amt),
        "6": amt(es.line_6_total_tax_before_credits, z=True),
        "7": amt(es.line_7_nonrefundable_credits),
        "8": amt(es.line_8_tax_after_credits, z=True),
        "9": amt(es.line_9_se_tax),
        "10": amt(es.line_10_other_taxes),
        "11a": amt(es.line_11a_subtotal_taxes, z=True),
        "11b": amt(es.line_11b_refundable_credits),
        "11c": amt(es.line_11c_total_estimated_tax, z=True),
        "12a": amt(es.line_12a_90pct_or_66pct, z=True),
        "12b": amt(es.line_12b_prior_year_safe_harbor) if es.line_12b_prior_year_safe_harbor is not None else "",
        "12c": amt(es.line_12c_required_annual_payment, z=True),
        "13": amt(es.line_13_expected_withholding, z=True),
        "14a": amt(es.line_14a_annual_shortfall_required, z=True),
        "14b": amt(es.line_14b_remaining_balance, z=True),
        "15": amt(es.line_15_quarterly_payment_gross, z=True),
    }
    for k, v in ws_vals.items():
        _draw_text(doc, F1040ES_WS_TEXT[k], v)

    # Fill all 4 Payment Vouchers (pages 13 & 14)
    tp_first = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial}".strip()
    sp_first = f"{inp.spouse.first_name} {inp.spouse.middle_initial}".strip()
    is_mfj = inp.filing_status == FilingStatus.MFJ
    csz = inp.city
    for v in es.vouchers:
        vnum = v["voucher_number"]
        pno, dy = get_1040es_voucher_specs(vnum)
        pay_str = format_amount(v["amount_to_pay"], whole_dollars=False, show_zero=True)
        _draw_text(doc, FieldSpec(pno, 486, 89.0 + dy, 573, 16, "right", 10.5), pay_str)
        _draw_text(doc, FieldSpec(pno, 98, 120.0 + dy, 315, 13, "left", 8.5), tp_first)
        _draw_text(doc, FieldSpec(pno, 321, 120.0 + dy, 460, 13, "left", 8.5), inp.taxpayer.full_last_name)
        _draw_text(doc, FieldSpec(pno, 465, 120.0 + dy, 574, 13, "center", 8.5), format_ssn(inp.taxpayer.ssn))
        if is_mfj:
            _draw_text(doc, FieldSpec(pno, 98, 156.0 + dy, 315, 13, "left", 8.5), sp_first)
            _draw_text(doc, FieldSpec(pno, 321, 156.0 + dy, 460, 13, "left", 8.5), inp.spouse.full_last_name)
            _draw_text(doc, FieldSpec(pno, 465, 156.0 + dy, 574, 13, "center", 8.5), format_ssn(inp.spouse.ssn))
        _draw_text(doc, FieldSpec(pno, 98, 180.0 + dy, 574, 13, "left", 8.5), f"{inp.street_address} {inp.apt_no}".strip())
        _draw_text(doc, FieldSpec(pno, 98, 204.0 + dy, 415, 13, "left", 8.5), csz)
        _draw_text(doc, FieldSpec(pno, 422, 204.0 + dy, 494, 13, "center", 8.5), inp.state.upper()[:2])
        _draw_text(doc, FieldSpec(pno, 501, 204.0 + dy, 574, 13, "left", 8.5), inp.zip_code)
        _draw_text(doc, FieldSpec(pno, 98, 228.0 + dy, 315, 13, "left", 8.0), inp.foreign_country)
        _draw_text(doc, FieldSpec(pno, 321, 228.0 + dy, 460, 13, "left", 8.0), inp.foreign_province)
        _draw_text(doc, FieldSpec(pno, 465, 228.0 + dy, 574, 13, "left", 8.0), inp.foreign_postal)


def _fill_form_4868(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    ext = calculate_4868(inp, res)
    is_mfj = inp.filing_status == FilingStatus.MFJ
    tp_name = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial} {inp.taxpayer.full_last_name}".replace("  ", " ").strip()
    sp_name = f"{inp.spouse.first_name} {inp.spouse.middle_initial} {inp.spouse.full_last_name}".replace("  ", " ").strip()
    names = f"{tp_name} & {sp_name}" if (is_mfj and sp_name) else tp_name

    street_full = f"{inp.street_address} {inp.apt_no}".strip()
    foreign_line = " ".join(p for p in (inp.foreign_country, inp.foreign_province, inp.foreign_postal) if p).strip()

    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)
    _draw_text(doc, F4868_TEXT["1_names"], names)
    _draw_text(doc, F4868_TEXT["address"], street_full)
    if foreign_line:
        _draw_text(doc, F4868_TEXT["address_line2"], foreign_line)
    _draw_text(doc, F4868_TEXT["city"], inp.city)
    _draw_comb(doc, 0, 201.6, 718.0, 18.0, 18.0, 13.5, inp.state.upper()[:2], 2, 8.5)
    _draw_text(doc, F4868_TEXT["zip"], inp.zip_code)
    _draw_text(doc, F4868_TEXT["2_ssn"], format_ssn(inp.taxpayer.ssn))
    if is_mfj:
        _draw_text(doc, F4868_TEXT["3_spouse_ssn"], format_ssn(inp.spouse.ssn))
    _draw_text(doc, F4868_TEXT["4_total_tax"], amt(ext.line_4_total_tax, z=True))
    _draw_text(doc, F4868_TEXT["5_payments"], amt(ext.line_5_total_payments, z=True))
    _draw_text(doc, F4868_TEXT["6_balance_due"], amt(ext.line_6_balance_due, z=True))
    _draw_text(doc, F4868_TEXT["7_amount_paying"], amt(ext.line_7_amount_paying, z=False))
    _draw_check(doc, F4868_CHECKS["8_out_of_country"], ext.out_of_country)
    _draw_check(doc, F4868_CHECKS["9_1040nr"], ext.form_1040nr_no_withholding)


def _fill_form_9465(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    p9 = calculate_9465(inp, res)
    is_mfj = inp.filing_status == FilingStatus.MFJ
    tp_first = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial}".strip()
    sp_first = f"{inp.spouse.first_name} {inp.spouse.middle_initial}".strip()
    csz = f"{inp.city}, {inp.state.upper()[:2]} {inp.zip_code}".strip(" ,")
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    _draw_text(doc, F9465_TEXT["forms_for"], p9.forms_text)
    _draw_text(doc, F9465_TEXT["tax_years"], str(p9.tax_year))
    _draw_text(doc, F9465_TEXT["1a_tp_first"], tp_first)
    _draw_text(doc, F9465_TEXT["1a_tp_last"], inp.taxpayer.full_last_name)
    _draw_text(doc, F9465_TEXT["1a_tp_ssn"], format_ssn(inp.taxpayer.ssn))
    if is_mfj:
        _draw_text(doc, F9465_TEXT["1a_sp_first"], sp_first)
        _draw_text(doc, F9465_TEXT["1a_sp_last"], inp.spouse.full_last_name)
        _draw_text(doc, F9465_TEXT["1a_sp_ssn"], format_ssn(inp.spouse.ssn))
    _draw_text(doc, F9465_TEXT["1a_street"], inp.street_address)
    _draw_text(doc, F9465_TEXT["1a_apt"], inp.apt_no)
    _draw_text(doc, F9465_TEXT["1a_csz"], csz)
    _draw_text(doc, F9465_TEXT["1a_foreign_country"], inp.foreign_country)
    _draw_text(doc, F9465_TEXT["1a_foreign_prov"], inp.foreign_province)
    _draw_text(doc, F9465_TEXT["1a_foreign_zip"], inp.foreign_postal)
    _draw_check(doc, F9465_CHECKS["1b_new_addr"], inp.f9465_new_address_1b)
    _draw_text(doc, F9465_TEXT["2_biz_name"], inp.f9465_sole_prop_name_2)
    _draw_text(doc, F9465_TEXT["2_biz_ein"], inp.f9465_sole_prop_ein_2)
    _draw_text(doc, F9465_TEXT["3_home_phone"], inp.daytime_phone)
    _draw_text(doc, F9465_TEXT["3_best_time"], inp.f9465_best_time_home_3)
    _draw_text(doc, F9465_TEXT["4_work_phone"], inp.f9465_work_phone_4)
    _draw_text(doc, F9465_TEXT["4_work_ext"], inp.f9465_work_ext_4)
    _draw_text(doc, F9465_TEXT["4_best_time"], inp.f9465_work_best_time_4)

    _draw_text(doc, F9465_TEXT["5_amount_owed"], amt(p9.line_5_return_amount_owed, z=True))
    _draw_text(doc, F9465_TEXT["6_addl_bal"], amt(p9.line_6_additional_balances, z=False))
    _draw_text(doc, F9465_TEXT["7_total_bal"], amt(p9.line_7_total_balance, z=True))
    _draw_text(doc, F9465_TEXT["8_payment"], amt(p9.line_8_initial_payment, z=False))
    _draw_text(doc, F9465_TEXT["9_net_owed"], amt(p9.line_9_net_amount_owed, z=True))
    _draw_text(doc, F9465_TEXT["10_monthly"], amt(p9.line_10_proposed_monthly, z=False))
    _draw_text(doc, F9465_TEXT["11_day"], str(p9.line_11_payment_day))
    routing = "".join(ch for ch in (inp.f9465_routing_12a or "") if ch.isdigit())[:9]
    acct = (inp.f9465_account_12b or "").strip()[:17]
    if routing:
        _draw_comb(doc, 0, 136.8, 558.0, 14.4, 14.4, 11.0, routing, 9, 8.5)
    if acct:
        _draw_comb(doc, 0, 136.8, 571.0, 14.4, 14.4, 11.0, acct, 17, 8.5)
    _draw_check(doc, F9465_CHECKS["12c_low_income"], p9.low_income_fee_waiver_checked)

    _draw_signature(doc, 0, 38.0, 712.0, 236.0, 738.0, inp.tp_signature_image, inp.tp_signature_text)
    _draw_text(doc, F9465_TEXT["tp_sig_date"], _format_sign_date(inp.tp_signature_date))
    if is_mfj:
        _draw_signature(doc, 0, 308.0, 712.0, 510.0, 738.0, inp.sp_signature_image, inp.sp_signature_text)
        _draw_text(doc, F9465_TEXT["sp_sig_date"], _format_sign_date(inp.sp_signature_date))


def _fill_schedule_c(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    sc = res.schedule_c
    tp_name = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial} {inp.taxpayer.full_last_name}".replace("  ", " ").strip()
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)
    _draw_text(doc, SCHC_TEXT["name"], tp_name)
    _draw_text(doc, SCHC_TEXT["ssn"], format_ssn(inp.taxpayer.ssn))
    _draw_text(doc, SCHC_TEXT["profession"], inp.sch_c_profession or "Self-Employed / Services")
    code = "".join(ch for ch in (inp.sch_c_business_code or "") if ch.isdigit())[:6]
    if code:
        _draw_comb(doc, 0, 460.8, 120.0, 14.4, 14.4, 11.5, code, 6, 8.5)
    _draw_text(doc, SCHC_TEXT["biz_name"], inp.sch_c_business_name)
    _draw_text(doc, SCHC_TEXT["ein"], inp.sch_c_ein)
    _draw_text(doc, SCHC_TEXT["addr"], inp.street_address)
    _draw_text(doc, SCHC_TEXT["apt"], inp.apt_no)
    _draw_text(doc, SCHC_TEXT["city"], inp.city)
    _draw_text(doc, SCHC_TEXT["state"], inp.state.upper()[:2])
    _draw_text(doc, SCHC_TEXT["zip"], inp.zip_code)
    _draw_check(doc, SCHC_CHECKS["cash"], True)
    _draw_check(doc, SCHC_CHECKS["mat_yes"], True)
    _draw_check(doc, SCHC_CHECKS["at_risk_32a"], sc.line_31_net_profit_or_loss < 0)

    _draw_text(doc, SCHC_TEXT["1"], amt(sc.line_1_gross_receipts, z=True))
    _draw_text(doc, SCHC_TEXT["3"], amt(sc.line_1_gross_receipts, z=True))
    _draw_text(doc, SCHC_TEXT["5"], amt(sc.line_1_gross_receipts, z=True))
    _draw_text(doc, SCHC_TEXT["7"], amt(sc.line_7_gross_income, z=True))
    _draw_text(doc, SCHC_TEXT["8"], amt(sc.line_8_advertising))
    _draw_text(doc, SCHC_TEXT["9"], amt(sc.line_9_car_truck))
    _draw_text(doc, SCHC_TEXT["11"], amt(sc.line_11_contract_labor))
    _draw_text(doc, SCHC_TEXT["15"], amt(sc.line_15_insurance))
    _draw_text(doc, SCHC_TEXT["17"], amt(sc.line_17_legal_prof))
    _draw_text(doc, SCHC_TEXT["18"], amt(sc.line_18_office))
    _draw_text(doc, SCHC_TEXT["22"], amt(sc.line_22_supplies))
    _draw_text(doc, SCHC_TEXT["24a"], amt(sc.line_24a_travel))
    _draw_text(doc, SCHC_TEXT["24b"], amt(sc.line_24b_meals_deductible))
    _draw_text(doc, SCHC_TEXT["25"], amt(sc.line_25_utilities))
    _draw_text(doc, SCHC_TEXT["27b"], amt(sc.line_27b_other_expenses))
    _draw_text(doc, SCHC_TEXT["28"], amt(sc.line_28_total_expenses, z=True))
    _draw_text(doc, SCHC_TEXT["29"], amt(sc.line_29_tentative_profit, z=True))
    _draw_text(doc, SCHC_TEXT["30"], amt(sc.line_30_home_office))
    _draw_text(doc, SCHC_TEXT["31"], amt(sc.line_31_net_profit_or_loss, z=True))


def _fill_schedule_se(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    se = res.schedule_se
    person = inp.spouse if se.se_person_owner == "spouse" else inp.taxpayer
    p_name = f"{person.first_name} {person.middle_initial} {person.full_last_name}".replace("  ", " ").strip()
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)
    _draw_text(doc, SCHSE_TEXT["name"], p_name)
    _draw_text(doc, SCHSE_TEXT["ssn"], format_ssn(person.ssn))
    _draw_text(doc, SCHSE_TEXT["2"], amt(se.line_2_net_profit, z=True))
    _draw_text(doc, SCHSE_TEXT["3"], amt(se.line_3_combined, z=True))
    _draw_text(doc, SCHSE_TEXT["4a"], amt(se.line_4a_9235_pct, z=True))
    _draw_text(doc, SCHSE_TEXT["4c"], amt(se.line_4a_9235_pct, z=True))
    _draw_text(doc, SCHSE_TEXT["6"], amt(se.line_6_total_se_earnings, z=True))
    _draw_text(doc, SCHSE_TEXT["8a"], amt(se.line_8a_w2_ss_wages))
    _draw_text(doc, SCHSE_TEXT["8d"], amt(se.line_8a_w2_ss_wages))
    _draw_text(doc, SCHSE_TEXT["9"], amt(se.line_9_remaining_ss_base, z=True))
    _draw_text(doc, SCHSE_TEXT["10"], amt(se.line_10_ss_tax, z=True))
    _draw_text(doc, SCHSE_TEXT["11"], amt(se.line_11_medicare_tax, z=True))
    _draw_text(doc, SCHSE_TEXT["12"], amt(se.line_12_total_se_tax, z=True))
    _draw_text(doc, SCHSE_TEXT["13"], amt(se.line_13_half_deduction, z=True))


def _fill_schedule_d(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    sd = res.schedule_d
    tp_name = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial} {inp.taxpayer.full_last_name}".replace("  ", " ").strip()
    sp_name = f"{inp.spouse.first_name} {inp.spouse.middle_initial} {inp.spouse.full_last_name}".replace("  ", " ").strip()
    names = f"{tp_name} & {sp_name}" if (inp.filing_status == FilingStatus.MFJ and sp_name) else tp_name
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    _draw_text(doc, SCHD_TEXT["name"], names)
    _draw_text(doc, SCHD_TEXT["ssn"], format_ssn(inp.taxpayer.ssn))
    _draw_check(doc, SCHD_CHECKS["qof_no"], True)

    if sd.st_reported_proceeds or sd.st_reported_basis:
        _draw_text(doc, SCHD_TEXT["1b_d"], amt(sd.st_reported_proceeds, z=True))
        _draw_text(doc, SCHD_TEXT["1b_e"], amt(sd.st_reported_basis, z=True))
        _draw_text(doc, SCHD_TEXT["1b_g"], amt(sd.st_reported_adj))
        _draw_text(doc, SCHD_TEXT["1b_h"], amt(sd.st_reported_gain, z=True))
    if sd.st_unreported_proceeds or sd.st_unreported_basis:
        _draw_text(doc, SCHD_TEXT["2_d"], amt(sd.st_unreported_proceeds, z=True))
        _draw_text(doc, SCHD_TEXT["2_e"], amt(sd.st_unreported_basis, z=True))
        _draw_text(doc, SCHD_TEXT["2_g"], amt(sd.st_unreported_adj))
        _draw_text(doc, SCHD_TEXT["2_h"], amt(sd.st_unreported_gain, z=True))
    _draw_text(doc, SCHD_TEXT["6"], amt(sd.line_6_st_carryover))
    _draw_text(doc, SCHD_TEXT["7"], amt(sd.line_7_net_st, z=True))

    if sd.lt_reported_proceeds or sd.lt_reported_basis:
        _draw_text(doc, SCHD_TEXT["8b_d"], amt(sd.lt_reported_proceeds, z=True))
        _draw_text(doc, SCHD_TEXT["8b_e"], amt(sd.lt_reported_basis, z=True))
        _draw_text(doc, SCHD_TEXT["8b_g"], amt(sd.lt_reported_adj))
        _draw_text(doc, SCHD_TEXT["8b_h"], amt(sd.lt_reported_gain, z=True))
    if sd.lt_unreported_proceeds or sd.lt_unreported_basis:
        _draw_text(doc, SCHD_TEXT["9_d"], amt(sd.lt_unreported_proceeds, z=True))
        _draw_text(doc, SCHD_TEXT["9_e"], amt(sd.lt_unreported_basis, z=True))
        _draw_text(doc, SCHD_TEXT["9_g"], amt(sd.lt_unreported_adj))
        _draw_text(doc, SCHD_TEXT["9_h"], amt(sd.lt_unreported_gain, z=True))
    _draw_text(doc, SCHD_TEXT["13"], amt(sd.line_13_cap_gain_dist))
    _draw_text(doc, SCHD_TEXT["14"], amt(sd.line_14_lt_carryover))
    _draw_text(doc, SCHD_TEXT["15"], amt(sd.line_15_net_lt, z=True))

    _draw_text(doc, SCHD_TEXT["16"], amt(sd.line_16_combined, z=True))
    both_gains = sd.line_15_net_lt > 0 and sd.line_16_combined > 0
    _draw_check(doc, SCHD_CHECKS["17_yes"], both_gains)
    _draw_check(doc, SCHD_CHECKS["17_no"], not both_gains)
    if sd.line_16_combined < 0:
        _draw_text(doc, SCHD_TEXT["21"], amt(sd.line_21_allowable_to_1040, z=True))


def _return_names_and_ssn(inp: TaxReturnInput) -> tuple[str, str]:
    tp_name = f"{inp.taxpayer.first_name} {inp.taxpayer.middle_initial} {inp.taxpayer.full_last_name}".replace("  ", " ").strip()
    sp_name = f"{inp.spouse.first_name} {inp.spouse.middle_initial} {inp.spouse.full_last_name}".replace("  ", " ").strip()
    names = f"{tp_name} & {sp_name}" if (inp.filing_status == FilingStatus.MFJ and sp_name) else tp_name
    return names, format_ssn(inp.taxpayer.ssn)


def _fill_schedule_8812(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s8 = res.schedule_8812
    names, ssn = _return_names_and_ssn(inp)
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    _draw_text(doc, SCH8812_TEXT["name"], names)
    _draw_text(doc, SCH8812_TEXT["ssn"], ssn)
    _draw_text(doc, SCH8812_TEXT["1"], amt(s8.line_1_agi, z=True))
    _draw_text(doc, SCH8812_TEXT["2a"], amt(s8.line_2a_pr_excluded))
    _draw_text(doc, SCH8812_TEXT["2b"], amt(s8.line_2b_2555))
    _draw_text(doc, SCH8812_TEXT["2c"], amt(s8.line_2c_4563))
    _draw_text(doc, SCH8812_TEXT["2d"], amt(s8.line_2d_total_excl))
    _draw_text(doc, SCH8812_TEXT["3"], amt(s8.line_3_magi, z=True))
    _draw_text(doc, SCH8812_TEXT["4"], str(s8.line_4_ctc_children))
    _draw_text(doc, SCH8812_TEXT["5"], amt(s8.line_5_ctc_gross, z=True))
    _draw_text(doc, SCH8812_TEXT["6"], str(s8.line_6_other_dependents))
    _draw_text(doc, SCH8812_TEXT["7"], amt(s8.line_7_odc_gross, z=True))
    _draw_text(doc, SCH8812_TEXT["8"], amt(s8.line_8_total_gross, z=True))
    _draw_text(doc, SCH8812_TEXT["9"], amt(s8.line_9_threshold, z=True))
    _draw_text(doc, SCH8812_TEXT["10"], amt(s8.line_10_excess_rounded, z=True))
    _draw_text(doc, SCH8812_TEXT["11"], amt(s8.line_11_reduction, z=True))
    _draw_check(doc, SCH8812_CHECKS["12_yes"], s8.line_12_yes)
    _draw_check(doc, SCH8812_CHECKS["12_no"], not s8.line_12_yes)
    if s8.line_12_yes:
        _draw_text(doc, SCH8812_TEXT["12"], amt(s8.line_12_allowed, z=True))
        _draw_text(doc, SCH8812_TEXT["13"], amt(s8.line_13_credit_limit, z=True))
        _draw_text(doc, SCH8812_TEXT["14"], amt(s8.line_14_ctc_odc_to_1040_19, z=True))

    if s8.has_part_ii:
        _draw_text(doc, SCH8812_TEXT["16a"], amt(s8.line_16a_remaining, z=True))
        _draw_text(doc, SCH8812_TEXT["16b_count"], str(s8.line_4_ctc_children))
        _draw_text(doc, SCH8812_TEXT["16b"], amt(s8.line_16b_cap, z=True))
        _draw_text(doc, SCH8812_TEXT["17"], amt(s8.line_17_smaller, z=True))
        _draw_text(doc, SCH8812_TEXT["18a"], amt(s8.line_18a_earned_income, z=True))
        _draw_text(doc, SCH8812_TEXT["18b"], amt(s8.line_18b_combat_pay))
        _draw_check(doc, SCH8812_CHECKS["19_yes"], s8.line_19_yes)
        _draw_check(doc, SCH8812_CHECKS["19_no"], not s8.line_19_yes)
        if s8.line_19_yes:
            _draw_text(doc, SCH8812_TEXT["19"], amt(s8.line_19_excess_earned, z=True))
        _draw_text(doc, SCH8812_TEXT["20"], amt(s8.line_20_15pct, z=True))
        next_yes = s8.line_16b_cap >= 5_100.0
        _draw_check(doc, SCH8812_CHECKS["next_yes"], next_yes)
        _draw_check(doc, SCH8812_CHECKS["next_no"], not next_yes)
        if s8.used_part_iib:
            _draw_text(doc, SCH8812_TEXT["21"], amt(s8.line_21_payroll_withheld, z=True))
            _draw_text(doc, SCH8812_TEXT["22"], amt(s8.line_22_se_payroll, z=True))
            _draw_text(doc, SCH8812_TEXT["23"], amt(s8.line_23_total_payroll, z=True))
            _draw_text(doc, SCH8812_TEXT["24"], amt(s8.line_24_eic_excess_ss, z=True))
            _draw_text(doc, SCH8812_TEXT["25"], amt(s8.line_25_net_payroll, z=True))
            _draw_text(doc, SCH8812_TEXT["26"], amt(s8.line_26_larger, z=True))
        _draw_text(doc, SCH8812_TEXT["27"], amt(s8.line_27_actc_to_1040_28, z=True))


def _fill_schedule_b(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    sb = res.schedule_b
    names, ssn = _return_names_and_ssn(inp)
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    _draw_text(doc, SCHB_TEXT["name"], names)
    _draw_text(doc, SCHB_TEXT["ssn"], ssn)

    def _pack_rows(rows: list[tuple[str, float]], max_rows: int) -> list[tuple[str, float]]:
        if len(rows) <= max_rows:
            return rows
        head = rows[: max_rows - 1]
        tail_sum = round(sum(val for _, val in rows[max_rows - 1 :]), 2)
        return [*head, ("Additional payers (combined)", tail_sum)]

    for idx, (payer, val) in enumerate(_pack_rows(sb.interest_rows, len(SCHB_PART1_ROWS))):
        p_spec, a_spec = SCHB_PART1_ROWS[idx]
        _draw_text(doc, p_spec, payer)
        _draw_text(doc, a_spec, amt(val, z=True))

    _draw_text(doc, SCHB_TEXT["2"], amt(sb.line_2_total_interest, z=True))
    _draw_text(doc, SCHB_TEXT["3"], amt(sb.line_3_excluded_bonds))
    _draw_text(doc, SCHB_TEXT["4"], amt(sb.line_4_taxable_interest, z=True))

    for idx, (payer, val) in enumerate(_pack_rows(sb.dividend_rows, len(SCHB_PART2_ROWS))):
        p_spec, a_spec = SCHB_PART2_ROWS[idx]
        _draw_text(doc, p_spec, payer)
        _draw_text(doc, a_spec, amt(val, z=True))

    _draw_text(doc, SCHB_TEXT["6"], amt(sb.line_6_total_dividends, z=True))

    _draw_check(doc, SCHB_CHECKS["7a_1_yes"], sb.line_7a_foreign_account)
    _draw_check(doc, SCHB_CHECKS["7a_1_no"], not sb.line_7a_foreign_account)
    if sb.line_7a_foreign_account:
        _draw_check(doc, SCHB_CHECKS["7a_2_yes"], sb.line_7a_must_file_fbar)
        _draw_check(doc, SCHB_CHECKS["7a_2_no"], not sb.line_7a_must_file_fbar)
        if sb.line_7a_must_file_fbar and sb.line_7b_foreign_country:
            _draw_text(doc, SCHB_TEXT["7b"], sb.line_7b_foreign_country)
    _draw_check(doc, SCHB_CHECKS["8_yes"], sb.line_8_foreign_trust)
    _draw_check(doc, SCHB_CHECKS["8_no"], not sb.line_8_foreign_trust)


def _fill_schedule_eic(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    names, ssn = _return_names_and_ssn(inp)
    _draw_text(doc, SCHEIC_TEXT["name"], names)
    _draw_text(doc, SCHEIC_TEXT["ssn"], ssn)

    eic_children = [
        d
        for d in inp.dependents
        if d.qualifies_eic
        and d.has_valid_ssn
        and d.lived_in_us_more_than_half_2026
        and int(getattr(d, "months_lived_in_us_2026", 12)) >= 6
    ][:3]

    for idx, child in enumerate(eic_children):
        col = SCHEIC_CHILD_COLS[idx]
        full_name = f"{child.first_name} {child.full_last_name}".strip()
        _draw_text(doc, col["name"], full_name)
        _draw_text(doc, col["ssn"], format_ssn(child.ssn))

        birth_year = child.dob.strip()[:4] if child.dob and len(child.dob.strip()) >= 4 else ""
        if birth_year.isdigit() and len(birth_year) == 4:
            for d_idx, ch in enumerate(birth_year):
                _draw_text(doc, col["year_digits"][d_idx], ch)

        age = age_at_end_of_year(child.dob, inp.tax_year)
        if age is not None and age >= 19:
            is_stu = bool(child.full_time_student and age < 24)
            _draw_check(doc, col["4a_yes"], is_stu)
            _draw_check(doc, col["4a_no"], not is_stu)
            if not is_stu:
                is_dis = bool(child.permanently_totally_disabled)
                _draw_check(doc, col["4b_yes"], is_dis)
                _draw_check(doc, col["4b_no"], not is_dis)

        _draw_text(doc, col["rel"], child.relationship.strip())
        months = max(1, min(12, int(getattr(child, "months_lived_in_us_2026", 12))))
        if months == 6 and child.lived_with_taxpayer_more_than_half_2026:
            months = 7
        _draw_text(doc, col["months"], str(months))


def _fill_schedule_3a(doc: _PdfOverlayDoc, inp: TaxReturnInput, res: Form1040Result) -> None:
    s3a = res.schedule_3a
    names, ssn = _return_names_and_ssn(inp)
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)

    _draw_text(doc, SCH3A_TEXT["name"], names)
    _draw_text(doc, SCH3A_TEXT["ssn"], ssn)
    _draw_text(doc, SCH3A_TEXT["1a"], amt(s3a.line_1a_1040_32a, z=True))
    _draw_text(doc, SCH3A_TEXT["1b"], amt(s3a.line_1b_1040_31, z=True))
    _draw_text(doc, SCH3A_TEXT["2"], amt(s3a.line_2_net_credits, z=True))
    _draw_text(doc, SCH3A_TEXT["3"], amt(s3a.line_3_1040_24a, z=True))
    _draw_text(doc, SCH3A_TEXT["4"], amt(s3a.line_4_sch2_20, z=True))
    _draw_text(doc, SCH3A_TEXT["5"], amt(s3a.line_5_diff, z=True))
    _draw_check(doc, SCH3A_CHECKS["6_yes"], s3a.line_6_yes)
    _draw_check(doc, SCH3A_CHECKS["6_no"], not s3a.line_6_yes)
    _draw_text(doc, SCH3A_TEXT["6"], amt(s3a.line_6_federal_public_benefit, z=True))
    if s3a.line_6_yes:
        _draw_check(doc, SCH3A_CHECKS["7_yes"], s3a.line_7_want_benefit)
        _draw_check(doc, SCH3A_CHECKS["7_no"], not s3a.line_7_want_benefit)
        if s3a.line_7_want_benefit:
            _draw_check(doc, SCH3A_CHECKS["8_yes"], s3a.line_8_eligible)
            _draw_check(doc, SCH3A_CHECKS["8_no"], not s3a.line_8_eligible)
            _draw_text(doc, SCH3A_TEXT["8"], amt(s3a.line_8_line_32b_disallowed, z=True))


def _fill_form_8949(tpl_doc: _PdfOverlayDoc, inp: TaxReturnInput) -> _PdfOverlayDoc:
    names, ssn = _return_names_and_ssn(inp)
    amt = lambda v, z=False: format_amount(v, whole_dollars=inp.round_whole_dollars, show_zero=z)
    pages = build_form_8949_pages(inp.form_1099_bs)

    if not pages:
        for pno in (0, 1):
            header, _b, _r, _t = get_f8949_specs(pno)
            h_name = FieldSpec(pno, header["name"].x0, header["name"].y_top, header["name"].x1, header["name"].height, "left", 9.0)
            h_ssn = FieldSpec(pno, header["ssn"].x0, header["ssn"].y_top, header["ssn"].x1, header["ssn"].height, "center", 9.0)
            _draw_text(tpl_doc, h_name, names)
            _draw_text(tpl_doc, h_ssn, ssn)
        return tpl_doc

    tpl_bytes = tpl_doc.template_bytes
    assert tpl_bytes is not None
    out_doc = _PdfOverlayDoc()
    for p in pages:
        part_idx = 0 if p.term == "short" else 1
        tmp = _PdfOverlayDoc(tpl_bytes, page_indices=[part_idx])
        header, boxes, row_specs, total_specs = get_f8949_specs(part_idx)

        _draw_text(tmp, header["name"], names)
        _draw_text(tmp, header["ssn"], ssn)
        if p.box in boxes:
            _draw_check(tmp, boxes[p.box], True)

        for r_idx, row in enumerate(p.rows[:11]):
            sp = row_specs[r_idx]
            _draw_text(tmp, sp["a"], row.description)
            _draw_text(tmp, sp["b"], row.date_acquired)
            _draw_text(tmp, sp["c"], row.date_sold)
            _draw_text(tmp, sp["d"], amt(row.proceeds, z=True))
            _draw_text(tmp, sp["e"], amt(row.cost_basis, z=True))
            if row.adj_code:
                _draw_text(tmp, sp["f"], row.adj_code)
            if row.adjustment != 0.0:
                _draw_text(tmp, sp["g"], amt(row.adjustment))
            _draw_text(tmp, sp["h"], amt(row.gain_or_loss, z=True))

        _draw_text(tmp, total_specs["d"], amt(p.total_proceeds, z=True))
        _draw_text(tmp, total_specs["e"], amt(p.total_basis, z=True))
        if p.total_adjustment != 0.0:
            _draw_text(tmp, total_specs["g"], amt(p.total_adjustment))
        _draw_text(tmp, total_specs["h"], amt(p.total_gain_or_loss, z=True))

        out_doc.append_doc(tmp)

    return out_doc


def _resolve_template_path(kind: FormKind, tax_year: int) -> Path:
    """Resolve year-specific IRS blank PDF template, falling back to bundled 2026 baseline."""
    base_name = TEMPLATE_FILES[kind]
    if tax_year != 2026:
        year_name = base_name.replace("_2026.pdf", f"_{int(tax_year)}.pdf")
        year_path = TEMPLATES_DIR / year_name
        if year_path.exists():
            return year_path
    return TEMPLATES_DIR / base_name


@lru_cache(maxsize=16)
def _read_template_bytes(path_str: str) -> bytes:
    return Path(path_str).read_bytes()


def _fill_doc_for_kind(
    kind: FormKind,
    inp: TaxReturnInput,
    res: Form1040Result,
) -> _PdfOverlayDoc:
    tpl_path = _resolve_template_path(kind, inp.tax_year)
    doc = _PdfOverlayDoc(_read_template_bytes(str(tpl_path)))
    if kind == "1040":
        _fill_form_1040(doc, inp, res)
    elif kind == "schedule_a":
        _fill_schedule_a(doc, inp, res)
    elif kind == "schedule_b":
        _fill_schedule_b(doc, inp, res)
    elif kind == "schedule_1":
        _fill_schedule_1(doc, inp, res)
    elif kind == "schedule_1a":
        _fill_schedule_1a(doc, inp, res)
    elif kind == "schedule_2":
        _fill_schedule_2(doc, inp, res)
    elif kind == "schedule_3":
        _fill_schedule_3(doc, inp, res)
    elif kind == "schedule_3a":
        _fill_schedule_3a(doc, inp, res)
    elif kind == "schedule_c":
        _fill_schedule_c(doc, inp, res)
    elif kind == "schedule_se":
        _fill_schedule_se(doc, inp, res)
    elif kind == "schedule_d":
        _fill_schedule_d(doc, inp, res)
    elif kind == "8949":
        return _fill_form_8949(doc, inp)
    elif kind == "schedule_eic":
        _fill_schedule_eic(doc, inp, res)
    elif kind == "schedule_8812":
        _fill_schedule_8812(doc, inp, res)
    elif kind == "8962":
        _fill_form_8962(doc, inp, res)
    elif kind == "w4":
        _fill_form_w4(doc, inp, secondary_job=False)
    elif kind == "w4_secondary":
        _fill_form_w4(doc, inp, secondary_job=True)
    elif kind == "1040es":
        _fill_form_1040es(doc, inp, res)
    elif kind == "4868":
        _fill_form_4868(doc, inp, res)
    elif kind == "9465":
        _fill_form_9465(doc, inp, res)
    return doc


def generate_form_pdf_bytes(
    inp: TaxReturnInput,
    kind: FormKind,
    res: Form1040Result | None = None,
) -> bytes:
    """Fill a single official IRS PDF template and return raw PDF bytes in RAM."""
    calc = res if res is not None else calculate_return(inp)
    doc = _fill_doc_for_kind(kind, inp, calc)
    writer = pypdf.PdfWriter()
    doc.write_to_writer(writer)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def generate_form_pdf(
    inp: TaxReturnInput,
    kind: FormKind,
    output_path: Path,
    res: Form1040Result | None = None,
) -> Path:
    """Fill a single official 2026 IRS PDF template and save to output_path."""
    raw = generate_form_pdf_bytes(inp, kind, res=res)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(raw)
    return output_path


def generate_all_packet_pdf(
    inp: TaxReturnInput,
    output_path: Path,
    include_unused_schedules: bool = False,
    res: Form1040Result | None = None,
) -> Path:
    """Generate a combined 2026 Federal Tax Return PDF in IRS Attachment Sequence order."""
    calc = res if res is not None else calculate_return(inp)
    writer = pypdf.PdfWriter()

    def _append(kind: FormKind) -> None:
        sub = _fill_doc_for_kind(kind, inp, calc)
        sub.write_to_writer(writer)

    _append("1040")

    # Determine applicable schedules in IRS sequence order (01, 1A, 02, 03)
    s1 = calc.schedule_1
    has_s1 = include_unused_schedules or any([
        s1.top_1099k_error_or_loss,
        s1.line_10_additional_income,
        s1.line_26_total_adjustments,
        s1.line_3_business_income,
        s1.line_7_unemployment,
        s1.line_8s_medicaid_nontaxable,
    ])
    has_s1a = include_unused_schedules or (calc.schedule_1a.line_44_total_additional_deductions > 0)
    s2 = calc.schedule_2
    has_s2 = include_unused_schedules or (s2.line_3_to_1040_line17 > 0 or s2.line_21_to_1040_line23 > 0)
    s3 = calc.schedule_3
    has_s3 = include_unused_schedules or (s3.line_8_to_1040_line20 > 0 or s3.line_15_to_1040_line31 > 0)

    has_sa = include_unused_schedules or calc.std_ded_detail.is_itemizing
    has_sb = include_unused_schedules or calc.schedule_b.has_schedule_b
    has_s3a = include_unused_schedules or calc.schedule_3a.has_schedule_3a
    has_8949 = include_unused_schedules or len(inp.form_1099_bs) > 0
    has_eic = include_unused_schedules or (calc.eic_detail.eligible and calc.eic_detail.qualifying_children_count > 0)
    has_8812 = include_unused_schedules or calc.schedule_8812.has_schedule_8812

    if has_s1:
        _append("schedule_1")
    if has_s1a:
        _append("schedule_1a")
    if has_s2:
        _append("schedule_2")
    if has_s3:
        _append("schedule_3")
    if has_s3a:
        _append("schedule_3a")
    if has_sa:
        _append("schedule_a")
    if has_sb:
        _append("schedule_b")
    if include_unused_schedules or calc.schedule_c.has_schedule_c:
        _append("schedule_c")
    if include_unused_schedules or calc.schedule_d.has_schedule_d:
        _append("schedule_d")
    if has_8949:
        _append("8949")
    if include_unused_schedules or calc.schedule_se.has_schedule_se:
        _append("schedule_se")
    if has_eic:
        _append("schedule_eic")
    if has_8812:
        _append("schedule_8812")
    if include_unused_schedules or calc.form_8962.has_1095a:
        _append("8962")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as fh:
        writer.write(fh)
    return output_path
