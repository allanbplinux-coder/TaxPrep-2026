"""2026 Form 1040-ES (Estimated Tax for Individuals) Worksheet and Quarterly Vouchers."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Optional

from .form_1040 import Form1040Result, calculate_return
from .models import FilingStatus, TaxReturnInput
from .rules_loader import get_tax_rules
from .tables_2026 import compute_tax_from_rate_schedule


@dataclass
class Form1040ESResult:
    # 2026 Estimated Tax Worksheet (Form 1040-ES p. 12)
    line_1_expected_agi: float
    line_2a_deductions: float
    line_2b_qbi_deduction: float
    line_2c_sch1a_deduction: float
    line_2d_total_deductions: float
    line_3_taxable_income: float
    line_4_tax: float
    line_5_amt: float
    line_6_total_tax_before_credits: float
    line_7_nonrefundable_credits: float
    line_8_tax_after_credits: float
    line_9_se_tax: float
    line_10_other_taxes: float
    line_11a_subtotal_taxes: float
    line_11b_refundable_credits: float
    line_11c_total_estimated_tax: float
    line_12a_90pct_or_66pct: float
    line_12b_prior_year_safe_harbor: Optional[float]
    line_12c_required_annual_payment: float
    line_13_expected_withholding: float
    line_14a_annual_shortfall_required: float
    line_14b_remaining_balance: float
    estimated_payments_required: bool
    line_15_quarterly_payment_gross: float
    prior_year_overpayment_applied: float
    vouchers: list[dict[str, Any]]  # 4 vouchers: Apr 15, Jun 15, Sep 15 2026, Jan 15 2027

    # Enhanced UX / IRS Safe Harbor & Schedule Metadata
    prior_year_2025_tax_entered: bool = False
    safe_harbor_basis: str = "current_90pct"  # current_90pct | current_66pct_farmer | prior_100pct | prior_110pct
    safe_harbor_prior_multiplier: float = 0.0
    farming_fishing_mode: bool = False
    all_vouchers_zero: bool = True
    next_due_voucher_number: Optional[int] = None
    as_of_date_iso: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_irs_voucher_date(raw: str) -> Optional[date]:
    txt = str(raw or "").strip()
    if not txt:
        return None
    for fmt in ("%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


def calculate_1040es(
    inp: TaxReturnInput,
    return_result: Optional[Form1040Result] = None,
    as_of_date: Optional[date] = None,
) -> Form1040ESResult:
    """Compute 2026 Form 1040-ES Worksheet lines 1-15 and the 4 payment vouchers."""
    res = return_result if return_result is not None else calculate_return(inp)
    fs = inp.filing_status
    ref_date = as_of_date if as_of_date is not None else date.today()
    is_farmer = bool(inp.es_farming_or_fishing)

    line_1 = inp.es_expected_agi if inp.es_expected_agi is not None else res.line_11b_agi
    line_2a = round(res.line_12e_deduction + res.line_12f_non_itemizer_charity, 2)
    line_2b = res.line_2b_qbi_deduction if hasattr(res, "line_2b_qbi_deduction") else res.line_13b_qbi_deduction
    line_2c = res.line_13a_sch1a_deductions
    line_2d = round(line_2a + line_2b + line_2c, 2)
    line_3 = round(max(0.0, line_1 - line_2d), 2)

    # Line 4: Use 2026 Tax Rate Schedules (Form 1040-ES p. 10), preserving cap gain preference if applicable
    if res.used_cap_gain_worksheet and inp.es_expected_agi is None:
        line_4 = res.line_16_tax
    else:
        line_4 = round(compute_tax_from_rate_schedule(line_3, fs, tax_year=inp.tax_year), 2)

    line_5 = res.schedule_2.line_2_amt
    line_6 = round(line_4 + line_5 + res.schedule_2.line_1z_total_additions, 2)
    line_7 = res.line_21_total_nonrefundable_credits
    line_8 = round(max(0.0, line_6 - line_7), 2)
    line_9 = res.schedule_2.line_4_se_tax
    line_10 = round(max(0.0, res.line_23_sch2_part2 - line_9), 2)
    line_11a = round(line_8 + line_9 + line_10, 2)
    line_11b = round(
        res.line_27a_eic
        + res.line_28_actc
        + res.line_29_aotc
        + res.line_30_adoption_refundable
        + res.schedule_3.line_9_net_ptc
        + res.schedule_3.line_12_fuel_tax_credit,
        2,
    )
    line_11c = round(max(0.0, line_11a - line_11b - res.line_32b_sch3a_disallowed), 2)

    pct_current = (2.0 / 3.0) if is_farmer else 0.90
    line_12a = round(line_11c * pct_current, 2)
    current_basis = "current_66pct_farmer" if is_farmer else "current_90pct"

    # Line 12b: 100% of 2025 tax (or 110% if 2025 AGI > $150,000 / $75,000 MFS, unless farming/fishing)
    prior_tax_entered = float(inp.es_prior_year_2025_tax or 0.0) > 0.0
    prior_mult = 0.0
    if prior_tax_entered:
        es_rules = get_tax_rules(inp.tax_year)["form_1040es"]
        agi_2025_thresh = float(es_rules["safe_harbor_high_agi"]["mfs" if fs == FilingStatus.MFS else "other"])
        prior_mult = 1.10 if (not is_farmer and inp.es_prior_year_2025_agi > agi_2025_thresh) else 1.00
        line_12b: Optional[float] = round(inp.es_prior_year_2025_tax * prior_mult, 2)
        if line_12b < line_12a:
            line_12c = line_12b
            safe_harbor_basis = "prior_110pct" if prior_mult > 1.0 else "prior_100pct"
        else:
            line_12c = line_12a
            safe_harbor_basis = current_basis
    else:
        line_12b = None
        line_12c = line_12a
        safe_harbor_basis = current_basis

    line_13 = res.line_25d_total_withholding
    line_14a = round(line_12c - line_13, 2)
    line_14b = round(line_11c - line_13, 2)

    payments_required = (line_14a > 0.0) and (line_14b >= 1_000.0)
    # IRS Form 1040-ES special rule for Qualified Farmers & Fishermen:
    # Single required payment due Jan 15 of next year (Voucher 4 = 100% of line 14a; Vouchers 1-3 = $0),
    # OR zero estimated payments if filing & paying 100% by March 1.
    if not payments_required:
        quarterly_gross = 0.0
    elif is_farmer:
        quarterly_gross = round(line_14a, 2)
    else:
        quarterly_gross = round(line_14a / 4.0, 2)

    overpay_rem = max(0.0, float(inp.es_2025_overpayment_applied or 0.0))
    es_dates = get_tax_rules(inp.tax_year)["form_1040es"]["voucher_dates"]
    due_dates = [
        ("Voucher 1", str(es_dates[0])),
        ("Voucher 2", str(es_dates[1])),
        ("Voucher 3", str(es_dates[2])),
        ("Voucher 4", str(es_dates[3])),
    ]

    vouchers: list[dict[str, Any]] = []
    next_due_num: Optional[int] = None
    for idx, (label, due) in enumerate(due_dates, start=1):
        due_dt = _parse_irs_voucher_date(due)
        due_iso = due_dt.isoformat() if due_dt else ""
        farmer_skipped = is_farmer and idx < 4

        if not payments_required or farmer_skipped:
            gross_this = 0.0
            net_due = 0.0
            applied = 0.0
        else:
            gross_this = quarterly_gross
            applied = min(gross_this, overpay_rem)
            overpay_rem = round(overpay_rem - applied, 2)
            net_due = round(max(0.0, gross_this - applied), 2)

        if due_dt is not None and due_dt < ref_date:
            date_status = "past"
        elif next_due_num is None and not farmer_skipped:
            date_status = "next"
            next_due_num = idx
        else:
            date_status = "upcoming"

        vouchers.append(
            {
                "voucher_number": idx,
                "label": label,
                "due_date": due,
                "due_date_iso": due_iso,
                "date_status": date_status,
                "farmer_skipped": farmer_skipped,
                "gross_installment": gross_this,
                "overpayment_applied": round(applied, 2),
                "amount_to_pay": net_due,
            }
        )

    all_vouchers_zero = all(float(v["amount_to_pay"]) <= 0.0 for v in vouchers)

    return Form1040ESResult(
        line_1_expected_agi=round(line_1, 2),
        line_2a_deductions=line_2a,
        line_2b_qbi_deduction=line_2b,
        line_2c_sch1a_deduction=line_2c,
        line_2d_total_deductions=line_2d,
        line_3_taxable_income=line_3,
        line_4_tax=line_4,
        line_5_amt=line_5,
        line_6_total_tax_before_credits=line_6,
        line_7_nonrefundable_credits=line_7,
        line_8_tax_after_credits=line_8,
        line_9_se_tax=line_9,
        line_10_other_taxes=line_10,
        line_11a_subtotal_taxes=line_11a,
        line_11b_refundable_credits=line_11b,
        line_11c_total_estimated_tax=line_11c,
        line_12a_90pct_or_66pct=line_12a,
        line_12b_prior_year_safe_harbor=line_12b,
        line_12c_required_annual_payment=line_12c,
        line_13_expected_withholding=line_13,
        line_14a_annual_shortfall_required=line_14a,
        line_14b_remaining_balance=line_14b,
        estimated_payments_required=payments_required,
        line_15_quarterly_payment_gross=quarterly_gross,
        prior_year_overpayment_applied=round(max(0.0, float(inp.es_2025_overpayment_applied or 0.0)), 2),
        vouchers=vouchers,
        prior_year_2025_tax_entered=prior_tax_entered,
        safe_harbor_basis=safe_harbor_basis,
        safe_harbor_prior_multiplier=prior_mult,
        farming_fishing_mode=is_farmer,
        all_vouchers_zero=all_vouchers_zero,
        next_due_voucher_number=next_due_num,
        as_of_date_iso=ref_date.isoformat(),
    )
