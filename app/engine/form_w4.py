"""2026 Form W-4 (Employee's Withholding Certificate) Calculator."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .models import FilingStatus, TaxReturnInput, age_at_end_of_year
from .rules_loader import get_tax_rules


# Page 5 Lookup Tables (lower-paying job brackets along columns)
_LOWER_JOB_BINS: list[tuple[float, float]] = [
    (0.0, 9_999.0),
    (10_000.0, 19_999.0),
    (20_000.0, 29_999.0),
    (30_000.0, 39_999.0),
    (40_000.0, 49_999.0),
    (50_000.0, 59_999.0),
    (60_000.0, 69_999.0),
    (70_000.0, 79_999.0),
    (80_000.0, 89_999.0),
    (90_000.0, 99_999.0),
    (100_000.0, 109_999.0),
    (110_000.0, float("inf")),
]

# 2026 Multiple Jobs Table: Married Filing Jointly or Qualifying Surviving Spouse
_W4_TABLE_MFJ: list[tuple[float, float, list[int]]] = [
    (0.0, 9_999.0, [0, 0, 480, 850, 850, 1020, 1020, 1020, 1020, 1020, 1020, 1020]),
    (10_000.0, 19_999.0, [0, 480, 1480, 1850, 2050, 2220, 2220, 2220, 2220, 2220, 2220, 2620]),
    (20_000.0, 29_999.0, [480, 1480, 2480, 3050, 3250, 3420, 3420, 3420, 3420, 3420, 3820, 4820]),
    (30_000.0, 39_999.0, [850, 1850, 3050, 3620, 3820, 3990, 3990, 3990, 3990, 4390, 5390, 6390]),
    (40_000.0, 49_999.0, [850, 2050, 3250, 3820, 4020, 4190, 4190, 4190, 4590, 5590, 6590, 7590]),
    (50_000.0, 59_999.0, [1020, 2220, 3420, 3990, 4190, 4360, 4360, 4760, 5760, 6760, 7760, 8760]),
    (60_000.0, 69_999.0, [1020, 2220, 3420, 3990, 4190, 4360, 4760, 5760, 6760, 7760, 8760, 9760]),
    (70_000.0, 79_999.0, [1020, 2220, 3420, 3990, 4190, 4760, 5760, 6760, 7760, 8760, 9760, 10760]),
    (80_000.0, 99_999.0, [1020, 2220, 3420, 4240, 5440, 6610, 7610, 8610, 9610, 10610, 11610, 12610]),
    (100_000.0, 149_999.0, [1870, 4070, 6270, 7840, 9040, 10210, 11210, 12210, 13210, 14210, 15360, 16560]),
    (150_000.0, 239_999.0, [1870, 4100, 6500, 8270, 9670, 11040, 12240, 13440, 14640, 15840, 17040, 18240]),
    (240_000.0, 319_999.0, [2040, 4440, 6840, 8610, 10010, 11380, 12580, 13780, 14980, 16180, 17380, 18580]),
    (320_000.0, 364_999.0, [2040, 4440, 6840, 8610, 10010, 11380, 12580, 13860, 15860, 17860, 19860, 21860]),
    (365_000.0, 524_999.0, [2720, 5920, 9390, 12260, 14760, 17230, 19530, 21830, 24130, 26430, 28730, 31030]),
    (525_000.0, float("inf"), [3140, 6840, 10540, 13610, 16310, 18980, 21480, 23980, 26480, 28980, 31480, 33990]),
]

# 2026 Multiple Jobs Table: Single or Married Filing Separately
_W4_TABLE_SINGLE_MFS: list[tuple[float, float, list[int]]] = [
    (0.0, 9_999.0, [90, 850, 1020, 1020, 1020, 1070, 1870, 1870, 1870, 1870, 1870, 1970]),
    (10_000.0, 19_999.0, [850, 1780, 1980, 1980, 2030, 3030, 3830, 3830, 3830, 3830, 3930, 4130]),
    (20_000.0, 29_999.0, [1020, 1980, 2180, 2230, 3230, 4230, 5030, 5030, 5030, 5130, 5330, 5530]),
    (30_000.0, 39_999.0, [1020, 1980, 2230, 3230, 4230, 5230, 6030, 6030, 6130, 6330, 6530, 6730]),
    (40_000.0, 59_999.0, [1020, 2880, 4080, 5080, 6080, 7080, 7950, 8150, 8350, 8550, 8750, 8950]),
    (60_000.0, 79_999.0, [1870, 3830, 5030, 6030, 7100, 8300, 9300, 9500, 9700, 9900, 10100, 10300]),
    (80_000.0, 99_999.0, [1870, 3830, 5100, 6300, 7500, 8700, 9700, 9900, 10100, 10300, 10500, 10700]),
    (100_000.0, 124_999.0, [2030, 4190, 5590, 6790, 7990, 9190, 10190, 10390, 10590, 10940, 11940, 12940]),
    (125_000.0, 149_999.0, [2040, 4200, 5600, 6800, 8000, 9200, 10200, 10950, 11950, 12950, 13950, 14950]),
    (150_000.0, 174_999.0, [2040, 4200, 5600, 6800, 8150, 10150, 11950, 12950, 13950, 14950, 16170, 17470]),
    (175_000.0, 199_999.0, [2040, 4200, 6150, 8150, 10150, 12150, 13950, 15020, 16320, 17620, 18920, 20220]),
    (200_000.0, 249_999.0, [2720, 5680, 7880, 10140, 12440, 14740, 16840, 18140, 19440, 20740, 22040, 23340]),
    (250_000.0, 449_999.0, [2970, 6230, 8730, 11030, 13330, 15630, 17730, 19030, 20330, 21630, 22930, 24240]),
    (450_000.0, float("inf"), [3140, 6600, 9300, 11800, 14300, 16800, 19100, 20600, 22100, 23600, 25100, 26610]),
]

# 2026 Multiple Jobs Table: Head of Household
_W4_TABLE_HOH: list[tuple[float, float, list[int]]] = [
    (0.0, 9_999.0, [0, 280, 850, 950, 1020, 1020, 1020, 1020, 1560, 1870, 1870, 1870]),
    (10_000.0, 19_999.0, [280, 1280, 1950, 2150, 2220, 2220, 2220, 2760, 3760, 4070, 4070, 4210]),
    (20_000.0, 29_999.0, [850, 1950, 2720, 2920, 2980, 2980, 3520, 4520, 5520, 5830, 5980, 6180]),
    (30_000.0, 39_999.0, [950, 2150, 2920, 3120, 3180, 3720, 4720, 5720, 6720, 7180, 7380, 7580]),
    (40_000.0, 59_999.0, [1020, 2220, 2980, 3570, 4640, 5640, 6640, 7750, 8950, 9460, 9660, 9860]),
    (60_000.0, 79_999.0, [1020, 2610, 4370, 5570, 6640, 7750, 8950, 10150, 11350, 11860, 12060, 12260]),
    (80_000.0, 99_999.0, [1870, 4070, 5830, 7150, 8410, 9610, 10810, 12010, 13210, 13720, 13920, 14120]),
    (100_000.0, 124_999.0, [1870, 4270, 6230, 7630, 8900, 10100, 11300, 12500, 13700, 14210, 14720, 15720]),
    (125_000.0, 149_999.0, [2040, 4440, 6400, 7800, 9070, 10270, 11470, 12670, 14580, 15890, 16890, 17890]),
    (150_000.0, 174_999.0, [2040, 4440, 6400, 7800, 9070, 10580, 12580, 14580, 16580, 17890, 18890, 20170]),
    (175_000.0, 199_999.0, [2040, 4440, 6400, 8510, 10580, 12580, 14580, 16580, 18710, 20320, 21620, 22920]),
    (200_000.0, 249_999.0, [2720, 5920, 8680, 10900, 13270, 15570, 17870, 20170, 22470, 24080, 25380, 26680]),
    (250_000.0, 449_999.0, [2970, 6470, 9540, 12040, 14410, 16710, 19010, 21310, 23610, 25220, 26520, 27820]),
    (450_000.0, float("inf"), [3140, 6840, 10110, 12810, 15380, 17880, 20380, 22880, 25380, 27190, 28690, 30190]),
]


@dataclass
class W4Result:
    step1_filing_status: FilingStatus
    step2_checkbox: bool
    step2_worksheet_line1: float
    step2_worksheet_line2a: float
    step2_worksheet_line2b: float
    step2_worksheet_line2c: float
    step2_pay_periods: int
    step2_extra_per_period: float

    step3_qualifying_children_count: int
    step3_qualifying_children_credit: float
    step3_other_dependents_count: int
    step3_other_dependents_credit: float
    step3_other_credits: float
    step3_total: float

    step4a_other_income: float
    step4b_deductions: float
    step4c_extra_withholding_per_period: float
    exempt_written: bool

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
    ws_line8b_net_income: float
    ws_line9_phaseout_limit: float
    ws_line10_limited_itemized: float
    ws_line11_std_ded: float
    ws_line12_cash_charity: float
    ws_line14_excess_deductions: float
    ws_line15_total_step4b: float

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["step1_filing_status"] = self.step1_filing_status.value
        return d


def lookup_w4_multiple_jobs_table(
    higher_wages: float,
    lower_wages: float,
    filing_status: FilingStatus,
) -> float:
    """Lookup annual amount in 2026 Form W-4 Page 5 Multiple Jobs Tables."""
    if higher_wages <= 0 or lower_wages <= 0:
        return 0.0
    # Ensure higher >= lower per IRS instructions
    high = max(higher_wages, lower_wages)
    low = min(higher_wages, lower_wages)

    if filing_status in (FilingStatus.MFJ, FilingStatus.QSS):
        table = _W4_TABLE_MFJ
    elif filing_status == FilingStatus.HOH:
        table = _W4_TABLE_HOH
    else:
        table = _W4_TABLE_SINGLE_MFS

    col_idx = len(_LOWER_JOB_BINS) - 1
    for i, (c_lo, c_hi) in enumerate(_LOWER_JOB_BINS):
        if c_lo <= low <= c_hi:
            col_idx = i
            break

    for r_lo, r_hi, row_vals in table:
        if r_lo <= high <= r_hi:
            return float(row_vals[col_idx])
    return float(table[-1][2][col_idx])


def calculate_w4(inp: TaxReturnInput) -> W4Result:
    """Compute 2026 Form W-4 Steps 1-4 and Page 3/4 Worksheets."""
    fs = inp.filing_status
    is_mfj = fs == FilingStatus.MFJ
    is_mfs = fs == FilingStatus.MFS

    # --- Step 2: Multiple Jobs Worksheet ---
    jobs = sorted(
        [max(0.0, inp.w4_job1_annual_wages), max(0.0, inp.w4_job2_annual_wages), max(0.0, inp.w4_job3_annual_wages)],
        reverse=True,
    )
    active_jobs = [j for j in jobs if j > 0]
    if not active_jobs and inp.w2s:
        active_jobs = sorted([max(0.0, w.wages_box1) for w in inp.w2s if w.wages_box1 > 0], reverse=True)

    line1 = 0.0
    line2a = 0.0
    line2b = 0.0
    line2c = 0.0

    if not inp.w4_two_jobs_only_checkbox:
        if len(active_jobs) == 2:
            line1 = lookup_w4_multiple_jobs_table(active_jobs[0], active_jobs[1], fs)
        elif len(active_jobs) >= 3:
            line2a = lookup_w4_multiple_jobs_table(active_jobs[0], active_jobs[1], fs)
            line2b = lookup_w4_multiple_jobs_table(active_jobs[0] + active_jobs[1], active_jobs[2], fs)
            line2c = line2a + line2b

    pay_periods = max(1, int(inp.w4_pay_periods_per_year or 26))
    annual_extra_from_step2 = line2c if line2c > 0 else line1
    step2_extra_per_period = round(annual_extra_from_step2 / pay_periods, 2) if annual_extra_from_step2 > 0 else 0.0

    rules = get_tax_rules(inp.tax_year)
    credits_rules = rules["credits"]
    sch1a_rules = rules["schedule_1a"]
    sch1_rules = rules["schedule_1"]
    sch_a_rules = rules["schedule_a"]
    std_rules = rules["standard_deduction"]

    # --- Step 3: Dependents & Other Credits ---
    total_income_est = sum(active_jobs) + max(0.0, inp.w4_other_income_step4a)
    ctc_eligible_thresh = float(credits_rules["ctc_phaseout_threshold"]["mfj" if is_mfj else "other"])
    child_count = 0
    other_count = 0
    if total_income_est <= ctc_eligible_thresh:
        for dep in inp.dependents:
            age = age_at_end_of_year(dep.dob, inp.tax_year)
            if dep.qualifies_ctc or (age is not None and age < 17 and dep.has_valid_ssn and dep.is_us_citizen_national_resident):
                child_count += 1
            elif dep.qualifies_odc or dep.is_us_citizen_national_resident:
                other_count += 1
    child_credit = child_count * float(credits_rules["ctc_amount"])
    other_credit = other_count * float(credits_rules["odc_amount"])
    step3_other = max(0.0, inp.w4_other_credits_step3)
    step3_total = child_credit + other_credit + step3_other

    # --- Step 4(b): Deductions Worksheet (Page 4) ---
    tips_limit_income = float(sch1a_rules["tips_ot_magi_thresh"]["mfj" if is_mfj else "other"])
    total_tips_est = sum(w.qualified_tips_tp for w in inp.w2s) + sum(n.qualified_tips for n in inp.form_1099_necs)
    ws_1a = min(float(sch1a_rules["tips_cap"]), max(0.0, total_tips_est)) if (total_income_est < tips_limit_income and not is_mfs) else 0.0

    ot_cap = float(sch1a_rules["ot_cap"]["mfj" if is_mfj else "other"])
    total_ot_est = sum(w.qualified_overtime_tt for w in inp.w2s) + sum(n.qualified_overtime for n in inp.form_1099_necs)
    ws_1b = min(ot_cap, max(0.0, total_ot_est)) if (total_income_est < tips_limit_income and not is_mfs) else 0.0

    car_limit_income = float(sch1a_rules["car_magi_thresh"]["mfj" if is_mfj else "other"])
    car_int_est = sum(max(0.0, v.interest_paid_1098vli - v.deducted_elsewhere) for v in inp.vehicle_loans)
    ws_1c = min(float(sch1a_rules["car_cap"]), car_int_est) if total_income_est < car_limit_income else 0.0
    ws_2 = ws_1a + ws_1b + ws_1c

    senior_limit = float(sch1a_rules["senior_magi_thresh"]["mfj" if is_mfj else "other"])
    senior_bonus = float(sch1a_rules["senior_bonus_per_person"])
    tp_is_senior = inp.taxpayer.is_senior_for_year(inp.tax_year)
    sp_is_senior = inp.spouse.is_senior_for_year(inp.tax_year)
    ws_3a = senior_bonus if (tp_is_senior and total_income_est < senior_limit and not is_mfs) else 0.0
    ws_3b = senior_bonus if (is_mfj and sp_is_senior and inp.spouse.has_valid_ssn and total_income_est < senior_limit) else 0.0
    ws_4 = ws_3a + ws_3b

    sl_max = float(sch1_rules["student_loan_max"])
    ws_5 = max(
        0.0,
        min(sl_max, inp.sch1_student_loan_interest_paid)
        + inp.sch1_trad_ira_contrib_taxpayer
        + (inp.sch1_trad_ira_contrib_spouse if is_mfj else 0.0)
        + min(300.0, inp.sch1_educator_expenses_taxpayer)
        + (min(300.0, inp.sch1_educator_expenses_spouse) if is_mfj else 0.0)
        + inp.sch1_alimony_paid
        + inp.sch1_hsa_deduction_8889,
    )

    ws_6a = max(0.0, inp.w4_itemized_medical - 0.075 * total_income_est)
    salt_income_thresh = float(sch_a_rules["salt_phaseout_thresh"]["mfs" if is_mfs else "other"])
    salt_cap = float(sch_a_rules["salt_base_cap"]["mfs" if is_mfs else "other"])
    ws_6b = min(salt_cap, max(0.0, inp.w4_itemized_salt)) if total_income_est < salt_income_thresh else 0.0
    ws_6c = max(0.0, inp.w4_itemized_mortgage_interest)
    ws_6d = max(0.0, inp.w4_itemized_charity - 0.005 * total_income_est)
    ws_6e = max(0.0, inp.w4_itemized_other)
    ws_7 = ws_6a + ws_6b + ws_6c + ws_6d + ws_6e

    ws_8b = max(0.0, total_income_est - ws_4)
    ws_9 = float(sch_a_rules["bracket_37_start"][fs.value])
    ws_10 = ws_7 if ws_9 > ws_8b else round(ws_7 * 0.94, 2)

    ws_11 = float(std_rules["base"][fs.value])
    charity_cap = float(std_rules["non_itemizer_charity_cap"]["mfj" if is_mfj else "other"])
    ws_12 = min(charity_cap, max(0.0, inp.non_itemizer_cash_charity))
    ws_13 = ws_11 + ws_12
    ws_14 = max(0.0, ws_10 - ws_11) if ws_10 > ws_13 else ws_12
    ws_15 = round(ws_2 + ws_4 + ws_5 + ws_14, 2)

    step4a = round(max(0.0, inp.w4_other_income_step4a), 2)
    step4c = round(step2_extra_per_period + max(0.0, inp.w4_extra_withholding_step4c), 2)

    return W4Result(
        step1_filing_status=fs,
        step2_checkbox=inp.w4_two_jobs_only_checkbox,
        step2_worksheet_line1=line1,
        step2_worksheet_line2a=line2a,
        step2_worksheet_line2b=line2b,
        step2_worksheet_line2c=line2c,
        step2_pay_periods=pay_periods,
        step2_extra_per_period=step2_extra_per_period,
        step3_qualifying_children_count=child_count,
        step3_qualifying_children_credit=child_credit,
        step3_other_dependents_count=other_count,
        step3_other_dependents_credit=other_credit,
        step3_other_credits=step3_other,
        step3_total=step3_total,
        step4a_other_income=step4a,
        step4b_deductions=ws_15,
        step4c_extra_withholding_per_period=step4c,
        exempt_written=inp.w4_exempt,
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
        ws_line8b_net_income=round(ws_8b, 2),
        ws_line9_phaseout_limit=ws_9,
        ws_line10_limited_itemized=round(ws_10, 2),
        ws_line11_std_ded=ws_11,
        ws_line12_cash_charity=round(ws_12, 2),
        ws_line14_excess_deductions=round(ws_14, 2),
        ws_line15_total_step4b=ws_15,
    )
