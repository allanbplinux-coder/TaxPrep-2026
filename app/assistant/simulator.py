"""RAM-only Form 1040 "What-If" scenario simulator for TaxPrep Local AI Assistant.

Runs exclusively on ``copy.deepcopy(active_input)`` in memory — NEVER mutates the
open return, NEVER writes to SQLite, and NEVER exposes SSNs, EINs, or bank data.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from typing import TYPE_CHECKING, Any, Optional

from app.engine.form_1040 import calculate_return
from app.engine.models import (
    DependentInfo,
    FilingStatus,
    Form1098MortgageEntry,
    Form1099NecMiscKEntry,
    TaxReturnInput,
    W2Entry,
)

if TYPE_CHECKING:
    from app.engine.form_1040 import Form1040Result


def _norm(text: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFD", text or "") if unicodedata.category(ch) != "Mn")
    return s.lower().strip()


def _fmt_money(val: float) -> str:
    v = float(val or 0.0)
    sign = "-" if v < -0.004 else ""
    return f"{sign}${abs(v):,.2f}"


def _fmt_signed_money(val: float) -> str:
    v = float(val or 0.0)
    if abs(v) < 0.005:
        return "$0.00"
    sign = "+" if v > 0 else "-"
    return f"{sign}${abs(v):,.2f}"


_STATUS_LABELS = {
    "en": {
        "single": "Single",
        "mfj": "Married Filing Jointly (MFJ)",
        "mfs": "Married Filing Separately (MFS)",
        "hoh": "Head of Household (HOH)",
        "qss": "Qualifying Surviving Spouse (QSS)",
    },
    "es": {
        "single": "Soltero (Single)",
        "mfj": "Casado en Conjunto (MFJ)",
        "mfs": "Casado por Separado (MFS)",
        "hoh": "Cabeza de Familia (HOH)",
        "qss": "Cónyuge Sobreviviente (QSS)",
    },
}

_WHAT_IF_TRIGGER_RE = re.compile(
    r"\b("
    r"que pasa si|que pasaria si|y si |si gano|si ganara|si recibo|si agrego|si anado|si sumo|si subo|si bajo|"
    r"si meto|si aporto|si contribuyo|si ahorro|si dono|si donara|si cambio a|si declaro como|si declarara como|"
    r"si tengo|si tuviera|cuanto ahorro|cuanto me ahorro|cuanto ahorraria|cuanto pago si|cuanto pagaria|"
    r"cuanto impuesto pago|cuanto impuesto pagaria|cuanto me quitan|cuanto me descuentan|cuanto pagaria de impuesto|"
    r"simula|simular|escenario|comparar.*estado civil|me conviene mas|nos conviene mas|conviene mas declarar|"
    r"cuanto mas debo retener|cuanto debo retener|retener por cheque|withhold per paycheck|extra withholding|"
    r"what if|what happens if|how much would i save|how much would i pay|how much tax.*(?:if i|on a|on my)|"
    r"should i file|better to file|compare .*filing status|"
    r"if i earn|if i make|if i add|if i contribute|if i put|if i donate|if i switch to|if i file as|simulate|"
    r"(?:gano|recibo|aporto|dono|earn|make|contribute|donate)\s+\$?\d[\d,]*(?:\.\d+)?\s*(?:k|mil)?\s+(?:mas|menos|extra|adicional|more|less)"
    r")\b",
    re.IGNORECASE,
)

_SIM_FOLLOWUP_RE = re.compile(
    r"^[¿¡\s]*(?:y si|que tal si|y con|y para|y en vez de|y si mejor|y si fueran|y si fuera|"
    r"what if|what about|and with|and if|instead|how about)\b",
    re.IGNORECASE,
)

_W4_WITHHOLDING_HELPER_RE = re.compile(
    r"\b("
    r"cuanto mas debo retener|cuanto debo retener|cuanto retener por cheque|retener extra|retencion extra|"
    r"no deber el proximo ano|no deber impuestos el proximo|linea 4c|paso 4c|"
    r"how much extra should i withhold|how much more should i withhold|withhold per paycheck|"
    r"extra withholding per paycheck|avoid owing next year|step 4c"
    r")\b",
    re.IGNORECASE,
)

_COMPARE_STATUS_CUE_RE = re.compile(
    r"\b(conviene|mejor|compara|comparar|comparacion|vs\.?|versus|diferencia|o como|better|compare|comparison|should i file|should we file)\b",
    re.IGNORECASE,
)

# Dollar / numeric extraction: supports "$5,000", "5000", "5k", "$12.5k", "5,000.50"
_AMOUNT_RE = re.compile(
    r"(?<!\d)(?:\$\s*)?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k|mil)?(?![\d-])",
    re.IGNORECASE,
)

_COUNT_WORDS = {
    "un": 1, "uno": 1, "una": 1, "one": 1,
    "dos": 2, "two": 2,
    "tres": 3, "three": 3,
    "cuatro": 4, "four": 4,
    "cinco": 5, "five": 5,
}


def detect_mentioned_filing_status(norm_q: str) -> Optional[FilingStatus]:
    """Detect if the user explicitly named one of the 5 IRS filing statuses."""
    found = detect_all_mentioned_filing_statuses(norm_q)
    return found[0] if found else None


def detect_all_mentioned_filing_statuses(norm_q: str) -> list[FilingStatus]:
    """Detect all distinct IRS filing statuses mentioned in order of appearance."""
    patterns: list[tuple[FilingStatus, str]] = [
        (FilingStatus.MFJ, r"\b(mfj|casado en conjunto|casados en conjunto|declarar juntos|declarando juntos|married filing jointly|filing jointly|jointly|en conjunto)\b"),
        (FilingStatus.MFS, r"\b(mfs|casado por separado|casados por separado|declarar por separado|declarando por separado|married filing separately|filing separately|por separado)\b"),
        (FilingStatus.HOH, r"\b(hoh|cabeza de familia|jefe de familia|jefe de hogar|head of household)\b"),
        (FilingStatus.QSS, r"\b(qss|conyuge sobreviviente|qualifying surviving spouse|surviving spouse|viudo calificado)\b"),
        (FilingStatus.SINGLE, r"\b(single|soltero|soltera)\b"),
    ]
    hits: list[tuple[int, FilingStatus]] = []
    for fs, pat in patterns:
        m = re.search(pat, norm_q)
        if m:
            hits.append((m.start(), fs))
    hits.sort(key=lambda item: item[0])
    out: list[FilingStatus] = []
    for _, fs in hits:
        if fs not in out:
            out.append(fs)
    return out


def _extract_money_amount(norm_q: str) -> Optional[float]:
    """Extract the most likely dollar amount from a what-if query, skipping IRS form numbers & tax years."""
    ignore_nums = {
        2024, 2025, 2026, 2027, 2028,
        1040, 1098, 1099, 1095, 4868, 9465, 8962, 8812, 8863, 8889, 8949, 8995, 2441,
        529, 401, 403, 457,
    }
    candidates: list[tuple[int, float]] = []
    for m in _AMOUNT_RE.finditer(norm_q):
        raw_num = m.group(1).replace(",", "")
        mult = (m.group(2) or "").lower()
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if mult in ("k", "mil"):
            val *= 1000.0
        # Skip form numbers, years, or tiny counts like "1 hijo" / "2 jobs" unless explicitly prefixed with $
        has_dollar = "$" in m.group(0)
        if not has_dollar:
            if int(val) in ignore_nums and val == int(val):
                continue
            # Check if followed immediately by dependent/child/year/box words
            tail = norm_q[m.end() : m.end() + 18]
            if re.match(r"^\s*(hijo|hija|hijos|hijas|nino|nina|dependiente|child|kid|dependent|ano|year|mes|month|casilla|box|linea|line)\b", tail):
                continue
            if val < 50:
                continue
        if 1.0 <= val <= 10_000_000.0:
            priority = 2 if has_dollar or mult else 1
            candidates.append((priority, val))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return round(candidates[0][1], 2)


def _extract_child_count(norm_q: str) -> int:
    """Extract how many children/dependents the user wants to simulate adding (1..5)."""
    m = re.search(
        r"\b(\d|un|uno|una|one|dos|two|tres|three|cuatro|four|cinco|five)\s+"
        r"(?:nuevo|nueva|extra|more|additional|mas\s+)?(?:hijo|hija|hijos|hijas|nino|nina|ninos|bebe|dependiente|dependientes|child|children|kid|kids|dependent|dependents)\b",
        norm_q,
    )
    if m:
        tok = m.group(1)
        if tok.isdigit():
            return max(1, min(5, int(tok)))
        return _COUNT_WORDS.get(tok, 1)
    return 1


def _net_position(calc: Form1040Result) -> float:
    """Positive = refund, Negative = amount owed."""
    return round(float(calc.line_35a_refund or 0.0) - float(calc.line_37_amount_owed or 0.0), 2)


def _format_outcome_short(calc: Form1040Result, is_es: bool) -> str:
    if calc.line_35a_refund > 0:
        return (f"Reembolso de {_fmt_money(calc.line_35a_refund)}" if is_es else f"Refund of {_fmt_money(calc.line_35a_refund)}")
    if calc.line_37_amount_owed > 0:
        return (f"Saldo a pagar de {_fmt_money(calc.line_37_amount_owed)}" if is_es else f"Amount Owed of {_fmt_money(calc.line_37_amount_owed)}")
    return "Balance $0.00" if is_es else "$0.00 Balance"


def _build_needs_income_response(
    scenario_key: str,
    scenario_desc_es: str,
    scenario_desc_en: str,
    base_inp: TaxReturnInput,
    yr: int,
    is_es: bool,
    meta: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Guide the user to enter W-2 / 1099 income first when simulating on a $0 profile."""
    prof = (base_inp.profile_name or ("Perfil Activo" if is_es else "Active Profile")).strip()
    if is_es:
        return {
            "ok": True,
            "topic_id": f"sim_needs_income_{scenario_key}",
            "title": "Primero ingresa tus ingresos para simular este escenario",
            "summary": (
                f"Tu perfil actual (**{prof}**) todavía tiene **$0.00 en ingresos** (W-2 / 1099). "
                f"Para calcular con precisión cuánto cambiaría tu impuesto o reembolso {scenario_desc_es}, "
                "entra primero tu salario en **Ingresos y Formularios** (W-2, 1099 y, si tienes, intereses hipotecarios Form 1098)."
            ),
            "bullets": [
                "Pulsa el botón **Ir a Ingresos y Formularios →** abajo para ingresar al menos tu W-2 Casilla 1 (o ingresos 1099-NEC) y vuelve a preguntarme.",
                "Si prefieres probar una proyección rápida sin llenar tu perfil todavía, indícame un salario completo aquí, por ejemplo: **`¿Cuánto impuesto pago si gano $65,000 siendo Soltero?`**.",
            ],
            "source": f"Simulador Form 1040 en RAM ({yr}) — Guía de Datos Requeridos",
            "action": {"tab": "income", "label": "Ir a Ingresos y Formularios"},
            "followups": [
                "¿Cuánto impuesto pago si gano $65,000 siendo Soltero?",
                "¿Qué pasa si recibo $10,000 en 1099-NEC?",
                "¿Cuáles son los 5 estados civiles federales?",
            ],
            "live_diagnostic": True,
            "is_simulation": False,
            "needs_income": True,
            "meta": meta or {},
        }
    return {
        "ok": True,
        "topic_id": f"sim_needs_income_{scenario_key}",
        "title": "Enter your income first to simulate this scenario",
        "summary": (
            f"Your open profile (**{prof}**) still has **$0.00 in income** (W-2 / 1099). "
            f"To accurately calculate how your tax or refund would change {scenario_desc_en}, "
            "first enter your wages in **Income & Forms** (W-2, 1099, and Form 1098 mortgage interest if applicable)."
        ),
        "bullets": [
            "Click **Open Income & Forms →** below to enter at least W-2 Box 1 (or 1099-NEC income), then run this simulation again.",
            "Or, for a quick standalone estimate without filling your profile yet, include a full salary here—e.g. **`How much tax would I pay if I earn $65,000 as Single?`**.",
        ],
        "source": f"Live RAM Form 1040 Simulator ({yr}) — Required Input Guide",
        "action": {"tab": "income", "label": "Open Income & Forms"},
        "followups": [
            "How much tax would I pay if I earn $65,000 as Single?",
            "What if I add $10,000 in 1099-NEC income?",
            "Explain the 5 federal filing statuses",
        ],
        "live_diagnostic": True,
        "is_simulation": False,
        "needs_income": True,
        "meta": meta or {},
    }


def _build_status_comparison_response(
    fs_a: FilingStatus,
    fs_b: FilingStatus,
    base_inp: TaxReturnInput,
    amt: Optional[float],
    yr: int,
    is_es: bool,
    meta: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Directly compare two filing statuses in RAM and report exact dollar savings + IRS eligibility rules."""
    inp_a = copy.deepcopy(base_inp)
    inp_b = copy.deepcopy(base_inp)
    if float(calculate_return(base_inp).line_9_total_income or 0.0) <= 0.0:
        if amt is None:
            lbl_a = _STATUS_LABELS["es" if is_es else "en"][fs_a.value]
            lbl_b = _STATUS_LABELS["es" if is_es else "en"][fs_b.value]
            return _build_needs_income_response(
                "status_compare",
                f"al comparar {lbl_a} vs. {lbl_b}",
                f"when comparing {lbl_a} vs. {lbl_b}",
                base_inp,
                yr,
                is_es,
                meta,
            )
        inp_a.w2s = [W2Entry(id="sim_cmp_a", wages_box1=amt)]
        inp_b.w2s = [W2Entry(id="sim_cmp_b", wages_box1=amt)]

    inp_a.filing_status = fs_a
    inp_b.filing_status = fs_b
    calc_a = calculate_return(inp_a)
    calc_b = calculate_return(inp_b)

    lbl_a = _STATUS_LABELS["es" if is_es else "en"][fs_a.value]
    lbl_b = _STATUS_LABELS["es" if is_es else "en"][fs_b.value]
    net_a = _net_position(calc_a)
    net_b = _net_position(calc_b)
    diff = round(net_a - net_b, 2)
    tax_diff = round(calc_b.line_24c_total_tax_with_1062 - calc_a.line_24c_total_tax_with_1062, 2)

    elig_notes_es: list[str] = []
    elig_notes_en: list[str] = []
    pair = {fs_a, fs_b}
    if FilingStatus.HOH in pair:
        elig_notes_es.append("Requisitos legales de Cabeza de Familia (HOH): estar soltero o considerado no casado al 31 de diciembre, pagar más del 50 % de los gastos del hogar y tener una persona calificada (por ejemplo, un hijo que vivió contigo más de medio año).")
        elig_notes_en.append("Legal Head of Household (HOH) rules: you must be unmarried (or considered unmarried) on Dec 31, pay >50% of household upkeep, and have a qualifying person (such as a child living with you >6 months).")
    if FilingStatus.MFS in pair:
        elig_notes_es.append("Aviso sobre Casado por Separado (MFS): normalmente paga más impuesto porque pierde el EIC, créditos educativos y las deducciones de Schedule 1-A de propinas/horas extra/senior, y si un cónyuge detalla en Schedule A el otro también debe detallar.")
        elig_notes_en.append("Married Filing Separately (MFS) warning: MFS typically results in higher tax because it disqualifies EIC, education credits, and Schedule 1-A tips/overtime/senior deductions, and if one spouse itemizes on Schedule A the other must too.")
    if FilingStatus.MFJ in pair and FilingStatus.SINGLE in pair:
        elig_notes_es.append("Nota legal: el estado civil depende de tu estado legal al 31 de diciembre — solo puedes usar Casado en Conjunto (MFJ) si estabas legalmente casado en esa fecha.")
        elig_notes_en.append("Legal note: filing status is determined by your legal marital status on Dec 31 — you may only file MFJ if legally married on that date.")

    if is_es:
        if abs(diff) < 0.01:
            summary = f"**Empate numérico ($0.00 de diferencia)** entre **{lbl_a}** y **{lbl_b}** con los ingresos actuales de tu perfil ({yr})."
        elif diff > 0:
            summary = f"**{lbl_a}** te conviene más por **{_fmt_money(abs(diff))}** frente a **{lbl_b}** (ahorro en impuesto total: {_fmt_money(max(0.0, tax_diff))})."
        else:
            summary = f"**{lbl_b}** te conviene más por **{_fmt_money(abs(diff))}** frente a **{lbl_a}** (ahorro en impuesto total: {_fmt_money(max(0.0, -tax_diff))})."
        bullets = [
            f"**{lbl_a}:** Deducción L.14 {_fmt_money(calc_a.line_14_total_deductions)} | Impuesto Total L.24c {_fmt_money(calc_a.line_24c_total_tax_with_1062)} (Tasa efectiva {calc_a.effective_tax_rate_pct:.2f} %) | Resultado: **{_format_outcome_short(calc_a, True)}**.",
            f"**{lbl_b}:** Deducción L.14 {_fmt_money(calc_b.line_14_total_deductions)} | Impuesto Total L.24c {_fmt_money(calc_b.line_24c_total_tax_with_1062)} (Tasa efectiva {calc_b.effective_tax_rate_pct:.2f} %) | Resultado: **{_format_outcome_short(calc_b, True)}**.",
            *elig_notes_es,
            "Nota informativa: esta comparación es una simulación en memoria RAM (tu perfil guardado no se modificó) y elegir cualquier estado civil requiere cumplir los requisitos oficiales del IRS.",
        ]
        return {
            "ok": True,
            "topic_id": "sim_status_compare",
            "title": f"Comparación en RAM: {lbl_a} vs. {lbl_b}",
            "summary": summary,
            "bullets": bullets,
            "source": f"Comparador de Estado Civil en RAM ({yr}) + IRS Pub. 501",
            "action": {"tab": "personal", "label": "Ir a Estado Civil"},
            "followups": [
                "¿Cómo puedo bajar mis impuestos legalmente en este perfil?",
                "¿Cuáles son los 5 estados civiles federales?",
                "Explica mi reembolso o saldo en este perfil",
            ],
            "live_diagnostic": True,
            "is_simulation": True,
            "sim_context": {"kind": "status_compare", "fs_a": fs_a.value, "fs_b": fs_b.value},
            "meta": meta or {},
        }

    if abs(diff) < 0.01:
        summary = f"**Exact numeric tie ($0.00 difference)** between **{lbl_a}** and **{lbl_b}** on your current profile ({yr})."
    elif diff > 0:
        summary = f"**{lbl_a}** comes out ahead by **{_fmt_money(abs(diff))}** compared to **{lbl_b}** (total tax savings: {_fmt_money(max(0.0, tax_diff))})."
    else:
        summary = f"**{lbl_b}** comes out ahead by **{_fmt_money(abs(diff))}** compared to **{lbl_a}** (total tax savings: {_fmt_money(max(0.0, -tax_diff))})."
    bullets = [
        f"**{lbl_a}:** Line 14 Deductions {_fmt_money(calc_a.line_14_total_deductions)} | Line 24c Total Tax {_fmt_money(calc_a.line_24c_total_tax_with_1062)} (Effective rate {calc_a.effective_tax_rate_pct:.2f}%) | Outcome: **{_format_outcome_short(calc_a, False)}**.",
        f"**{lbl_b}:** Line 14 Deductions {_fmt_money(calc_b.line_14_total_deductions)} | Line 24c Total Tax {_fmt_money(calc_b.line_24c_total_tax_with_1062)} (Effective rate {calc_b.effective_tax_rate_pct:.2f}%) | Outcome: **{_format_outcome_short(calc_b, False)}**.",
        *elig_notes_en,
        "Informational note: this is a RAM-only simulation (your saved return was not modified) and selecting any filing status requires meeting official IRS eligibility rules.",
    ]
    return {
        "ok": True,
        "topic_id": "sim_status_compare",
        "title": f"RAM Comparison: {lbl_a} vs. {lbl_b}",
        "summary": summary,
        "bullets": bullets,
        "source": f"Live RAM Filing Status Comparator ({yr}) + IRS Pub. 501",
        "action": {"tab": "personal", "label": "Open Filing Status"},
        "followups": [
            "How can I legally lower my taxes in this profile?",
            "Explain the 5 federal filing statuses",
            "Explain my refund or balance due in this profile",
        ],
        "live_diagnostic": True,
        "is_simulation": True,
        "sim_context": {"kind": "status_compare", "fs_a": fs_a.value, "fs_b": fs_b.value},
        "meta": meta or {},
    }


def _build_w4_withholding_helper(
    base_inp: TaxReturnInput,
    base_calc: Form1040Result,
    norm_q: str,
    yr: int,
    is_es: bool,
    meta: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Compute exact extra W-4 Step 4(c) withholding per paycheck based on the active profile."""
    prof = (base_inp.profile_name or ("Perfil Activo" if is_es else "Active Profile")).strip()
    if float(base_calc.line_9_total_income or 0.0) <= 0.0:
        return _build_needs_income_response(
            "w4_helper",
            "para calcular cuánta retención extra necesitas en tu Form W-4",
            "to calculate how much extra W-4 withholding you need per paycheck",
            base_inp,
            yr,
            is_es,
            meta,
        )

    owed = float(base_calc.line_37_amount_owed or 0.0)
    refund = float(base_calc.line_35a_refund or 0.0)
    periods = 26
    freq_es, freq_en = "quincenal (26 cheques/año)", "biweekly (26 paychecks/year)"
    if re.search(r"\b(semanal|cada semana|weekly|52)\b", norm_q):
        periods, freq_es, freq_en = 52, "semanal (52 cheques/año)", "weekly (52 paychecks/year)"
    elif re.search(r"\b(mensual|cada mes|monthly|12)\b", norm_q):
        periods, freq_es, freq_en = 12, "mensual (12 cheques/año)", "monthly (12 paychecks/year)"
    elif re.search(r"\b(24|dos veces al mes|semimonthly|semi-monthly)\b", norm_q):
        periods, freq_es, freq_en = 24, "bimensual (24 cheques/año)", "semimonthly (24 paychecks/year)"

    if is_es:
        if owed > 0.01:
            per_check = round(owed / periods, 2)
            summary = (
                f"Con tu saldo actual a pagar de **{_fmt_money(owed)}**, necesitarías retener **{_fmt_money(per_check)} extra por cheque** "
                f"en nómina **{freq_es}** (Form W-4, **Paso 4(c)**) para quedar cerca de **$0.00** el próximo año si tus ingresos se mantienen similares."
            )
            bullets = [
                f"Equivalencias según frecuencia de pago: **{_fmt_money(owed / 52)}/semana** (52) | **{_fmt_money(owed / 26)}/cada 2 semanas** (26) | **{_fmt_money(owed / 24)}/quincena fija** (24) | **{_fmt_money(owed / 12)}/mes** (12).",
                f"Si también tienes ingresos 1099 / cuenta propia (Impuesto SE actual: {_fmt_money(base_calc.schedule_se.line_12_total_se_tax)}), puedes cubrir ese saldo con W-4 Paso 4(c) o mediante **4 pagos trimestrales 1040-ES** de ~{_fmt_money(owed / 4)} cada uno.",
                "Puedes generar tu planilla W-4 o comprobantes 1040-ES listos en **Herramientas → Planificador W-4, 1040-ES y Prórrogas**.",
                "Nota informativa: cálculo estimado en RAM suponiendo ingresos y créditos similares el próximo año; verifica tus cambios con el estimador oficial del IRS o tu departamento de nómina.",
            ]
        elif refund > 600.0:
            over_biweekly = round(refund / periods, 2)
            summary = (
                f"Actualmente **no debes impuestos** — tienes un reembolso estimado de **{_fmt_money(refund)}**, lo que significa que te están reteniendo aprox. **{_fmt_money(over_biweekly)} de más por cheque** ({freq_es})."
            )
            bullets = [
                "No necesitas añadir retención extra en W-4 Paso 4(c).",
                "Si prefieres recibir más dinero en cada cheque mensual en lugar de esperar un reembolso grande en abril, actualiza tu Form W-4 (Paso 3 para créditos por dependientes o revisa retenciones adicionales).",
                "Nota informativa: simulación en RAM basada en tu perfil actual; ajusta con cautela si esperas ingresos extra sin retención.",
            ]
        else:
            summary = (
                f"¡Tu retención actual está muy bien calibrada! Con un {_format_outcome_short(base_calc, True)}, "
                "no necesitas añadir retención extra en el Form W-4 si tus ingresos se mantienen estables."
            )
            bullets = [
                f"Impuesto Total actual (L.24c): {_fmt_money(base_calc.line_24c_total_tax_with_1062)} | Retenciones totales (L.25d): {_fmt_money(base_calc.line_25d_total_withholding)}.",
                "Usa **Herramientas → Planificador W-4, 1040-ES y Prórrogas** si cambias de empleo, te casas o agregas un segundo trabajo.",
            ]
        return {
            "ok": True,
            "topic_id": "sim_w4_withholding",
            "title": f"Cálculo de Retención W-4 por Cheque ({prof} — {yr})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Cálculo en vivo RAM ({yr}) + Form W-4 Paso 4(c) & Form 1040-ES",
            "action": {"tool": "planner", "label": "Abrir Planificador W-4 / 1040-ES"},
            "followups": [
                "¿Cómo puedo bajar mis impuestos legalmente en este perfil?",
                "¿Por qué debo pagar o me salió poco reembolso?",
                "¿Cómo funcionan el Form W-4 y los pagos estimados 1040-ES?",
            ],
            "live_diagnostic": True,
            "is_simulation": True,
            "meta": meta or {},
        }

    if owed > 0.01:
        per_check = round(owed / periods, 2)
        summary = (
            f"Based on your current balance due of **{_fmt_money(owed)}**, you would need **{_fmt_money(per_check)} extra withholding per paycheck** "
            f"on a **{freq_en}** schedule (Form W-4, **Step 4(c)**) to land near **$0.00** next year if income stays similar."
        )
        bullets = [
            f"Pay-frequency breakdown: **{_fmt_money(owed / 52)}/week** (52) | **{_fmt_money(owed / 26)}/biweekly** (26) | **{_fmt_money(owed / 24)}/semimonthly** (24) | **{_fmt_money(owed / 12)}/month** (12).",
            f"If you also have 1099 / self-employment income (current SE tax: {_fmt_money(base_calc.schedule_se.line_12_total_se_tax)}), you can cover it either via W-4 Step 4(c) or **4 quarterly 1040-ES payments** of ~{_fmt_money(owed / 4)} each.",
            "Open **Tools → W-4, 1040-ES & Extensions Planner** to fine-tune withholding or generate 1040-ES vouchers.",
            "Informational note: RAM estimate assuming similar income and credits next year; verify any W-4 changes with payroll or official IRS guidance.",
        ]
    elif refund > 600.0:
        over_biweekly = round(refund / periods, 2)
        summary = (
            f"You currently **owe $0.00** — your estimated refund is **{_fmt_money(refund)}**, meaning you are over-withholding roughly **{_fmt_money(over_biweekly)} per paycheck** ({freq_en})."
        )
        bullets = [
            "You do not need extra withholding on W-4 Step 4(c).",
            "If you prefer larger take-home paychecks instead of a big refund next spring, review W-4 Step 3 (dependents) and remove unnecessary Step 4(c) extra withholding.",
            "Informational note: RAM estimate based on your current profile; keep a buffer if you expect unwithheld side income.",
        ]
    else:
        summary = (
            f"Your withholding is already well-balanced! At {_format_outcome_short(base_calc, False)}, "
            "you don't need extra W-4 Step 4(c) withholding if your income stays steady."
        )
        bullets = [
            f"Current Total Tax (L.24c): {_fmt_money(base_calc.line_24c_total_tax_with_1062)} | Total Withholding (L.25d): {_fmt_money(base_calc.line_25d_total_withholding)}.",
            "Open **Tools → W-4, 1040-ES & Extensions Planner** whenever you start a second job or change marital status.",
        ]
    return {
        "ok": True,
        "topic_id": "sim_w4_withholding",
        "title": f"W-4 Per-Paycheck Withholding Estimate ({prof} — {yr})",
        "summary": summary,
        "bullets": bullets,
        "source": f"Live RAM Calculation ({yr}) + Form W-4 Step 4(c) & Form 1040-ES",
        "action": {"tool": "planner", "label": "Open W-4 / 1040-ES Planner"},
        "followups": [
            "How can I legally lower my taxes in this profile?",
            "Why do I owe or have a small refund?",
            "How do Form W-4 and 1040-ES estimated taxes work?",
        ],
        "live_diagnostic": True,
        "is_simulation": True,
        "meta": meta or {},
    }


def _extract_prior_sim_context(history: Optional[list[dict[str, Any]]]) -> Optional[dict[str, Any]]:
    """Inspect the latest simulation turn in conversation history to support multi-turn chaining."""
    if not isinstance(history, list) or not history:
        return None
    for i in range(len(history) - 1, max(-1, len(history) - 7), -1):
        turn = history[i]
        if not isinstance(turn, dict):
            continue
        if isinstance(turn.get("sim_context"), dict) and turn["sim_context"].get("kind"):
            return dict(turn["sim_context"])
        tid = str(turn.get("topic_id") or "")
        if tid.startswith("sim_") and not tid.startswith("sim_needs_income_"):
            kind = tid[len("sim_") :]
            # Also find the immediately preceding user text to recover standalone wages/status
            prior_user_text = ""
            if i > 0 and isinstance(history[i - 1], dict) and history[i - 1].get("role") == "user":
                prior_user_text = str(history[i - 1].get("text") or "")
            pnorm = _norm(prior_user_text)
            return {
                "kind": kind,
                "amount": _extract_money_amount(pnorm),
                "is_subtract": bool(re.search(r"\b(menos|bajo|baja|reduc|pierdo|less|lower|decrease|drop|cut)\b", pnorm)),
                "prior_text": prior_user_text,
            }
    return None


def _try_parse_compound_factors(norm_q: str) -> list[dict[str, Any]]:
    """Parse multi-factor scenarios like 'gano $5,000 más y aporto $3,000 a una IRA'."""
    # Split on Spanish/English clause joiners (" y ", " and ", " ademas ", " plus ", ", ")
    raw_clauses = [
        c.strip()
        for c in re.split(r"(?:\s+y\s+tambien\s+|\s+y\s+ademas\s+|\s+ademas\s+de\s+|\s+and\s+also\s+|\s+y\s+|\s+and\s+|\s+plus\s+|,\s+)", norm_q)
        if c.strip()
    ]
    if len(raw_clauses) < 2:
        return []

    factors: list[dict[str, Any]] = []
    seen_kinds: set[str] = set()
    for cl in raw_clauses:
        c_amt = _extract_money_amount(cl)
        c_fs = detect_mentioned_filing_status(cl)
        if re.search(r"\b(ira|ira tradicional|traditional ira|cuenta ira)\b", cl) and c_amt is not None:
            factors.append({"kind": "ira", "amount": c_amt})
            seen_kinds.add("ira")
        elif re.search(r"\b(hsa|8889|cuenta de ahorro medico|health savings)\b", cl) and c_amt is not None:
            factors.append({"kind": "hsa", "amount": c_amt})
            seen_kinds.add("hsa")
        elif re.search(r"\b(hipoteca|hipotecario|mortgage|1098)\b", cl) and not re.search(r"\b1098-?vli\b", cl) and c_amt is not None:
            factors.append({"kind": "mortgage", "amount": c_amt})
            seen_kinds.add("mortgage")
        elif re.search(r"\b(dono|donar|donara|donativo|caridad|charity|donate|donation)\b", cl) and c_amt is not None:
            factors.append({"kind": "charity", "amount": c_amt})
            seen_kinds.add("charity")
        elif re.search(r"\b(propina|propinas|tips|codigo tp|code tp)\b", cl) and c_amt is not None:
            factors.append({"kind": "sch1a_tips", "amount": c_amt})
            seen_kinds.add("sch1a_tips")
        elif re.search(r"\b(hora extra|horas extra|tiempo extra|overtime|codigo tt|code tt)\b", cl) and c_amt is not None:
            factors.append({"kind": "sch1a_overtime", "amount": c_amt})
            seen_kinds.add("sch1a_overtime")
        elif re.search(r"\b(1099-?nec|1099|cuenta propia|negocio|independiente|contratista|freelance|uber|doordash|schedule c|self-employ)\b", cl) and c_amt is not None:
            factors.append({"kind": "se_1099", "amount": c_amt})
            seen_kinds.add("se_1099")
        elif re.search(r"\b(hijo|hija|hijos|hijas|nino|nina|bebe|dependiente|dependientes|child|children|kid|kids|dependent|dependents|baby)\b", cl) and c_amt is None:
            factors.append({"kind": "dependent", "count": _extract_child_count(cl)})
            seen_kinds.add("dependent")
        elif re.search(r"\b(w-?2|salario|salarios|sueldo|gano|ganara|ganar|ingreso|ingresos|bono|bonus|aumento|earn|make|salary|wages|income)\b", cl) and c_amt is not None:
            is_sub = bool(re.search(r"\b(menos|bajo|baja|reduc|pierdo|quita|less|lower|decrease|drop|cut)\b", cl))
            factors.append({"kind": "wages", "amount": c_amt, "is_subtract": is_sub})
            seen_kinds.add("wages")
        elif c_fs is not None and re.search(r"\b(cambio|cambiar|declaro|declarara|switch|file as|como)\b", cl):
            factors.append({"kind": "filing_status", "status": c_fs})
            seen_kinds.add("filing_status")

    return factors if len(seen_kinds) >= 2 else []


def try_run_what_if_simulation(
    question: str,
    *,
    lang: str = "en",
    tax_year: int = 2026,
    active_input: Optional[TaxReturnInput] = None,
    active_calc: Optional[Form1040Result] = None,
    meta: Optional[dict[str, Any]] = None,
    history: Optional[list[dict[str, Any]]] = None,
) -> Optional[dict[str, Any]]:
    """Run an in-memory Form 1040 what-if simulation if the question asks a scenario.

    Supports single-variable, compound multi-factor scenarios, filing-status comparisons,
    W-4 extra withholding guidance, and multi-turn follow-up chaining.
    """
    norm_q = _norm(question)
    is_es = str(lang or "en").lower().startswith("es")
    yr = int((active_input.tax_year if active_input else tax_year) or 2026)

    prior_sim = _extract_prior_sim_context(history)
    is_sim_followup = bool(prior_sim and _SIM_FOLLOWUP_RE.search(norm_q) and len(norm_q) <= 85)
    is_w4_helper = bool(_W4_WITHHOLDING_HELPER_RE.search(norm_q))
    all_fs = detect_all_mentioned_filing_statuses(norm_q)
    is_status_compare = len(all_fs) >= 2 and bool(_COMPARE_STATUS_CUE_RE.search(norm_q) or re.search(r"\b(o|or)\b", norm_q))

    if not (_WHAT_IF_TRIGGER_RE.search(norm_q) or is_sim_followup or is_w4_helper or is_status_compare):
        return None

    base_inp = copy.deepcopy(active_input) if active_input is not None else TaxReturnInput(tax_year=yr)
    base_calc = active_calc if (active_input is not None and active_calc is not None) else calculate_return(base_inp)
    sim_inp = copy.deepcopy(base_inp)
    has_base_income = float(base_calc.line_9_total_income or 0.0) > 0.0

    amt = _extract_money_amount(norm_q)
    target_fs = all_fs[0] if all_fs else None

    # A) W-4 Per-Paycheck Withholding Advisor ("¿Cuánto más debo retener por cheque para no deber?")
    if is_w4_helper:
        return _build_w4_withholding_helper(base_inp, base_calc, norm_q, yr, is_es, meta)

    # B) Direct Filing Status Comparison ("¿Me conviene más declarar Soltero o Cabeza de Familia?")
    if is_status_compare:
        return _build_status_comparison_response(all_fs[0], all_fs[1], base_inp, amt, yr, is_es, meta)

    # C) Compound Multi-Factor Simulation ("¿Qué pasa si gano $5,000 más y aporto $3,000 a una IRA?")
    compound_factors = _try_parse_compound_factors(norm_q)
    if compound_factors:
        adds_income = any(f["kind"] in ("wages", "se_1099") for f in compound_factors)
        if not has_base_income and not adds_income:
            return _build_needs_income_response(
                "compound",
                "al combinar estos ajustes en tu declaración",
                "when combining these changes on your return",
                base_inp,
                yr,
                is_es,
                meta,
            )
        labels_es: list[str] = []
        labels_en: list[str] = []
        for f in compound_factors:
            k = f["kind"]
            if k == "wages":
                a = float(f["amount"])
                if f.get("is_subtract"):
                    if sim_inp.w2s:
                        sim_inp.w2s[0].wages_box1 = max(0.0, float(sim_inp.w2s[0].wages_box1 or 0.0) - a)
                    labels_es.append(f"-{_fmt_money(a)} W-2")
                    labels_en.append(f"-{_fmt_money(a)} W-2")
                else:
                    sim_inp.w2s.append(W2Entry(id="sim_cmp_w2", wages_box1=a))
                    labels_es.append(f"+{_fmt_money(a)} W-2")
                    labels_en.append(f"+{_fmt_money(a)} W-2")
            elif k == "se_1099":
                a = float(f["amount"])
                sim_inp.form_1099_necs.append(Form1099NecMiscKEntry(id="sim_cmp_nec", form_type="1099-NEC", payer_name="Simulated Client", nonemployee_comp_or_gross=a))
                labels_es.append(f"+{_fmt_money(a)} 1099-NEC")
                labels_en.append(f"+{_fmt_money(a)} 1099-NEC")
            elif k == "ira":
                a = float(f["amount"])
                sim_inp.sch1_trad_ira_contrib_taxpayer = float(sim_inp.sch1_trad_ira_contrib_taxpayer or 0.0) + a
                labels_es.append(f"+{_fmt_money(a)} IRA")
                labels_en.append(f"+{_fmt_money(a)} IRA")
            elif k == "hsa":
                a = float(f["amount"])
                sim_inp.sch1_hsa_deduction_8889 = float(sim_inp.sch1_hsa_deduction_8889 or 0.0) + a
                labels_es.append(f"+{_fmt_money(a)} HSA")
                labels_en.append(f"+{_fmt_money(a)} HSA")
            elif k == "charity":
                a = float(f["amount"])
                sim_inp.non_itemizer_cash_charity = float(sim_inp.non_itemizer_cash_charity or 0.0) + a
                sim_inp.sch_a_charity_cash = float(sim_inp.sch_a_charity_cash or 0.0) + a
                labels_es.append(f"+{_fmt_money(a)} Caridad")
                labels_en.append(f"+{_fmt_money(a)} Charity")
            elif k == "mortgage":
                a = float(f["amount"])
                sim_inp.sch_a_auto_optimize = True
                sim_inp.form_1098_mortgages.append(Form1098MortgageEntry(id="sim_cmp_1098", lender_name="Simulated Lender", mortgage_interest_box1=a, outstanding_principal_box2=min(a * 15.0, 500_000.0), origination_date_box3=f"{yr - 2}-06-01"))
                labels_es.append(f"+{_fmt_money(a)} Hipoteca")
                labels_en.append(f"+{_fmt_money(a)} Mortgage")
            elif k == "sch1a_tips":
                a = float(f["amount"])
                if not sim_inp.w2s:
                    sim_inp.w2s.append(W2Entry(id="sim_cmp_tips", wages_box1=max(a, 40_000.0)))
                sim_inp.w2s[0].qualified_tips_tp = float(sim_inp.w2s[0].qualified_tips_tp or 0.0) + a
                labels_es.append(f"+{_fmt_money(a)} Propinas TP")
                labels_en.append(f"+{_fmt_money(a)} Tips TP")
            elif k == "sch1a_overtime":
                a = float(f["amount"])
                if not sim_inp.w2s:
                    sim_inp.w2s.append(W2Entry(id="sim_cmp_ot", wages_box1=max(a, 40_000.0)))
                sim_inp.w2s[0].qualified_overtime_tt = float(sim_inp.w2s[0].qualified_overtime_tt or 0.0) + a
                labels_es.append(f"+{_fmt_money(a)} Horas Extra TT")
                labels_en.append(f"+{_fmt_money(a)} Overtime TT")
            elif k == "dependent":
                cnt = int(f.get("count", 1))
                for i in range(cnt):
                    sim_inp.dependents.append(
                        DependentInfo(
                            first_name=f"SimChild{i + 1}", last_name="Simulated", relationship="son",
                            dob=f"{yr - 8}-06-15", has_valid_ssn=True, is_us_citizen_national_resident=True,
                            lived_with_taxpayer_more_than_half_2026=True, lived_in_us_more_than_half_2026=True,
                            months_lived_in_us_2026=12,
                        )
                    )
                labels_es.append(f"+{cnt} Hijo(s) <17")
                labels_en.append(f"+{cnt} Child(ren) <17")
            elif k == "filing_status":
                fs_val: FilingStatus = f["status"]
                sim_inp.filing_status = fs_val
                labels_es.append(_STATUS_LABELS["es"][fs_val.value])
                labels_en.append(_STATUS_LABELS["en"][fs_val.value])

        sim_calc = calculate_return(sim_inp)
        d_agi = round(sim_calc.line_11b_agi - base_calc.line_11b_agi, 2)
        d_ded = round(sim_calc.line_14_total_deductions - base_calc.line_14_total_deductions, 2)
        d_tax = round(sim_calc.line_24c_total_tax_with_1062 - base_calc.line_24c_total_tax_with_1062, 2)
        d_net = round(_net_position(sim_calc) - _net_position(base_calc), 2)
        sim_fs_lbl = _STATUS_LABELS["es" if is_es else "en"][sim_inp.filing_status.value]
        combo_es = " + ".join(labels_es)
        combo_en = " + ".join(labels_en)
        if is_es:
            summary = (
                f"**Impacto combinado ({combo_es})** en {sim_fs_lbl} ({yr}): "
                f"**{_fmt_signed_money(d_net)}** neto en tu resultado — tu impuesto total cambia en **{_fmt_signed_money(d_tax)}**, "
                f"pasando de {_format_outcome_short(base_calc, True)} a **{_format_outcome_short(sim_calc, True)}**."
            )
            bullets = [
                f"**Factores simulados juntos:** {combo_es}.",
                f"**AGI (Línea 11b):** {_fmt_money(base_calc.line_11b_agi)} → **{_fmt_money(sim_calc.line_11b_agi)}** ({_fmt_signed_money(d_agi)}).",
                f"**Deducciones (Línea 14):** {_fmt_money(base_calc.line_14_total_deductions)} → **{_fmt_money(sim_calc.line_14_total_deductions)}** ({_fmt_signed_money(d_ded)}).",
                f"**Impuesto Total (Línea 24c):** {_fmt_money(base_calc.line_24c_total_tax_with_1062)} → **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** ({_fmt_signed_money(d_tax)} | Tramo marginal: {sim_calc.marginal_tax_bracket_pct:.0f} %).",
                "Nota informativa: simulación combinada 100 % temporal en memoria RAM (tu perfil guardado NO se modificó); cada deducción o crédito requiere cumplir los requisitos oficiales del IRS.",
            ]
        else:
            summary = (
                f"**Combined impact ({combo_en})** filing {sim_fs_lbl} ({yr}): "
                f"**{_fmt_signed_money(d_net)}** net effect — total tax changes by **{_fmt_signed_money(d_tax)}**, "
                f"moving from {_format_outcome_short(base_calc, False)} to **{_format_outcome_short(sim_calc, False)}**."
            )
            bullets = [
                f"**Factors simulated together:** {combo_en}.",
                f"**AGI (Line 11b):** {_fmt_money(base_calc.line_11b_agi)} → **{_fmt_money(sim_calc.line_11b_agi)}** ({_fmt_signed_money(d_agi)}).",
                f"**Deductions (Line 14):** {_fmt_money(base_calc.line_14_total_deductions)} → **{_fmt_money(sim_calc.line_14_total_deductions)}** ({_fmt_signed_money(d_ded)}).",
                f"**Total Tax (Line 24c):** {_fmt_money(base_calc.line_24c_total_tax_with_1062)} → **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** ({_fmt_signed_money(d_tax)} | Marginal bracket: {sim_calc.marginal_tax_bracket_pct:.0f}%).",
                "Informational note: 100% temporary RAM compound simulation (your saved return was NOT modified); each deduction or credit requires meeting official IRS eligibility rules.",
            ]
        return {
            "ok": True,
            "topic_id": "sim_compound",
            "title": (f"Simulación Combinada en RAM: {combo_es}" if is_es else f"Compound RAM Simulation: {combo_en}"),
            "summary": summary,
            "bullets": bullets,
            "source": (f"Simulador Combinado Form 1040 en RAM ({yr}) + Reglas Oficiales del IRS" if is_es else f"Live RAM Compound Form 1040 Simulator ({yr}) + Official IRS Rules"),
            "action": {"tab": "inspector", "label": "Abrir Resumen 1040" if is_es else "Open 1040 Summary"},
            "followups": (
                ["¿Cómo puedo bajar mis impuestos legalmente en este perfil?", "Explica mi reembolso o saldo en este perfil"]
                if is_es
                else ["How can I legally lower my taxes in this profile?", "Explain my refund or balance due in this profile"]
            ),
            "live_diagnostic": True,
            "is_simulation": True,
            "sim_context": {"kind": "compound", "factors": len(compound_factors)},
            "meta": meta or {},
        }

    # Identify single scenario type in priority order
    is_ira = bool(re.search(r"\b(ira|ira tradicional|traditional ira|cuenta ira)\b", norm_q))
    is_hsa = bool(re.search(r"\b(hsa|8889|cuenta de ahorro medico|health savings)\b", norm_q))
    is_mortgage = bool(re.search(r"\b(hipoteca|hipotecario|hipotecarios|mortgage|1098)\b", norm_q)) and not bool(re.search(r"\b1098-?vli\b", norm_q))
    is_charity = bool(re.search(r"\b(dono|donar|donara|donativo|donativos|caridad|charity|donate|donating|donation)\b", norm_q))
    is_tips = bool(re.search(r"\b(propina|propinas|tips|codigo tp|code tp)\b", norm_q))
    is_overtime = bool(re.search(r"\b(hora extra|horas extra|tiempo extra|overtime|codigo tt|code tt)\b", norm_q))
    is_se_1099 = bool(re.search(r"\b(1099-?nec|1099|cuenta propia|negocio|independiente|contratista|freelance|uber|doordash|schedule c|self-employ)\b", norm_q))
    is_child = bool(re.search(r"\b(hijo|hija|hijos|hijas|nino|nina|bebe|dependiente|dependientes|child|children|kid|kids|dependent|dependents|baby)\b", norm_q))
    is_wages = bool(re.search(r"\b(w-?2|salario|salarios|sueldo|gano|ganara|ganar|ingreso|ingresos|bono|bonus|aumento|earn|make|salary|wages|income)\b", norm_q))
    is_subtract = bool(re.search(r"\b(menos|bajo|baja|reduc|pierdo|less|lower|decrease|drop|cut)\b", norm_q)) and not bool(re.search(r"\b(bono|bonus|aumento|raise|mas|extra|adicional|more)\b", norm_q))
    is_delta_word = bool(re.search(r"\b(mas|extra|adicional|aumento|bono|bonus|agrego|anado|sumo|subo|bajo|menos|more|additional|add|raise|less|lower)\b", norm_q))

    # Multi-turn simulation follow-up inheritance ("¿Y si fueran $10,000?", "¿Y si fuera Cabeza de Familia?")
    if is_sim_followup and prior_sim:
        pkind = str(prior_sim.get("kind") or "")
        any_explicit_type = any((is_ira, is_hsa, is_mortgage, is_charity, is_tips, is_overtime, is_se_1099, is_child, is_wages))
        if not any_explicit_type:
            if amt is not None:
                if pkind == "ira":
                    is_ira = True
                elif pkind == "hsa":
                    is_hsa = True
                elif pkind == "mortgage":
                    is_mortgage = True
                elif pkind == "charity":
                    is_charity = True
                elif pkind == "sch1a_tips":
                    is_tips = True
                elif pkind == "sch1a_overtime":
                    is_overtime = True
                elif pkind == "se_1099":
                    is_se_1099 = True
                elif pkind == "wages":
                    is_wages = True
                    if prior_sim.get("is_subtract"):
                        is_subtract = True
                    elif not has_base_income and prior_sim.get("is_standalone"):
                        is_delta_word = False
                    elif has_base_income:
                        is_delta_word = True
            elif target_fs is not None and pkind == "wages" and prior_sim.get("amount") and not has_base_income:
                # Re-run prior standalone wage estimate under the newly requested filing status!
                amt = float(prior_sim["amount"])
                is_wages = True

    scenario_key = ""
    scenario_title_es = ""
    scenario_title_en = ""
    action: Optional[dict[str, str]] = None
    extra_notes_es: list[str] = []
    extra_notes_en: list[str] = []
    followups_es: list[str] = []
    followups_en: list[str] = []

    # 1) Traditional IRA contribution
    if is_ira and amt is not None:
        if not has_base_income:
            return _build_needs_income_response("ira", f"al aportar {_fmt_money(amt)} a una IRA tradicional", f"by contributing {_fmt_money(amt)} to a Traditional IRA", base_inp, yr, is_es, meta)
        scenario_key = "ira"
        sim_inp.sch1_trad_ira_contrib_taxpayer = float(sim_inp.sch1_trad_ira_contrib_taxpayer or 0.0) + amt
        scenario_title_es = f"Simulación en RAM: Aportar {_fmt_money(amt)} a IRA Tradicional"
        scenario_title_en = f"RAM Simulation: Contributing {_fmt_money(amt)} to a Traditional IRA"
        action = {"tab": "sch1_1a", "label": "Ir a Schedule 1 (Ajustes)" if is_es else "Open Schedule 1 (Adjustments)"}
        extra_notes_es.append("Recuerda verificar los límites anuales y las reglas de deducibilidad si tú o tu cónyuge tienen plan de retiro laboral (401k).")
        extra_notes_en.append("Verify annual contribution limits and deductibility phaseouts if you or your spouse are covered by a workplace retirement plan (401k).")
        followups_es = ["¿Qué pasa si aporto $4,000 a una HSA?", "Explica mi reembolso o saldo en este perfil", "¿Cuáles son las reglas de IRA y 1099-R?"]
        followups_en = ["What if I contribute $4,000 to an HSA?", "Explain my refund or balance due in this profile", "Explain IRA and 1099-R rules"]

    # 2) HSA contribution
    elif is_hsa and amt is not None:
        if not has_base_income:
            return _build_needs_income_response("hsa", f"al aportar {_fmt_money(amt)} a una HSA", f"by contributing {_fmt_money(amt)} to an HSA", base_inp, yr, is_es, meta)
        scenario_key = "hsa"
        sim_inp.sch1_hsa_deduction_8889 = float(sim_inp.sch1_hsa_deduction_8889 or 0.0) + amt
        scenario_title_es = f"Simulación en RAM: Aportar {_fmt_money(amt)} a HSA (Form 8889)"
        scenario_title_en = f"RAM Simulation: Contributing {_fmt_money(amt)} to an HSA (Form 8889)"
        action = {"tab": "sch1_1a", "label": "Ir a Schedule 1 (HSA)" if is_es else "Open Schedule 1 (HSA)"}
        extra_notes_es.append("Para deducir aportes HSA en Schedule 1 Línea 13 debes estar inscrito en un plan médico elegible de deducible alto (HDHP).")
        extra_notes_en.append("To deduct HSA contributions on Schedule 1 Line 13, you must be enrolled in an HSA-eligible High Deductible Health Plan (HDHP).")
        followups_es = ["¿Qué pasa si aporto $3,000 a una IRA tradicional?", "Explica mi reembolso o saldo en este perfil"]
        followups_en = ["What if I contribute $3,000 to a Traditional IRA?", "Explain my refund or balance due in this profile"]

    # 3) Mortgage interest (Form 1098 / Schedule A)
    elif is_mortgage and amt is not None:
        if not has_base_income:
            return _build_needs_income_response("mortgage", f"al agregar {_fmt_money(amt)} en intereses hipotecarios", f"by adding {_fmt_money(amt)} in mortgage interest", base_inp, yr, is_es, meta)
        scenario_key = "mortgage"
        sim_inp.sch_a_auto_optimize = True
        sim_inp.form_1098_mortgages.append(
            Form1098MortgageEntry(
                id="sim_1098",
                lender_name="Simulated Lender",
                mortgage_interest_box1=amt,
                outstanding_principal_box2=min(amt * 15.0, 500_000.0),
                origination_date_box3=f"{yr - 2}-06-01",
            )
        )
        scenario_title_es = f"Simulación en RAM: Agregar {_fmt_money(amt)} en Intereses Hipotecarios"
        scenario_title_en = f"RAM Simulation: Adding {_fmt_money(amt)} in Mortgage Interest"
        action = {"tab": "deductions", "label": "Ir a Schedule A / Deducciones" if is_es else "Open Schedule A / Deductions"}
        followups_es = ["Compara mi Deducción Estándar vs. Schedule A", f"¿Cuál es el límite SALT en {yr}?", "¿Qué pasa si dono $1,000 a caridad?"]
        followups_en = ["Compare my Standard vs. Schedule A deduction", f"What is the SALT deduction cap for {yr}?", "What if I donate $1,000 to charity?"]

    # 4) Charitable donation (Line 12f & Schedule A)
    elif is_charity and amt is not None:
        if not has_base_income:
            return _build_needs_income_response("charity", f"al donar {_fmt_money(amt)} a caridad", f"by donating {_fmt_money(amt)} to charity", base_inp, yr, is_es, meta)
        scenario_key = "charity"
        sim_inp.non_itemizer_cash_charity = float(sim_inp.non_itemizer_cash_charity or 0.0) + amt
        sim_inp.sch_a_charity_cash = float(sim_inp.sch_a_charity_cash or 0.0) + amt
        scenario_title_es = f"Simulación en RAM: Donativo en Efectivo de {_fmt_money(amt)}"
        scenario_title_en = f"RAM Simulation: Cash Charitable Donation of {_fmt_money(amt)}"
        action = {"tab": "deductions", "label": "Ir a Deducciones y Caridad" if is_es else "Open Deductions & Charity"}
        extra_notes_es.append(f"En {yr}, si usas Deducción Estándar puedes deducir donativos en efectivo en Línea 12f (tope $1,000 Soltero / $2,000 MFJ); si detallas en Schedule A, aplica el piso de 0.5 % del AGI.")
        extra_notes_en.append(f"In {yr}, non-itemizers can deduct cash charity on Line 12f (up to $1,000 Single / $2,000 MFJ); itemizers on Schedule A are subject to the 0.5% AGI floor.")
        followups_es = ["Explica la deducción de donativos Línea 12f", "Compara mi Deducción Estándar vs. Schedule A"]
        followups_en = ["Explain Line 12f non-itemizer charity", "Compare my Standard vs. Schedule A deduction"]

    # 5) Qualified Tips or Overtime (Schedule 1-A)
    elif (is_tips or is_overtime) and amt is not None:
        scenario_key = "sch1a_tips" if is_tips else "sch1a_overtime"
        if not sim_inp.w2s:
            sim_inp.w2s.append(W2Entry(id="sim_w2", wages_box1=max(amt, 40_000.0)))
        if is_tips:
            sim_inp.w2s[0].qualified_tips_tp = float(sim_inp.w2s[0].qualified_tips_tp or 0.0) + amt
            if sim_inp.w2s[0].wages_box1 < sim_inp.w2s[0].qualified_tips_tp:
                sim_inp.w2s[0].wages_box1 += amt
            scenario_title_es = f"Simulación en RAM: {_fmt_money(amt)} en Propinas Calificadas (TP)"
            scenario_title_en = f"RAM Simulation: {_fmt_money(amt)} in Qualified Tips (TP)"
        else:
            sim_inp.w2s[0].qualified_overtime_tt = float(sim_inp.w2s[0].qualified_overtime_tt or 0.0) + amt
            if sim_inp.w2s[0].wages_box1 < sim_inp.w2s[0].qualified_overtime_tt:
                sim_inp.w2s[0].wages_box1 += amt
            scenario_title_es = f"Simulación en RAM: {_fmt_money(amt)} en Horas Extra Calificadas (TT)"
            scenario_title_en = f"RAM Simulation: {_fmt_money(amt)} in Qualified Overtime (TT)"
        action = {"tab": "sch1_1a", "label": "Ir a Schedule 1-A" if is_es else "Open Schedule 1-A"}
        followups_es = ["Revisa mis deducciones Schedule 1-A en este perfil", "Explica las casillas del W-2 (1, 2, 12 y 17)"]
        followups_en = ["Check my Schedule 1-A deductions in this profile", "Explain Form W-2 boxes (1, 2, 12 & 17)"]

    # 6) Add dependent / qualifying child
    elif is_child and amt is None:
        if not has_base_income:
            return _build_needs_income_response("dependent", "al agregar un dependiente/hijo calificado", "by adding a qualifying dependent/child", base_inp, yr, is_es, meta)
        scenario_key = "dependent"
        count = _extract_child_count(norm_q)
        for i in range(count):
            sim_inp.dependents.append(
                DependentInfo(
                    first_name=f"SimChild{i + 1}",
                    last_name="Simulated",
                    relationship="son",
                    dob=f"{yr - 8}-06-15",
                    has_valid_ssn=True,
                    is_us_citizen_national_resident=True,
                    lived_with_taxpayer_more_than_half_2026=True,
                    lived_in_us_more_than_half_2026=True,
                    months_lived_in_us_2026=12,
                )
            )
        scenario_title_es = f"Simulación en RAM: Agregar {count} Hijo(s) Calificado(s) (<17 años)"
        scenario_title_en = f"RAM Simulation: Adding {count} Qualifying Child(ren) (Under 17)"
        action = {"tab": "personal", "label": "Ir a Dependientes" if is_es else "Open Dependents"}
        extra_notes_es.append("Simulación asumiendo hijo menor de 17 años con SSN válido para trabajar que vivió más de medio año contigo en EE. UU. (aplica CTC/ACTC y puede activar/aumentar el EIC).")
        extra_notes_en.append("Simulated assuming a child under age 17 with a valid work-authorized SSN living with you >6 months in the U.S. (applies CTC/ACTC and may unlock/increase EIC).")
        followups_es = ["Explica mi CTC / ACTC en este perfil", "¿Por qué califiqué o no califiqué para EIC?", "¿Qué pasa si cambio a Cabeza de Familia (HOH)?"]
        followups_en = ["Explain my CTC / ACTC in this profile", "Why did or didn't I qualify for EIC?", "What if I switch to Head of Household (HOH)?"]

    # 7) Self-employment / 1099-NEC income
    elif is_se_1099 and amt is not None:
        scenario_key = "se_1099"
        sim_inp.form_1099_necs.append(
            Form1099NecMiscKEntry(
                id="sim_1099nec",
                form_type="1099-NEC",
                payer_name="Simulated Client",
                nonemployee_comp_or_gross=amt,
            )
        )
        scenario_title_es = f"Simulación en RAM: Agregar {_fmt_money(amt)} por Cuenta Propia (1099-NEC)"
        scenario_title_en = f"RAM Simulation: Adding {_fmt_money(amt)} Self-Employment (1099-NEC)"
        action = {"tab": "income", "label": "Ir a Ingresos / Schedule C" if is_es else "Open Income / Schedule C"}
        extra_notes_es.append("El ingreso 1099-NEC sin gastos genera impuesto de Trabajo por Cuenta Propia (Schedule SE 15.3 % sobre el 92.35 %) además del impuesto sobre el ingreso; TaxPrep aplica automáticamente la deducción del 50 % del SE y la deducción QBI (si califica).")
        extra_notes_en.append("Net 1099-NEC income triggers Self-Employment tax (Schedule SE 15.3% on 92.35%) in addition to income tax; TaxPrep automatically applies the 50% SE tax adjustment and QBI deduction (if eligible).")
        followups_es = ["¿Cómo funcionan el Schedule C y el impuesto SE?", "¿Cómo funcionan los pagos estimados 1040-ES?", "¿Qué pasa si aporto $3,000 a una IRA tradicional?"]
        followups_en = ["How do Schedule C and Self-Employment tax work?", "How do Form 1040-ES estimated taxes work?", "What if I contribute $3,000 to a Traditional IRA?"]

    # 8) Filing status switch / comparison (with optional income amount)
    elif target_fs is not None and (amt is None or re.search(r"\b(cambio|cambiar|declaro como|declarara como|switch|file as|compara|compare|vs)\b", norm_q)):
        if not has_base_income and amt is None:
            target_lbl = _STATUS_LABELS["es" if is_es else "en"][target_fs.value]
            return _build_needs_income_response("filing_status", f"al cambiar a {target_lbl}", f"by switching to {target_lbl}", base_inp, yr, is_es, meta)
        scenario_key = "filing_status"
        sim_inp.filing_status = target_fs
        if amt is not None and not has_base_income:
            base_inp.w2s.append(W2Entry(id="sim_base_w2", wages_box1=amt))
            base_calc = calculate_return(base_inp)
            sim_inp.w2s.append(W2Entry(id="sim_w2", wages_box1=amt))
        target_lbl = _STATUS_LABELS["es" if is_es else "en"][target_fs.value]
        base_lbl = _STATUS_LABELS["es" if is_es else "en"][base_inp.filing_status.value]
        scenario_title_es = f"Simulación en RAM: Cambiar de {base_lbl} a {target_lbl}"
        scenario_title_en = f"RAM Simulation: Switching from {base_lbl} to {target_lbl}"
        action = {"tab": "personal", "label": "Ir a Estado Civil" if is_es else "Open Filing Status"}
        extra_notes_es.append(f"El estado civil no es de libre elección: debes cumplir los requisitos legales del IRS para {target_lbl} al 31 de diciembre de {yr}.")
        extra_notes_en.append(f"Filing status is determined by IRS eligibility rules as of December 31, {yr}—confirm you legally qualify for {target_lbl} before changing.")
        followups_es = ["¿Cuáles son los 5 estados civiles federales?", "Compara mi Deducción Estándar vs. Schedule A", "Explica mi reembolso o saldo en este perfil"]
        followups_en = ["Explain the 5 federal filing statuses", "Compare my Standard vs. Schedule A deduction", "Explain my refund or balance due in this profile"]

    # 9) Add / subtract / set W-2 wages (including "cuánto impuesto pago si gano $65,000 siendo Soltero")
    elif amt is not None and (is_wages or is_delta_word or target_fs is not None):
        if not has_base_income and (is_delta_word or is_subtract):
            return _build_needs_income_response("wages", f"al sumar o restar {_fmt_money(amt)} a tu salario", f"by adding or reducing {_fmt_money(amt)} on your wages", base_inp, yr, is_es, meta)
        scenario_key = "wages"
        if target_fs is not None:
            sim_inp.filing_status = target_fs
        if is_subtract:
            delta = -amt
            if sim_inp.w2s:
                sim_inp.w2s[0].wages_box1 = max(0.0, float(sim_inp.w2s[0].wages_box1 or 0.0) + delta)
            else:
                sim_inp.w2s.append(W2Entry(id="sim_w2", wages_box1=0.0))
            scenario_title_es = f"Simulación en RAM: Reducir Salario W-2 en {_fmt_money(amt)}"
            scenario_title_en = f"RAM Simulation: Reducing W-2 Wages by {_fmt_money(amt)}"
        elif not has_base_income or (not is_delta_word and target_fs is not None):
            # Clean standalone projection ("si gano $65,000 siendo Soltero")
            sim_inp.w2s = [W2Entry(id="sim_w2", wages_box1=amt)]
            fs_lbl = _STATUS_LABELS["es" if is_es else "en"][sim_inp.filing_status.value]
            scenario_title_es = f"Simulación en RAM: Ingreso Salarial de {_fmt_money(amt)} ({fs_lbl})"
            scenario_title_en = f"RAM Simulation: W-2 Wages of {_fmt_money(amt)} ({fs_lbl})"
        else:
            sim_inp.w2s.append(W2Entry(id="sim_w2_extra", wages_box1=amt))
            scenario_title_es = f"Simulación en RAM: Sumar {_fmt_money(amt)} en Salario W-2"
            scenario_title_en = f"RAM Simulation: Adding {_fmt_money(amt)} in W-2 Wages"
        action = {"tab": "income", "label": "Ir a Ingresos y W-2" if is_es else "Open Income & W-2"}
        extra_notes_es.append("Esta simulación no añade nueva retención federal (W-2 Casilla 2); si tu empleador te retiene impuestos sobre ese ingreso, el impacto neto en reembolso/saldo será menor.")
        extra_notes_en.append("This simulation adds $0 extra federal withholding (W-2 Box 2); if your employer withholds tax on that extra pay, your net refund/balance impact will be smaller.")
        followups_es = ["¿Qué pasa si aporto $3,000 a una IRA tradicional?", "¿Qué pasa si agrego 1 hijo?", "¿Cómo funcionan los tramos de impuesto?"]
        followups_en = ["What if I contribute $3,000 to a Traditional IRA?", "What if I add 1 child?", "How do federal tax brackets work?"]

    else:
        return None

    sim_calc = calculate_return(sim_inp)

    # Compare before vs after
    d_agi = round(sim_calc.line_11b_agi - base_calc.line_11b_agi, 2)
    d_ded = round(sim_calc.line_14_total_deductions - base_calc.line_14_total_deductions, 2)
    d_tax = round(sim_calc.line_24c_total_tax_with_1062 - base_calc.line_24c_total_tax_with_1062, 2)
    d_net = round(_net_position(sim_calc) - _net_position(base_calc), 2)
    d_credits = round(
        (sim_calc.line_19_ctc_odc + sim_calc.line_27a_eic + sim_calc.line_28_actc)
        - (base_calc.line_19_ctc_odc + base_calc.line_27a_eic + base_calc.line_28_actc),
        2,
    )

    sim_fs_lbl = _STATUS_LABELS["es" if is_es else "en"][sim_inp.filing_status.value]
    is_standalone = base_calc.line_9_total_income <= 0.0 and scenario_key == "wages"

    if is_es:
        if is_standalone:
            summary = (
                f"Con **{_fmt_money(sim_calc.line_9_total_income)}** de salario W-2 en **{sim_fs_lbl} ({yr})**, "
                f"tu impuesto federal estimado sería **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** "
                f"(tasa efectiva **{sim_calc.effective_tax_rate_pct:.2f} %**, tramo marginal **{sim_calc.marginal_tax_bracket_pct:.0f} %**)."
            )
        elif d_net > 0.005:
            summary = (
                f"**Beneficio neto estimado: +{_fmt_money(d_net)}** en tu declaración ({sim_fs_lbl}, {yr}). "
                f"Tu impuesto total cambiaría en **{_fmt_signed_money(d_tax)}** y tu resultado pasaría de "
                f"{_format_outcome_short(base_calc, True)} a **{_format_outcome_short(sim_calc, True)}**."
            )
        elif d_net < -0.005:
            summary = (
                f"**Impacto neto estimado: {_fmt_signed_money(d_net)}** en tu declaración ({sim_fs_lbl}, {yr}). "
                f"Tu impuesto total subiría **{_fmt_signed_money(d_tax)}** y tu resultado pasaría de "
                f"{_format_outcome_short(base_calc, True)} a **{_format_outcome_short(sim_calc, True)}**."
            )
        else:
            extra_why = ""
            if scenario_key == "mortgage" and not sim_calc.std_ded_detail.is_itemizing:
                extra_why = f" Tu Deducción Estándar ({_fmt_money(sim_calc.std_ded_detail.standard_deduction)}) sigue siendo mayor que Schedule A ({_fmt_money(sim_calc.schedule_a.line_18_total_itemized)})."
            elif base_calc.line_15_taxable_income <= 0.0:
                extra_why = " Tu ingreso tributable actual es $0.00 (no hay impuesto federal que reducir)."
            summary = f"**Sin cambio en tu impuesto federal ($0.00)** bajo este escenario ({sim_fs_lbl}, {yr}).{extra_why}"

        bullets = [
            f"**AGI (Línea 11b):** {_fmt_money(base_calc.line_11b_agi)} → **{_fmt_money(sim_calc.line_11b_agi)}** ({_fmt_signed_money(d_agi)}).",
            f"**Deducciones (Línea 14):** {_fmt_money(base_calc.line_14_total_deductions)} → **{_fmt_money(sim_calc.line_14_total_deductions)}** ({_fmt_signed_money(d_ded)} | {'Schedule A' if sim_calc.std_ded_detail.is_itemizing else 'Estándar'}).",
            f"**Impuesto Total (Línea 24c):** {_fmt_money(base_calc.line_24c_total_tax_with_1062)} → **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** ({_fmt_signed_money(d_tax)} | Tramo marginal: {sim_calc.marginal_tax_bracket_pct:.0f} %).",
        ]
        if abs(d_credits) >= 0.01:
            bullets.append(
                f"**Créditos CTC / ACTC / EIC:** cambio de **{_fmt_signed_money(d_credits)}** "
                f"(CTC L.19: {_fmt_money(sim_calc.line_19_ctc_odc)}, ACTC L.28: {_fmt_money(sim_calc.line_28_actc)}, EIC L.27a: {_fmt_money(sim_calc.line_27a_eic)})."
            )
        if scenario_key == "se_1099":
            bullets.append(
                f"**Desglose Cuenta Propia:** Impuesto SE (Schedule SE): {_fmt_money(sim_calc.schedule_se.line_12_total_se_tax)} | "
                f"Deducción 50 % SE: {_fmt_money(sim_calc.schedule_se.line_13_half_deduction)} | QBI (L.13b): {_fmt_money(sim_calc.line_13b_qbi_deduction)}."
            )
        bullets.extend(extra_notes_es)
        bullets.append("Simulación 100 % temporal en memoria RAM: tu declaración real guardada NO fue modificada.")
    else:
        if is_standalone:
            summary = (
                f"At **{_fmt_money(sim_calc.line_9_total_income)}** in W-2 wages filing **{sim_fs_lbl} ({yr})**, "
                f"your estimated federal tax would be **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** "
                f"(effective rate **{sim_calc.effective_tax_rate_pct:.2f}%**, marginal bracket **{sim_calc.marginal_tax_bracket_pct:.0f}%**)."
            )
        elif d_net > 0.005:
            summary = (
                f"**Estimated net benefit: +{_fmt_money(d_net)}** on your return ({sim_fs_lbl}, {yr}). "
                f"Total tax changes by **{_fmt_signed_money(d_tax)}**, moving your outcome from "
                f"{_format_outcome_short(base_calc, False)} to **{_format_outcome_short(sim_calc, False)}**."
            )
        elif d_net < -0.005:
            summary = (
                f"**Estimated net impact: {_fmt_signed_money(d_net)}** on your return ({sim_fs_lbl}, {yr}). "
                f"Total tax increases by **{_fmt_signed_money(d_tax)}**, moving your outcome from "
                f"{_format_outcome_short(base_calc, False)} to **{_format_outcome_short(sim_calc, False)}**."
            )
        else:
            extra_why = ""
            if scenario_key == "mortgage" and not sim_calc.std_ded_detail.is_itemizing:
                extra_why = f" Your Standard Deduction ({_fmt_money(sim_calc.std_ded_detail.standard_deduction)}) still beats Schedule A ({_fmt_money(sim_calc.schedule_a.line_18_total_itemized)})."
            elif base_calc.line_15_taxable_income <= 0.0:
                extra_why = " Your taxable income is currently $0.00 (no federal income tax to reduce)."
            summary = f"**No net change in federal tax ($0.00)** under this scenario ({sim_fs_lbl}, {yr}).{extra_why}"

        bullets = [
            f"**AGI (Line 11b):** {_fmt_money(base_calc.line_11b_agi)} → **{_fmt_money(sim_calc.line_11b_agi)}** ({_fmt_signed_money(d_agi)}).",
            f"**Deductions (Line 14):** {_fmt_money(base_calc.line_14_total_deductions)} → **{_fmt_money(sim_calc.line_14_total_deductions)}** ({_fmt_signed_money(d_ded)} | {'Schedule A' if sim_calc.std_ded_detail.is_itemizing else 'Standard'}).",
            f"**Total Tax (Line 24c):** {_fmt_money(base_calc.line_24c_total_tax_with_1062)} → **{_fmt_money(sim_calc.line_24c_total_tax_with_1062)}** ({_fmt_signed_money(d_tax)} | Marginal bracket: {sim_calc.marginal_tax_bracket_pct:.0f}%).",
        ]
        if abs(d_credits) >= 0.01:
            bullets.append(
                f"**CTC / ACTC / EIC Credits:** change of **{_fmt_signed_money(d_credits)}** "
                f"(CTC L.19: {_fmt_money(sim_calc.line_19_ctc_odc)}, ACTC L.28: {_fmt_money(sim_calc.line_28_actc)}, EIC L.27a: {_fmt_money(sim_calc.line_27a_eic)})."
            )
        if scenario_key == "se_1099":
            bullets.append(
                f"**Self-Employment Breakdown:** SE Tax (Schedule SE): {_fmt_money(sim_calc.schedule_se.line_12_total_se_tax)} | "
                f"50% SE Deduction: {_fmt_money(sim_calc.schedule_se.line_13_half_deduction)} | QBI (L.13b): {_fmt_money(sim_calc.line_13b_qbi_deduction)}."
            )
        bullets.extend(extra_notes_en)
        bullets.append("100% temporary RAM simulation: your saved tax return was NOT modified.")

    return {
        "ok": True,
        "topic_id": f"sim_{scenario_key}",
        "title": scenario_title_es if is_es else scenario_title_en,
        "summary": summary,
        "bullets": bullets,
        "source": (
            f"Simulador Form 1040 en RAM ({yr}) + Reglas Oficiales del IRS"
            if is_es
            else f"Live RAM Form 1040 Simulator ({yr}) + Official IRS Rules"
        ),
        "action": action,
        "followups": followups_es if is_es else followups_en,
        "live_diagnostic": True,
        "is_simulation": True,
        "sim_context": {
            "kind": scenario_key,
            "amount": amt,
            "is_subtract": is_subtract,
            "is_standalone": is_standalone,
        },
        "meta": meta or {},
    }
