"""2026 Form 8962 (Premium Tax Credit - PTC) calculation from Form(s) 1095-A."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules

# 2025 HHS Federal Poverty Guidelines (used for 2026 Form 8962 Line 4)
FPL_BASE_AND_INCREMENT_2026: dict[str, tuple[float, float]] = {
    "48_states": (15_650.0, 5_500.0),
    "alaska": (19_550.0, 6_880.0),
    "hawaii": (17_990.0, 6_330.0),
}

# Rev. Proc. 2025-25 2026 Applicable Percentage Table brackets
APPLICABLE_PCT_BRACKETS_2026: list[tuple[int, int, float, float]] = [
    (0, 133, 0.0210, 0.0210),
    (133, 150, 0.0314, 0.0419),
    (150, 200, 0.0419, 0.0660),
    (200, 250, 0.0660, 0.0844),
    (250, 300, 0.0844, 0.0996),
    (300, 400, 0.0996, 0.0996),
]


@dataclass
class Form8962MonthlyCalc:
    month_index: int  # 1..12
    col_a_enrollment: float
    col_b_slcsp: float
    col_c_contribution: float
    col_d_max_assist: float
    col_e_ptc_allowed: float
    col_f_aptc_paid: float


@dataclass
class Form8962Result:
    has_1095a: bool
    line_a_mfs_exception: bool
    mfs_ineligible: bool
    line_1_family_size: int
    line_2a_taxpayer_magi: float
    line_2b_dependents_magi: float
    line_3_household_income: float
    fpl_table_used: str  # "48_states" | "alaska" | "hawaii"
    line_4_fpl_amount: float
    line_5_fpl_pct: int
    line_6_over_400_pct: bool
    below_100_pct_warning: bool
    line_7_applicable_figure: float
    line_8a_annual_contribution: float
    line_8b_monthly_contribution: float
    line_9_allocation_or_marriage: bool
    line_10_all_months_equal: bool
    line_11_annual_row: Form8962MonthlyCalc | None
    monthly_rows: list[Form8962MonthlyCalc] = field(default_factory=list)
    line_24_total_ptc: float = 0.0
    line_25_total_aptc: float = 0.0
    line_26_net_ptc_to_sch3_9: float = 0.0
    line_27_excess_aptc_to_sch2_1a: float = 0.0


def resolve_fpl_table_region(inp: TaxReturnInput) -> str:
    reg = (inp.f8962_fpl_region or "auto").strip().lower()
    if reg in FPL_BASE_AND_INCREMENT_2026:
        return reg
    st = (inp.state or "").strip().upper()
    if st == "AK":
        return "alaska"
    if st == "HI":
        return "hawaii"
    return "48_states"


def compute_applicable_figure_2026(fpl_pct: int, tax_year: int = 2026) -> float:
    """Return IRS Form 8962 Line 7 decimal applicable figure for the given tax year."""
    brackets = get_tax_rules(tax_year)["form_8962"]["applicable_pct_brackets"]
    if fpl_pct > 400 or fpl_pct < 0:
        return 0.0
    first_lo, first_hi, first_init, _ = brackets[0]
    last_lo, _, _, last_final = brackets[-1]
    if fpl_pct < first_hi:
        return float(first_init)
    if fpl_pct >= last_lo:
        return float(last_final)
    for lo, hi, init_p, final_p in brackets:
        if lo <= fpl_pct < hi:
            frac = (fpl_pct - lo) / float(hi - lo)
            return round(float(init_p) + frac * (float(final_p) - float(init_p)), 4)
    return float(last_final)


def compute_form_8962(
    inp: TaxReturnInput,
    agi_11b: float,
    tax_exempt_interest_2a: float,
    nontaxable_ss: float,
) -> Form8962Result:
    """Compute 2026 Form 8962 Premium Tax Credit & Excess APTC from Form(s) 1095-A."""
    fs = inp.filing_status
    has_1095a = len(inp.form_1095as) > 0

    default_fam = 1 + (1 if fs == FilingStatus.MFJ else 0) + len(inp.dependents)
    if inp.f8962_family_size_override and inp.f8962_family_size_override > 0:
        family_size = int(inp.f8962_family_size_override)
    else:
        family_size = max(1, default_fam)

    magi_2a = max(
        0.0,
        agi_11b
        + max(0.0, tax_exempt_interest_2a)
        + max(0.0, inp.sch1_form2555_exclusion)
        + max(0.0, nontaxable_ss),
    )
    magi_2b = max(0.0, inp.f8962_dependents_magi)
    household_income = magi_2a + magi_2b

    f8962_rules = get_tax_rules(inp.tax_year)["form_8962"]
    region = resolve_fpl_table_region(inp)
    base_1, per_addl = f8962_rules["fpl"][region]
    fpl_amount = float(base_1) + max(0, family_size - 1) * float(per_addl)

    # IRS Form 8962 Line 5: truncate to whole integer percentage
    fpl_pct = int(math.floor((household_income / fpl_amount) * 100.0 + 1e-9)) if fpl_amount > 0 else 999

    mfs_ineligible = fs == FilingStatus.MFS and not inp.f8962_mfs_exception
    over_400 = fpl_pct > 400
    below_100 = fpl_pct < 100 and not inp.f8962_below_100_fpl_exception

    if mfs_ineligible or over_400 or below_100:
        app_fig = 0.0
        annual_contrib = 0.0
        monthly_contrib = 0.0
        eligible = False
    else:
        app_fig = compute_applicable_figure_2026(fpl_pct, tax_year=inp.tax_year)
        annual_contrib = float(round(household_income * app_fig))
        monthly_contrib = float(round(annual_contrib / 12.0))
        eligible = True

    # Aggregate 12 monthly rows across all attached Form 1095-A statements
    agg_a = [0.0] * 12
    agg_b = [0.0] * 12
    agg_c = [0.0] * 12
    for f1095 in inp.form_1095as:
        rows = f1095.monthly_rows or []
        for idx in range(min(12, len(rows))):
            r = rows[idx] or {}
            agg_a[idx] += max(0.0, float(r.get("a", 0.0) or 0.0))
            agg_b[idx] += max(0.0, float(r.get("b", 0.0) or 0.0))
            agg_c[idx] += max(0.0, float(r.get("c", 0.0) or 0.0))

    monthly_calcs: list[Form8962MonthlyCalc] = []
    for idx in range(12):
        a = agg_a[idx]
        b = agg_b[idx]
        aptc = agg_c[idx]
        covered = a > 0.0 or b > 0.0 or aptc > 0.0
        if not covered:
            monthly_calcs.append(
                Form8962MonthlyCalc(idx + 1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            )
            continue
        if eligible:
            c_contrib = monthly_contrib
            d_max = max(0.0, b - c_contrib)
            e_allowed = min(a, d_max)
        else:
            c_contrib = 0.0
            d_max = 0.0
            e_allowed = 0.0
        monthly_calcs.append(
            Form8962MonthlyCalc(
                month_index=idx + 1,
                col_a_enrollment=round(a, 2),
                col_b_slcsp=round(b, 2),
                col_c_contribution=round(c_contrib, 2),
                col_d_max_assist=round(d_max, 2),
                col_e_ptc_allowed=round(e_allowed, 2),
                col_f_aptc_paid=round(aptc, 2),
            )
        )

    # Check if all 12 months are identical and non-zero -> Line 10 = Yes (Line 11 annual totals)
    first_m = (agg_a[0], agg_b[0], agg_c[0])
    all_months_equal = bool(
        has_1095a
        and eligible
        and (first_m[0] > 0 or first_m[1] > 0 or first_m[2] > 0)
        and all(
            abs(agg_a[i] - first_m[0]) < 0.01
            and abs(agg_b[i] - first_m[1]) < 0.01
            and abs(agg_c[i] - first_m[2]) < 0.01
            for i in range(12)
        )
    )

    if all_months_equal:
        ann_a = round(first_m[0] * 12.0, 2)
        ann_b = round(first_m[1] * 12.0, 2)
        ann_c = round(annual_contrib, 2)
        ann_d = round(max(0.0, ann_b - ann_c), 2)
        ann_e = round(min(ann_a, ann_d), 2)
        ann_f = round(first_m[2] * 12.0, 2)
        line_11_row = Form8962MonthlyCalc(0, ann_a, ann_b, ann_c, ann_d, ann_e, ann_f)
        line_24 = ann_e
        line_25 = ann_f
    else:
        line_11_row = None
        line_24 = round(sum(m.col_e_ptc_allowed for m in monthly_calcs), 2)
        line_25 = round(sum(m.col_f_aptc_paid for m in monthly_calcs), 2)

    if line_24 > line_25:
        line_26 = round(line_24 - line_25, 2)
        line_27 = 0.0
    elif line_25 > line_24:
        line_26 = 0.0
        # 2026 law eliminates excess APTC repayment caps — full excess is repaid on Line 27
        line_27 = round(line_25 - line_24, 2)
    else:
        line_26 = 0.0
        line_27 = 0.0

    below_100_warning = bool(has_1095a and fpl_pct < 100 and inp.f8962_below_100_fpl_exception)

    return Form8962Result(
        has_1095a=has_1095a,
        line_a_mfs_exception=inp.f8962_mfs_exception,
        mfs_ineligible=mfs_ineligible,
        line_1_family_size=family_size,
        line_2a_taxpayer_magi=round(magi_2a, 2),
        line_2b_dependents_magi=round(magi_2b, 2),
        line_3_household_income=round(household_income, 2),
        fpl_table_used=region,
        line_4_fpl_amount=round(fpl_amount, 2),
        line_5_fpl_pct=fpl_pct,
        line_6_over_400_pct=over_400,
        below_100_pct_warning=below_100_warning,
        line_7_applicable_figure=app_fig,
        line_8a_annual_contribution=annual_contrib,
        line_8b_monthly_contribution=monthly_contrib,
        line_9_allocation_or_marriage=False,
        line_10_all_months_equal=all_months_equal,
        line_11_annual_row=line_11_row,
        monthly_rows=monthly_calcs,
        line_24_total_ptc=line_24,
        line_25_total_aptc=line_25,
        line_26_net_ptc_to_sch3_9=line_26,
        line_27_excess_aptc_to_sch2_1a=line_27,
    )
