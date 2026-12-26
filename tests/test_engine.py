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


def test_form_w4_2026_complete_engine_and_pub15t():
    """Verify full 2026 Form W-4 IRS compliance: Pub. 15-T, decimal brackets, 15-line 4(b), Exempt & Notice 1392."""
    from app.engine.form_w4 import (
        calculate_w4,
        lookup_w4_multiple_jobs_table,
        project_pub15t_withholding_per_period,
    )
    from app.engine.models import (
        DependentInfo,
        FilingStatus,
        Form1098MortgageEntry,
        PersonInfo,
        TaxReturnInput,
        VehicleLoanEntry,
        W2Entry,
    )
    from app.engine.rules_loader import get_tax_rules

    # 1. Decimal boundary regression: $9,999.50 must stay in $0-$9,999 column/row, NOT jump to $110k+
    val_int = lookup_w4_multiple_jobs_table(45_000.0, 9_999.0, FilingStatus.SINGLE)
    val_dec = lookup_w4_multiple_jobs_table(45_000.0, 9_999.50, FilingStatus.SINGLE)
    val_next = lookup_w4_multiple_jobs_table(45_000.0, 10_000.0, FilingStatus.SINGLE)
    assert val_dec == val_int == 1_020.0
    assert val_next == 2_880.0
    assert lookup_w4_multiple_jobs_table(9_999.75, 9_999.25, FilingStatus.SINGLE) == 90.0

    # 2. Step 1 periodicity + gross/period + pre-tax deductions (no double count in 4b) + YTD + deficit advisor
    inp_def = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_pay_periods_per_year=26,
        w4_remaining_pay_periods=10,
        w4_gross_pay_per_period=3_000.0,       # $78,000 gross/yr
        w4_pretax_deductions_per_period=300.0, # $7,800 pre-tax/yr -> $70,200 federal taxable wages
        w4_ytd_fed_withheld=2_000.0,           # under-withheld YTD -> deficit
        w4_other_income_step4a=4_000.0,
    )
    r_def = calculate_w4(inp_def)
    assert r_def.job1_gross_annual == 78_000.0
    assert r_def.annual_pretax_deductions == 7_800.0
    assert r_def.job1_taxable_annual == 70_200.0
    assert r_def.step4b_deductions == 0.0  # Pre-tax NEVER duplicated in Step 4(b)
    assert "pretax_no_double_count" in r_def.warnings
    assert r_def.adjustment_direction == "deficit"
    assert r_def.projected_balance_no_changes > 0.0
    assert r_def.recommended_step4c_adjustment == round(r_def.projected_balance_no_changes / 10, 2)

    # 3. Zero remaining pay periods -> safe guard (no ZeroDivisionError)
    inp_zero = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_pay_periods_per_year=26,
        w4_remaining_pay_periods=0,
        w4_job1_annual_wages=60_000.0,
        w4_ytd_fed_withheld=1_000.0,
    )
    r_zero = calculate_w4(inp_zero)
    assert r_zero.step2_remaining_pay_periods == 0
    assert r_zero.adjustment_direction == "no_periods_left"
    assert r_zero.recommended_step4c_adjustment == 0.0
    assert "zero_remaining_periods" in r_zero.warnings

    # 4. Over-withholding (surplus) -> suggests Step 3 or Step 4(b) increase
    inp_surp = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_pay_periods_per_year=24,
        w4_remaining_pay_periods=12,
        w4_job1_annual_wages=60_000.0,
        w4_ytd_fed_withheld=9_500.0,
    )
    r_surp = calculate_w4(inp_surp)
    assert r_surp.adjustment_direction == "surplus"
    assert r_surp.projected_balance_no_changes < -50.0
    assert r_surp.recommended_step3_increase > 0.0
    assert r_surp.recommended_step4b_increase > 0.0

    # 5. Step 2 modes (2a / 2b / 2c) + >$120k warning + Secondary Job rule (Steps 3 & 4b zeroed)
    inp_multi = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        w4_step2_mode="2b_worksheet",
        w4_job1_annual_wages=140_000.0,
        w4_job2_annual_wages=130_000.0,
        w4_pay_periods_per_year=26,
    )
    r_multi = calculate_w4(inp_multi)
    assert r_multi.step2_mode == "2b_worksheet"
    assert r_multi.step2_checkbox is False
    assert r_multi.step2_worksheet_line1 > 0.0
    assert "over_3_jobs_or_120k" in r_multi.warnings
    assert r_multi.secondary_job_fields["step3_total"] == 0.0
    assert r_multi.secondary_job_fields["step4b_deductions"] == 0.0

    inp_2c = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        w4_step2_mode="2c_checkbox",
        w4_job1_annual_wages=75_000.0,
        w4_job2_annual_wages=70_000.0,
    )
    r_2c = calculate_w4(inp_2c)
    assert r_2c.step2_checkbox is True
    assert r_2c.step2_worksheet_line1 == 0.0
    # Pub. 15-T Step 2(c) table withholds more than Standard table for the same job wage
    rules = get_tax_rules(2026)
    wh_std, _ = project_pub15t_withholding_per_period(75_000.0, FilingStatus.MFJ, 26, rules, step2_checkbox=False)
    wh_2c, _ = project_pub15t_withholding_per_period(75_000.0, FilingStatus.MFJ, 26, rules, step2_checkbox=True)
    assert wh_2c > wh_std

    # 6. Step 3 ($2,200 child w/ valid SSN, $500 other, missing SSN excluded) + Step 4(b) 15-line worksheet + $350 educator cap + Schedule A auto-sync
    inp_s34 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(dob="1958-04-01", has_valid_ssn=True),  # 68 -> senior $6,000
        spouse=PersonInfo(dob="1960-06-15", has_valid_ssn=True),    # 66 -> senior $6,000
        dependents=[
            DependentInfo(first_name="Kid1", dob="2015-03-01", has_valid_ssn=True, qualifies_ctc=True),
            DependentInfo(first_name="KidNoSSN", dob="2017-08-01", has_valid_ssn=False, qualifies_ctc=True),
            DependentInfo(first_name="ParentDep", dob="1945-01-01", has_valid_ssn=True, qualifies_odc=True),
        ],
        w4_job1_annual_wages=95_000.0,
        w4_other_credits_step3=400.0,
        w2s=[W2Entry(wages_box1=95_000.0, qualified_tips_tp=12_000.0, qualified_overtime_tt=6_000.0)],
        vehicle_loans=[VehicleLoanEntry(interest_paid_1098vli=4_500.0)],
        sch1_educator_expenses_taxpayer=350.0,
        sch1_educator_expenses_spouse=350.0,
        form_1098_mortgages=[Form1098MortgageEntry(mortgage_interest_box1=26_000.0, property_taxes_box10=8_000.0)],
        sch_a_state_local_income_or_sales_tax=6_000.0,
    )
    r_s34 = calculate_w4(inp_s34)
    assert r_s34.step3_qualifying_children_count == 1
    assert r_s34.step3_qualifying_children_credit == 2_200.0
    assert r_s34.step3_excluded_missing_ssn_count == 1
    assert "step3_missing_ssn" in r_s34.warnings
    assert r_s34.step3_other_dependents_count == 2  # KidNoSSN (citizen) + ParentDep
    assert r_s34.step3_other_dependents_credit == 1_000.0
    assert r_s34.step3_total == 3_600.0  # 2200 + 1000 + 400
    assert r_s34.ws_line1a_tips == 12_000.0
    assert r_s34.ws_line1b_overtime == 6_000.0
    assert r_s34.ws_line1c_car_interest == 4_500.0
    assert r_s34.ws_line4_senior_subtotal == 12_000.0
    assert r_s34.ws_line5_sch1_adjustments == 700.0  # $350 + $350 (2026 educator cap, NOT $300)
    assert r_s34.ws_itemized_auto_synced is True
    assert r_s34.ws_line6c_mortgage == 26_000.0
    assert r_s34.ws_line6b_salt == 14_000.0
    assert r_s34.ws_line11_std_ded == 32_200.0
    assert r_s34.ws_line14_excess_deductions == 7_800.0  # 40,000 - 32,200
    assert r_s34.step4b_deductions == 43_000.0  # 22,500 + 12,000 + 700 + 7,800

    # 7. Deductions Worksheet Line 8b -> Line 10 edge case (ws_4 > total_income_est => ws_10 MUST be 0.0)
    inp_l8b = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(dob="1955-01-01", has_valid_ssn=True),  # ws_4 = $6,000
        w4_job1_annual_wages=4_000.0,  # total_income_est = $4,000 < ws_4 ($6,000)
        w4_itemized_mortgage_interest=20_000.0,
    )
    r_l8b = calculate_w4(inp_l8b)
    assert r_l8b.ws_line8b_net_income == 0.0
    assert r_l8b.ws_line10_limited_itemized == 0.0

    # 8. Exempt zeros Steps 2-4 + flags unconfirmed eligibility & inconsistent tax
    inp_ex = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_job1_annual_wages=60_000.0,
        w4_job2_annual_wages=20_000.0,
        w4_other_income_step4a=2_000.0,
        w4_extra_withholding_step4c=100.0,
        w4_exempt=True,
        dependents=[DependentInfo(dob="2016-01-01", has_valid_ssn=True)],
    )
    r_ex = calculate_w4(inp_ex)
    assert r_ex.exempt_written is True
    assert r_ex.step2_checkbox is False
    assert r_ex.step3_total == 0.0
    assert r_ex.step4a_other_income == 0.0
    assert r_ex.step4b_deductions == 0.0
    assert r_ex.step4c_extra_withholding_per_period == 0.0
    assert r_ex.w4_withholding_per_period == 0.0
    assert "exempt_needs_confirm" in r_ex.warnings
    assert "exempt_inconsistent_with_tax" in r_ex.warnings

    # 9. Notice 1392 Nonresident Alien (NRA): forces Single, blocks Exempt, stamps 'NRA', removes std ded in Pub. 15-T
    inp_nra = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        w4_job1_annual_wages=50_000.0,
        w4_exempt=True,
        w4_is_nonresident_alien=True,
    )
    r_nra = calculate_w4(inp_nra)
    assert r_nra.step1_filing_status == FilingStatus.SINGLE
    assert r_nra.exempt_written is False
    assert r_nra.nra_note_text == "NRA"
    assert "nra_notice_1392" in r_nra.warnings
    assert "exempt_blocked_nra" in r_nra.warnings
    assert r_nra.w4_withholding_per_period > 0.0

    # 10. Step 1 synchronization: when Step 1 wage inputs are 0, right panel MUST be $0 (no hidden W-2 leak)
    inp_zero_step1 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=52_545.0, fed_withheld_box2=4_200.0)],
        w4_job1_annual_wages=0.0,
        w4_gross_pay_per_period=0.0,
    )
    r_z1 = calculate_w4(inp_zero_step1)
    assert r_z1.total_taxable_wages_annual == 0.0
    assert r_z1.projected_annual_tax == 0.0
    assert r_z1.baseline_withholding_per_period == 0.0
    assert r_z1.projected_withholding_no_changes == 0.0
    assert r_z1.w2_available_total == 52_545.0
    assert r_z1.w2_available_withheld == 4_200.0

    # 11. Surplus remaining vs. already-covered by Step 3 (avoid duplicate suggestion)
    inp_surp_covered = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_pay_periods_per_year=26,
        w4_remaining_pay_periods=26,
        w4_job1_annual_wages=60_000.0,
        dependents=[DependentInfo(dob="2016-01-01", has_valid_ssn=True, qualifies_ctc=True)],
    )
    r_sc = calculate_w4(inp_surp_covered)
    assert r_sc.adjustment_direction == "surplus"
    assert abs(r_sc.projected_balance_with_w4) <= 50.0
    assert r_sc.remaining_step3_additional == 0.0
    assert r_sc.remaining_step4b_additional == 0.0

    inp_surp_extra = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_pay_periods_per_year=26,
        w4_remaining_pay_periods=10,
        w4_job1_annual_wages=60_000.0,
        w4_ytd_fed_withheld=9_500.0,
    )
    r_se = calculate_w4(inp_surp_extra)
    assert r_se.adjustment_direction == "surplus"
    assert r_se.projected_balance_with_w4 < -50.0
    assert r_se.remaining_step3_additional > 0.0
    assert r_se.remaining_step4b_additional > 0.0

    # 12. Exact Form 1040 tax-table parity (zero $1-$2 discrepancy for <$100k taxable income)
    inp_1040_parity = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=52_544.60, fed_withheld_box2=2_161.29)],
        w4_job1_annual_wages=52_544.60,
        w4_ytd_fed_withheld=2_161.29,
        w4_remaining_pay_periods=0,
        dependents=[DependentInfo(dob="2016-05-01", has_valid_ssn=True, qualifies_ctc=True)],
    )
    res_1040_p = calculate_return(inp_1040_parity)
    res_w4_p = calculate_w4(inp_1040_parity)
    assert res_w4_p.projected_annual_tax == res_1040_p.line_24c_total_tax_with_1062 == 1_923.0
    assert round(res_w4_p.projected_balance_with_w4, 2) == round(1_923.0 - 2_161.29, 2)

    # 13. Strict CTC age (<17) validation & Form 1040 inheritance audit (zero PII)
    # 2010-09-26 -> age 16 on Dec 31, 2026 (qualifies $2,200 + last-year warning), age 17 in 2027 (aged out -> $500)
    inp_age16 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_job1_annual_wages=55_000.0,
        dependents=[
            DependentInfo(
                first_name="Lucas",
                ssn="111-22-3333",
                dob="2010-09-26",
                has_valid_ssn=True,
                qualifies_ctc=True,
                is_us_citizen_national_resident=True,
            )
        ],
    )
    r_16 = calculate_w4(inp_age16)
    assert r_16.step3_from_profile_1040 is True
    assert r_16.step3_qualifying_children_count == 1
    assert r_16.step3_qualifying_children_credit == 2_200.0
    assert r_16.step3_other_dependents_credit == 0.0
    assert "step3_dep_turning_17_next_year" in r_16.warnings
    assert r_16.step3_dependents_audit[0]["age_at_year_end"] == 16
    assert r_16.step3_dependents_audit[0]["status"] == "ctc_last_year_16"
    assert "111-22-3333" not in str(r_16.step3_dependents_audit)

    # Same child in 2027 (age 17) OR 2009-born child in 2026 -> strictly excluded from Step 3(a) even if qualifies_ctc=True
    inp_age17 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w4_job1_annual_wages=55_000.0,
        dependents=[
            DependentInfo(
                first_name="Mateo",
                dob="2009-09-26",
                has_valid_ssn=True,
                qualifies_ctc=True,
                is_us_citizen_national_resident=True,
            )
        ],
    )
    r_17 = calculate_w4(inp_age17)
    assert r_17.step3_qualifying_children_count == 0
    assert r_17.step3_qualifying_children_credit == 0.0
    assert r_17.step3_other_dependents_count == 1
    assert r_17.step3_other_dependents_credit == 500.0
    assert r_17.step3_total == 500.0
    assert "step3_dep_aged_out" in r_17.warnings
    assert r_17.step3_dependents_audit[0]["status"] == "aged_out_to_odc"


def test_form_1040es_2026_safe_harbor_farmer_dates_and_zero_state():
    """Verify Form 1040-ES 2026: Safe Harbor basis, withholding vs net balance, Farmer 66 2/3% single Jan-15 voucher, dynamic date badges, and $0 draft flag."""
    from datetime import date
    from app.engine.form_1040es import calculate_1040es
    from app.engine.models import FilingStatus, Form1099NecMiscKEntry, TaxReturnInput, W2Entry

    # 1. No prior-year 2025 tax entered + covered by withholding -> 90% basis, no payments required, all vouchers $0
    inp_cov = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=52_544.60, fed_withheld_box2=4_500.0)],
        es_prior_year_2025_tax=0.0,
    )
    es_cov = calculate_1040es(inp_cov, as_of_date=date(2026, 12, 26))
    assert es_cov.prior_year_2025_tax_entered is False
    assert es_cov.safe_harbor_basis == "current_90pct"
    assert es_cov.line_12b_prior_year_safe_harbor is None
    assert es_cov.line_13_expected_withholding == 4_500.0
    assert es_cov.line_14b_remaining_balance < 0.0
    assert es_cov.estimated_payments_required is False
    assert es_cov.all_vouchers_zero is True
    assert [v["date_status"] for v in es_cov.vouchers] == ["past", "past", "past", "next"]
    assert es_cov.next_due_voucher_number == 4

    # 2. Prior-year 2025 tax entered with high AGI (>$150k) -> 110% safe harbor wins if lower than 90% of 2026
    inp_110 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        form_1099_necs=[Form1099NecMiscKEntry(nonemployee_comp_or_gross=180_000.0)],
        es_prior_year_2025_tax=15_000.0,
        es_prior_year_2025_agi=165_000.0,
    )
    es_110 = calculate_1040es(inp_110, as_of_date=date(2026, 5, 1))
    assert es_110.prior_year_2025_tax_entered is True
    assert es_110.safe_harbor_prior_multiplier == 1.10
    assert es_110.line_12b_prior_year_safe_harbor == 16_500.0
    assert es_110.safe_harbor_basis == "prior_110pct"
    assert es_110.estimated_payments_required is True
    assert es_110.all_vouchers_zero is False
    assert [v["date_status"] for v in es_110.vouchers] == ["past", "next", "upcoming", "upcoming"]
    assert es_110.next_due_voucher_number == 2

    # 3. Qualified Farmer / Fisherman (66 2/3%) -> single payment on Voucher 4 (Jan 15, 2027); Vouchers 1-3 = $0 & farmer_skipped=True
    inp_farm = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        form_1099_necs=[Form1099NecMiscKEntry(nonemployee_comp_or_gross=90_000.0)],
        es_prior_year_2025_tax=0.0,
        es_2025_overpayment_applied=1_000.0,
        es_farming_or_fishing=True,
    )
    es_farm = calculate_1040es(inp_farm, as_of_date=date(2026, 12, 26))
    assert es_farm.farming_fishing_mode is True
    assert es_farm.safe_harbor_basis == "current_66pct_farmer"
    assert es_farm.estimated_payments_required is True
    assert [v["farmer_skipped"] for v in es_farm.vouchers] == [True, True, True, False]
    assert [v["amount_to_pay"] for v in es_farm.vouchers[:3]] == [0.0, 0.0, 0.0]
    assert es_farm.vouchers[3]["gross_installment"] == es_farm.line_14a_annual_shortfall_required
    assert es_farm.vouchers[3]["overpayment_applied"] == 1_000.0
    assert es_farm.vouchers[3]["amount_to_pay"] == round(es_farm.line_14a_annual_shortfall_required - 1_000.0, 2)
    assert es_farm.vouchers[3]["date_status"] == "next"


def test_form_4868_and_9465_2026_deadlines_zero_opa_72mo_and_direct_debit():
    """Verify Form 4868 Line 8/9 IRS deadlines & remaining unpaid, and Form 9465 $0 OPA label, 72-mo guard & Direct Debit >$25k."""
    from app.engine.form_4868_9465 import calculate_4868, calculate_9465
    from app.engine.models import FilingStatus, Form1099NecMiscKEntry, TaxReturnInput, W2Entry

    # --- Form 4868 ---
    # 1. Standard balance due with partial payment -> Apr 15 / Oct 15, remaining unpaid > 0
    inp_48_std = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        form_1099_necs=[Form1099NecMiscKEntry(nonemployee_comp_or_gross=50_000.0)],
        f4868_amount_paying=1_000.0,
    )
    r48_std = calculate_4868(inp_48_std)
    assert r48_std.deadline_rule == "standard"
    assert r48_std.filing_deadline == "April 15, 2027"
    assert r48_std.extended_due_date == "October 15, 2027"
    assert r48_std.has_zero_balance_due is False
    assert r48_std.remaining_unpaid == round(r48_std.line_6_balance_due - 1_000.0, 2)
    assert r48_std.overpayment_with_extension == 0.0

    # 2. Line 8 Out of country -> June 15 base, October 15 extended
    inp_48_l8 = TaxReturnInput(tax_year=2026, filing_status=FilingStatus.SINGLE, f4868_out_of_country=True)
    r48_l8 = calculate_4868(inp_48_l8)
    assert r48_l8.deadline_rule == "out_of_country"
    assert r48_l8.filing_deadline == "June 15, 2027"
    assert r48_l8.extended_due_date == "October 15, 2027"
    assert r48_l8.has_zero_balance_due is True

    # 3. Line 9 Form 1040-NR no withholding -> June 15 base, December 15 extended + overpayment check
    inp_48_l9 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=40_000.0, fed_withheld_box2=5_000.0)],
        f4868_amount_paying=250.0,
        f4868_form_1040nr_no_withholding=True,
    )
    r48_l9 = calculate_4868(inp_48_l9)
    assert r48_l9.deadline_rule == "1040nr_no_withholding"
    assert r48_l9.filing_deadline == "June 15, 2027"
    assert r48_l9.extended_due_date == "December 15, 2027"
    assert r48_l9.has_zero_balance_due is True
    assert r48_l9.overpayment_with_extension == 250.0

    # --- Form 9465 ---
    # 1. $0 balance -> opa_status == 'zero_balance' (NOT over_50k!)
    inp_94_zero = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        w2s=[W2Entry(wages_box1=45_000.0, fed_withheld_box2=6_000.0)],
    )
    r94_zero = calculate_9465(inp_94_zero)
    assert r94_zero.has_zero_balance is True
    assert r94_zero.opa_status == "zero_balance"
    assert r94_zero.eligible_simple_online_opa is False
    assert r94_zero.direct_debit_required is False
    assert r94_zero.exceeds_72_months is False

    # 2. >$25k..$50k balance (via Line 6) + low monthly payment + partial routing -> triggers >72mo, DD required, routing_partial
    inp_94_dd = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        f9465_additional_balances_line6=30_000.0,
        f9465_initial_payment_line8=1_000.0,
        f9465_monthly_payment_line10=100.0,
        f9465_routing_12a="12345",
    )
    r94_dd = calculate_9465(inp_94_dd)
    assert r94_dd.line_7_total_balance == 30_000.0
    assert r94_dd.line_9_net_amount_owed == 29_000.0
    assert r94_dd.opa_status == "eligible"
    assert r94_dd.eligible_simple_online_opa is True
    assert r94_dd.direct_debit_required is True
    assert r94_dd.direct_debit_configured is False
    assert r94_dd.routing_partial is True
    assert r94_dd.exceeds_72_months is True
    assert r94_dd.estimated_months_to_pay == 290

    # Applying suggested_72_month_min + full 9-digit routing & account resolves both warnings cleanly
    inp_94_dd.f9465_monthly_payment_line10 = r94_dd.suggested_72_month_min
    inp_94_dd.f9465_routing_12a = "021000021"
    inp_94_dd.f9465_account_12b = "987654321"
    r94_fixed = calculate_9465(inp_94_dd)
    assert r94_fixed.estimated_months_to_pay <= 72
    assert r94_fixed.exceeds_72_months is False
    assert r94_fixed.routing_partial is False
    assert r94_fixed.direct_debit_configured is True

    # 3. >$50k balance -> opa_status == 'over_50k', still eligible for 180-day short-term if <$100k
    inp_94_hi = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        f9465_additional_balances_line6=60_000.0,
    )
    r94_hi = calculate_9465(inp_94_hi)
    assert r94_hi.opa_status == "over_50k"
    assert r94_hi.eligible_simple_online_opa is False
    assert r94_hi.eligible_180_day_short_term is True
