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


def test_textodocx_pdf_docx_roundtrip_preview_and_spelling(tmp_path: Path, monkeypatch):
    """Permanent TextoDocx regression test: TrueType/UTF-8, justification, bullets, table header repeat,
    inline table styling, centered image caption round-trip, page numbers, in-RAM preview & ES/EN spelling."""
    import base64
    import io
    from PIL import Image
    from app.pdf.textodocx_export import (
        check_textodocx_spelling,
        generate_textodocx_docx,
        generate_textodocx_pdf,
        generate_textodocx_pdf_bytes,
        import_textodocx_docx,
        render_textodocx_pdf_bytes_page,
    )

    # Create a tiny valid PNG data URL for centered image + caption round-trip
    im = Image.new("RGB", (240, 100), (37, 99, 235))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    png_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    # Build a 2+ page document with a long table to force table header repetition across pages
    long_rows = [["Ítem", "Concepto / Entregable", "Monto"]]
    for i in range(1, 24):
        long_rows.append([f"{i:02d}", f"<b>Fase {i}</b> — Descripción detallada del servicio profesional {i}.", f"${i * 100}.00"])

    doc = {
        "id": "tdx_perm_audit",
        "title": "Propuesta_Prueba_Audit",
        "lang": "es",
        "spacing": "normal",
        "fontFamily": "Georgia",
        "fontSize": 11,
        "blocks": [
            {"id": "b1", "type": "h1", "align": "center", "content": "PROPUESTA COMERCIAL — €1,500"},
            {"id": "b2", "type": "paragraph", "align": "justify", "content": "Párrafo justificado de prueba con <b>negrita</b>, <i>cursiva</i>, <u>subrayado</u> y <a href=\"mailto:info@ejemplo.com\">correo directo</a> para validar distribución de espacios."},
            {"id": "b3", "type": "ul", "align": "left", "items": ["Primer punto con viñeta real.", "Segundo punto con <b>énfasis</b>."]},
            {"id": "b4", "type": "image", "align": "center", "textAlign": "center", "widthPct": 50, "alt": "Grafico", "src": png_url, "content": "<i>Figura 1: Pie de foto centrado.</i>"},
            {"id": "b5", "type": "h2", "align": "left", "content": "Desglose de Entregables"},
            {"id": "b6", "type": "table", "align": "left", "rows": long_rows},
        ],
    }

    # 1. Lossless DOCX round-trip (block count, centered image caption, inline bold inside table cells)
    docx_out = tmp_path / "audit.docx"
    generate_textodocx_docx(doc, docx_out)
    reimported = import_textodocx_docx(docx_out)
    assert len(reimported["blocks"]) == len(doc["blocks"])
    assert reimported["blocks"][3]["type"] == "image"
    assert "Figura 1" in reimported["blocks"][3]["content"]
    assert "<b>Fase 1</b>" in reimported["blocks"][5]["rows"][1][1]

    # 2. Multi-page PDF generation: real bullet •, repeated table header on page 2, and "Página X de Y" footer
    pdf_bytes = generate_textodocx_pdf_bytes(doc)
    assert pdf_bytes.startswith(b"%PDF")
    p1 = render_textodocx_pdf_bytes_page(pdf_bytes, "audit.pdf", page_index=0, scale=1.0)
    assert p1["page_count"] >= 2
    assert "\u2022" in p1["page_text"]
    assert "Página 1 de" in p1["page_text"]
    p2 = render_textodocx_pdf_bytes_page(pdf_bytes, "audit.pdf", page_index=1, scale=1.0)
    assert "Página 2 de" in p2["page_text"]
    assert "Concepto / Entregable" in p2["page_text"]  # Repeated table header!

    # 3. Single-page PDF omits page-number footer
    one_page_doc = {**doc, "blocks": [doc["blocks"][0], doc["blocks"][1]]}
    one_p = render_textodocx_pdf_bytes_page(generate_textodocx_pdf_bytes(one_page_doc), "one.pdf", page_index=0, scale=1.0)
    assert one_p["page_count"] == 1
    assert "Página 1 de" not in one_p["page_text"]

    # 4. In-RAM TaxPrepApi live preview works without touching disk
    from app.main import TaxPrepApi
    from app.storage.db import TaxDatabase

    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "tdx_api_data"))
    db = TaxDatabase(db_path=tmp_path / "tdx_api_data" / "taxprep.db")
    api = TaxPrepApi(db=db)
    prev = api.preview_textodocx_pdf_page(doc, page_index=0, scale=1.0)
    assert prev["ok"] is True and prev["is_preview"] is True and prev["page_count"] >= 2
    assert prev["image_src"].startswith("data:image/png;base64,")

    # 5. Spellchecker accepts valid business/Spanish words & flags real typos
    sp = check_textodocx_spelling(
        {"lang": "es", "blocks": [{"id": "s1", "type": "paragraph", "content": "Entregables de Corp. con pingüino multi-almacén post-lanzamiento y experiensia."}]},
        "es",
    )
    flagged = [it["word"] for it in sp["issues"]]
    assert "experiensia" in flagged
    for ok_word in ("Entregables", "Corp", "pingüino", "multi", "post"):
        assert ok_word not in flagged


def test_layer4_playwright_visual_and_interaction_audit(tmp_path: Path, monkeypatch):
    """Layer 4 permanent UI/Visual Audit via project-local Playwright Chromium (.venv/ms-playwright):
    verifies zero JS/console errors, zero horizontal overflow, zero clipped/overlapping buttons,
    zero broken images, sensitive field masking (SSN/IP PIN/Bank Account), Inspector data filtering,
    TaxPrep AI, Planner, TextoDocx, Validator, and Dark + Light mode parity."""
    import inspect
    import json
    import os

    root = Path(__file__).resolve().parent.parent
    browsers_dir = root / ".venv" / "ms-playwright"
    if not browsers_dir.exists():
        pytest.skip("Project-local Playwright Chromium (.venv/ms-playwright) not installed on this machine.")

    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(browsers_dir))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright package not installed in this environment.")

    from app.engine.models import DependentInfo, Form1098MortgageEntry, TaxReturnInput, W2Entry
    from app.main import TaxPrepApi
    from app.storage.db import TaxDatabase

    data_dir = tmp_path / "pw_visual_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(data_dir))

    db = TaxDatabase(db_path=data_dir / "taxprep.db")
    db.set_setting("terms_accepted", "true")
    db.set_setting("terms_accepted_at", "2026-12-24 12:00 UTC")
    db.set_setting("language", "es")
    db.set_setting("theme", "dark")

    inp = TaxReturnInput(profile_name="Visual Audit Demo", tax_year=2026)
    inp.taxpayer.first_name = "Juan"
    inp.taxpayer.middle_initial = "D"
    inp.taxpayer.last_name = "Pueblo"
    inp.taxpayer.ssn = "123-45-4321"
    inp.taxpayer.ip_pin = "654321"
    inp.taxpayer.dob = "1980-02-01"
    inp.taxpayer.occupation = "Electricista"
    inp.street_address = "1234 Rocio del Mar"
    inp.city = "Arena"
    inp.state = "TX"
    inp.zip_code = "77345"
    inp.daytime_phone = "546-732-8726"
    inp.email = "juandelpueblo@gmail.com"
    inp.routing_number = "021000021"
    inp.account_number = "9876543210"
    inp.account_type = "checking"
    inp.dependents = [
        DependentInfo(
            first_name="Pancho",
            last_name="P",
            second_last_name="Flores",
            ssn="987-65-2897",
            relationship="Hijo",
            dob="2015-06-15",
            qualifies_ctc=True,
            qualifies_eic=True,
        )
    ]
    inp.w2s = [
        W2Entry(
            id="w2_1",
            owner="taxpayer",
            employer_name="WAL-MART ASSOCIATES, INC.",
            employer_ein="71-0794409",
            wages_box1=52544.60,
            fed_withheld_box2=2161.29,
            ss_wages_box3=52544.60,
            ss_tax_box4=3257.77,
            medicare_wages_box5=52544.60,
            medicare_tax_box6=761.90,
        )
    ]
    inp.form_1098_mortgages = [
        Form1098MortgageEntry(
            id="m1098_1",
            lender_name="Nationstar Mortgage LLC",
            lender_tin="75-2921540",
            mortgage_interest_box1=7164.68,
            outstanding_principal_box2=137884.32,
            origination_date_box3="2022-01-01",
            mortgage_insurance_premiums_box5=1137.80,
        )
    ]
    rec = db.create_return(inp)
    api = TaxPrepApi(db=db)
    api.generate_1040_to_vault(rec["id"])

    public_methods = [
        name
        for name, _ in inspect.getmembers(api, predicate=inspect.ismethod)
        if not name.startswith("_") and name != "attach_window"
    ]

    dom_audit_js = """
    () => {
      const issues = { clipped_buttons: [], overlapping_buttons: [], broken_imgs: [], overflow_x: false };
      const ws = document.getElementById('workspace');
      if (ws && ws.scrollWidth > ws.clientWidth + 4) {
        issues.overflow_x = { scrollW: ws.scrollWidth, clientW: ws.clientWidth };
      }
      const visBtns = [];
      document.querySelectorAll('button').forEach((b) => {
        const r = b.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return;
        const cs = getComputedStyle(b);
        if (cs.visibility === 'hidden' || cs.display === 'none') return;
        visBtns.push({ el: b, r });
        if (b.scrollWidth > b.clientWidth + 4 && cs.overflowX !== 'visible') {
          issues.clipped_buttons.push((b.innerText || b.id || b.className).trim().slice(0, 40));
        }
      });
      // Detect sibling button overlap (e.g. wrapped buttons colliding horizontally)
      for (let i = 0; i < visBtns.length; i += 1) {
        for (let j = i + 1; j < visBtns.length; j += 1) {
          const a = visBtns[i];
          const b = visBtns[j];
          if (a.el.parentElement !== b.el.parentElement) continue;
          const ox = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
          const oy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
          if (ox > 3 && oy > 3) {
            issues.overlapping_buttons.push(
              `${(a.el.innerText || a.el.id).trim().slice(0, 24)} <-> ${(b.el.innerText || b.el.id).trim().slice(0, 24)}`
            );
          }
        }
      }
      document.querySelectorAll('img').forEach((im) => {
        const r = im.getBoundingClientRect();
        if (r.width > 0 && r.height > 0 && (!im.complete || im.naturalWidth === 0)) {
          issues.broken_imgs.push(im.src.slice(0, 80));
        }
      });
      return issues;
    }
    """

    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1360, "height": 880})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def dispatch_api(method_name: str, args_json: str):
            args = json.loads(args_json) if args_json else []
            return getattr(api, method_name)(*args)

        page.expose_function("__pw_call_api", dispatch_api)
        page.add_init_script(
            f"""
            (function() {{
              try {{ window.localStorage.setItem('taxprep_theme', 'dark'); }} catch (_) {{}}
              const methods = {json.dumps(public_methods)};
              const apiObj = {{}};
              for (const m of methods) {{
                apiObj[m] = (...args) => window.__pw_call_api(m, JSON.stringify(args));
              }}
              window.pywebview = {{ api: apiObj }};
              window.addEventListener('load', () => {{
                setTimeout(() => window.dispatchEvent(new Event('pywebviewready')), 35);
              }});
            }})();
            """
        )

        def assert_clean_view(label: str) -> None:
            page.wait_for_timeout(160)
            aud = page.evaluate(dom_audit_js)
            assert not aud["overflow_x"], f"[{label}] Horizontal overflow: {aud['overflow_x']}"
            assert not aud["clipped_buttons"], f"[{label}] Clipped buttons: {aud['clipped_buttons']}"
            assert not aud["overlapping_buttons"], f"[{label}] Overlapping buttons: {aud['overlapping_buttons']}"
            assert not aud["broken_imgs"], f"[{label}] Broken images: {aud['broken_imgs']}"

        page.goto((root / "app" / "ui" / "index.html").resolve().as_uri(), wait_until="load")
        page.wait_for_function(
            "() => document.getElementById('kpiTotalIncome') && document.getElementById('kpiTotalIncome').textContent.includes('52')",
            timeout=10000,
        )

        # 1. Initial tab, Dark mode & sensitive fields masked as password
        assert page.evaluate("() => document.querySelector('.tab-panel.active')?.id") == "tab-personal"
        assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "dark"
        assert page.get_attribute('input[data-bind="taxpayer.ssn"]', "type") == "password"
        assert page.get_attribute('input[data-bind="taxpayer.ip_pin"]', "type") == "password"
        assert_clean_view("dark_personal")

        # 2. Vault, Income, Sch 1/1-A, Deductions (verify bank account masked & 35c buttons non-overlapping)
        for tab_name in ("vault", "income", "sch1_1a", "deductions"):
            page.click(f'[data-tab="{tab_name}"]')
            assert_clean_view(f"dark_{tab_name}")
        assert page.get_attribute('input[data-bind="account_number"]', "type") == "password"

        # 3. Official IRS PDFs -> Individual Forms accordion + filter + bottom Previous wizard button
        page.click('[data-tab="export"]')
        assert_clean_view("dark_export")
        page.click("#btnToggleIndividualForms")
        page.click("#btnIndFilterActive")
        assert page.evaluate("() => document.querySelectorAll('#individualFormsGrid .export-item:not(.hidden)').length") >= 2
        # Verify bottom ← Previous button sits below individual forms section and navigates back to Deductions
        assert page.evaluate(
            "() => document.querySelector('#tab-export .wizard-prev-btn').getBoundingClientRect().top >= document.getElementById('individualFormsSection').getBoundingClientRect().bottom - 2"
        ) is True
        page.click('#tab-export .wizard-prev-btn')
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.querySelector('.tab-panel.active')?.id") == "tab-deductions"
        page.click('[data-tab="export"]')
        page.wait_for_timeout(120)

        # 4. Line-by-Line 1040 Summary -> Only with data (no phantom Sch SE / Sch 1-A), Copy checkmark & SSN eye toggle
        page.click('.chk-btn[data-jump-tab="inspector"]')
        assert_clean_view("dark_inspector_1040")
        vis_tabs = page.evaluate(
            "() => Array.from(document.querySelectorAll('#inspectorSubtabs .subtab:not(.hidden)')).map(b => b.dataset.subtab)"
        )
        assert vis_tabs == ["personal", "forms", "f1040", "scha"]
        page.click('#ledgerBody .btn-copy-line >> nth=0')
        page.wait_for_timeout(120)
        assert page.is_visible("#btnInspectorResetCopied")

        page.click('#inspectorSubtabs [data-subtab="personal"]')
        assert_clean_view("dark_inspector_personal")
        assert "•••-••-4321" in page.locator("#ledgerBody").inner_text()
        page.click('#ledgerBody .btn-eye-inline >> nth=0')
        page.wait_for_timeout(100)
        assert "123-45-4321" in page.locator("#ledgerBody").inner_text()
        page.click('#ledgerBody .btn-eye-inline >> nth=0')

        page.click('#inspectorSubtabs [data-subtab="forms"]')
        assert_clean_view("dark_inspector_forms")
        assert "WAL-MART ASSOCIATES, INC." in page.locator("#ledgerBody").inner_text()

        # 5. Tools: Planner, TextoDocx, Validator (SSN masked), FAQs, TaxPrep AI
        page.click("#btnOpenTools")
        page.click("#btnMenuOpenPlanner")
        assert_clean_view("dark_planner")
        page.click("#btnClosePlannerModal")

        page.click("#btnOpenTools")
        page.click("#btnMenuOpenTextoDocx")
        assert_clean_view("dark_textodocx")
        page.click("#btnTdxClose")

        page.click("#btnOpenTools")
        page.click("#btnMenuOpenValidator")
        page.click("#valTypeTrigger")
        page.click('#valTypeMenu [data-val="ssn"]')
        assert page.get_attribute("#toolsValInput", "type") == "password"
        page.click("#btnValClose")

        page.click("#btnSidebarOpenAi")
        page.wait_for_timeout(150)
        if page.is_visible("#aiNoticeModal:not(.hidden)"):
            page.click("#btnAiNoticeAccept")
        page.fill("#aiPromptInput", "Explica mi reembolso")
        page.click("#btnAiSend")
        page.wait_for_timeout(500)
        ai_txt = page.locator("#aiChatThread").inner_text()
        assert "Abrir Resumen 1040" in ai_txt and "$238" in ai_txt
        assert_clean_view("dark_ai")
        # Verify AI -> Calculator handoff, float precision, div/0 recovery, and 2026 Mileage Adder H1/H2
        page.fill("#aiPromptInput", "¿Cuánto es 1,250 + 430?")
        page.click("#btnAiSend")
        page.wait_for_timeout(600)
        page.locator('#aiChatThread [data-ai-act-val="calculator"]').first.click()
        page.wait_for_timeout(150)
        assert page.is_visible("#floatingCalcWin:not(.hidden)")
        page.click('#calcKeypad [data-calc="clear"]')
        for sel in ('[data-val="0"]', '[data-calc="dot"]', '[data-val="1"]', '[data-val="+"]', '[data-val="0"]', '[data-calc="dot"]', '[data-val="2"]', '[data-calc="eq"]'):
            page.click(f"#calcKeypad {sel}")
        assert page.locator("#calcDisplay").inner_text().strip() == "0.3"
        assert_clean_view("dark_calc")
        page.click("#btnCalcClose")
        page.click("#btnAiClose")

        page.click("#btnOpenTools")
        page.click("#btnMenuOpenAdder")
        page.wait_for_timeout(120)
        page.check("#adderMileageChk")
        page.click('[data-adder-rate="0.725"]')
        page.fill("#adderAmountInput", "1000")
        page.click("#btnAdderAdd")
        page.click('[data-adder-rate="0.76"]')
        page.fill("#adderAmountInput", "1000")
        page.click("#btnAdderAdd")
        assert "1485.00" in page.locator("#adderTotalVal").inner_text().replace(",", "")
        assert_clean_view("dark_adder")
        page.click("#btnAdderClear")
        page.click("#btnAdderClose")

        # 6. Light Mode parity across key views
        page.click("#btnOpenSettings")
        assert_clean_view("dark_settings")
        page.click("#btnSetThemeLight")
        page.click("#btnDoneSettings")
        assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "light"
        assert_clean_view("light_inspector")
        page.click('[data-tab="export"]')
        assert_clean_view("light_export")
        page.click("#btnOpenTools")
        page.click("#btnMenuOpenTextoDocx")
        assert_clean_view("light_textodocx")

        # 7. Collapsible Sidebar (Manual toggle + Ctrl+B + TextoDocx Bold guard + Narrow < 880px Auto-Collapse & Overlay)
        # Ensure Ctrl+B inside TextoDocx does NOT toggle sidebar
        sb_before_tdx = page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')")
        page.locator("#tdxBlocks [contenteditable='true']").first.click()
        page.keyboard.press("Control+b")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')") == sb_before_tdx
        page.click("#btnTdxClose")
        page.wait_for_timeout(120)

        # Manual toggle at 1360x880 via button + Ctrl+B
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") >= 260
        page.click("#btnToggleSidebar")
        page.wait_for_timeout(240)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')") is True
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") < 2
        assert_clean_view("light_desktop_sidebar_collapsed")
        page.keyboard.press("Control+b")
        page.wait_for_timeout(240)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')") is False
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") >= 260

        # Auto-collapse on narrow side-by-side viewport (680x760 & 640x720)
        page.set_viewport_size({"width": 680, "height": 760})
        page.wait_for_timeout(260)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-narrow')") is True
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')") is True
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") < 2
        assert_clean_view("light_narrow_680_export")

        # Open sidebar overlay drawer manually on narrow viewport and switch tab -> auto-closes overlay
        page.click("#btnToggleSidebar")
        page.wait_for_timeout(220)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-overlay-open')") is True
        assert page.is_visible("#sidebarBackdrop:not(.hidden)")
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") >= 260
        page.click('[data-tab="personal"]')
        page.wait_for_timeout(220)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-overlay-open')") is False
        assert_clean_view("light_narrow_680_personal")

        # Jump to Inspector 1040 in narrow side-by-side mode (Dark & Light, down to 640x720)
        page.click("#btnToggleSidebar")
        page.wait_for_timeout(160)
        page.click('[data-tab="export"]')
        page.wait_for_timeout(160)
        page.click('.chk-btn[data-jump-tab="inspector"]')
        assert_clean_view("light_narrow_680_inspector")

        page.set_viewport_size({"width": 640, "height": 720})
        page.wait_for_timeout(220)
        assert_clean_view("light_narrow_640_inspector")

        # Switch back to Dark mode on 680x760 and verify narrow Dark parity
        page.click("#btnOpenSettings")
        page.click("#btnSetThemeDark")
        page.click("#btnDoneSettings")
        page.set_viewport_size({"width": 680, "height": 760})
        page.wait_for_timeout(220)
        assert_clean_view("dark_narrow_680_inspector")

        # Resize back to desktop 1360x880 -> restores desktop sidebar automatically
        page.set_viewport_size({"width": 1360, "height": 880})
        page.wait_for_timeout(240)
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-narrow')") is False
        assert page.evaluate("() => document.getElementById('appShell').classList.contains('sidebar-collapsed')") is False
        assert page.evaluate("() => document.getElementById('appSidebar').getBoundingClientRect().width") >= 260

        browser.close()

    assert not console_errors, f"Console errors detected: {console_errors}"
    assert not page_errors, f"Uncaught page errors detected: {page_errors}"


def test_layer5_ai_reasoning_colloquial_multiturn_and_optimizer_benchmark():
    """Permanent Layer 5 AI Benchmark: 65+ ES/EN queries covering the 4 trust/missing-W2 questions,
    causal 'why?' reasoning, RAM tax optimizer + disclaimer, filing-status comparator, compound
    multi-factor scenarios, W-4 withholding helper, colloquial NLU + typos, and multi-turn memory.
    """
    from app.assistant.engine import ask_tax_assistant, reset_assistant_index

    reset_assistant_index()

    # Profile A: Single W-2 + Form 1098 mortgage (< Standard Deduction) + 1 child < 17
    inp_a = TaxReturnInput(
        tax_year=2026,
        profile_name="Juan Test (2026)",
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Juan", last_name="Pueblo", dob="1982-04-10", ssn="123-45-6789"),
        routing_number="021000021",
        account_number="9988776655",
        account_type="checking",
        w2s=[W2Entry(employer_name="Acme Corp", wages_box1=62000.0, fed_withheld_box2=4200.0)],
        form_1098_mortgages=[
            Form1098MortgageEntry(
                lender_name="First Bank",
                mortgage_interest_box1=7165.0,
                outstanding_principal_box2=137884.0,
                origination_date_box3="2022-01-01",
                mortgage_insurance_premiums_box5=1138.0,
            )
        ],
        dependents=[
            DependentInfo(
                first_name="Mateo", last_name="Pueblo", relationship="son", dob="2018-05-01",
                ssn="555-66-7777", has_valid_ssn=True, is_us_citizen_national_resident=True,
                lived_with_taxpayer_more_than_half_2026=True, lived_in_us_more_than_half_2026=True,
                months_lived_in_us_2026=12,
            )
        ],
    )
    calc_a = calculate_return(inp_a)

    # Profile B: Owing self-employed 1099-NEC + W-2 profile (low withholding)
    inp_b = TaxReturnInput(
        tax_year=2026,
        profile_name="Elena 1099 (2026)",
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Elena", last_name="Vega", dob="1990-07-22", ssn="321-54-9876"),
        w2s=[W2Entry(employer_name="Studio LLC", wages_box1=45000.0, fed_withheld_box2=2000.0)],
        form_1099_necs=[Form1099NecMiscKEntry(form_type="1099-NEC", payer_name="Uber", nonemployee_comp_or_gross=24000.0)],
    )
    calc_b = calculate_return(inp_b)
    assert calc_b.line_37_amount_owed > 1000.0

    def _blob(resp: dict) -> str:
        return " ".join([str(resp.get("title", "")), str(resp.get("summary", "")), " ".join(resp.get("bullets") or []), str(resp.get("source", ""))])

    def _assert_zero_pii(resp: dict) -> None:
        b = _blob(resp)
        for secret in ("123-45-6789", "321-54-9876", "555-66-7777", "021000021", "9988776655"):
            assert secret not in b, f"PII leak {secret!r} detected in AI reply!"

    # 1) The 4 user-requested questions (ES + EN = 8 queries)
    four_q_cases = [
        ("¿Es seguro usar esta aplicación?", "es", "app_security_safety", ("aes-256", "dpapi")),
        ("Is this app safe to use?", "en", "app_security_safety", ("aes-256", "dpapi")),
        ("¿Esta aplicación usa internet?", "es", "app_internet_offline", ("100 % offline", "connect-src")),
        ("Does this app use the internet?", "en", "app_internet_offline", ("100% offline", "connect-src")),
        ("¿Qué modelo de IA eres?", "es", "ai_model_identity", ("offline", "fts5")),
        ("What AI model are you?", "en", "ai_model_identity", ("offline", "fts5")),
        ("¿Cómo puedo obtener mi W-2 que no me ha llegado?", "es", "missing_w2_form_4852", ("4852", "800-829-1040")),
        ("How do I get my missing W-2 that hasn't arrived?", "en", "missing_w2_form_4852", ("4852", "800-829-1040")),
    ]
    for q, lang, exp_tid, must_have in four_q_cases:
        r = ask_tax_assistant(q, lang=lang, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(r)
        assert r["topic_id"] == exp_tid, f"{q!r} expected {exp_tid}, got {r['topic_id']}"
        bl = _blob(r).lower()
        for tok in must_have:
            assert tok in bl, f"{q!r} missing {tok!r} in response"

    # 2) Causal "Why?" diagnostics (8 queries)
    r_mort_es = ask_tax_assistant("¿Por qué no me aplicó mi hipoteca en Schedule A?", lang="es", active_input=inp_a, active_calc=calc_a)
    _assert_zero_pii(r_mort_es)
    assert r_mort_es["live_diagnostic"] is True and "$16,100.00" in _blob(r_mort_es) and "$8,303.00" in _blob(r_mort_es)

    r_mort_en = ask_tax_assistant("Why didn't my mortgage apply on Schedule A?", lang="en", active_input=inp_a, active_calc=calc_a)
    assert r_mort_en["live_diagnostic"] is True and "$16,100.00" in _blob(r_mort_en)

    r_owe_es = ask_tax_assistant("¿Por qué debo pagar tanto en este perfil?", lang="es", active_input=inp_b, active_calc=calc_b)
    _assert_zero_pii(r_owe_es)
    assert r_owe_es["live_diagnostic"] is True and "schedule se" in _blob(r_owe_es).lower()

    r_owe_en = ask_tax_assistant("Why do I owe so much on my return?", lang="en", active_input=inp_b, active_calc=calc_b)
    assert r_owe_en["live_diagnostic"] is True and "self-employment" in _blob(r_owe_en).lower()

    r_ref_es = ask_tax_assistant("¿Por qué me salió poco reembolso?", lang="es", active_input=inp_a, active_calc=calc_a)
    assert r_ref_es["live_diagnostic"] is True and "retuvo" in _blob(r_ref_es).lower()

    r_ctc_empty = ask_tax_assistant("¿Por qué no recibí el Crédito por Hijos?", lang="es", active_input=inp_b, active_calc=calc_b)
    assert r_ctc_empty["live_diagnostic"] is True and "no hay ningún dependiente" in _blob(r_ctc_empty).lower()

    r_eic_a = ask_tax_assistant("¿Por qué no califiqué para EIC?", lang="es", active_input=inp_a, active_calc=calc_a)
    assert r_eic_a["live_diagnostic"] is True and r_eic_a["topic_id"] == "eic"

    r_eic_en = ask_tax_assistant("Why didn't I qualify for EIC?", lang="en", active_input=inp_a, active_calc=calc_a)
    assert r_eic_en["live_diagnostic"] is True and r_eic_en["topic_id"] == "eic"

    # 3) Live RAM Tax Optimizer + mandatory disclaimer (4 queries)
    for q_opt, lang_opt, disc_words in (
        ("¿Cómo puedo bajar mis impuestos legalmente?", "es", ("ram", "requisitos oficiales del irs")),
        ("¿Cómo puedo subir mi reembolso en este perfil?", "es", ("ram", "requisitos oficiales del irs")),
        ("How can I legally lower my taxes?", "en", ("ram", "official irs eligibility rules")),
        ("How can I increase my refund in this profile?", "en", ("ram", "official irs eligibility rules")),
    ):
        r_opt = ask_tax_assistant(q_opt, lang=lang_opt, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(r_opt)
        assert r_opt["topic_id"] == "live_tax_optimizer" and r_opt["live_diagnostic"] is True
        bl = _blob(r_opt).lower()
        assert "ira" in bl and "hsa" in bl and ("hoh" in bl or "cabeza de familia" in bl or "head of household" in bl)
        for dw in disc_words:
            assert dw in bl, f"Optimizer missing disclaimer phrase {dw!r}"

    # 4) Direct Filing Status Comparison (4 queries)
    for q_cmp, lang_cmp in (
        ("¿Me conviene más declarar Soltero o Cabeza de Familia?", "es"),
        ("¿Nos conviene más MFJ o MFS?", "es"),
        ("Should I file Single or Head of Household?", "en"),
        ("Compare MFJ vs MFS", "en"),
    ):
        r_cmp = ask_tax_assistant(q_cmp, lang=lang_cmp, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(r_cmp)
        assert r_cmp["topic_id"] == "sim_status_compare" and r_cmp["is_simulation"] is True

    # 5) Compound Multi-Factor Simulations + Bonus (5 queries)
    compound_cases = [
        ("¿Qué pasa si gano $5,000 más y aporto $3,000 a una IRA?", "es", "sim_compound"),
        ("What if I earn $8,000 more and donate $1,000 to charity?", "en", "sim_compound"),
        ("¿Qué pasa si recibo $10,000 en 1099-NEC y aporto $4,000 a una HSA?", "es", "sim_compound"),
        ("¿Qué pasa si gano $5,000 más y agrego 1 hijo?", "es", "sim_compound"),
        ("¿Cuánto me quitan de un bono de $3,000?", "es", "sim_wages"),
    ]
    for q_c, lang_c, exp_c in compound_cases:
        r_c = ask_tax_assistant(q_c, lang=lang_c, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(r_c)
        assert r_c["topic_id"] == exp_c and r_c["is_simulation"] is True, f"{q_c!r} got {r_c['topic_id']}"

    # 6) W-4 Extra Withholding Per-Paycheck Advisor (4 queries)
    for q_w4, lang_w4, test_inp, test_calc, exp_sub in (
        ("¿Cuánto más debo retener por cheque para no deber el próximo año?", "es", inp_b, calc_b, "paso 4(c)"),
        ("¿Cuánto debo retener semanal en el W-4 para no deber?", "es", inp_b, calc_b, "semanal"),
        ("How much extra should I withhold per paycheck so I don't owe next year?", "en", inp_b, calc_b, "step 4(c)"),
        ("¿Cuánto más debo retener por cheque para no deber?", "es", inp_a, calc_a, "no necesitas"),
    ):
        r_w4 = ask_tax_assistant(q_w4, lang=lang_w4, active_input=test_inp, active_calc=test_calc)
        _assert_zero_pii(r_w4)
        assert r_w4["topic_id"] == "sim_w4_withholding" and exp_sub in _blob(r_w4).lower()

    # 7) Colloquial everyday ES/EN phrasing & typo tolerance (22 queries)
    colloquial_cases = [
        ("me casé este año, cómo afecta mis impuestos?", "es", {"marriage_divorce_custody", "filing_statuses"}),
        ("tuve un bebé en noviembre, puedo reclamarlo?", "es", {"dependents_rules", "ctc_actc_8812"}),
        ("trabajé en Uber y DoorDash este año", "es", {"self_employment_sch_c_se"}),
        ("trabaje en uver este ano", "es", {"self_employment_sch_c_se"}),
        ("cobré por Zelle y CashApp trabajos", "es", {"zelle_venmo_cashapp_1099k_crypto"}),
        ("gané dinero en el casino y la lotería", "es", {"gambling_unemployment"}),
        ("vendí acciones con ganancia este año", "es", {"capital_gains_1099b"}),
        ("vendí cripto y bitcoin en 2026", "es", {"zelle_venmo_cashapp_1099k_crypto", "capital_gains_1099b"}),
        ("qué pasa si no lleno taxes a tiempo?", "es", {"penalties_abate_audits_deceased", "who_must_file", "form_4868_9465_deadlines"}),
        ("me descontaron muy poco de taxes en mi trabajo", "es", {"form_w4_1040es"}),
        ("cuanto es la deducion estndar 2026?", "es", {"std_deduction"}),
        ("puedo deducir mi ipoteca en el 1040?", "es", {"sch_a_mortgage"}),
        ("cuanto es el tope de propinaz en 2026?", "es", {"sch1a_tips"}),
        ("como funciona el divorsio con custodia?", "es", {"marriage_divorce_custody"}),
        ("quien califica como dependinte?", "es", {"dependents_rules"}),
        ("tarifa de millage 2026", "es", {"irs_mileage_rates_2026"}),
        ("proroga 4868 fecha limite", "es", {"form_4868_9465_deadlines"}),
        ("I got married this year, how should I file?", "en", {"marriage_divorce_custody", "filing_statuses"}),
        ("I had a baby in December, can I claim the child?", "en", {"dependents_rules", "ctc_actc_8812"}),
        ("I drove for Uber and DoorDash", "en", {"self_employment_sch_c_se"}),
        ("I won money at the casino and lottery", "en", {"gambling_unemployment"}),
        ("I sold stocks and crypto this year", "en", {"capital_gains_1099b", "zelle_venmo_cashapp_1099k_crypto"}),
        ("¿Puedo poner los gastos de uniforme y el combustible?", "es", {"w2_vs_1099_work_expenses"}),
        ("¿Puedo deducir gasolina, herramientas o ropa de trabajo?", "es", {"w2_vs_1099_work_expenses"}),
        ("Can I deduct uniforms, gas, or work tools?", "en", {"w2_vs_1099_work_expenses"}),
        ("¿Qué otras deducciones puedo aplicar?", "es", {"available_deductions_checklist"}),
        ("¿A qué cosas podría aplicar para deducir?", "es", {"available_deductions_checklist"}),
        ("What other deductions can I claim in 2026?", "en", {"available_deductions_checklist"}),
    ]
    for q_col, lang_col, allowed_tids in colloquial_cases:
        r_col = ask_tax_assistant(q_col, lang=lang_col, active_input=inp_a, active_calc=calc_a)
        assert r_col["topic_id"] in allowed_tids, f"Colloquial/typo query {q_col!r} expected {allowed_tids}, got {r_col['topic_id']}"

    # 8) Multi-Turn Conversational Memory Chains (8 turns)
    # Chain A: Simulation amount follow-up ("$5,000" -> "$10,000")
    t1 = ask_tax_assistant("¿Qué pasa si gano $5,000 más?", lang="es", active_input=inp_a, active_calc=calc_a)
    assert t1["topic_id"] == "sim_wages"
    hist_a = [
        {"role": "user", "text": "¿Qué pasa si gano $5,000 más?"},
        {"role": "assistant", "topic_id": t1["topic_id"], "sim_context": t1.get("sim_context")},
    ]
    t2 = ask_tax_assistant("¿Y si fueran $10,000?", lang="es", active_input=inp_a, active_calc=calc_a, history=hist_a)
    assert t2["topic_id"] == "sim_wages" and "$10,000.00" in t2["title"]

    # Chain B: Standalone salary status follow-up ("$65,000 Soltero" -> "Cabeza de Familia")
    empty_inp = TaxReturnInput(tax_year=2026)
    empty_calc = calculate_return(empty_inp)
    s1 = ask_tax_assistant("¿Cuánto impuesto pago si gano $65,000 siendo Soltero?", lang="es", active_input=empty_inp, active_calc=empty_calc)
    assert s1["topic_id"] == "sim_wages"
    hist_b = [
        {"role": "user", "text": "¿Cuánto impuesto pago si gano $65,000 siendo Soltero?"},
        {"role": "assistant", "topic_id": s1["topic_id"], "sim_context": s1.get("sim_context")},
    ]
    s2 = ask_tax_assistant("¿Y si fuera Cabeza de Familia?", lang="es", active_input=empty_inp, active_calc=empty_calc, history=hist_b)
    assert s2["topic_id"] == "sim_wages" and "Cabeza de Familia" in s2["title"] and "$65,000.00" in s2["title"]

    # Chain C: Topic facet follow-ups (CTC -> limit -> where to enter -> applies to my profile)
    f1 = ask_tax_assistant("Explica el Crédito por Hijos Schedule 8812", lang="es", active_input=inp_a, active_calc=calc_a)
    assert f1["topic_id"] == "ctc_actc_8812"
    hist_c = [
        {"role": "user", "text": "Explica el Crédito por Hijos Schedule 8812"},
        {"role": "assistant", "topic_id": f1["topic_id"]},
    ]
    f2 = ask_tax_assistant("¿Cuál es el límite de ingreso?", lang="es", active_input=inp_a, active_calc=calc_a, history=hist_c)
    assert f2["topic_id"] == "ctc_actc_8812" and "Límites" in f2["title"]
    f3 = ask_tax_assistant("¿Dónde lo pongo en la app?", lang="es", active_input=inp_a, active_calc=calc_a, history=hist_c)
    assert f3["topic_id"] == "ctc_actc_8812" and "botón directo" in f3["summary"].lower()
    f4 = ask_tax_assistant("¿Aplica a mi perfil?", lang="es", active_input=inp_a, active_calc=calc_a, history=hist_c)
    assert f4["live_diagnostic"] is True and f4["topic_id"] == "ctc_actc_8812"

    # 9) Live Interactive Guided Coach ("Es la primera vez que uso TaxPrep..." + step-by-step progress)
    g1 = ask_tax_assistant(
        "Es la primera vez que estoy usando TaxPrep, ¿me puedes asistir a llenar la aplicación 1040? ¿Qué debo hacer primero?",
        lang="es",
        active_input=empty_inp,
        active_calc=empty_calc,
    )
    assert g1["topic_id"] == "guided_coach" and g1["action"]["tab"] == "personal" and "Paso 1" in g1["title"]

    g2 = ask_tax_assistant(
        "Ya llené mis datos personales, ¿qué debo hacer después?",
        lang="es",
        active_input=inp_a,
        active_calc=calc_a,
    )
    _assert_zero_pii(g2)
    assert g2["topic_id"] == "guided_coach" and g2["action"]["tab"] == "income" and "Paso 3" in g2["title"]

    g3 = ask_tax_assistant(
        "Ya ingresé mi W-2, ¿qué sigue?",
        lang="es",
        active_input=inp_a,
        active_calc=calc_a,
    )
    _assert_zero_pii(g3)
    assert g3["topic_id"] == "guided_coach" and g3["action"]["tab"] == "sch1_1a" and "$62,000.00" in g3["summary"]

    g4 = ask_tax_assistant(
        "Ya revisé deducciones y créditos, ¿qué hago ahora?",
        lang="es",
        active_input=inp_a,
        active_calc=calc_a,
    )
    _assert_zero_pii(g4)
    assert g4["topic_id"] == "guided_coach" and g4["action"]["tab"] == "export" and "Paso 6" in g4["title"]

    g_en = ask_tax_assistant(
        "This is my first time using TaxPrep, can you guide me step by step? What should I do first?",
        lang="en",
        active_input=empty_inp,
        active_calc=empty_calc,
    )
    assert g_en["topic_id"] == "guided_coach" and g_en["action"]["tab"] == "personal" and "Step 1" in g_en["title"]
    assert "filing status" in _blob(g_en).lower() and "w-2" in _blob(g_en).lower()

    # Interactive Q&A intake reply: user answers coach's proactive questions with status + docs + child
    assert "estado civil" in _blob(g1).lower() and "w-2" in _blob(g1).lower()
    hist_coach = [
        {"role": "user", "text": "Es la primera vez que estoy usando TaxPrep, guíame"},
        {"role": "assistant", "topic_id": g1["topic_id"]},
    ]
    g_intake = ask_tax_assistant(
        "Sí, tengo mi W-2 y mi 1098 de la hipoteca, voy a declarar Soltero y tengo 1 hijo",
        lang="es",
        active_input=empty_inp,
        active_calc=empty_calc,
        history=hist_coach,
    )
    assert g_intake["topic_id"] == "guided_coach" and "Plan Personalizado" in g_intake["title"]
    assert "cabeza de familia" in _blob(g_intake).lower() and "1098" in _blob(g_intake)

    g_no_w2 = ask_tax_assistant(
        "Todavía no tengo mi W-2, soy Soltero",
        lang="es",
        active_input=empty_inp,
        active_calc=empty_calc,
        history=hist_coach,
    )
    assert g_no_w2["topic_id"] == "guided_coach" and "4852" in _blob(g_no_w2)

    # Proactive greeting offers step-by-step guidance
    g_hi = ask_tax_assistant("Hola, ¿cómo estás?", lang="es", active_input=empty_inp, active_calc=empty_calc)
    assert g_hi["topic_id"] == "welcome" and "paso a paso" in g_hi["summary"].lower()

    # Direct "Can you help me?" / "me puedes ayudar a llenar la 1040" answers with explicit "¡Sí..." + Guided Coach
    for q_help, lang_help, exp_yes in (
        ("¿Me puedes ayudar?", "es", "sí, con mucho gusto"),
        ("me puedes ayudar a llenar la 1040", "es", "sí, con mucho gusto"),
        ("Can you help me fill out my 1040?", "en", "yes, gladly"),
    ):
        r_help = ask_tax_assistant(q_help, lang=lang_help, active_input=empty_inp, active_calc=empty_calc)
        assert r_help["topic_id"] == "guided_coach" and exp_yes in r_help["summary"].lower()

    # 10) Off-topic & Out-of-scope guards (4 queries)
    for q_off, lang_off, exp_off in (
        ("cuéntame un chiste", "es", "off_topic"),
        ("dame una receta de pizza", "es", "off_topic"),
        ("How do I file my California state tax return?", "en", "out_of_scope"),
        ("xyzzy qwerty blorp", "es", "no_match"),
    ):
        r_off = ask_tax_assistant(q_off, lang=lang_off, active_input=inp_a, active_calc=calc_a)
        assert r_off["topic_id"] == exp_off, f"{q_off!r} expected {exp_off}, got {r_off['topic_id']}"

    # 11) Permanent Audit Gate: 8 fixed edge queries + EVERY clickable chip (420+) + zero broken actions + zero PII + zero RAM mutation
    from app.assistant.engine import _get_index, get_assistant_suggestions
    from app.assistant.glossary import GLOSSARY_ENTRIES

    audit_8_cases = [
        ("How is Social Security taxed?", "en", {"social_security_taxable"}),
        ("¿Cómo exporto el paquete completo PDF del Form 1040?", "es", {"app_export_filing"}),
        ("What is Taxable Income?", "en", {"glossary_taxable_income_rates"}),
        ("EIC", "en", {"eic"}),
        ("¿Cuál es la diferencia entre deducción y crédito?", "es", {"deduction_vs_credit"}),
        ("¿Cuánto tarda en llegar mi reembolso del IRS?", "es", {"irs_refund_timing_tracking"}),
        ("¿Cómo rastreo mi reembolso (Where's My Refund)?", "es", {"irs_refund_timing_tracking"}),
        ("gano 5000 mas", "es", {"sim_wages"}),
    ]
    for q8, l8, allowed8 in audit_8_cases:
        r8 = ask_tax_assistant(q8, lang=l8, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(r8)
        assert r8["topic_id"] in allowed8, f"Audit query {q8!r} expected {allowed8}, got {r8['topic_id']}"

    html_txt = (UI_DIR / "index.html").read_text(encoding="utf-8")
    valid_tabs = set(re.findall(r'id="tab-([a-zA-Z0-9_-]+)"', html_txt))
    valid_modals = {"settings", "guide"}
    valid_tools = {"textodocx", "planner", "calculator"}

    inp_before_json = json.dumps(inp_a.to_dict(), sort_keys=True)
    idx26 = _get_index(2026)
    seen_chips: set[tuple[str, str]] = set()
    chip_queue: list[tuple[str, str, str]] = []
    for tb in ("", "vault", "personal", "income", "sch1_1a", "deductions", "export"):
        for lg in ("es", "en"):
            for ch in get_assistant_suggestions(2026, lg, tb):
                chip_queue.append((f"starter:{tb or 'default'}", lg, ch))
    for tid, entry in idx26.entries.items():
        for ch in entry.get("followups_es") or []:
            chip_queue.append((f"kb:{tid}", "es", ch))
        for ch in entry.get("followups_en") or []:
            chip_queue.append((f"kb:{tid}", "en", ch))
    for g in GLOSSARY_ENTRIES:
        for ch in g.get("followups_es") or []:
            chip_queue.append((f"glossary:{g['id']}", "es", ch))
        for ch in g.get("followups_en") or []:
            chip_queue.append((f"glossary:{g['id']}", "en", ch))

    for origin, lg, ch in chip_queue:
        if (lg, ch) in seen_chips:
            continue
        seen_chips.add((lg, ch))
        rc = ask_tax_assistant(ch, lang=lg, tax_year=2026, active_input=inp_a, active_calc=calc_a)
        _assert_zero_pii(rc)
        assert rc["topic_id"] not in ("no_match", "clarify", "off_topic"), f"Dead chip [{origin} {lg}] {ch!r} -> {rc['topic_id']}"
        act = rc.get("action")
        if act:
            if act.get("tab"):
                assert act["tab"] in valid_tabs, f"Broken tab action on chip {ch!r}: {act['tab']!r}"
            if act.get("modal"):
                assert act["modal"] in valid_modals, f"Unhandled modal action on chip {ch!r}: {act['modal']!r}"
            if act.get("tool"):
                assert act["tool"] in valid_tools, f"Unhandled tool action on chip {ch!r}: {act['tool']!r}"

    assert len(seen_chips) >= 400, f"Expected 400+ unique clickable chips audited, got {len(seen_chips)}"
    assert json.dumps(inp_a.to_dict(), sort_keys=True) == inp_before_json, "active_input mutated by AI engine!"

    # 12) Safe Basic Math Evaluator + Direct Calculator Button (and zero collision with IRS form codes)
    for mq, mlang, exp_str in (
        ("¿Cuánto es 1,250 + 430?", "es", "1,680"),
        ("52545 - 16100", "es", "36,445"),
        ("multiplica 1500 por 0.76", "es", "1,140"),
        ("divide 2400 entre 12", "es", "200"),
        ("What is 350 times 12?", "en", "4,200"),
        ("¿Me puedes ayudar a hacer una suma?", "es", "sí, con mucho gusto"),
    ):
        rm = ask_tax_assistant(mq, lang=mlang, active_input=inp_a, active_calc=calc_a)
        assert rm["topic_id"] == "basic_math_calculator", f"{mq!r} got {rm['topic_id']}"
        assert exp_str in rm["summary"].lower() or exp_str in rm["summary"]
        assert rm.get("action") and rm["action"].get("tool") == "calculator"

    # Anti-collision: IRS form codes with hyphens must NEVER be treated as subtraction
    assert ask_tax_assistant("1040-X", lang="es", active_input=inp_a, active_calc=calc_a)["topic_id"] != "basic_math_calculator"
    assert ask_tax_assistant("W-2", lang="es", active_input=inp_a, active_calc=calc_a)["topic_id"] != "basic_math_calculator"
