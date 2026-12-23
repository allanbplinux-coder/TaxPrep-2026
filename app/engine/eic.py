"""2026 Earned Income Credit (EIC) eligibility, Worksheets A & B, and exact EIC Table lookup."""
from __future__ import annotations

from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput, age_at_end_of_year
from .rules_loader import get_tax_rules
from .tables_2026 import lookup_eic_table


EIC_INVESTMENT_LIMIT_2026 = 12_200.0

# (non_mfj_limit, mfj_limit) for 0, 1, 2, 3+ valid-SSN qualifying children
EIC_INCOME_LIMITS_2026: dict[int, tuple[float, float]] = {
    0: (19_540.0, 26_820.0),
    1: (51_593.0, 58_863.0),
    2: (58_629.0, 65_899.0),
    3: (62_974.0, 70_244.0),
}


@dataclass
class EicResult:
    eligible: bool
    credit: float
    qualifying_children_count: int
    investment_income: float
    earned_income: float
    used_worksheet_b: bool
    check_line_27c: bool
    reason: str = ""


def compute_2026_eic(
    inp: TaxReturnInput,
    agi_11b: float,
    line_1z: float,
    line_1i_combat: float,
    line_2a: float,
    line_2b: float,
    line_3b: float,
    line_7a: float,
    nontaxable_medicaid_excluded_sch1_8s: float,
    se_net_profit_sch_c: float,
    se_tax_deduction_sch1_15: float,
    statutory_employee_wages: float,
) -> EicResult:
    """Evaluate EIC Steps 1-6 and Worksheets A / B using annual rules for inp.tax_year."""
    eic_rules = get_tax_rules(inp.tax_year).get("eic", {})
    inv_limit = float(eic_rules.get("investment_limit", EIC_INVESTMENT_LIMIT_2026))
    inc_limits = eic_rules.get("income_limits", {})
    t_low = eic_rules.get("threshold_low", {})

    fs = inp.filing_status
    is_mfj = fs == FilingStatus.MFJ

    if inp.eic_disqualified_or_opt_out:
        return EicResult(False, 0.0, 0, 0.0, 0.0, False, True, "Opted out or disallowed")

    # Step 1 Q2: Taxpayer (and spouse if MFJ) must have valid SSN for EIC
    if not inp.taxpayer.has_valid_ssn or (is_mfj and not inp.spouse.has_valid_ssn):
        return EicResult(False, 0.0, 0, 0.0, 0.0, False, True, "Missing valid SSN for EIC")

    # Step 1 Q3: Cannot file Form 2555
    if inp.sch1_form2555_exclusion > 0 or inp.sch1_form2555_housing_excl > 0:
        return EicResult(False, 0.0, 0, 0.0, 0.0, False, False, "Form 2555 filed")

    # Step 1 Q4: Nonresident alien check (unless MFJ election made)
    if inp.taxpayer.is_nonresident_or_dual_status and not (is_mfj and inp.elect_nra_spouse_resident):
        return EicResult(False, 0.0, 0, 0.0, 0.0, False, True, "Nonresident alien without MFJ election")

    # Step 2: Investment Income <= limit
    investment_income = line_2a + line_2b + line_3b + max(0.0, line_7a)
    if investment_income > inv_limit:
        return EicResult(False, 0.0, 0, investment_income, 0.0, False, False, f"Investment income exceeds ${inv_limit:,.0f}")

    # Count qualifying children with valid SSNs who lived in US > half year
    qc_count = sum(
        1 for d in inp.dependents
        if d.qualifies_eic
        and d.has_valid_ssn
        and d.lived_in_us_more_than_half_2026
        and int(getattr(d, "months_lived_in_us_2026", 12)) >= 6
    )
    qc_bucket = min(qc_count, 3)

    # Step 1 Q1: AGI limit check
    pair = inc_limits.get(str(qc_bucket))
    limit_single, limit_mfj = (float(pair[0]), float(pair[1])) if pair else EIC_INCOME_LIMITS_2026[qc_bucket]
    agi_limit = limit_mfj if is_mfj else limit_single
    if agi_11b >= agi_limit:
        return EicResult(False, 0.0, qc_count, investment_income, 0.0, False, False, "AGI at or above EIC limit")

    # Step 3 & Step 4: Filing status / age / main home checks
    if qc_count >= 1:
        # Separated spouses special rule for MFS
        if fs == FilingStatus.MFS and not inp.separated_spouses_eic_rule:
            return EicResult(False, 0.0, qc_count, investment_income, 0.0, False, False, "MFS requires separated-spouse rule for EIC")
        if inp.taxpayer.can_be_claimed_as_dependent and not is_mfj:
            # Technically qualifying child of another person
            pass
    else:
        # Step 4: No qualifying child
        if fs in (FilingStatus.MFS, FilingStatus.HOH):
            return EicResult(False, 0.0, 0, investment_income, 0.0, False, False, "MFS/HOH without qualifying child cannot claim EIC")
        if not inp.main_home_in_us_over_half_2026:
            return EicResult(False, 0.0, 0, investment_income, 0.0, False, True, "Main home not in US for > half of 2026")
        if inp.taxpayer.can_be_claimed_as_dependent:
            return EicResult(False, 0.0, 0, investment_income, 0.0, False, False, "Can be claimed as a dependent")
        tp_age = age_at_end_of_year(inp.taxpayer.dob, inp.tax_year)
        sp_age = age_at_end_of_year(inp.spouse.dob, inp.tax_year) if is_mfj else None
        tp_ok = tp_age is not None and 25 <= tp_age < 65
        sp_ok = sp_age is not None and 25 <= sp_age < 65
        # If DOB not provided, don't block only if user explicitly has no DOB? No, IRS rule strictly requires age 25-64!
        if not (tp_ok or (is_mfj and sp_ok)):
            return EicResult(False, 0.0, 0, investment_income, 0.0, False, False, "Must be at least age 25 and under 65 without qualifying child")

    # Step 5: Earned Income
    # Exclude nontaxable Medicaid waiver subtracted on Schedule 1 line 8s (accept either sign safely)
    step5_ei = max(0.0, line_1z - abs(nontaxable_medicaid_excluded_sch1_8s) + line_1i_combat)

    is_se_or_stat = (se_net_profit_sch_c != 0.0) or (inp.sch1_farm_sch_f != 0.0) or (statutory_employee_wages > 0.0)
    if is_se_or_stat:
        # Worksheet B
        se_net_after_ded = 0.0
        if (se_net_profit_sch_c + inp.sch1_farm_sch_f) * 0.9235 >= 400.0:
            se_net_after_ded = (se_net_profit_sch_c + inp.sch1_farm_sch_f) * 0.9235 - se_tax_deduction_sch1_15
            small_se = 0.0
        else:
            small_se = se_net_profit_sch_c + inp.sch1_farm_sch_f
        total_ei = se_net_after_ded + small_se + statutory_employee_wages + step5_ei
        if total_ei <= 0.0:
            return EicResult(False, 0.0, qc_count, investment_income, total_ei, True, True, "Earned income <= 0")
        if total_ei >= agi_limit:
            return EicResult(False, 0.0, qc_count, investment_income, total_ei, True, True, "Earned income >= EIC limit")
        ei_credit = lookup_eic_table(total_ei, is_mfj, qc_bucket, tax_year=inp.tax_year)
        if ei_credit == 0.0:
            return EicResult(False, 0.0, qc_count, investment_income, total_ei, True, True, "EIC table returned $0")

        # Part 6 comparison with AGI
        no_child_low = t_low.get("no_child", [10_860.0, 18_140.0])
        with_child_low = t_low.get("with_child", [23_890.0, 31_160.0])
        pair_low = no_child_low if qc_bucket == 0 else with_child_low
        threshold_low = float(pair_low[1] if is_mfj else pair_low[0])
        if agi_11b == total_ei or agi_11b < threshold_low:
            final_credit = ei_credit
        else:
            agi_credit = lookup_eic_table(agi_11b, is_mfj, qc_bucket, tax_year=inp.tax_year)
            final_credit = min(ei_credit, agi_credit)
        return EicResult(final_credit > 0, final_credit, qc_count, investment_income, total_ei, True, False)

    # Worksheet A
    if step5_ei <= 0.0:
        return EicResult(False, 0.0, qc_count, investment_income, step5_ei, False, False, "Earned income <= 0")
    if step5_ei >= agi_limit:
        return EicResult(False, 0.0, qc_count, investment_income, step5_ei, False, False, "Earned income >= EIC limit")

    ei_credit = lookup_eic_table(step5_ei, is_mfj, qc_bucket, tax_year=inp.tax_year)
    if ei_credit == 0.0:
        return EicResult(False, 0.0, qc_count, investment_income, step5_ei, False, True, "EIC table returned $0")

    no_child_low = t_low.get("no_child", [10_860.0, 18_140.0])
    with_child_low = t_low.get("with_child", [23_890.0, 31_160.0])
    pair_low = no_child_low if qc_bucket == 0 else with_child_low
    threshold_low = float(pair_low[1] if is_mfj else pair_low[0])
    if agi_11b == step5_ei or agi_11b < threshold_low:
        final_credit = ei_credit
    else:
        agi_credit = lookup_eic_table(agi_11b, is_mfj, qc_bucket, tax_year=inp.tax_year)
        final_credit = min(ei_credit, agi_credit)

    return EicResult(final_credit > 0, final_credit, qc_count, investment_income, step5_ei, False, False)
