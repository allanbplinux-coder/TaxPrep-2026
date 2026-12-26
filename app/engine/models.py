"""Typed data models and serialization helpers for 2026 IRS Tax Returns."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Optional


class FilingStatus(str, Enum):
    SINGLE = "single"
    MFJ = "mfj"
    MFS = "mfs"
    HOH = "hoh"
    QSS = "qss"


def round_irs(value: float, round_to_whole: bool = False) -> float:
    """Round half-up at 0.50 if whole-dollar mode is enabled, else round to cents."""
    if round_to_whole:
        # IRS instruction: drop amounts under 50 cents, increase 50 to 99 cents to next dollar
        if value >= 0:
            return float(int(value + 0.5 + 1e-9))
        return -float(int(abs(value) + 0.5 + 1e-9))
    return round(float(value) + (1e-9 if value >= 0 else -1e-9), 2)


def is_senior_65_plus(dob_str: str, tax_year: int = 2026) -> bool:
    """Return True if taxpayer turns 65+ by Jan 1 following tax_year (IRS: born before Jan 2 of tax_year-64)."""
    if not dob_str:
        return False
    try:
        dob = date.fromisoformat(dob_str.strip())
        return dob < date(int(tax_year) - 64, 1, 2)
    except ValueError:
        return False


def is_born_before_jan_2_1962(dob_str: str) -> bool:
    """Return True if YYYY-MM-DD date of birth is on or before 1962-01-01."""
    return is_senior_65_plus(dob_str, 2026)


def age_at_end_of_year(dob_str: str, tax_year: int = 2026) -> Optional[int]:
    """Compute age as of Dec 31 of tax_year (IRS considers Jan 1 birthdays as turning age on Dec 31 prior)."""
    if not dob_str:
        return None
    try:
        dob = date.fromisoformat(dob_str.strip())
    except ValueError:
        return None
    return int(tax_year) - dob.year


def age_at_end_of_2026(dob_str: str) -> Optional[int]:
    """Compute age as of Dec 31, 2026."""
    return age_at_end_of_year(dob_str, 2026)


@dataclass
class PersonInfo:
    first_name: str = ""
    middle_initial: str = ""
    last_name: str = ""
    second_last_name: str = ""
    ssn: str = ""
    dob: str = ""  # YYYY-MM-DD
    occupation: str = ""
    has_valid_ssn: bool = True
    is_us_citizen_or_authorized: bool = True  # Form 1040 p1 Work Authorization question
    is_prwora_eligible: bool = True  # Schedule 3-A: citizen, US national, or qualified alien
    is_nonresident_or_dual_status: bool = False
    is_blind: bool = False
    can_be_claimed_as_dependent: bool = False
    covered_by_retirement_plan: bool = False
    presidential_fund: bool = False
    deceased: bool = False
    date_of_death: str = ""
    ip_pin: str = ""

    @property
    def full_last_name(self) -> str:
        return " ".join(p.strip() for p in (self.last_name, self.second_last_name) if p and p.strip())

    def is_senior_for_year(self, tax_year: int = 2026) -> bool:
        return is_senior_65_plus(self.dob, tax_year)

    @property
    def is_65_or_older(self) -> bool:
        return is_born_before_jan_2_1962(self.dob)


@dataclass
class DependentInfo:
    first_name: str = ""
    last_name: str = ""
    second_last_name: str = ""
    ssn: str = ""
    relationship: str = ""
    dob: str = ""  # YYYY-MM-DD
    has_valid_ssn: bool = True
    is_us_citizen_national_resident: bool = True
    lived_with_taxpayer_more_than_half_2026: bool = True
    lived_in_us_more_than_half_2026: bool = True
    months_lived_in_us_2026: int = 12
    full_time_student: bool = False
    permanently_totally_disabled: bool = False
    qualifies_ctc: bool = False
    qualifies_odc: bool = False
    qualifies_eic: bool = False

    @property
    def full_last_name(self) -> str:
        return " ".join(p.strip() for p in (self.last_name, self.second_last_name) if p and p.strip())


@dataclass
class W2Entry:
    id: str = ""
    owner: str = "taxpayer"  # taxpayer | spouse
    employer_name: str = ""
    employer_ein: str = ""
    wages_box1: float = 0.0
    fed_withheld_box2: float = 0.0
    ss_wages_box3: float = 0.0
    ss_tax_box4: float = 0.0
    medicare_wages_box5: float = 0.0
    medicare_tax_box6: float = 0.0
    dependent_care_box10: float = 0.0
    nonqualified_plan_box11: float = 0.0
    qualified_tips_tp: float = 0.0  # Box 12 code TP
    qualified_overtime_tt: float = 0.0  # Box 12 code TT
    medicaid_waiver_ii: float = 0.0  # Box 12 code II
    combat_pay_q: float = 0.0  # Box 12 code Q
    adoption_benefits_t: float = 0.0  # Box 12 code T
    trump_account_ta: float = 0.0  # Box 12 code TA
    elective_deferrals: float = 0.0  # Box 12 D/E/G/S
    retirement_plan_box13: bool = False
    statutory_employee_box13: bool = False
    ttoc_box14b: str = ""
    is_household_employee: bool = False
    include_medicaid_in_earned_income: bool = False
    source_file: str = ""


@dataclass
class Form1099IntEntry:
    id: str = ""
    payer_name: str = ""
    interest_box1: float = 0.0
    early_withdrawal_penalty_box2: float = 0.0
    us_savings_bond_box3: float = 0.0
    fed_withheld_box4: float = 0.0
    foreign_tax_paid_box6: float = 0.0
    tax_exempt_interest_box8: float = 0.0
    source_file: str = ""


@dataclass
class Form1099DivEntry:
    id: str = ""
    payer_name: str = ""
    ordinary_dividends_box1a: float = 0.0
    qualified_dividends_box1b: float = 0.0
    capital_gain_dist_box2a: float = 0.0
    unrecap_1250_box2b: float = 0.0
    sec_1202_box2c: float = 0.0
    collectibles_28_box2d: float = 0.0
    fed_withheld_box4: float = 0.0
    foreign_tax_paid_box7: float = 0.0
    exempt_interest_dividends_box12: float = 0.0
    source_file: str = ""


@dataclass
class Form1099REntry:
    id: str = ""
    owner: str = "taxpayer"
    payer_name: str = ""
    is_ira: bool = False
    gross_distribution_box1: float = 0.0
    taxable_amount_box2a: float = 0.0
    taxable_not_determined: bool = False
    fed_withheld_box4: float = 0.0
    dist_code_box7: str = ""
    is_rollover: bool = False
    is_qcd: bool = False
    is_hfd: bool = False
    is_pso_exclusion: bool = False
    pso_premiums_paid: float = 0.0
    early_distribution_subject_to_10pct: bool = False
    source_file: str = ""


@dataclass
class Form1099NecMiscKEntry:
    id: str = ""
    form_type: str = "1099-NEC"  # 1099-NEC | 1099-MISC | 1099-K
    owner: str = "taxpayer"
    payer_name: str = ""
    payer_tin: str = ""
    business_name: str = ""
    business_ein: str = ""
    nonemployee_comp_or_gross: float = 0.0
    other_expenses: float = 0.0
    fed_withheld: float = 0.0
    qualified_tips: float = 0.0
    ttoc_code: str = ""
    qualified_overtime: float = 0.0
    is_personal_item_loss_or_error_1099k: float = 0.0
    source_file: str = ""


@dataclass
class Form1099BEntry:
    id: str = ""
    payer_name: str = ""
    description: str = ""
    term: str = "short"  # "short" | "long"
    date_acquired: str = ""
    date_sold: str = ""
    proceeds: float = 0.0
    cost_basis: float = 0.0
    adj_code: str = ""
    wash_sale_adj: float = 0.0
    fed_withheld_box4: float = 0.0
    basis_reported_to_irs: bool = True
    source_file: str = ""


@dataclass
class VehicleLoanEntry:
    id: str = ""
    vin: str = ""
    interest_paid_1098vli: float = 0.0
    deducted_elsewhere: float = 0.0
    original_use_with_taxpayer: bool = True
    final_assembly_in_us: bool = True
    originated_after_2024: bool = True
    personal_use_over_50pct: bool = True
    secured_by_first_lien: bool = True
    source_file: str = ""


@dataclass
class Form1098MortgageEntry:
    id: str = ""
    lender_name: str = ""
    lender_tin: str = ""
    mortgage_interest_box1: float = 0.0
    outstanding_principal_box2: float = 0.0
    origination_date_box3: str = ""  # YYYY-MM-DD
    refund_of_overpaid_interest_box4: float = 0.0
    mortgage_insurance_premiums_box5: float = 0.0
    points_paid_box6: float = 0.0
    property_taxes_box10: float = 0.0
    all_used_to_buy_build_improve: bool = True
    source_file: str = ""


@dataclass
class Form1095AEntry:
    id: str = ""
    marketplace_id: str = ""
    policy_number: str = ""
    recipient_name: str = ""
    coverage_start_date: str = ""
    coverage_termination_date: str = ""
    monthly_rows: list[dict[str, float]] = field(
        default_factory=lambda: [{"a": 0.0, "b": 0.0, "c": 0.0} for _ in range(12)]
    )
    source_file: str = ""


@dataclass
class TaxReturnInput:
    # Profile & metadata
    profile_name: str = "My 2026 Return"
    tax_year: int = 2026
    round_whole_dollars: bool = True
    filing_status: FilingStatus = FilingStatus.SINGLE

    # Personal & address
    taxpayer: PersonInfo = field(default_factory=PersonInfo)
    spouse: PersonInfo = field(default_factory=PersonInfo)
    street_address: str = ""
    apt_no: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    foreign_country: str = ""
    foreign_province: str = ""
    foreign_postal: str = ""
    daytime_phone: str = ""
    email: str = ""

    # Form 1040 p1 flags
    main_home_in_us_over_half_2026: bool = True
    mfs_spouse_name: str = ""
    hoh_or_qss_nondependent_child_name: str = ""
    mfs_lived_apart_all_year: bool = False
    mfs_spouse_itemizes: bool = False
    elect_nra_spouse_resident: bool = False
    nra_spouse_name: str = ""
    digital_assets_yes: bool = False
    dependents_over_4: bool = False
    separated_spouses_eic_rule: bool = False
    dependents: list[DependentInfo] = field(default_factory=list)

    # Income documents
    w2s: list[W2Entry] = field(default_factory=list)
    form_1099_ints: list[Form1099IntEntry] = field(default_factory=list)
    form_1099_divs: list[Form1099DivEntry] = field(default_factory=list)
    form_1099_rs: list[Form1099REntry] = field(default_factory=list)
    form_1099_necs: list[Form1099NecMiscKEntry] = field(default_factory=list)
    form_1099_bs: list[Form1099BEntry] = field(default_factory=list)
    vehicle_loans: list[VehicleLoanEntry] = field(default_factory=list)
    form_1098_mortgages: list[Form1098MortgageEntry] = field(default_factory=list)
    form_1095as: list[Form1095AEntry] = field(default_factory=list)

    # Direct income / Form 1040 inputs
    household_wages_not_w2: float = 0.0
    unreported_tips: float = 0.0
    medicaid_waiver_not_w2: float = 0.0
    taxable_dep_care_form2441: float = 0.0
    taxable_adoption_form8839: float = 0.0
    form_8919_wages: float = 0.0
    other_earned_income: float = 0.0
    elect_combat_pay_eic: bool = False
    ssa_1099_box5_total: float = 0.0
    ssa_fed_withheld: float = 0.0
    ssa_lump_sum_election: bool = False
    capital_gain_or_loss_net: float = 0.0
    schedule_d_not_required: bool = True
    schedule_d_line15_ltcg: float = 0.0
    schedule_d_line16_net: float = 0.0
    uses_schedule_d_tax_worksheet: bool = False
    cap_loss_carryover_st: float = 0.0
    cap_loss_carryover_lt: float = 0.0

    # Schedule C Business & Detailed Expenses
    sch_c_business_name: str = ""
    sch_c_profession: str = ""
    sch_c_business_code: str = ""
    sch_c_ein: str = ""
    sch_c_gross_receipts: float = 0.0
    sch_c_advertising: float = 0.0
    sch_c_car_truck: float = 0.0
    sch_c_contract_labor: float = 0.0
    sch_c_insurance: float = 0.0
    sch_c_legal_prof: float = 0.0
    sch_c_office: float = 0.0
    sch_c_supplies: float = 0.0
    sch_c_travel: float = 0.0
    sch_c_meals_gross: float = 0.0
    sch_c_utilities: float = 0.0
    sch_c_other_expenses: float = 0.0
    sch_c_home_office: float = 0.0
    other_withholding_w2g_8959_k1: float = 0.0

    # Schedule 1 Part I (Additional income)
    sch1_taxable_state_refunds: float = 0.0
    sch1_alimony_received: float = 0.0
    sch1_alimony_received_date: str = ""
    sch1_other_gains_4797_4684: float = 0.0
    sch1_rental_partnership_sch_e: float = 0.0
    sch1_farm_sch_f: float = 0.0
    sch1_unemployment_comp: float = 0.0
    sch1_unemployment_repaid: float = 0.0
    sch1_nol_deduction: float = 0.0  # entered positive, subtracted on 8a
    sch1_gambling_winnings: float = 0.0
    sch1_canceled_debt: float = 0.0
    sch1_form2555_exclusion: float = 0.0  # entered positive, subtracted on 8d
    sch1_form2555_housing_excl: float = 0.0  # line 50 for MAGI
    sch1_excluded_puerto_rico_income: float = 0.0
    sch1_form4563_exclusion: float = 0.0
    sch1_form8853_income: float = 0.0
    sch1_form8889_income: float = 0.0
    sch1_alaska_pfd: float = 0.0
    sch1_jury_duty: float = 0.0
    sch1_prizes_awards: float = 0.0
    sch1_hobby_income: float = 0.0
    sch1_stock_options: float = 0.0
    sch1_personal_prop_rental: float = 0.0
    sch1_olympic_usoc: float = 0.0
    sch1_scholarships_not_w2: float = 0.0
    sch1_digital_assets_ordinary: float = 0.0
    sch1_other_income_8z: float = 0.0
    sch1_other_income_8z_desc: str = ""

    # Schedule 1 Part II (Adjustments to income)
    sch1_educator_expenses_taxpayer: float = 0.0
    sch1_educator_expenses_spouse: float = 0.0
    sch1_reservist_artist_2106: float = 0.0
    sch1_hsa_deduction_8889: float = 0.0
    sch1_moving_expenses_3903: float = 0.0
    sch1_se_retirement_sep_simple: float = 0.0
    sch1_se_health_insurance_paid: float = 0.0
    sch1_alimony_paid: float = 0.0
    sch1_alimony_paid_ssn: str = ""
    sch1_alimony_paid_date: str = ""
    sch1_trad_ira_contrib_taxpayer: float = 0.0
    sch1_trad_ira_contrib_spouse: float = 0.0
    sch1_student_loan_interest_paid: float = 0.0
    sch1_archer_msa_8853: float = 0.0
    sch1_jury_duty_given_to_employer: float = 0.0
    sch1_personal_prop_rental_expenses: float = 0.0
    sch1_other_adj_24z: float = 0.0
    sch1_other_adj_24z_desc: str = ""

    # Schedule B (Interest, Dividends & Foreign Accounts)
    sch_b_excluded_savings_bond_interest: float = 0.0
    sch_b_has_foreign_account: bool = False
    sch_b_must_file_fbar: bool = False
    sch_b_foreign_country: str = ""
    sch_b_foreign_trust: bool = False

    # Deductions, Schedule A (Form 1098 / SALT / Charity) & QBI
    use_itemized_deductions: bool = False
    sch_a_auto_optimize: bool = True
    itemized_deductions_amount: float = 0.0
    sch_a_medical_expenses: float = 0.0
    sch_a_elect_sales_tax: bool = False
    sch_a_state_local_income_or_sales_tax: float = 0.0
    sch_a_real_estate_taxes: float = 0.0
    sch_a_personal_property_taxes: float = 0.0
    sch_a_other_taxes: float = 0.0
    sch_a_other_taxes_desc: str = ""
    sch_a_mortgage_interest_not_1098: float = 0.0
    sch_a_mortgage_not_1098_recipient: str = ""
    sch_a_points_not_1098: float = 0.0
    sch_a_mortgage_insurance_override: Optional[float] = None
    sch_a_investment_interest: float = 0.0
    sch_a_charity_cash: float = 0.0
    sch_a_charity_noncash: float = 0.0
    sch_a_charity_carryover: float = 0.0
    sch_a_casualty_loss_4684: float = 0.0
    sch_a_other_deductions_17z: float = 0.0
    net_qualified_disaster_loss: float = 0.0
    non_itemizer_cash_charity: float = 0.0  # Line 12f (up to $1,000 / $2,000 MFJ)
    qbi_deduction_override: Optional[float] = None
    qualified_business_income_total: float = 0.0

    # Schedule 1-A inputs (Form 4137 tips, extra overrides)
    sch1a_form4137_tips: float = 0.0

    # Schedule 2 & 3 & credits & payments
    sch2_excess_aptc_repayment: float = 0.0
    sch2_amt_6251: float = 0.0
    sch2_niit_8960_override: Optional[float] = None
    sch2_addl_medicare_8959_override: Optional[float] = None
    sch2_household_emp_tax: float = 0.0
    sch2_other_taxes: float = 0.0

    sch3_foreign_tax_credit_override: Optional[float] = None
    sch3_child_dep_care_2441: float = 0.0
    sch3_education_nonrefundable_8863: float = 0.0
    sch3_savers_credit_8880: float = 0.0
    sch3_other_nonrefundable: float = 0.0
    sch3_net_ptc_8962: float = 0.0
    sch3_extension_payment_4868: float = 0.0
    sch3_fuel_tax_credit_4136: float = 0.0
    sch3_other_refundable: float = 0.0

    # Form 8962 (Premium Tax Credit / 1095-A) options
    f8962_mfs_exception: bool = False
    f8962_dependents_magi: float = 0.0
    f8962_fpl_region: str = "auto"  # auto | 48_states | alaska | hawaii
    f8962_family_size_override: Optional[int] = None
    f8962_below_100_fpl_exception: bool = True

    # CTC / ACTC / AOTC / Adoption / 1062 / Estimated payments
    ctc_odc_line19_override: Optional[float] = None
    actc_line28_override: Optional[float] = None
    aotc_refundable_line29: float = 0.0
    adoption_refundable_line30: float = 0.0
    form_1062_line15_installment: float = 0.0
    estimated_tax_payments_2026: float = 0.0
    estimated_tax_penalty_line38: float = 0.0
    opt_out_federal_public_benefit_sch3a: bool = False
    eic_disqualified_or_opt_out: bool = False
    apply_overpayment_to_2027: float = 0.0

    # Direct deposit & signing
    reviewed_vault_docs: list[str] = field(default_factory=list)
    routing_number: str = ""
    account_number: str = ""
    account_type: str = ""  # "" | "checking" | "savings"
    third_party_designee: bool = False
    third_party_name: str = ""
    third_party_phone: str = ""
    third_party_pin: str = ""
    tp_signature_text: str = ""
    tp_signature_image: str = ""  # data:image/png;base64,...
    tp_signature_date: str = ""
    sp_signature_text: str = ""
    sp_signature_image: str = ""
    sp_signature_date: str = ""

    # Form W-4 (2026) standalone/helper inputs
    w4_two_jobs_only_checkbox: bool = False
    w4_step2_mode: str = "auto"  # auto | none | 2a_estimator | 2b_worksheet | 2c_checkbox
    w4_job1_annual_wages: float = 0.0
    w4_job2_annual_wages: float = 0.0
    w4_job3_annual_wages: float = 0.0
    w4_pay_periods_per_year: int = 26  # 52 weekly | 26 biweekly | 24 semimonthly | 12 monthly
    w4_remaining_pay_periods: Optional[int] = None  # None -> full year (pay_periods_per_year); 0 allowed
    w4_gross_pay_per_period: float = 0.0
    w4_pretax_deductions_per_period: float = 0.0  # 401(k)/403(b), Sec. 125 medical, payroll HSA
    w4_ytd_fed_withheld: float = 0.0
    w4_other_income_step4a: float = 0.0
    w4_extra_withholding_step4c: float = 0.0
    w4_other_credits_step3: float = 0.0
    w4_exempt: bool = False
    w4_exempt_prior_zero_tax: bool = False
    w4_exempt_current_zero_tax: bool = False
    w4_is_nonresident_alien: bool = False  # IRS Notice 1392
    w4_more_than_3_jobs: bool = False
    w4_itemized_medical: float = 0.0
    w4_itemized_salt: float = 0.0
    w4_itemized_mortgage_interest: float = 0.0
    w4_itemized_charity: float = 0.0
    w4_itemized_other: float = 0.0

    # Form 1040-ES (2026) helper inputs
    es_expected_agi: Optional[float] = None
    es_prior_year_2025_tax: float = 0.0
    es_prior_year_2025_agi: float = 0.0
    es_2025_overpayment_applied: float = 0.0
    es_farming_or_fishing: bool = False

    # Form 4868 (Extension of Time to File)
    f4868_total_tax_override: Optional[float] = None
    f4868_payments_override: Optional[float] = None
    f4868_amount_paying: float = 0.0
    f4868_out_of_country: bool = False
    f4868_form_1040nr_no_withholding: bool = False

    # Form 9465 (Rev. 12-2026 Installment Agreement Request)
    f9465_forms_text: str = "Form 1040"
    f9465_new_address_1b: bool = False
    f9465_sole_prop_name_2: str = ""
    f9465_sole_prop_ein_2: str = ""
    f9465_best_time_home_3: str = ""
    f9465_work_phone_4: str = ""
    f9465_work_ext_4: str = ""
    f9465_work_best_time_4: str = ""
    f9465_amount_owed_override: Optional[float] = None
    f9465_additional_balances_line6: float = 0.0
    f9465_initial_payment_line8: float = 0.0
    f9465_monthly_payment_line10: float = 0.0
    f9465_payment_day_line11: int = 15
    f9465_routing_12a: str = ""
    f9465_account_12b: str = ""
    f9465_low_income_12c: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["filing_status"] = self.filing_status.value
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TaxReturnInput":
        data = dict(raw or {})
        fs = data.get("filing_status", "single")
        if isinstance(fs, str):
            try:
                data["filing_status"] = FilingStatus(fs)
            except ValueError:
                data["filing_status"] = FilingStatus.SINGLE

        if isinstance(data.get("taxpayer"), dict):
            data["taxpayer"] = PersonInfo(**{k: v for k, v in data["taxpayer"].items() if k in PersonInfo.__dataclass_fields__})
        if isinstance(data.get("spouse"), dict):
            data["spouse"] = PersonInfo(**{k: v for k, v in data["spouse"].items() if k in PersonInfo.__dataclass_fields__})
        if isinstance(data.get("dependents"), list):
            data["dependents"] = [
                DependentInfo(**{k: v for k, v in d.items() if k in DependentInfo.__dataclass_fields__})
                for d in data["dependents"] if isinstance(d, dict)
            ]
        list_specs = [
            ("w2s", W2Entry),
            ("form_1099_ints", Form1099IntEntry),
            ("form_1099_divs", Form1099DivEntry),
            ("form_1099_rs", Form1099REntry),
            ("form_1099_necs", Form1099NecMiscKEntry),
            ("form_1099_bs", Form1099BEntry),
            ("vehicle_loans", VehicleLoanEntry),
            ("form_1098_mortgages", Form1098MortgageEntry),
            ("form_1095as", Form1095AEntry),
        ]
        for key, klass in list_specs:
            if isinstance(data.get(key), list):
                cleaned_items = []
                for item in data[key]:
                    if not isinstance(item, dict):
                        continue
                    filtered = {k: v for k, v in item.items() if k in klass.__dataclass_fields__}
                    if klass is Form1095AEntry and isinstance(filtered.get("monthly_rows"), list):
                        norm_rows = []
                        for i in range(12):
                            r = filtered["monthly_rows"][i] if i < len(filtered["monthly_rows"]) and isinstance(filtered["monthly_rows"][i], dict) else {}
                            norm_rows.append({
                                "a": float(r.get("a", 0.0) or 0.0),
                                "b": float(r.get("b", 0.0) or 0.0),
                                "c": float(r.get("c", 0.0) or 0.0),
                            })
                        filtered["monthly_rows"] = norm_rows
                    cleaned_items.append(klass(**filtered))
                data[key] = cleaned_items
        if isinstance(data.get("reviewed_vault_docs"), list):
            data["reviewed_vault_docs"] = [str(x) for x in data["reviewed_vault_docs"] if x]
        valid_fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid_fields)
