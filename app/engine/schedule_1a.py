"""2026 Schedule 1-A (Form 1040) - Additional Deductions (Tips, Overtime, Car Loan Interest, Seniors)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules


@dataclass
class Schedule1AResult:
    # Part I: MAGI
    line_1_agi: float
    line_2e_addbacks: float
    line_3_magi: float

    # Part II: No Tax on Tips
    tips_w2_rows: list[dict] = field(default_factory=list)
    line_5_emp_tips: float = 0.0
    tips_biz_rows: list[dict] = field(default_factory=list)
    line_7_biz_tips: float = 0.0
    line_8_total_tips: float = 0.0
    line_9_capped_tips: float = 0.0
    line_15_tips_deduction: float = 0.0

    # Part III: No Tax on Overtime
    ot_w2_rows: list[dict] = field(default_factory=list)
    line_17_emp_ot: float = 0.0
    ot_1099_rows: list[dict] = field(default_factory=list)
    line_19_1099_ot: float = 0.0
    line_20_total_ot: float = 0.0
    line_21_capped_ot: float = 0.0
    line_27_overtime_deduction: float = 0.0

    # Part IV: No Tax on Car Loan Interest
    vehicle_rows: list[dict] = field(default_factory=list)
    line_29_total_car_interest: float = 0.0
    line_30_capped_car_interest: float = 0.0
    line_36_car_interest_deduction: float = 0.0

    # Part V: Enhanced Deduction for Seniors
    line_41_senior_per_person: float = 0.0
    line_42a_taxpayer_senior: float = 0.0
    line_42b_spouse_senior: float = 0.0
    line_43_senior_deduction: float = 0.0

    # Part VI: Total
    line_44_total_additional_deductions: float = 0.0


def compute_schedule_1a(
    inp: TaxReturnInput,
    agi_11b: float,
    se_tax_deduction_line15: float,
) -> Schedule1AResult:
    """Compute Schedule 1-A (Form 1040) 2026 lines 1 through 44."""
    fs = inp.filing_status
    is_mfj = fs == FilingStatus.MFJ
    is_married = fs in (FilingStatus.MFJ, FilingStatus.MFS)
    # Married taxpayers MUST file MFJ for Parts II, III, V
    married_joint_ok = (not is_married) or is_mfj

    # Part I: MAGI
    addbacks = (
        max(0.0, inp.sch1_excluded_puerto_rico_income)
        + max(0.0, inp.sch1_form2555_exclusion)
        + max(0.0, inp.sch1_form2555_housing_excl)
        + max(0.0, inp.sch1_form4563_exclusion)
    )
    magi = max(0.0, agi_11b) + addbacks

    def _valid_ssn_for(owner: str) -> bool:
        if owner == "spouse":
            return is_mfj and inp.spouse.has_valid_ssn
        return inp.taxpayer.has_valid_ssn

    # Part II: No Tax on Tips
    tips_w2_rows = []
    line_5 = 0.0
    if married_joint_ok:
        for w in inp.w2s:
            if w.qualified_tips_tp > 0 and _valid_ssn_for(w.owner):
                col_iii = w.qualified_tips_tp
                col_iv = 0.0
                col_v = max(col_iii, col_iv)
                tips_w2_rows.append({
                    "employer": w.employer_name,
                    "ein": w.employer_ein,
                    "col_iii": col_iii,
                    "col_iv": col_iv,
                    "col_v": col_v,
                })
                line_5 += col_v
        if inp.sch1a_form4137_tips > 0 and inp.taxpayer.has_valid_ssn:
            tips_w2_rows.append({
                "employer": "Form 4137",
                "ein": "",
                "col_iii": 0.0,
                "col_iv": inp.sch1a_form4137_tips,
                "col_v": inp.sch1a_form4137_tips,
            })
            line_5 += inp.sch1a_form4137_tips

    tips_biz_rows = []
    line_7 = 0.0
    if married_joint_ok:
        for e in inp.form_1099_necs:
            if e.qualified_tips > 0 and _valid_ssn_for(e.owner):
                gross = max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k)
                net_profit = max(0.0, gross - max(0.0, e.other_expenses))
                # Allocable deductions (such as SE tax ded proportion)
                allocable_ded = min(net_profit, round(net_profit * 0.07065, 2)) if se_tax_deduction_line15 > 0 else 0.0
                col_v = max(0.0, net_profit - allocable_ded)
                col_xiii = min(col_v, e.qualified_tips)
                tips_biz_rows.append({
                    "business": e.business_name or e.payer_name,
                    "ein": e.business_ein,
                    "payer_tin": e.payer_tin,
                    "net_profit": net_profit,
                    "allocable_ded": allocable_ded,
                    "net_limit": col_v,
                    "tips": e.qualified_tips,
                    "allowed": col_xiii,
                })
                line_7 += col_xiii

    line_8 = line_5 + line_7
    sch1a_rules = get_tax_rules(inp.tax_year)["schedule_1a"]
    line_9 = min(line_8, float(sch1a_rules["tips_cap"]))
    thresh_tips = float(sch1a_rules["tips_ot_magi_thresh"]["mfj" if is_mfj else "other"])
    excess_tips = max(0.0, magi - thresh_tips)
    red_tips = math.floor(excess_tips / 1_000.0) * 100.0
    line_15 = max(0.0, line_9 - red_tips)

    # Part III: No Tax on Overtime
    ot_w2_rows = []
    line_17 = 0.0
    ot_1099_rows = []
    line_19 = 0.0
    if married_joint_ok:
        for w in inp.w2s:
            if w.qualified_overtime_tt > 0 and _valid_ssn_for(w.owner):
                ot_w2_rows.append({
                    "employer": w.employer_name,
                    "ein": w.employer_ein,
                    "overtime": w.qualified_overtime_tt,
                })
                line_17 += w.qualified_overtime_tt
        for e in inp.form_1099_necs:
            if e.qualified_overtime > 0 and _valid_ssn_for(e.owner):
                ot_1099_rows.append({
                    "business": e.business_name or e.payer_name,
                    "ein": e.business_ein,
                    "payer_tin": e.payer_tin,
                    "overtime": e.qualified_overtime,
                })
                line_19 += e.qualified_overtime

    line_20 = line_17 + line_19
    cap_ot = float(sch1a_rules["ot_cap"]["mfj" if is_mfj else "other"])
    line_21 = min(line_20, cap_ot)
    excess_ot = max(0.0, magi - thresh_tips)
    red_ot = math.floor(excess_ot / 1_000.0) * 100.0
    line_27 = max(0.0, line_21 - red_ot)

    # Part IV: No Tax on Car Loan Interest
    vehicle_rows = []
    line_29 = 0.0
    for v in inp.vehicle_loans:
        eligible_v = (
            v.original_use_with_taxpayer
            and v.final_assembly_in_us
            and v.originated_after_2024
            and v.personal_use_over_50pct
            and v.secured_by_first_lien
            and bool(v.vin.strip())
        )
        net_int = max(0.0, v.interest_paid_1098vli - max(0.0, v.deducted_elsewhere))
        allowed_int = net_int if eligible_v else 0.0
        vehicle_rows.append({
            "vin": v.vin.strip().upper(),
            "deducted_elsewhere": v.deducted_elsewhere,
            "sch1a_interest": allowed_int,
            "original_use": v.original_use_with_taxpayer,
            "final_assembly": v.final_assembly_in_us,
            "eligible": eligible_v,
        })
        line_29 += allowed_int

    line_30 = min(line_29, float(sch1a_rules["car_cap"]))
    thresh_car = float(sch1a_rules["car_magi_thresh"]["mfj" if is_mfj else "other"])
    excess_car = max(0.0, magi - thresh_car)
    # Line 34: divide by $1,000, INCREASE to next higher whole number (ceil)
    red_car = (math.ceil(excess_car / 1_000.0) * 200.0) if excess_car > 0 else 0.0
    line_36 = max(0.0, line_30 - red_car)

    # Part V: Enhanced Deduction for Seniors
    thresh_senior = float(sch1a_rules["senior_magi_thresh"]["mfj" if is_mfj else "other"])
    senior_bonus = float(sch1a_rules["senior_bonus_per_person"])
    excess_senior = max(0.0, magi - thresh_senior)
    line_40 = excess_senior * 0.06
    line_41 = max(0.0, senior_bonus - line_40)

    line_42a = line_41 if (married_joint_ok and inp.taxpayer.is_senior_for_year(inp.tax_year) and inp.taxpayer.has_valid_ssn) else 0.0
    line_42b = line_41 if (is_mfj and inp.spouse.is_senior_for_year(inp.tax_year) and inp.spouse.has_valid_ssn) else 0.0
    line_43 = line_42a + line_42b

    line_44 = round(line_15 + line_27 + line_36 + line_43, 2)

    return Schedule1AResult(
        line_1_agi=round(agi_11b, 2),
        line_2e_addbacks=round(addbacks, 2),
        line_3_magi=round(magi, 2),
        tips_w2_rows=tips_w2_rows,
        line_5_emp_tips=round(line_5, 2),
        tips_biz_rows=tips_biz_rows,
        line_7_biz_tips=round(line_7, 2),
        line_8_total_tips=round(line_8, 2),
        line_9_capped_tips=round(line_9, 2),
        line_15_tips_deduction=round(line_15, 2),
        ot_w2_rows=ot_w2_rows,
        line_17_emp_ot=round(line_17, 2),
        ot_1099_rows=ot_1099_rows,
        line_19_1099_ot=round(line_19, 2),
        line_20_total_ot=round(line_20, 2),
        line_21_capped_ot=round(line_21, 2),
        line_27_overtime_deduction=round(line_27, 2),
        vehicle_rows=vehicle_rows,
        line_29_total_car_interest=round(line_29, 2),
        line_30_capped_car_interest=round(line_30, 2),
        line_36_car_interest_deduction=round(line_36, 2),
        line_41_senior_per_person=round(line_41, 2),
        line_42a_taxpayer_senior=round(line_42a, 2),
        line_42b_spouse_senior=round(line_42b, 2),
        line_43_senior_deduction=round(line_43, 2),
        line_44_total_additional_deductions=line_44,
    )
