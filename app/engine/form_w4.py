"""2026 Form W-4 (Employee's Withholding Certificate) & IRS Pub. 15-T Projection Engine."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .models import FilingStatus, TaxReturnInput, age_at_end_of_year, round_irs
from .rules_loader import get_tax_rules
from .tables_2026 import lookup_tax_table_or_worksheet


# Page 5 Lookup Tables (lower-paying job brackets along columns, semi-open [lo, hi))
_LOWER_JOB_BINS: list[tuple[float, float]] = [
    (0.0, 10_000.0),
    (10_000.0, 20_000.0),
    (20_000.0, 30_000.0),
    (30_000.0, 40_000.0),
    (40_000.0, 50_000.0),
    (50_000.0, 60_000.0),
    (60_000.0, 70_000.0),
    (70_000.0, 80_000.0),
    (80_000.0, 90_000.0),
    (90_000.0, 100_000.0),
    (100_000.0, 110_000.0),
    (110_000.0, float("inf")),
]

# 2026 Multiple Jobs Table: Married Filing Jointly or Qualifying Surviving Spouse
# Row intervals are semi-open [r_lo, r_hi) to avoid decimal-gap misclassifications (e.g. $9,999.50).
_W4_TABLE_MFJ: list[tuple[float, float, list[int]]] = [
    (0.0, 10_000.0, [0, 0, 480, 850, 850, 1020, 1020, 1020, 1020, 1020, 1020, 1020]),
    (10_000.0, 20_000.0, [0, 480, 1480, 1850, 2050, 2220, 2220, 2220, 2220, 2220, 2220, 2620]),
    (20_000.0, 30_000.0, [480, 1480, 2480, 3050, 3250, 3420, 3420, 3420, 3420, 3420, 3820, 4820]),
    (30_000.0, 40_000.0, [850, 1850, 3050, 3620, 3820, 3990, 3990, 3990, 3990, 4390, 5390, 6390]),
    (40_000.0, 50_000.0, [850, 2050, 3250, 3820, 4020, 4190, 4190, 4190, 4590, 5590, 6590, 7590]),
    (50_000.0, 60_000.0, [1020, 2220, 3420, 3990, 4190, 4360, 4360, 4760, 5760, 6760, 7760, 8760]),
    (60_000.0, 70_000.0, [1020, 2220, 3420, 3990, 4190, 4360, 4760, 5760, 6760, 7760, 8760, 9760]),
    (70_000.0, 80_000.0, [1020, 2220, 3420, 3990, 4190, 4760, 5760, 6760, 7760, 8760, 9760, 10760]),
    (80_000.0, 100_000.0, [1020, 2220, 3420, 4240, 5440, 6610, 7610, 8610, 9610, 10610, 11610, 12610]),
    (100_000.0, 150_000.0, [1870, 4070, 6270, 7840, 9040, 10210, 11210, 12210, 13210, 14210, 15360, 16560]),
    (150_000.0, 240_000.0, [1870, 4100, 6500, 8270, 9670, 11040, 12240, 13440, 14640, 15840, 17040, 18240]),
    (240_000.0, 320_000.0, [2040, 4440, 6840, 8610, 10010, 11380, 12580, 13780, 14980, 16180, 17380, 18580]),
    (320_000.0, 365_000.0, [2040, 4440, 6840, 8610, 10010, 11380, 12580, 13860, 15860, 17860, 19860, 21860]),
    (365_000.0, 525_000.0, [2720, 5920, 9390, 12260, 14760, 17230, 19530, 21830, 24130, 26430, 28730, 31030]),
    (525_000.0, float("inf"), [3140, 6840, 10540, 13610, 16310, 18980, 21480, 23980, 26480, 28980, 31480, 33990]),
]

# 2026 Multiple Jobs Table: Single or Married Filing Separately
_W4_TABLE_SINGLE_MFS: list[tuple[float, float, list[int]]] = [
    (0.0, 10_000.0, [90, 850, 1020, 1020, 1020, 1070, 1870, 1870, 1870, 1870, 1870, 1970]),
    (10_000.0, 20_000.0, [850, 1780, 1980, 1980, 2030, 3030, 3830, 3830, 3830, 3830, 3930, 4130]),
    (20_000.0, 30_000.0, [1020, 1980, 2180, 2230, 3230, 4230, 5030, 5030, 5030, 5130, 5330, 5530]),
    (30_000.0, 40_000.0, [1020, 1980, 2230, 3230, 4230, 5230, 6030, 6030, 6130, 6330, 6530, 6730]),
    (40_000.0, 60_000.0, [1020, 2880, 4080, 5080, 6080, 7080, 7950, 8150, 8350, 8550, 8750, 8950]),
    (60_000.0, 80_000.0, [1870, 3830, 5030, 6030, 7100, 8300, 9300, 9500, 9700, 9900, 10100, 10300]),
    (80_000.0, 100_000.0, [1870, 3830, 5100, 6300, 7500, 8700, 9700, 9900, 10100, 10300, 10500, 10700]),
    (100_000.0, 125_000.0, [2030, 4190, 5590, 6790, 7990, 9190, 10190, 10390, 10590, 10940, 11940, 12940]),
    (125_000.0, 150_000.0, [2040, 4200, 5600, 6800, 8000, 9200, 10200, 10950, 11950, 12950, 13950, 14950]),
    (150_000.0, 175_000.0, [2040, 4200, 5600, 6800, 8150, 10150, 11950, 12950, 13950, 14950, 16170, 17470]),
    (175_000.0, 200_000.0, [2040, 4200, 6150, 8150, 10150, 12150, 13950, 15020, 16320, 17620, 18920, 20220]),
    (200_000.0, 250_000.0, [2720, 5680, 7880, 10140, 12440, 14740, 16840, 18140, 19440, 20740, 22040, 23340]),
    (250_000.0, 450_000.0, [2970, 6230, 8730, 11030, 13330, 15630, 17730, 19030, 20330, 21630, 22930, 24240]),
    (450_000.0, float("inf"), [3140, 6600, 9300, 11800, 14300, 16800, 19100, 20600, 22100, 23600, 25100, 26610]),
]

# 2026 Multiple Jobs Table: Head of Household
_W4_TABLE_HOH: list[tuple[float, float, list[int]]] = [
    (0.0, 10_000.0, [0, 280, 850, 950, 1020, 1020, 1020, 1020, 1560, 1870, 1870, 1870]),
    (10_000.0, 20_000.0, [280, 1280, 1950, 2150, 2220, 2220, 2220, 2760, 3760, 4070, 4070, 4210]),
    (20_000.0, 30_000.0, [850, 1950, 2720, 2920, 2980, 2980, 3520, 4520, 5520, 5830, 5980, 6180]),
    (30_000.0, 40_000.0, [950, 2150, 2920, 3120, 3180, 3720, 4720, 5720, 6720, 7180, 7380, 7580]),
    (40_000.0, 60_000.0, [1020, 2220, 2980, 3570, 4640, 5640, 6640, 7750, 8950, 9460, 9660, 9860]),
    (60_000.0, 80_000.0, [1020, 2610, 4370, 5570, 6640, 7750, 8950, 10150, 11350, 11860, 12060, 12260]),
    (80_000.0, 100_000.0, [1870, 4070, 5830, 7150, 8410, 9610, 10810, 12010, 13210, 13720, 13920, 14120]),
    (100_000.0, 125_000.0, [1870, 4270, 6230, 7630, 8900, 10100, 11300, 12500, 13700, 14210, 14720, 15720]),
    (125_000.0, 150_000.0, [2040, 4440, 6400, 7800, 9070, 10270, 11470, 12670, 14580, 15890, 16890, 17890]),
    (150_000.0, 175_000.0, [2040, 4440, 6400, 7800, 9070, 10580, 12580, 14580, 16580, 17890, 18890, 20170]),
    (175_000.0, 200_000.0, [2040, 4440, 6400, 8510, 10580, 12580, 14580, 16580, 18710, 20320, 21620, 22920]),
    (200_000.0, 250_000.0, [2720, 5920, 8680, 10900, 13270, 15570, 17870, 20170, 22470, 24080, 25380, 26680]),
    (250_000.0, 450_000.0, [2970, 6470, 9540, 12040, 14410, 16710, 19010, 21310, 23610, 25220, 26520, 27820]),
    (450_000.0, float("inf"), [3140, 6840, 10110, 12810, 15380, 17880, 20380, 22880, 25380, 27190, 28690, 30190]),
]


@dataclass
class W4Result:
    step1_filing_status: FilingStatus
    step2_mode: str  # none | 2a_estimator | 2b_worksheet | 2c_checkbox
    step2_checkbox: bool
    step2_worksheet_line1: float
    step2_worksheet_line2a: float
    step2_worksheet_line2b: float
    step2_worksheet_line2c: float
    step2_pay_periods: int
    step2_remaining_pay_periods: int
    step2_extra_per_period: float

    step3_qualifying_children_count: int
    step3_qualifying_children_credit: float
    step3_other_dependents_count: int
    step3_other_dependents_credit: float
    step3_other_credits: float
    step3_excluded_missing_ssn_count: int
    step3_total: float
    step3_from_profile_1040: bool

    step4a_other_income: float
    step4b_deductions: float
    step4c_extra_withholding_per_period: float
    exempt_written: bool  # True when Exempt checkbox is legally active (2026 checkbox)
    exempt_requested: bool
    exempt_eligibility_confirmed: bool
    is_nonresident_alien: bool
    nra_note_text: str

    # Payroll & Pre-Tax breakdown
    job1_gross_annual: float
    annual_pretax_deductions: float
    job1_taxable_annual: float
    active_jobs_count: int
    total_taxable_wages_annual: float
    ytd_fed_withheld: float

    # Pub. 15-T (2026) Projection & Advisor
    projected_annual_tax: float
    marginal_tax_rate: float
    baseline_withholding_per_period: float
    projected_withholding_no_changes: float
    w4_withholding_per_period: float
    projected_withholding_with_w4: float
    projected_balance_no_changes: float  # >0 deficit (owe), <0 surplus (refund)
    projected_balance_with_w4: float
    adjustment_direction: str  # balanced | deficit | surplus | no_periods_left | exempt
    recommended_step4c_adjustment: float
    recommended_step3_increase: float
    recommended_step4b_increase: float
    remaining_step3_additional: float
    remaining_step4b_additional: float
    w2_available_total: float
    w2_available_withheld: float

    # Page 4 Deductions Worksheet lines 1a - 15
    ws_line1a_tips: float
    ws_line1b_overtime: float
    ws_line1c_car_interest: float
    ws_line2_sch1a_subtotal: float
    ws_line3a_tp_senior: float
    ws_line3b_sp_senior: float
    ws_line4_senior_subtotal: float
    ws_line5_sch1_adjustments: float
    ws_line6a_medical: float
    ws_line6b_salt: float
    ws_line6c_mortgage: float
    ws_line6d_charity: float
    ws_line6e_other: float
    ws_line7_itemized_sum: float
    ws_line8a_total_income: float
    ws_line8b_net_income: float
    ws_line9_phaseout_limit: float
    ws_line10_limited_itemized: float
    ws_line11_std_ded: float
    ws_line12_cash_charity: float
    ws_line13_std_plus_charity: float
    ws_line14_excess_deductions: float
    ws_line15_total_step4b: float
    ws_itemized_auto_synced: bool

    # Secondary Job W-4 output, W-2 metadata, Step 3 age audit & Structured warnings
    w2_available_jobs: list[float] = field(default_factory=list)
    step3_dependents_audit: list[dict[str, Any]] = field(default_factory=list)
    secondary_job_fields: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["step1_filing_status"] = self.step1_filing_status.value
        return d


def lookup_w4_multiple_jobs_table(
    higher_wages: float,
    lower_wages: float,
    filing_status: FilingStatus,
) -> float:
    """Lookup annual amount in 2026 Form W-4 Page 5 Multiple Jobs Tables.

    Uses semi-open brackets [lo, hi) on floored dollar thresholds so fractional
    dollar amounts (e.g., $9,999.50) never fall through into the highest bracket.
    """
    if higher_wages <= 0 or lower_wages <= 0:
        return 0.0
    high = max(float(higher_wages), float(lower_wages))
    low = min(float(higher_wages), float(lower_wages))

    if filing_status in (FilingStatus.MFJ, FilingStatus.QSS):
        table = _W4_TABLE_MFJ
    elif filing_status == FilingStatus.HOH:
        table = _W4_TABLE_HOH
    else:
        table = _W4_TABLE_SINGLE_MFS

    col_idx = len(_LOWER_JOB_BINS) - 1
    for i, (c_lo, c_hi) in enumerate(_LOWER_JOB_BINS):
        if c_lo <= low < c_hi:
            col_idx = i
            break

    for r_lo, r_hi, row_vals in table:
        if r_lo <= high < r_hi:
            return float(row_vals[col_idx])
    return float(table[-1][2][col_idx])


def _pub15t_table_key(fs: FilingStatus) -> str:
    if fs in (FilingStatus.MFJ, FilingStatus.QSS):
        return "mfj"
    if fs == FilingStatus.HOH:
        return "hoh"
    return "single_mfs"


def _eval_bracket_table(amount: float, brackets: list[list[Any]]) -> tuple[float, float]:
    """Evaluate a progressive [lo, hi_or_null, base_tax, rate] table -> (tax, marginal_rate)."""
    val = max(0.0, float(amount))
    if val <= 0.0:
        return 0.0, 0.0
    for row in brackets:
        lo = float(row[0])
        hi = float("inf") if row[1] is None else float(row[1])
        base = float(row[2])
        rate = float(row[3])
        if lo <= val < hi:
            return round(base + (val - lo) * rate, 2), rate
    last = brackets[-1]
    lo = float(last[0])
    base = float(last[2])
    rate = float(last[3])
    return round(base + (val - lo) * rate, 2), rate


def project_pub15t_withholding_per_period(
    annual_taxable_wages: float,
    filing_status: FilingStatus,
    pay_periods: int,
    rules: dict[str, Any],
    *,
    step2_checkbox: bool = False,
    step3_total: float = 0.0,
    step4a_other_income: float = 0.0,
    step4b_deductions: float = 0.0,
    step4c_extra_per_period: float = 0.0,
    is_nonresident_alien: bool = False,
    is_exempt: bool = False,
) -> tuple[float, float]:
    """Compute per-pay-period federal withholding via IRS Publication 15-T (2026) Worksheet 1A.

    Returns (withholding_per_period, marginal_rate).
    """
    periods = max(1, int(pay_periods or 26))
    if is_exempt:
        return 0.0, 0.0

    pub15t = rules.get("pub_15t") or get_tax_rules(2026)["pub_15t"]
    eff_fs = FilingStatus.SINGLE if is_nonresident_alien else filing_status
    table_key = _pub15t_table_key(eff_fs)
    table_group = "step2c_table" if step2_checkbox else "standard_table"
    brackets = pub15t[table_group][table_key]

    wages = max(0.0, float(annual_taxable_wages))
    nra_add = float(pub15t.get("nra_additional_amount", 16_100.0)) if is_nonresident_alien else 0.0
    adjusted_annual_wage = max(
        0.0,
        wages + nra_add + max(0.0, float(step4a_other_income)) - max(0.0, float(step4b_deductions)),
    )

    tentative_annual, marginal_rate = _eval_bracket_table(adjusted_annual_wage, brackets)
    tentative_per_period = tentative_annual / periods
    credit_per_period = max(0.0, float(step3_total)) / periods
    after_credits = max(0.0, tentative_per_period - credit_per_period)
    final_per_period = round(after_credits + max(0.0, float(step4c_extra_per_period)), 2)
    return final_per_period, marginal_rate


def calculate_w4(inp: TaxReturnInput) -> W4Result:
    """Compute 2026 Form W-4 Steps 1-4, Page 3/4 Worksheets, and Pub. 15-T Projection."""
    raw_fs = inp.filing_status
    is_nra = bool(inp.w4_is_nonresident_alien)
    # IRS Notice 1392: Nonresident aliens must select Single or Married Filing Separately.
    fs = FilingStatus.SINGLE if is_nra else raw_fs
    is_mfj = fs == FilingStatus.MFJ
    is_mfs = fs == FilingStatus.MFS

    rules = get_tax_rules(inp.tax_year)
    credits_rules = rules["credits"]
    sch1a_rules = rules["schedule_1a"]
    sch1_rules = rules["schedule_1"]
    sch_a_rules = rules["schedule_a"]
    std_rules = rules["standard_deduction"]
    rate_schedules = rules["tax_rate_schedules"]

    warnings: list[str] = []

    # --- Step 1: Pay periodicity, pre-tax payroll deductions & active jobs ---
    pay_periods = max(1, int(inp.w4_pay_periods_per_year or 26))
    if inp.w4_remaining_pay_periods is None:
        remaining_periods = pay_periods
    else:
        remaining_periods = max(0, min(pay_periods, int(inp.w4_remaining_pay_periods)))

    gross_per_period = max(0.0, float(inp.w4_gross_pay_per_period or 0.0))
    pretax_per_period = max(0.0, float(inp.w4_pretax_deductions_per_period or 0.0))
    annual_pretax = round(pretax_per_period * pay_periods, 2)
    ytd_fed_withheld = max(0.0, float(inp.w4_ytd_fed_withheld or 0.0))

    if gross_per_period > 0:
        job1_gross_annual = round(gross_per_period * pay_periods, 2)
    else:
        job1_gross_annual = max(0.0, float(inp.w4_job1_annual_wages or 0.0))

    job2_annual = max(0.0, float(inp.w4_job2_annual_wages or 0.0))
    job3_annual = max(0.0, float(inp.w4_job3_annual_wages or 0.0))

    # Strictly synchronize Step 1 & Step 2 with visible W-4 inputs (no silent hidden W-2 fallback).
    # Available W-2 totals are exposed as metadata so the UI can offer an explicit 1-click import.
    w2_available_jobs = sorted(
        [round(max(0.0, float(w.wages_box1 or 0.0)), 2) for w in inp.w2s if float(w.wages_box1 or 0.0) > 0.0],
        reverse=True,
    )
    w2_available_total = round(sum(w2_available_jobs), 2)
    w2_available_withheld = round(
        sum(max(0.0, float(w.fed_withheld_box2 or 0.0)) for w in inp.w2s), 2
    )

    if job1_gross_annual > 0:
        job1_taxable_annual = round(max(0.0, job1_gross_annual - annual_pretax), 2)
        raw_jobs = [job1_taxable_annual, job2_annual, job3_annual]
        active_jobs = sorted([j for j in raw_jobs if j > 0], reverse=True)
    else:
        job1_taxable_annual = 0.0
        active_jobs = sorted([j for j in (job2_annual, job3_annual) if j > 0], reverse=True)

    if annual_pretax > 0 and job1_gross_annual > 0:
        warnings.append("pretax_no_double_count")

    if ytd_fed_withheld > 0 and remaining_periods == pay_periods:
        warnings.append("ytd_with_full_year_periods")

    total_taxable_wages_annual = round(sum(active_jobs), 2)

    # --- Exempt validation (2026 checkbox between Step 4 and Step 5) ---
    exempt_requested = bool(inp.w4_exempt)
    exempt_eligibility_confirmed = bool(inp.w4_exempt_prior_zero_tax and inp.w4_exempt_current_zero_tax)
    if is_nra:
        warnings.append("nra_notice_1392")
        if exempt_requested:
            warnings.append("exempt_blocked_nra")
    exempt_effective = exempt_requested and not is_nra
    if exempt_effective and not exempt_eligibility_confirmed:
        warnings.append("exempt_needs_confirm")

    # --- Step 2: Multiple Jobs Mode (2a / 2b / 2c) ---
    raw_mode = str(inp.w4_step2_mode or "auto").strip().lower()
    if raw_mode not in ("auto", "none", "2a_estimator", "2b_worksheet", "2c_checkbox"):
        raw_mode = "auto"

    if raw_mode == "auto":
        if inp.w4_two_jobs_only_checkbox:
            step2_mode = "2c_checkbox"
        elif len(active_jobs) >= 2:
            step2_mode = "2b_worksheet"
        else:
            step2_mode = "none"
    else:
        step2_mode = raw_mode

    step2_checkbox = (step2_mode == "2c_checkbox") and not exempt_effective

    line1 = 0.0
    line2a = 0.0
    line2b = 0.0
    line2c = 0.0

    if step2_mode == "2b_worksheet" and not exempt_effective:
        if len(active_jobs) == 2:
            line1 = lookup_w4_multiple_jobs_table(active_jobs[0], active_jobs[1], fs)
        elif len(active_jobs) >= 3:
            line2a = lookup_w4_multiple_jobs_table(active_jobs[0], active_jobs[1], fs)
            line2b = lookup_w4_multiple_jobs_table(active_jobs[0] + active_jobs[1], active_jobs[2], fs)
            line2c = line2a + line2b

    annual_extra_from_step2 = line2c if line2c > 0 else line1
    step2_extra_per_period = (
        round(annual_extra_from_step2 / pay_periods, 2)
        if (annual_extra_from_step2 > 0 and not exempt_effective)
        else 0.0
    )

    jobs_over_120k = sum(1 for j in active_jobs if j > 120_000.0)
    if bool(inp.w4_more_than_3_jobs) or len(active_jobs) > 3 or jobs_over_120k > 1:
        warnings.append("over_3_jobs_or_120k")

    has_se_income = bool(inp.form_1099_necs) or (float(inp.sch_c_gross_receipts or 0.0) > 0.0)
    if has_se_income and step2_mode != "2a_estimator":
        warnings.append("se_income_use_estimator")

    # --- Step 3: Dependents & Other Credits (2026: $2,200 / $500) ---
    # Strict IRS < 17 age-at-year-end validation (even if qualifies_ctc was ticked manually on profile).
    raw_step4a = round(max(0.0, float(inp.w4_other_income_step4a or 0.0)), 2)
    total_income_est = total_taxable_wages_annual + raw_step4a
    ctc_eligible_thresh = float(credits_rules["ctc_phaseout_threshold"]["mfj" if is_mfj else "other"])
    ctc_amt = float(credits_rules["ctc_amount"])
    odc_amt = float(credits_rules["odc_amount"])
    child_count = 0
    other_count = 0
    excluded_missing_ssn = 0
    step3_from_profile = len(inp.dependents) > 0
    step3_dependents_audit: list[dict[str, Any]] = []
    any_turning_17_next = False
    any_aged_out = False
    any_missing_dob = False

    for idx_dep, dep in enumerate(inp.dependents):
        dep_label = (dep.first_name or "").strip() or f"Dependent #{idx_dep + 1}"
        age = age_at_end_of_year(dep.dob, inp.tax_year)
        credit_for_dep = 0.0
        status = "odc_ok"

        if age is not None and age >= 17:
            # Strictly disqualified from Step 3(a) CTC ($2,200); reclassify to Step 3(b) ODC ($500) if eligible.
            if dep.qualifies_ctc or age == 17:
                any_aged_out = True
            status = "aged_out_to_odc"
            if not exempt_effective and total_income_est <= ctc_eligible_thresh:
                if dep.qualifies_odc or dep.is_us_citizen_national_resident or dep.qualifies_ctc:
                    other_count += 1
                    credit_for_dep = odc_amt
        elif age is not None and age < 17:
            is_eligible_res = dep.is_us_citizen_national_resident or dep.qualifies_ctc
            if is_eligible_res and dep.has_valid_ssn:
                status = "ctc_last_year_16" if age == 16 else "ctc_ok"
                if age == 16:
                    any_turning_17_next = True
                if not exempt_effective and total_income_est <= ctc_eligible_thresh:
                    child_count += 1
                    credit_for_dep = ctc_amt
            elif is_eligible_res and not dep.has_valid_ssn:
                status = "missing_ssn"
                if not exempt_effective and total_income_est <= ctc_eligible_thresh:
                    excluded_missing_ssn += 1
                    if dep.is_us_citizen_national_resident:
                        other_count += 1
                        credit_for_dep = odc_amt
            elif dep.qualifies_odc or dep.is_us_citizen_national_resident:
                status = "odc_ok"
                if not exempt_effective and total_income_est <= ctc_eligible_thresh:
                    other_count += 1
                    credit_for_dep = odc_amt
        else:
            # Missing DOB: warn user to enter DOB to verify <17 limit
            any_missing_dob = True
            status = "missing_dob"
            if not exempt_effective and total_income_est <= ctc_eligible_thresh:
                if dep.qualifies_ctc and dep.has_valid_ssn:
                    child_count += 1
                    credit_for_dep = ctc_amt
                elif dep.qualifies_ctc and not dep.has_valid_ssn:
                    excluded_missing_ssn += 1
                    status = "missing_ssn"
                    if dep.is_us_citizen_national_resident:
                        other_count += 1
                        credit_for_dep = odc_amt
                elif dep.qualifies_odc or dep.is_us_citizen_national_resident:
                    other_count += 1
                    credit_for_dep = odc_amt

        step3_dependents_audit.append({
            "label": dep_label,
            "dob": (dep.dob or "").strip(),
            "age_at_year_end": age,
            "status": status,
            "credit_amount": credit_for_dep,
            "tax_year": int(inp.tax_year),
        })

    if excluded_missing_ssn > 0:
        warnings.append("step3_missing_ssn")
    if any_turning_17_next:
        warnings.append("step3_dep_turning_17_next_year")
    if any_aged_out:
        warnings.append("step3_dep_aged_out")
    if any_missing_dob:
        warnings.append("step3_dep_missing_dob")

    child_credit = 0.0 if exempt_effective else child_count * ctc_amt
    other_credit = 0.0 if exempt_effective else other_count * odc_amt
    step3_other = 0.0 if exempt_effective else round(max(0.0, float(inp.w4_other_credits_step3 or 0.0)), 2)
    step3_total = round(child_credit + other_credit + step3_other, 2)

    # --- Step 4(b): Expanded 2026 Deductions Worksheet (15 lines, Page 4) ---
    tips_limit_income = float(sch1a_rules["tips_ot_magi_thresh"]["mfj" if is_mfj else "other"])
    total_tips_est = sum(max(0.0, w.qualified_tips_tp) for w in inp.w2s) + sum(
        max(0.0, n.qualified_tips) for n in inp.form_1099_necs
    )
    ws_1a = (
        min(float(sch1a_rules["tips_cap"]), total_tips_est)
        if (total_income_est < tips_limit_income and not is_mfs)
        else 0.0
    )

    ot_cap = float(sch1a_rules["ot_cap"]["mfj" if is_mfj else "other"])
    total_ot_est = sum(max(0.0, w.qualified_overtime_tt) for w in inp.w2s) + sum(
        max(0.0, n.qualified_overtime) for n in inp.form_1099_necs
    )
    ws_1b = (
        min(ot_cap, total_ot_est)
        if (total_income_est < tips_limit_income and not is_mfs)
        else 0.0
    )

    car_limit_income = float(sch1a_rules["car_magi_thresh"]["mfj" if is_mfj else "other"])
    car_int_est = sum(max(0.0, v.interest_paid_1098vli - v.deducted_elsewhere) for v in inp.vehicle_loans)
    ws_1c = min(float(sch1a_rules["car_cap"]), car_int_est) if total_income_est < car_limit_income else 0.0
    ws_2 = ws_1a + ws_1b + ws_1c

    senior_limit = float(sch1a_rules["senior_magi_thresh"]["mfj" if is_mfj else "other"])
    senior_bonus = float(sch1a_rules["senior_bonus_per_person"])
    tp_is_senior = inp.taxpayer.is_senior_for_year(inp.tax_year)
    sp_is_senior = inp.spouse.is_senior_for_year(inp.tax_year)
    ws_3a = senior_bonus if (tp_is_senior and total_income_est < senior_limit and not is_mfs) else 0.0
    ws_3b = (
        senior_bonus
        if (is_mfj and sp_is_senior and inp.spouse.has_valid_ssn and total_income_est < senior_limit)
        else 0.0
    )
    ws_4 = ws_3a + ws_3b

    sl_max = float(sch1_rules["student_loan_max"])
    educator_max = float(sch1_rules["educator_expense_max"])  # $350 in 2026
    ws_5 = max(
        0.0,
        min(sl_max, max(0.0, inp.sch1_student_loan_interest_paid))
        + max(0.0, inp.sch1_trad_ira_contrib_taxpayer)
        + (max(0.0, inp.sch1_trad_ira_contrib_spouse) if is_mfj else 0.0)
        + min(educator_max, max(0.0, inp.sch1_educator_expenses_taxpayer))
        + (min(educator_max, max(0.0, inp.sch1_educator_expenses_spouse)) if is_mfj else 0.0)
        + max(0.0, inp.sch1_alimony_paid)
        + max(0.0, inp.sch1_hsa_deduction_8889),
    )

    # Lines 6a-6e: use explicit W-4 itemized inputs if any provided; otherwise auto-sync from Schedule A / 1098
    manual_itemized_any = any(
        max(0.0, float(v or 0.0)) > 0.0
        for v in (
            inp.w4_itemized_medical,
            inp.w4_itemized_salt,
            inp.w4_itemized_mortgage_interest,
            inp.w4_itemized_charity,
            inp.w4_itemized_other,
        )
    )
    if manual_itemized_any:
        itemized_auto_synced = False
        raw_med = max(0.0, float(inp.w4_itemized_medical or 0.0))
        raw_salt = max(0.0, float(inp.w4_itemized_salt or 0.0))
        raw_mort = max(0.0, float(inp.w4_itemized_mortgage_interest or 0.0))
        raw_char = max(0.0, float(inp.w4_itemized_charity or 0.0))
        raw_oth = max(0.0, float(inp.w4_itemized_other or 0.0))
    else:
        raw_med = max(0.0, float(inp.sch_a_medical_expenses or 0.0))
        prop_1098 = sum(max(0.0, float(m.property_taxes_box10 or 0.0)) for m in inp.form_1098_mortgages)
        raw_salt = max(
            0.0,
            float(inp.sch_a_state_local_income_or_sales_tax or 0.0)
            + float(inp.sch_a_real_estate_taxes or 0.0)
            + prop_1098
            + float(inp.sch_a_personal_property_taxes or 0.0),
        )
        mort_1098 = sum(
            max(0.0, float(m.mortgage_interest_box1 or 0.0) - max(0.0, float(m.refund_of_overpaid_interest_box4 or 0.0)))
            + max(0.0, float(m.points_paid_box6 or 0.0))
            for m in inp.form_1098_mortgages
        )
        raw_mort = max(
            0.0,
            mort_1098
            + float(inp.sch_a_mortgage_interest_not_1098 or 0.0)
            + float(inp.sch_a_points_not_1098 or 0.0),
        )
        raw_char = max(
            0.0,
            float(inp.sch_a_charity_cash or 0.0) + float(inp.sch_a_charity_noncash or 0.0),
        )
        raw_oth = max(
            0.0,
            float(inp.sch_a_casualty_loss_4684 or 0.0)
            + float(inp.sch_a_other_deductions_17z or 0.0)
            + float(inp.net_qualified_disaster_loss or 0.0),
        )
        itemized_auto_synced = any(v > 0.0 for v in (raw_med, raw_salt, raw_mort, raw_char, raw_oth))

    ws_6a = max(0.0, raw_med - 0.075 * total_income_est)
    salt_income_thresh = float(sch_a_rules["salt_phaseout_thresh"]["mfs" if is_mfs else "other"])
    salt_cap = float(sch_a_rules["salt_base_cap"]["mfs" if is_mfs else "other"])
    ws_6b = min(salt_cap, raw_salt) if total_income_est < salt_income_thresh else 0.0
    ws_6c = raw_mort
    ws_6d = max(0.0, raw_char - 0.005 * total_income_est)
    ws_6e = raw_oth
    ws_7 = ws_6a + ws_6b + ws_6c + ws_6d + ws_6e

    # Official 2026 Page 4 Line 8a / 8b / 9 / 10:
    # "If line 4 is greater than line 8a, enter -0- here and on line 10. Skip line 9."
    ws_8a = total_income_est
    ws_9 = float(sch_a_rules["bracket_37_start"][fs.value])
    if ws_4 > ws_8a:
        ws_8b = 0.0
        ws_10 = 0.0
    else:
        ws_8b = ws_8a - ws_4
        ws_10 = ws_7 if ws_9 > ws_8b else round(ws_7 * 0.94, 2)

    ws_11 = float(std_rules["base"][fs.value])
    charity_cap = float(std_rules["non_itemizer_charity_cap"]["mfj" if is_mfj else "other"])
    ws_12 = min(charity_cap, max(0.0, float(inp.non_itemizer_cash_charity or 0.0)))
    ws_13 = ws_11 + ws_12
    ws_14 = max(0.0, ws_10 - ws_11) if ws_10 > ws_13 else ws_12
    ws_15 = round(ws_2 + ws_4 + ws_5 + ws_14, 2)

    # IRS 2026 Page 2 rule: when Exempt is checked, Steps 2, 3, and 4 must remain blank/zero.
    step4a = 0.0 if exempt_effective else raw_step4a
    step4b = 0.0 if exempt_effective else ws_15
    step4c_voluntary = max(0.0, float(inp.w4_extra_withholding_step4c or 0.0))
    step4c = 0.0 if exempt_effective else round(step2_extra_per_period + step4c_voluntary, 2)

    # --- Annual Projected Tax (Unified with official Form 1040 Tax Table / Worksheet) & Pub. 15-T Projection ---
    effective_std_for_tax = 0.0 if is_nra else ws_11
    total_deductions_for_tax = effective_std_for_tax + ws_15
    projected_taxable_income = round_irs(
        max(0.0, total_income_est - total_deductions_for_tax), inp.round_whole_dollars
    )
    _, marginal_rate = _eval_bracket_table(
        projected_taxable_income, rate_schedules[fs.value]
    )
    tax_before_credits = round_irs(
        lookup_tax_table_or_worksheet(projected_taxable_income, fs, tax_year=inp.tax_year),
        inp.round_whole_dollars,
    )
    # Use un-zeroed Step 3 credits when estimating true tax liability even if user toggled Exempt
    true_credits = (
        (child_count * float(credits_rules["ctc_amount"]))
        + (other_count * float(credits_rules["odc_amount"]))
        + max(0.0, float(inp.w4_other_credits_step3 or 0.0))
    )
    projected_annual_tax = round_irs(max(0.0, tax_before_credits - true_credits), inp.round_whole_dollars)

    if exempt_effective and projected_annual_tax > 0.0:
        warnings.append("exempt_inconsistent_with_tax")

    # Baseline withholding WITHOUT W-4 changes (Standard Pub. 15-T table on each active job, no Steps 2c/3/4)
    baseline_wh_per_period = 0.0
    for job_wages in active_jobs:
        job_wh, _ = project_pub15t_withholding_per_period(
            job_wages,
            fs,
            pay_periods,
            rules,
            is_nonresident_alien=is_nra,
            is_exempt=False,
        )
        baseline_wh_per_period += job_wh
    baseline_wh_per_period = round(baseline_wh_per_period, 2)
    projected_wh_no_changes = round(ytd_fed_withheld + baseline_wh_per_period * remaining_periods, 2)

    # Projected withholding WITH this W-4 applied to highest-paying job (+ secondary jobs with Steps 3 & 4b = 0)
    w4_wh_per_period = 0.0
    for idx, job_wages in enumerate(active_jobs):
        if idx == 0:
            job_wh, _ = project_pub15t_withholding_per_period(
                job_wages,
                fs,
                pay_periods,
                rules,
                step2_checkbox=step2_checkbox,
                step3_total=step3_total,
                step4a_other_income=step4a,
                step4b_deductions=step4b,
                step4c_extra_per_period=step4c,
                is_nonresident_alien=is_nra,
                is_exempt=exempt_effective,
            )
        else:
            job_wh, _ = project_pub15t_withholding_per_period(
                job_wages,
                fs,
                pay_periods,
                rules,
                step2_checkbox=step2_checkbox,
                step3_total=0.0,
                step4a_other_income=0.0,
                step4b_deductions=0.0,
                step4c_extra_per_period=0.0,
                is_nonresident_alien=is_nra,
                is_exempt=exempt_effective,
            )
        w4_wh_per_period += job_wh
    w4_wh_per_period = round(w4_wh_per_period, 2)
    projected_wh_with_w4 = round(ytd_fed_withheld + w4_wh_per_period * remaining_periods, 2)

    projected_balance_no_changes = round(projected_annual_tax - projected_wh_no_changes, 2)
    projected_balance_with_w4 = round(projected_annual_tax - projected_wh_with_w4, 2)

    recommended_step4c_adj = 0.0
    recommended_step3_inc = 0.0
    recommended_step4b_inc = 0.0
    remaining_step3_addl = 0.0
    remaining_step4b_addl = 0.0

    if remaining_periods == 0:
        adjustment_direction = "no_periods_left"
        warnings.append("zero_remaining_periods")
    elif exempt_effective:
        adjustment_direction = "exempt"
    elif projected_balance_no_changes > 50.0:
        adjustment_direction = "deficit"
        recommended_step4c_adj = round(projected_balance_no_changes / remaining_periods, 2)
    elif projected_balance_no_changes < -50.0:
        adjustment_direction = "surplus"
        surplus = abs(projected_balance_no_changes)
        annualized_surplus = surplus * (pay_periods / remaining_periods)
        recommended_step3_inc = round(annualized_surplus, 2)
        recommended_step4b_inc = (
            round(annualized_surplus / marginal_rate, 2) if marginal_rate > 0 else 0.0
        )
        if projected_balance_with_w4 < -50.0:
            rem_surplus = abs(projected_balance_with_w4)
            rem_annualized = rem_surplus * (pay_periods / remaining_periods)
            remaining_step3_addl = round(rem_annualized, 2)
            remaining_step4b_addl = (
                round(rem_annualized / marginal_rate, 2) if marginal_rate > 0 else 0.0
            )
    else:
        adjustment_direction = "balanced"

    nra_note_text = "NRA" if is_nra else ""
    secondary_job_fields = {
        "step1_filing_status": fs.value,
        "step2_checkbox": step2_checkbox,
        "step3_total": 0.0,
        "step4a_other_income": 0.0,
        "step4b_deductions": 0.0,
        "step4c_extra_withholding_per_period": 0.0,
        "exempt_written": False,
        "nra_note_text": nra_note_text,
    }

    return W4Result(
        step1_filing_status=fs,
        step2_mode=step2_mode,
        step2_checkbox=step2_checkbox,
        step2_worksheet_line1=line1,
        step2_worksheet_line2a=line2a,
        step2_worksheet_line2b=line2b,
        step2_worksheet_line2c=line2c,
        step2_pay_periods=pay_periods,
        step2_remaining_pay_periods=remaining_periods,
        step2_extra_per_period=step2_extra_per_period,
        step3_qualifying_children_count=child_count,
        step3_qualifying_children_credit=round(child_credit, 2),
        step3_other_dependents_count=other_count,
        step3_other_dependents_credit=round(other_credit, 2),
        step3_other_credits=step3_other,
        step3_excluded_missing_ssn_count=excluded_missing_ssn,
        step3_total=step3_total,
        step3_from_profile_1040=step3_from_profile,
        step4a_other_income=step4a,
        step4b_deductions=step4b,
        step4c_extra_withholding_per_period=step4c,
        exempt_written=exempt_effective,
        exempt_requested=exempt_requested,
        exempt_eligibility_confirmed=exempt_eligibility_confirmed,
        is_nonresident_alien=is_nra,
        nra_note_text=nra_note_text,
        job1_gross_annual=round(job1_gross_annual, 2),
        annual_pretax_deductions=annual_pretax,
        job1_taxable_annual=round(job1_taxable_annual, 2),
        active_jobs_count=len(active_jobs),
        total_taxable_wages_annual=total_taxable_wages_annual,
        ytd_fed_withheld=round(ytd_fed_withheld, 2),
        projected_annual_tax=projected_annual_tax,
        marginal_tax_rate=marginal_rate,
        baseline_withholding_per_period=baseline_wh_per_period,
        projected_withholding_no_changes=projected_wh_no_changes,
        w4_withholding_per_period=w4_wh_per_period,
        projected_withholding_with_w4=projected_wh_with_w4,
        projected_balance_no_changes=projected_balance_no_changes,
        projected_balance_with_w4=projected_balance_with_w4,
        adjustment_direction=adjustment_direction,
        recommended_step4c_adjustment=recommended_step4c_adj,
        recommended_step3_increase=recommended_step3_inc,
        recommended_step4b_increase=recommended_step4b_inc,
        remaining_step3_additional=remaining_step3_addl,
        remaining_step4b_additional=remaining_step4b_addl,
        w2_available_total=w2_available_total,
        w2_available_withheld=w2_available_withheld,
        w2_available_jobs=w2_available_jobs,
        step3_dependents_audit=step3_dependents_audit,
        ws_line1a_tips=round(ws_1a, 2),
        ws_line1b_overtime=round(ws_1b, 2),
        ws_line1c_car_interest=round(ws_1c, 2),
        ws_line2_sch1a_subtotal=round(ws_2, 2),
        ws_line3a_tp_senior=ws_3a,
        ws_line3b_sp_senior=ws_3b,
        ws_line4_senior_subtotal=ws_4,
        ws_line5_sch1_adjustments=round(ws_5, 2),
        ws_line6a_medical=round(ws_6a, 2),
        ws_line6b_salt=round(ws_6b, 2),
        ws_line6c_mortgage=round(ws_6c, 2),
        ws_line6d_charity=round(ws_6d, 2),
        ws_line6e_other=round(ws_6e, 2),
        ws_line7_itemized_sum=round(ws_7, 2),
        ws_line8a_total_income=round(ws_8a, 2),
        ws_line8b_net_income=round(ws_8b, 2),
        ws_line9_phaseout_limit=ws_9,
        ws_line10_limited_itemized=round(ws_10, 2),
        ws_line11_std_ded=ws_11,
        ws_line12_cash_charity=round(ws_12, 2),
        ws_line13_std_plus_charity=round(ws_13, 2),
        ws_line14_excess_deductions=round(ws_14, 2),
        ws_line15_total_step4b=ws_15,
        ws_itemized_auto_synced=itemized_auto_synced,
        secondary_job_fields=secondary_job_fields,
        warnings=warnings,
    )
