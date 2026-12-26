"""End-to-end tests for TaxPrepApi, UI i18n completeness, and PDF exports."""
from __future__ import annotations

import os
import re
from pathlib import Path
import sys
from tests.pdf_test_helpers import (
    make_positioned_pdf,
    make_text_pdf,
    pdf_page_count,
    pdf_page_fonts,
    pdf_page_links,
    pdf_page_min_char_x,
    pdf_widget_count,
    read_pdf_pages_text,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import UI_DIR
from app.main import TaxPrepApi
from app.storage.db import TaxDatabase


def test_api_end_to_end_workflow(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata"))
    db = TaxDatabase(tmp_path / "appdata" / "taxprep.db")
    api = TaxPrepApi(db=db)

    boot = api.bootstrap()
    assert boot["language"] == "en"
    rid = boot["active"]["return"]["id"]

    # Language switch
    assert api.set_language("es")["language"] == "es"
    assert db.get_setting("language") == "es"
    assert api.set_language("en")["language"] == "en"

    # Attach synthetic W-2 digital PDF -> Vault -> Auto-Extract -> Apply to Return
    w2_pdf = make_text_pdf(
        tmp_path / "my_w2.pdf",
        "Form W-2 Wage and Tax Statement 2026\n"
        "Employer's name, address\n"
        "Sunrise Cafe Inc\n"
        "12-3456789\n"
        "1 Wages, tips, other comp: $48,000.00\n"
        "2 Federal income tax withheld: $5,400.00\n"
        "12a TP $6,000.00\n",
    )

    att = api.attach_document_from_path(rid, str(w2_pdf))
    doc_rec = att["document"]
    assert doc_rec["doc_type"] == "W-2"
    assert doc_rec["parse_status"] == "parsed"

    applied = api.apply_document_to_return(
        rid,
        doc_rec["id"],
        doc_rec["doc_type"],
        doc_rec["extracted_fields"],
    )
    calc = applied["active"]["calc_1040"]
    assert calc["line_1a_w2_wages"] == 48_000.0
    assert calc["schedule_1a"]["line_15_tips_deduction"] == 6_000.0
    assert calc["line_25a_w2_withholding"] == 5_400.0

    # Attach Form 1098 (Mortgage) -> Apply -> Export Schedule A
    f1098_pdf = make_text_pdf(
        tmp_path / "mortgage_1098.pdf",
        "Form 1098 Mortgage Interest Statement 2026\n"
        "RECIPIENT'S/LENDER'S name\n"
        "Valley Home Loans\n"
        "1 Mortgage interest received from payer(s)/borrower(s): $19,500.00\n"
        "Box 10 Real estate taxes paid: $4,200.00\n",
    )

    att_1098 = api.attach_document_from_path(rid, str(f1098_pdf))
    assert att_1098["document"]["doc_type"] == "1098"
    applied_1098 = api.apply_document_to_return(
        rid,
        att_1098["document"]["id"],
        "1098",
        att_1098["document"]["extracted_fields"],
    )
    sa_calc = applied_1098["active"]["calc_1040"]["schedule_a"]
    assert sa_calc["line_8a_form_1098_interest_points"] == 19_500.0
    assert sa_calc["line_5b_real_estate_tax"] == 4_200.0

    # Attach Form 1095-A & Form 1095-C -> Apply -> Export Form 8962
    f1095a_pdf = make_text_pdf(
        tmp_path / "marketplace_1095a.pdf",
        "Form 1095-A Health Insurance Marketplace Statement 2026\n"
        "2 Marketplace-assigned policy number: MKT-1095A-77\n"
        "33 Annual Totals $7,200.00 $7,800.00 $3,600.00\n",
    )
    att_1095a = api.attach_document_from_path(rid, str(f1095a_pdf))
    assert att_1095a["document"]["doc_type"] == "1095-A"
    applied_1095a = api.apply_document_to_return(
        rid,
        att_1095a["document"]["id"],
        "1095-A",
        att_1095a["document"]["extracted_fields"],
    )
    assert applied_1095a["active"]["calc_1040"]["form_8962"]["has_1095a"] is True

    f1095c_pdf = make_text_pdf(
        tmp_path / "employer_1095c.pdf",
        "Form 1095-C Employer-Provided Health Insurance Offer and Coverage 2026\n"
        "Name of employer\nWalmart Inc\n",
    )
    att_1095c = api.attach_document_from_path(rid, str(f1095c_pdf))
    assert att_1095c["document"]["doc_type"] == "1095-C"

    # Export official PDFs & bilingual Liability Waiver cleanly without GUI save prompt
    res_pkt = api.export_pdf(rid, target="packet", prompt_save_dialog=False, open_after=False)
    assert res_pkt["vault_document"]["doc_type"] == "FORM-1040"
    assert res_pkt["vault_document"]["parse_status"] == "generated_1040"
    assert any(d["id"] == res_pkt["vault_document"]["id"] for d in db.list_documents(rid))
    res_sa = api.export_pdf(rid, target="schedule_a", prompt_save_dialog=False, open_after=False)
    res_8962 = api.export_pdf(rid, target="8962", prompt_save_dialog=False, open_after=False)
    res_w4 = api.export_pdf(rid, target="w4", prompt_save_dialog=False, open_after=False)
    res_es = api.export_pdf(rid, target="1040es", prompt_save_dialog=False, open_after=False)
    res_4868 = api.export_pdf(rid, target="4868", prompt_save_dialog=False, open_after=False)
    res_9465 = api.export_pdf(rid, target="9465", prompt_save_dialog=False, open_after=False)
    res_waiver = api.export_waiver_pdf(
        rid,
        assistant_name="Carlos Técnico",
        prompt_save_dialog=False,
        open_after=False,
    )
    for res in (res_pkt, res_sa, res_8962, res_w4, res_es, res_4868, res_9465, res_waiver):
        p_out = Path(res["path"])
        assert p_out.exists()
        assert res["size_bytes"] > 5_000
    w_pages = read_pdf_pages_text(res_waiver["path"])
    assert len(w_pages) == 2
    assert "Carlos Técnico" in w_pages[0]
    assert "Carlos Técnico" in w_pages[1]


def test_ui_i18n_keys_complete():
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    i18n = (UI_DIR / "i18n.js").read_text(encoding="utf-8")
    keys_in_html = set(re.findall(r'data-(?:i18n|tooltip-i18n)="([A-Za-z0-9_]+)"', html))
    assert len(keys_in_html) >= 50
    for k in keys_in_html:
        assert f"{k}:" in i18n, f"Missing i18n key: {k}"
        assert i18n.count(f"{k}:") >= 2, f"Missing EN or ES translation for key: {k}"


def test_api_multi_year_bootstrap_and_create_return(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_multi"))
    db = TaxDatabase(tmp_path / "appdata_multi" / "taxprep.db")
    api = TaxPrepApi(db=db)

    boot = api.bootstrap()
    assert boot["app_version"] == "1.3.45"
    assert boot["app_release_date"] == "2026-12-26"
    assert boot["store_url"] == "https://apps.microsoft.com/detail/9P1TG0PH7JL8"
    assert boot["app_release_notes_en"]
    assert boot["app_release_notes_es"]
    assert boot["terms_accepted"] is False
    assert "Bastidas TaxPrep Local" in boot["terms_text"]
    acc = api.accept_terms_and_conditions()
    assert acc["accepted"] is True
    assert api.bootstrap()["terms_accepted"] is True
    assert api.bootstrap()["terms_text"] == ""
    assert boot["active"]["return"]["input"]["account_type"] == ""
    assert boot["theme"] == "light"
    assert boot["locked"] is False
    assert api.set_theme("dark")["theme"] == "dark"
    assert db.get_setting("theme") == "dark"
    assert api.bootstrap()["theme"] == "dark"
    assert boot["app_publisher"] == "Bastidas TaxPrep Local"
    assert "© 2026 Bastidas TaxPrep Local" in boot["app_copyright"]
    assert 2026 in boot["supported_tax_years"]
    assert 2027 in boot["supported_tax_years"]
    assert boot["active"]["return"]["tax_year"] == 2026

    created = api.create_return("Plan 2027", "hoh", 2027)
    assert created["active"]["return"]["tax_year"] == 2027
    assert created["active"]["return"]["input"]["tax_year"] == 2027
    assert any(w["code"] == "PROVISIONAL_TAX_YEAR" for w in created["active"]["calc_1040"]["warnings"])

    # Marking a Vault document as manually reviewed must clear pending state without altering income rows
    ret26_id = boot["active"]["return"]["id"]
    db.add_document_record("doc-rev-1", ret26_id, "W-2", "manual_w2.pdf", "", "application/pdf", 500, "sha", "parsed", {"wages_box1": 999.0})
    rev_res = api.mark_document_reviewed(ret26_id, "doc-rev-1")
    rev_inp = rev_res["active"]["return"]["input"]
    assert "doc-rev-1" in rev_inp["reviewed_vault_docs"]
    assert "manual_w2.pdf" in rev_inp["reviewed_vault_docs"]
    assert rev_inp["w2s"] == []

    # Direct Deposit 35c validation warning when refund + bank numbers entered without Checking/Savings
    dd_warn = api.save_and_calculate(ret26_id, {
        **rev_inp,
        "w2s": [{"wages_box1": 10000.0, "fed_withheld_box2": 500.0}],
        "routing_number": "123456789",
        "account_number": "987654321",
        "account_type": "",
    })
    assert any(w["code"] == "DIRECT_DEPOSIT_35C_CHECK" for w in dd_warn["active"]["calc_1040"]["warnings"])
    dd_ok = api.save_and_calculate(ret26_id, {**dd_warn["active"]["return"]["input"], "account_type": "savings"})
    assert not any(w["code"] == "DIRECT_DEPOSIT_35C_CHECK" for w in dd_ok["active"]["calc_1040"]["warnings"])


def test_backup_zip_export_import_and_1099b_workflow(tmp_path: Path, monkeypatch):
    src_dir = tmp_path / "src_data"
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(src_dir))
    db1 = TaxDatabase(src_dir / "taxprep.db")
    api1 = TaxPrepApi(db=db1)
    boot1 = api1.bootstrap()
    rid1 = boot1["active"]["return"]["id"]

    # Attach & apply digital 1099-B PDF
    f1099b = make_text_pdf(
        tmp_path / "sale_1099b.pdf",
        "Form 1099-B Proceeds From Broker Transactions 2026\n"
        "Payer: Fidelity\n"
        "Short-term\n"
        "1d Proceeds: $8,500.00\n"
        "1e Cost or other basis: $5,000.00\n",
    )
    att = api1.attach_document_from_path(rid1, str(f1099b))
    assert att["document"]["doc_type"] == "1099-B"
    applied = api1.apply_document_to_return(rid1, att["document"]["id"], "1099-B", att["document"]["extracted_fields"])
    assert applied["active"]["calc_1040"]["schedule_d"]["line_7_net_st"] == 3_500.0

    # Export portable .zip backup
    zip_path = tmp_path / "portable_backup.zip"
    zres = api1.export_backup_zip(prompt_save_dialog=False, dest_path=str(zip_path))
    assert zres["cancelled"] is False
    assert zip_path.exists()
    assert zres["count"] >= 1

    # Import into fresh DB
    dst_dir = tmp_path / "dst_data"
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(dst_dir))
    db2 = TaxDatabase(dst_dir / "taxprep.db")
    api2 = TaxPrepApi(db=db2)
    api2.bootstrap()
    imp = api2.import_backup_zip(file_path=str(zip_path))
    assert imp["cancelled"] is False
    assert imp["imported_count"] >= 1
    imported_id = imp["active"]["return"]["id"]
    restored_doc = api2.select_return(imported_id)
    assert restored_doc["active"]["calc_1040"]["line_7a_cap_gain_or_loss"] == 3_500.0
    assert len(restored_doc["active"]["documents"]) == 1
    assert Path(restored_doc["active"]["documents"][0]["stored_path"]).exists()


def test_installer_seed_auth_lock_and_terms(tmp_path: Path, monkeypatch):
    import json
    import pytest

    app_dir = tmp_path / "seeded_app"
    app_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(app_dir))
    seed_file = app_dir / "installer_seed.json"
    seed_file.write_text(
        json.dumps({
            "theme": "dark",
            "language": "es",
            "username": "Allan",
            "password": "secret99",
        }),
        encoding="utf-8",
    )

    db = TaxDatabase(app_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    # Seed file is immediately consumed & removed, and password is hashed (not plaintext)
    assert not seed_file.exists()
    stored_hash = db.get_setting("auth_password_hash")
    assert stored_hash.startswith("pbkdf2_sha256$")
    assert "secret99" not in stored_hash

    locked_boot = api.bootstrap()
    assert locked_boot["locked"] is True
    assert locked_boot["terms_accepted"] is True
    assert locked_boot["auth_enabled"] is True
    assert locked_boot["theme"] == "dark"
    assert locked_boot["language"] == "es"
    assert "returns" not in locked_boot
    assert "active" not in locked_boot

    with pytest.raises(PermissionError):
        api.list_returns()

    bad = api.login("Allan", "wrong")
    assert bad["ok"] is False

    good = api.login("allan", "secret99")
    assert good["ok"] is True
    assert good["bundle"]["locked"] is False
    assert len(good["bundle"]["returns"]) >= 1

    # Simulated update installer_seed must NOT overwrite existing credentials
    seed_file.write_text(
        json.dumps({"theme": "light", "language": "en", "username": "Intruder", "password": "hack123"}),
        encoding="utf-8",
    )
    api._ingest_installer_seed()
    assert not seed_file.exists()
    assert db.get_setting("auth_username") == "Allan"
    assert api.login("Intruder", "hack123")["ok"] is False

    # Change password requires current password, then lock/disable & terms check
    assert api.configure_auth("Allan", "newpass88", current_password="bad")["ok"] is False
    assert api.configure_auth("AllanB", "newpass88", current_password="secret99")["ok"] is True
    assert api.lock_session()["locked"] is True
    assert api.login("AllanB", "newpass88")["ok"] is True
    assert api.disable_auth(current_password="newpass88")["ok"] is True
    assert api.bootstrap()["locked"] is False

    terms = api.get_terms_and_conditions()
    assert "Bastidas TaxPrep Local" in terms["text"]


def test_audit_hardening_sqlite_wal_lock_guards_and_rate_limit(tmp_path: Path, monkeypatch):
    import pytest

    app_dir = tmp_path / "hardened_app"
    app_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(app_dir))
    db = TaxDatabase(app_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # SQLite WAL + secondary indexes
    with db._connect() as conn:
        jm = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(jm).lower() == "wal"
        idxs = {r[1] for r in conn.execute("PRAGMA index_list('documents');").fetchall()}
        assert "idx_documents_return_created" in idxs

    # Locked session must block delete_document, open_document, and open_exports_folder
    assert api.configure_auth("Auditor", "Pass1234!")["ok"] is True
    assert api.lock_session()["locked"] is True
    with pytest.raises(PermissionError):
        api.delete_document(rid, "any-doc")
    with pytest.raises(PermissionError):
        api.open_document("any-doc")
    with pytest.raises(PermissionError):
        api.open_exports_folder()

    # 5 consecutive failed logins trigger temporary cooldown
    for _ in range(4):
        fail = api.login("Auditor", "wrong")
        assert fail["ok"] is False
        assert fail["error"] == "invalid_credentials"
    rate_limited = api.login("Auditor", "wrong")
    assert rate_limited["ok"] is False
    assert rate_limited["error"] == "too_many_attempts"
    db.close()


def test_reference_pdf_attach_and_floating_preview_api(tmp_path: Path, monkeypatch):
    import pytest

    app_dir = tmp_path / "ref_pdf_app"
    app_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(app_dir))
    db = TaxDatabase(app_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # Non-PDF rejected in reference mode
    bad_img = tmp_path / "scan.png"
    bad_img.write_bytes(b"fake")
    with pytest.raises(ValueError):
        api.attach_document_from_path(rid, str(bad_img), mode="reference")

    # Multi-page W-2 PDF stored as manual_reference without numeric extraction
    w2_pdf = make_text_pdf(
        tmp_path / "my_w2_ref.pdf",
        ["Form W-2 Wage and Tax Statement\n1 Wages: 50000", "Page 2 instructions"],
    )

    att = api.attach_document_from_path(rid, str(w2_pdf), hint_type="AUTO", mode="reference")
    doc_rec = att["document"]
    assert doc_rec["doc_type"] == "W-2"
    assert doc_rec["parse_status"] == "manual_reference"
    assert doc_rec["extracted_fields"] == {}

    # Floating viewer preview renders page 0 and page 1 as PNG data URLs + selectable text boxes
    p0 = api.get_document_preview(doc_rec["id"], page_index=0, zoom=1.5)
    assert p0["ok"] is True
    assert p0["page_count"] == 2
    assert p0["page_index"] == 0
    assert p0["data_url"].startswith("data:image/png;base64,")
    assert any(tb[5] == "50000" and len(tb) == 6 for tb in p0["text_boxes"])

    p1 = api.get_document_preview(doc_rec["id"], page_index=1, zoom=2.0)
    assert p1["ok"] is True
    assert p1["page_index"] == 1
    assert p1["data_url"] != p0["data_url"]

    # 180-degree rotated PDF must transform selectable text boxes to visual display coordinates
    rot_pdf = make_positioned_pdf(
        tmp_path / "rot180_w2.pdf",
        [(80, 100, "52544.60", 11)],
        width=600,
        height=800,
        rotate=180,
    )
    att_rot = api.attach_document_from_path(rid, str(rot_pdf), hint_type="W-2", mode="reference")
    prot = api.get_document_preview(att_rot["document"]["id"], page_index=0, zoom=1.0)
    rot_box = next(tb for tb in prot["text_boxes"] if tb[5] == "52544.60")
    # Original top-left (x~80/600=13%, y~100/800=12%) becomes bottom-right (x > 70%, y > 80%) after 180 deg rotation
    assert rot_box[0] > 70.0
    assert rot_box[1] > 80.0

    # Check UI elements exist cleanly
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="btnAttachRefPdf"' in html
    assert 'id="btnAttachDoc"' not in html
    parser_src = (ROOT / "app" / "documents" / "parser.py").read_text(encoding="utf-8")
    assert "powershell" not in parser_src.lower()
    assert "import subprocess" not in parser_src.lower()
    assert (UI_DIR / "taxprep_2026.ico").exists()
    assert 'id="floatingPdfViewer"' in html
    assert 'id="btnPdfModePan"' in html
    assert 'id="btnPdfModeSelect"' not in html
    assert 'id="floatingPdfMarquee"' in html
    assert 'id="floatingPdfTextLayer"' in html
    assert 'id="appContextMenu"' in html
    assert 'id="inspectorFreeFileCard"' in html
    assert 'id="freeFileMiniGuide"' in html
    assert 'irs-freefile-open-btn' in html
    assert 'irs-ippin-open-btn' in html
    assert 'https://www.irs.gov/freefile' in html
    assert 'https://www.irs.gov/identity-theft-fraud-scams/get-an-identity-protection-pin' in html
    assert 'btn-card-view-pdf' in html
    assert 'Documents (W-2 / 1099)' not in html
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    from app.documents.parser import SUPPORTED_DOC_TYPES
    for opt_val in ("W-2G", "1099-DA", "1099-G", "1099-SA", "1098-E", "1098-T"):
        assert opt_val in SUPPORTED_DOC_TYPES
        assert f'"{opt_val}"' in app_js
    for flt in ("1099-B,1099-DA", "1099-G,W-2G", "1098-E,1099-SA", "1098-T", "W-2G,1099-G"):
        assert f'data-pdf-filter="{flt}"' in html
    assert 'id="vaultOutputBar"' not in html
    assert 'id="btnQuickExport"' not in html
    assert 'id="btnVaultWaiver"' not in html
    assert 'id="btnPdfOpenExternal"' not in html
    assert 'id="btnPdfSaveToPc"' in html
    assert 'id="btnPdfFullscreen"' in html
    assert 'id="btnSavePacketSafe"' in html
    assert 'id="btnPreviewPacketInApp"' in html
    assert 'id="packetWarningModal"' in html
    assert 'id="btnConfirmPacketWarning"' in html
    assert 'id="completePacketCard"' in html
    assert 'id="btnCheckStoreUpdates"' in html
    assert 'id="btnPdfModePan" class="pdf-mode-btn pdf-mode-toggle" aria-pressed="false"' in html
    assert 'Content-Security-Policy' in html
    assert 'id="btnSidebarWaiver"' not in html
    assert (
        html.index('data-i18n="pktTitle"')
        < html.index('export-portal-card')
        < html.index('export-waiver-card')
        < html.index('<h3>Form 1040 (2026)</h3>')
    )
    assert 'id="termsGateScreen"' in html
    assert 'id="chkAcceptTermsGate"' in html
    assert 'id="btnAcceptTermsGate" class="btn-primary" disabled' in html
    assert 'id="btnDeclineTermsGate"' in html
    assert "terms-lang-btn" in html
    assert "terms-theme-btn" in html

    # Generate Form 1040 directly into Vault, preview it inside app viewer, and save copy to PC
    gen_res = api.generate_1040_to_vault(rid)
    assert gen_res["cancelled"] is False
    gen_doc = gen_res["document"]
    assert gen_doc["doc_type"] == "FORM-1040"
    assert gen_doc["parse_status"] == "generated_1040"
    gen_prev = api.get_document_preview(gen_doc["id"], page_index=0, zoom=1.25)
    assert gen_prev["ok"] is True
    assert gen_prev["page_count"] >= 2
    saved_dest = tmp_path / "Form1040_SavedCopy.pdf"
    save_pc = api.save_document_to_pc(gen_doc["id"], dest_path=str(saved_dest))
    assert save_pc["ok"] is True
    assert saved_dest.exists()
    assert saved_dest.stat().st_size == gen_doc["size_bytes"]

    # Flattened packet_all has 0 live AcroForm widgets (prevents Edge PDFium sad-face crash)
    res_all = api.export_pdf(rid, target="packet_all", prompt_save_dialog=False, open_after=False)
    assert pdf_page_count(res_all["path"]) >= 20
    assert pdf_widget_count(res_all["path"]) == 0

    # Delete return wipes its Vault directory completely
    vault_subdir = Path(gen_doc["stored_path"]).parent
    assert vault_subdir.exists()
    api.delete_return(rid)
    assert not vault_subdir.exists()

    # Offline clipboard API enforces auth lock & returns clean response shape
    set_res = api.set_clipboard_text("52544.60")
    get_res = api.get_clipboard_text()
    assert isinstance(set_res.get("ok"), bool)
    assert isinstance(get_res.get("ok"), bool)
    assert isinstance(get_res.get("text", ""), str)
    if set_res["ok"] and get_res["ok"]:
        assert get_res["text"] == "52544.60"
    db.close()


def test_save_note_to_vault_isolated_per_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_notes"))
    db = TaxDatabase(tmp_path / "appdata_notes" / "taxprep.db")
    api = TaxPrepApi(db=db)

    boot = api.bootstrap()
    rid_a = boot["active"]["return"]["id"]
    b_res = api.create_return("Persona B", "single", 2026)
    rid_b = b_res["active"]["return"]["id"]

    # Save a note to Profile A's Vault
    saved = api.save_note_to_vault(rid_a, "Pendientes W-2", "Falta W-2 del segundo empleo.\nRevisar 1099-INT.")
    assert saved["saved"] is True
    note_doc = saved["document"]
    assert note_doc["return_id"] == rid_a
    assert note_doc["doc_type"] == "NOTE"
    assert note_doc["original_filename"].startswith("Note_Pendientes_W-2_")
    assert note_doc["original_filename"].endswith(".pdf")

    # Switching to Profile B shows 0 documents in Profile B's Vault
    sw_b = api.select_return(rid_b)
    assert sw_b["active"]["documents"] == []

    # Switching back to Profile A still shows the saved note PDF
    sw_a = api.select_return(rid_a)
    assert any(d["id"] == note_doc["id"] for d in sw_a["active"]["documents"])

    # Rendered PDF can be previewed in-app cleanly
    prev = api.get_document_preview(note_doc["id"], 0, 1.0)
    assert prev["ok"] is True
    assert prev["page_count"] == 1
    assert Path(note_doc["stored_path"]).exists()
    db.close()


def test_textodocx_export_docx_pdf_and_vault_isolation(tmp_path: Path, monkeypatch):
    import zipfile
    import io
    import base64
    from PIL import Image

    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_tdx"))
    db = TaxDatabase(tmp_path / "appdata_tdx" / "taxprep.db")
    api = TaxPrepApi(db=db)

    boot = api.bootstrap()
    rid_a = boot["active"]["return"]["id"]
    b_res = api.create_return("Cliente B", "single", 2026)
    rid_b = b_res["active"]["return"]["id"]

    # Create a small 4x4 PNG file and verify native pick_textodocx_image helper
    img = Image.new("RGB", (4, 4), color=(37, 99, 235))
    img_file = tmp_path / "sample_logo.png"
    img.save(img_file, format="PNG")
    picked = api.pick_textodocx_image(str(img_file))
    assert picked["cancelled"] is False
    assert picked["alt"] == "sample_logo.png"
    assert picked["src"].startswith("data:image/png;base64,")
    img_url = picked["src"]

    doc_model = {
        "id": "tdx_1",
        "title": "Carta de Aclaracion IRS",
        "lang": "es",
        "spacing": "normal",
        "fontFamily": "Georgia",
        "fontSize": 14,
        "blocks": [
            {"id": "b1", "type": "h1", "align": "left", "content": "Resumen Fiscal"},
            {"id": "b1b", "type": "h2", "align": "left", "content": "Seccion Dos"},
            {"id": "b2", "type": "subtitle", "align": "left", "content": "Detalle de ingresos"},
            {"id": "b3", "type": "paragraph", "align": "left", "content": "Texto en <b>negrita</b> y <a href=\"https://www.irs.gov\">IRS</a>."},
            {"id": "b4", "type": "ul", "align": "left", "items": ["W-2 Empleador", "1099-INT Banco"]},
            {"id": "b5", "type": "quote", "align": "left", "content": "Verificado con el contribuyente."},
            {"id": "b6", "type": "table", "align": "left", "rows": [["Forma", "Monto"], ["W-2", "$45,000"]]},
            {"id": "b7", "type": "image", "align": "center", "src": img_url, "alt": "Logo", "widthPct": 35},
        ],
    }

    # Export .docx
    dx = api.export_textodocx_docx(rid_a, doc_model, prompt_save_dialog=False)
    assert dx["cancelled"] is False
    dx_path = Path(dx["path"])
    assert dx_path.exists() and dx_path.name == "Carta_de_Aclaracion_IRS.docx"
    with zipfile.ZipFile(dx_path, "r") as zf:
        names = zf.namelist()
        assert "word/document.xml" in names
        assert "word/media/image_1.png" in names
        xml_txt = zf.read("word/document.xml").decode("utf-8")
        assert "Carta de Aclaracion IRS" not in xml_txt  # Title is filename-only, not injected into body
        assert "Resumen Fiscal" in xml_txt
        assert 'w:ascii="Georgia"' in xml_txt
        m_ext = re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"/>', xml_txt)
        assert m_ext is not None
        assert 1900000 <= int(m_ext.group(1)) <= 2200000  # ~35% of 6.5" printable width (5,943,600 EMU)

    # Export .pdf
    dp = api.export_textodocx_pdf(rid_a, doc_model, prompt_save_dialog=False)
    assert dp["cancelled"] is False
    dp_path = Path(dp["path"])
    assert dp_path.exists() and dp_path.suffix == ".pdf"
    assert pdf_page_count(dp_path) >= 1

    # Save to Profile A's Vault and confirm Profile B does NOT see it
    sv = api.save_textodocx_to_vault(rid_a, doc_model)
    assert sv["saved"] is True
    assert sv["document"]["doc_type"] == "TEXTODOCX"
    assert sv["document"]["return_id"] == rid_a
    assert api.select_return(rid_b)["active"]["documents"] == []
    assert any(d["id"] == sv["document"]["id"] for d in api.select_return(rid_a)["active"]["documents"])

    # Offline ES & EN spellcheck detects real typos and honors ignored_words
    es_check = api.spellcheck_textodocx(
        {"lang": "es", "blocks": [{"id": "s1", "type": "paragraph", "content": "La cassa y la declarasion del IRS."}]},
        lang="es",
    )
    assert es_check["lang"] == "es"
    es_words = {i["word"]: i["suggestions"] for i in es_check["issues"]}
    assert "cassa" in es_words and "casa" in es_words["cassa"]
    assert "IRS" not in es_words

    es_ignored = api.spellcheck_textodocx(
        {"lang": "es", "blocks": [{"id": "s1", "type": "paragraph", "content": "La cassa."}]},
        lang="es",
        ignored_words=["cassa"],
    )
    assert es_ignored["issues"] == []

    en_check = api.spellcheck_textodocx(
        {"lang": "en", "blocks": [{"id": "e1", "type": "paragraph", "content": "Please recieve this tax documnet."}]},
        lang="en",
    )
    assert en_check["lang"] == "en"
    en_words = {i["word"]: i["suggestions"] for i in en_check["issues"]}
    assert "recieve" in en_words and "receive" in en_words["recieve"]
    assert "documnet" in en_words and "document" in en_words["documnet"]

    # Contractions, URLs, emails, and Spanish accented verbs have 0 false positives
    en_clean = api.spellcheck_textodocx(
        {"lang": "en", "blocks": [{"id": "e2", "type": "paragraph", "content": "I don't think it's wrong and we've checked https://www.irs.gov or test@example.com."}]},
        lang="en",
    )
    assert en_clean["issues"] == []
    es_clean = api.spellcheck_textodocx(
        {"lang": "es", "blocks": [{"id": "s2", "type": "paragraph", "content": "El contribuyente verificó la información y presentó la declaración."}]},
        lang="es",
    )
    assert es_clean["issues"] == []

    # Empty title does NOT inject "Untitled Document", and long accented/table text is never dropped in PDF
    empty_dx = api.export_textodocx_docx(rid_a, {"title": "", "lang": "es", "blocks": [{"id": "1", "type": "paragraph", "content": ""}]}, prompt_save_dialog=False)
    with zipfile.ZipFile(empty_dx["path"], "r") as zf:
        assert "Untitled Document" not in zf.read("word/document.xml").decode("utf-8")

    long_pdf = api.export_textodocx_pdf(
        rid_a,
        {
            "title": "",
            "lang": "es",
            "fontFamily": "Arial",
            "fontSize": 12,
            "blocks": [
                {"id": "p1", "type": "paragraph", "content": "Revisión <b>negrita</b>, <i>cursiva</i> y <a href='https://www.irs.gov'>IRS.gov</a>: áéíóúüñ ¿Cómo estás? ¡Éxito!"},
                {"id": "t1", "type": "table", "rows": [["Concepto", "Detalle"], ["Gastos", "Texto largo de prueba " * 6]]},
            ],
        },
        prompt_save_dialog=False,
    )
    extracted = "\n".join(read_pdf_pages_text(long_pdf["path"]))
    pg0_fonts = pdf_page_fonts(long_pdf["path"], 0)
    pg0_links = pdf_page_links(long_pdf["path"], 0)
    pg0_min_x = pdf_page_min_char_x(long_pdf["path"], 0)
    assert "Untitled Document" not in extracted
    assert "Revisión" in extracted and "negrita" in extracted and "cursiva" in extracted
    assert "Texto largo de prueba" in extracted
    assert pg0_min_x >= 71.0
    assert any("Bold" in f for f in pg0_fonts)
    assert any("Oblique" in f or "Italic" in f for f in pg0_fonts)
    assert "https://www.irs.gov" in pg0_links

    # Verify Chromium contenteditable <div>/<br> multi-line Spanish HTML exports cleanly to DOCX & PDF with zero raw tags
    div_doc = {
        "title": "",
        "lang": "es",
        "fontFamily": "Arial",
        "fontSize": 11,
        "blocks": [
            {
                "id": "p_div",
                "type": "paragraph",
                "content": (
                    "Crear software desde cero sigue una hoja de ruta clara."
                    "<div><br></div>"
                    "<div>A continuación, se detalla cada uno de los pasos:</div>"
                    "<div><br></div>"
                    "<div>Definir los requisitos y las características clave.</div>"
                    "<div>También aprenderás cuánto cuesta el código.</div>"
                ),
            }
        ],
    }
    div_dx = api.export_textodocx_docx(rid_a, div_doc, prompt_save_dialog=False)
    with zipfile.ZipFile(div_dx["path"], "r") as zf:
        dxml = zf.read("word/document.xml").decode("utf-8")
        sxml = zf.read("word/styles.xml").decode("utf-8")
        assert "&lt;div&gt;" not in dxml and "&lt;/div&gt;" not in dxml and "<div>" not in dxml
        assert "<w:br/>" in dxml
        assert '<w:lang w:val="es-ES"/>' in sxml
    div_pdf = api.export_textodocx_pdf(rid_a, div_doc, prompt_save_dialog=False)
    dtext = read_pdf_pages_text(div_pdf["path"])[0]
    assert "<div>" not in dtext and "</div>" not in dtext
    assert len([ln for ln in dtext.splitlines() if ln.strip()]) >= 4
    assert "También aprenderás cuánto cuesta el código." in dtext
    db.close()


def test_local_at_rest_aes256_gcm_encryption_and_migration(tmp_path: Path, monkeypatch):
    import json
    import sqlite3
    import zipfile
    import pytest
    from app.storage.crypto import (
        TEXT_PREFIX,
        VAULT_MAGIC,
        aes_256_gcm_decrypt,
        aes_256_gcm_encrypt,
    )

    # 1. Exact NIST SP 800-38D AES-256-GCM Test Case 16 + tamper rejection
    key = bytes.fromhex("feffe9928665731c6d6a8f9467308308feffe9928665731c6d6a8f9467308308")
    iv = bytes.fromhex("cafebabefacedbaddecaf888")
    pt = bytes.fromhex(
        "d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a72"
        "1c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39"
    )
    aad = bytes.fromhex("feedfacedeadbeeffeedfacedeadbeefabaddad2")
    exp_ct = bytes.fromhex(
        "522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa"
        "8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662"
    )
    exp_tag = bytes.fromhex("76fc6ece0f4e1768cddf8853bb2d551b")

    ct, tag = aes_256_gcm_encrypt(key, iv, pt, aad)
    assert ct == exp_ct and tag == exp_tag
    assert aes_256_gcm_decrypt(key, iv, ct, tag, aad) == pt
    bad_ct = bytes([ct[0] ^ 0x01]) + ct[1:]
    with pytest.raises(ValueError):
        aes_256_gcm_decrypt(key, iv, bad_ct, tag, aad)

    # 2. Live API stores SSNs/profiles encrypted in SQLite and Vault PDFs encrypted on disk
    data_dir = tmp_path / "appdata_enc"
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(data_dir))
    db = TaxDatabase(data_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    assert boot["encryption_active"] is True
    rid = boot["active"]["return"]["id"]

    inp = boot["active"]["return"]["input"]
    inp["taxpayer"]["first_name"] = "Elena"
    inp["taxpayer"]["last_name"] = "Morales"
    inp["taxpayer"]["ssn"] = "123-45-6789"
    api.save_and_calculate(rid, inp)

    # Create a real PDF with sensitive text and attach it to the Vault
    src_pdf = make_positioned_pdf(
        tmp_path / "w2_elena.pdf",
        [(36, 72, "Form W-2 SSN 987-65-4321 Elena Morales", 12)],
        width=400,
        height=200,
    )

    att = api.attach_document_from_path(rid, str(src_pdf), hint_type="W-2", mode="reference")
    doc_id = att["document"]["id"]
    vault_file = Path(att["document"]["stored_path"])
    assert vault_file.exists()

    # Verify Vault file on disk is AES-256-GCM encrypted (not readable as PDF)
    vault_disk_bytes = vault_file.read_bytes()
    assert vault_disk_bytes.startswith(VAULT_MAGIC)
    assert b"%PDF-" not in vault_disk_bytes
    assert b"987-65-4321" not in vault_disk_bytes

    # Verify in-app RAM preview and Save to PC both decrypt cleanly
    prev = api.get_document_preview(doc_id, page_index=0, zoom=1.2)
    assert prev["ok"] is True and prev["page_count"] == 1
    assert prev["data_url"].startswith("data:image/png;base64,")

    saved_pc = tmp_path / "saved_w2.pdf"
    pc_res = api.save_document_to_pc(doc_id, dest_path=str(saved_pc))
    assert pc_res["ok"] is True
    assert saved_pc.read_bytes().startswith(b"%PDF-")

    # Verify encrypted per-profile tools_data (Notes & TextoDocx) roundtrip + backup/restore + open_document guard
    assert api.save_tool_state(rid, "notes", {"title": "Secreto", "body": "Clave bancaria 889900"})["ok"] is True
    assert api.save_tool_state(rid, "textodocx", {"title": "Carta_Confidencial", "blocks": [{"id": "b1", "type": "paragraph", "content": "Borrador secreto 774411"}]})["ok"] is True
    assert api.open_document(doc_id)["opened"] is False

    # Verify portable backup .zip exports readable PDF + tools_data and re-encrypts everything on restore
    zip_out = tmp_path / "portable_backup.zip"
    bk = api.export_backup_zip(prompt_save_dialog=False, dest_path=str(zip_out))
    assert bk["cancelled"] is False and bk["count"] == 1
    with zipfile.ZipFile(zip_out, "r") as zf:
        vault_entries = [n for n in zf.namelist() if n.startswith("vault/")]
        assert len(vault_entries) == 1
        assert zf.read(vault_entries[0]).startswith(b"%PDF-")
        manifest = json.loads(zf.read("backup.json").decode("utf-8"))
        assert manifest["returns"][0]["tools_data"]["notes"]["body"] == "Clave bancaria 889900"

    restored = api.import_backup_zip(str(zip_out))
    assert restored["imported_count"] == 1
    assert restored["active"]["tools_data"]["notes"]["body"] == "Clave bancaria 889900"
    assert restored["active"]["tools_data"]["textodocx"]["title"] == "Carta_Confidencial"
    restored_doc_path = Path(restored["active"]["documents"][0]["stored_path"])
    assert restored_doc_path.read_bytes().startswith(VAULT_MAGIC)

    # Close DB and inspect raw SQLite file + column values: no plaintext SSN or tools notes anywhere
    db.close()
    raw_conn = sqlite3.connect(data_dir / "taxprep.db")
    stored_jsons = [r[0] for r in raw_conn.execute("SELECT input_json FROM returns").fetchall()]
    tool_jsons = [r[0] for r in raw_conn.execute("SELECT data_json FROM profile_tools").fetchall()]
    raw_conn.close()
    assert stored_jsons and all(s.startswith(TEXT_PREFIX) for s in stored_jsons)
    assert tool_jsons and all(s.startswith(TEXT_PREFIX) for s in tool_jsons)
    db_bytes = (data_dir / "taxprep.db").read_bytes()
    assert b"123-45-6789" not in db_bytes
    assert b"Elena" not in db_bytes
    assert b"889900" not in db_bytes
    assert b"774411" not in db_bytes

    # 3. Verify legacy plaintext SQLite row + plaintext Vault PDF auto-migrate on startup
    legacy_dir = tmp_path / "appdata_legacy"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy_db_path = legacy_dir / "taxprep.db"
    legacy_vault_file = legacy_dir / "vault" / "legacy1" / "doc1_old.pdf"
    legacy_vault_file.parent.mkdir(parents=True, exist_ok=True)
    legacy_vault_file.write_bytes(src_pdf.read_bytes())

    conn = sqlite3.connect(legacy_db_path)
    conn.executescript(
        """
        CREATE TABLE returns (
            id TEXT PRIMARY KEY, profile_name TEXT NOT NULL, tax_year INTEGER NOT NULL DEFAULT 2026,
            filing_status TEXT NOT NULL DEFAULT 'single', input_json TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE documents (
            id TEXT PRIMARY KEY, return_id TEXT NOT NULL, doc_type TEXT NOT NULL,
            original_filename TEXT NOT NULL, stored_path TEXT NOT NULL, mime_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '',
            parse_status TEXT NOT NULL DEFAULT 'needs_manual_review',
            extracted_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
        );
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """
    )
    legacy_payload = json.dumps({"profile_name": "Legacy 2026", "tax_year": 2026, "filing_status": "single", "taxpayer": {"first_name": "Mateo", "ssn": "555-66-7777"}})
    conn.execute(
        "INSERT INTO returns VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("legacy1", "Legacy 2026", 2026, "single", legacy_payload, "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("doc1", "legacy1", "W-2", "old.pdf", str(legacy_vault_file), "application/pdf", 100, "", "manual_reference", '{"wages": 42000}', "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("TAXPREP_DATA_DIR", str(legacy_dir))
    migrated_db = TaxDatabase(legacy_db_path)
    migrated_api = TaxPrepApi(db=migrated_db)
    rec = migrated_db.get_return("legacy1")
    assert rec is not None and rec["input"]["taxpayer"]["ssn"] == "555-66-7777"
    doc_after = migrated_db.get_document("doc1")
    assert doc_after is not None and doc_after["extracted_fields"] == {"wages": 42000}
    assert legacy_vault_file.read_bytes().startswith(VAULT_MAGIC)
    assert migrated_api.get_document_preview("doc1")["ok"] is True
    migrated_db.close()

    assert b"555-66-7777" not in legacy_db_path.read_bytes()


def test_textodocx_integrated_upgrades_and_ui_guards(tmp_path: Path, monkeypatch):
    """Verify all 5 TextoDocx standalone upgrades integrated into TaxPrep."""
    import zipfile
    from PIL import Image
    from app.pdf.textodocx_export import count_document_words

    data_dir = tmp_path / "appdata_tdx_upg"
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(data_dir))
    db = TaxDatabase(data_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # 1. Offline PyEnchant Spanish diacritics + IRS allowlist + English check
    es_accents = api.spellcheck_textodocx(
        {
            "lang": "es",
            "blocks": [
                {
                    "id": "a1",
                    "type": "paragraph",
                    "content": "Ayer escribi una carta para el nino sobre el IRS, SSN y TaxPrep.",
                }
            ],
        },
        lang="es",
    )
    es_map = {i["word"]: i["suggestions"] for i in es_accents["issues"]}
    assert "escribi" in es_map and "escribí" in es_map["escribi"]
    assert "nino" in es_map and "niño" in es_map["nino"]
    assert "IRS" not in es_map and "SSN" not in es_map and "TaxPrep" not in es_map

    # 2. Left/Right aligned image with wrapped side text -> .docx (<wp:anchor> + <wp:wrapSquare>) -> re-open + PDF
    img_path = tmp_path / "badge.png"
    Image.new("RGB", (60, 40), color=(29, 78, 216)).save(img_path, format="PNG")
    picked = api.pick_textodocx_image(str(img_path))
    img_url = picked["src"]

    wrapped_doc = {
        "title": "Carta_Con_Imagen_Lateral",
        "lang": "es",
        "fontFamily": "Arial",
        "fontSize": 11,
        "blocks": [
            {"id": "h1", "type": "h1", "align": "left", "content": "Reporte de Evidencia"},
            {
                "id": "im1",
                "type": "image",
                "align": "left",
                "src": img_url,
                "alt": "badge.png",
                "widthPct": 38,
                "content": "Texto lateral envuelto a la derecha de la imagen con <b>negrita</b>.",
            },
            {
                "id": "im2",
                "type": "image",
                "align": "right",
                "src": img_url,
                "alt": "badge.png",
                "widthPct": 32,
                "content": "Texto lateral envuelto a la izquierda de la segunda imagen.",
            },
        ],
    }
    assert count_document_words(wrapped_doc) >= 18

    dx = api.export_textodocx_docx(rid, wrapped_doc, prompt_save_dialog=False, save_as=True)
    assert dx["cancelled"] is False
    dx_path = Path(dx["path"])
    with zipfile.ZipFile(dx_path, "r") as zf:
        dxml = zf.read("word/document.xml").decode("utf-8")
        assert "<wp:anchor" in dxml
        assert "<wp:wrapSquare" in dxml
        assert "Texto lateral envuelto a la derecha" in dxml
        assert "Texto lateral envuelto a la izquierda" in dxml

    # Direct overwrite save (save_as=False with current_path)
    dx2 = api.export_textodocx_docx(
        rid,
        wrapped_doc,
        prompt_save_dialog=False,
        current_path=str(dx_path),
        save_as=False,
    )
    assert dx2["cancelled"] is False and Path(dx2["path"]) == dx_path

    # Re-open .docx roundtrip preserves wrapped image alignment, widthPct, and wrapped content
    opened = api.open_textodocx_docx(str(dx_path))
    assert opened["cancelled"] is False and opened["ok"] is True
    opened_imgs = [b for b in opened["doc"]["blocks"] if b.get("type") == "image"]
    assert len(opened_imgs) == 2
    assert opened_imgs[0]["align"] == "left"
    assert "Texto lateral envuelto a la derecha" in opened_imgs[0].get("content", "")
    assert opened_imgs[1]["align"] == "right"
    assert "Texto lateral envuelto a la izquierda" in opened_imgs[1].get("content", "")

    # Recents persistence, remove, and clear
    recents = api.list_textodocx_recents()
    assert any(Path(r["path"]) == dx_path for r in recents)
    after_rm = api.remove_textodocx_recent(str(dx_path))
    assert not any(Path(r["path"]) == dx_path for r in after_rm)
    assert api.clear_textodocx_recents() == []

    # Export wrapped doc to PDF (ReportLab) & inspect via integrated PDF viewer + importer APIs
    dp = api.export_textodocx_pdf(rid, wrapped_doc, prompt_save_dialog=False)
    assert dp["cancelled"] is False
    dp_path = Path(dp["path"])
    pdf_txt = "\n".join(read_pdf_pages_text(dp_path))
    assert "Reporte de Evidencia" in pdf_txt
    assert "Texto lateral envuelto a la derecha" in pdf_txt
    assert "Texto lateral envuelto a la izquierda" in pdf_txt

    rendered_pg = api.render_textodocx_pdf_page_api(str(dp_path), 0, scale=1.25)
    assert rendered_pg["ok"] is True and rendered_pg["page_count"] >= 1
    assert rendered_pg["image_src"].startswith("data:image/png;base64,")

    imported_pdf = api.import_textodocx_pdf_api(str(dp_path))
    assert imported_pdf["ok"] is True
    assert imported_pdf["doc"]["blocks"]

    # 3. UI DOM & i18n integrity guards for TextoDocx inside TaxPrep
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    i18n = (UI_DIR / "i18n.js").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")

    # Old spell popover removed; new overlay, hover card, open/view/recents/save-direct present
    assert 'id="tdxSpellPopover"' not in html
    for req_id in (
        "tdxSpellOverlay",
        "tdxSpellHoverCard",
        "tdxPdfViewerModal",
        "btnTdxOpenDocx",
        "btnTdxViewPdf",
        "btnTdxRecentsToggle",
        "tdxRecentsPopover",
        "tdxActiveDocName",
        "tdxDocBadge",
        "btnTdxSaveDirect",
        "toastActionBtn",
    ):
        assert f'id="{req_id}"' in html, f"Missing required TextoDocx element #{req_id}"

    # Every TextoDocx / Toast getElementById referenced in app.js exists in index.html
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    tdx_js_refs = {
        m
        for m in re.findall(r'getElementById\(["\']([^"\']+)["\']\)', app_js)
        if "tdx" in m.lower() or "toast" in m.lower()
    }
    assert sorted(tdx_js_refs - html_ids) == []

    # No duplicated Theme or UI language switcher inside TextoDocx window
    tdx_start = html.index('id="floatingTextoDocxWin"')
    tdx_end = html.index('id="floatingPdfViewer"', tdx_start)
    tdx_html = html[tdx_start:tdx_end]
    assert "btnTheme" not in tdx_html
    assert "btnUiLang" not in tdx_html

    # Neutral OpenXML labels (no third-party office brand name in save modal)
    assert "Microsoft Word" not in i18n

    # Every data-i18n / data-title-i18n / data-tooltip-i18n / data-placeholder-i18n key exists in BOTH en & es
    en_part, es_part = i18n.split("\n  es: {", 1)
    all_keys = set(re.findall(r'data-(?:i18n|title-i18n|tooltip-i18n|placeholder-i18n)="([A-Za-z0-9_]+)"', html))
    for k in all_keys:
        assert f"{k}:" in en_part, f"Missing EN i18n key in i18n.js: {k}"
        assert f"{k}:" in es_part, f"Missing ES i18n key in i18n.js: {k}"

    # Confirm Ver PDF viewer modal is wired cleanly
    assert "openTdxPdfViewerByPath" in app_js and "openTdxPdfViewerDialog" in app_js
    db.close()


def test_local_irs_ai_assistant_rag_live_diagnostics_and_ui(tmp_path: Path, monkeypatch):
    """Verify 100% offline IRS AI Assistant: FTS5 RAG, typos, follow-ups, live RAM diagnostics, zero-SSN guard, lock guard, and UI wiring."""
    import pytest
    from app.assistant import reset_assistant_index

    reset_assistant_index()
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_ai"))
    db = TaxDatabase(tmp_path / "appdata_ai" / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # Populate a realistic profile with sensitive PII (SSN + direct deposit) that must NEVER leak
    inp = boot["active"]["return"]["input"]
    inp["profile_name"] = "Maria 2026"
    inp["taxpayer"]["first_name"] = "Maria"
    inp["taxpayer"]["last_name"] = "Ramos"
    inp["taxpayer"]["ssn"] = "123-45-6789"
    inp["routing_number"] = "021000021"
    inp["account_number"] = "9988776655"
    inp["account_type"] = "checking"
    inp["w2s"] = [
        {
            "employer_name": "Ocean Bistro LLC",
            "employer_ein": "12-3456789",
            "wages_box1": 52000.0,
            "fed_withheld_box2": 6200.0,
            "qualified_tips_tp": 7500.0,
            "qualified_overtime_tt": 3000.0,
        }
    ]
    api.save_and_calculate(rid, inp)

    # 1. Bootstrap metadata includes annual IRS update warning & contextual chips
    meta_es = api.get_assistant_bootstrap(rid, "es", "sch1_1a")
    assert meta_es["ok"] is True
    assert "2026" in meta_es["meta"]["notice"]
    assert "cambian cada año" in meta_es["meta"]["notice"].lower()
    assert len(meta_es["suggestions"]) >= 3

    meta_en = api.get_assistant_bootstrap(rid, "en", "deductions")
    assert "change every year" in meta_en["meta"]["notice"].lower()

    # 2. Bilingual official IRS rules retrieval (reads exact amounts from rules_2026.json)
    r_salt = api.ask_local_assistant(rid, "¿Cuál es el límite SALT en 2026?", "es")
    assert r_salt["topic_id"] == "sch_a_salt"
    assert "$40,400" in r_salt["summary"]
    assert "Schedule A" in r_salt["source"]

    # 2b. Everyday phrasing ("como se cuando mi hijo deja de ser dependiente?" & two mortgages)
    r_dep = api.ask_local_assistant(rid, "como se cuando mi hijo deja de ser dependiente?", "es")
    assert r_dep["topic_id"] == "dependents_rules"
    assert r_dep["live_diagnostic"] is False
    assert "<19" in " ".join(r_dep["bullets"]) and "<24" in " ".join(r_dep["bullets"])

    r_mort = api.ask_local_assistant(rid, "tengo 2 hipotecas, puedo poner ambos intereses hipotecarios en la forma 1040?", "es")
    assert r_mort["topic_id"] == "sch_a_mortgage"
    assert "dos viviendas" in " ".join(r_mort["bullets"]).lower()

    # 2c. Real-world legal & state-bridge questions (12 new topics, zero false positives)
    real_cases = [
        ("hasta que edad se considera una persona menor de edad?", "es", "legal_ages_minor_vs_irs"),
        ("me divorcie y tenemos custodia compartida, quien reclama al niño?", "es", "marriage_divorce_custody"),
        ("vivo en Texas y quiero declarar MFS, aplica propiedad ganancial?", "es", "community_property_states"),
        ("soy empleado W-2 o contratista 1099 segun la ley?", "es", "flsa_w2_vs_1099_classification"),
        ("tengo visa F1 y no tengo green card, lleno 1040 o 1040-NR?", "es", "residency_immigration_1040_vs_1040nr"),
        ("si vendo mi casa principal tengo que pagar impuestos federales?", "es", "home_sale_gifts_inheritance"),
        ("si recibo dinero por Zelle o Venmo pago impuestos?", "es", "zelle_venmo_cashapp_1099k_crypto"),
        ("mi esposo fallecio este año, como se llena su declaracion final?", "es", "penalties_abate_audits_deceased"),
        ("trabajo desde casa con W-2, puedo deducir oficina en casa?", "es", "home_office_deduction"),
        ("puedo hacer un retiro de emergencia de mi 401k sin penalidad del 10%?", "es", "early_401k_ira_emergency_withdrawals"),
        ("las becas universitarias y Pell Grant pagan impuestos?", "es", "scholarships_grants_529"),
        ("trabaje en dos estados distintos este año, cuantos Form 1040 lleno?", "es", "working_two_states_federal_impact"),
    ]
    for q_txt, q_lang, exp_topic in real_cases:
        res_q = api.ask_local_assistant(rid, q_txt, q_lang)
        assert res_q["topic_id"] == exp_topic, f"Query '{q_txt}' expected {exp_topic}, got {res_q['topic_id']}"
        assert res_q["live_diagnostic"] is False
        assert res_q["source"]

    # 3. Typo tolerance ("propnas" -> tips) + follow-up context ("¿y en mi caso?")
    r_tips = api.ask_local_assistant(rid, "cuanto es el limite de propnas?", "es")
    assert r_tips["topic_id"] == "sch1a_tips"
    assert "$25,000" in r_tips["summary"]

    hist = [
        {"role": "user", "text": "cuanto es el limite de propnas?"},
        {"role": "assistant", "topic_id": r_tips["topic_id"]},
    ]
    r_follow = api.ask_local_assistant(rid, "¿y en mi caso?", "es", history=hist)
    assert r_follow["live_diagnostic"] is True
    assert "$7,500.00" in " ".join(r_follow["bullets"])
    assert "$3,000.00" in " ".join(r_follow["bullets"])

    # 4. Live refund summary + all diagnostic branches + strict zero-PII leakage check
    for q, lang in (
        ("Explain my refund in this profile", "en"),
        ("Compare my Standard vs. Schedule A deduction", "en"),
        ("Why didn't I qualify for EIC?", "en"),
        ("Explain my CTC / ACTC in this profile", "en"),
        ("Check my Form 8962 / 1095-A status in this profile", "en"),
        ("Check my Schedule C / SE tax in this profile", "en"),
        ("¿Qué debo revisar antes de exportar?", "es"),
    ):
        ans = api.ask_local_assistant(rid, q, lang)
        assert ans["live_diagnostic"] is True
        blob = f"{ans['title']} {ans['summary']} {' '.join(ans['bullets'])} {ans['source']}"
        assert "123-45-6789" not in blob
        assert "021000021" not in blob
        assert "9988776655" not in blob

    # 5. State income tax return out-of-scope guard (zero hallucination)
    r_state = api.ask_local_assistant(rid, "How do I file my California state tax return?", "en")
    assert r_state["topic_id"] == "out_of_scope"
    assert "SALT" in r_state["summary"]

    # 5b. 3-level smart recovery: (1) conjugated Spanish verb stem recovery, (2) ambiguous clarify chips, (3) completely vague rephrasing guide
    r_stem = api.ask_local_assistant(rid, "oye estoy divorciandome este mes que pasa?", "es")
    assert r_stem["topic_id"] == "marriage_divorce_custody"

    r_ambig = api.ask_local_assistant(rid, "puedo meter cosas generales de impuestos sin explicar?", "es")
    assert r_ambig["topic_id"] in ("clarify", "no_match")
    assert len(r_ambig["followups"]) >= 1
    # Clicking any suggested rephrased chip must resolve cleanly to a real answer (not no_match)
    r_chip_follow = api.ask_local_assistant(rid, r_ambig["followups"][0], "es")
    assert r_chip_follow["topic_id"] not in ("no_match", "clarify")

    r_vague = api.ask_local_assistant(rid, "banana pizza astronauta", "es")
    assert r_vague["topic_id"] in ("off_topic", "no_match")
    assert len(r_vague["bullets"]) >= 2
    assert len(r_vague["followups"]) >= 3
    r_nonsense = api.ask_local_assistant(rid, "xyzzy qwerty blorp", "es")
    assert r_nonsense["topic_id"] == "no_match"

    # 6. Auth lock guard protects assistant endpoints when locked
    api.configure_auth("tester", "Secret1234!")
    api.lock_session()
    with pytest.raises(PermissionError):
        api.ask_local_assistant(rid, "Explain standard deduction", "en")
    with pytest.raises(PermissionError):
        api.trigger_windows_voice_typing()

    # 7. UI wiring checks (Tools menu item, FAQ shortcut button, floating chat window, voice dictation buttons)
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    for req_id in (
        "btnMenuOpenAi",
        "btnFaqOpenAi",
        "floatingAiWin",
        "floatingAiHeader",
        "aiOfflinePill",
        "btnAiNoticeInfo",
        "aiNoticeModal",
        "aiNoticeYearPill",
        "btnAiNoticeAccept",
        "btnAiNoticeClose",
        "aiChatThread",
        "aiComposerForm",
        "aiPromptInput",
        "btnAiDictate",
        "btnAiSend",
        "btnAiClear",
        "btnAiMinimize",
        "btnAiClose",
        "aiResizeHandle",
        "btnTdxDictate",
    ):
        assert f'id="{req_id}"' in html, f"Missing AI assistant element #{req_id}"
    assert 'id="aiYearNoticeBanner"' not in html

    faq_start = html.index('id="faqModal"')
    faq_end = html.index('id="waiverModal"', faq_start)
    assert 'id="btnFaqOpenAi"' in html[faq_start:faq_end]
    assert "openLocalAiAssistant" in app_js
    assert "closeFaq();" in app_js
    assert "window.pywebview.api.ask_local_assistant" in app_js
    assert "window.pywebview.api.get_assistant_bootstrap" in app_js

    db.close()


def test_vault_auto_detect_cover_page_and_other_retag(tmp_path: Path, monkeypatch):
    """Verify Vault dropdown removed, 2-page cover-letter auto-detection, and inline OTHER re-tagging."""
    import pytest
    from reportlab.pdfgen import canvas as rl_canvas

    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_v"))
    db = TaxDatabase(tmp_path / "appdata_v" / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # 1. Two-page PDF: Page 1 generic cover letter, Page 2 real Form 1098 -> auto-detected as 1098!
    cover_pdf = tmp_path / "bank_statement_2026.pdf"
    c = rl_canvas.Canvas(str(cover_pdf), pagesize=(612, 792))
    c.drawString(72, 720, "Dear Customer, enclosed please find your annual tax statement.")
    c.showPage()
    c.drawString(72, 720, "Form 1098 Mortgage Interest Statement 2026")
    c.drawString(72, 700, "Box 1 Mortgage interest received: $14,250.00")
    c.save()

    att_cover = api.attach_document_from_path(rid, str(cover_pdf), hint_type="AUTO", mode="reference")
    assert att_cover["document"]["doc_type"] == "1098"

    # 2. Generic scanned PDF with no recognizable form text -> OTHER, then user re-tags cleanly to W-2
    generic_pdf = make_text_pdf(tmp_path / "scan_001.pdf", "Scanned receipt page without IRS header")
    att_other = api.attach_document_from_path(rid, str(generic_pdf), hint_type="AUTO", mode="reference")
    doc_id = att_other["document"]["id"]
    assert att_other["document"]["doc_type"] == "OTHER"

    retagged = api.update_document_type(rid, doc_id, "W-2")
    assert retagged["document"]["doc_type"] == "W-2"
    assert any(d["id"] == doc_id and d["doc_type"] == "W-2" for d in retagged["documents"])

    with pytest.raises(ValueError):
        api.update_document_type(rid, doc_id, "INVALID_TYPE")

    # 3. UI verification: #attachHintSelect removed, auto-detect default, and inline re-tag wired
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    styles_css = (UI_DIR / "styles.css").read_text(encoding="utf-8")
    assert 'id="attachHintSelect"' not in html
    assert "attachHintSelect" not in app_js
    assert "vault-retag-sel" in app_js
    assert "update_document_type" in app_js
    # Topbar tooltips must stack above #btnAttachRefPdf & workspace banners (below modals at z-index 100)
    assert ".topbar-actions .icon-action-btn {\n  z-index: 40;\n}" in styles_css
    assert "[data-tooltip]:hover,\n[data-tooltip]:focus-visible {\n  z-index: 90;\n}" in styles_css
    # Audit polish guards: ghost tooltip hidden when tools menu open, SSN/ITIN validator mask, 2026 mileage rate, ES dates
    assert "body.tools-menu-open .topbar-actions [data-tooltip]::after" in styles_css
    assert 'id="btnValPeek"' in html
    assert "syncValPrivacyMask" in app_js
    assert "localizeIrsDate" in app_js
    assert 'value="0.725"' in html
    db.close()


def test_local_ai_what_if_memory_personalization_and_synthesis(tmp_path: Path, monkeypatch):
    """Verify RAM what-if simulations (zero DB mutation, zero SSN leak), multi-turn memory, profile notes & synthesis."""
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(tmp_path / "appdata_ai_v2"))
    db = TaxDatabase(tmp_path / "appdata_ai_v2" / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # 0. Smart empty-income guard: simulating IRA / mortgage / +$5,000 / child on a $0 profile guides user to Income & Forms
    empty_ira = api.ask_local_assistant(rid, "¿Cuánto ahorro si aporto $3,000 a una IRA tradicional?", lang="es")
    assert empty_ira.get("needs_income") is True
    assert empty_ira["action"]["tab"] == "income"
    assert "Ingresos y Formularios" in empty_ira["summary"]
    empty_delta = api.ask_local_assistant(rid, "¿Qué pasa si gano $5,000 más?", lang="es")
    assert empty_delta.get("needs_income") is True
    # Standalone full-salary projection STILL works even on a $0 profile!
    standalone = api.ask_local_assistant(rid, "¿Cuánto impuesto pago si gano $65,000 siendo Soltero?", lang="es")
    assert standalone["is_simulation"] is True and standalone["topic_id"] == "sim_wages"

    # Seed realistic Single 2026 taxpayer with $55,000 W-2 wages, $6,000 withholding, and a secret SSN
    payload = dict(boot["active"]["return"]["input"])
    payload["filing_status"] = "single"
    payload["taxpayer"]["first_name"] = "Carlos"
    payload["taxpayer"]["ssn"] = "987-65-4321"
    payload["w2s"] = [
        {
            "id": "w2_sim_base",
            "owner": "taxpayer",
            "employer_name": "Acme Corp",
            "wages_box1": 55000.0,
            "fed_withheld_box2": 6000.0,
        }
    ]
    saved = api.save_and_calculate(rid, payload)
    base_agi = saved["active"]["calc_1040"]["line_11b_agi"]
    assert base_agi == 55000.0

    # 1. RAM What-If Simulations
    sim_wages = api.ask_local_assistant(rid, "¿Qué pasa si gano $5,000 más?", lang="es")
    assert sim_wages["is_simulation"] is True
    assert sim_wages["topic_id"] == "sim_wages"
    assert "$60,000.00" in " ".join(sim_wages["bullets"])
    assert "987-65-4321" not in (sim_wages["summary"] + " ".join(sim_wages["bullets"]))

    sim_ira = api.ask_local_assistant(rid, "¿Cuánto ahorro si aporto $3,000 a una IRA tradicional?", lang="es")
    assert sim_ira["is_simulation"] is True and sim_ira["topic_id"] == "sim_ira"
    assert "Beneficio neto estimado" in sim_ira["summary"]

    sim_kid = api.ask_local_assistant(rid, "¿Y si agrego 1 hijo?", lang="es")
    assert sim_kid["is_simulation"] is True and sim_kid["topic_id"] == "sim_dependent"
    assert "Beneficio neto estimado" in sim_kid["summary"]

    sim_1099 = api.ask_local_assistant(rid, "What if I add $10,000 in 1099-NEC income?", lang="en")
    assert sim_1099["is_simulation"] is True and sim_1099["topic_id"] == "sim_se_1099"
    assert "Self-Employment Breakdown" in " ".join(sim_1099["bullets"])

    sim_fs = api.ask_local_assistant(rid, "¿Qué pasa si cambio a Casado en Conjunto (MFJ)?", lang="es")
    assert sim_fs["is_simulation"] is True and sim_fs["topic_id"] == "sim_filing_status"
    assert "Beneficio neto estimado" in sim_fs["summary"]

    sim_charity = api.ask_local_assistant(rid, "¿Qué pasa si dono $1,000 a caridad?", lang="es")
    assert sim_charity["is_simulation"] is True and sim_charity["topic_id"] == "sim_charity"
    assert "Beneficio neto estimado" in sim_charity["summary"]

    sim_mort = api.ask_local_assistant(rid, "¿Qué pasa si agrego $18,000 de hipoteca?", lang="es")
    assert sim_mort["is_simulation"] is True and sim_mort["topic_id"] == "sim_mortgage"
    assert "Schedule A" in " ".join(sim_mort["bullets"])

    # Verify ZERO DB mutation after all 7 simulations!
    after_rec = db.get_return(rid)
    assert len(after_rec["input"]["w2s"]) == 1
    assert after_rec["input"]["w2s"][0]["wages_box1"] == 55000.0
    assert after_rec["input"]["filing_status"] == "single"
    assert len(after_rec["input"]["dependents"]) == 0
    assert after_rec["input"]["sch1_trad_ira_contrib_taxpayer"] == 0.0

    # 2. Multi-Turn Conversational Memory
    salt_q = api.ask_local_assistant(rid, "¿Cuál es el límite SALT en 2026?", lang="es")
    assert salt_q["topic_id"] == "sch_a_salt"
    hist = [{"role": "user", "text": "¿Cuál es el límite SALT en 2026?"}, {"role": "assistant", "topic_id": salt_q["topic_id"]}]

    salt_mfs = api.ask_local_assistant(rid, "¿y si soy casado por separado?", lang="es", history=hist)
    assert salt_mfs["topic_id"] == "sch_a_salt"
    assert "$20,200" in salt_mfs["summary"]

    salt_where = api.ask_local_assistant(rid, "¿dónde lo pongo?", lang="es", history=hist)
    assert salt_where["topic_id"] == "sch_a_salt"
    assert salt_where["action"] is not None

    salt_me = api.ask_local_assistant(rid, "¿y en mi caso?", lang="es", history=hist)
    assert salt_me["live_diagnostic"] is True

    # 3. Profile-Aware Personalization + Contextual Simulation Chip
    std_q = api.ask_local_assistant(rid, "¿Cuál es la deducción estándar en 2026?", lang="es")
    assert std_q["topic_id"] == "std_deduction"
    assert std_q.get("profile_note") and "$16,100" in std_q["profile_note"]
    assert any("Qué pasa si" in f for f in std_q.get("followups", []))

    # 4. Compound 2-Topic Synthesis
    comp_q = api.ask_local_assistant(rid, "¿Puedo reclamar el Crédito por Hijos y también EIC?", lang="es")
    assert comp_q.get("is_compound") is True
    assert "compatibles" in comp_q["summary"].lower()

    # 5. Natural greetings, curiosity ("¿cómo me ayudas a llenar la 1040?"), thanks, and non-tax off-topic guard
    greet = api.ask_local_assistant(rid, "Hola, ¿cómo estás?", lang="es")
    assert greet["topic_id"] == "welcome"
    assert "Form 1040" in greet["summary"]

    how_help = api.ask_local_assistant(rid, "¿Cómo me puedes ayudar a llenar la 1040?", lang="es")
    assert how_help["topic_id"] == "welcome"
    assert how_help["action"] and how_help["action"]["modal"] == "guide"

    thanks = api.ask_local_assistant(rid, "Muchas gracias", lang="es")
    assert thanks["topic_id"] == "welcome"

    joke = api.ask_local_assistant(rid, "Cuéntame un chiste", lang="es")
    assert joke["topic_id"] == "off_topic"
    assert "fuera del tema de impuestos" in joke["summary"].lower()

    weather = api.ask_local_assistant(rid, "What is the weather forecast today?", lang="en")
    assert weather["topic_id"] == "off_topic"
    assert "outside federal taxes" in weather["summary"].lower()

    # 5b. "¿Cómo uso la aplicación?" and bilingual TaxPrep & IRS Glossary
    use_app = api.ask_local_assistant(rid, "¿Cómo uso la aplicación?", lang="es")
    assert use_app["topic_id"] == "welcome"
    assert use_app["action"] and use_app["action"]["modal"] == "guide"
    assert len(use_app["bullets"]) >= 6

    glossary_cases = [
        ("¿Qué es un titular?", "es", "glossary_titular"),
        ("¿Qué es el EIN del empleador?", "es", "glossary_ein"),
        ("¿Qué es el PMI?", "es", "glossary_pmi_mip"),
        ("PMI", "es", "glossary_pmi_mip"),
        ("¿Qué es la W-2?", "es", "glossary_form_w2"),
        ("¿Qué es la 1095-A?", "es", "glossary_form_1095a"),
        ("What is AGI?", "en", "glossary_agi_magi"),
        ("¿Qué es el escrow?", "es", "glossary_escrow_property_tax"),
        ("¿Qué es un wash sale?", "es", "glossary_cost_basis_wash_sale"),
        ("What is a VIN?", "en", "glossary_vin"),
    ]
    for gq, glang, expected_gid in glossary_cases:
        gres = api.ask_local_assistant(rid, gq, lang=glang)
        assert gres.get("is_glossary") is True, f"Expected glossary hit for {gq!r}, got {gres.get('topic_id')}"
        assert gres["topic_id"] == expected_gid, f"For {gq!r}: expected {expected_gid}, got {gres.get('topic_id')}"

    # 5c. Digital signature vs. wet ink paper mail vs. e-file IRS rules
    for sig_q, sig_lang in (
        ("¿Debo firmar el Form 1040 en la aplicación o a mano?", "es"),
        ("Si lo firmo en la aplicación, ¿el IRS lo acepta o qué sucede?", "es"),
        ("Does the IRS accept a digital signature on paper Form 1040?", "en"),
    ):
        sres = api.ask_local_assistant(rid, sig_q, lang=sig_lang)
        assert sres["topic_id"] == "digital_signature_irs_rules", f"For {sig_q!r}: got {sres.get('topic_id')}"
        assert ("tinta" in sres["summary"].lower()) or ("wet ink" in sres["summary"].lower())

    # 5d. Third-Party Designee exact user phrasing (ES + EN)
    for des_q, des_lang in (
        ("que significa autorizar a tercero ante el IRS", "es"),
        ("¿Para qué sirve Autorizar a Tercero ante el IRS?", "es"),
        ("What does Authorize Third Party Designee mean?", "en"),
    ):
        dres = api.ask_local_assistant(rid, des_q, lang=des_lang)
        assert dres["topic_id"] in ("glossary_third_party_designee", "third_party_designee_rules"), (
            f"For {des_q!r}: got {dres.get('topic_id')}"
        )
        assert "pin" in (dres["summary"] + " " + " ".join(dres.get("bullets") or [])).lower()

    # 6. UI / CSS / i18n checks for AI, Vault exports shortcut, conditional spouse sign & designee, and PDF marquee select
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    styles_css = (UI_DIR / "styles.css").read_text(encoding="utf-8")
    i18n_js = (UI_DIR / "i18n.js").read_text(encoding="utf-8")
    assert '<body spellcheck="false">' in html
    assert 'id="btnVaultOpenExports"' in html and "btnVaultOpenExports" in app_js
    assert 'id="spouseSignBox"' in html and 'id="thirdPartyFieldsGrid"' in html
    assert 'id="floatingPdfMarquee"' in html and 'id="floatingPdfCopyChip"' in html
    assert 'id="btnPdfModeSelect"' not in html and 'id="btnPdfModePan"' in html
    assert "data:image/svg+xml" in styles_css
    sf_start = html.index('class="sidebar-footer"')
    sf_end = html.index("</aside>", sf_start)
    assert 'id="btnSidebarOpenAi"' in html[sf_start:sf_end]
    assert 'id="btnOpenGuide"' not in html[sf_start:sf_end]
    faq_start = html.index('id="faqModal"')
    faq_end = html.index('id="waiverModal"', faq_start)
    assert 'id="btnOpenGuide"' in html[faq_start:faq_end]
    assert 'id="btnFaqOpenAi"' in html[faq_start:faq_end]
    assert "btnSidebarOpenAi" in app_js
    assert "finishActiveAiTyping" in app_js
    assert "ai-typing-cursor" in app_js and ".ai-typing-cursor" in styles_css
    assert "ai-sim-badge" in app_js and ".ai-sim-badge" in styles_css
    assert "ai-glossary-badge" in app_js and ".ai-glossary-badge" in styles_css
    assert "ai-profile-note" in app_js and ".ai-profile-note" in styles_css
    assert "ai-copy-btn" in app_js and ".ai-copy-btn" in styles_css
    assert "toolsAiSimBadge" in i18n_js and "toolsAiGlossaryBadge" in i18n_js and "toolsAiCopyBtn" in i18n_js
    db.close()


def test_pdf_word_extraction_preserves_proportional_spaces():
    """Verify pypdfium2 word extraction splits words separated by proportional font gaps without explicit space chars."""
    import io
    from reportlab.pdfgen import canvas as rl_canvas
    from app.pdf.pdf_utils import render_pdf_page_png_and_boxes

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(612, 792))
    c.setFont("Helvetica", 10)
    # Draw "Walmart" and "Associate," separated by a realistic ~2.8pt gap (no space char)
    c.drawString(50, 700, "Walmart")
    w_walmart = c.stringWidth("Walmart", "Helvetica", 10)
    c.drawString(50 + w_walmart + 2.8, 700, "Associate,")
    w_assoc = c.stringWidth("Associate,", "Helvetica", 10)
    c.drawString(50 + w_walmart + 2.8 + w_assoc + 2.8, 700, "Inc.")
    c.save()

    _, _, _, boxes = render_pdf_page_png_and_boxes(buf.getvalue(), page_index=0, scale=1.5)
    tokens = [b[5] for b in boxes]
    assert tokens == ["Walmart", "Associate,", "Inc."], f"Unexpected tokens: {tokens}"


def test_drag_and_drop_vault_and_textodocx_apis(tmp_path: Path, monkeypatch):
    """Verify dragging & dropping .pdf and .docx into Vault (AES-256 encrypted + auto-convert)
    and dropping .docx directly into TextoDocx."""
    import base64
    import io
    from reportlab.pdfgen import canvas as rl_canvas
    from app.pdf.textodocx_export import generate_textodocx_docx
    from app.storage.crypto import VAULT_MAGIC

    data_dir = tmp_path / "dnd_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(data_dir))
    db = TaxDatabase(data_dir / "taxprep.db")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    # 1. Drop a real PDF into Vault -> stored encrypted with VAULT_MAGIC
    pdf_buf = io.BytesIO()
    c = rl_canvas.Canvas(pdf_buf, pagesize=(612, 792))
    c.drawString(72, 720, "Form W-2 Wage and Tax Statement 2026")
    c.save()
    pdf_b64 = base64.b64encode(pdf_buf.getvalue()).decode("ascii")
    res_pdf = api.attach_dropped_vault_file(rid, "my_w2_2026.pdf", pdf_b64)
    assert res_pdf["ok"] is True
    assert res_pdf["kind"] == "pdf"
    assert len(res_pdf["documents"]) == 1
    stored_pdf = Path(res_pdf["documents"][0]["stored_path"])
    assert stored_pdf.read_bytes().startswith(VAULT_MAGIC)

    # 2. Drop a real .docx into Vault -> auto-converted to US Letter PDF and stored encrypted
    sample_doc = {
        "title": "Carta_IRS_2026",
        "lang": "es",
        "fontFamily": "Arial",
        "fontSize": 11,
        "blocks": [
            {"id": "b1", "type": "h1", "content": "Carta de Explicación IRS"},
            {"id": "b2", "type": "paragraph", "content": "Adjunto comprobante de retención 2026."},
        ],
    }
    docx_path = tmp_path / "Carta_IRS_2026.docx"
    generate_textodocx_docx(sample_doc, docx_path)
    docx_b64 = base64.b64encode(docx_path.read_bytes()).decode("ascii")

    res_docx_vault = api.attach_dropped_vault_file(rid, "Carta_IRS_2026.docx", docx_b64)
    assert res_docx_vault["ok"] is True
    assert res_docx_vault["kind"] == "docx_converted"
    assert res_docx_vault["filename"] == "Carta_IRS_2026.pdf"
    assert len(res_docx_vault["documents"]) == 2
    docx_vault_rec = next(d for d in res_docx_vault["documents"] if d["doc_type"] == "TEXTODOCX")
    assert Path(docx_vault_rec["stored_path"]).read_bytes().startswith(VAULT_MAGIC)

    # 3. Drop unsupported file into Vault -> rejected cleanly
    bad_res = api.attach_dropped_vault_file(rid, "notes.txt", base64.b64encode(b"hello").decode("ascii"))
    assert bad_res["ok"] is False
    assert bad_res["error"] == "unsupported_type"

    # 4. Drop .docx directly into TextoDocx -> parsed cleanly into editable document model
    tdx_res = api.open_textodocx_dropped_docx("Carta_IRS_2026.docx", docx_b64)
    assert tdx_res["ok"] is True
    assert tdx_res["filename"] == "Carta_IRS_2026.docx"
    combined_txt = " ".join(str(b.get("content") or "") for b in tdx_res["doc"]["blocks"])
    assert "Carta de Explicación IRS" in combined_txt
    assert "comprobante de retención" in combined_txt

    # 5. Guard: every pywebview create_file_dialog filter in app/main.py must pass parse_file_type
    import re
    import webview.util

    main_src = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
    all_filters = re.findall(r'"([^"]*\(\*\.[^"]*\))"', main_src)
    assert len(all_filters) >= 5
    for flt in all_filters:
        desc, exts = webview.util.parse_file_type(flt)
        assert desc and exts
    db.close()


def test_w4_2026_planner_ui_api_and_playwright_audit(tmp_path: Path, monkeypatch):
    """Verify upgraded 2026 Form W-4 Planner API preview (primary + secondary) and live Playwright visual audit."""
    import pytest

    root = Path(__file__).resolve().parent.parent
    browsers_dir = root / ".venv" / "ms-playwright"
    if not browsers_dir.exists():
        pytest.skip("Project-local Playwright Chromium (.venv/ms-playwright) not installed.")
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(browsers_dir))
    from playwright.sync_api import sync_playwright

    data_dir = tmp_path / "w4_ui_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TAXPREP_DATA_DIR", str(data_dir))
    db = TaxDatabase(data_dir / "taxprep.db")
    db.set_setting("terms_accepted", "true")
    db.set_setting("terms_accepted_at", "2026-12-26 12:00 UTC")
    db.set_setting("language", "es")
    db.set_setting("theme", "dark")
    api = TaxPrepApi(db=db)
    boot = api.bootstrap()
    rid = boot["active"]["return"]["id"]

    inp = boot["active"]["return"]["input"]
    inp["filing_status"] = "mfj"
    inp["w4_pay_periods_per_year"] = 26
    inp["w4_remaining_pay_periods"] = 12
    inp["w4_gross_pay_per_period"] = 3_200.0
    inp["w4_pretax_deductions_per_period"] = 250.0
    inp["w4_ytd_fed_withheld"] = 2_400.0
    inp["w4_job2_annual_wages"] = 45_000.0
    inp["w4_step2_mode"] = "2b_worksheet"
    inp["dependents"] = [
        {"first_name": "Sofia", "ssn": "999-88-7777", "dob": "2010-09-26", "has_valid_ssn": True, "qualifies_ctc": True, "is_us_citizen_national_resident": True}
    ]
    api.save_and_calculate(rid, inp)
    full_boot = api.bootstrap()
    w4 = full_boot["active"]["calc_w4"]
    assert w4["step3_qualifying_children_credit"] == 2_200.0
    assert w4["step2_extra_per_period"] > 0.0
    assert w4["projected_annual_tax"] > 0.0

    # Both primary and secondary W-4 previews must render cleanly in RAM
    prev1 = api.preview_form_pdf_page(rid, "w4", page_index=0, zoom=1.2)
    prev2 = api.preview_form_pdf_page(rid, "w4_secondary", page_index=0, zoom=1.2)
    assert prev1["ok"] is True and prev1["data_url"].startswith("data:image/png;base64,")
    assert prev2["ok"] is True and prev2["data_url"].startswith("data:image/png;base64,")

    # Playwright live DOM & visual layout check (Dark + Light, zero console/page errors, zero horizontal overflow)
    import http.server
    import json
    import socketserver
    import threading

    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(UI_DIR), **kwargs)

        def log_message(self, format, *args):
            pass

    httpd = socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler)
    port = httpd.server_address[1]
    srv_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    srv_thread.start()

    try:
        boot_json = json.dumps(full_boot)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1360, "height": 880})
            errors: list[str] = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

            def _py_save_calc(ret_id: str, payload: dict):
                return api.save_and_calculate(ret_id, payload)

            page.expose_function("__py_save_calc", _py_save_calc)
            page.add_init_script(f"""
                window.__BOOT = {boot_json};
                window.pywebview = {{
                    api: new Proxy({{}}, {{
                        get: (_t, prop) => async (...args) => {{
                            if (prop === 'bootstrap') return window.__BOOT;
                            if (prop === 'save_and_calculate') {{
                                const updated = await window.__py_save_calc(args[0], args[1]);
                                window.__BOOT.active = updated;
                                return updated;
                            }}
                            if (prop === 'set_theme') return {{ theme: args[0] }};
                            if (prop === 'set_language') return {{ language: args[0] }};
                            return {{ ok: true }};
                        }}
                    }})
                }};
                window.dispatchEvent(new Event('pywebviewready'));
            """)

            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded")
            page.evaluate("window.dispatchEvent(new Event('pywebviewready'))")
            page.wait_for_selector("#btnOpenTools", timeout=8000)

            # Open Tools -> Planner Modal
            page.click("#btnOpenTools")
            page.click("#btnMenuOpenPlanner")
            page.wait_for_selector("#plannerModal:not(.hidden)", timeout=5000)

            # Verify upgraded W-4 sections, Clear button, origin badges, quick YTD bar, Pub. 15-T projection, 15-line worksheet & disclaimer
            assert page.locator("#btnResetW4").is_visible()
            assert page.locator("#w4PayPeriodsSelect").is_visible()
            assert page.locator("#w4RemainingPeriodsInput").is_visible()
            assert page.locator("#w4RemPeriodsHint").is_visible()
            assert page.locator("#w4GrossOriginBadge").is_visible()
            assert page.locator("#w4PretaxOriginBadge").is_visible()
            assert page.locator("#btnW4QuickFullYear").is_visible()
            assert page.locator("#btnW4QuickYearClosed").is_visible()
            assert page.locator("#w4Step2ModeSelect").is_visible()
            assert page.locator("#w4Step2ModeSelect").input_value() in ("auto", "none", "2a_estimator", "2b_worksheet", "2c_checkbox")
            assert page.locator("#btnExportW4Secondary").is_visible()
            assert "$2,200" in page.locator("#w4Step3SummaryStrip").inner_text()
            assert "1040" in page.locator("#w4Step3OriginBadge").inner_text()
            age_notice_txt = page.locator("#w4Step3AgeNotice").inner_text()
            assert "16" in age_notice_txt and "2027" in age_notice_txt
            assert "999-88-7777" not in age_notice_txt
            assert "15-T" in page.locator("#w4ProjectionBox").inner_text()
            assert "1392" in page.locator("#w4DisclaimerBox").inner_text()

            # Verify Form 1040-ES card upgrades: Clear button, Not entered badge, Line 11c tooltip, withholding vs net balance, date badges, $0 PDF note
            assert page.locator("#btnResetEs").is_visible()
            assert "No capturado" in page.locator("#esPriorTaxBadge").inner_text()
            es_txt = page.locator("#esVouchersBox").inner_text()
            assert "Línea 13" in es_txt and "Línea 14b" in es_txt
            assert "90%" in es_txt
            assert page.locator("#esVouchersBox .es-inline-tip").count() == 1
            assert "Tax Table" in (page.locator("#esVouchersBox .es-inline-tip").get_attribute("title") or "")
            assert page.locator("#esVouchersBox .es-voucher-row").count() == 4
            assert page.locator("#esZeroPdfNote").is_visible()

            # Verify Form 4868 upgrades: $0 note, remaining unpaid, Line 8 & Line 9 deadlines, and Clear button
            assert page.locator("#btnReset4868").is_visible()
            assert page.locator("#f4868ZeroPdfNote").is_visible()
            assert "Saldo Remanente sin Pagar" in page.locator("#f4868SummaryBox").inner_text()

            page.check('input[data-bind-check="f4868_out_of_country"]')
            page.wait_for_function("() => document.getElementById('f4868SummaryBox').innerText.includes('15 jun 2027')")
            f48_l8_txt = page.locator("#f4868SummaryBox").inner_text()
            assert "15 jun 2027" in f48_l8_txt and "15 oct 2027" in f48_l8_txt

            page.check('input[data-bind-check="f4868_form_1040nr_no_withholding"]')
            page.wait_for_function("() => document.getElementById('f4868SummaryBox').innerText.includes('15 dic 2027')")
            f48_l9_txt = page.locator("#f4868SummaryBox").inner_text()
            assert "15 jun 2027" in f48_l9_txt and "15 dic 2027" in f48_l9_txt

            page.click("#btnReset4868")
            page.wait_for_function("() => document.getElementById('f4868SummaryBox').innerText.includes('15 abr 2027')")
            assert not page.is_checked('input[data-bind-check="f4868_out_of_country"]')
            assert not page.is_checked('input[data-bind-check="f4868_form_1040nr_no_withholding"]')

            # Verify Form 9465 upgrades (Option A 2-col): $0 OPA label (NO false '>$50k'), >72mo alert + 1-click Apply, Direct Debit >$25k, Clear button
            assert page.locator("#btnReset9465").is_visible()
            assert page.locator("#f9465ZeroPdfNote").is_visible()
            f94_zero_txt = page.locator("#f9465SummaryBox").inner_text()
            assert "No aplica (saldo $0" in f94_zero_txt
            assert ">$50k" not in f94_zero_txt

            page.fill('input[data-bind-num="f9465_additional_balances_line6"]', "30000")
            page.fill('input[data-bind-num="f9465_monthly_payment_line10"]', "100")
            page.fill('input[data-bind="f9465_routing_12a"]', "12345")
            page.wait_for_function("() => document.getElementById('f9465AlertsBox').innerText.includes('72 meses')")
            f94_alerts_txt = page.locator("#f9465AlertsBox").inner_text()
            assert "72 meses" in f94_alerts_txt
            assert "$25,000" in f94_alerts_txt
            assert "9 dígitos" in f94_alerts_txt

            page.click("#btnApply9465Min72")
            page.wait_for_function("() => !document.getElementById('f9465AlertsBox').innerText.includes('72 meses')")

            page.click("#btnReset9465")
            page.wait_for_function("() => document.getElementById('f9465SummaryBox').innerText.includes('No aplica (saldo $0')")
            assert "$2,200" in page.locator("#w4Step3SummaryStrip").inner_text()  # Form 1040 profile untouched

            # Expand 15-line Step 4(b) Deductions Worksheet
            page.click("#w4DeductionsDetails summary")
            assert page.locator("#w4Worksheet15Box .w4-ws-row").count() >= 10

            # Check Dark & Light zero horizontal overflow + high-contrast Step 2 select text vs background
            for theme in ("dark", "light"):
                page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")
                overflow = page.evaluate("""() => {
                    const el = document.querySelector('#plannerModal .planner-modal-body');
                    return el ? (el.scrollWidth - el.clientWidth) : 0;
                }""")
                assert overflow <= 2, f"Unexpected horizontal overflow ({overflow}px) in W-4 Planner ({theme})"
                sel_colors = page.evaluate("""() => {
                    const s = document.getElementById('w4Step2ModeSelect');
                    const cs = getComputedStyle(s);
                    return { color: cs.color, bg: cs.backgroundColor, val: s.value, bgRepeat: cs.backgroundRepeat };
                }""")
                assert sel_colors["val"] != "", f"Step 2 select empty in {theme}"
                assert sel_colors["color"] != sel_colors["bg"], f"Step 2 select unreadable contrast in {theme}"
                assert sel_colors["bgRepeat"] == "no-repeat", f"Step 2 select chevron tiled in {theme}: {sel_colors['bgRepeat']}"

            assert errors == [], f"Console/page errors in W-4 Planner: {errors}"
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        db.close()
