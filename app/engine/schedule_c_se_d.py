"""Schedule C (Business), Schedule SE (Self-Employment), and Schedule D (Capital Gains / 1099-B)."""
from __future__ import annotations

from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules


@dataclass
class ScheduleCResult:
    has_schedule_c: bool
    line_1_gross_receipts: float
    line_7_gross_income: float
    line_8_advertising: float
    line_9_car_truck: float
    line_11_contract_labor: float
    line_15_insurance: float
    line_17_legal_prof: float
    line_18_office: float
    line_22_supplies: float
    line_24a_travel: float
    line_24b_meals_deductible: float
    line_25_utilities: float
    line_27b_other_expenses: float
    line_28_total_expenses: float
    line_29_tentative_profit: float
    line_30_home_office: float
    line_31_net_profit_or_loss: float


@dataclass
class ScheduleSEResult:
    has_schedule_se: bool
    se_person_owner: str  # "taxpayer" | "spouse"
    line_2_net_profit: float
    line_3_combined: float
    line_4a_9235_pct: float
    line_6_total_se_earnings: float
    line_7_ss_wage_base: float
    line_8a_w2_ss_wages: float
    line_9_remaining_ss_base: float
    line_10_ss_tax: float
    line_11_medicare_tax: float
    line_12_total_se_tax: float
    line_13_half_deduction: float


@dataclass
class ScheduleDResult:
    has_schedule_d: bool
    st_reported_proceeds: float
    st_reported_basis: float
    st_reported_adj: float
    st_reported_gain: float
    st_unreported_proceeds: float
    st_unreported_basis: float
    st_unreported_adj: float
    st_unreported_gain: float
    line_6_st_carryover: float
    line_7_net_st: float
    lt_reported_proceeds: float
    lt_reported_basis: float
    lt_reported_adj: float
    lt_reported_gain: float
    lt_unreported_proceeds: float
    lt_unreported_basis: float
    lt_unreported_adj: float
    lt_unreported_gain: float
    line_13_cap_gain_dist: float
    line_14_lt_carryover: float
    line_15_net_lt: float
    line_16_combined: float
    line_21_allowable_to_1040: float


def compute_schedule_c(inp: TaxReturnInput) -> ScheduleCResult:
    """Compute IRS Schedule C summary combining 1099-NEC/MISC/K receipts and detailed business expenses."""
    nec_gross = sum(
        max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k)
        for e in inp.form_1099_necs
    )
    nec_other_exp = sum(max(0.0, e.other_expenses) for e in inp.form_1099_necs)

    direct_gross = max(0.0, inp.sch_c_gross_receipts)
    l1 = round(nec_gross + direct_gross, 2)

    l8 = round(max(0.0, inp.sch_c_advertising), 2)
    l9 = round(max(0.0, inp.sch_c_car_truck), 2)
    l11 = round(max(0.0, inp.sch_c_contract_labor), 2)
    l15 = round(max(0.0, inp.sch_c_insurance), 2)
    l17 = round(max(0.0, inp.sch_c_legal_prof), 2)
    l18 = round(max(0.0, inp.sch_c_office), 2)
    l22 = round(max(0.0, inp.sch_c_supplies), 2)
    l24a = round(max(0.0, inp.sch_c_travel), 2)
    l24b = round(max(0.0, inp.sch_c_meals_gross) * 0.50, 2)
    l25 = round(max(0.0, inp.sch_c_utilities), 2)
    l27b = round(max(0.0, inp.sch_c_other_expenses) + nec_other_exp, 2)
    l28 = round(l8 + l9 + l11 + l15 + l17 + l18 + l22 + l24a + l24b + l25 + l27b, 2)
    l29 = round(l1 - l28, 2)
    l30 = round(max(0.0, inp.sch_c_home_office), 2)
    l31 = round(l29 - l30, 2)

    has_c = bool(l1 > 0 or l28 > 0 or l30 > 0 or inp.sch_c_business_name.strip() or inp.sch_c_profession.strip())
    return ScheduleCResult(
        has_schedule_c=has_c,
        line_1_gross_receipts=l1,
        line_7_gross_income=l1,
        line_8_advertising=l8,
        line_9_car_truck=l9,
        line_11_contract_labor=l11,
        line_15_insurance=l15,
        line_17_legal_prof=l17,
        line_18_office=l18,
        line_22_supplies=l22,
        line_24a_travel=l24a,
        line_24b_meals_deductible=l24b,
        line_25_utilities=l25,
        line_27b_other_expenses=l27b,
        line_28_total_expenses=l28,
        line_29_tentative_profit=l29,
        line_30_home_office=l30,
        line_31_net_profit_or_loss=l31,
    )


def compute_schedule_se(inp: TaxReturnInput, sch_c: ScheduleCResult) -> ScheduleSEResult:
    """Compute IRS Schedule SE lines for primary SE earner (or spouse if only spouse has SE income)."""
    rules = get_tax_rules(inp.tax_year)
    ss_base = float(rules["social_security_and_payroll"]["ss_wage_base"])

    tp_nec = sum(
        (max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k) - max(0.0, e.other_expenses))
        for e in inp.form_1099_necs if e.owner == "taxpayer"
    )
    direct_sch_c_net = (
        max(0.0, inp.sch_c_gross_receipts)
        - (
            sch_c.line_8_advertising + sch_c.line_9_car_truck + sch_c.line_11_contract_labor
            + sch_c.line_15_insurance + sch_c.line_17_legal_prof + sch_c.line_18_office
            + sch_c.line_22_supplies + sch_c.line_24a_travel + sch_c.line_24b_meals_deductible
            + sch_c.line_25_utilities + max(0.0, inp.sch_c_other_expenses) + sch_c.line_30_home_office
        )
    )
    tp_net = tp_nec + direct_sch_c_net + inp.sch1_farm_sch_f
    sp_net = (
        sum(
            (max(0.0, e.nonemployee_comp_or_gross - e.is_personal_item_loss_or_error_1099k) - max(0.0, e.other_expenses))
            for e in inp.form_1099_necs if e.owner == "spouse"
        )
        if inp.filing_status == FilingStatus.MFJ
        else 0.0
    )

    owner = "spouse" if (tp_net * 0.9235 < 400.0 and sp_net * 0.9235 >= 400.0) else "taxpayer"
    net_profit = round(sp_net if owner == "spouse" else tp_net, 2)
    w2_ss = round(sum(w.ss_wages_box3 for w in inp.w2s if w.owner == owner), 2)

    se_earnings = round(net_profit * 0.9235, 2) if net_profit > 0 else 0.0
    has_se = se_earnings >= 400.0
    if not has_se:
        return ScheduleSEResult(
            has_schedule_se=False,
            se_person_owner=owner,
            line_2_net_profit=net_profit,
            line_3_combined=net_profit,
            line_4a_9235_pct=0.0,
            line_6_total_se_earnings=0.0,
            line_7_ss_wage_base=ss_base,
            line_8a_w2_ss_wages=w2_ss,
            line_9_remaining_ss_base=max(0.0, ss_base - w2_ss),
            line_10_ss_tax=0.0,
            line_11_medicare_tax=0.0,
            line_12_total_se_tax=0.0,
            line_13_half_deduction=0.0,
        )

    rem_ss = round(max(0.0, ss_base - w2_ss), 2)
    ss_tax = round(min(se_earnings, rem_ss) * 0.124, 2)
    med_tax = round(se_earnings * 0.029, 2)
    tot_se = round(ss_tax + med_tax, 2)
    ded_half = round(tot_se * 0.50, 2)
    return ScheduleSEResult(
        has_schedule_se=True,
        se_person_owner=owner,
        line_2_net_profit=net_profit,
        line_3_combined=net_profit,
        line_4a_9235_pct=se_earnings,
        line_6_total_se_earnings=se_earnings,
        line_7_ss_wage_base=ss_base,
        line_8a_w2_ss_wages=w2_ss,
        line_9_remaining_ss_base=rem_ss,
        line_10_ss_tax=ss_tax,
        line_11_medicare_tax=med_tax,
        line_12_total_se_tax=tot_se,
        line_13_half_deduction=ded_half,
    )


def compute_schedule_d(inp: TaxReturnInput) -> ScheduleDResult:
    """Aggregate Form 1099-B capital transactions, 1099-DIV cap gain dist, and carryovers into Schedule D."""
    st_rep_p = st_rep_b = st_rep_a = 0.0
    st_un_p = st_un_b = st_un_a = 0.0
    lt_rep_p = lt_rep_b = lt_rep_a = 0.0
    lt_un_p = lt_un_b = lt_un_a = 0.0

    for tx in inp.form_1099_bs:
        p = max(0.0, float(tx.proceeds or 0.0))
        b = max(0.0, float(tx.cost_basis or 0.0))
        a = float(tx.wash_sale_adj or 0.0)
        is_long = str(tx.term or "short").lower().startswith("l")
        if not is_long:
            if tx.basis_reported_to_irs:
                st_rep_p += p
                st_rep_b += b
                st_rep_a += a
            else:
                st_un_p += p
                st_un_b += b
                st_un_a += a
        else:
            if tx.basis_reported_to_irs:
                lt_rep_p += p
                lt_rep_b += b
                lt_rep_a += a
            else:
                lt_un_p += p
                lt_un_b += b
                lt_un_a += a

    st_rep_g = round(st_rep_p - st_rep_b + st_rep_a, 2)
    st_un_g = round(st_un_p - st_un_b + st_un_a, 2)
    lt_rep_g = round(lt_rep_p - lt_rep_b + lt_rep_a, 2)
    lt_un_g = round(lt_un_p - lt_un_b + lt_un_a, 2)

    l6_carry = -round(abs(float(inp.cap_loss_carryover_st or 0.0)), 2)
    l7_st = round(st_rep_g + st_un_g + l6_carry, 2)

    l13_dist = round(sum(max(0.0, d.capital_gain_dist_box2a) for d in inp.form_1099_divs), 2)
    l14_carry = -round(abs(float(inp.cap_loss_carryover_lt or 0.0)), 2)
    l15_lt = round(lt_rep_g + lt_un_g + l13_dist + l14_carry, 2)

    l16 = round(l7_st + l15_lt, 2)
    loss_floor = -1_500.0 if inp.filing_status == FilingStatus.MFS else -3_000.0
    l21 = round(max(loss_floor, l16), 2) if l16 < 0 else l16

    has_d = bool(
        inp.form_1099_bs
        or l6_carry != 0.0
        or l14_carry != 0.0
        or (not inp.schedule_d_not_required and (l13_dist > 0 or inp.capital_gain_or_loss_net != 0))
    )
    return ScheduleDResult(
        has_schedule_d=has_d,
        st_reported_proceeds=round(st_rep_p, 2),
        st_reported_basis=round(st_rep_b, 2),
        st_reported_adj=round(st_rep_a, 2),
        st_reported_gain=st_rep_g,
        st_unreported_proceeds=round(st_un_p, 2),
        st_unreported_basis=round(st_un_b, 2),
        st_unreported_adj=round(st_un_a, 2),
        st_unreported_gain=st_un_g,
        line_6_st_carryover=l6_carry,
        line_7_net_st=l7_st,
        lt_reported_proceeds=round(lt_rep_p, 2),
        lt_reported_basis=round(lt_rep_b, 2),
        lt_reported_adj=round(lt_rep_a, 2),
        lt_reported_gain=lt_rep_g,
        lt_unreported_proceeds=round(lt_un_p, 2),
        lt_unreported_basis=round(lt_un_b, 2),
        lt_unreported_adj=round(lt_un_a, 2),
        lt_unreported_gain=lt_un_g,
        line_13_cap_gain_dist=l13_dist,
        line_14_lt_carryover=l14_carry,
        line_15_net_lt=l15_lt,
        line_16_combined=l16,
        line_21_allowable_to_1040=l21,
    )
