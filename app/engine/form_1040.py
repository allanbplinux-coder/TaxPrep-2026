"""2026 Form 1040 (U.S. Individual Income Tax Return) Complete Orchestrator."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .capital_gains import compute_qualified_dividends_and_cap_gain_tax
from .eic import EicResult, compute_2026_eic
from .form_8962 import Form8962Result, compute_form_8962
from .models import (
    DependentInfo,
    FilingStatus,
    TaxReturnInput,
    age_at_end_of_year,
    round_irs,
)
from .rules_loader import get_tax_rules
from .schedule_1 import Schedule1Result, compute_schedule_1
from .schedule_1a import Schedule1AResult, compute_schedule_1a
from .schedule_2 import Schedule2Result, compute_schedule_2
from .schedule_3 import Schedule3Result, compute_schedule_3
from .schedule_a import ScheduleAResult, compute_schedule_a
from .schedule_c_se_d import (
    ScheduleCResult,
    ScheduleDResult,
    ScheduleSEResult,
    compute_schedule_c,
    compute_schedule_d,
    compute_schedule_se,
)
from .schedules_extra import (
    Schedule3AResult,
    Schedule8812Result,
    ScheduleBResult,
    compute_schedule_3a,
    compute_schedule_b,
)
from .social_security import compute_taxable_social_security
from .standard_deduction import StandardDeductionResult, compute_deduction_12e_and_12f
from .tables_2026 import lookup_tax_table_or_worksheet


@dataclass
class Form1040Result:
    # Page 1 Income Lines (1a - 11a)
    line_1a_w2_wages: float
    line_1b_household_wages: float
    line_1c_unreported_tips: float
    line_1d_medicaid_waiver: float
    line_1e_dep_care: float
    line_1f_adoption: float
    line_1g_form8919: float
    line_1h_other_earned: float
    line_1i_combat_pay_elected: float
    line_1z_total_wages: float

    line_2a_tax_exempt_interest: float
    line_2b_taxable_interest: float
    line_3a_qualified_dividends: float
    line_3b_ordinary_dividends: float
    line_4a_ira_gross: float
    line_4b_ira_taxable: float
    line_4c_flags: dict[str, bool]
    line_5a_pension_gross: float
    line_5b_pension_taxable: float
    line_5c_flags: dict[str, bool]
    line_6a_ss_gross: float
    line_6b_ss_taxable: float
    line_6c_lump_sum_election: bool
    line_7a_cap_gain_or_loss: float
    line_7b_sch_d_not_required: bool
    line_8_additional_income: float
    line_9_total_income: float
    line_10_adjustments: float
    line_11a_agi: float

    # Page 2 Tax & Credits Lines (11b - 24c)
    line_11b_agi: float
    std_ded_detail: StandardDeductionResult
    line_12e_deduction: float
    line_12f_non_itemizer_charity: float
    line_13a_sch1a_deductions: float
    line_13b_qbi_deduction: float
    line_14_total_deductions: float
    line_15_taxable_income: float
    line_16_tax: float
    used_cap_gain_worksheet: bool
    line_17_sch2_part1: float
    line_18_tax_plus_additions: float
    line_19_ctc_odc: float
    line_20_sch3_part1: float
    line_21_total_nonrefundable_credits: float
    line_22_tax_after_credits: float
    line_23_sch2_part2: float
    line_24a_total_tax: float
    line_24b_form1062: float
    line_24c_total_tax_with_1062: float

    # Payments & Refundable Credits (25a - 38)
    line_25a_w2_withholding: float
    line_25b_1099_withholding: float
    line_25c_other_withholding: float
    line_25d_total_withholding: float
    line_26_estimated_payments: float
    line_27a_eic: float
    line_27c_no_eic: bool
    line_28_actc: float
    line_29_aotc: float
    line_30_adoption_refundable: float
    line_31_sch3_part2: float
    line_32a_total_other_payments: float
    line_32b_sch3a_disallowed: float
    line_32c_net_other_payments: float
    line_33_total_payments: float

    # Refund / Amount You Owe
    line_34_overpaid: float
    line_35a_refund: float
    line_36_applied_2027: float
    line_37_amount_owed: float
    line_38_estimated_penalty: float

    # Attached Schedule Results & Diagnostics
    form_8962: Form8962Result
    schedule_a: ScheduleAResult
    schedule_1: Schedule1Result
    schedule_1a: Schedule1AResult
    schedule_2: Schedule2Result
    schedule_3: Schedule3Result
    schedule_c: ScheduleCResult
    schedule_se: ScheduleSEResult
    schedule_d: ScheduleDResult
    schedule_8812: Schedule8812Result
    schedule_b: ScheduleBResult
    schedule_3a: Schedule3AResult
    eic_detail: EicResult
    dependent_summary: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)
    effective_tax_rate_pct: float = 0.0
    marginal_tax_bracket_pct: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _qualifies_for_ctc_child(dep: DependentInfo, tax_year: int = 2026) -> bool:
    """Evaluate Child Tax Credit qualifying child flags or attributes for the tax year."""
    if dep.qualifies_ctc:
        return True
    age = age_at_end_of_year(dep.dob, tax_year)
    return bool(
        age is not None
        and age < 17
        and dep.has_valid_ssn
        and dep.is_us_citizen_national_resident
        and dep.lived_with_taxpayer_more_than_half_2026
    )


def _qualifies_for_odc(dep: DependentInfo, is_ctc: bool) -> bool:
    if is_ctc:
        return False
    if dep.qualifies_odc:
        return True
    return bool(dep.is_us_citizen_national_resident)


def _compute_ctc_odc_actc(
    inp: TaxReturnInput,
    agi_11b: float,
    line_18_tax: float,
    sch3_line8: float,
    earned_income_for_actc: float,
    combat_pay_18b: float,
    payroll_withheld_21: float,
    se_payroll_22: float,
    eic_excess_ss_24: float,
) -> tuple[float, float, list[dict[str, Any]], Schedule8812Result]:
    """Compute 2026 Schedule 8812 (CTC/ODC line 19 and ACTC line 28, Part I, II-A, II-B)."""
    dep_rows: list[dict[str, Any]] = []
    ctc_count = 0
    odc_count = 0

    for idx, dep in enumerate(inp.dependents):
        is_ctc = _qualifies_for_ctc_child(dep, inp.tax_year)
        is_odc = _qualifies_for_odc(dep, is_ctc)
        # Note: Form 1040 requires taxpayer (or at least one spouse if MFJ) to have work-authorized SSN for CTC
        parent_has_ssn = inp.taxpayer.has_valid_ssn or (
            inp.filing_status == FilingStatus.MFJ and inp.spouse.has_valid_ssn
        )
        if is_ctc and not parent_has_ssn:
            is_ctc = False
            is_odc = dep.is_us_citizen_national_resident
        if is_ctc:
            ctc_count += 1
        elif is_odc:
            odc_count += 1
        dep_rows.append(
            {
                "index": idx + 1,
                "name": f"{dep.first_name} {dep.full_last_name}".strip(),
                "relationship": dep.relationship,
                "age_2026": age_at_end_of_year(dep.dob, inp.tax_year),
                "ctc": is_ctc,
                "odc": is_odc,
            }
        )

    credits_rules = get_tax_rules(inp.tax_year)["credits"]
    gross_ctc = round(ctc_count * float(credits_rules["ctc_amount"]), 2)
    gross_odc = round(odc_count * float(credits_rules["odc_amount"]), 2)
    total_gross = round(gross_ctc + gross_odc, 2)

    l2a = round(max(0.0, inp.sch1_excluded_puerto_rico_income), 2)
    l2b = round(max(0.0, inp.sch1_form2555_exclusion) + max(0.0, inp.sch1_form2555_housing_excl), 2)
    l2c = round(max(0.0, inp.sch1_form4563_exclusion), 2)
    l2d = round(l2a + l2b + l2c, 2)
    magi = round(agi_11b + l2d, 2)

    threshold = float(credits_rules["ctc_phaseout_threshold"]["mfj" if inp.filing_status == FilingStatus.MFJ else "other"])
    excess_rounded = 0.0
    reduction = 0.0
    if magi > threshold:
        excess_rounded = math.ceil((magi - threshold) / 1_000.0) * 1_000.0
        reduction = round(excess_rounded * 0.05, 2)

    l12_yes = total_gross > reduction
    allowed_before_tax_limit = round(max(0.0, total_gross - reduction), 2)
    nonref_limit = round(max(0.0, line_18_tax - sch3_line8), 2)
    computed_line_19 = round(min(allowed_before_tax_limit, nonref_limit), 2)

    line_19 = (
        round(max(0.0, inp.ctc_odc_line19_override), 2)
        if inp.ctc_odc_line19_override is not None
        else computed_line_19
    )

    # Part II-A & Part II-B: Additional Child Tax Credit
    has_part_ii = bool((ctc_count > 0) and (allowed_before_tax_limit > line_19) and (l2b == 0.0))
    l16a = round(max(0.0, allowed_before_tax_limit - line_19), 2)
    l16b = round(ctc_count * float(credits_rules["actc_max_per_child"]), 2)
    l17 = round(min(l16a, l16b), 2) if has_part_ii else 0.0
    l19_yes = earned_income_for_actc > float(credits_rules["actc_earned_floor"])
    l19_excess = round(max(0.0, earned_income_for_actc - float(credits_rules["actc_earned_floor"])), 2) if l19_yes else 0.0
    l20_15pct = round(l19_excess * 0.15, 2)

    l21 = round(max(0.0, payroll_withheld_21), 2)
    l22 = round(max(0.0, se_payroll_22), 2)
    l23 = round(l21 + l22, 2)
    l24 = round(max(0.0, eic_excess_ss_24), 2)
    l25 = round(max(0.0, l23 - l24), 2)

    used_part_iib = bool(has_part_ii and (l16b >= 5_100.0) and (l20_15pct < l17))
    l26 = round(max(l20_15pct, l25), 2) if used_part_iib else l20_15pct

    if inp.actc_line28_override is not None:
        line_28 = round(max(0.0, inp.actc_line28_override), 2)
    elif not has_part_ii:
        line_28 = 0.0
    else:
        line_28 = round(min(l17, l26), 2)

    sch8812 = Schedule8812Result(
        has_schedule_8812=bool(ctc_count > 0 or odc_count > 0 or line_19 > 0 or line_28 > 0),
        line_1_agi=round(agi_11b, 2),
        line_2a_pr_excluded=l2a,
        line_2b_2555=l2b,
        line_2c_4563=l2c,
        line_2d_total_excl=l2d,
        line_3_magi=magi,
        line_4_ctc_children=ctc_count,
        line_5_ctc_gross=gross_ctc,
        line_6_other_dependents=odc_count,
        line_7_odc_gross=gross_odc,
        line_8_total_gross=total_gross,
        line_9_threshold=threshold,
        line_10_excess_rounded=excess_rounded,
        line_11_reduction=reduction,
        line_12_yes=l12_yes,
        line_12_allowed=allowed_before_tax_limit,
        line_13_credit_limit=nonref_limit,
        line_14_ctc_odc_to_1040_19=line_19,
        has_part_ii=has_part_ii,
        line_16a_remaining=l16a,
        line_16b_cap=l16b,
        line_17_smaller=l17,
        line_18a_earned_income=round(earned_income_for_actc, 2),
        line_18b_combat_pay=round(combat_pay_18b, 2),
        line_19_yes=l19_yes,
        line_19_excess_earned=l19_excess,
        line_20_15pct=l20_15pct,
        used_part_iib=used_part_iib,
        line_21_payroll_withheld=l21,
        line_22_se_payroll=l22,
        line_23_total_payroll=l23,
        line_24_eic_excess_ss=l24,
        line_25_net_payroll=l25,
        line_26_larger=l26,
        line_27_actc_to_1040_28=line_28,
    )
    return line_19, line_28, dep_rows, sch8812


def _compute_qbi_deduction(
    inp: TaxReturnInput,
    line_3_biz_income: float,
    line_15_se_ded: float,
    taxable_income_before_qbi: float,
    net_capital_gain: float,
) -> tuple[float, bool]:
    """Simplified 2026 Form 8995 QBI deduction (20% below threshold; returns (amount, needs_8995a))."""
    if inp.qbi_deduction_override is not None:
        return round(max(0.0, inp.qbi_deduction_override), 2), False

    qbi = inp.qualified_business_income_total
    if qbi == 0.0 and line_3_biz_income > 0.0:
        qbi = max(
            0.0,
            line_3_biz_income
            - line_15_se_ded
            - max(0.0, inp.sch1_se_retirement_sep_simple)
            - max(0.0, inp.sch1_se_health_insurance_paid),
        )
    if qbi <= 0.0 or taxable_income_before_qbi <= 0.0:
        return 0.0, False

    qbi_map = get_tax_rules(inp.tax_year)["credits"]["qbi_threshold"]
    thresh = float(qbi_map["mfj" if inp.filing_status == FilingStatus.MFJ else "other"])
    needs_8995a = taxable_income_before_qbi > thresh
    twenty_pct_qbi = qbi * 0.20
    taxable_income_cap = max(0.0, taxable_income_before_qbi - max(0.0, net_capital_gain)) * 0.20
    return round(min(twenty_pct_qbi, taxable_income_cap), 2), needs_8995a


def _estimate_marginal_rate(taxable_income: float, fs: FilingStatus, tax_year: int = 2026) -> float:
    if taxable_income <= 0:
        return 0.0
    from .tables_2026 import _get_rate_schedule_rows

    for over, not_over, _base, rate in _get_rate_schedule_rows(fs, tax_year):
        if taxable_income <= not_over:
            return rate * 100.0
    return 37.0


def calculate_return(inp: TaxReturnInput) -> Form1040Result:
    """Compute full 2026 Form 1040 + Schedules 1, 1-A, 2, 3, and EIC."""
    r_whole = inp.round_whole_dollars
    def rnd(val: float) -> float:
        return round_irs(val, r_whole)

    warnings: list[dict[str, str]] = []
    notes: list[dict[str, str]] = []

    rules = get_tax_rules(inp.tax_year)
    if rules.get("is_provisional"):
        warnings.append({
            "code": "PROVISIONAL_TAX_YEAR",
            "en": str(rules.get("status_note_en") or f"Tax year {inp.tax_year} uses provisional baseline rules until the IRS publishes final inflation adjustments."),
            "es": str(rules.get("status_note_es") or f"El año fiscal {inp.tax_year} usa reglas provisionales hasta que el IRS publique las cifras y formularios definitivos."),
        })

    # --- Lines 1a - 1z: Wages & Earned Income ---
    line_1a = rnd(sum(w.wages_box1 for w in inp.w2s))
    line_1b = rnd(inp.household_wages_not_w2)
    line_1c = rnd(inp.unreported_tips)
    line_1d = rnd(inp.medicaid_waiver_not_w2)
    line_1e = rnd(inp.taxable_dep_care_form2441)
    line_1f = rnd(inp.taxable_adoption_form8839)
    line_1g = rnd(inp.form_8919_wages)
    line_1h = rnd(inp.other_earned_income)
    total_combat_q = sum(w.combat_pay_q for w in inp.w2s)
    line_1i = rnd(total_combat_q) if inp.elect_combat_pay_eic and total_combat_q > 0 else 0.0
    line_1z = rnd(line_1a + line_1b + line_1c + line_1d + line_1e + line_1f + line_1g + line_1h)

    # --- Lines 2a - 5b: Interest, Dividends, IRA, Pensions ---
    line_2a = rnd(
        sum(i.tax_exempt_interest_box8 for i in inp.form_1099_ints)
        + sum(d.exempt_interest_dividends_box12 for d in inp.form_1099_divs)
    )
    gross_interest_2b = rnd(
        sum(i.interest_box1 + i.us_savings_bond_box3 for i in inp.form_1099_ints)
    )
    excluded_bonds_b = rnd(min(gross_interest_2b, max(0.0, inp.sch_b_excluded_savings_bond_interest)))
    line_2b = rnd(max(0.0, gross_interest_2b - excluded_bonds_b))
    line_3b = rnd(sum(d.ordinary_dividends_box1a for d in inp.form_1099_divs))
    line_3a = min(line_3b, rnd(sum(d.qualified_dividends_box1b for d in inp.form_1099_divs)))
    sch_b = compute_schedule_b(
        inp,
        gross_interest_2b=gross_interest_2b,
        excluded_bonds=excluded_bonds_b,
        net_interest_2b=line_2b,
        ordinary_dividends_3b=line_3b,
    )

    iras = [r for r in inp.form_1099_rs if r.is_ira]
    pensions = [r for r in inp.form_1099_rs if not r.is_ira]

    line_4a = rnd(sum(r.gross_distribution_box1 for r in iras))
    line_4b = rnd(
        sum(
            (r.gross_distribution_box1 if r.taxable_not_determined and not r.is_rollover and not r.is_qcd else r.taxable_amount_box2a)
            for r in iras
        )
    )
    line_4c = {
        "rollover": any(r.is_rollover for r in iras),
        "qcd": any(r.is_qcd for r in iras),
        "hfd": any(r.is_hfd for r in iras),
    }

    line_5a = rnd(sum(r.gross_distribution_box1 for r in pensions))
    line_5b = rnd(
        sum(
            (r.gross_distribution_box1 if r.taxable_not_determined and not r.is_rollover and not r.is_pso_exclusion else r.taxable_amount_box2a)
            for r in pensions
        )
    )
    line_5c = {
        "rollover": any(r.is_rollover for r in pensions),
        "pso": any(r.is_pso_exclusion for r in pensions),
    }

    # --- Line 7a / 7b: Capital Gain or Loss (Schedule D + 1099-B + 1099-DIV Box 2a) ---
    sch_c = compute_schedule_c(inp)
    sch_d = compute_schedule_d(inp)
    cap_gain_dist_2a = sum(d.capital_gain_dist_box2a for d in inp.form_1099_divs)
    cap_loss_floor = -1_500.0 if inp.filing_status == FilingStatus.MFS else -3_000.0
    if inp.form_1099_bs or inp.cap_loss_carryover_st != 0.0 or inp.cap_loss_carryover_lt != 0.0:
        line_7a = rnd(sch_d.line_21_allowable_to_1040)
        line_7b = False
    elif inp.capital_gain_or_loss_net != 0.0:
        line_7a = rnd(max(cap_loss_floor, inp.capital_gain_or_loss_net))
        line_7b = inp.schedule_d_not_required and cap_gain_dist_2a == inp.capital_gain_or_loss_net and line_7a >= 0
    else:
        line_7a = rnd(cap_gain_dist_2a)
        line_7b = inp.schedule_d_not_required

    # --- Schedule 1 Part I & Part II ---
    sch1 = compute_schedule_1(inp, line_1z, line_2b, line_3b, line_4b, line_5b, line_7a)
    sch_se = compute_schedule_se(inp, sch_c)
    line_8 = rnd(sch1.line_10_additional_income)
    line_10 = rnd(sch1.line_26_total_adjustments)

    # --- Line 6a / 6b: Social Security Benefits (uses lines 1z, 2a, 2b, 3b, 4b, 5b, 7a, 8 and Sch 1 adj) ---
    line_6a = rnd(inp.ssa_1099_box5_total)
    other_taxable_for_ss = line_1z + line_2b + line_3b + line_4b + line_5b + line_7a + line_8
    line_6b = rnd(
        compute_taxable_social_security(
            ssa_box5_total=line_6a,
            other_taxable_income_sum=other_taxable_for_ss,
            tax_exempt_interest_2a=line_2a,
            sch1_adjustments_sum=sch1.adjustments_for_ss_worksheet,
            filing_status=inp.filing_status,
            mfs_lived_apart_all_year=inp.mfs_lived_apart_all_year,
        )
    )

    line_9 = rnd(line_1z + line_2b + line_3b + line_4b + line_5b + line_6b + line_7a + line_8)
    line_11a = rnd(line_9 - line_10)
    line_11b = line_11a

    # --- Schedule 1-A (line 13a) ---
    sch1a = compute_schedule_1a(inp, agi_11b=line_11b, se_tax_deduction_line15=sch1.line_15_se_tax_deduction)
    line_13a = rnd(sch1a.line_44_total_additional_deductions)

    # --- Schedule A & Standard / Itemized Deduction (12e, 12f) ---
    earned_for_dep = line_1z + max(0.0, sch1.line_3_business_income) - sch1.line_15_se_tax_deduction
    sch_a = compute_schedule_a(inp, agi_11b=line_11b, deductions_13a_13b=line_13a)
    std_ded = compute_deduction_12e_and_12f(
        inp,
        earned_for_dep,
        schedule_a_total=rnd(sch_a.line_18_total_itemized),
    )
    line_12e = rnd(std_ded.deduction_line_12e)
    line_12f = rnd(std_ded.charitable_non_itemizer_12f)

    # --- Line 13b: Qualified Business Income Deduction ---
    taxable_before_qbi = max(0.0, line_11b - (line_12e + line_12f + line_13a))
    net_cap_gain_for_qbi = line_3a + max(0.0, line_7a)
    qbi_val, needs_8995a = _compute_qbi_deduction(
        inp,
        line_3_biz_income=sch1.line_3_business_income,
        line_15_se_ded=sch1.line_15_se_tax_deduction,
        taxable_income_before_qbi=taxable_before_qbi,
        net_capital_gain=net_cap_gain_for_qbi,
    )
    line_13b = rnd(qbi_val)
    if line_13b > 0 and line_11b - line_13a > 384_350.0:
        sch_a = compute_schedule_a(inp, agi_11b=line_11b, deductions_13a_13b=line_13a + line_13b)
        std_ded = compute_deduction_12e_and_12f(
            inp,
            earned_for_dep,
            schedule_a_total=rnd(sch_a.line_18_total_itemized),
        )
        line_12e = rnd(std_ded.deduction_line_12e)
        line_12f = rnd(std_ded.charitable_non_itemizer_12f)
    if needs_8995a and inp.qbi_deduction_override is None:
        warnings.append({
            "code": "QBI_8995A",
            "en": "Taxable income exceeds the Form 8995 simplified threshold ($201,750 / $403,500 MFJ); Form 8995-A wage/UBIA limits may reduce QBI deduction.",
            "es": "El ingreso tributable supera el umbral simplificado del Formulario 8995 ($201,750 / $403,500 MFJ); los límites de Form 8995-A pueden reducir la deducción QBI.",
        })

    line_14 = rnd(line_12e + line_12f + line_13a + line_13b)
    line_15 = rnd(max(0.0, line_11b - line_14))

    # --- Line 16: Tax ---
    use_cap_gain_ws = (line_3a > 0.0) or (line_7a > 0.0) or (not line_7b and inp.schedule_d_line15_ltcg > 0 and inp.schedule_d_line16_net > 0)
    if use_cap_gain_ws and not inp.uses_schedule_d_tax_worksheet:
        line_16 = rnd(
            compute_qualified_dividends_and_cap_gain_tax(
                taxable_income_15=line_15,
                qualified_dividends_3a=line_3a,
                line_7a_cap_gain_or_loss=line_7a,
                filing_status=inp.filing_status,
                filing_schedule_d=not line_7b,
                sch_d_line15=sch_d.line_15_net_lt if (not line_7b and inp.schedule_d_line15_ltcg == 0.0) else inp.schedule_d_line15_ltcg,
                sch_d_line16=sch_d.line_16_combined if (not line_7b and inp.schedule_d_line16_net == 0.0) else inp.schedule_d_line16_net,
                tax_year=inp.tax_year,
            )
        )
    else:
        line_16 = rnd(lookup_tax_table_or_worksheet(line_15, inp.filing_status, tax_year=inp.tax_year))

    if inp.uses_schedule_d_tax_worksheet:
        warnings.append({
            "code": "SCH_D_TAX_WS",
            "en": "28% rate gain or unrecaptured section 1250 gain marked; verify tax using the Schedule D Tax Worksheet.",
            "es": "Se indicó ganancia al 28% o sección 1250 no recuperada; verifica el impuesto usando la hoja de trabajo del Schedule D.",
        })

    # --- Form 8962 (Premium Tax Credit from Form 1095-A) ---
    nontaxable_ss_for_8962 = max(0.0, line_6a - line_6b)
    f8962 = compute_form_8962(
        inp,
        agi_11b=line_11b,
        tax_exempt_interest_2a=line_2a,
        nontaxable_ss=nontaxable_ss_for_8962,
    )
    if f8962.has_1095a:
        if f8962.mfs_ineligible:
            warnings.append({
                "code": "F8962_MFS_INELIGIBLE",
                "en": "Form 8962: Married Filing Separately is generally ineligible for the Premium Tax Credit unless an exception applies; full APTC must be repaid.",
                "es": "Form 8962: Casado Declarando por Separado normalmente no califica al Crédito Prima Salud (PTC) salvo excepción; el adelanto APTC recibido debe reembolsarse.",
            })
        elif f8962.line_6_over_400_pct:
            warnings.append({
                "code": "F8962_OVER_400_FPL",
                "en": f"Form 8962 (2026): Household income is {f8962.line_5_fpl_pct}% of FPL (>400%). In 2026, excess APTC (${f8962.line_27_excess_aptc_to_sch2_1a:,.2f}) must be repaid in full (no repayment cap).",
                "es": f"Form 8962 (2026): Tu ingreso del hogar es {f8962.line_5_fpl_pct}% del FPL (>400%). En 2026 se elimina el tope de reembolso y debes devolver todo el exceso APTC (${f8962.line_27_excess_aptc_to_sch2_1a:,.2f}).",
            })
        elif f8962.line_27_excess_aptc_to_sch2_1a > 0:
            notes.append({
                "code": "F8962_EXCESS_APTC",
                "en": f"Form 8962 reconciled Form 1095-A ({f8962.line_5_fpl_pct}% FPL): ${f8962.line_27_excess_aptc_to_sch2_1a:,.2f} excess APTC flows to Schedule 2 line 1a.",
                "es": f"Form 8962 concilió tu Form 1095-A ({f8962.line_5_fpl_pct}% FPL): ${f8962.line_27_excess_aptc_to_sch2_1a:,.2f} de exceso APTC pasa a Schedule 2 línea 1a.",
            })
        elif f8962.line_26_net_ptc_to_sch3_9 > 0:
            notes.append({
                "code": "F8962_NET_PTC",
                "en": f"Form 8962 reconciled Form 1095-A ({f8962.line_5_fpl_pct}% FPL): ${f8962.line_26_net_ptc_to_sch3_9:,.2f} net Premium Tax Credit added to Schedule 3 line 9.",
                "es": f"Form 8962 concilió tu Form 1095-A ({f8962.line_5_fpl_pct}% FPL): ${f8962.line_26_net_ptc_to_sch3_9:,.2f} de crédito neto PTC agregado a Schedule 3 línea 9.",
            })

    # --- Schedule 2 (Part I & II) ---
    investment_income = max(0.0, line_2b + line_3b + max(0.0, line_7a) + max(0.0, inp.sch1_rental_partnership_sch_e))
    net_se_earnings = max(0.0, sch1.line_3_business_income + inp.sch1_farm_sch_f) * 0.9235
    sch2 = compute_schedule_2(
        inp,
        se_tax=sch1.se_tax_total,
        agi_11b=line_11b,
        investment_income_total=investment_income,
        net_se_earnings=net_se_earnings,
        ptc_excess_override=f8962.line_27_excess_aptc_to_sch2_1a if f8962.has_1095a else None,
    )
    line_17 = rnd(sch2.line_3_to_1040_line17)
    line_18 = rnd(line_16 + line_17)

    # --- Schedule 3 (Part I & II) ---
    sch3 = compute_schedule_3(
        inp,
        line_16_tax=line_16,
        sch2_line1a_excess_aptc=sch2.line_1a_excess_aptc,
        net_ptc_override=f8962.line_26_net_ptc_to_sch3_9 if f8962.has_1095a else None,
    )
    line_20 = rnd(sch3.line_8_to_1040_line20)

    # --- EIC (27a / 27c) --- (computed before Schedule 8812 Part II-B which references line 27a)
    stat_emp_wages = sum(w.wages_box1 for w in inp.w2s if w.statutory_employee_box13)
    eic_res = compute_2026_eic(
        inp=inp,
        agi_11b=line_11b,
        line_1z=line_1z,
        line_1i_combat=line_1i,
        line_2a=line_2a,
        line_2b=line_2b,
        line_3b=line_3b,
        line_7a=line_7a,
        nontaxable_medicaid_excluded_sch1_8s=sch1.line_8s_medicaid_nontaxable,
        se_net_profit_sch_c=sch1.line_3_business_income,
        se_tax_deduction_sch1_15=sch1.line_15_se_tax_deduction,
        statutory_employee_wages=stat_emp_wages,
    )
    line_27a = rnd(eic_res.credit)

    # --- Line 19 (CTC/ODC) & Line 28 (ACTC / Schedule 8812) ---
    earned_for_actc = max(0.0, line_1z + line_1i + max(0.0, sch1.line_3_business_income) - sch1.line_15_se_tax_deduction)
    payroll_21 = sum(max(0.0, w.ss_tax_box4) + max(0.0, w.medicare_tax_box6) for w in inp.w2s)
    se_payroll_22 = sch1.line_15_se_tax_deduction + sch2.line_16a_unreported_tip_tax
    eic_excess_ss_24 = line_27a + sch3.line_11_excess_ss_withheld
    line_19_raw, line_28_raw, dep_rows, sch8812 = _compute_ctc_odc_actc(
        inp,
        agi_11b=line_11b,
        line_18_tax=line_18,
        sch3_line8=line_20,
        earned_income_for_actc=earned_for_actc,
        combat_pay_18b=line_1i,
        payroll_withheld_21=payroll_21,
        se_payroll_22=se_payroll_22,
        eic_excess_ss_24=eic_excess_ss_24,
    )
    line_19 = rnd(line_19_raw)
    line_21 = rnd(line_19 + line_20)
    line_22 = rnd(max(0.0, line_18 - line_21))
    line_23 = rnd(sch2.line_21_to_1040_line23)
    line_24a = rnd(line_22 + line_23)
    line_24b = rnd(max(0.0, inp.form_1062_line15_installment))
    line_24c = rnd(line_24a + line_24b)

    # --- Payments & Withholding (25a - 25d, 26) ---
    line_25a = rnd(sum(w.fed_withheld_box2 for w in inp.w2s))
    line_25b = rnd(
        sum(i.fed_withheld_box4 for i in inp.form_1099_ints)
        + sum(d.fed_withheld_box4 for d in inp.form_1099_divs)
        + sum(r.fed_withheld_box4 for r in inp.form_1099_rs)
        + sum(n.fed_withheld for n in inp.form_1099_necs)
        + sum(b.fed_withheld_box4 for b in inp.form_1099_bs)
        + inp.ssa_fed_withheld
    )
    line_25c = rnd(max(0.0, inp.other_withholding_w2g_8959_k1))
    line_25d = rnd(line_25a + line_25b + line_25c)
    line_26 = rnd(max(0.0, inp.estimated_tax_payments_2026))

    line_28 = rnd(line_28_raw)
    line_29 = rnd(max(0.0, inp.aotc_refundable_line29))
    line_30 = rnd(max(0.0, inp.adoption_refundable_line30))
    line_31 = rnd(sch3.line_15_to_1040_line31)
    line_32a = rnd(line_27a + line_28 + line_29 + line_30 + line_31)

    # --- Schedule 3-A (PRWORA non-citizen/qualified-alien check on 27a, 28, 29, 30) ---
    tp_ok = inp.taxpayer.is_prwora_eligible
    sp_ok = inp.spouse.is_prwora_eligible if inp.filing_status == FilingStatus.MFJ else True
    sch3a = compute_schedule_3a(
        line_32a=line_32a,
        line_31=line_31,
        line_24a=line_24a,
        sch2_line_20=sch2.line_20_section_b_total,
        want_benefit=not inp.opt_out_federal_public_benefit_sch3a,
        prwora_eligible=bool(tp_ok and sp_ok),
        has_relevant_credits=bool(line_27a > 0 or line_28 > 0 or line_29 > 0 or line_30 > 0),
    )
    prwora_disallowed = rnd(sch3a.line_8_line_32b_disallowed)
    if prwora_disallowed > 0:
        warnings.append({
            "code": "SCH_3A_PRWORA",
            "en": f"Schedule 3-A adjustment (${prwora_disallowed:,.2f}) applied to line 32b due to PRWORA eligibility/opt-out.",
            "es": f"Se aplicó un ajuste del Schedule 3-A (${prwora_disallowed:,.2f}) en la línea 32b por elegibilidad PRWORA u opción de exclusión.",
        })

    line_32b = prwora_disallowed
    line_32c = rnd(max(0.0, line_32a - line_32b))
    line_33 = rnd(line_25d + line_26 + line_32c)

    # --- Refund or Amount Owed (34 - 38) ---
    if line_33 > line_24c:
        line_34 = rnd(line_33 - line_24c)
        line_36 = rnd(min(line_34, max(0.0, inp.apply_overpayment_to_2027)))
        line_35a = rnd(max(0.0, line_34 - line_36))
        line_37 = 0.0
    else:
        line_34 = 0.0
        line_35a = 0.0
        line_36 = 0.0
        line_37 = rnd(max(0.0, line_24c - line_33))

    line_38 = rnd(max(0.0, inp.estimated_tax_penalty_line38))

    # --- Helpful notes & sanity alerts ---
    if sch1a.line_44_total_additional_deductions > 0:
        notes.append({
            "code": "SCH_1A_APPLIED",
            "en": f"2026 Schedule 1-A reduced taxable income by ${sch1a.line_44_total_additional_deductions:,.2f} (Tips: ${sch1a.line_15_tips_deduction:,.0f}, Overtime: ${sch1a.line_27_overtime_deduction:,.0f}, Car Interest: ${sch1a.line_36_car_interest_deduction:,.0f}, Senior: ${sch1a.line_43_senior_deduction:,.0f}).",
            "es": f"El Schedule 1-A 2026 redujo el ingreso tributable en ${sch1a.line_44_total_additional_deductions:,.2f} (Propinas: ${sch1a.line_15_tips_deduction:,.0f}, Horas extra: ${sch1a.line_27_overtime_deduction:,.0f}, Interés auto: ${sch1a.line_36_car_interest_deduction:,.0f}, Adulto mayor: ${sch1a.line_43_senior_deduction:,.0f}).",
        })
    if sch_a.mortgage_principal_limited:
        warnings.append({
            "code": "SCH_A_MORTGAGE_LIMIT",
            "en": "Form 1098 mortgage principal exceeds the acquisition debt limit ($750,000 / $375,000 MFS; $1M pre-12/16/2017); Schedule A line 8a interest was prorated.",
            "es": "El saldo del préstamo hipotecario (Form 1098) supera el límite deducible ($750,000 / $375,000 MFS; $1M antes de 16/12/2017); se prorrateó la línea 8a del Schedule A.",
        })
    if sch_a.has_itemized_entries:
        if std_ded.is_itemizing:
            notes.append({
                "code": "SCH_A_SELECTED",
                "en": f"Itemizing on Schedule A (${line_12e:,.2f}) exceeds Standard Deduction (${std_ded.standard_deduction:,.2f}).",
                "es": f"Conviene detallar en Schedule A (${line_12e:,.2f}), supera la Deducción Estándar (${std_ded.standard_deduction:,.2f}).",
            })
        else:
            notes.append({
                "code": "STD_BEATS_SCH_A",
                "en": f"Standard Deduction (${std_ded.standard_deduction:,.2f}) beats your Schedule A itemized total (${sch_a.line_18_total_itemized:,.2f}), so Standard is applied.",
                "es": f"La Deducción Estándar (${std_ded.standard_deduction:,.2f}) supera tu total del Schedule A (${sch_a.line_18_total_itemized:,.2f}); se aplica la Estándar por ser mayor.",
            })
    if line_12f > 0:
        notes.append({
            "code": "CHARITY_12F",
            "en": f"2026 Non-itemizer cash charity deduction of ${line_12f:,.2f} claimed on line 12f.",
            "es": f"Deducción por donativos en efectivo para no detallantes de ${line_12f:,.2f} aplicada en la línea 12f.",
        })
    if sch_b.part3_required:
        notes.append({
            "code": "SCH_B_REQUIRED",
            "en": "Schedule B (Form 1040) applies because taxable interest/dividends exceed $1,500 or foreign accounts/trusts are marked.",
            "es": "Aplica el Schedule B (Form 1040) porque tus intereses/dividendos superan $1,500 o marcaste cuentas/fideicomisos extranjeros.",
        })
    if line_37 >= 1_000.0 and line_38 == 0.0:
        warnings.append({
            "code": "ESTIMATED_PENALTY_CHECK",
            "en": f"Balance due (${line_37:,.2f}) is $1,000 or more. Check Form 2210 or plan 2026/2027 quarterly estimated payments (Form 1040-ES) / W-4.",
            "es": f"El saldo a pagar (${line_37:,.2f}) es de $1,000 o más. Verifica si aplica Formulario 2210 o ajusta tus pagos estimados (1040-ES) / retención (W-4).",
        })
    has_routing = bool((inp.routing_number or "").strip())
    has_account = bool((inp.account_number or "").strip())
    has_acct_type = (inp.account_type or "").strip() in ("checking", "savings")
    if line_35a > 0 and (has_routing or has_account) and not (has_routing and has_account and has_acct_type):
        warnings.append({
            "code": "DIRECT_DEPOSIT_35C_CHECK",
            "en": "Direct Deposit (Lines 35b–35d): Complete Routing #, Account #, and choose Checking or Savings (35c) before exporting Form 1040.",
            "es": "Depósito Directo (Líneas 35b–35d): Completa Número de Ruta, Cuenta y marca Corriente (Checking) o Ahorros (Savings) en la casilla 35c antes de generar el Form 1040.",
        })

    eff_rate = round((line_24a / line_11b) * 100.0, 2) if line_11b > 0 else 0.0
    marg_rate = _estimate_marginal_rate(line_15, inp.filing_status, tax_year=inp.tax_year)

    return Form1040Result(
        line_1a_w2_wages=line_1a,
        line_1b_household_wages=line_1b,
        line_1c_unreported_tips=line_1c,
        line_1d_medicaid_waiver=line_1d,
        line_1e_dep_care=line_1e,
        line_1f_adoption=line_1f,
        line_1g_form8919=line_1g,
        line_1h_other_earned=line_1h,
        line_1i_combat_pay_elected=line_1i,
        line_1z_total_wages=line_1z,
        line_2a_tax_exempt_interest=line_2a,
        line_2b_taxable_interest=line_2b,
        line_3a_qualified_dividends=line_3a,
        line_3b_ordinary_dividends=line_3b,
        line_4a_ira_gross=line_4a,
        line_4b_ira_taxable=line_4b,
        line_4c_flags=line_4c,
        line_5a_pension_gross=line_5a,
        line_5b_pension_taxable=line_5b,
        line_5c_flags=line_5c,
        line_6a_ss_gross=line_6a,
        line_6b_ss_taxable=line_6b,
        line_6c_lump_sum_election=inp.ssa_lump_sum_election,
        line_7a_cap_gain_or_loss=line_7a,
        line_7b_sch_d_not_required=line_7b,
        line_8_additional_income=line_8,
        line_9_total_income=line_9,
        line_10_adjustments=line_10,
        line_11a_agi=line_11a,
        line_11b_agi=line_11b,
        std_ded_detail=std_ded,
        line_12e_deduction=line_12e,
        line_12f_non_itemizer_charity=line_12f,
        line_13a_sch1a_deductions=line_13a,
        line_13b_qbi_deduction=line_13b,
        line_14_total_deductions=line_14,
        line_15_taxable_income=line_15,
        line_16_tax=line_16,
        used_cap_gain_worksheet=use_cap_gain_ws,
        line_17_sch2_part1=line_17,
        line_18_tax_plus_additions=line_18,
        line_19_ctc_odc=line_19,
        line_20_sch3_part1=line_20,
        line_21_total_nonrefundable_credits=line_21,
        line_22_tax_after_credits=line_22,
        line_23_sch2_part2=line_23,
        line_24a_total_tax=line_24a,
        line_24b_form1062=line_24b,
        line_24c_total_tax_with_1062=line_24c,
        line_25a_w2_withholding=line_25a,
        line_25b_1099_withholding=line_25b,
        line_25c_other_withholding=line_25c,
        line_25d_total_withholding=line_25d,
        line_26_estimated_payments=line_26,
        line_27a_eic=line_27a,
        line_27c_no_eic=eic_res.check_line_27c,
        line_28_actc=line_28,
        line_29_aotc=line_29,
        line_30_adoption_refundable=line_30,
        line_31_sch3_part2=line_31,
        line_32a_total_other_payments=line_32a,
        line_32b_sch3a_disallowed=line_32b,
        line_32c_net_other_payments=line_32c,
        line_33_total_payments=line_33,
        line_34_overpaid=line_34,
        line_35a_refund=line_35a,
        line_36_applied_2027=line_36,
        line_37_amount_owed=line_37,
        line_38_estimated_penalty=line_38,
        form_8962=f8962,
        schedule_a=sch_a,
        schedule_1=sch1,
        schedule_1a=sch1a,
        schedule_2=sch2,
        schedule_3=sch3,
        schedule_c=sch_c,
        schedule_se=sch_se,
        schedule_d=sch_d,
        schedule_8812=sch8812,
        schedule_b=sch_b,
        schedule_3a=sch3a,
        eic_detail=eic_res,
        dependent_summary=dep_rows,
        warnings=warnings,
        notes=notes,
        effective_tax_rate_pct=eff_rate,
        marginal_tax_bracket_pct=marg_rate,
    )
