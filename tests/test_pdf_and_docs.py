"""Unit tests for PDF filling, offline document vault & parser, and SQLite DB."""
from __future__ import annotations

from pathlib import Path
import sys
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.documents.parser import classify_pdf_type_fast, parse_tax_document
from app.main import TaxPrepApi
from app.documents.vault import delete_vault_file, store_file_in_vault
from app.engine.models import (
    DependentInfo,
    FilingStatus,
    Form1095AEntry,
    Form1098MortgageEntry,
    Form1099BEntry,
    Form1099DivEntry,
    Form1099IntEntry,
    PersonInfo,
    TaxReturnInput,
    W2Entry,
)
from app.pdf.filler import generate_all_packet_pdf, generate_form_pdf
from app.pdf.waiver import generate_waiver_pdf
from app.storage.db import TaxDatabase


def test_pdf_packet_and_single_form_generation(tmp_path: Path):
    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Elena", last_name="Gomez", ssn="123456789", dob="1992-08-15"),
        street_address="100 Main St",
        city="Dallas",
        state="TX",
        zip_code="75201",
        w2s=[
            W2Entry(
                employer_name="Bluebonnet Diner",
                employer_ein="75-1234567",
                wages_box1=52_000.0,
                fed_withheld_box2=6_500.0,
                qualified_tips_tp=4_000.0,
            )
        ],
    )
    pkt = generate_all_packet_pdf(inp, tmp_path / "packet.pdf")
    assert pkt.exists() and pkt.stat().st_size > 10_000
    d = pymupdf.open(pkt)
    # Should include Form 1040 (2 pages) + Schedule 1-A (3 pages) = 5 pages
    assert len(d) == 5
    p0_txt = d[0].get_text("text")
    assert "Elena" in p0_txt
    assert "52,000" in p0_txt
    d.close()

    w4_pdf = generate_form_pdf(inp, "w4", tmp_path / "w4.pdf")
    assert w4_pdf.exists()
    d_w4 = pymupdf.open(w4_pdf)
    assert "Elena" in d_w4[0].get_text("text")
    d_w4.close()


def test_pdf_signatures_and_dates(tmp_path: Path):
    import base64
    from PIL import Image, ImageDraw
    import io

    # Draw synthetic PNG signature
    im = Image.new("RGBA", (260, 70), (255, 255, 255, 0))
    draw = ImageDraw.Draw(im)
    draw.line([(15, 48), (60, 18), (95, 52), (160, 22), (225, 45)], fill=(10, 28, 64, 255), width=4)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Alex", last_name="Rivera", ssn="123456789", occupation="Engineer"),
        spouse=PersonInfo(first_name="Jamie", last_name="Rivera", ssn="987654321", occupation="Nurse"),
        w2s=[W2Entry(wages_box1=80_000.0)],
        tp_signature_image=data_url,
        tp_signature_date="2026-12-07",
        sp_signature_text="Jamie L. Rivera",
        sp_signature_date="2026-12-07",
    )
    out = generate_form_pdf(inp, "1040", tmp_path / "signed_1040.pdf")
    d = pymupdf.open(out)
    p1_txt = d[1].get_text("text")
    assert "12/07/2026" in p1_txt
    assert "Jamie L. Rivera" in p1_txt
    assert len(d[1].get_images()) >= 1
    d.close()

    w4_out = generate_form_pdf(inp, "w4", tmp_path / "signed_w4.pdf")
    dw4 = pymupdf.open(w4_out)
    assert "12/07/2026" in dw4[0].get_text("text")
    assert len(dw4[0].get_images()) >= 1
    dw4.close()


def test_digital_pdf_parser_w2_and_1098vli(tmp_path: Path):
    # Create synthetic digital W-2 PDF
    w2_pdf = tmp_path / "sample_w2.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        pymupdf.Point(40, 60),
        "Form W-2 Wage and Tax Statement 2026\n"
        "Employer's name, address\n"
        "Lonestar Grill LLC\n"
        "Employer EIN: 74-9876543\n"
        "1 Wages, tips, other comp: $64,500.00\n"
        "2 Federal income tax withheld: $7,850.50\n"
        "3 Social security wages: $64,500.00\n"
        "4 Social security tax withheld: $3,999.00\n"
        "12a TP $9,250.00\n"
        "12b TT $3,100.00\n"
        "Retirement plan: X\n",
    )
    doc.save(w2_pdf)
    doc.close()

    parsed = parse_tax_document(w2_pdf)
    assert parsed.detected_type == "W-2"
    assert parsed.parse_status == "parsed"
    ef = parsed.extracted_fields
    assert ef["employer_ein"] == "74-9876543"
    assert ef["wages_box1"] == 64_500.0
    assert ef["fed_withheld_box2"] == 7_850.5
    assert ef["qualified_tips_tp"] == 9_250.0
    assert ef["qualified_overtime_tt"] == 3_100.0
    assert ef["retirement_plan_box13"] is True

    # Create synthetic digital 1098-VLI PDF
    vli_pdf = tmp_path / "vli.pdf"
    doc2 = pymupdf.open()
    p2 = doc2.new_page()
    p2.insert_text(
        pymupdf.Point(40, 60),
        "Form 1098-VLI Vehicle Loan Interest Statement\n"
        "1 Vehicle loan interest received: $4,125.00\n"
        "VIN: 1FTFW1E50NFA12345\n",
    )
    doc2.save(vli_pdf)
    doc2.close()

    parsed_vli = parse_tax_document(vli_pdf)
    assert parsed_vli.detected_type == "1098-VLI"
    assert parsed_vli.extracted_fields["vin"] == "1FTFW1E50NFA12345"
    assert parsed_vli.extracted_fields["interest_paid_1098vli"] == 4_125.0

    # Blank/layered W-2 captions must NOT capture next box numbers (2,3,4,5,6) or "d Control number"
    w2_blank = tmp_path / "w2_blank_layout.pdf"
    doc_b = pymupdf.open()
    doc_b.new_page().insert_text(
        pymupdf.Point(40, 60),
        "Form W-2 Wage and Tax Statement 2026\n"
        "b Employer identification number (EIN)\n71-0794409\n"
        "c Employer's name, address, and ZIP code\n"
        "d Control number\n"
        "1 Wages, tips, other compensation 2 Federal income tax withheld\n"
        "3 Social security wages 4 Social security tax withheld\n"
        "5 Medicare wages and tips 6 Medicare tax withheld\n",
    )
    doc_b.save(w2_blank)
    doc_b.close()
    parsed_b = parse_tax_document(w2_blank)
    assert "employer_name" not in parsed_b.extracted_fields
    assert "wages_box1" not in parsed_b.extracted_fields
    assert "fed_withheld_box2" not in parsed_b.extracted_fields
    assert "ss_wages_box3" not in parsed_b.extracted_fields
    assert "ss_tax_box4" not in parsed_b.extracted_fields
    assert "medicare_wages_box5" not in parsed_b.extracted_fields

    # Realistic 2-column W-2 layout where static labels are written before values at (x, y) coordinates
    w2_2col = tmp_path / "w2_2col_real_layout.pdf"
    doc_2c = pymupdf.open()
    p2c = doc_2c.new_page()
    # Static form labels drawn first (with "Last name" and "d Control number" like real IRS Form W-2)
    p2c.insert_text(pymupdf.Point(40, 60), "Form W-2 Wage and Tax Statement OMB No. 1545-0029", fontsize=8)
    p2c.insert_text(pymupdf.Point(40, 82), "b Employer identification number (EIN)", fontsize=7)
    p2c.insert_text(pymupdf.Point(40, 112), "c Employer's name, address, and ZIP code", fontsize=7)
    p2c.insert_text(pymupdf.Point(40, 152), "d Control number", fontsize=7)
    p2c.insert_text(pymupdf.Point(40, 178), "e Employee's first name and initial", fontsize=7)
    p2c.insert_text(pymupdf.Point(165, 178), "Last name", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 82), "1 Wages, tips, other compensation", fontsize=7)
    p2c.insert_text(pymupdf.Point(460, 82), "2 Federal income tax withheld", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 112), "3 Social security wages", fontsize=7)
    p2c.insert_text(pymupdf.Point(460, 112), "4 Social security tax withheld", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 142), "5 Medicare wages and tips", fontsize=7)
    p2c.insert_text(pymupdf.Point(460, 142), "6 Medicare tax withheld", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 172), "7 Social security tips", fontsize=7)
    p2c.insert_text(pymupdf.Point(460, 172), "8 Allocated tips", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 222), "14 Other", fontsize=7)
    p2c.insert_text(pymupdf.Point(300, 280), "18 Local wages, tips, etc.", fontsize=7)
    # Filled values stamped later in PDF stream inside each 2D cell
    p2c.insert_text(pymupdf.Point(42, 95), "71-0794409")
    p2c.insert_text(pymupdf.Point(42, 126), "Island Logistics LLC")
    p2c.insert_text(pymupdf.Point(304, 96), "52544.60")
    p2c.insert_text(pymupdf.Point(464, 96), "2161.29")
    p2c.insert_text(pymupdf.Point(304, 126), "52544.60")
    p2c.insert_text(pymupdf.Point(464, 126), "3257.77")
    p2c.insert_text(pymupdf.Point(304, 156), "52544.60")
    p2c.insert_text(pymupdf.Point(464, 156), "761.90")
    p2c.insert_text(pymupdf.Point(304, 238), "OBBB OT   716.49")
    doc_2c.save(w2_2col)
    doc_2c.close()

    p_2c = parse_tax_document(w2_2col)
    assert p_2c.detected_type == "W-2"
    ef_2c = p_2c.extracted_fields
    assert ef_2c["employer_ein"] == "71-0794409"
    assert ef_2c["employer_name"] == "Island Logistics LLC"
    assert ef_2c["wages_box1"] == 52544.60
    assert ef_2c["fed_withheld_box2"] == 2161.29
    assert ef_2c["ss_wages_box3"] == 52544.60
    assert ef_2c["ss_tax_box4"] == 3257.77
    assert ef_2c["medicare_wages_box5"] == 52544.60
    assert ef_2c["medicare_tax_box6"] == 761.90
    assert ef_2c["qualified_overtime_tt"] == 716.49

    # AcroForm fillable W-2 PDF (widgets holding values)
    w2_acro = tmp_path / "w2_acroform.pdf"
    doc_ac = pymupdf.open()
    pac = doc_ac.new_page()
    pac.insert_text(pymupdf.Point(40, 60), "Form W-2 Wage and Tax Statement 2026", fontsize=8)
    pac.insert_text(pymupdf.Point(40, 82), "b Employer identification number (EIN)", fontsize=7)
    pac.insert_text(pymupdf.Point(40, 112), "c Employer's name, address, and ZIP code", fontsize=7)
    pac.insert_text(pymupdf.Point(40, 152), "d Control number", fontsize=7)
    pac.insert_text(pymupdf.Point(300, 82), "1 Wages, tips, other compensation", fontsize=7)
    pac.insert_text(pymupdf.Point(460, 82), "2 Federal income tax withheld", fontsize=7)
    pac.insert_text(pymupdf.Point(300, 112), "3 Social security wages", fontsize=7)
    pac.insert_text(pymupdf.Point(460, 112), "4 Social security tax withheld", fontsize=7)
    for fname, rect, fval in [
        ("ein", pymupdf.Rect(40, 86, 200, 102), "71-0794409"),
        ("emp", pymupdf.Rect(40, 116, 240, 134), "Caribbean Tech Inc"),
        ("b1", pymupdf.Rect(300, 86, 440, 102), "41250.25"),
        ("b2", pymupdf.Rect(460, 86, 580, 102), "1850.10"),
        ("b3", pymupdf.Rect(300, 116, 440, 132), "41250.25"),
        ("b4", pymupdf.Rect(460, 116, 580, 132), "2557.52"),
    ]:
        wd = pymupdf.Widget()
        wd.field_name = fname
        wd.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        wd.rect = rect
        wd.field_value = fval
        pac.add_widget(wd)
    doc_ac.save(w2_acro)
    doc_ac.close()

    p_ac = parse_tax_document(w2_acro)
    assert p_ac.detected_type == "W-2"
    ef_ac = p_ac.extracted_fields
    assert ef_ac["employer_ein"] == "71-0794409"
    assert ef_ac["employer_name"] == "Caribbean Tech Inc"
    assert ef_ac["wages_box1"] == 41250.25
    assert ef_ac["fed_withheld_box2"] == 1850.10
    assert ef_ac["ss_wages_box3"] == 41250.25
    assert ef_ac["ss_tax_box4"] == 2557.52

    # Tightly spaced 2-column W-2 (minimal gap between col 1 & col 2) + Instructions page with 0.9% / 1.45%
    w2_tight = tmp_path / "w2_tight_and_instr.pdf"
    doc_ti = pymupdf.open()
    p_instr = doc_ti.new_page()
    p_instr.insert_text(
        pymupdf.Point(40, 60),
        "Notice to Employee — Wages, tips, other compensation summary\n"
        "Box 1. Enter on Form 1040. See Box 3 for Social Security.\n"
        "Box 5. Wages over $200,000 subject to 0.9% Additional Medicare Tax.\n"
        "Box 6. Includes 1.45% Medicare tax withheld.\n",
        fontsize=8,
    )
    p_copyb = doc_ti.new_page()
    p_copyb.insert_text(pymupdf.Point(40, 60), "Import Code: DC84CC4U OMB No. 1545-0029 Form W-2", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(40, 82), "b Employer identification number (EIN)", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(40, 112), "c Employer's name, address, and ZIP code", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(40, 162), "d Control number", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(40, 186), "e Employee's first name and initial   Last name   Suff.", fontsize=7)
    # Deliberately tight horizontal gap (< 5pt) between col 1 and col 2 headers
    p_copyb.insert_text(pymupdf.Point(300, 82), "1 Wages, tips, other compensation 2 Federal income tax withheld", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(300, 112), "3 Social security wages           4 Social security tax withheld", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(300, 142), "5 Medicare wages and tips         6 Medicare tax withheld", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(300, 172), "7 Social security tips            8 Allocated tips", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(300, 222), "14 Other", fontsize=7)
    p_copyb.insert_text(pymupdf.Point(42, 95), "71-0794409", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(42, 126), "WAL-MART ASSOCIATES, INC.", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(302, 96), "52544.60", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(420, 96), "2161.29", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(302, 126), "52544.60", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(420, 126), "3257.77", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(302, 156), "52544.60", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(420, 156), "761.90", fontsize=8)
    p_copyb.insert_text(pymupdf.Point(302, 238), "OBBB OT   716.49", fontsize=8)
    doc_ti.save(w2_tight)
    doc_ti.close()

    p_ti = parse_tax_document(w2_tight)
    assert p_ti.detected_type == "W-2"
    ef_ti = p_ti.extracted_fields
    assert ef_ti["employer_ein"] == "71-0794409"
    assert ef_ti["employer_name"] == "WAL-MART ASSOCIATES, INC."
    assert ef_ti["wages_box1"] == 52544.60
    assert ef_ti["fed_withheld_box2"] == 2161.29
    assert ef_ti["ss_wages_box3"] == 52544.60
    assert ef_ti["ss_tax_box4"] == 3257.77
    assert ef_ti["medicare_wages_box5"] == 52544.60
    assert ef_ti["medicare_tax_box6"] == 761.90
    assert ef_ti["qualified_overtime_tt"] == 716.49

    # Row-drift offset on left column (y - 3.9pt) + merged "Wages,tips," must still match 2-col grid,
    # and linear fallback must NEVER extract "0" from "0.9%" or "1.4" from "1.45%"
    w2_drift = tmp_path / "w2_drift.pdf"
    doc_dr = pymupdf.open()
    p_dr = doc_dr.new_page()
    p_dr.insert_text(pymupdf.Point(40, 78.1), "b Employer identification number (EIN)", fontsize=7)
    p_dr.insert_text(pymupdf.Point(40, 112), "c Employer's name, address, and ZIP code", fontsize=7)
    p_dr.insert_text(pymupdf.Point(40, 152), "d Control number", fontsize=7)
    p_dr.insert_text(pymupdf.Point(300, 82), "1 Wages,tips, other compensation   2 Federal income tax withheld", fontsize=7)
    p_dr.insert_text(pymupdf.Point(300, 112), "3 Social security wages             4 Social security tax withheld", fontsize=7)
    p_dr.insert_text(pymupdf.Point(300, 142), "5 Medicare wages and tips           6 Medicare tax withheld", fontsize=7)
    p_dr.insert_text(pymupdf.Point(42, 95), "71-0794409", fontsize=8)
    p_dr.insert_text(pymupdf.Point(42, 126), "Drift Test Corp", fontsize=8)
    p_dr.insert_text(pymupdf.Point(302, 96), "52544.60", fontsize=8)
    p_dr.insert_text(pymupdf.Point(430, 96), "2161.29", fontsize=8)
    doc_dr.save(w2_drift)
    doc_dr.close()
    p_dr_res = parse_tax_document(w2_drift)
    assert p_dr_res.extracted_fields["employer_name"] == "Drift Test Corp"
    assert p_dr_res.extracted_fields["wages_box1"] == 52544.60
    assert p_dr_res.extracted_fields["fed_withheld_box2"] == 2161.29

    # Linear text with 0.9% / 1.45% / Box 3 must NOT backtrack into 0, 1.4, or 3
    w2_pct = tmp_path / "w2_pct_only.pdf"
    doc_pct = pymupdf.open()
    doc_pct.new_page().insert_text(
        pymupdf.Point(40, 60),
        "Form W-2 Notice\n"
        "Box 1 see Box 3 summary\n"
        "Box 5 0.9% Additional Medicare Tax\n"
        "Box 6 1.45% Medicare tax withheld\n",
        fontsize=8,
    )
    doc_pct.save(w2_pct)
    doc_pct.close()
    p_pct = parse_tax_document(w2_pct)
    assert "wages_box1" not in p_pct.extracted_fields
    assert "medicare_wages_box5" not in p_pct.extracted_fields
    assert "medicare_tax_box6" not in p_pct.extracted_fields


def test_sqlite_db_and_vault_roundtrip(tmp_path: Path):
    db = TaxDatabase(tmp_path / "test.db")
    ret = db.ensure_default_return()
    assert ret["profile_name"] == "2026 Federal Return"

    inp = TaxReturnInput.from_dict(ret["input"])
    inp.taxpayer.first_name = "Carlos"
    inp.w2s.append(W2Entry(employer_name="Test Corp", wages_box1=75_000.0))
    saved = db.save_return(ret["id"], inp.to_dict())
    assert saved["input"]["taxpayer"]["first_name"] == "Carlos"

    sample_file = tmp_path / "receipt.pdf"
    sample_file.write_bytes(b"%PDF-1.4 dummy")
    stored = store_file_in_vault(sample_file, ret["id"], vault_dir=tmp_path / "vault")
    assert Path(stored.stored_path).exists()

    doc_rec = db.add_document_record(
        doc_id=stored.file_id,
        return_id=ret["id"],
        doc_type="W-2",
        original_filename=stored.original_filename,
        stored_path=stored.stored_path,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        parse_status="needs_manual_review",
        extracted_fields={},
    )
    assert len(db.list_documents(ret["id"])) == 1
    assert doc_rec["id"] == stored.file_id

    db.delete_document(stored.file_id)
    delete_vault_file(stored.stored_path)
    assert not Path(stored.stored_path).exists()


def test_bilingual_waiver_pdf_generation(tmp_path: Path):
    # Case 1: MFJ with optional assistant name
    inp_mfj = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="José", middle_initial="Á.", last_name="Pérez"),
        spouse=PersonInfo(first_name="María", last_name="López"),
    )
    waiver_mfj = generate_waiver_pdf(inp_mfj, tmp_path / "waiver_mfj.pdf", assistant_name="Allan Rivera")
    assert waiver_mfj.exists() and waiver_mfj.stat().st_size > 5_000
    d_mfj = pymupdf.open(waiver_mfj)
    assert len(d_mfj) == 2
    p1_text = d_mfj[0].get_text("text")
    p2_text = d_mfj[1].get_text("text")
    d_mfj.close()

    assert "RELEASE OF LIABILITY" in p1_text
    assert "José Á. Pérez" in p1_text
    assert "María López" in p1_text
    assert "Allan Rivera" in p1_text
    assert "licensed CPA" in p1_text
    assert "PTIN" in p1_text

    assert "EXENCIÓN DE RESPONSABILIDAD" in p2_text
    assert "José Á. Pérez" in p2_text
    assert "Allan Rivera" in p2_text
    assert "CPA" in p2_text

    # Case 2: Single without assistant name or taxpayer name (printable blank lines)
    inp_blank = TaxReturnInput(filing_status=FilingStatus.SINGLE)
    waiver_blank = generate_waiver_pdf(inp_blank, tmp_path / "waiver_blank.pdf", assistant_name="")
    d_blank = pymupdf.open(waiver_blank)
    assert len(d_blank) == 2
    assert "Spouse Signature" not in d_blank[0].get_text("text")
    d_blank.close()


def test_digital_pdf_parser_and_pdf_for_form_1098_and_schedule_a(tmp_path: Path):
    f1098_pdf = tmp_path / "sample_1098.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        pymupdf.Point(40, 60),
        "Form 1098 Mortgage Interest Statement 2026\n"
        "RECIPIENT'S/LENDER'S name, street address\n"
        "Oakwood Mortgage Corp\n"
        "88-7654321\n"
        "1 Mortgage interest received from payer(s)/borrower(s): $21,850.00\n"
        "2 Outstanding mortgage principal: $395,000.00\n"
        "3 Mortgage origination date: 05/14/2023\n"
        "4 Refund of overpaid interest: $0.00\n"
        "5 Mortgage insurance premiums: $1,100.00\n"
        "6 Points paid on purchase of principal residence: $1,250.00\n"
        "Box 10 Other Real estate taxes paid: $5,900.00\n",
    )
    doc.save(f1098_pdf)
    doc.close()

    parsed = parse_tax_document(f1098_pdf)
    assert parsed.detected_type == "1098"
    assert parsed.parse_status == "parsed"
    assert parsed.extracted_fields["lender_name"] == "Oakwood Mortgage Corp"
    assert parsed.extracted_fields["lender_tin"] == "88-7654321"
    assert parsed.extracted_fields["mortgage_interest_box1"] == 21_850.0
    assert parsed.extracted_fields["outstanding_principal_box2"] == 395_000.0
    assert parsed.extracted_fields["origination_date_box3"] == "2023-05-14"
    assert parsed.extracted_fields["mortgage_insurance_premiums_box5"] == 1_100.0
    assert parsed.extracted_fields["points_paid_box6"] == 1_250.0
    assert parsed.extracted_fields["property_taxes_box10"] == 5_900.0

    # Multi-line IRS caption must skip "province, country, ZIP..." to extract real lender name
    f1098_multi = tmp_path / "sample_1098_multiline.pdf"
    d_m = pymupdf.open()
    d_m.new_page().insert_text(
        pymupdf.Point(40, 60),
        "Form 1098 Mortgage Interest Statement 2026\n"
        "RECIPIENT'S/LENDER'S name, street address, city or town, state or\n"
        "province, country, ZIP or foreign postal code, and telephone no.\n"
        "Banco Popular Mortgage\n"
        "75-2921540\n"
        "1 Mortgage interest received from payer(s)/borrower(s): $7,164.00\n",
    )
    d_m.save(f1098_multi)
    d_m.close()
    parsed_m = parse_tax_document(f1098_multi)
    assert parsed_m.extracted_fields["lender_name"] == "Banco Popular Mortgage"

    # Form 1098 header "RECIPIENT'S/LENDER'S TIN" and blank box numbers 3/5 must be skipped
    f1098_blank = tmp_path / "sample_1098_blank.pdf"
    d_b1098 = pymupdf.open()
    d_b1098.new_page().insert_text(
        pymupdf.Point(40, 60),
        "Form 1098 Mortgage Interest Statement 2026\n"
        "RECIPIENT'S/LENDER'S name\n"
        "RECIPIENT'S/LENDER'S TIN\n"
        "75-2921540\n"
        "1 Mortgage interest received from payer(s)/borrower(s) 2 Outstanding mortgage principal\n"
        "3 Mortgage origination date 4 Refund of overpaid interest\n"
        "5 Mortgage insurance premiums 6 Points paid\n",
    )
    d_b1098.save(f1098_blank)
    d_b1098.close()
    parsed_b1098 = parse_tax_document(f1098_blank)
    assert "lender_name" not in parsed_b1098.extracted_fields
    assert "mortgage_interest_box1" not in parsed_b1098.extracted_fields
    assert "outstanding_principal_box2" not in parsed_b1098.extracted_fields
    assert "refund_of_overpaid_interest_box4" not in parsed_b1098.extracted_fields

    # Schedule A PDF generation + packet automatic inclusion when itemizing
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Lucia", last_name="Mendez", ssn="123456789"),
        spouse=PersonInfo(first_name="Mario", last_name="Mendez", ssn="987654321"),
        w2s=[W2Entry(wages_box1=95_000.0)],
        form_1098_mortgages=[
            Form1098MortgageEntry(
                lender_name="Oakwood Mortgage Corp",
                mortgage_interest_box1=21_850.0,
                outstanding_principal_box2=395_000.0,
                origination_date_box3="2023-05-14",
                mortgage_insurance_premiums_box5=1_100.0,
                points_paid_box6=1_250.0,
                property_taxes_box10=5_900.0,
            )
        ],
        sch_a_state_local_income_or_sales_tax=4_200.0,
    )
    sa_pdf = generate_form_pdf(inp, "schedule_a", tmp_path / "sch_a.pdf")
    d_sa = pymupdf.open(sa_pdf)
    assert len(d_sa) == 2
    p0_sa = d_sa[0].get_text("text")
    p1_sa = d_sa[1].get_text("text")
    d_sa.close()
    assert "23,100" in p0_sa  # 21,850 + 1,250 on line 8a
    assert "5,900" in p0_sa   # property tax on line 5b
    assert "34,300" in p1_sa  # Total itemized (10,100 SALT + 23,100 int + 1,100 MIP)

    pkt_pdf = generate_all_packet_pdf(inp, tmp_path / "pkt_with_sa.pdf")
    d_pkt = pymupdf.open(pkt_pdf)
    # Form 1040 (2 pp) + Schedule A (2 pp) = 4 pages
    assert len(d_pkt) == 4
    d_pkt.close()


def test_digital_pdf_parser_1095_abc_and_form_8962_pdf(tmp_path: Path):
    # Test Form 1095-A digital PDF parser
    f1095a_pdf = tmp_path / "sample_1095a.pdf"
    d_a = pymupdf.open()
    p_a = d_a.new_page()
    p_a.insert_text(
        pymupdf.Point(40, 60),
        "Form 1095-A Health Insurance Marketplace Statement 2026\n"
        "1 Marketplace identifier: FFM-TX\n"
        "2 Marketplace-assigned policy number: POL-884422\n"
        "21 January $800.00 $850.00 $600.00\n"
        "22 February $800.00 $850.00 $600.00\n"
        "23 March $800.00 $850.00 $600.00\n"
        "33 Annual Totals $2,400.00 $2,550.00 $1,800.00\n",
    )
    d_a.save(f1095a_pdf)
    d_a.close()

    pa = parse_tax_document(f1095a_pdf)
    assert pa.detected_type == "1095-A"
    assert pa.parse_status == "parsed"
    assert pa.extracted_fields["policy_number"] == "POL-884422"
    assert pa.extracted_fields["covered_months"] == 3
    assert pa.extracted_fields["annual_aptc_c"] == 1_800.0
    assert pa.extracted_fields["monthly_rows"][0]["a"] == 800.0

    # Test Form 1095-B & 1095-C classification
    for fname, body, expected_type in [
        (
            "s_1095b.pdf",
            "Form 1095-B Health Coverage 2026\nIssuer name\nBlueCross Shield\n33-1122334\n",
            "1095-B",
        ),
        (
            "s_1095c.pdf",
            "Form 1095-C Employer-Provided Health Insurance Offer and Coverage 2026\nName of employer\nWalmart Inc\n71-0415188\n",
            "1095-C",
        ),
    ]:
        p_bc = tmp_path / fname
        d_bc = pymupdf.open()
        d_bc.new_page().insert_text(pymupdf.Point(40, 60), body)
        d_bc.save(p_bc)
        d_bc.close()
        res_bc = parse_tax_document(p_bc)
        assert res_bc.detected_type == expected_type
        assert res_bc.extracted_fields["informational_only"] is True

    # Test Form 8962 PDF generation + packet automatic inclusion
    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        state="TX",
        taxpayer=PersonInfo(first_name="Lucia", last_name="Mendez", ssn="123456789"),
        w2s=[W2Entry(wages_box1=32_000.0)],
        form_1095as=[
            Form1095AEntry(
                policy_number="POL-884422",
                monthly_rows=[{"a": 700.0, "b": 750.0, "c": 400.0} for _ in range(12)],
            )
        ],
    )
    f8_pdf = generate_form_pdf(inp, "8962", tmp_path / "f8962.pdf")
    d8 = pymupdf.open(f8_pdf)
    assert len(d8) == 2
    p0_txt = d8[0].get_text("text")
    d8.close()
    assert "Lucia" in p0_txt
    assert "15,650" in p0_txt
    assert "9,000" in p0_txt  # 750 * 12 SLCSP annual total on Line 11b

    pkt = generate_all_packet_pdf(inp, tmp_path / "pkt_with_8962.pdf")
    d_pkt = pymupdf.open(pkt)
    # 1040 (2) + Sch 3 (1, since net PTC > 0) + Form 8962 (2) = 5 pages
    assert len(d_pkt) == 5
    d_pkt.close()


def test_puerto_rico_two_last_names_in_pdfs_and_waiver(tmp_path: Path):
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(
            first_name="Juan",
            middle_initial="C",
            last_name="Rivera",
            second_last_name="Morales",
            ssn="123456789",
        ),
        spouse=PersonInfo(
            first_name="Carmen",
            last_name="Ortiz",
            second_last_name="Delgado",
            ssn="987654321",
        ),
        dependents=[
            DependentInfo(
                first_name="Sofia",
                last_name="Rivera",
                second_last_name="Ortiz",
                ssn="111223333",
                relationship="Daughter",
                dob="2018-04-10",
            )
        ],
        w2s=[W2Entry(wages_box1=60_000.0)],
    )
    # Round-trip serialization preserves second_last_name
    reloaded = TaxReturnInput.from_dict(inp.to_dict())
    assert reloaded.taxpayer.full_last_name == "Rivera Morales"
    assert reloaded.spouse.full_last_name == "Ortiz Delgado"
    assert reloaded.dependents[0].full_last_name == "Rivera Ortiz"

    # Form 1040 PDF combines both surnames into Last Name & Dependents
    f1040_pdf = generate_form_pdf(inp, "1040", tmp_path / "pr_1040.pdf")
    d1040 = pymupdf.open(f1040_pdf)
    p0 = d1040[0].get_text("text")
    d1040.close()
    assert "Rivera Morales" in p0
    assert "Ortiz Delgado" in p0
    assert "Rivera Ortiz" in p0

    # Form W-4 combines both surnames
    w4_pdf = generate_form_pdf(inp, "w4", tmp_path / "pr_w4.pdf")
    dw4 = pymupdf.open(w4_pdf)
    assert "Rivera Morales" in dw4[0].get_text("text")
    dw4.close()

    # Bilingual Waiver combines both surnames
    waiver_pdf = generate_waiver_pdf(inp, tmp_path / "pr_waiver.pdf", assistant_name="Allan")
    dw = pymupdf.open(waiver_pdf)
    w_p1 = dw[0].get_text("text")
    dw.close()
    assert "Juan C Rivera Morales" in w_p1
    assert "Carmen Ortiz Delgado" in w_p1


def test_form_4868_and_9465_calculations_and_pdf_generation(tmp_path: Path):
    from app.engine import calculate_4868, calculate_9465

    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(
            first_name="Juan",
            middle_initial="C",
            last_name="Bastidas",
            second_last_name="Ortiz",
            ssn="123456789",
        ),
        spouse=PersonInfo(
            first_name="Maria",
            last_name="Rivera",
            second_last_name="Soto",
            ssn="987654321",
        ),
        street_address="742 Calle Principal",
        apt_no="Apt 4B",
        city="San Juan",
        state="PR",
        zip_code="00901",
        daytime_phone="787-555-0199",
        w2s=[W2Entry(wages_box1=95_000.0, fed_withheld_box2=4_000.0)],
        tp_signature_text="Juan C Bastidas Ortiz",
        tp_signature_date="2027-04-01",
        sp_signature_text="Maria Rivera Soto",
        sp_signature_date="2027-04-01",
        f4868_amount_paying=1_500.0,
        f9465_initial_payment_line8=1_000.0,
        f9465_monthly_payment_line10=250.0,
        f9465_payment_day_line11=20,
        f9465_routing_12a="021000021",
        f9465_account_12b="1234567890",
        f9465_low_income_12c=True,
    )

    c4868 = calculate_4868(inp)
    assert c4868.line_4_total_tax > 0
    assert c4868.line_5_total_payments == 4_000.0
    assert c4868.line_6_balance_due == round(c4868.line_4_total_tax - 4_000.0, 2)
    assert c4868.line_7_amount_paying == 1_500.0
    assert c4868.extended_due_date == "October 15, 2027"

    c9465 = calculate_9465(inp)
    assert c9465.line_5_return_amount_owed == c4868.line_6_balance_due
    assert c9465.line_9_net_amount_owed == round(c9465.line_5_return_amount_owed - 1_000.0, 2)
    assert c9465.eligible_simple_online_opa is True
    assert c9465.eligible_180_day_short_term is True
    assert c9465.direct_debit_configured is True

    p4868 = generate_form_pdf(inp, "4868", tmp_path / "out_4868.pdf")
    d4 = pymupdf.open(p4868)
    txt4 = d4[0].get_text("text")
    d4.close()
    assert "Bastidas Ortiz" in txt4
    assert "Rivera Soto" in txt4
    assert "1,500" in txt4
    assert "00901" in txt4

    p9465 = generate_form_pdf(inp, "9465", tmp_path / "out_9465.pdf")
    d9 = pymupdf.open(p9465)
    txt9 = d9[0].get_text("text")
    d9.close()
    assert "Bastidas Ortiz" in txt9
    assert "Rivera Soto" in txt9
    assert "250" in txt9
    assert "04/01/2027" in txt9


def test_schedule_c_se_d_pdfs_and_1099b_parser(tmp_path: Path):
    # Digital 1099-B PDF parse
    p_b = tmp_path / "broker_1099b.pdf"
    db_doc = pymupdf.open()
    db_doc.new_page().insert_text(
        pymupdf.Point(40, 60),
        "Form 1099-B Proceeds From Broker and Barter Exchange Transactions 2026\n"
        "Payer: Vanguard Brokerage\n"
        "1a Description of property: 50 sh VOO ETF\n"
        "Long-term gain or loss\n"
        "1d Proceeds: $12,450.00\n"
        "1e Cost or other basis: $9,100.00\n"
        "1g Wash sale loss disallowed: $0.00\n"
        "4 Federal income tax withheld: $125.00\n",
    )
    db_doc.save(p_b)
    db_doc.close()

    parsed_b = parse_tax_document(p_b)
    assert parsed_b.detected_type == "1099-B"
    assert parsed_b.parse_status == "parsed"
    assert parsed_b.extracted_fields["proceeds"] == 12_450.0
    assert parsed_b.extracted_fields["cost_basis"] == 9_100.0
    assert parsed_b.extracted_fields["fed_withheld_box4"] == 125.0
    assert parsed_b.extracted_fields["term"] == "long"

    # Generate filled Schedule C, Schedule SE, Schedule D & packet PDF
    inp = TaxReturnInput(
        filing_status=FilingStatus.SINGLE,
        taxpayer=PersonInfo(first_name="Elena", last_name="Torres", ssn="123456789"),
        street_address="123 Calle Luna",
        city="San Juan",
        state="PR",
        zip_code="00901",
        sch_c_business_name="Torres Consulting",
        sch_c_profession="IT Consulting",
        sch_c_business_code="541510",
        sch_c_gross_receipts=50_000.0,
        sch_c_office=2_000.0,
        form_1099_bs=[
            Form1099BEntry(
                payer_name="Vanguard",
                description="50 sh VOO",
                term="long",
                proceeds=12_450.0,
                cost_basis=9_100.0,
                fed_withheld_box4=125.0,
            )
        ],
    )
    pc = generate_form_pdf(inp, "schedule_c", tmp_path / "sch_c.pdf")
    pse = generate_form_pdf(inp, "schedule_se", tmp_path / "sch_se.pdf")
    pd_f = generate_form_pdf(inp, "schedule_d", tmp_path / "sch_d.pdf")
    for p_out, expected_str in [
        (pc, "Torres Consulting"),
        (pse, "48,000"),
        (pd_f, "12,450"),
    ]:
        doc = pymupdf.open(p_out)
        txt = doc[0].get_text("text")
        doc.close()
        assert expected_str in txt

    pkt = generate_all_packet_pdf(inp, tmp_path / "full_c_se_d_pkt.pdf")
    d_pkt = pymupdf.open(pkt)
    # 1040(2) + Sch 1(2) + Sch 2(2) + Sch C(2) + Sch D(2) + 8949(1) + Sch SE(2) = 13 pages
    assert len(d_pkt) >= 12
    d_pkt.close()


def test_schedule_8812_b_eic_3a_and_form_8949_pdfs(tmp_path):
    inp = TaxReturnInput(
        filing_status=FilingStatus.MFJ,
        taxpayer=PersonInfo(first_name="Mateo", last_name="Cruz", ssn="111223333", dob="1987-03-10", has_valid_ssn=True, is_prwora_eligible=True),
        spouse=PersonInfo(first_name="Lucia", last_name="Cruz", ssn="444556666", dob="1989-07-15", has_valid_ssn=True, is_prwora_eligible=True),
        dependents=[
            DependentInfo(
                first_name="Lucas",
                last_name="Cruz",
                ssn="777889999",
                dob="2015-09-01",
                relationship="Son",
                has_valid_ssn=True,
                qualifies_eic=True,
                months_lived_in_us_2026=12,
            ),
            DependentInfo(
                first_name="Camila",
                last_name="Cruz",
                ssn="666554444",
                dob="2005-04-11",
                relationship="Daughter",
                has_valid_ssn=True,
                full_time_student=True,
                qualifies_eic=True,
                months_lived_in_us_2026=10,
            ),
        ],
        w2s=[
            W2Entry(owner="taxpayer", wages_box1=32_000.0, fed_withheld_box2=1_000.0, ss_tax_box4=1_984.0, medicare_tax_box6=464.0),
        ],
        form_1099_ints=[
            Form1099IntEntry(payer_name="Ally Bank", interest_box1=1_650.0),
        ],
        form_1099_divs=[
            Form1099DivEntry(payer_name="Fidelity", ordinary_dividends_box1a=420.0, qualified_dividends_box1b=300.0),
        ],
        form_1099_bs=[
            Form1099BEntry(
                payer_name="Fidelity",
                description="10 sh AAPL",
                term="short",
                date_acquired="02/10/2026",
                date_sold="09/15/2026",
                proceeds=2_500.0,
                cost_basis=2_000.0,
                basis_reported_to_irs=True,
            ),
            Form1099BEntry(
                payer_name="Coinbase",
                description="0.2 BTC",
                term="long",
                date_acquired="01/05/2022",
                date_sold="11/01/2026",
                proceeds=14_000.0,
                cost_basis=9_000.0,
                basis_reported_to_irs=False,
            ),
        ],
        sch_b_has_foreign_account=False,
        sch_b_foreign_trust=False,
    )

    p_8812 = generate_form_pdf(inp, "schedule_8812", tmp_path / "sch_8812.pdf")
    p_b = generate_form_pdf(inp, "schedule_b", tmp_path / "sch_b.pdf")
    p_eic = generate_form_pdf(inp, "schedule_eic", tmp_path / "sch_eic.pdf")
    p_3a = generate_form_pdf(inp, "schedule_3a", tmp_path / "sch_3a.pdf")
    p_8949 = generate_form_pdf(inp, "8949", tmp_path / "f8949.pdf")

    for path, needle in [
        (p_8812, "2,200"),
        (p_b, "Ally Bank"),
        (p_eic, "Lucas Cruz"),
        (p_3a, "Mateo Cruz"),
    ]:
        doc = pymupdf.open(path)
        txt = doc[0].get_text("text")
        doc.close()
        assert needle in txt, f"{needle} missing in {path.name}"

    doc_b = pymupdf.open(p_b)
    b_txt = doc_b[0].get_text("text")
    doc_b.close()
    assert "Fidelity" in b_txt
    assert "1,650" in b_txt

    doc_8949 = pymupdf.open(p_8949)
    # 1 short-term Box A page + 1 long-term Box E page = 2 pages
    assert len(doc_8949) == 2
    assert "10 sh AAPL" in doc_8949[0].get_text("text")
    assert "0.2 BTC" in doc_8949[1].get_text("text")
    doc_8949.close()

    pkt = generate_all_packet_pdf(inp, tmp_path / "full_all5_pkt.pdf")
    d_pkt = pymupdf.open(pkt)
    full_txt = "\n".join(pg.get_text("text") for pg in d_pkt)
    d_pkt.close()
    assert "SCHEDULE 8812" in full_txt
    assert "SCHEDULE B" in full_txt
    assert "SCHEDULE EIC" in full_txt
    assert "SCHEDULE 3-A" in full_txt
    assert "Form 8949" in full_txt


def _make_text_pdf(path: Path, body: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((50, 70), body, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def test_parser_and_apply_new_input_doc_types(tmp_path: Path, monkeypatch):
    """Verify Auto-Detect, disambiguation, parsing, and apply for 1099-G/1098-E/1099-DA/1098-T/W-2G/1099-SA."""
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_newdocs"))
    db = TaxDatabase(tmp_path / "appdata_newdocs" / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    p_1099g = _make_text_pdf(
        tmp_path / "gov_benefit.pdf",
        "Form 1099-G Certain Government Payments\n"
        "PAYER'S name Georgia Department of Labor\n"
        "1 Unemployment compensation $4,200.00\n"
        "2 State or local income tax refunds $310.00\n"
        "4 Federal income tax withheld $420.00\n",
    )
    p_1098e = _make_text_pdf(
        tmp_path / "student_loan.pdf",
        "Form 1098-E Student Loan Interest Statement\n"
        "RECIPIENT'S/LENDER'S name Nelnet Servicing\n"
        "1 Student loan interest received by lender $1,450.50\n",
    )
    p_1099da = _make_text_pdf(
        tmp_path / "crypto_assets.pdf",
        "Form 1099-DA Digital Asset Proceeds From Broker Transactions\n"
        "PAYER'S name Coinbase Inc.\n"
        "1a Code for digital asset 1b Description of digital asset ETH\n"
        "1d Date acquired 01/15/2026\n"
        "1e Date sold or disposed 10/20/2026\n"
        "1f Proceeds $8,500.00\n"
        "1g Cost or other basis $5,000.00\n"
        "4 Federal income tax withheld $0.00\n",
    )
    p_1098t = _make_text_pdf(
        tmp_path / "college_tuition.pdf",
        "Form 1098-T Tuition Statement\n"
        "FILER'S name State University\n"
        "1 Payments received for qualified tuition $9,800.00\n"
        "5 Scholarships or grants $2,000.00\n",
    )
    p_w2g = _make_text_pdf(
        tmp_path / "lottery_win.pdf",
        "Form W-2G Certain Gambling Winnings\n"
        "PAYER'S name Peach State Lottery\n"
        "1 Reportable winnings $2,500.00\n"
        "4 Federal income tax withheld $600.00\n",
    )
    p_1099sa = _make_text_pdf(
        tmp_path / "hsa_dist.pdf",
        "Form 1099-SA Distributions From an HSA, Archer MSA, or Medicare Advantage MSA\n"
        "TRUSTEE'S/PAYER'S name Fidelity HSA\n"
        "1 Gross distribution $1,100.00\n"
        "2 Earnings on excess contributions $0.00\n"
        "3 Distribution code 1\n",
    )

    assert classify_pdf_type_fast(p_1099g) == "1099-G"
    assert classify_pdf_type_fast(p_1098e) == "1098-E"
    assert classify_pdf_type_fast(p_1099da) == "1099-DA"
    assert classify_pdf_type_fast(p_1098t) == "1098-T"
    assert classify_pdf_type_fast(p_w2g) == "W-2G"
    assert classify_pdf_type_fast(p_1099sa) == "1099-SA"

    r_g = parse_tax_document(p_1099g, "AUTO")
    r_e = parse_tax_document(p_1098e, "AUTO")
    r_da = parse_tax_document(p_1099da, "AUTO")
    r_t = parse_tax_document(p_1098t, "AUTO")
    r_w2g = parse_tax_document(p_w2g, "AUTO")
    r_sa = parse_tax_document(p_1099sa, "AUTO")

    assert r_g.detected_type == "1099-G"
    assert r_g.extracted_fields["unemployment_box1"] == 4200.0
    assert r_g.extracted_fields["state_local_refund_box2"] == 310.0
    assert r_g.extracted_fields["fed_withheld_box4"] == 420.0

    assert r_e.detected_type == "1098-E"
    assert r_e.extracted_fields["student_loan_interest_box1"] == 1450.5

    assert r_da.detected_type == "1099-DA"
    assert r_da.extracted_fields["proceeds"] == 8500.0
    assert r_da.extracted_fields["cost_basis"] == 5000.0

    assert r_t.detected_type == "1098-T"
    assert r_t.extracted_fields["tuition_payments_box1"] == 9800.0
    assert r_t.extracted_fields["scholarships_box5"] == 2000.0

    assert r_w2g.detected_type == "W-2G"
    assert r_w2g.extracted_fields["gambling_winnings_box1"] == 2500.0
    assert r_w2g.extracted_fields["fed_withheld_box4"] == 600.0

    assert r_sa.detected_type == "1099-SA"
    assert r_sa.extracted_fields["gross_distribution_box1"] == 1100.0
    assert r_sa.extracted_fields["dist_code_box3"] == "1"

    api.apply_document_to_return(rid, "doc-g", "1099-G", r_g.extracted_fields)
    api.apply_document_to_return(rid, "doc-e", "1098-E", r_e.extracted_fields)
    api.apply_document_to_return(rid, "doc-da", "1099-DA", r_da.extracted_fields)
    api.apply_document_to_return(rid, "doc-t", "1098-T", r_t.extracted_fields)
    api.apply_document_to_return(rid, "doc-w2g", "W-2G", r_w2g.extracted_fields)
    r_sa.extracted_fields["taxable_hsa_8889"] = 250.0
    res = api.apply_document_to_return(rid, "doc-sa", "1099-SA", r_sa.extracted_fields)
    saved = res["active"]["return"]["input"]
    db.close()

    assert saved["sch1_unemployment_comp"] == 4200.0
    assert saved["sch1_taxable_state_refunds"] == 310.0
    assert saved["sch1_gambling_winnings"] == 2500.0
    assert saved["other_withholding_w2g_8959_k1"] == 1020.0
    assert saved["sch1_student_loan_interest_paid"] == 1450.5
    assert saved["sch1_form8889_income"] == 250.0
    assert saved["digital_assets_yes"] is True
    assert len(saved["form_1099_bs"]) == 1
    assert saved["form_1099_bs"][0]["proceeds"] == 8500.0
    assert saved["form_1099_bs"][0]["cost_basis"] == 5000.0
    assert saved["form_1099_bs"][0]["date_acquired"] == "01/15/2026"
    assert saved["form_1099_bs"][0]["date_sold"] == "10/20/2026"
