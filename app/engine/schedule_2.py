"""2026 Schedule 2 (Form 1040) - Additional Taxes."""
from __future__ import annotations

from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules


@dataclass
class Schedule2Result:
    # Part I
    line_1a_excess_aptc: float
    line_1z_total_additions: float
    line_2_amt: float
    line_3_to_1040_line17: float

    # Part II
    line_4_se_tax: float
    line_5_early_ira_tax: float
    line_6_niit: float
    line_11_addl_medicare_se: float
    line_13z_other: float
    line_15_section_a_total: float
    line_16a_unreported_tip_tax: float
    line_17a_household_emp_tax: float
    line_17b_addl_medicare_wages: float
    line_20_section_b_total: float
    line_21_to_1040_line23: float


def compute_schedule_2(
    inp: TaxReturnInput,
    se_tax: float,
    agi_11b: float,
    investment_income_total: float,
    net_se_earnings: float,
    ptc_excess_override: float | None = None,
) -> Schedule2Result:
    """Compute Schedule 2 Part I and Part II for 2026."""
    fs = inp.filing_status

    line_1a = max(0.0, ptc_excess_override) if ptc_excess_override is not None else max(0.0, inp.sch2_excess_aptc_repayment)
    line_1z = line_1a
    line_2 = max(0.0, inp.sch2_amt_6251)
    line_3 = line_1z + line_2

    # Line 5: 10% early distribution tax for 1099-R flagged as early distribution
    line_5 = 0.0
    for r in inp.form_1099_rs:
        if r.early_distribution_subject_to_10pct or ("1" in r.dist_code_box7 and not r.is_rollover):
            taxable = r.taxable_amount_box2a if not r.taxable_not_determined else r.gross_distribution_box1
            line_5 += max(0.0, taxable) * 0.10

    # Additional Medicare Tax thresholds (0.9% over $250k MFJ / $125k MFS / $200k else)
    med_map = get_tax_rules(inp.tax_year)["social_security_and_payroll"]["addl_medicare_niit_threshold"]
    med_thresh = float(med_map["mfj" if fs == FilingStatus.MFJ else ("mfs" if fs == FilingStatus.MFS else "other")])
    medicare_wages = sum(w.medicare_wages_box5 for w in inp.w2s)
    if inp.sch2_addl_medicare_8959_override is not None:
        line_17b = max(0.0, inp.sch2_addl_medicare_8959_override)
        line_11 = 0.0
    else:
        line_17b = max(0.0, medicare_wages - med_thresh) * 0.009
        rem_thresh = max(0.0, med_thresh - medicare_wages)
        line_11 = max(0.0, net_se_earnings - rem_thresh) * 0.009

    # NIIT (3.8% of lesser of NII or MAGI excess over $250k / $125k / $200k)
    if inp.sch2_niit_8960_override is not None:
        line_6 = max(0.0, inp.sch2_niit_8960_override)
    else:
        niit_thresh = med_thresh
        magi_niit = agi_11b + inp.sch1_form2555_exclusion + inp.sch1_form2555_housing_excl
        excess_magi = max(0.0, magi_niit - niit_thresh)
        line_6 = min(max(0.0, investment_income_total), excess_magi) * 0.038 if excess_magi > 0 else 0.0

    line_15 = se_tax + line_5 + line_6 + line_11 + max(0.0, inp.sch2_other_taxes)
    line_16a = 0.0
    line_17a = max(0.0, inp.sch2_household_emp_tax)
    line_20 = line_16a + line_17a + line_17b
    line_21 = line_15 + line_20

    return Schedule2Result(
        line_1a_excess_aptc=round(line_1a, 2),
        line_1z_total_additions=round(line_1z, 2),
        line_2_amt=round(line_2, 2),
        line_3_to_1040_line17=round(line_3, 2),
        line_4_se_tax=round(se_tax, 2),
        line_5_early_ira_tax=round(line_5, 2),
        line_6_niit=round(line_6, 2),
        line_11_addl_medicare_se=round(line_11, 2),
        line_13z_other=round(inp.sch2_other_taxes, 2),
        line_15_section_a_total=round(line_15, 2),
        line_16a_unreported_tip_tax=round(line_16a, 2),
        line_17a_household_emp_tax=round(line_17a, 2),
        line_17b_addl_medicare_wages=round(line_17b, 2),
        line_20_section_b_total=round(line_20, 2),
        line_21_to_1040_line23=round(line_21, 2),
    )
