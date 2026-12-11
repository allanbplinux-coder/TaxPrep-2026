"""2026 Schedule 3 (Form 1040) - Additional Credits and Payments."""
from __future__ import annotations

from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput


from .rules_loader import get_tax_rules

SS_TAX_MAX_PER_SPOUSE_2026 = 11_439.00  # 6.2% of $184,500


@dataclass
class Schedule3Result:
    # Part I: Nonrefundable credits
    line_1_foreign_tax_credit: float
    line_2_child_dep_care: float
    line_3_education_nonref: float
    line_4_savers_credit: float
    line_7_other_nonref: float
    line_8_to_1040_line20: float

    # Part II: Other payments & refundable credits
    line_9_net_ptc: float
    line_10_extension_payment: float
    line_11_excess_ss_withheld: float
    line_12_fuel_tax_credit: float
    line_14_other_refundable: float
    line_15_to_1040_line31: float


def compute_schedule_3(
    inp: TaxReturnInput,
    line_16_tax: float,
    sch2_line1a_excess_aptc: float,
    net_ptc_override: float | None = None,
) -> Schedule3Result:
    """Compute Schedule 3 Part I and Part II for 2026."""
    # Line 1: Foreign tax credit (simplified exception <= $300 / $600 MFJ)
    total_foreign_tax = sum(i.foreign_tax_paid_box6 for i in inp.form_1099_ints) + sum(
        d.foreign_tax_paid_box7 for d in inp.form_1099_divs
    )
    ftc_cap = 600.0 if inp.filing_status == FilingStatus.MFJ else 300.0
    if inp.sch3_foreign_tax_credit_override is not None:
        line_1 = max(0.0, inp.sch3_foreign_tax_credit_override)
    elif total_foreign_tax <= ftc_cap:
        line_1 = min(total_foreign_tax, line_16_tax + sch2_line1a_excess_aptc)
    else:
        line_1 = min(ftc_cap, line_16_tax + sch2_line1a_excess_aptc)

    line_2 = max(0.0, inp.sch3_child_dep_care_2441)
    line_3 = max(0.0, inp.sch3_education_nonrefundable_8863)
    line_4 = max(0.0, inp.sch3_savers_credit_8880)
    line_7 = max(0.0, inp.sch3_other_nonrefundable)
    line_8 = line_1 + line_2 + line_3 + line_4 + line_7

    # Line 11: Excess SS withheld (>1 employer AND total > $184,500 -> excess over $11,439 per person)
    tp_w2s = [w for w in inp.w2s if w.owner == "taxpayer"]
    sp_w2s = [w for w in inp.w2s if w.owner == "spouse"]
    excess_ss = 0.0
    ss_tax_max = float(get_tax_rules(inp.tax_year)["social_security_and_payroll"]["ss_tax_max_per_spouse"])
    if len(tp_w2s) > 1:
        tp_ss_tax = sum(w.ss_tax_box4 for w in tp_w2s)
        if tp_ss_tax > ss_tax_max:
            excess_ss += tp_ss_tax - ss_tax_max
    if inp.filing_status == FilingStatus.MFJ and len(sp_w2s) > 1:
        sp_ss_tax = sum(w.ss_tax_box4 for w in sp_w2s)
        if sp_ss_tax > ss_tax_max:
            excess_ss += sp_ss_tax - ss_tax_max

    line_9 = max(0.0, net_ptc_override) if net_ptc_override is not None else max(0.0, inp.sch3_net_ptc_8962)
    line_10 = max(0.0, inp.sch3_extension_payment_4868)
    line_11 = round(excess_ss, 2)
    line_12 = max(0.0, inp.sch3_fuel_tax_credit_4136)
    line_14 = max(0.0, inp.sch3_other_refundable)
    line_15 = line_9 + line_10 + line_11 + line_12 + line_14

    return Schedule3Result(
        line_1_foreign_tax_credit=round(line_1, 2),
        line_2_child_dep_care=round(line_2, 2),
        line_3_education_nonref=round(line_3, 2),
        line_4_savers_credit=round(line_4, 2),
        line_7_other_nonref=round(line_7, 2),
        line_8_to_1040_line20=round(line_8, 2),
        line_9_net_ptc=round(line_9, 2),
        line_10_extension_payment=round(line_10, 2),
        line_11_excess_ss_withheld=line_11,
        line_12_fuel_tax_credit=round(line_12, 2),
        line_14_other_refundable=round(line_14, 2),
        line_15_to_1040_line31=round(line_15, 2),
    )
