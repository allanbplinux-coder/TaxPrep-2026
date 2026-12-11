"""2026 Standard Deduction calculation (including Dependent Worksheet and 65+/Blind Chart)."""
from __future__ import annotations

from dataclasses import dataclass

from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules


BASE_STANDARD_DEDUCTION_2026: dict[FilingStatus, float] = {
    FilingStatus.SINGLE: 16_100.0,
    FilingStatus.MFS: 16_100.0,
    FilingStatus.MFJ: 32_200.0,
    FilingStatus.QSS: 32_200.0,
    FilingStatus.HOH: 24_150.0,
}


@dataclass
class StandardDeductionResult:
    standard_deduction: float
    box_count_65_blind: int
    box_taxpayer_65: bool
    box_taxpayer_blind: bool
    box_spouse_65: bool
    box_spouse_blind: bool
    extra_per_box: float
    used_dependent_worksheet: bool
    is_itemizing: bool
    elected_itemized_under_standard: bool
    deduction_line_12e: float
    charitable_non_itemizer_12f: float


def compute_deduction_12e_and_12f(
    inp: TaxReturnInput,
    earned_income_for_dep: float,
    schedule_a_total: float = 0.0,
) -> StandardDeductionResult:
    """Compute Form 1040 lines 12a-12f for inp.tax_year."""
    rules = get_tax_rules(inp.tax_year).get("standard_deduction", {})
    fs = inp.filing_status
    tp = inp.taxpayer
    sp = inp.spouse

    tp_65 = tp.is_senior_for_year(inp.tax_year)
    sp_65 = sp.is_senior_for_year(inp.tax_year)
    box_tp_65 = tp_65
    box_tp_blind = tp.is_blind

    # Spouse 65+/blind boxes apply for MFJ, or MFS only if spouse had no income, isn't filing, not dependent
    allow_spouse_boxes = fs == FilingStatus.MFJ or (
        fs == FilingStatus.MFS and (sp_65 or sp.is_blind) and not inp.mfs_spouse_itemizes
    )
    if fs == FilingStatus.HOH or fs == FilingStatus.SINGLE or fs == FilingStatus.QSS:
        allow_spouse_boxes = False

    box_sp_65 = sp_65 if allow_spouse_boxes else False
    box_sp_blind = sp.is_blind if allow_spouse_boxes else False
    box_count = sum([box_tp_65, box_tp_blind, box_sp_65, box_sp_blind])

    extra_cfg = rules.get("extra_65_blind", {})
    extra_per_box = float(
        extra_cfg.get("single_hoh", 2_050.0)
        if fs in (FilingStatus.SINGLE, FilingStatus.HOH)
        else extra_cfg.get("other", 1_650.0)
    )
    base_map = rules.get("base", {})
    base = float(base_map.get(fs.value, BASE_STANDARD_DEDUCTION_2026[fs]))

    is_dependent = tp.can_be_claimed_as_dependent or (
        fs == FilingStatus.MFJ and sp.can_be_claimed_as_dependent
    )

    if (fs == FilingStatus.MFS and inp.mfs_spouse_itemizes) or tp.is_nonresident_or_dual_status:
        std_ded = 0.0
        used_dep_ws = False
    elif is_dependent:
        used_dep_ws = True
        dep_floor = float(rules.get("dependent_earned_floor", 900.0))
        dep_add = float(rules.get("dependent_earned_add", 450.0))
        dep_min = float(rules.get("dependent_min", 1_350.0))
        line2 = (earned_income_for_dep + dep_add) if earned_income_for_dep > dep_floor else dep_min
        line4a = min(line2, base)
        line4b = box_count * extra_per_box
        std_ded = line4a + line4b
    else:
        used_dep_ws = False
        std_ded = base + (box_count * extra_per_box)

    if std_ded > 0 and inp.net_qualified_disaster_loss > 0 and not inp.use_itemized_deductions:
        std_ded_with_disaster = std_ded + inp.net_qualified_disaster_loss
    else:
        std_ded_with_disaster = std_ded

    charity_cfg = rules.get("non_itemizer_charity_cap", {})
    cap_12f = float(charity_cfg.get("mfj", 2_000.0) if fs == FilingStatus.MFJ else charity_cfg.get("other", 1_000.0))
    potential_12f = min(max(0.0, inp.non_itemizer_cash_charity), cap_12f)
    itemized_cand = max(0.0, schedule_a_total) if schedule_a_total > 0 else max(0.0, inp.itemized_deductions_amount)

    if inp.use_itemized_deductions:
        is_itemizing = True
    elif inp.sch_a_auto_optimize and itemized_cand > (std_ded_with_disaster + potential_12f):
        is_itemizing = True
    elif (fs == FilingStatus.MFS and inp.mfs_spouse_itemizes) and itemized_cand > 0:
        is_itemizing = True
    else:
        is_itemizing = False

    if is_itemizing:
        line_12e = itemized_cand
        line_12f = 0.0
        elected_under_std = line_12e < std_ded_with_disaster
    else:
        line_12e = std_ded_with_disaster
        line_12f = potential_12f
        elected_under_std = False

    return StandardDeductionResult(
        standard_deduction=std_ded,
        box_count_65_blind=box_count,
        box_taxpayer_65=box_tp_65,
        box_taxpayer_blind=box_tp_blind,
        box_spouse_65=box_sp_65,
        box_spouse_blind=box_sp_blind,
        extra_per_box=extra_per_box,
        used_dependent_worksheet=used_dep_ws,
        is_itemizing=is_itemizing,
        elected_itemized_under_standard=elected_under_std,
        deduction_line_12e=line_12e,
        charitable_non_itemizer_12f=line_12f,
    )
