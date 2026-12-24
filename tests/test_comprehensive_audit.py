"""Permanent 3-layer regression & integrity audit suite for TaxPrep Local.

Covers:
  1. Layer 1 — UI data-bind* / dynamic repeater field bindings -> TaxReturnInput models.
  2. Layer 2 — 11 real-world IRS 2026 scenarios + 2027 rules + edge cases + PDF packet roundtrip.
  3. Layer 3 — i18n EN/ES parity (zero duplicates/missing), DOM IDs, tab targets, CSS vars, API bridge.
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import fields
from pathlib import Path

import pypdfium2 as pdfium

from app.engine import models as tax_models
from app.engine.form_1040 import calculate_return
from app.engine.models import (
    DependentInfo,
    FilingStatus,
    Form1095AEntry,
    Form1098MortgageEntry,
    Form1099BEntry,
    Form1099DivEntry,
    Form1099IntEntry,
    Form1099NecMiscKEntry,
    Form1099REntry,
    PersonInfo,
    TaxReturnInput,
    VehicleLoanEntry,
    W2Entry,
)
from app.pdf.filler import generate_all_packet_pdf
from app.pdf.pdf_utils import extract_page_text_and_words

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = ROOT / "app" / "ui"


def _path_exists(d: dict, path: str) -> bool:
    cur = d
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False
    return True


def _flatten_keys(obj, prefix: str = "") -> set[str]:
    out: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else k
            out.add(p)
            out |= _flatten_keys(v, p)
    return out


def test_layer1_ui_field_bindings_and_models_integrity():
    """Every static HTML data-bind* attribute and dynamic JS repeater field must map to a valid model field."""
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    sample_dict = TaxReturnInput().to_dict()

    bind_attrs = set(re.findall(r'data-bind(?:-(?:num|check|bool|int))?="([^"]+)"', html))
    assert len(bind_attrs) >= 80
    missing_binds = sorted(p for p in bind_attrs if not _path_exists(sample_dict, p))
    assert missing_binds == [], f"HTML data-bind* paths missing in TaxReturnInput: {missing_binds}"

    cls_map = {
        "dependents": tax_models.DependentInfo,
        "w2s": tax_models.W2Entry,
        "form_1098_mortgages": tax_models.Form1098MortgageEntry,
        "vehicle_loans": tax_models.VehicleLoanEntry,
        "form_1095as": tax_models.Form1095AEntry,
        "form_1099_ints": tax_models.Form1099IntEntry,
        "form_1099_divs": tax_models.Form1099DivEntry,
        "form_1099_rs": tax_models.Form1099REntry,
        "form_1099_necs": tax_models.Form1099NecMiscKEntry,
        "form_1099_bs": tax_models.Form1099BEntry,
    }
    mf_hits = re.findall(r'makeFieldHtml\([^\n]+?,\s*"([a-zA-Z0-9_]+)"\s*,\s*idx\s*,\s*"([a-zA-Z0-9_]+)"', app_js)
    assert len(mf_hits) >= 40
    bad_mf = []
    for fname, lname in mf_hits:
        valid = {f.name for f in fields(cls_map[lname])} if lname in cls_map else set()
        if fname not in valid:
            bad_mf.append((lname, fname))
    assert bad_mf == [], f"Dynamic makeFieldHtml mismatches: {bad_mf}"


def test_layer3_ui_i18n_dom_css_and_api_parity():
    """Guard against duplicate/missing i18n keys, broken DOM IDs, undefined CSS vars, and bridge mismatches."""
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    i18n_js = (UI_DIR / "i18n.js").read_text(encoding="utf-8")
    styles_css = (UI_DIR / "styles.css").read_text(encoding="utf-8")
    main_py = (ROOT / "app" / "main.py").read_text(encoding="utf-8")

    # 1. i18n EN/ES exact parity & zero duplicate keys
    en_block = i18n_js[i18n_js.index("en: {"):i18n_js.index("  es: {")]
    es_block = i18n_js[i18n_js.index("  es: {"):]
    en_list = re.findall(r"^\s{4}([A-Za-z0-9_]+)\s*:", en_block, re.M)
    es_list = re.findall(r"^\s{4}([A-Za-z0-9_]+)\s*:", es_block, re.M)
    en_keys, es_keys = set(en_list), set(es_list)

    assert sorted({k for k in en_list if en_list.count(k) > 1}) == [], "Duplicate EN i18n keys"
    assert sorted({k for k in es_list if es_list.count(k) > 1}) == [], "Duplicate ES i18n keys"
    assert sorted(en_keys - es_keys) == [], f"Missing ES keys: {sorted(en_keys - es_keys)}"
    assert sorted(es_keys - en_keys) == [], f"Missing EN keys: {sorted(es_keys - en_keys)}"

    html_i18n = set(re.findall(r'data-(?:i18n|tooltip-i18n|title-i18n|i18n-placeholder)="([^"]+)"', html))
    js_t_calls = set(re.findall(r'\bt\("([A-Za-z0-9_]+)"\)', app_js))
    used_i18n = html_i18n | js_t_calls
    assert sorted(used_i18n - en_keys) == [], f"Used i18n keys missing in EN: {sorted(used_i18n - en_keys)}"
    assert sorted(used_i18n - es_keys) == [], f"Used i18n keys missing in ES: {sorted(used_i18n - es_keys)}"

    # 2. DOM IDs, duplicate IDs, and tab routing
    all_id_list = re.findall(r'\bid="([^"]+)"', html)
    assert sorted({i for i in all_id_list if all_id_list.count(i) > 1}) == [], "Duplicate HTML IDs"
    html_ids = set(all_id_list)
    js_dyn_ids = set(re.findall(r'\bid="([^"${}]+)"', app_js))
    js_get_ids = set(re.findall(r'getElementById\("([^"]+)"\)', app_js))
    assert sorted(js_get_ids - html_ids - js_dyn_ids) == [], "Missing DOM IDs referenced by app.js"

    tab_panels = set(re.findall(r'id="tab-([a-zA-Z0-9_-]+)"', html))
    nav_tabs = set(re.findall(r'data-tab="([a-zA-Z0-9_-]+)"', html))
    wiz_tabs = set(re.findall(r'data-(?:next|prev)-tab="([a-zA-Z0-9_-]+)"', html))
    js_tabs = set(re.findall(r'switchTab\("([a-zA-Z0-9_-]+)"\)', app_js))
    assert sorted((nav_tabs | wiz_tabs | js_tabs) - tab_panels) == [], "Unknown tab target"

    # 3. CSS brace balance & zero undefined CSS variables without fallback
    assert styles_css.count("{") == styles_css.count("}")
    defined_vars = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", styles_css))
    undef_vars = sorted({
        m.group(1)
        for m in re.finditer(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(\)|,)", styles_css)
        if m.group(2) == ")" and m.group(1) not in defined_vars
    })
    assert undef_vars == [], f"Undefined CSS variables without fallback: {undef_vars}"

    # 4. pywebview JS -> TaxPrepApi Python bridge parity
    tree = ast.parse(main_py)
    api_methods = {
        item.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "TaxPrepApi"
        for item in node.body
        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_")
    }
    js_api_calls = set(re.findall(r"window\.pywebview\.api\.([a-zA-Z0-9_]+)", app_js))
    assert sorted(js_api_calls - api_methods) == [], "JS calls unknown TaxPrepApi method"

    # 5. Deep key parity between rules_2026.json and rules_2027.json
    r26 = json.loads((ROOT / "data" / "rules_2026.json").read_text(encoding="utf-8"))
    r27 = json.loads((ROOT / "data" / "rules_2027.json").read_text(encoding="utf-8"))
    assert _flatten_keys(r26) == _flatten_keys(r27)


def test_layer2_irs_2026_real_scenarios_and_regressions():
    """End-to-end verification of 11 real IRS 2026 scenarios, edge cases, and 2027 provisional rules."""
    # Scenario 1: Single W-2 + Form 1098 Mortgage + SALT + Charity (Itemize beats Standard)
    s1 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Maria", last_name="Lopez", second_last_name="Rivera", dob="1990-05-10", ssn="123-45-6789"),
        w2s=[W2Entry(employer_name="Acme Corp", wages_box1=85000.0, fed_withheld_box2=11500.0, ss_wages_box3=85000.0, ss_tax_box4=5270.0, medicare_wages_box5=85000.0, medicare_tax_box6=1232.50)],
        form_1098_mortgages=[Form1098MortgageEntry(lender_name="First Bank", mortgage_interest_box1=14500.0, outstanding_principal_box2=320000.0, property_taxes_box10=4800.0)],
        sch_a_state_local_income_or_sales_tax=3200.0,
        sch_a_charity_cash=1500.0,
        non_itemizer_cash_charity=1000.0,
        round_whole_dollars=True,
    )
    r1 = calculate_return(s1)
    assert r1.line_11a_agi == 85000
    assert r1.std_ded_detail.is_itemizing is True
    assert r1.line_12e_deduction == 23575
    assert r1.line_12f_non_itemizer_charity == 0
    assert r1.line_15_taxable_income == 61425
    assert r1.line_35a_refund == 11500 - r1.line_16_tax

    # Scenario 2: MFJ + 2 Kids CTC + ACTC + EIC + OBBBA Tips & Overtime
    s2 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Carlos", last_name="Diaz", dob="1988-03-15", ssn="111-22-3333"),
        spouse=PersonInfo(first_name="Ana", last_name="Diaz", dob="1990-08-20", ssn="222-33-4444"),
        dependents=[
            DependentInfo(first_name="Leo", last_name="Diaz", dob="2018-04-01", relationship="Son", has_valid_ssn=True, qualifies_ctc=True, qualifies_eic=True),
            DependentInfo(first_name="Mia", last_name="Diaz", dob="2021-09-12", relationship="Daughter", has_valid_ssn=True, qualifies_ctc=True, qualifies_eic=True),
        ],
        w2s=[
            W2Entry(owner="taxpayer", wages_box1=42000.0, fed_withheld_box2=1800.0, qualified_tips_tp=6000.0, qualified_overtime_tt=3500.0, ss_wages_box3=42000.0, ss_tax_box4=2604.0, medicare_wages_box5=42000.0, medicare_tax_box6=609.0),
            W2Entry(owner="spouse", wages_box1=14000.0, fed_withheld_box2=400.0, ss_wages_box3=14000.0, ss_tax_box4=868.0, medicare_wages_box5=14000.0, medicare_tax_box6=203.0),
        ],
        round_whole_dollars=True,
    )
    r2 = calculate_return(s2)
    assert r2.line_13a_sch1a_deductions == 9500
    assert r2.line_15_taxable_income == 14300
    assert r2.line_19_ctc_odc == r2.line_16_tax
    assert r2.line_28_actc == 4400 - r2.line_19_ctc_odc
    assert r2.line_27a_eic > 0

    # Scenario 3 (Regression): MFJ with Taxpayer ITIN + Spouse Valid SSN qualifies for CTC (not EIC)
    s3 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Luis", last_name="Perez", dob="1985-01-10", ssn="900-12-3456", has_valid_ssn=False),
        spouse=PersonInfo(first_name="Elena", last_name="Perez", dob="1987-06-22", ssn="333-44-5555", has_valid_ssn=True),
        dependents=[DependentInfo(first_name="Sofia", last_name="Perez", dob="2019-02-14", relationship="Daughter", has_valid_ssn=True, qualifies_ctc=True, qualifies_eic=True)],
        w2s=[W2Entry(owner="spouse", wages_box1=50000.0, fed_withheld_box2=3000.0)],
        round_whole_dollars=True,
    )
    r3 = calculate_return(s3)
    assert r3.schedule_8812.line_5_ctc_gross == 2200.0
    assert r3.line_27a_eic == 0

    # Scenario 4 (Regression): Excluded Medicaid waiver on W-2 reduces EIC earned income (never double-added)
    s4 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Rosa", last_name="Cruz", dob="1986-07-04", ssn="444-55-6666"),
        dependents=[DependentInfo(first_name="Mateo", last_name="Cruz", dob="2018-01-01", relationship="Son", has_valid_ssn=True, qualifies_ctc=True, qualifies_eic=True)],
        w2s=[W2Entry(wages_box1=25000.0, medicaid_waiver_ii=10000.0, include_medicaid_in_earned_income=False)],
        round_whole_dollars=True,
    )
    r4 = calculate_return(s4)
    assert r4.line_11a_agi == 15000
    assert r4.eic_detail.earned_income == 15000.0

    # Scenario 5: Self-Employed 1099-NEC + Sch C + Home Office + SE Tax + SE Health + QBI
    s5 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="David", last_name="Vega", dob="1992-11-11", ssn="555-66-7777"),
        form_1099_necs=[Form1099NecMiscKEntry(payer_name="Client A", nonemployee_comp_or_gross=80000.0, other_expenses=5000.0)],
        sch_c_office=2000.0,
        sch_c_meals_gross=1000.0,
        sch_c_home_office=1500.0,
        sch1_se_health_insurance_paid=4800.0,
        estimated_tax_payments_2026=15000.0,
        round_whole_dollars=True,
    )
    r5 = calculate_return(s5)
    assert r5.schedule_c.line_31_net_profit_or_loss == 71000.0
    assert r5.schedule_se.line_12_total_se_tax == 10031.98
    assert r5.schedule_1.line_15_se_tax_deduction == 5015.99
    assert r5.line_11a_agi == 61184
    assert r5.line_13b_qbi_deduction == 9017

    # Scenario 6 (Regression): Combined MFJ Spousal IRA deduction cannot exceed combined earned income
    s6 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Sam", last_name="Lee", dob="1985-05-05", ssn="111-11-1111"),
        spouse=PersonInfo(first_name="Pat", last_name="Lee", dob="1986-05-05", ssn="222-22-2222"),
        w2s=[W2Entry(owner="taxpayer", wages_box1=10000.0)],
        sch1_trad_ira_contrib_taxpayer=7500.0,
        sch1_trad_ira_contrib_spouse=7500.0,
        round_whole_dollars=True,
    )
    r6 = calculate_return(s6)
    assert r6.schedule_1.line_20_ira_deduction == 10000.0

    # Scenario 7: Senior 65+ MFJ + SSA-1099 + 1099-R + OBBBA Senior Bonus + 65+ Extra Std Deduction
    s7 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Jorge", last_name="Ruiz", dob="1958-04-12", ssn="666-77-8888"),
        spouse=PersonInfo(first_name="Marta", last_name="Ruiz", dob="1960-10-03", ssn="777-88-9999"),
        ssa_1099_box5_total=36000.0,
        form_1099_rs=[Form1099REntry(is_ira=False, gross_distribution_box1=45000.0, taxable_amount_box2a=45000.0, fed_withheld_box4=4500.0)],
        round_whole_dollars=True,
    )
    r7 = calculate_return(s7)
    assert r7.line_6b_ss_taxable == 22150
    assert r7.line_12e_deduction == 35500
    assert r7.line_13a_sch1a_deductions == 12000
    assert r7.line_15_taxable_income == 19650

    # Scenario 8: Qualified Dividends + 1099-B LTCG & Wash Sale taxed at 0% preferential LTCG bracket
    s8 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Alex", last_name="Chen", dob="1984-01-01", ssn="123-12-1234"),
        w2s=[W2Entry(wages_box1=45000.0, fed_withheld_box2=4000.0)],
        form_1099_divs=[Form1099DivEntry(ordinary_dividends_box1a=4000.0, qualified_dividends_box1b=3500.0)],
        form_1099_bs=[
            Form1099BEntry(description="VTI", term="long", proceeds=25000.0, cost_basis=15000.0, wash_sale_adj=0.0, basis_reported_to_irs=True),
            Form1099BEntry(description="AAPL", term="short", proceeds=4000.0, cost_basis=5000.0, wash_sale_adj=400.0, basis_reported_to_irs=True),
        ],
        round_whole_dollars=True,
    )
    r8 = calculate_return(s8)
    assert r8.schedule_d.line_16_combined == 9400.0
    assert r8.used_cap_gain_worksheet is True
    assert r8.line_16_tax < 3400

    # Scenario 9: Marketplace 1095-A + Form 8962 Over 400% FPL (2026 full excess APTC repayment)
    s9 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Nora", last_name="Gomez", dob="1991-09-09", ssn="888-99-0000"),
        w2s=[W2Entry(wages_box1=70000.0, fed_withheld_box2=8000.0)],
        form_1095as=[Form1095AEntry(monthly_rows=[{"a": 500.0, "b": 480.0, "c": 250.0} for _ in range(12)])],
        round_whole_dollars=True,
    )
    r9 = calculate_return(s9)
    assert r9.form_8962.line_6_over_400_pct is True
    assert r9.line_17_sch2_part1 == 3000

    # Scenario 10: High Earner Single (2 Employers Excess SS + Additional Medicare 0.9% + NIIT 3.8%)
    s10 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Victor", last_name="Ortiz", dob="1980-02-02", ssn="101-20-3040"),
        w2s=[
            W2Entry(owner="taxpayer", wages_box1=160000.0, fed_withheld_box2=32000.0, ss_wages_box3=160000.0, ss_tax_box4=9920.0, medicare_wages_box5=160000.0, medicare_tax_box6=2320.0),
            W2Entry(owner="taxpayer", wages_box1=120000.0, fed_withheld_box2=24000.0, ss_wages_box3=120000.0, ss_tax_box4=7440.0, medicare_wages_box5=120000.0, medicare_tax_box6=1740.0),
        ],
        form_1099_ints=[Form1099IntEntry(interest_box1=10000.0)],
        form_1099_bs=[Form1099BEntry(description="MSFT", term="long", proceeds=80000.0, cost_basis=50000.0)],
        round_whole_dollars=True,
    )
    r10 = calculate_return(s10)
    assert r10.schedule_3.line_11_excess_ss_withheld == 5921.0
    assert r10.schedule_2.line_17b_addl_medicare_wages == 720.0
    assert r10.schedule_2.line_6_niit == 1520.0
    assert r10.line_23_sch2_part2 == 2240

    # Scenario 11: MFS Special Caps (SALT $20.2k, Cap Loss -$1,500, Tips/OT/Senior blocked, Car Interest allowed)
    s11 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.MFS,
        taxpayer=PersonInfo(first_name="Elena", last_name="Vargas", dob="1955-01-01", ssn="303-40-5060"),
        mfs_spouse_itemizes=True,
        w2s=[W2Entry(wages_box1=90000.0, qualified_tips_tp=5000.0, qualified_overtime_tt=4000.0)],
        sch_a_state_local_income_or_sales_tax=25000.0,
        form_1099_bs=[Form1099BEntry(description="XYZ", term="short", proceeds=1000.0, cost_basis=6000.0)],
        vehicle_loans=[VehicleLoanEntry(vin="1FTFW1E50NFA12345", interest_paid_1098vli=3000.0)],
        round_whole_dollars=True,
    )
    r11 = calculate_return(s11)
    assert r11.line_7a_cap_gain_or_loss == -1500
    assert r11.schedule_a.line_5e_salt_limited == 20200.0
    assert r11.std_ded_detail.standard_deduction == 0.0
    assert r11.line_13a_sch1a_deductions == 3000

    # All 10 (tax year 2026/2027 x 5 filing statuses) + extreme values
    for yr in (2026, 2027):
        for fs in FilingStatus:
            res = calculate_return(
                TaxReturnInput(
                    tax_year=yr,
                    filing_status=fs,
                    taxpayer=PersonInfo(first_name="A", last_name="B", dob="1985-05-05", ssn="123-45-6789"),
                    spouse=PersonInfo(first_name="C", last_name="B", dob="1986-06-06", ssn="234-56-7890"),
                    w2s=[W2Entry(wages_box1=65000.0, fed_withheld_box2=7000.0)],
                )
            )
            assert res.line_11a_agi == 65000.0
            assert not (res.line_34_overpaid > 0 and res.line_37_amount_owed > 0)

    # Verify official IRS Rev. Proc. 2026-35 Tax Year 2027 adjustments in rules_2027.json
    r27_single = calculate_return(
        TaxReturnInput(
            tax_year=2027,
            filing_status=FilingStatus.SINGLE,
            taxpayer=PersonInfo(first_name="A", last_name="B", dob="1985-05-05", ssn="123-45-6789"),
            dependents=[DependentInfo(first_name="Kid", last_name="B", dob="2020-01-01", relationship="Child", has_valid_ssn=True, qualifies_ctc=True)],
            w2s=[W2Entry(wages_box1=65000.0, fed_withheld_box2=7000.0)],
        )
    )
    assert r27_single.line_12e_deduction == 16600.0
    assert r27_single.schedule_8812.line_5_ctc_gross == 2300.0

    # Verify Form 8962 and Schedule D 2026 PDF templates are final (non-DRAFT) 2026 forms
    for tmpl_name in ("form_8962_2026.pdf", "schedule_d_2026.pdf"):
        tdoc = pdfium.PdfDocument(str(ROOT / "templates" / tmpl_name))
        try:
            t0, _, _, _ = extract_page_text_and_words(tdoc[0])
            assert "2026" in t0 and "draft" not in t0.lower(), f"{tmpl_name} should be final 2026"
        finally:
            tdoc.close()


def test_layer2_complete_pdf_packet_roundtrip_integrity(tmp_path: Path):
    """Verify calculated totals & full last names land accurately inside generated IRS Form 1040 + Schedule A PDF."""
    inp = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Maria", last_name="Lopez", second_last_name="Rivera", dob="1990-05-10", ssn="123-45-6789"),
        w2s=[W2Entry(employer_name="Acme Corp", wages_box1=85000.0, fed_withheld_box2=11500.0, ss_wages_box3=85000.0, ss_tax_box4=5270.0, medicare_wages_box5=85000.0, medicare_tax_box6=1232.50)],
        form_1098_mortgages=[Form1098MortgageEntry(lender_name="First Bank", mortgage_interest_box1=14500.0, outstanding_principal_box2=320000.0, property_taxes_box10=4800.0)],
        sch_a_state_local_income_or_sales_tax=3200.0,
        sch_a_charity_cash=1500.0,
        round_whole_dollars=True,
    )
    out_pdf = tmp_path / "audit_packet.pdf"
    generate_all_packet_pdf(inp, out_pdf)
    assert out_pdf.exists() and out_pdf.stat().st_size > 10_000

    doc = pdfium.PdfDocument(str(out_pdf))
    try:
        pages_text = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                txt, _, _, _ = extract_page_text_and_words(page)
                pages_text.append(txt)
            finally:
                page.close()
    finally:
        doc.close()

    full_text = "\n".join(pages_text)
    for expected in ("Lopez Rivera", "85,000", "23,575", "61,425", "11,500"):
        assert expected in full_text, f"Expected {expected!r} in generated IRS PDF packet"
    assert "©" not in full_text


def test_layer2_final_2026_form8962_schedule_d_pdf_and_mileage_ai(tmp_path: Path):
    """Verify final 2026 Form 8962 & Schedule D PDFs stamp exact values and TaxPrep AI knows 2026 H1/H2 mileage."""
    from app.assistant.engine import ask_tax_assistant

    # 1. Schedule D (final 2026 template) PDF roundtrip
    inp_d = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Alex", last_name="Chen", dob="1984-01-01", ssn="123-12-1234"),
        w2s=[W2Entry(wages_box1=45000.0, fed_withheld_box2=4000.0)],
        form_1099_bs=[
            Form1099BEntry(description="VTI", term="long", proceeds=25000.0, cost_basis=15000.0, basis_reported_to_irs=True),
            Form1099BEntry(description="AAPL", term="short", proceeds=4000.0, cost_basis=5000.0, wash_sale_adj=400.0, basis_reported_to_irs=True),
        ],
        round_whole_dollars=True,
    )
    pdf_d = tmp_path / "packet_sch_d.pdf"
    generate_all_packet_pdf(inp_d, pdf_d)
    doc_d = pdfium.PdfDocument(str(pdf_d))
    try:
        pages_d = [extract_page_text_and_words(doc_d[i])[0] for i in range(len(doc_d))]
    finally:
        doc_d.close()
    txt_d = "\n".join(pages_d)
    sch_d_pages = [p for p in pages_d if "Capital Gains and Losses" in p]
    assert len(sch_d_pages) >= 1 and all("draft" not in p.lower() for p in sch_d_pages)
    assert "9,400" in txt_d and "10,000" in txt_d

    # 2. Form 8962 (final 2026 template) PDF roundtrip
    inp_8962 = TaxReturnInput(
        tax_year=2026,
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Nora", last_name="Gomez", dob="1991-09-09", ssn="888-99-0000"),
        w2s=[W2Entry(wages_box1=70000.0, fed_withheld_box2=8000.0)],
        form_1095as=[Form1095AEntry(monthly_rows=[{"a": 500.0, "b": 480.0, "c": 250.0} for _ in range(12)])],
        round_whole_dollars=True,
    )
    pdf_8962 = tmp_path / "packet_8962.pdf"
    generate_all_packet_pdf(inp_8962, pdf_8962)
    doc_8 = pdfium.PdfDocument(str(pdf_8962))
    try:
        txt_8 = "\n".join(extract_page_text_and_words(doc_8[i])[0] for i in range(len(doc_8)))
    finally:
        doc_8.close()
    assert "3,000" in txt_8 and "70,000" in txt_8 and "draft" not in txt_8.lower()

    # 3. TaxPrep AI 2026 mid-year mileage rate guidance (Notice 2026-10 + Announcement 2026-11)
    for mq, mlang in (
        ("¿Cuál es la tarifa de millaje en 2026?", "es"),
        ("What is the 2026 IRS standard mileage rate?", "en"),
    ):
        ans = ask_tax_assistant(mq, active_input=inp_d, active_calc=calculate_return(inp_d), lang=mlang)
        assert ans["topic_id"] == "irs_mileage_rates_2026", f"Unexpected topic for {mq!r}: {ans.get('topic_id')}"
        combined = ans["summary"] + " " + " ".join(ans.get("bullets") or [])
        assert "0.725" in combined and "0.76" in combined


def test_layer3_export_individual_preview_accordion_and_filter(tmp_path: Path):
    """Verify collapsible individual forms UI, 19 Preview buttons + Waiver Preview, and in-RAM PDF preview API."""
    from app.main import TaxPrepApi
    from app.storage.db import TaxDatabase

    html = (ROOT / "app" / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="btnToggleIndividualForms"' in html
    assert 'aria-expanded="false"' in html
    assert 'id="individualFormsBody" class="export-individual-body hidden"' in html
    assert 'id="btnIndFilterAll"' in html and 'id="btnIndFilterActive"' in html
    assert 'id="btnPreviewWaiverPdf"' in html

    # All 19 individual form cards must have data-form-target, Has-data pill, and Option-A View button
    targets = re.findall(r'class="card export-item"\s+data-form-target="([^"]+)"', html)
    assert len(targets) == 19, f"Expected 19 individual form cards, found {len(targets)}"
    preview_targets = re.findall(r'export-preview-btn[^"]*"\s+data-target="([^"]+)"', html)
    assert "waiver" in preview_targets
    for tgt in targets:
        assert tgt in preview_targets, f"Missing View preview button for form target {tgt}"

    # Verify in-RAM preview_form_pdf_page works for individual IRS forms + waiver without touching Vault
    db = TaxDatabase(db_path=tmp_path / "preview_test.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    ret_id = boot["active"]["return"]["id"]
    assert len(db.list_documents(ret_id)) == 0

    for target in ("1040", "schedule_a", "8962", "w4", "waiver"):
        res = api.preview_form_pdf_page(ret_id, target, page_index=0, zoom=1.2)
        assert res["ok"] is True, f"Preview failed for {target}: {res}"
        assert res["preview_mode"] is True
        assert res["page_count"] >= 1
        assert res["data_url"].startswith("data:image/png;base64,")
    assert len(db.list_documents(ret_id)) == 0, "In-RAM preview must never add files to the Vault"

    # Verify streamlined 6-step sidebar, Checklist Line Summary confirm buttons, wide Planner modal + 4 info pills, and removal of Missing Docs
    nav_tabs = re.findall(r'class="nav-item[^"]*"\s+data-tab="([^"]+)"', html)
    assert nav_tabs == ["personal", "vault", "income", "sch1_1a", "deductions", "export"], f"Unexpected sidebar tabs: {nav_tabs}"
    assert 'id="btnMenuOpenPlanner"' in html
    assert 'id="btnMenuOpenPending"' not in html and 'id="floatingPendingWin"' not in html
    assert 'id="plannerModal"' in html
    assert html.count('class="planner-info-toggle"') == 4
    assert html.count('class="planner-info-box hidden"') == 4
    assert 'id="btnMarkInspectorReviewed"' in html and 'id="btnMarkInspectorReviewedBottom"' in html

    bad = api.preview_form_pdf_page(ret_id, "unknown_form")
    assert bad["ok"] is False


def test_layer3_taxprep_ai_expanded_glossary_and_natural_queries():
    """Verify expanded 75+ term bilingual glossary handles all real app/IRS vocabulary, typos, inverted phrasing & capabilities."""
    from app.assistant.engine import ask_tax_assistant
    from app.assistant.glossary import GLOSSARY_ENTRIES

    assert len(GLOSSARY_ENTRIES) >= 100

    cases = [
        ("que es el IRS", "es", "glossary_irs_agency", "Internal Revenue Service"),
        ("que son los datos personales", "es", "glossary_datos_personales_def", "Form 1040"),
        ("que es formulario", "es", "glossary_formulario_fiscal", "W-2"),
        ("qué son deducciones", "es", "glossary_deducciones_concept", "Deducción Estándar"),
        ("qué es crédito", "es", "glossary_credito_fiscal", "dólar por dólar"),
        ("qué son pagos", "es", "glossary_pagos_retenciones", "Líneas 25–33"),
        ("qué es schedule", "es", "glossary_schedules_overview", "Schedule A"),
        ("qué son ingresos", "es", "glossary_ingresos_concept", "W-2"),
        ("qué es dependiente", "es", "glossary_dependiente_def", "CTC"),
        ("cuáles documentos", "es", "glossary_cuales_documentos", "W-2"),
        ("qué es el asistente IA", "es", "glossary_asistente_ia_def", "offline"),
        ("qué es cifrado", "es", "glossary_cifrado_aes256", "AES-256-GCM"),
        ("qué es bilingüe", "es", "glossary_bilingue_def", "Español e Inglés"),
        ("qué significa exención de responsabilidad", "es", "glossary_exencion_responsabilidad", "bilingüe"),
        ("qué significa asistencia gratuita", "es", "glossary_asistencia_gratuita", "PTIN"),
        ("qué significan las tres letras PDF", "es", "glossary_pdf_siglas", "Portable Document Format"),
        ("qué quieren decir las siglas PDF", "es", "glossary_pdf_siglas", "Portable Document Format"),
        ("qué significa estado civil", "es", "glossary_estado_civil_def", "31 de diciembre"),
        ("qué es un perfil", "es", "glossary_perfil_def", "expediente"),
        ("qué es visor PDF y cómo se usa", "es", "glossary_visor_pdf", "recuadro azul"),
        ("bóveda de documentos, qué es, cómo se usa", "es", "glossary_boveda_documentos", "Adjuntar PDF"),
        # App checkboxes, abbreviations & form-box labels
        ("que significa P.O. BOX", "es", "glossary_po_box", "Post Office Box"),
        ("que significa Discap. perm. (4b)", "es", "glossary_discap_perm_4b", "Schedule EIC"),
        ("que es plan de retiro laboral", "es", "glossary_statutory_and_retirement_box13", "401(k)"),
        ("que significa Fondo Presidencial ($3)", "es", "glossary_fondo_presidencial", "NO aumenta"),
        ("que significa Activos Digitales", "es", "glossary_activos_digitales_chk", "Página 1"),
        ("que significa Estudiante 19–23 (4a)", "es", "glossary_estudiante_4a", "5 meses"),
        ("que significa TTOC", "es", "glossary_ttoc_code", "14b"),
        ("que significa Elección Lump-Sum SSA", "es", "glossary_lump_sum_ssa", "6c"),
        ("que significa Exención Medicaid", "es", "glossary_medicaid_waiver_1d", "2014-7"),
        ("que significa Ceguera (Línea 12d)", "es", "glossary_ceguera_12d", "12d"),
        ("que significa Reclamado como Dependiente (12a)", "es", "glossary_reclamado_dependiente_12a", "12a"),
        # Typo tolerance
        ("que son deduciones", "es", "glossary_deducciones_concept", "AGI"),
        ("que es un dependiete", "es", "glossary_dependiente_def", "Form 1040"),
        # English equivalents
        ("What is the IRS?", "en", "glossary_irs_agency", "Internal Revenue Service"),
        ("What does PDF stand for?", "en", "glossary_pdf_siglas", "Portable Document Format"),
        ("What does P.O. Box mean?", "en", "glossary_po_box", "Post Office Box"),
        ("What does Perm. disabled (4b) mean?", "en", "glossary_discap_perm_4b", "Schedule EIC"),
        ("What is the Document Vault and how do I use it?", "en", "glossary_boveda_documentos", "Attach PDF"),
        ("What is the PDF Viewer and how do I use it?", "en", "glossary_visor_pdf", "blue selection box"),
    ]
    for q, lang, expected_tid, expected_snip in cases:
        res = ask_tax_assistant(q, lang=lang)
        assert res["topic_id"] == expected_tid, f"Query {q!r} got {res.get('topic_id')} instead of {expected_tid}"
        combined = res["title"] + " " + res["summary"] + " " + " ".join(res.get("bullets") or [])
        assert expected_snip.lower() in combined.lower(), f"Expected {expected_snip!r} in answer for {q!r}"

    # Capabilities overview ("¿Qué te puedo preguntar?" / "What can I ask you?")
    cap_es = ask_tax_assistant("¿Qué te puedo preguntar?", lang="es")
    assert cap_es["topic_id"] == "welcome" and len(cap_es["bullets"]) == 4
    cap_en = ask_tax_assistant("What can I ask you?", lang="en")
    assert cap_en["topic_id"] == "welcome" and len(cap_en["bullets"]) == 4
