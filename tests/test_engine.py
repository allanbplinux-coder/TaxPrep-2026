"""Unit tests for the 2026 IRS Federal Tax Calculation Engine."""
from __future__ import annotations

import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.engine import (
    calculate_1040es,
    calculate_return,
    calculate_w4,
    get_supported_tax_years,
    get_tax_rules,
)
from app.engine.models import (
    DependentInfo,
    FilingStatus,
    Form1095AEntry,
    Form1098MortgageEntry,
    Form1099BEntry,
    Form1099DivEntry,
    Form1099IntEntry,
    Form1099NecMiscKEntry,
    PersonInfo,
    TaxReturnInput,
    VehicleLoanEntry,
    W2Entry,
)
from app.engine.tables_2026 import (
    compute_tax_from_rate_schedule,
    lookup_eic_table,
    lookup_tax_table_or_worksheet,
)


def test_2026_tax_table_and_worksheet_continuity():
    # Below $100k uses exact IRS 2026 Tax Table
    t_single_50k = lookup_tax_table_or_worksheet(50_000.0, FilingStatus.SINGLE)
    assert t_single_50k > 5_000.0
    # At $100,000 and above uses Tax Computation Worksheet
    t_single_100k = lookup_tax_table_or_worksheet(100_000.0, FilingStatus.SINGLE)
    expected_100k = 100_000.0 * 0.22 - 5_288.00  # 16,712.00
    assert math.isclose(t_single_100k, expected_100k, abs_tol=0.01)
    assert math.isclose(compute_tax_from_rate_schedule(100_000.0, FilingStatus.SINGLE), expected_100k, abs_tol=0.01)

    t_mfj_250k = lookup_tax_table_or_worksheet(250_000.0, FilingStatus.MFJ)
    expected_mfj_250k = 250_000.0 * 0.24 - 14_804.00  # 45,196.00
    assert math.isclose(t_mfj_250k, expected_mfj_250k, abs_tol=0.01)
    assert math.isclose(compute_tax_from_rate_schedule(250_000.0, FilingStatus.MFJ), expected_mfj_250k, abs_tol=0.01)


def test_2026_eic_table_and_eligibility():
    # Single, 0 children, age 30, $10,000 W-2 wages
    eic_lookup = lookup_eic_table(10_000.0, is_mfj=False, num_children=0)
    assert eic_lookup > 0.0

    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(dob="1995-05-01", has_valid_ssn=True),
        w2s=[W2Entry(wages_box1=10_000.0)],
    )
    res = calculate_return(inp)
    assert res.eic_detail.eligible is True
    assert res.line_27a_eic == eic_lookup

    # Excess investment income > $12,200 disqualifies EIC
    inp.form_1099_ints = [Form1099IntEntry(interest_box1=12_201.0)]
    res2 = calculate_return(inp)
    assert res2.eic_detail.eligible is False
    assert res2.line_27a_eic == 0.0


def test_2026_schedule_1a_tips_overtime_car_senior():
    # Single senior age 68 with W-2 tips, overtime, car loan interest, AGI $140,000
    # Note: Senior threshold is $75k single -> completely phased out at $140k, while tips/OT phaseout starts at $150k!
    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(dob="1958-04-10", has_valid_ssn=True),
        w2s=[
            W2Entry(
                wages_box1=140_000.0,
                fed_withheld_box2=22_000.0,
                qualified_tips_tp=15_000.0,
                qualified_overtime_tt=10_000.0,
            )
        ],
        vehicle_loans=[
            VehicleLoanEntry(
                vin="1HGBH41JXMN109186",
                interest_paid_1098vli=4_500.0,
                original_use_with_taxpayer=True,
                final_assembly_in_us=True,
                originated_after_2024=True,
                personal_use_over_50pct=True,
                secured_by_first_lien=True,
            )
        ],
    )
    res = calculate_return(inp)
    s1a = res.schedule_1a
    assert s1a.line_15_tips_deduction == 15_000.0
    assert s1a.line_27_overtime_deduction == 10_000.0
    # Car loan interest phaseout: MAGI $140k > $100k by $40k -> ceiling(40,000 / 1,000) * 200 = $8,000 reduction -> 0
    assert s1a.line_36_car_interest_deduction == 0.0
    # Senior deduction phased out ($140k - $75k = $65k * 0.06 = $3,900 reduction -> $6,000 - $3,900 = $2,100!)
    assert s1a.line_43_senior_deduction == 2_100.0
    assert res.line_13a_sch1a_deductions == 27_100.0
    # Standard deduction for Single 65+ in 2026: $16,100 + $2,050 = $18,150
    assert res.line_12e_deduction == 18_150.0


def test_2026_car_loan_mfs_ceiling_and_part_rule():
    # Unlike Parts II/III/V, Part IV allows MFS and uses ceil((MAGI - 100k)/1000) * 200
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFS,
        taxpayer=PersonInfo(dob="1990-01-01", has_valid_ssn=True),
        w2s=[W2Entry(wages_box1=105_200.0, qualified_tips_tp=5_000.0)],
        vehicle_loans=[VehicleLoanEntry(vin="5YJ3E1EA1PF000001", interest_paid_1098vli=3_000.0)],
    )
    res = calculate_return(inp)
    # Tips disallowed on MFS
    assert res.schedule_1a.line_15_tips_deduction == 0.0
    # Car interest allowed on MFS: excess 5,200 -> ceil(5.2)=6 * $200 = $1,200 reduction -> $1,800
    assert res.schedule_1a.line_36_car_interest_deduction == 1_800.0


def test_full_mfj_return_with_1099_nec_charity_ctc_and_cap_gains():
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Alex", last_name="Rivera", dob="1988-06-15", has_valid_ssn=True),
        spouse=PersonInfo(first_name="Jamie", last_name="Rivera", dob="1990-09-20", has_valid_ssn=True),
        dependents=[
            DependentInfo(
                first_name="Leo",
                last_name="Rivera",
                dob="2018-03-12",
                relationship="Son",
                has_valid_ssn=True,
                is_us_citizen_national_resident=True,
                lived_with_taxpayer_more_than_half_2026=True,
            )
        ],
        w2s=[
            W2Entry(owner="taxpayer", wages_box1=85_000.0, fed_withheld_box2=9_000.0, ss_wages_box3=85_000.0, ss_tax_box4=5_270.0),
        ],
        form_1099_divs=[
            Form1099DivEntry(ordinary_dividends_box1a=2_000.0, qualified_dividends_box1b=1_500.0),
        ],
        form_1099_necs=[
            Form1099NecMiscKEntry(form_type="1099-NEC", nonemployee_comp_or_gross=20_000.0, other_expenses=2_000.0),
        ],
        non_itemizer_cash_charity=2_500.0,  # Capped at $2,000 MFJ on line 12f
    )
    res = calculate_return(inp)
    # Business net profit = 18,000; SE tax = 18,000 * 0.9235 * 0.153 = 2,543.32 -> half ded = 1,271.66 (or rounded)
    assert res.schedule_1.line_3_business_income == 18_000.0
    assert res.line_12e_deduction == 32_200.0
    assert res.line_12f_non_itemizer_charity == 2_000.0
    assert res.line_19_ctc_odc == 2_200.0  # 2026 CTC $2,200
    assert res.used_cap_gain_worksheet is True


def test_w4_and_1040es_calculations():
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(dob="1985-01-01", has_valid_ssn=True),
        spouse=PersonInfo(dob="1986-01-01", has_valid_ssn=True),
        dependents=[DependentInfo(dob="2016-05-05", has_valid_ssn=True)],
        w4_job1_annual_wages=95_000.0,
        w4_job2_annual_wages=55_000.0,
        w4_pay_periods_per_year=26,
        non_itemizer_cash_charity=1_200.0,
        form_1099_necs=[Form1099NecMiscKEntry(nonemployee_comp_or_gross=35_000.0, other_expenses=5_000.0)],
        w2s=[W2Entry(wages_box1=95_000.0, fed_withheld_box2=8_000.0)],
        es_prior_year_2025_tax=18_000.0,
        es_prior_year_2025_agi=130_000.0,
        es_2025_overpayment_applied=500.0,
    )
    w4 = calculate_w4(inp)
    # MFJ Higher $90k-$99,999 (actually 95k -> $80k-$99,999 row) vs Lower $50k-$59,999 col = $6,610
    assert w4.step2_worksheet_line1 == 6_610.0
    assert w4.step3_total == 2_200.0
    assert w4.step4b_deductions == 1_200.0  # non-itemizer cash charity carried to line 12/14/15

    es = calculate_1040es(inp)
    assert es.estimated_payments_required is True
    assert len(es.vouchers) == 4
    assert es.vouchers[0]["overpayment_applied"] == 500.0
    assert es.vouchers[1]["overpayment_applied"] == 0.0
    assert es.vouchers[0]["amount_to_pay"] < es.vouchers[1]["amount_to_pay"]


def test_2026_schedule_a_form_1098_and_salt_limits():
    # Case 1: MFJ with Form 1098 interest + Box 10 property tax + state income tax + charity exceeding $32,200 standard
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(dob="1985-05-05", has_valid_ssn=True),
        spouse=PersonInfo(dob="1986-05-05", has_valid_ssn=True),
        w2s=[W2Entry(wages_box1=100_000.0)],
        form_1098_mortgages=[
            Form1098MortgageEntry(
                lender_name="First National Bank",
                mortgage_interest_box1=22_000.0,
                outstanding_principal_box2=400_000.0,
                origination_date_box3="2023-06-01",
                mortgage_insurance_premiums_box5=1_200.0,
                points_paid_box6=1_000.0,
                property_taxes_box10=6_500.0,
            )
        ],
        sch_a_state_local_income_or_sales_tax=4_500.0,
        sch_a_charity_cash=2_500.0,  # 0.5% of 100k = 500 -> 2,000 deductible
    )
    res = calculate_return(inp)
    sa = res.schedule_a
    # SALT: 4,500 + 6,500 = 11,000 (< $40,400 cap)
    assert sa.line_5e_salt_limited == 11_000.0
    # 1098: 22,000 + 1,000 = 23,000; MIP: 1,200 (AGI 100k <= $100k thresh -> full 1,200)
    assert sa.line_8a_form_1098_interest_points == 23_000.0
    assert sa.line_8d_mortgage_insurance == 1_200.0
    assert sa.line_13_charity_after_floor == 2_000.0
    # Total Schedule A = 11,000 + 23,000 + 1,200 + 2,000 = 37,200 > 32,200 MFJ standard
    assert sa.line_18_total_itemized == 37_200.0
    assert res.std_ded_detail.is_itemizing is True
    assert res.line_12e_deduction == 37_200.0
    assert res.line_12f_non_itemizer_charity == 0.0

    # Case 2: High-income Single > $505k SALT phaseout + > $640.6k 2/37 cap + > $750k principal pro-rata limit
    inp_hi = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=700_000.0)],
        form_1098_mortgages=[
            Form1098MortgageEntry(
                mortgage_interest_box1=50_000.0,
                outstanding_principal_box2=1_000_000.0,  # 75% eligible ($750k / $1M) -> $37,500
                origination_date_box3="2022-03-01",
                mortgage_insurance_premiums_box5=2_000.0,  # Fully phased out (> $109k)
            )
        ],
        sch_a_state_local_income_or_sales_tax=45_000.0,
    )
    res_hi = calculate_return(inp_hi)
    sa_hi = res_hi.schedule_a
    # SALT cap: 40,400 - 0.30*(700,000 - 505,000) = 40,400 - 58,500 -> floor $10,000
    assert sa_hi.salt_effective_cap == 10_000.0
    assert sa_hi.line_5e_salt_limited == 10_000.0
    assert sa_hi.mortgage_principal_limited is True
    assert sa_hi.line_8a_form_1098_interest_points == 37_500.0
    assert sa_hi.line_8d_mortgage_insurance == 0.0
    # Raw total = 47,500; excess over 37% bracket (640,600) = 59,400; 2/37 * 47,500 = 2,567.57
    assert math.isclose(sa_hi.line_18_reduction_2_37, 47_500.0 * (2.0 / 37.0), rel_tol=1e-4)
    assert math.isclose(sa_hi.line_18_total_itemized, 47_500.0 * (35.0 / 37.0), rel_tol=1e-4)
    assert res_hi.std_ded_detail.is_itemizing is True

    # Case 3: Small 1098 interest (< standard deduction) -> Auto mode keeps Standard Deduction
    inp_small = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        w2s=[W2Entry(wages_box1=90_000.0)],
        form_1098_mortgages=[Form1098MortgageEntry(mortgage_interest_box1=14_000.0)],
    )
    res_small = calculate_return(inp_small)
    assert res_small.schedule_a.line_18_total_itemized == 14_000.0
    assert res_small.std_ded_detail.is_itemizing is False
    assert res_small.line_12e_deduction == 32_200.0


def test_2026_form_8962_ptc_and_excess_aptc_rules():
    # Case 1: MFJ $52,000 income -> 2026 FPL $21,150 -> floor(52000/21150*100) = 245%
    # 2026 Rev. Proc. 2025-25 bracket 200-250%: 0.0660 + (45/50)*(0.0844-0.0660) = 0.08256 -> 0.0826
    # Annual contrib = round(52000 * 0.0826) = $4,295 -> monthly $358
    # 8 months covered (a=850, b=920, c=680): monthly PTC = 920-358 = $562 -> total $4,496 vs APTC $5,440 -> Excess $944 (NO cap in 2026!)
    rows_8m = [{"a": 850.0, "b": 920.0, "c": 680.0} for _ in range(8)] + [{"a": 0.0, "b": 0.0, "c": 0.0} for _ in range(4)]
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        state="TX",
        w2s=[W2Entry(wages_box1=52_000.0)],
        form_1095as=[Form1095AEntry(policy_number="P1", monthly_rows=rows_8m)],
    )
    res = calculate_return(inp)
    f8 = res.form_8962
    assert f8.line_1_family_size == 2
    assert f8.line_4_fpl_amount == 21_150.0
    assert f8.line_5_fpl_pct == 245
    assert f8.line_7_applicable_figure == 0.0826
    assert f8.line_8a_annual_contribution == 4_295.0
    assert f8.line_8b_monthly_contribution == 358.0
    assert f8.line_10_all_months_equal is False
    assert f8.line_24_total_ptc == 4_496.0
    assert f8.line_25_total_aptc == 5_440.0
    assert f8.line_27_excess_aptc_to_sch2_1a == 944.0
    assert res.schedule_2.line_1a_excess_aptc == 944.0
    assert res.schedule_3.line_9_net_ptc == 0.0

    # Case 2: Net PTC case (12 equal months, low APTC) -> flows to Schedule 3 Line 9
    rows_12m = [{"a": 900.0, "b": 900.0, "c": 200.0} for _ in range(12)]
    inp2 = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        state="AK",  # Alaska FPL for 1 person in 2026 = $19,550
        w2s=[W2Entry(wages_box1=30_000.0)],
        form_1095as=[Form1095AEntry(policy_number="AK1", monthly_rows=rows_12m)],
    )
    res2 = calculate_return(inp2)
    f8_2 = res2.form_8962
    assert f8_2.fpl_table_used == "alaska"
    assert f8_2.line_4_fpl_amount == 19_550.0
    assert f8_2.line_5_fpl_pct == 153  # floor(30000 / 19550 * 100)
    assert f8_2.line_10_all_months_equal is True
    assert f8_2.line_26_net_ptc_to_sch3_9 > 0
    assert res2.schedule_3.line_9_net_ptc == f8_2.line_26_net_ptc_to_sch3_9

    # Case 3: > 400% FPL in 2026 -> 0 PTC allowed, 100% APTC repaid with zero cap
    inp3 = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        state="TX",
        w2s=[W2Entry(wages_box1=70_000.0)],  # 70,000 / 15,650 = 447% FPL
        form_1095as=[Form1095AEntry(monthly_rows=[{"a": 600.0, "b": 600.0, "c": 350.0} for _ in range(12)])],
    )
    res3 = calculate_return(inp3)
    assert res3.form_8962.line_6_over_400_pct is True
    assert res3.form_8962.line_24_total_ptc == 0.0
    assert res3.form_8962.line_27_excess_aptc_to_sch2_1a == 4_200.0
    assert res3.schedule_2.line_1a_excess_aptc == 4_200.0


def test_multi_year_rules_loader_and_2027_provisional_behavior():
    years = get_supported_tax_years()
    assert 2026 in years
    assert 2027 in years

    r26 = get_tax_rules(2026)
    r27 = get_tax_rules(2027)
    assert r26["is_provisional"] is False
    assert r27["is_provisional"] is True

    # Unknown future year safely falls back to 2026 baseline
    r_unknown = get_tax_rules(2099)
    assert r_unknown["tax_year"] == 2026

    # Person born 1962-06-15 turns 64 in 2026 (<65), 65 in 2027 (65+);
    # Child born 2010-06-15 is 16 in 2026 (<17 CTC $2,200), 17 in 2027 (ODC $500).
    base_kwargs = dict(
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Ana", last_name="Rivera", dob="1962-06-15", has_valid_ssn=True),
        w2s=[W2Entry(wages_box1=50_000.0, fed_withheld_box2=4_000.0)],
        dependents=[
            DependentInfo(
                first_name="Leo",
                last_name="Rivera",
                dob="2010-06-15",
                relationship="son",
                has_valid_ssn=True,
                is_us_citizen_national_resident=True,
                lived_with_taxpayer_more_than_half_2026=True,
            )
        ],
    )

    res26 = calculate_return(TaxReturnInput(tax_year=2026, **base_kwargs))
    res27 = calculate_return(TaxReturnInput(tax_year=2027, **base_kwargs))

    assert not any(w["code"] == "PROVISIONAL_TAX_YEAR" for w in res26.warnings)
    assert any(w["code"] == "PROVISIONAL_TAX_YEAR" for w in res27.warnings)

    # Senior 65+ deduction & extra std deduction kick in cleanly in 2027
    assert res26.schedule_1a.line_42a_taxpayer_senior == 0.0
    assert res27.schedule_1a.line_42a_taxpayer_senior == 6_000.0
    assert res26.std_ded_detail.box_count_65_blind == 0
    assert res27.std_ded_detail.box_count_65_blind == 1
    assert res26.line_12e_deduction == 16_100.0
    assert res27.line_12e_deduction == 18_700.0  # 2027 Rev. Proc. 2026-35: $16,600 + $2,100 (65+)

    # Dependent crosses age 17 boundary from 2026 (CTC $2,200) to 2027 (ODC $500)
    assert res26.dependent_summary[0]["age_2026"] == 16
    assert res26.dependent_summary[0]["ctc"] is True
    assert res27.dependent_summary[0]["age_2026"] == 17
    assert res27.dependent_summary[0]["ctc"] is False
    assert res27.dependent_summary[0]["odc"] is True

    # 1040-ES voucher dates shift cleanly to 2027/2028
    es26 = calculate_1040es(TaxReturnInput(tax_year=2026, **base_kwargs), res26)
    es27 = calculate_1040es(TaxReturnInput(tax_year=2027, **base_kwargs), res27)
    assert es26.vouchers[0]["due_date"] == "April 15, 2026"
    assert es27.vouchers[0]["due_date"] == "April 15, 2027"
    assert es27.vouchers[3]["due_date"] == "January 15, 2028"


def test_schedule_c_se_and_form_1099b_schedule_d():
    # Case 1: Schedule C direct gross receipts + itemized expenses (meals 50%) + SE tax
    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        sch_c_business_name="Design Studio",
        sch_c_gross_receipts=40_000.0,
        sch_c_advertising=1_000.0,
        sch_c_supplies=2_000.0,
        sch_c_meals_gross=1_000.0,  # 50% = $500 deductible
        sch_c_home_office=1_500.0,
        form_1099_bs=[
            Form1099BEntry(
                payer_name="Fidelity",
                description="10 sh AAPL",
                term="short",
                proceeds=5_000.0,
                cost_basis=4_200.0,
                wash_sale_adj=200.0,  # net ST = +1,000
                fed_withheld_box4=150.0,
            ),
            Form1099BEntry(
                payer_name="Schwab",
                description="BTC",
                term="long",
                proceeds=3_000.0,
                cost_basis=8_000.0,  # net LT = -5,000
            ),
        ],
        cap_loss_carryover_st=500.0,  # ST net = 1,000 - 500 = +500
    )
    res = calculate_return(inp)
    # Schedule C: 40,000 - (1,000 + 2,000 + 500 + 1,500) = 35,000
    assert res.schedule_c.has_schedule_c is True
    assert res.schedule_c.line_24b_meals_deductible == 500.0
    assert res.schedule_c.line_31_net_profit_or_loss == 35_000.0
    assert res.schedule_1.line_3_business_income == 35_000.0

    # Schedule SE: 35,000 * 0.9235 = 32,322.50 -> rounded 32,323 * 0.153 = 4,945.42 (or unrounded whole-dollar mode)
    assert res.schedule_se.has_schedule_se is True
    assert res.schedule_se.line_12_total_se_tax > 4_900.0
    assert res.schedule_2.line_4_se_tax == res.schedule_se.line_12_total_se_tax
    assert res.schedule_1.line_15_se_tax_deduction == res.schedule_se.line_13_half_deduction

    # Schedule D: ST=+500, LT=-5,000 -> combined=-4,500 -> Single max loss = -3,000
    assert res.schedule_d.has_schedule_d is True
    assert res.schedule_d.line_7_net_st == 500.0
    assert res.schedule_d.line_15_net_lt == -5_000.0
    assert res.schedule_d.line_16_combined == -4_500.0
    assert res.schedule_d.line_21_allowable_to_1040 == -3_000.0
    assert res.line_7a_cap_gain_or_loss == -3_000.0
    assert res.line_25b_1099_withholding == 150.0

    # Case 2: MFS capital loss cap = -$1,500
    inp_mfs = TaxReturnInput(
        filing_status=FilingStatus.MFS,
        form_1099_bs=[Form1099BEntry(term="long", proceeds=1_000.0, cost_basis=6_000.0)],
    )
    res_mfs = calculate_return(inp_mfs)
    assert res_mfs.schedule_d.line_21_allowable_to_1040 == -1_500.0


def test_schedule_8812_part_i_iia_iib_and_schedule_b_and_3a():
    # MFJ with 3 qualifying children under 17, modest wages -> triggers Schedule 8812 Part I, II-A, and II-B
    # Also > $1,500 interest/dividends -> triggers Schedule B Part III, and non-PRWORA test -> Schedule 3-A
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Carlos", last_name="Mendez", dob="1988-02-10", has_valid_ssn=True, is_prwora_eligible=True),
        spouse=PersonInfo(first_name="Sofia", last_name="Mendez", dob="1990-04-12", has_valid_ssn=True, is_prwora_eligible=True),
        dependents=[
            DependentInfo(first_name="Ana", last_name="Mendez", dob="2016-05-01", relationship="Daughter", has_valid_ssn=True, qualifies_eic=True, months_lived_in_us_2026=12),
            DependentInfo(first_name="Luis", last_name="Mendez", dob="2019-08-15", relationship="Son", has_valid_ssn=True, qualifies_eic=True, months_lived_in_us_2026=12),
            DependentInfo(first_name="Mia", last_name="Mendez", dob="2022-11-20", relationship="Daughter", has_valid_ssn=True, qualifies_eic=True, months_lived_in_us_2026=12),
        ],
        w2s=[
            W2Entry(
                owner="taxpayer",
                wages_box1=36_000.0,
                fed_withheld_box2=1_200.0,
                ss_wages_box3=36_000.0,
                ss_tax_box4=2_232.0,
                medicare_wages_box5=36_000.0,
                medicare_tax_box6=522.0,
            ),
        ],
        form_1099_ints=[
            Form1099IntEntry(payer_name="Chase Bank", interest_box1=1_800.0, us_savings_bond_box3=200.0),
        ],
        sch_b_excluded_savings_bond_interest=100.0,
        sch_b_has_foreign_account=True,
        sch_b_must_file_fbar=True,
        sch_b_foreign_country="Spain",
    )
    res = calculate_return(inp)
    # Schedule B: gross 2,000 - 100 excluded = 1,900 > 1,500 -> Part III required
    assert res.line_2b_taxable_interest == 1_900.0
    assert res.schedule_b.has_schedule_b is True
    assert res.schedule_b.part3_required is True
    assert res.schedule_b.line_4_taxable_interest == 1_900.0
    assert res.schedule_b.line_7b_foreign_country == "Spain"

    # Schedule 8812: 3 children * 2,200 = 6,600 CTC gross, taxable income after std ded (32,200) is 5,700 -> small tax -> Part II ACTC
    s8 = res.schedule_8812
    assert s8.has_schedule_8812 is True
    assert s8.line_4_ctc_children == 3
    assert s8.line_5_ctc_gross == 6_600.0
    assert s8.line_16b_cap == 5_100.0
    assert s8.has_part_ii is True
    assert s8.line_27_actc_to_1040_28 == res.line_28_actc
    assert s8.line_27_actc_to_1040_28 > 0.0

    # Schedule 3-A: PRWORA eligible -> line 32b is 0, has_schedule_3a is True because claiming EIC/ACTC
    assert res.schedule_3a.has_schedule_3a is True
    assert res.schedule_3a.line_6_yes is True
    assert res.line_32b_sch3a_disallowed == 0.0

    # If taxpayer is NOT PRWORA eligible -> Schedule 3-A disallows refunded portion on line 32b
    inp.taxpayer.is_prwora_eligible = False
    res_no_prwora = calculate_return(inp)
    assert res_no_prwora.schedule_3a.line_8_line_32b_disallowed == res_no_prwora.schedule_3a.line_6_federal_public_benefit
    assert res_no_prwora.line_32b_sch3a_disallowed > 0.0
