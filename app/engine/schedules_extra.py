"""Additional 2026 Schedule Calculations: Schedule 8812, Schedule B, Schedule 3-A, and Form 8949."""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Form1099BEntry, TaxReturnInput


@dataclass
class Schedule8812Result:
    has_schedule_8812: bool
    line_1_agi: float
    line_2a_pr_excluded: float
    line_2b_2555: float
    line_2c_4563: float
    line_2d_total_excl: float
    line_3_magi: float
    line_4_ctc_children: int
    line_5_ctc_gross: float
    line_6_other_dependents: int
    line_7_odc_gross: float
    line_8_total_gross: float
    line_9_threshold: float
    line_10_excess_rounded: float
    line_11_reduction: float
    line_12_yes: bool
    line_12_allowed: float
    line_13_credit_limit: float
    line_14_ctc_odc_to_1040_19: float
    # Part II-A & II-B (Additional Child Tax Credit)
    has_part_ii: bool
    line_16a_remaining: float
    line_16b_cap: float
    line_17_smaller: float
    line_18a_earned_income: float
    line_18b_combat_pay: float
    line_19_yes: bool
    line_19_excess_earned: float
    line_20_15pct: float
    used_part_iib: bool
    line_21_payroll_withheld: float
    line_22_se_payroll: float
    line_23_total_payroll: float
    line_24_eic_excess_ss: float
    line_25_net_payroll: float
    line_26_larger: float
    line_27_actc_to_1040_28: float


@dataclass
class ScheduleBResult:
    has_schedule_b: bool
    part3_required: bool
    interest_rows: list[tuple[str, float]] = field(default_factory=list)
    line_2_total_interest: float = 0.0
    line_3_excluded_bonds: float = 0.0
    line_4_taxable_interest: float = 0.0
    dividend_rows: list[tuple[str, float]] = field(default_factory=list)
    line_6_total_dividends: float = 0.0
    line_7a_foreign_account: bool = False
    line_7a_must_file_fbar: bool = False
    line_7b_foreign_country: str = ""
    line_8_foreign_trust: bool = False


@dataclass
class Schedule3AResult:
    has_schedule_3a: bool
    line_1a_1040_32a: float
    line_1b_1040_31: float
    line_2_net_credits: float
    line_3_1040_24a: float
    line_4_sch2_20: float
    line_5_diff: float
    line_6_yes: bool
    line_6_federal_public_benefit: float
    line_7_want_benefit: bool
    line_8_eligible: bool
    line_8_line_32b_disallowed: float


@dataclass
class Form8949Row:
    description: str
    date_acquired: str
    date_sold: str
    proceeds: float
    cost_basis: float
    adj_code: str
    adjustment: float
    gain_or_loss: float


@dataclass
class Form8949Page:
    term: str  # "short" | "long"
    box: str  # "A" | "B" | "D" | "E"
    rows: list[Form8949Row]
    total_proceeds: float
    total_basis: float
    total_adjustment: float
    total_gain_or_loss: float


def compute_schedule_b(
    inp: TaxReturnInput,
    gross_interest_2b: float,
    excluded_bonds: float,
    net_interest_2b: float,
    ordinary_dividends_3b: float,
) -> ScheduleBResult:
    """Compute Schedule B payer lines, totals, and Part III trigger flags."""
    int_rows: list[tuple[str, float]] = []
    for entry in inp.form_1099_ints:
        amt = round(max(0.0, entry.interest_box1 + entry.us_savings_bond_box3), 2)
        if amt > 0 or entry.payer_name.strip():
            int_rows.append((entry.payer_name.strip() or "Interest Payer (1099-INT)", amt))

    div_rows: list[tuple[str, float]] = []
    for entry in inp.form_1099_divs:
        amt = round(max(0.0, entry.ordinary_dividends_box1a), 2)
        if amt > 0 or entry.payer_name.strip():
            div_rows.append((entry.payer_name.strip() or "Dividend Payer (1099-DIV)", amt))

    part3_required = bool(
        net_interest_2b > 1_500.0
        or ordinary_dividends_3b > 1_500.0
        or inp.sch_b_has_foreign_account
        or inp.sch_b_foreign_trust
    )
    has_b = bool(
        part3_required
        or excluded_bonds > 0.0
        or (len(int_rows) > 0 and net_interest_2b > 1_500.0)
        or (len(div_rows) > 0 and ordinary_dividends_3b > 1_500.0)
    )
    return ScheduleBResult(
        has_schedule_b=has_b,
        part3_required=part3_required,
        interest_rows=int_rows,
        line_2_total_interest=round(gross_interest_2b, 2),
        line_3_excluded_bonds=round(excluded_bonds, 2),
        line_4_taxable_interest=round(net_interest_2b, 2),
        dividend_rows=div_rows,
        line_6_total_dividends=round(ordinary_dividends_3b, 2),
        line_7a_foreign_account=bool(inp.sch_b_has_foreign_account),
        line_7a_must_file_fbar=bool(inp.sch_b_has_foreign_account and inp.sch_b_must_file_fbar),
        line_7b_foreign_country=(inp.sch_b_foreign_country or "").strip() if inp.sch_b_has_foreign_account and inp.sch_b_must_file_fbar else "",
        line_8_foreign_trust=bool(inp.sch_b_foreign_trust),
    )


def compute_schedule_3a(
    line_32a: float,
    line_31: float,
    line_24a: float,
    sch2_line_20: float,
    want_benefit: bool,
    prwora_eligible: bool,
    has_relevant_credits: bool,
) -> Schedule3AResult:
    """Compute 2026 Schedule 3-A (Federal Public Benefit) lines 1a through 8."""
    l1a = round(max(0.0, line_32a), 2)
    l1b = round(max(0.0, line_31), 2)
    l2 = round(max(0.0, l1a - l1b), 2)
    l3 = round(max(0.0, line_24a), 2)
    l4 = round(max(0.0, sch2_line_20), 2)
    l5 = round(max(0.0, l3 - l4), 2)
    l6_yes = l2 > l5
    l6 = round(l2 - l5, 2) if l6_yes else 0.0

    if not l6_yes:
        disallowed = 0.0
    elif not want_benefit:
        disallowed = l6
    elif not prwora_eligible:
        disallowed = l6
    else:
        disallowed = 0.0

    return Schedule3AResult(
        has_schedule_3a=bool(has_relevant_credits or disallowed > 0),
        line_1a_1040_32a=l1a,
        line_1b_1040_31=l1b,
        line_2_net_credits=l2,
        line_3_1040_24a=l3,
        line_4_sch2_20=l4,
        line_5_diff=l5,
        line_6_yes=l6_yes,
        line_6_federal_public_benefit=l6,
        line_7_want_benefit=bool(want_benefit),
        line_8_eligible=bool(prwora_eligible),
        line_8_line_32b_disallowed=round(disallowed, 2),
    )


def build_form_8949_pages(entries: list[Form1099BEntry]) -> list[Form8949Page]:
    """Group Form 1099-B entries into Form 8949 pages (11 rows per page, grouped by Box A/B/D/E)."""
    buckets: dict[tuple[str, str], list[Form8949Row]] = {
        ("short", "A"): [],
        ("short", "B"): [],
        ("long", "D"): [],
        ("long", "E"): [],
    }
    for e in entries:
        term = "long" if (e.term or "").lower().startswith("l") else "short"
        if term == "short":
            box = "A" if e.basis_reported_to_irs else "B"
        else:
            box = "D" if e.basis_reported_to_irs else "E"

        desc = (e.description or "").strip() or (e.payer_name or "").strip() or "Broker 1099-B Sale"
        proceeds = round(max(0.0, e.proceeds), 2)
        basis = round(max(0.0, e.cost_basis), 2)
        adj = round(e.wash_sale_adj, 2)
        code = (e.adj_code or "").strip().upper()
        if not code and adj != 0.0:
            code = "W"
        gain = round(proceeds - basis + adj, 2)

        buckets[(term, box)].append(
            Form8949Row(
                description=desc,
                date_acquired=(e.date_acquired or "").strip() or ("Various" if term == "long" else "Various"),
                date_sold=(e.date_sold or "").strip() or "Various",
                proceeds=proceeds,
                cost_basis=basis,
                adj_code=code,
                adjustment=adj,
                gain_or_loss=gain,
            )
        )

    pages: list[Form8949Page] = []
    for (term, box), rows in buckets.items():
        if not rows:
            continue
        for i in range(0, len(rows), 11):
            chunk = rows[i : i + 11]
            pages.append(
                Form8949Page(
                    term=term,
                    box=box,
                    rows=chunk,
                    total_proceeds=round(sum(r.proceeds for r in chunk), 2),
                    total_basis=round(sum(r.cost_basis for r in chunk), 2),
                    total_adjustment=round(sum(r.adjustment for r in chunk), 2),
                    total_gain_or_loss=round(sum(r.gain_or_loss for r in chunk), 2),
                )
            )
    return pages
