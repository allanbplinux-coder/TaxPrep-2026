"""Bilingual (EN/ES) TaxPrep Local & IRS Form 1040 Field/Form Glossary.

Answers concise definitional questions ("¿Qué es un titular?", "¿Qué es el EIN del
empleador?", "¿Qué es el PMI?", "¿Qué es la W-2?", "¿Qué es la 1095-A?", "What is AGI?")
with plain-language definitions, where to find the value on the official form, and
exact placement inside TaxPrep Local.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional


def _norm(text: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFD", text or "") if unicodedata.category(ch) != "Mn")
    return s.lower().strip()


# Trigger patterns for definitional queries ("¿Qué es X?", "¿Qué pongo en X?", "What is X?")
_DEF_PREFIX_RE = re.compile(
    r"^[¿¡\s]*(?:"
    r"que es(?: un| una| el| la| los| las)?|"
    r"que son(?: los| las)?|"
    r"que significa(?:n)?(?: el| la| un| una)?|"
    r"que quiere decir(?: el| la)?|"
    r"que pongo en(?: el| la)?|"
    r"que va en(?: el| la)?|"
    r"a que se refiere(?: el| la)?|"
    r"definicion de(?:l| la| el)?|"
    r"diccionario(?:\s+de)?|"
    r"what is(?: a| an| the)?|"
    r"what are(?: the)?|"
    r"what does|"
    r"what do i put in(?: the)?|"
    r"what goes in(?: the)?|"
    r"define(?: the)?|"
    r"meaning of(?: the)?"
    r")\s+",
    re.IGNORECASE,
)

# Guard: if the query is asking for limits, rules, calculations, comparisons, or simulations,
# let the full RAG / live diagnostic / what-if engine answer instead of the short glossary card.
_DEEP_RULE_GUARD_RE = re.compile(
    r"\b("
    r"limite|limites|tope|topes|cuanto|cuantos|cuanta|puedo|califico|califica|califique|"
    r"deducir|deducible|tributa|tributan|impuesto pago|penalidad|multa|diferencia|vs|versus|"
    r"compara|comparar|mi |mis |en mi caso|reembolso|debo|si tengo|si gano|si dono|que pasa si|"
    r"limit|limits|cap|caps|how much|can i|qualify|deduct|deductible|taxable|penalty|difference|"
    r"compare|my |in my case|what if|two mortgages|dos hipotecas|casilla 12|box 12"
    r")\b",
    re.IGNORECASE,
)


GLOSSARY_ENTRIES: list[dict[str, Any]] = [
    # --- App-Specific Fields & Taxpayer Concepts ---
    {
        "id": "titular",
        "aliases": ["titular", "owner", "contribuyente vs conyuge", "titular del formulario", "titular w2", "titular w-2"],
        "term_es": "Titular (Contribuyente / Cónyuge)",
        "term_en": "Owner (Taxpayer / Spouse)",
        "def_es": "Indica **a nombre de quién está emitido** ese formulario (W-2, 1099-R o 1099-NEC). Elige **Contribuyente** si el documento tiene tu nombre y SSN, o **Cónyuge** si pertenece a tu esposo/a en una declaración Casado en Conjunto (MFJ).",
        "def_en": "Indicates **whose name and SSN** appear on that tax form (W-2, 1099-R, or 1099-NEC). Choose **Taxpayer** for your own forms, or **Spouse** for your spouse's forms on a Married Filing Jointly (MFJ) return.",
        "where_es": "Aparece en las tarjetas de W-2, 1099-NEC y 1099-R dentro de **Ingresos y Formularios** (importante para calcular correctamente el tope de Seguro Social y el impuesto SE por persona).",
        "where_en": "Appears on W-2, 1099-NEC, and 1099-R cards under **Income & Forms** (used to accurately track Social Security wage caps and SE tax per person).",
        "action": {"tab": "income", "label_es": "Ir a Ingresos y Formularios", "label_en": "Open Income & Forms"},
        "followups_es": ["¿Qué es el EIN del empleador?", "¿Qué es la W-2?", "¿Cuáles son los 5 estados civiles federales?"],
        "followups_en": ["What is an Employer EIN?", "What is Form W-2?", "Explain the 5 federal filing statuses"],
    },
    {
        "id": "ein",
        "aliases": ["ein", "ein del empleador", "employer ein", "employer identification number", "numero de identificacion del empleador", "tin del pagador", "payer tin", "tin del banco"],
        "term_es": "EIN del Empleador / TIN del Pagador",
        "term_en": "Employer EIN / Payer TIN",
        "def_es": "Es el **Número de Identificación del Empleador** (*Employer Identification Number*), un código federal de **9 dígitos con formato `XX-XXXXXXX`** que identifica a la empresa, banco o pagador ante el IRS (es como el 'Seguro Social' de una empresa).",
        "def_en": "The **Employer Identification Number** (or Payer TIN)—a **9-digit federal ID formatted as `XX-XXXXXXX`** that identifies an employer, bank, or payer to the IRS (like an SSN for a business).",
        "where_es": "Lo encuentras en la **Casilla b del Form W-2** o en la parte superior izquierda de los formularios **1099 / 1098**. En TaxPrep puedes verificar su formato con el **Validador** en Herramientas.",
        "where_en": "Found in **Form W-2 Box b** or the top-left of **Form 1099 / 1098**. You can verify its 9-digit format locally using the **Format Validator** under Tools.",
        "action": {"tab": "income", "label_es": "Ir a Ingresos y Formularios", "label_en": "Open Income & Forms"},
        "followups_es": ["¿Qué es la W-2?", "¿Qué es un titular?", "¿Qué es el SSN o ITIN?"],
        "followups_en": ["What is Form W-2?", "What is Owner (Taxpayer/Spouse)?", "What is an SSN or ITIN?"],
    },
    {
        "id": "ssn_itin",
        "aliases": ["ssn", "itin", "seguro social", "social security number", "numero de seguro social", "tin", "ssn o itin", "ssn/itin"],
        "term_es": "SSN / ITIN (Identificación Tributaria Personal)",
        "term_en": "SSN / ITIN (Personal Tax ID)",
        "def_es": "El **SSN** (*Social Security Number*, `XXX-XX-XXXX`) es el número de Seguro Social asignado a ciudadanos y personas autorizadas a trabajar. El **ITIN** (*Individual Taxpayer Identification Number*, empieza por `9`) lo emite el IRS a quienes deben declarar impuestos federales pero no califican para SSN.",
        "def_en": "An **SSN** (*Social Security Number*, `XXX-XX-XXXX`) is issued to U.S. citizens and work-authorized residents. An **ITIN** (*Individual Taxpayer Identification Number*, starting with `9`) is issued by the IRS to individuals who must file federal taxes but are ineligible for an SSN.",
        "where_es": "Se ingresa en **Datos Personales y Dependientes** (siempre oculto tipo contraseña con el botón Mostrar/Ocultar y cifrado con AES-256-GCM en tu PC).",
        "where_en": "Entered in **Personal & Dependents** (masked like a password with a Show/Hide toggle and AES-256-GCM encrypted locally).",
        "action": {"tab": "personal", "label_es": "Ir a Datos Personales", "label_en": "Open Personal Info"},
        "followups_es": ["¿Qué es el IP PIN del IRS?", "Reglas de ITIN, SSN y PTIN"],
        "followups_en": ["What is an IRS IP PIN?", "Explain ITIN, SSN & PTIN rules"],
    },
    {
        "id": "ip_pin",
        "aliases": ["ip pin", "ippin", "pin del irs", "identity protection pin", "ip pin del irs"],
        "term_es": "IP PIN del IRS (PIN de Protección de Identidad)",
        "term_en": "IRS IP PIN (Identity Protection PIN)",
        "def_es": "Es un código secreto de **6 dígitos** que el IRS asigna cada año (opcional o por robo de identidad previo) para evitar que otra persona radique una declaración falsa usando tu SSN.",
        "def_en": "A **6-digit annual code** issued by the IRS (voluntarily or after prior tax identity theft) that prevents anyone else from filing a fraudulent federal tax return using your SSN.",
        "where_es": "Es **opcional**: si el IRS te envió una carta CP01A o solicitaste uno en IRS.gov, escríbelo en **Datos Personales → IP PIN del IRS**; si no tienes uno, déjalo en blanco.",
        "where_en": "**Optional:** if the IRS sent you a CP01A notice or you enrolled on IRS.gov, enter it in **Personal Info → IRS IP PIN**; otherwise leave it blank.",
        "action": {"tab": "personal", "label_es": "Ir a Datos Personales", "label_en": "Open Personal Info"},
        "followups_es": ["¿Qué es el SSN o ITIN?", "¿Cómo uso la aplicación?"],
        "followups_en": ["What is an SSN or ITIN?", "How do I use this app?"],
    },
    {
        "id": "pmi_mip",
        "aliases": ["pmi", "mip", "seguro hipotecario", "seguro de hipoteca", "mortgage insurance", "mortgage insurance premiums", "pmi hipoteca", "seguro hipotecario privado"],
        "term_es": "PMI / MIP (Seguro Hipotecario — Form 1098 Casilla 5)",
        "term_en": "PMI / MIP (Mortgage Insurance Premiums — Form 1098 Box 5)",
        "def_es": "Es el **Seguro Hipotecario Privado (PMI)** o prima de seguro FHA (**MIP**) que el banco cobra cuando diste menos del 20 % de pronto al comprar tu vivienda. Aparece en la **Casilla 5 del Form 1098**.",
        "def_en": "**Private Mortgage Insurance (PMI)** or FHA **Mortgage Insurance Premium (MIP)** charged by lenders when your down payment is under 20%. It appears in **Form 1098 Box 5**.",
        "where_es": "En TaxPrep se ingresa en **Ingresos y Formularios → Formulario 1098 → Casilla 5 Seguro Hipoteca (PMI)**; la app aplica automáticamente el límite por AGI ($100,000 / $50,000 MFS) al pasar al Schedule A.",
        "where_en": "Enter it in **Income & Forms → Form 1098 → Box 5 Mortgage Insurance (PMI)**; TaxPrep automatically applies the AGI phaseout ($100,000 / $50,000 MFS) on Schedule A.",
        "action": {"tab": "income", "label_es": "Ir a Formulario 1098", "label_en": "Open Form 1098"},
        "followups_es": ["¿Qué es el Form 1098?", "¿Qué es Escrow o Impuesto Predial?", "Explica la deducción de intereses hipotecarios"],
        "followups_en": ["What is Form 1098?", "What is Escrow / Property Tax?", "Explain the mortgage interest deduction"],
    },
    {
        "id": "escrow_property_tax",
        "aliases": ["escrow", "predial", "impuesto predial", "impuestos prediales", "impuesto de propiedad", "impuestos de propiedad", "property tax", "real estate tax", "real estate taxes", "crim"],
        "term_es": "Escrow / Impuesto Predial (Propiedad Inmueble)",
        "term_en": "Escrow / Real Estate (Property) Taxes",
        "def_es": "**Escrow** es la cuenta donde tu banco hipotecario acumula parte de tu pago mensual para pagar por ti los **impuestos de propiedad (prediales)** y el seguro del hogar. Los impuestos de propiedad pagados en el año aparecen en la **Casilla 10 del Form 1098**.",
        "def_en": "**Escrow** is the reserve account your mortgage lender collects monthly to pay **real estate (property) taxes** and homeowners insurance on your behalf. Property taxes actually paid during the year appear in **Form 1098 Box 10**.",
        "where_es": "Ingresa la Casilla 10 en **Ingresos y Formularios → Form 1098** (o impuestos pagados directo al municipio sin banco en **Deducciones → Schedule A Línea 5b**). Se suma dentro del tope SALT.",
        "where_en": "Enter Box 10 in **Income & Forms → Form 1098** (or property taxes paid directly outside escrow in **Deductions → Schedule A Line 5b**). Counts toward the SALT cap.",
        "action": {"tab": "income", "label_es": "Ir a Formulario 1098", "label_en": "Open Form 1098"},
        "followups_es": ["¿Qué es SALT?", "¿Qué es el PMI?", "¿Cuál es el límite SALT en 2026?"],
        "followups_en": ["What is SALT?", "What is PMI?", "What is the SALT deduction cap for 2026?"],
    },
    {
        "id": "mortgage_points_principal",
        "aliases": ["puntos hipotecarios", "puntos pagados", "points paid", "mortgage points", "principal pendiente", "saldo principal", "outstanding principal"],
        "term_es": "Puntos Hipotecarios (Casilla 6) y Principal Pendiente (Casilla 2)",
        "term_en": "Mortgage Points (Box 6) & Outstanding Principal (Box 2)",
        "def_es": "Los **Puntos** (*Casilla 6 del Form 1098*) son intereses pagados por adelantado al cierre del préstamo para bajar tu tasa de interés. El **Principal Pendiente** (*Casilla 2*) es el balance restante de tu hipoteca al inicio del año, que el IRS usa para verificar el límite de deuda ($750,000 / $1,000,000).",
        "def_en": "**Points** (*Form 1098 Box 6*) are prepaid interest paid at closing to lower your mortgage rate. **Outstanding Principal** (*Box 2*) is your remaining loan balance at the start of the year, used by the IRS to check the debt limit ($750,000 / $1,000,000).",
        "where_es": "Ambos se copian directamente de tu Form 1098 en **Ingresos y Formularios → Formulario 1098**.",
        "where_en": "Copy both straight from your Form 1098 into **Income & Forms → Form 1098**.",
        "action": {"tab": "income", "label_es": "Ir a Formulario 1098", "label_en": "Open Form 1098"},
        "followups_es": ["¿Qué es el Form 1098?", "Explica la deducción de intereses hipotecarios"],
        "followups_en": ["What is Form 1098?", "Explain the mortgage interest deduction"],
    },
    {
        "id": "agi_magi",
        "aliases": ["agi", "magi", "ingreso bruto ajustado", "adjusted gross income", "modified adjusted gross income", "ingreso bruto ajustado modificado"],
        "term_es": "AGI y MAGI (Ingreso Bruto Ajustado)",
        "term_en": "AGI & MAGI (Adjusted / Modified Adjusted Gross Income)",
        "def_es": "El **AGI** (*Form 1040 Línea 11a/11b*) es tu **Ingreso Total menos los Ajustes del Schedule 1** (como IRA tradicional, HSA, intereses estudiantiles o 50 % del impuesto SE). El **MAGI** parte del AGI y vuelve a sumar ciertas exclusiones extranjeras para evaluar límites de créditos y deducciones (Schedule 1-A, CTC, SALT, Form 8962).",
        "def_en": "**AGI** (*Form 1040 Line 11a/11b*) is your **Total Income minus Schedule 1 Adjustments** (such as Traditional IRA, HSA, student loan interest, or 50% of SE tax). **MAGI** starts with AGI and adds back specific exclusions to test phaseout thresholds (Schedule 1-A, CTC, SALT, Form 8962).",
        "where_es": "TaxPrep lo calcula **automáticamente en tiempo real** en la barra superior (`AGI Ajustado L.11a`) y en **Resumen Línea por Línea 1040**.",
        "where_en": "TaxPrep computes it **live automatically** in the top KPI bar (`Adjusted Gross L.11a`) and in **Form 1040 Line Summary**.",
        "action": {"tab": "inspector", "label_es": "Ver Resumen 1040", "label_en": "Open 1040 Summary"},
        "followups_es": ["¿Qué es el Ingreso Tributable?", "Explica mi reembolso o saldo en este perfil"],
        "followups_en": ["What is Taxable Income?", "Explain my refund or balance due in this profile"],
    },
    {
        "id": "taxable_income_rates",
        "aliases": ["ingreso tributable", "taxable income", "tasa efectiva", "tramo marginal", "effective tax rate", "marginal bracket", "tax bracket", "linea 15"],
        "term_es": "Ingreso Tributable, Tramo Marginal y Tasa Efectiva",
        "term_en": "Taxable Income, Marginal Bracket & Effective Rate",
        "def_es": "El **Ingreso Tributable** (*Línea 15*) es tu AGI menos tus deducciones (Estándar o Schedule A + Schedule 1-A + Caridad 12f + QBI). El **Tramo Marginal** es el % que paga solo tu *último dólar* ganado; la **Tasa Efectiva** es el % promedio real de impuesto sobre tu ingreso total.",
        "def_en": "**Taxable Income** (*Line 15*) is your AGI minus total deductions (Standard or Schedule A + Schedule 1-A + Line 12f Charity + QBI). Your **Marginal Bracket** is the % on your *next/last dollar*; your **Effective Rate** is your true average tax % across all income.",
        "where_es": "Puedes ver los tres valores al instante en **Resumen Línea por Línea 1040**.",
        "where_en": "All three are shown live in **Form 1040 Line Summary**.",
        "action": {"tab": "inspector", "label_es": "Ver Resumen 1040", "label_en": "Open 1040 Summary"},
        "followups_es": ["¿Cómo funcionan los tramos de impuesto?", "¿Qué pasa si gano $5,000 más?"],
        "followups_en": ["How do federal tax brackets work?", "What if I earn $5,000 more?"],
    },
    {
        "id": "withholding_vs_estimated",
        "aliases": ["retencion federal", "retencion", "withholding", "federal income tax withheld", "casilla 2", "box 2", "pagos estimados", "estimated tax"],
        "term_es": "Retención Federal (Casilla 2) vs. Pagos Estimados",
        "term_en": "Federal Withholding (Box 2) vs. Estimated Payments",
        "def_es": "La **Retención Federal** (*W-2 Casilla 2 / 1099 Casilla 4*) es el impuesto que tu empleador o pagador ya descontó de tus cheques y envió al IRS por ti. Los **Pagos Estimados** (*1040-ES*) son abonos trimestrales que tú envías directo al IRS si trabajas por cuenta propia o tienes ingresos sin retención.",
        "def_en": "**Federal Withholding** (*W-2 Box 2 / 1099 Box 4*) is tax your employer or payer already took out of your pay and sent to the IRS. **Estimated Tax Payments** (*1040-ES*) are quarterly payments you send directly to the IRS for self-employment or non-withheld income.",
        "where_es": "Las retenciones se ingresan en cada **W-2 / 1099**; los pagos estimados ya hechos van en **Deducciones, Créditos y Pagos → Línea 26**.",
        "where_en": "Enter withholding on each **W-2 / 1099**; enter quarterly payments already made under **Deductions, Credits & Pay → Line 26**.",
        "action": {"tab": "income", "label_es": "Ir a Ingresos y Formularios", "label_en": "Open Income & Forms"},
        "followups_es": ["¿Qué es Safe Harbor?", "¿Cómo funcionan el Form W-4 y 1040-ES?"],
        "followups_en": ["What is Safe Harbor?", "How do Form W-4 and 1040-ES work?"],
    },
    {
        "id": "salt_def",
        "aliases": ["salt", "deduccion salt", "salt deduction", "state and local taxes", "impuestos estatales y locales"],
        "term_es": "SALT (Impuestos Estatales y Locales — Schedule A)",
        "term_en": "SALT (State & Local Taxes — Schedule A)",
        "def_es": "**SALT** (*State and Local Taxes*) agrupa en el Schedule A Línea 5 los impuestos estatales/locales sobre ingresos (o ventas) más los impuestos de propiedad inmueble y personal que pagaste durante el año, sujeto a un tope federal anual.",
        "def_en": "**SALT** (*State and Local Taxes*) groups state/local income (or sales) taxes plus real estate and personal property taxes on Schedule A Line 5, subject to the annual federal cap.",
        "where_es": "Se ingresa en **Deducciones → Desglose Schedule A (Líneas 5a–5c)** y se suma automáticamente con la Casilla 10 de tus Form 1098.",
        "where_en": "Entered in **Deductions → Schedule A Breakdown (Lines 5a–5c)** and automatically combined with Form 1098 Box 10.",
        "action": {"tab": "deductions", "label_es": "Ir a Schedule A / SALT", "label_en": "Open Schedule A / SALT"},
        "followups_es": ["¿Cuál es el límite SALT en 2026?", "Compara mi Deducción Estándar vs. Schedule A"],
        "followups_en": ["What is the SALT deduction cap for 2026?", "Compare my Standard vs. Schedule A deduction"],
    },
    {
        "id": "refundable_vs_nonrefundable",
        "aliases": ["credito reembolsable", "credito no reembolsable", "reembolsable vs no reembolsable", "refundable credit", "nonrefundable credit", "refundable vs nonrefundable"],
        "term_es": "Crédito Reembolsable vs. No Reembolsable",
        "term_en": "Refundable vs. Nonrefundable Tax Credit",
        "def_es": "Un **crédito no reembolsable** (como el CTC Línea 19 o ODC) solo puede bajar tu impuesto hasta **$0** — lo que sobra se pierde. Un **crédito reembolsable** (como el **EIC**, **ACTC Línea 28** o parte del AOTC) te puede dar **dinero en reembolso incluso si tu impuesto ya era $0**.",
        "def_en": "A **nonrefundable credit** (like Line 19 CTC or ODC) can reduce your tax down to **$0**, with any leftover unused. A **refundable credit** (like **EIC**, **Line 28 ACTC**, or part of AOTC) can pay you a **refund even when your tax is already $0**.",
        "where_es": "TaxPrep los separa automáticamente en el Form 1040 (Líneas 19–20 no reembolsables; Líneas 27a–31 reembolsables).",
        "where_en": "TaxPrep automatically splits them on Form 1040 (Lines 19–20 nonrefundable; Lines 27a–31 refundable).",
        "action": {"tab": "deductions", "label_es": "Ir a Deducciones y Créditos", "label_en": "Open Deductions & Credits"},
        "followups_es": ["Explica el Crédito por Hijos (Schedule 8812)", "¿Cuáles son los límites de EIC en 2026?"],
        "followups_en": ["Explain Child Tax Credit (Schedule 8812)", "What are the 2026 EIC limits?"],
    },
    {
        "id": "cost_basis_wash_sale",
        "aliases": ["cost basis", "costo base", "base de costo", "wash sale", "venta ficticia", "venta de lavado", "ganancia de capital", "capital gain", "corto plazo vs largo plazo"],
        "term_es": "Costo Base (Cost Basis) y Wash Sale (Form 1099-B)",
        "term_en": "Cost Basis & Wash Sale (Form 1099-B)",
        "def_es": "El **Costo Base** es lo que originalmente pagaste por una acción o criptomoneda (incluyendo comisiones); tu ganancia o pérdida es `Venta − Costo Base`. Un **Wash Sale** ocurre si vendes con pérdida y recompras el mismo valor dentro de **30 días antes o después** — el IRS pospone esa pérdida.",
        "def_en": "**Cost Basis** is what you originally paid for a stock or crypto asset (including fees); gain or loss equals `Proceeds − Cost Basis`. A **Wash Sale** happens when you sell at a loss and buy a substantially identical security within **30 days before or after**—the IRS defers that loss.",
        "where_es": "Se ingresa en **Ingresos y Formularios → Ventas de Acciones/Cripto (1099-B / Schedule D)**.",
        "where_en": "Entered under **Income & Forms → Stock/Crypto Sales (1099-B / Schedule D)**.",
        "action": {"tab": "income", "label_es": "Ir a Ingresos (1099-B)", "label_en": "Open Income (1099-B)"},
        "followups_es": ["¿Cómo tributan las ganancias de capital (1099-B)?", "¿Qué es el Form 1099-B?"],
        "followups_en": ["How are capital gains (1099-B) taxed?", "What is Form 1099-B?"],
    },
    {
        "id": "vin",
        "aliases": ["vin", "numero vin", "vehicle identification number", "numero de serie del vehiculo", "vin del auto"],
        "term_es": "VIN (Número de Identificación Vehicular — 17 caracteres)",
        "term_en": "VIN (17-Character Vehicle Identification Number)",
        "def_es": "Es el código único de **17 letras y números** que identifica tu vehículo (en el registro, título, seguro o esquina inferior del parabrisas). El IRS exige el **VIN** en el **Schedule 1-A Parte IV** para reclamar la deducción de intereses de préstamo de auto ensamblado en EE. UU.",
        "def_en": "The unique **17-character alphanumeric code** identifying your vehicle (found on your registration, title, insurance card, or windshield corner). The IRS requires the **VIN** on **Schedule 1-A Part IV** to claim the U.S.-assembled car loan interest deduction.",
        "where_es": "Se ingresa en **Ingresos y Formularios → Préstamos Vehículo (Form 1098-VLI)**.",
        "where_en": "Entered in **Income & Forms → Vehicle Loans (Form 1098-VLI)**.",
        "action": {"tab": "income", "label_es": "Ir a Form 1098-VLI", "label_en": "Open Form 1098-VLI"},
        "followups_es": ["¿Cómo funciona la deducción de interés de auto (1098-VLI)?", "¿Qué es el Form 1098-VLI?"],
        "followups_en": ["How does the car loan interest deduction (1098-VLI) work?", "What is Form 1098-VLI?"],
    },
    {
        "id": "fpl_aptc_ptc",
        "aliases": ["fpl", "aptc", "ptc", "nivel federal de pobreza", "federal poverty line", "advance premium tax credit", "premium tax credit", "slcsp"],
        "term_es": "FPL, PTC, APTC y SLCSP (Form 1095-A / Form 8962)",
        "term_en": "FPL, PTC, APTC & SLCSP (Form 1095-A / Form 8962)",
        "def_es": "**FPL** es el Nivel Federal de Pobreza que mide el ingreso de tu hogar. **PTC** es el Crédito Tributario por Prima de Salud al que realmente calificas; **APTC** (*Columna C del 1095-A*) es el subsidio adelantado que el gobierno pagó por ti; **SLCSP** (*Columna B*) es el plan plata de referencia.",
        "def_en": "**FPL** is the Federal Poverty Line benchmark for your household size. **PTC** is the Premium Tax Credit you actually qualify for; **APTC** (*1095-A Column C*) is the advance subsidy already paid to your insurer; **SLCSP** (*Column B*) is the benchmark Silver plan premium.",
        "where_es": "Ingresa las columnas A, B y C de tu Form 1095-A en **Ingresos y Formularios** y TaxPrep calcula el **Form 8962** automáticamente.",
        "where_en": "Enter Form 1095-A Columns A, B, and C in **Income & Forms** and TaxPrep calculates **Form 8962** automatically.",
        "action": {"tab": "income", "label_es": "Ir a Form 1095-A", "label_en": "Open Form 1095-A"},
        "followups_es": ["¿Qué es la 1095-A?", "Revisa mi Form 8962 / 1095-A en este perfil"],
        "followups_en": ["What is Form 1095-A?", "Check my Form 8962 / 1095-A status in this profile"],
    },
    {
        "id": "safe_harbor",
        "aliases": ["safe harbor", "puerto seguro", "regla safe harbor"],
        "term_es": "Safe Harbor (Regla de Puerto Seguro — Form 1040-ES)",
        "term_en": "Safe Harbor Rule (Form 1040-ES)",
        "def_es": "Es la regla del IRS que te protege de multas por pago insuficiente si durante el año pagaste (entre retenciones y estimados) al menos el **90 %** del impuesto del año actual **O el 100 %** del impuesto del año anterior (**110 %** si tu AGI anterior superó $150,000).",
        "def_en": "The IRS protection rule that avoids underpayment penalties if your withholding + estimated payments cover at least **90%** of current-year tax **OR 100%** of prior-year tax (**110%** if prior-year AGI exceeded $150,000).",
        "where_es": "TaxPrep lo calcula automáticamente en **Planificador W-4, 1040-ES y Prórrogas**.",
        "where_en": "TaxPrep calculates this automatically under **W-4, 1040-ES & Extensions**.",
        "action": {"tab": "w4_es", "label_es": "Ir a Planificador 1040-ES", "label_en": "Open 1040-ES Planner"},
        "followups_es": ["¿Cómo funcionan el Form W-4 y 1040-ES?", "¿Qué es el Form 1040-ES?"],
        "followups_en": ["How do Form W-4 and 1040-ES work?", "What is Form 1040-ES?"],
    },
    {
        "id": "routing_aba",
        "aliases": ["ruta bancaria", "numero de ruta", "routing", "routing number", "aba", "deposito directo", "direct deposit"],
        "term_es": "Número de Ruta Bancaria (ABA — 9 dígitos)",
        "term_en": "Bank Routing Number (ABA — 9 digits)",
        "def_es": "Es el código de **9 dígitos** que identifica a tu banco en EE. UU. (aparece abajo a la izquierda en tus cheques o en la app del banco). Junto con tu **Número de Cuenta** y tipo (*Cheques/Ahorros*), permite recibir tu reembolso por **Depósito Directo** (Líneas 35b–35d).",
        "def_en": "The **9-digit code** identifying your U.S. bank (bottom-left of checks or in your banking app). Combined with your **Account Number** and account type (*Checking/Savings*), it enables **Direct Deposit** of your refund (Lines 35b–35d).",
        "where_es": "Se ingresa en **Deducciones, Créditos y Pagos → Depósito Directo**. Puedes verificar el dígito de control con el **Validador** en Herramientas.",
        "where_en": "Entered in **Deductions, Credits & Pay → Direct Deposit**. You can verify its checksum in the **Format Validator** under Tools.",
        "action": {"tab": "deductions", "label_es": "Ir a Depósito Directo", "label_en": "Open Direct Deposit"},
        "followups_es": ["¿Cómo funciona el Depósito Directo?", "¿Qué debo revisar antes de exportar?"],
        "followups_en": ["Explain Direct Deposit requirements", "What should I double-check before exporting?"],
    },
    {
        "id": "rounding_irs",
        "aliases": ["redondeo irs", "redondeo", "irs rounding", "whole dollars", "dolares enteros"],
        "term_es": "Redondeo IRS (Dólares Enteros vs. Centavos Exactos)",
        "term_en": "IRS Rounding Mode (Whole Dollars vs. Exact Cents)",
        "def_es": "El IRS permite redondear todos los montos del Form 1040 a **dólares enteros**: montos menores de 50¢ bajan al dólar anterior y de 50¢ a 99¢ suben al siguiente dólar (estándar recomendado).",
        "def_en": "The IRS lets you round all Form 1040 amounts to **whole dollars**: drop cents under 50¢ and round 50¢–99¢ up to the next dollar (recommended standard).",
        "where_es": "Se configura en **Datos Personales → Configuración y Estado Civil → Redondeo IRS**.",
        "where_en": "Configured under **Personal Info → Return & Filing Status → IRS Rounding Mode**.",
        "action": {"tab": "personal", "label_es": "Ir a Datos Personales", "label_en": "Open Personal Info"},
        "followups_es": ["¿Cómo uso la aplicación?", "Explica mi reembolso o saldo en este perfil"],
        "followups_en": ["How do I use this app?", "Explain my refund or balance due in this profile"],
    },
    {
        "id": "qbi_def",
        "aliases": ["qbi", "199a", "qualified business income", "ingreso negocio calificado", "form 8995", "8995"],
        "term_es": "QBI — Deducción por Ingreso de Negocio Calificado (Form 8995)",
        "term_en": "QBI — Qualified Business Income Deduction (Form 8995)",
        "def_es": "Permite a trabajadores independientes y dueños de negocios de paso (como Schedule C / 1099-NEC) deducir hasta un **20 % de su ganancia neta calificada** en la Línea 13b del Form 1040, sujeto a límites de ingreso tributable.",
        "def_en": "Lets self-employed individuals and pass-through business owners (such as Schedule C / 1099-NEC) deduct up to **20% of qualified net business income** on Form 1040 Line 13b, subject to taxable income thresholds.",
        "where_es": "TaxPrep la estima automáticamente a partir de tu **Schedule C** (o puedes ajustar un monto extra en **Deducciones → Ingreso Negocio Calificado QBI**).",
        "where_en": "TaxPrep estimates it automatically from your **Schedule C** (or enter an override/extra amount in **Deductions → Qualified Business Income**).",
        "action": {"tab": "deductions", "label_es": "Ir a Deducciones / QBI", "label_en": "Open Deductions / QBI"},
        "followups_es": ["Explica la deducción QBI (Sección 199A)", "¿Cómo funcionan el Schedule C y el impuesto SE?"],
        "followups_en": ["Explain QBI Section 199A deduction", "How do Schedule C and Self-Employment tax work?"],
    },
    {
        "id": "statutory_and_retirement_box13",
        "aliases": ["estatutario", "empleado estatutario", "statutory employee", "plan retiro", "plan de retiro laboral", "casilla 13", "box 13"],
        "term_es": "W-2 Casilla 13: Plan de Retiro y Empleado Estatutario",
        "term_en": "W-2 Box 13: Retirement Plan & Statutory Employee",
        "def_es": "**Plan de Retiro** (*Retirement plan*) marcada en tu W-2 significa que participaste en un 401(k)/403(b)/pensión laboral ese año (esto activa límites de MAGI para deducir una IRA Tradicional). **Empleado Estatutario** (*Statutory employee*) aplica a ciertos vendedores/agentes cuya W-2 permite reportar gastos en Schedule C.",
        "def_en": "**Retirement plan** checked on your W-2 means you participated in a workplace 401(k)/403(b)/pension that year (triggering MAGI limits on Traditional IRA deductions). **Statutory employee** applies to specific agents/drivers allowed to deduct business expenses on Schedule C.",
        "where_es": "Marca exactamente las mismas casillas que vengan marcadas en tu W-2 dentro de **Ingresos y Formularios → Formulario W-2**.",
        "where_en": "Check the exact same boxes marked on your W-2 inside **Income & Forms → Form W-2**.",
        "action": {"tab": "income", "label_es": "Ir a Formulario W-2", "label_en": "Open Form W-2"},
        "followups_es": ["¿Qué es la W-2?", "Explica las casillas del W-2 (1, 2, 12 y 17)"],
        "followups_en": ["What is Form W-2?", "Explain Form W-2 boxes (1, 2, 12 & 17)"],
    },
    {
        "id": "third_party_designee",
        "aliases": [
            "tercero autorizado",
            "autorizar a tercero",
            "autorizar a tercero ante el irs",
            "autorizar tercero",
            "autorizar a un tercero",
            "nombre del autorizado",
            "pin de 5 digitos",
            "5-digit pin",
            "authorize third party",
            "authorize third party designee",
            "third party designee",
            "third-party designee",
            "persona designada",
        ],
        "term_es": "Autorizar a Tercero ante el IRS (Third-Party Designee)",
        "term_en": "Authorize Third-Party Designee (IRS Form 1040)",
        "def_es": "Sección **100 % opcional** en la Página 2 del Form 1040 donde puedes autorizar a una persona de tu confianza (familiar, amigo o preparador) a hablar con el IRS **únicamente** sobre el procesamiento de esta declaración (por ejemplo, aclarar datos faltantes o consultar el estado del reembolso). Tú eliges su nombre, teléfono y un PIN de 5 dígitos inventado por ti. **NO** le permite recibir tu cheque de reembolso, obligarte a pagar ni representarte en auditorías, y vence automáticamente al año siguiente.",
        "def_en": "A **100% optional** section on Form 1040 Page 2 where you may let a trusted person (family member, friend, or preparer) speak with the IRS **only** about processing this return (such as clarifying missing info or checking refund status). You enter their name, phone number, and any 5-digit PIN you choose. They **cannot** receive your refund, bind you to anything, or represent you in an audit, and the authorization automatically expires after 1 year.",
        "where_es": "Opcional en **Deducciones, Créditos y Pagos → Depósito Directo → Autorizar a Tercero ante el IRS** (déjalo desmarcado si no quieres autorizar a nadie).",
        "where_en": "Optional under **Deductions, Credits & Pay → Direct Deposit → Authorize Third Party Designee** (leave unchecked if you don't want to authorize anyone).",
        "action": {"tab": "deductions", "label_es": "Ir a Tercero Autorizado", "label_en": "Open Third-Party Designee"},
        "followups_es": ["¿Qué debo revisar antes de exportar?", "¿Debo firmar en la app o en papel?", "¿Cómo funciona el Depósito Directo?"],
        "followups_en": ["What should I double-check before exporting?", "Should I sign in the app or in ink?", "How does Direct Deposit work?"],
    },
    {
        "id": "digital_signature",
        "aliases": ["firma digital", "firma en la app", "firma en la aplicacion", "digital signature", "wet ink", "firma en tinta"],
        "term_es": "Firma Digital en TaxPrep vs. Firma en Tinta (IRS)",
        "term_en": "In-App Digital Signature vs. Original Ink Signature (IRS)",
        "def_es": "La firma dibujada/escrita en TaxPrep sirve para **copias de archivo digital, Form W-4 para tu empleador y la Exención de Responsabilidad**. Si vas a **enviar el Form 1040 impreso por correo al IRS**, déjala en blanco (o pulsa Limpiar) y **firma a mano con bolígrafo en tinta original** (y ambos cónyuges en MFJ).",
        "def_en": "The drawn/typed signature in TaxPrep is ideal for **digital archive copies, employer Form W-4 PDFs, and the Liability Waiver**. If you **mail a paper Form 1040 to the IRS**, leave it blank (or click Clear) and **sign by hand in original ink** (both spouses on MFJ).",
        "where_es": "Se encuentra en **Deducciones, Créditos y Pagos → Firmas Digitales**. Si radicas por internet (IRS Free File), se firma con tu AGI del año anterior o IP PIN.",
        "where_en": "Located under **Deductions, Credits & Pay → Signatures**. When e-filing via IRS Free File, you sign with your Prior-Year AGI or IP PIN instead.",
        "action": {"tab": "deductions", "label_es": "Ir a Firmas", "label_en": "Open Signatures"},
        "followups_es": ["Si firmo en la aplicación, ¿el IRS lo acepta?", "¿Qué es el IP PIN del IRS?"],
        "followups_en": ["Does the IRS accept a digital signature on paper Form 1040?", "What is an IRS IP PIN?"],
    },

    # --- Official IRS Forms Glossary ("¿Qué es la W-2?", "¿Qué es la 1095-A?", etc.) ---
    {
        "id": "form_1040",
        "aliases": ["1040", "form 1040", "forma 1040", "formulario 1040"],
        "term_es": "Form 1040 (Declaración Federal de Impuestos Individuales)",
        "term_en": "Form 1040 (U.S. Individual Income Tax Return)",
        "def_es": "Es el **formulario principal del IRS** donde los contribuyentes reportan sus ingresos anuales, ajustes, deducciones, créditos, impuestos retenidos y calculan si reciben **reembolso** o tienen **saldo a pagar**.",
        "def_en": "The **main IRS federal tax return** where individuals report annual income, adjustments, deductions, credits, and tax withheld to compute their **refund** or **amount owed**.",
        "where_es": "TaxPrep Local llena automáticamente el **Form 1040 y todos sus Schedules** y te permite revisarlos en **Resumen Línea por Línea** y exportarlos en **PDFs Oficiales del IRS**.",
        "where_en": "TaxPrep Local fills **Form 1040 and all applicable Schedules** automatically—review every line in **Form 1040 Line Summary** and export under **Official IRS PDFs**.",
        "action": {"tab": "inspector", "label_es": "Ver Resumen 1040", "label_en": "Open 1040 Summary"},
        "followups_es": ["¿Cómo uso la aplicación?", "Explica mi reembolso o saldo en este perfil"],
        "followups_en": ["How do I use this app?", "Explain my refund or balance due in this profile"],
    },
    {
        "id": "form_w2",
        "aliases": ["w2", "w-2", "form w-2", "forma w-2", "formulario w-2", "forma w2", "la w2", "la w-2"],
        "term_es": "Form W-2 (Comprobante de Salarios e Impuestos Retenidos)",
        "term_en": "Form W-2 (Wage and Tax Statement)",
        "def_es": "Es el documento anual que te entrega tu **empleador** (usualmente antes del 31 de enero) mostrando cuánto ganaste en salario (*Casilla 1*), cuánto impuesto federal te retuvieron (*Casilla 2*), Seguro Social/Medicare y códigos especiales como propinas `TP` y horas extra `TT` (*Casilla 12*).",
        "def_en": "The annual statement your **employer** gives you (usually by Jan 31) showing total wages (*Box 1*), federal tax withheld (*Box 2*), Social Security/Medicare wages, and Box 12 codes such as `TP` (tips) and `TT` (overtime).",
        "where_es": "Adjunta el PDF en **Documentos** (se autodetecta) o ingrésalo en **Ingresos y Formularios → Formulario(s) W-2**.",
        "where_en": "Attach the PDF in **Documents** (auto-detected) or enter it in **Income & Forms → Form(s) W-2**.",
        "action": {"tab": "income", "label_es": "Ir a Formulario W-2", "label_en": "Open Form W-2"},
        "followups_es": ["Explica las casillas del W-2 (1, 2, 12 y 17)", "¿Qué es el EIN del empleador?", "¿Qué es un titular?"],
        "followups_en": ["Explain Form W-2 boxes (1, 2, 12 & 17)", "What is an Employer EIN?", "What is Owner (Taxpayer/Spouse)?"],
    },
    {
        "id": "form_w2g",
        "aliases": ["w2g", "w-2g", "form w-2g", "forma w-2g"],
        "term_es": "Form W-2G (Premios de Juego, Lotería y Apuestas)",
        "term_en": "Form W-2G (Certain Gambling Winnings)",
        "def_es": "Lo emiten casinos, loterías o casas de apuestas cuando ganas premios que superan los umbrales de reporte del IRS; muestra el monto ganado y el impuesto federal retenido.",
        "def_en": "Issued by casinos, lotteries, or sportsbooks when gambling winnings exceed IRS reporting thresholds, showing gross winnings and federal tax withheld.",
        "where_es": "Adjúntalo en **Documentos** y reporta los premios en **Schedule 1 Parte I (Línea 8b)** y la retención en **Deducciones → Otros Impuestos (Línea 25c)**.",
        "where_en": "Attach in **Documents**, report winnings under **Schedule 1 Part I (Line 8b)**, and enter withholding in **Deductions → Other Withholding (Line 25c)**.",
        "action": {"tab": "sch1_1a", "label_es": "Ir a Schedule 1", "label_en": "Open Schedule 1"},
        "followups_es": ["Reglas de premios de juego (W-2G) y desempleo"],
        "followups_en": ["Explain gambling (W-2G) & unemployment rules"],
    },
    {
        "id": "form_w4",
        "aliases": ["w4", "w-4", "form w-4", "forma w-4", "formulario w-4"],
        "term_es": "Form W-4 (Certificado de Retención del Empleado)",
        "term_en": "Form W-4 (Employee's Withholding Certificate)",
        "def_es": "Es el formulario que le entregas a tu **empleador** (no al IRS) para indicarle cuánto impuesto federal debe retener de cada cheque de pago según tu estado civil, dependientes y otros empleos.",
        "def_en": "The form you give your **employer** (not the IRS) telling them how much federal income tax to withhold from each paycheck based on your filing status, dependents, and multiple jobs.",
        "where_es": "Puedes calcularlo y exportar el **PDF oficial W-4** en **Planificador W-4, 1040-ES y Prórrogas**.",
        "where_en": "Calculate and export a filled **official Form W-4 PDF** under **W-4, 1040-ES & Extensions**.",
        "action": {"tab": "w4_es", "label_es": "Ir a Calculadora W-4", "label_en": "Open W-4 Calculator"},
        "followups_es": ["¿Cómo funcionan el Form W-4 y 1040-ES?"],
        "followups_en": ["How do Form W-4 and 1040-ES work?"],
    },
    {
        "id": "form_1095a",
        "aliases": ["1095-a", "1095a", "form 1095-a", "forma 1095-a", "formulario 1095-a", "la 1095-a", "la 1095a"],
        "term_es": "Form 1095-A (Declaración del Mercado de Seguros Médicos / Obamacare)",
        "term_en": "Form 1095-A (Health Insurance Marketplace Statement)",
        "def_es": "Lo envía **HealthCare.gov** (o el mercado estatal ACA) si tú o alguien de tu hogar tuvo seguro médico del Mercado. Muestra mes a mes la prima (*Col. A*), el plan de referencia SLCSP (*Col. B*) y el subsidio adelantado APTC (*Col. C*), **obligatorio** para llenar el **Form 8962**.",
        "def_en": "Sent by **HealthCare.gov** (or your state ACA Marketplace) if anyone on your return had Marketplace coverage. Lists monthly premiums (*Col. A*), benchmark SLCSP (*Col. B*), and advance subsidy APTC (*Col. C*)—**required** to file **Form 8962**.",
        "where_es": "Adjunta el PDF en **Documentos** o ingresa los montos mensuales en **Ingresos y Formularios → Form 1095-A**.",
        "where_en": "Attach the PDF in **Documents** or enter monthly rows under **Income & Forms → Form 1095-A**.",
        "action": {"tab": "income", "label_es": "Ir a Form 1095-A", "label_en": "Open Form 1095-A"},
        "followups_es": ["¿Qué es FPL, PTC y APTC?", "¿Cuál es la diferencia entre 1095-A y 1095-C?", "Revisa mi Form 8962 / 1095-A en este perfil"],
        "followups_en": ["What are FPL, PTC, and APTC?", "What is the difference between 1095-A and 1095-C?", "Check my Form 8962 / 1095-A status in this profile"],
    },
    {
        "id": "form_1095bc",
        "aliases": ["1095-b", "1095b", "1095-c", "1095c", "form 1095-b", "form 1095-c", "forma 1095-c", "forma 1095-b"],
        "term_es": "Form 1095-B y 1095-C (Cobertura Médica de Empleador / Aseguradora)",
        "term_en": "Form 1095-B & 1095-C (Employer / Insurer Health Coverage)",
        "def_es": "Son comprobantes **informativos** que confirman cobertura médica a través de tu empleador (*1095-C*) o aseguradora/Medicaid (*1095-B*). **NO** requieren llenar el Form 8962 (ese solo aplica al **1095-A** del Mercado ACA).",
        "def_en": "**Informational** statements confirming health coverage through your employer (*1095-C*) or insurer/Medicaid (*1095-B*). They do **NOT** require Form 8962 (only **Form 1095-A** from the ACA Marketplace does).",
        "where_es": "Puedes guardarlos cifrados en **Documentos (Bóveda)** como respaldo personal, sin necesidad de ingresarlos en el Form 8962.",
        "where_en": "You can store them encrypted in **Documents (Vault)** for your records; no Form 8962 entry is needed.",
        "action": {"tab": "vault", "label_es": "Ir a Bóveda", "label_en": "Open Vault"},
        "followups_es": ["¿Qué es la 1095-A?"],
        "followups_en": ["What is Form 1095-A?"],
    },
    {
        "id": "form_1098",
        "aliases": ["1098", "form 1098", "forma 1098", "formulario 1098", "la 1098"],
        "term_es": "Form 1098 (Declaración de Intereses Hipotecarios)",
        "term_en": "Form 1098 (Mortgage Interest Statement)",
        "def_es": "Lo envía tu banco hipotecario si pagaste $600 o más en intereses de hipoteca durante el año. Reporta el interés pagado (*Casilla 1*), saldo principal (*Casilla 2*), seguro PMI (*Casilla 5*), puntos (*Casilla 6*) e impuestos prediales (*Casilla 10*).",
        "def_en": "Sent by your mortgage lender when you paid $600+ in mortgage interest. Reports interest paid (*Box 1*), outstanding principal (*Box 2*), PMI (*Box 5*), points (*Box 6*), and property taxes (*Box 10*).",
        "where_es": "Adjúntalo en **Documentos** o ingrésalo en **Ingresos y Formularios → Formulario 1098**; alimenta automáticamente el Schedule A.",
        "where_en": "Attach in **Documents** or enter under **Income & Forms → Form 1098**; automatically feeds Schedule A.",
        "action": {"tab": "income", "label_es": "Ir a Formulario 1098", "label_en": "Open Form 1098"},
        "followups_es": ["¿Qué es el PMI?", "¿Qué es Escrow?", "Explica la deducción de intereses hipotecarios"],
        "followups_en": ["What is PMI?", "What is Escrow?", "Explain the mortgage interest deduction"],
    },
    {
        "id": "form_1098_vli",
        "aliases": ["1098-vli", "1098vli", "form 1098-vli", "forma 1098-vli", "vli"],
        "term_es": "Form 1098-VLI (Intereses de Préstamo de Vehículo Calificado)",
        "term_en": "Form 1098-VLI (Vehicle Loan Interest Statement)",
        "def_es": "Formulario que reporta los intereses pagados por un préstamo de **vehículo nuevo de uso personal con ensamblaje final en EE. UU.** (originado después de 2024), usado para reclamar hasta $10,000 de deducción en el **Schedule 1-A Parte IV**.",
        "def_en": "Statement reporting interest paid on a qualifying **new personal-use vehicle with final assembly in the U.S.** (originated after 2024), used to claim up to $10,000 on **Schedule 1-A Part IV**.",
        "where_es": "Se ingresa (con el VIN de 17 caracteres) en **Ingresos y Formularios → Préstamos Vehículo (Form 1098-VLI)**.",
        "where_en": "Entered (with the 17-character VIN) under **Income & Forms → Vehicle Loans (Form 1098-VLI)**.",
        "action": {"tab": "income", "label_es": "Ir a Form 1098-VLI", "label_en": "Open Form 1098-VLI"},
        "followups_es": ["¿Qué es el VIN?", "¿Cómo funciona la deducción de interés de auto (1098-VLI)?"],
        "followups_en": ["What is a VIN?", "How does the car loan interest deduction (1098-VLI) work?"],
    },
    {
        "id": "form_1098_e_t",
        "aliases": ["1098-e", "1098e", "1098-t", "1098t", "form 1098-e", "form 1098-t", "forma 1098-e", "forma 1098-t"],
        "term_es": "Form 1098-E (Préstamo Estudiantil) y Form 1098-T (Matrícula Universitaria)",
        "term_en": "Form 1098-E (Student Loan Interest) & Form 1098-T (Tuition Statement)",
        "def_es": "El **1098-E** muestra los intereses que pagaste en préstamos estudiantiles (deducibles hasta $2,500 en Schedule 1 Línea 21). El **1098-T** lo emite tu universidad con matrícula pagada y becas (*Casillas 1 y 5*) para créditos educativos AOTC / LLC (Form 8863).",
        "def_en": "**Form 1098-E** shows student loan interest paid (deductible up to $2,500 on Schedule 1 Line 21). **Form 1098-T** is issued by your college showing tuition paid and scholarships (*Boxes 1 & 5*) for AOTC / LLC education credits (Form 8863).",
        "where_es": "1098-E va en **Schedule 1 Parte II (Línea 21)**; créditos del 1098-T van en **Deducciones y Créditos → Schedule 3 / Línea 29**.",
        "where_en": "Enter 1098-E on **Schedule 1 Part II (Line 21)**; enter 1098-T credits under **Deductions & Credits → Schedule 3 / Line 29**.",
        "action": {"tab": "sch1_1a", "label_es": "Ir a Schedule 1", "label_en": "Open Schedule 1"},
        "followups_es": ["Explica los créditos educativos (AOTC / LLC)", "¿Las becas universitarias pagan impuestos?"],
        "followups_en": ["Explain education credits (AOTC / LLC)", "Are college scholarships taxable?"],
    },
    {
        "id": "form_1099_nec_misc_k",
        "aliases": ["1099-nec", "1099nec", "1099-misc", "1099misc", "1099-k", "1099k", "form 1099-nec", "forma 1099-nec", "1099", "form 1099", "forma 1099"],
        "term_es": "Form 1099-NEC, 1099-MISC y 1099-K (Ingresos Independientes / Pagos)",
        "term_en": "Form 1099-NEC, 1099-MISC & 1099-K (Self-Employment / Payments)",
        "def_es": "La familia **1099** reporta ingresos que **no** provienen de un empleo W-2: **1099-NEC** es para contratistas independientes/freelancers, **1099-K** para cobros por tarjetas o apps comerciales (PayPal/Venmo/Stripe/Uber) y **1099-MISC** para rentas, regalías o premios.",
        "def_en": "The **1099** series reports non-W-2 income: **1099-NEC** covers independent contractors/freelancers, **1099-K** covers card/commercial app payments (PayPal/Venmo/Stripe/Uber), and **1099-MISC** covers rents, royalties, or prizes.",
        "where_es": "Adjúntalos en **Documentos** o ingrésalos en **Ingresos y Formularios → 1099-NEC / MISC / K y Schedule C**.",
        "where_en": "Attach in **Documents** or enter under **Income & Forms → 1099-NEC / MISC / K & Schedule C**.",
        "action": {"tab": "income", "label_es": "Ir a Ingresos (1099)", "label_en": "Open Income (1099)"},
        "followups_es": ["¿Cómo funcionan el Schedule C y el impuesto SE?", "¿Si recibo dinero por Zelle o Venmo pago impuestos?"],
        "followups_en": ["How do Schedule C and Self-Employment tax work?", "Are Zelle/Venmo payments taxable?"],
    },
    {
        "id": "form_1099_int_div",
        "aliases": ["1099-int", "1099int", "1099-div", "1099div", "form 1099-int", "form 1099-div"],
        "term_es": "Form 1099-INT (Intereses) y Form 1099-DIV (Dividendos)",
        "term_en": "Form 1099-INT (Interest) & Form 1099-DIV (Dividends)",
        "def_es": "El **1099-INT** lo emiten bancos y cooperativas por intereses ganados en cuentas de ahorros o CDs (Form 1040 Línea 2b). El **1099-DIV** lo emiten corredurías por dividendos ordinarios y calificados de acciones o fondos (Líneas 3a/3b).",
        "def_en": "**Form 1099-INT** is sent by banks/credit unions for savings or CD interest (Form 1040 Line 2b). **Form 1099-DIV** is sent by brokerages for ordinary and qualified dividends from stocks or funds (Lines 3a/3b).",
        "where_es": "Se ingresan en **Ingresos y Formularios → Intereses (1099-INT) y Dividendos (1099-DIV)**; si superan $1,500 TaxPrep genera el Schedule B automáticamente.",
        "where_en": "Enter under **Income & Forms → Interest (1099-INT) & Dividends (1099-DIV)**; TaxPrep auto-generates Schedule B if over $1,500.",
        "action": {"tab": "income", "label_es": "Ir a 1099-INT / DIV", "label_en": "Open 1099-INT / DIV"},
        "followups_es": ["Explica intereses, dividendos y Schedule B"],
        "followups_en": ["Explain interest, dividends & Schedule B"],
    },
    {
        "id": "form_1099_r_ssa",
        "aliases": ["1099-r", "1099r", "ssa-1099", "ssa1099", "form 1099-r", "forma 1099-r"],
        "term_es": "Form 1099-R (Retiros IRA/401k/Pensión) y SSA-1099 (Seguro Social)",
        "term_en": "Form 1099-R (IRA/401k/Pension) & SSA-1099 (Social Security)",
        "def_es": "El **1099-R** reporta distribuciones de pensiones, anualidades, 401(k) o cuentas IRA (y si hubo código de retiro anticipado en Casilla 7). El **SSA-1099** muestra tus beneficios anuales de Seguro Social (*Casilla 5*).",
        "def_en": "**Form 1099-R** reports distributions from pensions, annuities, 401(k)s, or IRAs (with distribution code in Box 7). **SSA-1099** reports annual Social Security benefits (*Box 5*).",
        "where_es": "Se ingresan en **Ingresos y Formularios → Retiros (1099-R) y Seguro Social (SSA-1099)**.",
        "where_en": "Enter under **Income & Forms → Retirement (1099-R) & Social Security (SSA-1099)**.",
        "action": {"tab": "income", "label_es": "Ir a 1099-R / SSA-1099", "label_en": "Open 1099-R / SSA-1099"},
        "followups_es": ["¿Cómo tributa el Seguro Social?", "Retiros anticipados de 401(k) / IRA y excepciones"],
        "followups_en": ["How is Social Security taxed?", "Early 401(k) / IRA withdrawals & exceptions"],
    },
    {
        "id": "form_1099_b_da",
        "aliases": ["1099-b", "1099b", "1099-da", "1099da", "form 1099-b", "form 1099-da", "8949", "form 8949"],
        "term_es": "Form 1099-B / 1099-DA (Venta de Acciones y Activos Digitales)",
        "term_en": "Form 1099-B / 1099-DA (Stocks & Digital Assets Sales)",
        "def_es": "El **1099-B** (corredurías de bolsa) y el **1099-DA** (plataformas de criptomonedas/activos digitales) reportan tus ventas, fecha de compra/venta y costo base para calcular ganancias o pérdidas de capital en el **Form 8949 y Schedule D**.",
        "def_en": "**Form 1099-B** (stock brokerages) and **Form 1099-DA** (crypto/digital asset brokers) report sales proceeds, dates, and cost basis to calculate capital gains/losses on **Form 8949 and Schedule D**.",
        "where_es": "Se ingresa en **Ingresos y Formularios → Ventas de Acciones / Cripto (1099-B / Schedule D)**.",
        "where_en": "Enter under **Income & Forms → Stock / Crypto Sales (1099-B / Schedule D)**.",
        "action": {"tab": "income", "label_es": "Ir a 1099-B / Schedule D", "label_en": "Open 1099-B / Schedule D"},
        "followups_es": ["¿Qué es Costo Base y Wash Sale?", "¿Cómo tributan las ganancias de capital (1099-B)?"],
        "followups_en": ["What are Cost Basis and Wash Sales?", "How are capital gains (1099-B) taxed?"],
    },
    {
        "id": "form_1099_g_sa",
        "aliases": ["1099-g", "1099g", "1099-sa", "1099sa", "form 1099-g", "form 1099-sa"],
        "term_es": "Form 1099-G (Desempleo / Reembolso Estatal) y 1099-SA (Retiros HSA)",
        "term_en": "Form 1099-G (Unemployment / State Refund) & 1099-SA (HSA Distributions)",
        "def_es": "El **1099-G** reporta compensación por desempleo recibida (*Casilla 1*, tributable federalmente) o reembolsos estatales (*Casilla 2*). El **1099-SA** reporta dinero retirado de una cuenta médica **HSA/MSA** (libre de impuesto si se usó en gastos médicos calificados).",
        "def_en": "**Form 1099-G** reports unemployment compensation (*Box 1*, federally taxable) or state tax refunds (*Box 2*). **Form 1099-SA** reports **HSA/MSA** distributions (tax-free if spent on qualified medical expenses).",
        "where_es": "Desempleo y reembolsos estatales del 1099-G van en **Schedule 1 Parte I (Líneas 1 y 7)**.",
        "where_en": "Enter 1099-G unemployment and taxable state refunds under **Schedule 1 Part I (Lines 1 & 7)**.",
        "action": {"tab": "sch1_1a", "label_es": "Ir a Schedule 1", "label_en": "Open Schedule 1"},
        "followups_es": ["Reglas de desempleo y premios W-2G", "Explica los ajustes del Schedule 1"],
        "followups_en": ["Explain unemployment & W-2G rules", "Explain Schedule 1 adjustments"],
    },
    {
        "id": "form_4868_9465_1040es",
        "aliases": ["4868", "form 4868", "forma 4868", "9465", "form 9465", "forma 9465", "1040-es", "1040es", "form 1040-es", "1040-x", "1040x", "form 1040-x"],
        "term_es": "Form 4868 (Prórroga), Form 9465 (Plan de Pagos), 1040-ES y 1040-X",
        "term_en": "Form 4868 (Extension), Form 9465 (Payment Plan), 1040-ES & 1040-X",
        "def_es": "**Form 4868** da 6 meses extra para *radicar* hasta el 15 de octubre (no para pagar). **Form 9465** solicita un plan de pagos mensuales al IRS. **1040-ES** calcula pagos trimestrales estimados. **1040-X** sirve para enmendar/corregir una declaración ya radicada.",
        "def_en": "**Form 4868** gives 6 extra months to *file* until Oct 15 (not to pay). **Form 9465** requests a monthly IRS payment plan. **1040-ES** covers quarterly estimated tax vouchers. **1040-X** amends a previously filed return.",
        "where_es": "Puedes calcular y exportar **4868, 9465 y 1040-ES** directo en **Planificador W-4, 1040-ES y Prórrogas**.",
        "where_en": "Calculate and export filled **4868, 9465, and 1040-ES** PDFs under **W-4, 1040-ES & Extensions**.",
        "action": {"tab": "w4_es", "label_es": "Ir a Planificador y Prórrogas", "label_en": "Open W-4 / 1040-ES / Extensions"},
        "followups_es": ["¿La prórroga Form 4868 extiende el plazo para pagar?", "¿Cómo funciona el plan de pagos Form 9465?"],
        "followups_en": ["Does Form 4868 give extra time to pay?", "How does Form 9465 installment plan work?"],
    },
    {
        "id": "schedules_overview",
        "aliases": ["schedule 1", "schedule 1-a", "schedule 1a", "schedule a", "schedule b", "schedule c", "schedule d", "schedule se", "schedule 8812", "schedules", "anexos"],
        "term_es": "Schedules (Anexos Oficiales del Form 1040)",
        "term_en": "Form 1040 Schedules (Official Attachments)",
        "def_es": "Son anexos que se adjuntan al Form 1040 según tu caso: **Schedule A** (deducciones detalladas), **B** (intereses/dividendos >$1,500), **C** (negocio propio), **D** (ventas 1099-B), **SE** (impuesto trabajo propio), **1** (otros ingresos/ajustes), **1-A** (propinas/horas extra/auto/Seniors 2026+) y **8812** (crédito por hijos).",
        "def_en": "Attachments filed with Form 1040 as needed: **Schedule A** (itemized deductions), **B** (interest/dividends >$1,500), **C** (business profit/loss), **D** (capital gains), **SE** (self-employment tax), **1** (additional income/adjustments), **1-A** (2026+ tips/overtime/car/Seniors), and **8812** (Child Tax Credit).",
        "where_es": "TaxPrep genera automáticamente **solo los Schedules que aplican a tu perfil** y los une en orden oficial en **PDFs Oficiales del IRS**.",
        "where_en": "TaxPrep automatically generates **only the Schedules your profile needs** and merges them in official IRS order under **Official IRS PDFs**.",
        "action": {"tab": "inspector", "label_es": "Ver Resumen 1040 y Schedules", "label_en": "Open 1040 & Schedules Summary"},
        "followups_es": ["¿Cómo uso la aplicación?", "Explica mi reembolso o saldo en este perfil"],
        "followups_en": ["How do I use this app?", "Explain my refund or balance due in this profile"],
    },
]


# Build fast exact alias index once at import (tiny: ~150 strings, < 20 KB RAM)
_ALIAS_INDEX: dict[str, dict[str, Any]] = {}
for _item in GLOSSARY_ENTRIES:
    for _al in _item["aliases"]:
        _ALIAS_INDEX[_norm(_al)] = _item


def _clean_target_phrase(raw_target: str) -> str:
    s = _norm(raw_target)
    s = re.sub(r"[¿¡?!.,:;\"'()]+", " ", s)
    # Strip trailing filler like "en la aplicacion", "en taxprep", "en la hipoteca", "mean"
    s = re.sub(
        r"\b(en la aplicacion|en la app|en taxprep|en la forma 1040|en el 1040|en la 1040|"
        r"de la hipoteca|en la hipoteca|del formulario|in the app|in taxprep|mean|means)\b",
        " ",
        s,
    )
    s = re.sub(r"^(?:el|la|los|las|un|una|the|a|an)\s+", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def lookup_glossary_term(
    question: str,
    *,
    lang: str = "en",
    tax_year: int = 2026,
    meta: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Return a concise glossary response if the user asks for a term/field/form definition."""
    q_norm = _norm(question)
    if not q_norm or len(q_norm) > 120:
        return None
    if _DEEP_RULE_GUARD_RE.search(q_norm):
        return None

    m_prefix = _DEF_PREFIX_RE.match(q_norm)
    is_bare_term = (m_prefix is None) and len(q_norm.split()) <= 3

    if not m_prefix and not is_bare_term:
        return None

    candidate = _clean_target_phrase(q_norm[m_prefix.end() :] if m_prefix else q_norm)
    if not candidate:
        return None

    entry = _ALIAS_INDEX.get(candidate)

    # Also match longest alias contained as a whole word inside a short definitional query
    if entry is None and m_prefix is not None and len(candidate.split()) <= 6:
        best_len = 0
        for alias, item in _ALIAS_INDEX.items():
            if len(alias) >= 2:
                pat = rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"
                if re.search(pat, candidate) and len(alias) > best_len:
                    best_len = len(alias)
                    entry = item

    if entry is None:
        return None

    is_es = str(lang or "en").lower().startswith("es")
    yr = int(tax_year or 2026)
    act = entry.get("action")
    action_out = None
    if act:
        action_out = {
            "tab": act["tab"],
            "label": act["label_es" if is_es else "label_en"],
        }

    return {
        "ok": True,
        "topic_id": f"glossary_{entry['id']}",
        "title": entry["term_es"] if is_es else entry["term_en"],
        "summary": entry["def_es"] if is_es else entry["def_en"],
        "bullets": [
            (
                f"**Dónde se usa en TaxPrep Local:** {entry['where_es']}"
                if is_es
                else f"**Where it's used in TaxPrep Local:** {entry['where_en']}"
            )
        ],
        "source": (
            f"Diccionario Fiscal de TaxPrep Local ({yr}) + Glosario IRS"
            if is_es
            else f"TaxPrep Local Tax Glossary ({yr}) + IRS Form Definitions"
        ),
        "action": action_out,
        "followups": list(entry["followups_es" if is_es else "followups_en"]),
        "live_diagnostic": False,
        "is_glossary": True,
        "meta": meta or {},
    }
