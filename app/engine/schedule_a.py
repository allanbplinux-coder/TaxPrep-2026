"""2026 Schedule A (Form 1040) Itemized Deductions calculation (incl. Form 1098, SALT $40.4k, 0.5% charity, 2/37 cap)."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules

# 2026 top 37% bracket taxable income start thresholds (mirrors tables_2026.py)
BRACKET_37_START_2026: dict[FilingStatus, float] = {
    FilingStatus.SINGLE: 640_600.0,
    FilingStatus.HOH: 640_600.0,
    FilingStatus.MFJ: 768_700.0,
    FilingStatus.QSS: 768_700.0,
    FilingStatus.MFS: 384_350.0,
}


@dataclass
class ScheduleAResult:
    # Medical (Lines 1-4)
    line_1_medical_expenses: float
    line_2_agi: float
    line_3_agi_7_5_pct: float
    line_4_deductible_medical: float

    # Taxes You Paid (Lines 5-7)
    line_5a_elect_sales_tax: bool
    line_5a_state_local_tax: float
    line_5b_real_estate_tax: float
    line_5c_personal_property_tax: float
    line_5d_salt_subtotal: float
    line_5e_salt_limited: float
    salt_effective_cap: float
    line_6_other_taxes: float
    line_7_total_taxes: float

    # Interest You Paid (Lines 8-10)
    line_8_not_all_home_purchase_flag: bool
    line_8a_form_1098_interest_points: float
    line_8b_not_1098_interest: float
    line_8c_not_1098_points: float
    line_8d_mortgage_insurance: float
    line_8e_total_home_mortgage: float
    line_9_investment_interest: float
    line_10_total_interest: float
    mortgage_principal_limited: bool

    # Gifts to Charity (Lines 11-15)
    line_11_cash_charity: float
    line_12_noncash_charity: float
    line_13_charity_after_floor: float
    line_14_carryover: float
    line_15_total_charity: float

    # Casualty & Other (Lines 16-17)
    line_16_casualty_loss: float
    line_17b_net_disaster_loss: float
    line_17z_other_total: float

    # Totals (Lines 18-19)
    raw_total_before_37_limit: float
    line_18_over_384350_flag: bool
    line_18_reduction_2_37: float
    line_18_total_itemized: float
    used_manual_lump_sum: bool
    has_itemized_entries: bool


def _is_grandfathered_pre_tcja_mortgage(orig_date: str) -> bool:
    clean = (orig_date or "").strip()
    if len(clean) >= 10 and clean[:4].isdigit():
        return clean[:10] <= "2017-12-15"
    return False


def compute_schedule_a(
    inp: TaxReturnInput,
    agi_11b: float,
    deductions_13a_13b: float = 0.0,
) -> ScheduleAResult:
    """Calculate all 2026 Schedule A (Form 1040) lines from Form 1098 & itemized inputs."""
    fs = inp.filing_status
    is_mfs = fs == FilingStatus.MFS
    sch_a_rules = get_tax_rules(inp.tax_year)["schedule_a"]
    agi = max(0.0, agi_11b)

    # 1. Medical & Dental (Lines 1-4)
    line_1 = max(0.0, inp.sch_a_medical_expenses)
    line_3 = agi * 0.075
    line_4 = max(0.0, line_1 - line_3)

    # 2. Taxes You Paid / SALT (Lines 5-7)
    prop_tax_1098 = sum(max(0.0, m.property_taxes_box10) for m in inp.form_1098_mortgages)
    line_5a = max(0.0, inp.sch_a_state_local_income_or_sales_tax)
    line_5b = max(0.0, inp.sch_a_real_estate_taxes + prop_tax_1098)
    line_5c = max(0.0, inp.sch_a_personal_property_taxes)
    line_5d = line_5a + line_5b + line_5c

    salt_base_cap = float(sch_a_rules["salt_base_cap"]["mfs" if is_mfs else "other"])
    salt_thresh = float(sch_a_rules["salt_phaseout_thresh"]["mfs" if is_mfs else "other"])
    salt_floor = float(sch_a_rules["salt_floor"]["mfs" if is_mfs else "other"])
    if agi <= salt_thresh:
        salt_cap = salt_base_cap
    else:
        salt_cap = max(salt_floor, salt_base_cap - 0.30 * (agi - salt_thresh))
    line_5e = min(line_5d, salt_cap)
    line_6 = max(0.0, inp.sch_a_other_taxes)
    line_7 = line_5e + line_6

    # 3. Home Mortgage Interest (Form 1098) & Other Interest (Lines 8-10)
    raw_1098_interest = 0.0
    total_principal = 0.0
    any_grandfathered = False
    not_all_purchase_flag = False
    for m in inp.form_1098_mortgages:
        net_m_int = max(0.0, m.mortgage_interest_box1 - max(0.0, m.refund_of_overpaid_interest_box4))
        raw_1098_interest += net_m_int + max(0.0, m.points_paid_box6)
        if m.outstanding_principal_box2 > 0:
            total_principal += m.outstanding_principal_box2
            if _is_grandfathered_pre_tcja_mortgage(m.origination_date_box3):
                any_grandfathered = True
        if not m.all_used_to_buy_build_improve:
            not_all_purchase_flag = True

    if any_grandfathered:
        acq_cap = float(sch_a_rules["mortgage_acq_cap_pre_2018"]["mfs" if is_mfs else "other"])
    else:
        acq_cap = float(sch_a_rules["mortgage_acq_cap_post_2017"]["mfs" if is_mfs else "other"])

    mortgage_limited = False
    if total_principal > acq_cap and raw_1098_interest > 0:
        mortgage_limited = True
        line_8a = raw_1098_interest * (acq_cap / total_principal)
    else:
        line_8a = raw_1098_interest

    line_8b = max(0.0, inp.sch_a_mortgage_interest_not_1098)
    line_8c = max(0.0, inp.sch_a_points_not_1098)

    # Line 8d: Mortgage insurance premiums (2026 restored; phased out AGI > $100k / $50k MFS)
    if inp.sch_a_mortgage_insurance_override is not None:
        raw_mip = max(0.0, inp.sch_a_mortgage_insurance_override)
    else:
        raw_mip = sum(max(0.0, m.mortgage_insurance_premiums_box5) for m in inp.form_1098_mortgages)

    mip_thresh = float(sch_a_rules["mip_phaseout_thresh"]["mfs" if is_mfs else "other"])
    mip_step = float(sch_a_rules["mip_phaseout_step"]["mfs" if is_mfs else "other"])
    if agi <= mip_thresh or raw_mip <= 0:
        line_8d = raw_mip
    else:
        steps = math.ceil((agi - mip_thresh) / mip_step)
        mip_factor = max(0.0, 1.0 - 0.10 * steps)
        line_8d = raw_mip * mip_factor

    line_8e = line_8a + line_8b + line_8c + line_8d
    line_9 = max(0.0, inp.sch_a_investment_interest)
    line_10 = line_8e + line_9

    # 4. Gifts to Charity (Lines 11-15, including 2026 OBBBA 0.5% AGI floor)
    line_11 = max(0.0, inp.sch_a_charity_cash)
    line_12 = max(0.0, inp.sch_a_charity_noncash)
    raw_charity = line_11 + line_12
    charity_floor = agi * 0.005
    capped_charity = min(line_11, agi * 0.60) + min(line_12, agi * 0.50)
    line_13 = max(0.0, capped_charity - charity_floor) if raw_charity > 0 else 0.0
    line_14 = max(0.0, inp.sch_a_charity_carryover)
    line_15 = line_13 + line_14

    # 5. Casualty & Other (Lines 16-17)
    line_16 = max(0.0, inp.sch_a_casualty_loss_4684)
    line_17b = max(0.0, inp.net_qualified_disaster_loss)
    line_17_other = max(0.0, inp.sch_a_other_deductions_17z)
    line_17z = line_17b + line_17_other

    # 6. Total Itemized & Overall 2/37 Limitation for 37% top bracket (Line 18)
    itemized_component_sum = line_4 + line_7 + line_10 + line_15 + line_16 + line_17z
    has_detailed_entries = any(
        [
            inp.form_1098_mortgages,
            line_1,
            line_5d,
            line_6,
            line_8b,
            line_8c,
            raw_mip,
            line_9,
            raw_charity,
            line_14,
            line_16,
            line_17_other,
        ]
    )

    used_manual_lump_sum = False
    if not has_detailed_entries and inp.itemized_deductions_amount > 0:
        raw_total = max(0.0, inp.itemized_deductions_amount)
        used_manual_lump_sum = True
    else:
        raw_total = itemized_component_sum

    income_less_13 = max(0.0, agi - max(0.0, deductions_13a_13b))
    over_384350_flag = income_less_13 > float(sch_a_rules["over_limit_flag_amount"])
    bracket_37_start = float(sch_a_rules["bracket_37_start"][fs.value])
    excess_37 = max(0.0, income_less_13 - bracket_37_start)
    if excess_37 > 0 and raw_total > 0:
        reduction_2_37 = (2.0 / 37.0) * min(raw_total, excess_37)
    else:
        reduction_2_37 = 0.0
    line_18 = max(0.0, raw_total - reduction_2_37)

    return ScheduleAResult(
        line_1_medical_expenses=line_1,
        line_2_agi=agi,
        line_3_agi_7_5_pct=line_3,
        line_4_deductible_medical=line_4,
        line_5a_elect_sales_tax=inp.sch_a_elect_sales_tax,
        line_5a_state_local_tax=line_5a,
        line_5b_real_estate_tax=line_5b,
        line_5c_personal_property_tax=line_5c,
        line_5d_salt_subtotal=line_5d,
        line_5e_salt_limited=line_5e,
        salt_effective_cap=salt_cap,
        line_6_other_taxes=line_6,
        line_7_total_taxes=line_7,
        line_8_not_all_home_purchase_flag=not_all_purchase_flag,
        line_8a_form_1098_interest_points=line_8a,
        line_8b_not_1098_interest=line_8b,
        line_8c_not_1098_points=line_8c,
        line_8d_mortgage_insurance=line_8d,
        line_8e_total_home_mortgage=line_8e,
        line_9_investment_interest=line_9,
        line_10_total_interest=line_10,
        mortgage_principal_limited=mortgage_limited,
        line_11_cash_charity=line_11,
        line_12_noncash_charity=line_12,
        line_13_charity_after_floor=line_13,
        line_14_carryover=line_14,
        line_15_total_charity=line_15,
        line_16_casualty_loss=line_16,
        line_17b_net_disaster_loss=line_17b,
        line_17z_other_total=line_17z,
        raw_total_before_37_limit=raw_total,
        line_18_over_384350_flag=over_384350_flag,
        line_18_reduction_2_37=reduction_2_37,
        line_18_total_itemized=line_18,
        used_manual_lump_sum=used_manual_lump_sum,
        has_itemized_entries=has_detailed_entries or used_manual_lump_sum,
    )
