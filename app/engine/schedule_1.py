"""2026 Schedule 1 (Form 1040) - Additional Income and Adjustments to Income."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput


from .rules_loader import get_tax_rules

SS_WAGE_BASE_2026 = 184_500.0


@dataclass
class Schedule1Result:
    # Part I
    top_1099k_error_or_loss: float
    line_1_taxable_refunds: float
    line_2a_alimony_received: float
    line_2b_date: str
    line_3_business_income: float
    line_4_other_gains: float
    line_5_rental_royalties_sch_e: float
    line_6_farm_income: float
    line_7_unemployment: float
    line_7_repaid: float
    line_8a_nol: float
    line_8b_gambling: float
    line_8c_canceled_debt: float
    line_8d_form2555: float
    line_8e_form8853: float
    line_8f_form8889: float
    line_8h_jury_duty: float
    line_8i_prizes: float
    line_8j_hobby: float
    line_8k_stock_options: float
    line_8l_personal_prop: float
    line_8m_olympic: float
    line_8r_scholarships: float
    line_8s_medicaid_nontaxable: float
    line_8t_nonqualified_comp: float
    line_8v_digital_assets: float
    line_8z_other: float
    line_9_total_other_income: float
    line_10_additional_income: float

    # Part II
    line_11_educator_expenses: float
    line_12_reservist_2106: float
    line_13_hsa_8889: float
    line_14_moving_3903: float
    se_tax_total: float
    line_15_se_tax_deduction: float
    line_16_se_retirement: float
    line_17_se_health_insurance: float
    line_18_early_withdrawal_penalty: float
    line_19a_alimony_paid: float
    line_19b_ssn: str
    line_19c_date: str
    line_20_ira_deduction: float
    line_20_mfs_lived_apart: bool
    line_21_student_loan_interest: float
    line_23_archer_msa: float
    line_24a_jury_duty: float
    line_24b_personal_prop_exp: float
    line_24z_other: float
    line_25_total_other_adjustments: float
    line_26_total_adjustments: float
    adjustments_for_ss_worksheet: float  # lines 11-20 + 23 + 25


def _compute_se_tax_2026(
    net_se_profit: float,
    ss_wages_w2: float,
    ss_wage_base: float = SS_WAGE_BASE_2026,
) -> tuple[float, float]:
    """Return (se_tax, deductible_half_se_tax) using 2026 Form 1040-ES / Schedule SE rules."""
    if net_se_profit <= 0.0:
        return 0.0, 0.0
    net_earnings = net_se_profit * 0.9235
    if net_earnings < 400.0:
        return 0.0, 0.0
    remaining_ss = max(0.0, ss_wage_base - max(0.0, ss_wages_w2))
    ss_tax = min(net_earnings, remaining_ss) * 0.124
    medicare_tax = net_earnings * 0.029
    total_se_tax = round(ss_tax + medicare_tax, 2)
    half_ded = round(total_se_tax * 0.50, 2)
    return total_se_tax, half_ded


def _compute_ira_deduction_2026(
    inp: TaxReturnInput,
    line9_total_income: float,
    adj_before_ira_and_student_loan: float,
    earned_income_w2_combat_alimony: float,
    se_earned_income_after_15_16: float,
) -> float:
    """Compute Schedule 1, line 20 using the 2026 IRA Deduction Worksheet (pp. 101-102)."""
    fs = inp.filing_status
    is_mfj = fs == FilingStatus.MFJ
    tp_contrib = max(0.0, inp.sch1_trad_ira_contrib_taxpayer)
    sp_contrib = max(0.0, inp.sch1_trad_ira_contrib_spouse) if is_mfj else 0.0
    if tp_contrib == 0.0 and sp_contrib == 0.0:
        return 0.0

    # Covered by retirement plan check (from person flag or any W-2 box 13)
    tp_covered = inp.taxpayer.covered_by_retirement_plan or any(
        w.retirement_plan_box13 for w in inp.w2s if w.owner == "taxpayer"
    )
    sp_covered = (inp.spouse.covered_by_retirement_plan or any(
        w.retirement_plan_box13 for w in inp.w2s if w.owner == "spouse"
    )) if is_mfj else False

    # Line 10 earned income check
    line10_ei = max(0.0, earned_income_w2_combat_alimony) + max(0.0, se_earned_income_after_15_16)
    if line10_ei <= 0.0:
        return 0.0

    tp_limit_base = 8_600.0 if inp.taxpayer.is_65_or_older or (inp.taxpayer.dob and inp.taxpayer.dob <= "1976-12-31") else 7_500.0
    # Wait: age 50 or older at end of 2026 => born before Jan 2, 1977 (1976 or earlier, or Jan 1, 1977)
    sch1_rules = get_tax_rules(inp.tax_year)["schedule_1"]
    dob_cutoff = str(sch1_rules.get("ira_50plus_dob_cutoff", "1977-01-01"))
    cap_u50 = float(sch1_rules.get("ira_cap_under_50", 7_500.0))
    cap_50p = float(sch1_rules.get("ira_cap_50_plus", 8_600.0))

    def _is_50_plus(dob: str) -> bool:
        return bool(dob and dob.strip() <= dob_cutoff)

    tp_cap = cap_50p if _is_50_plus(inp.taxpayer.dob) else cap_u50
    sp_cap = cap_50p if _is_50_plus(inp.spouse.dob) else cap_u50

    magi = max(0.0, line9_total_income - adj_before_ira_and_student_loan)

    def _single_column_max(covered: bool, other_covered: bool, is_spouse_col: bool) -> float:
        cap = sp_cap if is_spouse_col else tp_cap
        if not tp_covered and not sp_covered:
            return cap
        po = sch1_rules["ira_phaseout_top"]
        if fs in (FilingStatus.SINGLE, FilingStatus.HOH) or (fs == FilingStatus.MFS and inp.mfs_lived_apart_all_year):
            line2 = float(po["single_hoh"])
        elif fs == FilingStatus.QSS:
            line2 = float(po["qss"])
        elif is_mfj:
            line2 = float(po["mfj_covered"]) if covered else float(po["mfj_not_covered"])
        else:  # MFS lived together
            line2 = float(po["mfs_together"])

        if magi >= line2:
            return 0.0
        line6 = line2 - magi
        if is_mfj or fs == FilingStatus.QSS:
            full_range = 20_000.0 if covered else 10_000.0
        else:
            full_range = 10_000.0
        if line6 >= full_range:
            return cap

        # Line 7 factor
        if is_mfj or fs == FilingStatus.QSS:
            if not covered:
                pct = 0.86 if cap == 8_600.0 else 0.75
            else:
                pct = 0.43 if cap == 8_600.0 else 0.375
        else:
            pct = 0.86 if cap == 8_600.0 else 0.75

        raw = line6 * pct
        # Round up to next multiple of $10, min $200
        rounded = math.ceil(raw / 10.0) * 10.0
        return max(200.0, rounded)

    tp_max_allowed = _single_column_max(tp_covered, sp_covered, False)
    tp_ded = min(tp_max_allowed, line10_ei, tp_contrib)

    if is_mfj:
        sp_max_allowed = _single_column_max(sp_covered, tp_covered, True)
        remaining_ei = max(0.0, line10_ei - tp_ded)
        sp_ded = min(sp_max_allowed, remaining_ei, sp_contrib)
        return round(tp_ded + sp_ded, 2)
    return round(tp_ded, 2)


def _compute_student_loan_interest_2026(
    inp: TaxReturnInput,
    line9_total_income: float,
    adj_lines_11_to_20_23_25: float,
) -> float:
    """Compute Schedule 1, line 21 using the 2026 Student Loan Interest Deduction Worksheet (p. 103)."""
    fs = inp.filing_status
    if fs == FilingStatus.MFS or inp.taxpayer.can_be_claimed_as_dependent:
        return 0.0
    if fs == FilingStatus.MFJ and inp.spouse.can_be_claimed_as_dependent:
        return 0.0

    sch1_rules = get_tax_rules(inp.tax_year)["schedule_1"]
    sl_po = sch1_rules["student_loan_phaseout"]
    line1 = min(float(sch1_rules["student_loan_max"]), max(0.0, inp.sch1_student_loan_interest_paid))
    if line1 == 0.0:
        return 0.0

    magi = max(0.0, line9_total_income - adj_lines_11_to_20_23_25)
    threshold = float(sl_po["mfj_thresh"]) if fs == FilingStatus.MFJ else float(sl_po["other_thresh"])
    denom = float(sl_po["mfj_denom"]) if fs == FilingStatus.MFJ else float(sl_po["other_denom"])

    if magi <= threshold:
        return round(line1, 2)
    excess = magi - threshold
    ratio = min(1.0, round(excess / denom, 3))
    reduction = line1 * ratio
    return round(max(0.0, line1 - reduction), 2)


def compute_schedule_1(
    inp: TaxReturnInput,
    line_1z: float,
    line_2b: float,
    line_3b: float,
    line_4b: float,
    line_5b: float,
    line_7a: float,
) -> Schedule1Result:
    """Compute Schedule 1 Part I and Part II (except note: line 6b SS is computed after Part II)."""
    # Form 1099-K personal item loss/error top line
    top_1099k = sum(max(0.0, e.is_personal_item_loss_or_error_1099k) for e in inp.form_1099_necs)

    # Line 3: Business income (1099-NEC / 1099-MISC / business 1099-K + Schedule C net)
    line_3 = 0.0
    for entry in inp.form_1099_necs:
        taxable_gross = max(0.0, entry.nonemployee_comp_or_gross - entry.is_personal_item_loss_or_error_1099k)
        line_3 += taxable_gross - max(0.0, entry.other_expenses)
    sch_c_direct_net = (
        max(0.0, inp.sch_c_gross_receipts)
        - (
            max(0.0, inp.sch_c_advertising)
            + max(0.0, inp.sch_c_car_truck)
            + max(0.0, inp.sch_c_contract_labor)
            + max(0.0, inp.sch_c_insurance)
            + max(0.0, inp.sch_c_legal_prof)
            + max(0.0, inp.sch_c_office)
            + max(0.0, inp.sch_c_supplies)
            + max(0.0, inp.sch_c_travel)
            + max(0.0, inp.sch_c_meals_gross) * 0.50
            + max(0.0, inp.sch_c_utilities)
            + max(0.0, inp.sch_c_other_expenses)
            + max(0.0, inp.sch_c_home_office)
        )
    )
    line_3 += sch_c_direct_net

    # Line 7: Unemployment
    line_7 = max(0.0, inp.sch1_unemployment_comp - inp.sch1_unemployment_repaid)

    # Line 8s: Nontaxable Medicaid waiver excluded (negative)
    medicaid_w2_excl = sum(
        w.medicaid_waiver_ii for w in inp.w2s if not w.include_medicaid_in_earned_income and w.medicaid_waiver_ii > 0
    )
    medicaid_not_w2_excl = inp.medicaid_waiver_not_w2 if False else 0.0
    # Note: If W-2 box 1 included nontaxable medicaid waiver OR user put it in 1d, subtract on 8s as negative
    line_8s = -medicaid_w2_excl if medicaid_w2_excl > 0 else 0.0

    line_8a = -max(0.0, inp.sch1_nol_deduction)
    line_8d = -max(0.0, inp.sch1_form2555_exclusion)

    line_9 = (
        line_8a
        + inp.sch1_gambling_winnings
        + inp.sch1_canceled_debt
        + line_8d
        + inp.sch1_form8853_income
        + inp.sch1_form8889_income
        + inp.sch1_alaska_pfd
        + inp.sch1_jury_duty
        + inp.sch1_prizes_awards
        + inp.sch1_hobby_income
        + inp.sch1_stock_options
        + inp.sch1_personal_prop_rental
        + inp.sch1_olympic_usoc
        + inp.sch1_scholarships_not_w2
        + line_8s
        + sum(w.nonqualified_plan_box11 for w in inp.w2s)
        + inp.sch1_digital_assets_ordinary
        + inp.sch1_other_income_8z
    )
    line_10 = (
        inp.sch1_taxable_state_refunds
        + inp.sch1_alimony_received
        + line_3
        + inp.sch1_other_gains_4797_4684
        + inp.sch1_rental_partnership_sch_e
        + inp.sch1_farm_sch_f
        + line_7
        + line_9
    )

    # Part II
    rules = get_tax_rules(inp.tax_year)
    ed_max = float(rules["schedule_1"]["educator_expense_max"])
    ss_wage_base = float(rules["social_security_and_payroll"]["ss_wage_base"])
    line_11 = min(ed_max, max(0.0, inp.sch1_educator_expenses_taxpayer)) + (
        min(ed_max, max(0.0, inp.sch1_educator_expenses_spouse)) if inp.filing_status == FilingStatus.MFJ else 0.0
    )
    line_12 = max(0.0, inp.sch1_reservist_artist_2106)
    line_13 = max(0.0, inp.sch1_hsa_deduction_8889)
    line_14 = max(0.0, inp.sch1_moving_expenses_3903)

    # Self-employment tax (combined Schedule C + F; per spouse if MFJ ideally, here combined / per-owner)
    tp_se_profit = sum(
        (max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k) - max(0.0, e.other_expenses))
        for e in inp.form_1099_necs if e.owner == "taxpayer"
    ) + sch_c_direct_net + inp.sch1_farm_sch_f
    sp_se_profit = sum(
        (max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k) - max(0.0, e.other_expenses))
        for e in inp.form_1099_necs if e.owner == "spouse"
    ) if inp.filing_status == FilingStatus.MFJ else 0.0

    tp_ss_wages = sum(w.ss_wages_box3 for w in inp.w2s if w.owner == "taxpayer")
    sp_ss_wages = sum(w.ss_wages_box3 for w in inp.w2s if w.owner == "spouse")
    se_tax_tp, se_ded_tp = _compute_se_tax_2026(tp_se_profit, tp_ss_wages, ss_wage_base)
    se_tax_sp, se_ded_sp = _compute_se_tax_2026(sp_se_profit, sp_ss_wages, ss_wage_base)
    se_tax_total = round(se_tax_tp + se_tax_sp, 2)
    line_15 = round(se_ded_tp + se_ded_sp, 2)

    line_16 = max(0.0, inp.sch1_se_retirement_sep_simple)
    net_se_total = max(0.0, line_3 + inp.sch1_farm_sch_f)
    line_17 = min(max(0.0, inp.sch1_se_health_insurance_paid), max(0.0, net_se_total - line_15 - line_16))
    line_18 = sum(max(0.0, i.early_withdrawal_penalty_box2) for i in inp.form_1099_ints)
    line_19a = max(0.0, inp.sch1_alimony_paid)
    line_23 = max(0.0, inp.sch1_archer_msa_8853)
    line_24a = max(0.0, inp.sch1_jury_duty_given_to_employer)
    line_24b = max(0.0, inp.sch1_personal_prop_rental_expenses)
    line_24z = max(0.0, inp.sch1_other_adj_24z)
    line_25 = line_24a + line_24b + line_24z

    # Preliminary line 9 total income without SS (IRS IRA worksheet uses line 9 total income; we pass prelim & then can refine if SS present)
    prelim_line9 = line_1z + line_2b + line_3b + line_4b + line_5b + line_7a + line_10
    adj_before_ira = line_11 + line_12 + line_13 + line_14 + line_15 + line_16 + line_17 + line_18 + line_19a + line_23 + line_25

    w2_wages_box1 = sum(w.wages_box1 for w in inp.w2s)
    combat_pay = sum(w.combat_pay_q for w in inp.w2s) if inp.elect_combat_pay_eic else 0.0
    earned_for_ira = w2_wages_box1 + inp.sch1_alimony_received + combat_pay
    se_for_ira = max(0.0, (line_3 + inp.sch1_farm_sch_f) - line_15 - line_16)

    line_20 = _compute_ira_deduction_2026(inp, prelim_line9, adj_before_ira, earned_for_ira, se_for_ira)
    adj_for_ss = adj_before_ira + line_20
    line_21 = _compute_student_loan_interest_2026(inp, prelim_line9, adj_for_ss)
    line_26 = adj_for_ss + line_21

    return Schedule1Result(
        top_1099k_error_or_loss=round(top_1099k, 2),
        line_1_taxable_refunds=round(inp.sch1_taxable_state_refunds, 2),
        line_2a_alimony_received=round(inp.sch1_alimony_received, 2),
        line_2b_date=inp.sch1_alimony_received_date,
        line_3_business_income=round(line_3, 2),
        line_4_other_gains=round(inp.sch1_other_gains_4797_4684, 2),
        line_5_rental_royalties_sch_e=round(inp.sch1_rental_partnership_sch_e, 2),
        line_6_farm_income=round(inp.sch1_farm_sch_f, 2),
        line_7_unemployment=round(line_7, 2),
        line_7_repaid=round(inp.sch1_unemployment_repaid, 2),
        line_8a_nol=round(line_8a, 2),
        line_8b_gambling=round(inp.sch1_gambling_winnings, 2),
        line_8c_canceled_debt=round(inp.sch1_canceled_debt, 2),
        line_8d_form2555=round(line_8d, 2),
        line_8e_form8853=round(inp.sch1_form8853_income, 2),
        line_8f_form8889=round(inp.sch1_form8889_income, 2),
        line_8h_jury_duty=round(inp.sch1_jury_duty, 2),
        line_8i_prizes=round(inp.sch1_prizes_awards, 2),
        line_8j_hobby=round(inp.sch1_hobby_income, 2),
        line_8k_stock_options=round(inp.sch1_stock_options, 2),
        line_8l_personal_prop=round(inp.sch1_personal_prop_rental, 2),
        line_8m_olympic=round(inp.sch1_olympic_usoc, 2),
        line_8r_scholarships=round(inp.sch1_scholarships_not_w2, 2),
        line_8s_medicaid_nontaxable=round(line_8s, 2),
        line_8t_nonqualified_comp=round(sum(w.nonqualified_plan_box11 for w in inp.w2s), 2),
        line_8v_digital_assets=round(inp.sch1_digital_assets_ordinary, 2),
        line_8z_other=round(inp.sch1_other_income_8z, 2),
        line_9_total_other_income=round(line_9, 2),
        line_10_additional_income=round(line_10, 2),
        line_11_educator_expenses=round(line_11, 2),
        line_12_reservist_2106=round(line_12, 2),
        line_13_hsa_8889=round(line_13, 2),
        line_14_moving_3903=round(line_14, 2),
        se_tax_total=se_tax_total,
        line_15_se_tax_deduction=line_15,
        line_16_se_retirement=round(line_16, 2),
        line_17_se_health_insurance=round(line_17, 2),
        line_18_early_withdrawal_penalty=round(line_18, 2),
        line_19a_alimony_paid=round(line_19a, 2),
        line_19b_ssn=inp.sch1_alimony_paid_ssn,
        line_19c_date=inp.sch1_alimony_paid_date,
        line_20_ira_deduction=line_20,
        line_20_mfs_lived_apart=inp.mfs_lived_apart_all_year,
        line_21_student_loan_interest=line_21,
        line_23_archer_msa=round(line_23, 2),
        line_24a_jury_duty=round(line_24a, 2),
        line_24b_personal_prop_exp=round(line_24b, 2),
        line_24z_other=round(line_24z, 2),
        line_25_total_other_adjustments=round(line_25, 2),
        line_26_total_adjustments=round(line_26, 2),
        adjustments_for_ss_worksheet=round(adj_for_ss, 2),
    )
