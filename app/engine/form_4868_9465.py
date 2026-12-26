"""Form 4868 (Extension to File) and Form 9465 (Installment Agreement Request) calculations."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Optional

from .form_1040 import Form1040Result, calculate_return
from .models import TaxReturnInput


@dataclass
class Form4868Result:
    tax_year: int
    filing_deadline: str
    extended_due_date: str
    deadline_rule: str
    line_4_total_tax: float
    line_5_total_payments: float
    line_6_balance_due: float
    line_7_amount_paying: float
    remaining_unpaid: float
    overpayment_with_extension: float
    has_zero_balance_due: bool
    out_of_country: bool
    form_1040nr_no_withholding: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Form9465Result:
    tax_year: int
    forms_text: str
    line_5_return_amount_owed: float
    line_6_additional_balances: float
    line_7_total_balance: float
    line_8_initial_payment: float
    line_9_net_amount_owed: float
    line_10_proposed_monthly: float
    suggested_72_month_min: float
    estimated_months_to_pay: int
    line_11_payment_day: int
    opa_status: str
    eligible_simple_online_opa: bool
    eligible_180_day_short_term: bool
    direct_debit_required: bool
    exceeds_72_months: bool
    routing_partial: bool
    has_zero_balance: bool
    low_income_fee_waiver_checked: bool
    direct_debit_configured: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def calculate_4868(
    inp: TaxReturnInput,
    res_1040: Optional[Form1040Result] = None,
) -> Form4868Result:
    """Compute Form 4868 Lines 4-7 and IRS Line 8/9 deadlines from Form 1040 or overrides."""
    res = res_1040 or calculate_return(inp)
    yr = int(inp.tax_year or 2026)
    due_yr = yr + 1

    l4 = round(
        max(0.0, float(inp.f4868_total_tax_override))
        if inp.f4868_total_tax_override is not None
        else float(res.line_24c_total_tax_with_1062),
        2,
    )
    l5 = round(
        max(0.0, float(inp.f4868_payments_override))
        if inp.f4868_payments_override is not None
        else float(res.line_33_total_payments),
        2,
    )
    l6 = round(max(0.0, l4 - l5), 2)
    l7 = round(max(0.0, float(inp.f4868_amount_paying or 0.0)), 2)
    rem = round(max(0.0, l6 - l7), 2)
    overpay = round(max(0.0, l7 - l6), 2)

    out_of_country = bool(inp.f4868_out_of_country)
    nr_no_wh = bool(inp.f4868_form_1040nr_no_withholding)
    if nr_no_wh:
        filing_deadline = f"June 15, {due_yr}"
        extended_due_date = f"December 15, {due_yr}"
        deadline_rule = "1040nr_no_withholding"
    elif out_of_country:
        filing_deadline = f"June 15, {due_yr}"
        extended_due_date = f"October 15, {due_yr}"
        deadline_rule = "out_of_country"
    else:
        filing_deadline = f"April 15, {due_yr}"
        extended_due_date = f"October 15, {due_yr}"
        deadline_rule = "standard"

    return Form4868Result(
        tax_year=yr,
        filing_deadline=filing_deadline,
        extended_due_date=extended_due_date,
        deadline_rule=deadline_rule,
        line_4_total_tax=l4,
        line_5_total_payments=l5,
        line_6_balance_due=l6,
        line_7_amount_paying=l7,
        remaining_unpaid=rem,
        overpayment_with_extension=overpay,
        has_zero_balance_due=(l6 <= 0.0),
        out_of_country=out_of_country,
        form_1040nr_no_withholding=nr_no_wh,
    )


def calculate_9465(
    inp: TaxReturnInput,
    res_1040: Optional[Form1040Result] = None,
) -> Form9465Result:
    """Compute Form 9465 (Rev. 12-2026) Lines 5-11 and IRS OPA / 72-mo / Direct Debit helpers."""
    res = res_1040 or calculate_return(inp)
    yr = int(inp.tax_year or 2026)

    l5 = round(
        max(0.0, float(inp.f9465_amount_owed_override))
        if inp.f9465_amount_owed_override is not None
        else float(res.line_37_amount_owed),
        2,
    )
    l6 = round(max(0.0, float(inp.f9465_additional_balances_line6 or 0.0)), 2)
    l7 = round(l5 + l6, 2)
    l8 = round(max(0.0, float(inp.f9465_initial_payment_line8 or 0.0)), 2)
    l9 = round(max(0.0, l7 - l8), 2)

    suggested_min = round(math.ceil((l9 / 72.0) * 100.0 - 1e-9) / 100.0, 2) if l9 > 0 else 0.0
    l10 = round(max(0.0, float(inp.f9465_monthly_payment_line10 or 0.0)), 2)
    effective_monthly = l10 if l10 > 0 else suggested_min
    est_months = math.ceil(l9 / effective_monthly) if (l9 > 0 and effective_monthly > 0) else 0

    raw_day = int(inp.f9465_payment_day_line11 or 15)
    pay_day = max(1, min(28, raw_day))

    routing_clean = "".join(ch for ch in (inp.f9465_routing_12a or "") if ch.isdigit())
    acct_clean = (inp.f9465_account_12b or "").strip()

    if l7 <= 0.0:
        opa_status = "zero_balance"
    elif l7 <= 50_000.0:
        opa_status = "eligible"
    else:
        opa_status = "over_50k"

    return Form9465Result(
        tax_year=yr,
        forms_text=(inp.f9465_forms_text or "Form 1040").strip() or "Form 1040",
        line_5_return_amount_owed=l5,
        line_6_additional_balances=l6,
        line_7_total_balance=l7,
        line_8_initial_payment=l8,
        line_9_net_amount_owed=l9,
        line_10_proposed_monthly=l10,
        suggested_72_month_min=suggested_min,
        estimated_months_to_pay=est_months,
        line_11_payment_day=pay_day,
        opa_status=opa_status,
        eligible_simple_online_opa=(0.0 < l7 <= 50_000.0),
        eligible_180_day_short_term=(0.0 < l7 < 100_000.0),
        direct_debit_required=(25_000.0 < l7 <= 50_000.0),
        exceeds_72_months=bool(l9 > 0.0 and l10 > 0.0 and est_months > 72),
        routing_partial=bool(0 < len(routing_clean) < 9),
        has_zero_balance=(l7 <= 0.0),
        low_income_fee_waiver_checked=bool(inp.f9465_low_income_12c),
        direct_debit_configured=bool(len(routing_clean) == 9 and len(acct_clean) >= 3),
    )
