"""Bilingual (English + Spanish) Liability Waiver & Unpaid Assistance PDF generator (ReportLab)."""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.engine.models import FilingStatus, TaxReturnInput

LETTER_WIDTH, LETTER_HEIGHT = letter

_FILING_STATUS_LABELS: dict[FilingStatus, tuple[str, str]] = {
    FilingStatus.SINGLE: ("Single", "Soltero(a)"),
    FilingStatus.MFJ: ("Married Filing Jointly", "Casado(a) Declarando en Conjunto"),
    FilingStatus.MFS: ("Married Filing Separately", "Casado(a) Declarando por Separado"),
    FilingStatus.HOH: ("Head of Household", "Cabeza de Familia"),
    FilingStatus.QSS: ("Qualifying Surviving Spouse", "Cónyuge Sobreviviente Calificado"),
}

_NAVY = colors.HexColor("#1e3a8a")
_BLUE = colors.HexColor("#1d4ed8")
_SLATE_900 = colors.HexColor("#0f172a")
_SLATE_800 = colors.HexColor("#1e293b")
_SLATE_700 = colors.HexColor("#334155")
_SLATE_600 = colors.HexColor("#475569")
_SLATE_500 = colors.HexColor("#64748b")
_BORDER = colors.HexColor("#cbd5e1")
_META_BG = colors.HexColor("#f8fafc")
_NOTICE_BG = colors.HexColor("#eff6ff")


def _format_person_name(first: str, middle: str, last: str) -> str:
    parts = [p.strip() for p in (first, middle, last) if p and p.strip()]
    return " ".join(parts)


def _escape_or_blank(value: str, fallback: str) -> str:
    clean = (value or "").strip()
    return html.escape(clean) if clean else fallback


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "eyebrow": ParagraphStyle(
            "eyebrow",
            fontName="Helvetica-Bold",
            fontSize=8.0,
            leading=10.5,
            textColor=_BLUE,
            spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=12.6,
            leading=15.4,
            textColor=_SLATE_900,
            spaceAfter=2.5,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="Helvetica",
            fontSize=8.6,
            leading=11.0,
            textColor=_SLATE_600,
            spaceAfter=4,
        ),
        "meta": ParagraphStyle(
            "meta",
            fontName="Helvetica",
            fontSize=8.6,
            leading=12.2,
            textColor=_SLATE_900,
        ),
        "clause_title": ParagraphStyle(
            "clause_title",
            fontName="Helvetica-Bold",
            fontSize=9.2,
            leading=11.8,
            textColor=_NAVY,
            spaceBefore=5.5,
            spaceAfter=1.5,
        ),
        "clause_body": ParagraphStyle(
            "clause_body",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.6,
            textColor=_SLATE_800,
            alignment=TA_JUSTIFY,
            spaceAfter=2,
        ),
        "notice": ParagraphStyle(
            "notice",
            fontName="Helvetica",
            fontSize=8.3,
            leading=11.2,
            textColor=_NAVY,
            alignment=TA_LEFT,
        ),
        "sig_val": ParagraphStyle(
            "sig_val",
            fontName="Helvetica",
            fontSize=8.5,
            leading=10.5,
            textColor=_SLATE_900,
        ),
        "sig_caption": ParagraphStyle(
            "sig_caption",
            fontName="Helvetica",
            fontSize=7.7,
            leading=9.6,
            textColor=_SLATE_600,
        ),
        "footer": ParagraphStyle(
            "footer",
            fontName="Helvetica",
            fontSize=7.4,
            leading=9.5,
            textColor=_SLATE_500,
            alignment=TA_CENTER,
        ),
    }


def _build_page_flowables(
    *,
    lang: str,
    taxpayer_name: str,
    spouse_name: str,
    assistant_name: str,
    filing_status_label: str,
    tax_year: int,
    generated_date: str,
    is_mfj: bool,
    st: dict[str, ParagraphStyle],
    avail_w: float,
) -> list[Any]:
    is_es = lang == "es"
    tp_html = _escape_or_blank(taxpayer_name, "______________________________________")
    sp_html = _escape_or_blank(spouse_name, "______________________________________")
    asst_html = _escape_or_blank(
        assistant_name,
        "______________________________________ <i>(Asistente Técnico Gratuito — Opcional)</i>"
        if is_es
        else "______________________________________ <i>(Unpaid Software Assistant — Optional)</i>",
    )

    if not is_es:
        eyebrow = "BILINGUAL DOCUMENT — PAGE 1 OF 2 (ENGLISH)  |  DOCUMENTO BILINGÜE (ESPAÑOL EN PÁG. 2)"
        title = "ACKNOWLEDGMENT OF UNPAID TECHNICAL ASSISTANCE, TAXPAYER RESPONSIBILITY &amp; RELEASE OF LIABILITY"
        subtitle = f"For Use with IRS Form 1040 (Tax Year {tax_year}) — Prepared Using TaxPrep Local Desktop Software"
        meta_lines = [
            f"<b>Taxpayer Full Name:</b> {tp_html}",
            *(
                [f"<b>Spouse Name (MFJ):</b> {sp_html}"]
                if is_mfj
                else []
            ),
            f"<b>Technical Assistant:</b> {asst_html}",
            f"<b>Tax Year / Filing Status:</b> {tax_year}  |  {html.escape(filing_status_label)}",
            f"<b>Document Date:</b> {html.escape(generated_date)}",
        ]
        clauses = [
            (
                "1. Non-Professional &amp; Unlicensed Status (No CPA, EA, Attorney, or Paid Preparer)",
                'The undersigned Taxpayer acknowledges and understands that the person providing software assistance named above '
                '(the "Assistant") is <b>not</b> a Certified Public Accountant (CPA), Enrolled Agent (EA), licensed tax '
                'attorney, or IRS-registered Paid Tax Return Preparer, and does not hold or act under a Preparer Tax Identification '
                'Number (PTIN) for compensation. The Assistant does not provide professional tax, accounting, financial, or legal advice.',
            ),
            (
                "2. Strictly Unpaid Software &amp; Data-Entry Assistance Only (IRC § 7701(a)(36))",
                "Any assistance provided by the Assistant consists solely of voluntary, unpaid, free-of-charge technical software "
                "navigation and clerical data entry into TaxPrep Local. Neither the Assistant nor any related party has charged, "
                "requested, or accepted any fee, payment, gift, or compensation whatsoever. Under federal tax law, preparing a return "
                "for compensation requires an active PTIN and Paid Preparer signature.",
            ),
            (
                "3. Taxpayer-Supplied Information &amp; No Independent Verification",
                "All personal details, income records (W-2, 1099, etc.), dependent data, deductions, credits, and bank details "
                "entered into the draft IRS Form 1040 and accompanying schedules were furnished exclusively by the Taxpayer. "
                "The Assistant has made no audit, independent verification, or representation regarding the accuracy, completeness, "
                "or legal eligibility of any figure or tax position.",
            ),
            (
                "4. Sole Taxpayer Duty to Review Entire Form 1040 &amp; Corroborate with a CPA Before Filing",
                "The Taxpayer agrees and accepts that <b>reviewing, verifying, and confirming the entire completed Form 1040 and all "
                "attached schedules in full is 100% the Taxpayer's sole responsibility</b>, not the Assistant's. Before "
                "signing or submitting any tax return to the Internal Revenue Service (IRS), the Taxpayer is expressly advised to "
                "<b>have the complete Form 1040 corroborated and verified by a licensed CPA or authorized tax preparer</b>. "
                "Filing the return without independent professional review is strictly at the Taxpayer's own risk.",
            ),
            (
                "5. Assumption of Risk, Release of Liability &amp; Hold Harmless",
                "<b>To the fullest extent permitted by applicable federal and state law</b>, the Taxpayer knowingly assumes all risks "
                "arising from using draft forms generated by the software and irrevocably releases, acquits, and agrees to hold "
                "harmless the Assistant from any civil liability, claims, tax deficiencies, interest, IRS penalties, disallowances, "
                "or damages arising from data-entry errors, omissions, software limitations, or filing choices.",
            ),
        ]
        notice = (
            "<b>Important Legal Scope Notice:</b> This private agreement governs civil responsibility between the undersigned "
            "Taxpayer and Assistant only. It does not bind the IRS, limit federal tax collection from the Taxpayer, or apply to "
            "intentional fraud, deception, or willful misconduct under IRC §§ 6701 or 7206(2)."
        )
        sig_rows_spec = [
            ("Taxpayer Signature (Accepting Terms)", taxpayer_name, "Printed Name", "Date"),
            *(
                [("Spouse Signature", spouse_name, "Printed Name", "Date")]
                if is_mfj
                else []
            ),
            ("Unpaid Technical Assistant Signature (Optional)", assistant_name, "Printed Name", "Date"),
        ]
        footer = (
            "TaxPrep Local — Bilingual Unpaid Assistance &amp; Liability Waiver — "
            "Retain a signed copy for your personal records (do not attach to IRS Form 1040)."
        )
    else:
        eyebrow = "DOCUMENTO BILINGÜE — PÁGINA 2 DE 2 (ESPAÑOL)  |  BILINGUAL DOCUMENT (ENGLISH ON PAGE 1)"
        title = "ACUSE DE ASISTENCIA TÉCNICA GRATUITA, RESPONSABILIDAD DEL CONTRIBUYENTE Y EXENCIÓN DE RESPONSABILIDAD"
        subtitle = f"Para uso con el Formulario IRS 1040 (Año Fiscal {tax_year}) — Generado con el Software TaxPrep Local"
        meta_lines = [
            f"<b>Nombre del Contribuyente:</b> {tp_html}",
            *(
                [f"<b>Nombre del Cónyuge:</b> {sp_html}"]
                if is_mfj
                else []
            ),
            f"<b>Asistente Técnico:</b> {asst_html}",
            f"<b>Año / Estado Civil:</b> {tax_year}  |  {html.escape(filing_status_label)}",
            f"<b>Fecha del Documento:</b> {html.escape(generated_date)}",
        ]
        clauses = [
            (
                "1. Estatus No Profesional y Sin Licencia (No es CPA, EA, Abogado ni Preparador Pagado)",
                'El Contribuyente abajo firmante reconoce y comprende expresamente que la persona que brinda apoyo técnico arriba '
                'nombrada (el "Asistente") <b>no</b> es Contador Público Autorizado o Certificado (CPA), Agente Registrado (EA), '
                'abogado fiscal ni Preparador Remunerado registrado ante el IRS (no posee ni actúa bajo un PTIN por remuneración), y no '
                'brinda asesoría contable, tributaria, financiera ni legal.',
            ),
            (
                "2. Asistencia Técnica Estrictamente Gratuita de Uso de Software (IRC § 7701(a)(36))",
                "El apoyo prestado consiste exclusivamente en asistencia técnica gratuita, voluntaria y sin costo alguno para operar el "
                "programa informático TaxPrep Local e ingresar datos proporcionados por el Contribuyente. Ni el Asistente ni ningún "
                "tercero ha cobrado, solicitado o recibido tarifa, pago, propina ni compensación alguna. Conforme a la ley federal, quien "
                "prepare declaraciones por compensación debe contar con un PTIN activo y firmar como Preparador Pagado.",
            ),
            (
                "3. Información Suministrada por el Contribuyente y Sin Auditoría",
                "Todos los datos personales, ingresos (W-2, 1099, etc.), dependientes, deducciones, créditos y cuentas bancarias "
                "ingresados en el borrador del Formulario 1040 y sus anexos fueron suministrados únicamente por el Contribuyente. El "
                "Asistente no ha auditado, verificado de forma independiente ni certificado la exactitud o elegibilidad legal de ningún monto.",
            ),
            (
                "4. Responsabilidad Total de Revisar el Formulario 1040 y Corroborar con un CPA",
                "El Contribuyente acepta expresamente que <b>revisar, verificar y comprobar en su totalidad el Formulario 1040 y todos "
                "sus anexos es 100% responsabilidad exclusiva del Contribuyente</b>, y no del Asistente. Antes de firmar o someter cualquier "
                "declaración ante el IRS, se recomienda expresamente al Contribuyente <b>corroborar y validar el documento completo con un "
                "CPA autorizado o preparador profesional certificado</b>. Someter la declaración sin dicha revisión profesional queda bajo "
                "el entero riesgo del Contribuyente.",
            ),
            (
                "5. Aceptación de Riesgos, Exención y Liberación de Responsabilidad",
                "<b>En la máxima medida permitida por la ley federal y estatal aplicable</b>, el Contribuyente asume conscientemente todos "
                "los riesgos derivados del uso de formularios generados por software y libera, exonera y mantiene indemne al Asistente de "
                "cualquier reclamo civil, demanda, saldo tributario, interés, multa del IRS, rechazo o perjuicio derivado de errores de "
                "digitación, omisiones, interpretaciones o decisiones de presentación.",
            ),
        ]
        notice = (
            "<b>Aviso de Alcance Legal:</b> Este acuerdo privado rige únicamente entre los firmantes. No vincula ni limita las facultades "
            "legales del IRS frente al Contribuyente, ni exime de responsabilidad legal en caso de fraude intencional o conducta dolosa "
            "sancionada por las secciones 6701 o 7206(2) del Código de Rentas Internas (IRC)."
        )
        sig_rows_spec = [
            ("Firma del Contribuyente (Acepta Términos)", taxpayer_name, "Nombre Impreso", "Fecha"),
            *(
                [("Firma del Cónyuge", spouse_name, "Nombre Impreso", "Fecha")]
                if is_mfj
                else []
            ),
            ("Firma del Asistente Técnico Gratuito (Opcional)", assistant_name, "Nombre Impreso", "Fecha"),
        ]
        footer = (
            "TaxPrep Local — Exención Bilingüe de Asistencia Gratuita — "
            "Conserve una copia firmada para su archivo personal (no adjuntar al IRS Form 1040)."
        )

    flow: list[Any] = [
        Paragraph(eyebrow, st["eyebrow"]),
        Paragraph(title, st["title"]),
        Paragraph(subtitle, st["subtitle"]),
        HRFlowable(width="100%", thickness=1.8, color=_NAVY, spaceBefore=2, spaceAfter=8),
    ]

    meta_tbl = Table([[Paragraph("<br/>".join(meta_lines), st["meta"])]], colWidths=[avail_w])
    meta_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _META_BG),
            ("BOX", (0, 0), (-1, -1), 0.75, _BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ])
    )
    flow.append(meta_tbl)
    flow.append(Spacer(1, 5))

    for c_title, c_body in clauses:
        flow.append(Paragraph(c_title, st["clause_title"]))
        flow.append(Paragraph(c_body, st["clause_body"]))

    flow.append(Spacer(1, 6))
    notice_tbl = Table([[Paragraph(notice, st["notice"])]], colWidths=[avail_w])
    notice_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _NOTICE_BG),
            ("LINEBEFORE", (0, 0), (0, -1), 3.0, _BLUE),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    flow.append(notice_tbl)
    flow.append(Spacer(1, 8))
    flow.append(HRFlowable(width="100%", thickness=0.75, color=_BORDER, spaceBefore=0, spaceAfter=6))

    col_w = [avail_w * 0.44, avail_w * 0.03, avail_w * 0.30, avail_w * 0.03, avail_w * 0.20]
    sig_data: list[list[Any]] = []
    sig_style_cmds: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]
    for idx, (sig_cap, printed_val, printed_cap, date_cap) in enumerate(sig_rows_spec):
        val_row = idx * 2
        cap_row = val_row + 1
        sig_data.append(["", "", Paragraph(html.escape(printed_val or ""), st["sig_val"]), "", ""])
        sig_data.append([
            Paragraph(sig_cap, st["sig_caption"]),
            "",
            Paragraph(printed_cap, st["sig_caption"]),
            "",
            Paragraph(date_cap, st["sig_caption"]),
        ])
        sig_style_cmds.extend([
            ("TOPPADDING", (0, val_row), (-1, val_row), 14 if idx > 0 else 10),
            ("BOTTOMPADDING", (0, val_row), (-1, val_row), 2),
            ("LINEBELOW", (0, val_row), (0, val_row), 0.75, _SLATE_700),
            ("LINEBELOW", (2, val_row), (2, val_row), 0.75, _SLATE_700),
            ("LINEBELOW", (4, val_row), (4, val_row), 0.75, _SLATE_700),
            ("TOPPADDING", (0, cap_row), (-1, cap_row), 2),
            ("BOTTOMPADDING", (0, cap_row), (-1, cap_row), 2),
        ])

    sig_tbl = Table(sig_data, colWidths=col_w)
    sig_tbl.setStyle(TableStyle(sig_style_cmds))
    flow.append(sig_tbl)
    flow.append(Spacer(1, 8))
    flow.append(Paragraph(footer, st["footer"]))
    return flow


def generate_waiver_pdf(
    inp: TaxReturnInput,
    output_path: Path,
    assistant_name: str = "",
) -> Path:
    """Generate a 2-page bilingual (English + Spanish) Liability Waiver PDF via ReportLab."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    taxpayer_name = _format_person_name(
        inp.taxpayer.first_name, inp.taxpayer.middle_initial, inp.taxpayer.full_last_name
    )
    spouse_name = _format_person_name(
        inp.spouse.first_name, inp.spouse.middle_initial, inp.spouse.full_last_name
    )
    clean_assistant = (assistant_name or "").strip()
    is_mfj = inp.filing_status == FilingStatus.MFJ
    status_en, status_es = _FILING_STATUS_LABELS.get(
        inp.filing_status, ("Single", "Soltero(a)")
    )
    generated_date = date.today().isoformat()

    margin_x = 38.0
    margin_top = 32.0
    margin_bottom = 28.0
    avail_w = LETTER_WIDTH - 2 * margin_x
    st = _styles()

    story: list[Any] = []
    story.extend(
        _build_page_flowables(
            lang="en",
            taxpayer_name=taxpayer_name,
            spouse_name=spouse_name,
            assistant_name=clean_assistant,
            filing_status_label=status_en,
            tax_year=inp.tax_year,
            generated_date=generated_date,
            is_mfj=is_mfj,
            st=st,
            avail_w=avail_w,
        )
    )
    story.append(PageBreak())
    story.extend(
        _build_page_flowables(
            lang="es",
            taxpayer_name=taxpayer_name,
            spouse_name=spouse_name,
            assistant_name=clean_assistant,
            filing_status_label=status_es,
            tax_year=inp.tax_year,
            generated_date=generated_date,
            is_mfj=is_mfj,
            st=st,
            avail_w=avail_w,
        )
    )

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
        title="TaxPrep Local Bilingual Liability Waiver",
        author="TaxPrep Local",
    )
    doc.build(story)
    return output_path
