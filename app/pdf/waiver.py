"""Bilingual (English + Spanish) Liability Waiver & Unpaid Assistance PDF generator."""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path

import pymupdf

from app.engine.models import FilingStatus, TaxReturnInput

LETTER_WIDTH = 612.0
LETTER_HEIGHT = 792.0

_FILING_STATUS_LABELS: dict[FilingStatus, tuple[str, str]] = {
    FilingStatus.SINGLE: ("Single", "Soltero(a)"),
    FilingStatus.MFJ: ("Married Filing Jointly", "Casado(a) Declarando en Conjunto"),
    FilingStatus.MFS: ("Married Filing Separately", "Casado(a) Declarando por Separado"),
    FilingStatus.HOH: ("Head of Household", "Cabeza de Familia"),
    FilingStatus.QSS: ("Qualifying Surviving Spouse", "Cónyuge Sobreviviente Calificado"),
}

_BASE_CSS = """
* {
  box-sizing: border-box;
  font-family: "Segoe UI", Arial, Helvetica, sans-serif;
  color: #0f172a;
}
.header {
  border-bottom: 2px solid #1e3a8a;
  padding-bottom: 8px;
  margin-bottom: 10px;
}
.eyebrow {
  font-size: 8.5pt;
  font-weight: bold;
  letter-spacing: 0.6px;
  color: #1d4ed8;
  text-transform: uppercase;
  margin-bottom: 2px;
}
h1 {
  font-size: 13.5pt;
  font-weight: bold;
  color: #0f172a;
  margin: 0 0 3px 0;
  line-height: 1.22;
}
.subtitle {
  font-size: 9pt;
  color: #475569;
  margin: 0;
}
.meta-box {
  background-color: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  padding: 8px 11px;
  margin-bottom: 11px;
}
.meta-row {
  font-size: 9pt;
  line-height: 1.45;
  margin: 0 0 2px 0;
}
.meta-label {
  font-weight: bold;
  color: #334155;
}
.meta-val {
  color: #0f172a;
}
.clause {
  margin-bottom: 8.5px;
}
.clause-title {
  font-size: 9.5pt;
  font-weight: bold;
  color: #1e3a8a;
  margin: 0 0 2px 0;
}
.clause-body {
  font-size: 8.9pt;
  line-height: 1.36;
  color: #1e293b;
  margin: 0;
  text-align: justify;
}
.notice-banner {
  background-color: #eff6ff;
  border-left: 3px solid #1d4ed8;
  padding: 7px 10px;
  margin: 10px 0 12px 0;
  font-size: 8.6pt;
  line-height: 1.34;
  color: #1e3a8a;
}
.sig-section {
  margin-top: 12px;
  border-top: 1px solid #cbd5e1;
  padding-top: 10px;
}
.sig-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 8.8pt;
}
.sig-table td {
  padding: 14px 8px 3px 0;
  vertical-align: bottom;
}
.sig-line {
  border-bottom: 1px solid #334155;
  height: 18px;
}
.sig-caption {
  font-size: 8pt;
  color: #475569;
  padding-top: 2px;
}
.footer-note {
  margin-top: 10px;
  font-size: 7.7pt;
  color: #64748b;
  text-align: center;
}
"""


def _format_person_name(first: str, middle: str, last: str) -> str:
    parts = [p.strip() for p in (first, middle, last) if p and p.strip()]
    return " ".join(parts)


def _escape_or_blank(value: str, fallback: str) -> str:
    clean = (value or "").strip()
    return html.escape(clean) if clean else fallback


def _build_english_html(
    taxpayer_name: str,
    spouse_name: str,
    assistant_name: str,
    filing_status_en: str,
    tax_year: int,
    generated_date: str,
    is_mfj: bool,
) -> str:
    tp_html = _escape_or_blank(taxpayer_name, "______________________________________")
    sp_html = _escape_or_blank(spouse_name, "______________________________________")
    asst_html = _escape_or_blank(
        assistant_name,
        "______________________________________ <i>(Unpaid Software Assistant — Optional)</i>",
    )
    spouse_meta_row = (
        f'<div class="meta-row"><span class="meta-label">Spouse Name (MFJ):</span> <span class="meta-val">{sp_html}</span></div>'
        if is_mfj
        else ""
    )
    spouse_sig_row = (
        f"""
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Spouse Signature</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(spouse_name)}</div><div class="sig-caption">Printed Name</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Date</div></td>
        </tr>
        """
        if is_mfj
        else ""
    )

    return f"""
    <div class="header">
      <div class="eyebrow">Bilingual Document — Page 1 of 2 (English) &nbsp;|&nbsp; Documento Bilingüe (Español en Pág. 2)</div>
      <h1>ACKNOWLEDGMENT OF UNPAID TECHNICAL ASSISTANCE, TAXPAYER RESPONSIBILITY &amp; RELEASE OF LIABILITY</h1>
      <p class="subtitle">For Use with IRS Form 1040 (Tax Year {tax_year}) — Prepared Using TaxPrep {tax_year} Desktop Software</p>
    </div>

    <div class="meta-box">
      <div class="meta-row"><span class="meta-label">Taxpayer Full Name:</span> <span class="meta-val">{tp_html}</span></div>
      {spouse_meta_row}
      <div class="meta-row"><span class="meta-label">Technical Assistant:</span> <span class="meta-val">{asst_html}</span></div>
      <div class="meta-row"><span class="meta-label">Tax Year / Filing Status:</span> <span class="meta-val">{tax_year} &nbsp;|&nbsp; {html.escape(filing_status_en)}</span></div>
      <div class="meta-row"><span class="meta-label">Document Date:</span> <span class="meta-val">{html.escape(generated_date)}</span></div>
    </div>

    <div class="clause">
      <div class="clause-title">1. Non-Professional &amp; Unlicensed Status (No CPA, EA, Attorney, or Paid Preparer)</div>
      <p class="clause-body">
        The undersigned Taxpayer acknowledges and understands that the person providing software assistance named above
        (the &ldquo;Assistant&rdquo;) is <b>not</b> a Certified Public Accountant (CPA), Enrolled Agent (EA), licensed tax
        attorney, or IRS-registered Paid Tax Return Preparer, and does not hold or act under a Preparer Tax Identification
        Number (PTIN) for compensation. The Assistant does not provide professional tax, accounting, financial, or legal advice.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">2. Strictly Unpaid Software &amp; Data-Entry Assistance Only (IRC &sect; 7701(a)(36))</div>
      <p class="clause-body">
        Any assistance provided by the Assistant consists solely of voluntary, unpaid, free-of-charge technical software
        navigation and clerical data entry into TaxPrep {tax_year}. Neither the Assistant nor any related party has charged,
        requested, or accepted any fee, payment, gift, or compensation whatsoever. Under federal tax law, preparing a return
        for compensation requires an active PTIN and Paid Preparer signature.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">3. Taxpayer-Supplied Information &amp; No Independent Verification</div>
      <p class="clause-body">
        All personal details, income records (W-2, 1099, etc.), dependent data, deductions, credits, and bank details
        entered into the draft IRS Form 1040 and accompanying schedules were furnished exclusively by the Taxpayer.
        The Assistant has made no audit, independent verification, or representation regarding the accuracy, completeness,
        or legal eligibility of any figure or tax position.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">4. Sole Taxpayer Duty to Review Entire Form 1040 &amp; Corroborate with a CPA Before Filing</div>
      <p class="clause-body">
        The Taxpayer agrees and accepts that <b>reviewing, verifying, and confirming the entire completed Form 1040 and all
        attached schedules in full is 100% the Taxpayer&rsquo;s sole responsibility</b>, not the Assistant&rsquo;s. Before
        signing or submitting any tax return to the Internal Revenue Service (IRS), the Taxpayer is expressly advised to
        <b>have the complete Form 1040 corroborated and verified by a licensed CPA or authorized tax preparer</b>.
        Filing the return without independent professional review is strictly at the Taxpayer&rsquo;s own risk.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">5. Assumption of Risk, Release of Liability &amp; Hold Harmless</div>
      <p class="clause-body">
        <b>To the fullest extent permitted by applicable federal and state law</b>, the Taxpayer knowingly assumes all risks
        arising from using draft forms generated by the software and irrevocably releases, acquits, and agrees to hold
        harmless the Assistant from any civil liability, claims, tax deficiencies, interest, IRS penalties, disallowances,
        or damages arising from data-entry errors, omissions, software limitations, or filing choices.
      </p>
    </div>

    <div class="notice-banner">
      <b>Important Legal Scope Notice:</b> This private agreement governs civil responsibility between the undersigned
      Taxpayer and Assistant only. It does not bind the IRS, limit federal tax collection from the Taxpayer, or apply to
      intentional fraud, deception, or willful misconduct under IRC &sect;&sect; 6701 or 7206(2).
    </div>

    <div class="sig-section">
      <table class="sig-table">
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Taxpayer Signature (Accepting Terms)</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(taxpayer_name)}</div><div class="sig-caption">Printed Name</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Date</div></td>
        </tr>
        {spouse_sig_row}
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Unpaid Technical Assistant Signature (Optional)</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(assistant_name)}</div><div class="sig-caption">Printed Name</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Date</div></td>
        </tr>
      </table>
    </div>

    <div class="footer-note">
      TaxPrep {tax_year} &mdash; Bilingual Unpaid Assistance &amp; Liability Waiver &mdash; Retain a signed copy for your personal records (do not attach to IRS Form 1040).
    </div>
    """


def _build_spanish_html(
    taxpayer_name: str,
    spouse_name: str,
    assistant_name: str,
    filing_status_es: str,
    tax_year: int,
    generated_date: str,
    is_mfj: bool,
) -> str:
    tp_html = _escape_or_blank(taxpayer_name, "______________________________________")
    sp_html = _escape_or_blank(spouse_name, "______________________________________")
    asst_html = _escape_or_blank(
        assistant_name,
        "______________________________________ <i>(Asistente Técnico Gratuito — Opcional)</i>",
    )
    spouse_meta_row = (
        f'<div class="meta-row"><span class="meta-label">Nombre del Cónyuge:</span> <span class="meta-val">{sp_html}</span></div>'
        if is_mfj
        else ""
    )
    spouse_sig_row = (
        f"""
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Firma del Cónyuge</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(spouse_name)}</div><div class="sig-caption">Nombre Impreso</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Fecha</div></td>
        </tr>
        """
        if is_mfj
        else ""
    )

    return f"""
    <div class="header">
      <div class="eyebrow">Documento Bilingüe — Página 2 de 2 (Español) &nbsp;|&nbsp; Bilingual Document (English on Page 1)</div>
      <h1>ACUSE DE ASISTENCIA TÉCNICA GRATUITA, RESPONSABILIDAD DEL CONTRIBUYENTE Y EXENCIÓN DE RESPONSABILIDAD</h1>
      <p class="subtitle">Para uso con el Formulario IRS 1040 (Año Fiscal {tax_year}) — Generado con el Software TaxPrep {tax_year}</p>
    </div>

    <div class="meta-box">
      <div class="meta-row"><span class="meta-label">Nombre del Contribuyente:</span> <span class="meta-val">{tp_html}</span></div>
      {spouse_meta_row}
      <div class="meta-row"><span class="meta-label">Asistente Técnico:</span> <span class="meta-val">{asst_html}</span></div>
      <div class="meta-row"><span class="meta-label">Año / Estado Civil:</span> <span class="meta-val">{tax_year} &nbsp;|&nbsp; {html.escape(filing_status_es)}</span></div>
      <div class="meta-row"><span class="meta-label">Fecha del Documento:</span> <span class="meta-val">{html.escape(generated_date)}</span></div>
    </div>

    <div class="clause">
      <div class="clause-title">1. Estatus No Profesional y Sin Licencia (No es CPA, EA, Abogado ni Preparador Pagado)</div>
      <p class="clause-body">
        El Contribuyente abajo firmante reconoce y comprende expresamente que la persona que brinda apoyo técnico arriba
        nombrada (el &ldquo;Asistente&rdquo;) <b>no</b> es Contador Público Autorizado o Certificado (CPA), Agente Registrado (EA),
        abogado fiscal ni Preparador Remunerado registrado ante el IRS (no posee ni actúa bajo un PTIN por remuneración), y no
        brinda asesoría contable, tributaria, financiera ni legal.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">2. Asistencia Técnica Estrictamente Gratuita de Uso de Software (IRC &sect; 7701(a)(36))</div>
      <p class="clause-body">
        El apoyo prestado consiste exclusivamente en asistencia técnica gratuita, voluntaria y sin costo alguno para operar el
        programa informático TaxPrep {tax_year} e ingresar datos proporcionados por el Contribuyente. Ni el Asistente ni ningún
        tercero ha cobrado, solicitado o recibido tarifa, pago, propina ni compensación alguna. Conforme a la ley federal, quien
        prepare declaraciones por compensación debe contar con un PTIN activo y firmar como Preparador Pagado.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">3. Información Suministrada por el Contribuyente y Sin Auditoría</div>
      <p class="clause-body">
        Todos los datos personales, ingresos (W-2, 1099, etc.), dependientes, deducciones, créditos y cuentas bancarias
        ingresados en el borrador del Formulario 1040 y sus anexos fueron suministrados únicamente por el Contribuyente. El
        Asistente no ha auditado, verificado de forma independiente ni certificado la exactitud o elegibilidad legal de ningún monto.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">4. Responsabilidad Total de Revisar el Formulario 1040 y Corroborar con un CPA</div>
      <p class="clause-body">
        El Contribuyente acepta expresamente que <b>revisar, verificar y comprobar en su totalidad el Formulario 1040 y todos
        sus anexos es 100% responsabilidad exclusiva del Contribuyente</b>, y no del Asistente. Antes de firmar o someter cualquier
        declaración ante el IRS, se recomienda expresamente al Contribuyente <b>corroborar y validar el documento completo con un
        CPA autorizado o preparador profesional certificado</b>. Someter la declaración sin dicha revisión profesional queda bajo
        el entero riesgo del Contribuyente.
      </p>
    </div>

    <div class="clause">
      <div class="clause-title">5. Aceptación de Riesgos, Exención y Liberación de Responsabilidad</div>
      <p class="clause-body">
        <b>En la máxima medida permitida por la ley federal y estatal aplicable</b>, el Contribuyente asume conscientemente todos
        los riesgos derivados del uso de formularios generados por software y libera, exonera y mantiene indemne al Asistente de
        cualquier reclamo civil, demanda, saldo tributario, interés, multa del IRS, rechazo o perjuicio derivado de errores de
        digitación, omisiones, interpretaciones o decisiones de presentación.
      </p>
    </div>

    <div class="notice-banner">
      <b>Aviso de Alcance Legal:</b> Este acuerdo privado rige únicamente entre los firmantes. No vincula ni limita las facultades
      legales del IRS frente al Contribuyente, ni exime de responsabilidad legal en caso de fraude intencional o conducta dolosa
      sancionada por las secciones 6701 o 7206(2) del Código de Rentas Internas (IRC).
    </div>

    <div class="sig-section">
      <table class="sig-table">
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Firma del Contribuyente (Acepta Términos)</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(taxpayer_name)}</div><div class="sig-caption">Nombre Impreso</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Fecha</div></td>
        </tr>
        {spouse_sig_row}
        <tr>
          <td style="width:46%"><div class="sig-line"></div><div class="sig-caption">Firma del Asistente Técnico Gratuito (Opcional)</div></td>
          <td style="width:32%"><div class="sig-line" style="padding-top:3px">{html.escape(assistant_name)}</div><div class="sig-caption">Nombre Impreso</div></td>
          <td style="width:22%"><div class="sig-line"></div><div class="sig-caption">Fecha</div></td>
        </tr>
      </table>
    </div>

    <div class="footer-note">
      TaxPrep {tax_year} &mdash; Exención Bilingüe de Asistencia Gratuita &mdash; Conserve una copia firmada para su archivo personal (no adjuntar al IRS Form 1040).
    </div>
    """


def generate_waiver_pdf(
    inp: TaxReturnInput,
    output_path: Path,
    assistant_name: str = "",
) -> Path:
    """Generate a 2-page bilingual (English + Spanish) Liability Waiver PDF."""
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

    doc = pymupdf.open()
    content_rect = pymupdf.Rect(38, 34, LETTER_WIDTH - 38, LETTER_HEIGHT - 30)

    pages_html = [
        _build_english_html(
            taxpayer_name=taxpayer_name,
            spouse_name=spouse_name,
            assistant_name=clean_assistant,
            filing_status_en=status_en,
            tax_year=inp.tax_year,
            generated_date=generated_date,
            is_mfj=is_mfj,
        ),
        _build_spanish_html(
            taxpayer_name=taxpayer_name,
            spouse_name=spouse_name,
            assistant_name=clean_assistant,
            filing_status_es=status_es,
            tax_year=inp.tax_year,
            generated_date=generated_date,
            is_mfj=is_mfj,
        ),
    ]

    for page_html in pages_html:
        page = doc.new_page(width=LETTER_WIDTH, height=LETTER_HEIGHT)
        spare_height, scale = page.insert_htmlbox(
            content_rect,
            page_html,
            css=_BASE_CSS,
            scale_low=0.85,
        )
        if spare_height < 0:
            # Should never happen with our margin, but fail loudly if layout overflows
            raise RuntimeError(
                f"Waiver HTML content overflowed page by {-spare_height:.1f}pt (scale={scale})."
            )

    doc.save(str(output_path), garbage=4, deflate=True)
    doc.close()
    return output_path
