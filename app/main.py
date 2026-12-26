"""Desktop host and pywebview JS-Python API for 2026 U.S. Federal Tax Prep."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import webbrowser
import zipfile
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import webview
from PIL import Image
from reportlab.pdfgen import canvas as rl_canvas

from app.config import (
    APP_COPYRIGHT,
    APP_NAME,
    APP_PUBLISHER,
    APP_RELEASE_DATE,
    APP_RELEASE_NOTES_EN,
    APP_RELEASE_NOTES_ES,
    APP_VERSION,
    DATA_DIR,
    MICROSOFT_STORE_URL,
    UI_DIR,
    get_app_data_dir,
    get_exports_dir,
    get_vault_dir,
)
from app.documents.parser import SUPPORTED_DOC_TYPES, classify_pdf_type_fast, parse_tax_document
from app.documents.vault import (
    _safe_filename,
    delete_vault_file,
    migrate_vault_file_to_encrypted,
    read_vault_file_bytes,
    store_file_in_vault,
    write_vault_file_bytes,
)
from app.engine import (
    calculate_1040es,
    calculate_4868,
    calculate_9465,
    calculate_return,
    calculate_w4,
    get_supported_tax_years,
    get_tax_rules,
)
from app.engine.models import (
    FilingStatus,
    Form1095AEntry,
    Form1098MortgageEntry,
    Form1099BEntry,
    Form1099DivEntry,
    Form1099IntEntry,
    Form1099NecMiscKEntry,
    Form1099REntry,
    TaxReturnInput,
    VehicleLoanEntry,
    W2Entry,
)
from app.assistant import ask_tax_assistant, get_assistant_meta, get_assistant_suggestions
from app.pdf.filler import FormKind, generate_all_packet_pdf, generate_form_pdf, generate_form_pdf_bytes
from app.pdf.pdf_utils import render_pdf_page_png_and_boxes
from app.pdf.textodocx_export import (
    check_textodocx_spelling,
    count_document_words,
    generate_textodocx_docx,
    generate_textodocx_pdf,
    generate_textodocx_pdf_bytes,
    import_textodocx_docx,
    import_textodocx_pdf,
    render_textodocx_pdf_bytes_page,
    render_textodocx_pdf_page,
)
from app.pdf.waiver import generate_waiver_pdf
from app.storage.crypto import get_crypto
from app.storage.db import TaxDatabase


@lru_cache(maxsize=1)
def _load_terms_text() -> str:
    p = DATA_DIR / "EULA_bilingual.txt"
    if not p.exists():
        alt = p.parent.parent / "build" / "EULA_bilingual.txt"
        p = alt if alt.exists() else p
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


@lru_cache(maxsize=24)
def _render_preview_png(
    path_str: str,
    mtime_ns: int,
    page_index: int,
    zoom_pct: int,
    key_dir_str: str = "",
) -> tuple[int, int, str, list[tuple[float, float, float, float, float, str]]]:
    """Render a cached PNG data URL and normalized selectable text boxes for a Vault file."""
    _ = mtime_ns  # Cache bust when file on disk changes
    p = Path(path_str)
    ext = p.suffix.lower()
    crypto = get_crypto(Path(key_dir_str)) if key_dir_str else None
    raw = read_vault_file_bytes(p, crypto=crypto)
    if ext == ".pdf":
        scale = max(0.6, min(3.0, zoom_pct / 100.0))
        page_count, safe_idx, png_bytes, text_boxes = render_pdf_page_png_and_boxes(
            raw, page_index=page_index, scale=scale
        )
        return page_count, safe_idx, "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"), text_boxes

    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".bmp": "image/bmp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(ext, "image/png")
    if ext in {".tif", ".tiff", ".bmp"}:
        with Image.open(io.BytesIO(raw)) as im:
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
            png_bytes = buf.getvalue()
        return 1, 0, "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"), []
    return 1, 0, f"data:{mime};base64," + base64.b64encode(raw).decode("ascii"), []


def _hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    parts = (stored_hash or "").split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iters = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except (ValueError, TypeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(dk, expected)


class TaxPrepApi:
    """Thread-safe local bridge exposed to the pywebview frontend."""

    def __init__(self, db: Optional[TaxDatabase] = None) -> None:
        self.db = db or TaxDatabase()
        self._window: Optional[webview.Window] = None
        self._unlocked: bool = False
        self._failed_logins: int = 0
        self._form_preview_cache: dict[str, Any] = {}
        self._tdx_preview_cache: dict[str, bytes] = {}
        self._login_cooldown_until: float = 0.0
        self._ingest_installer_seed()
        self._migrate_legacy_vault_files()

    def _migrate_legacy_vault_files(self) -> None:
        """Encrypt any existing legacy plaintext Vault files on disk in place."""
        try:
            for ret in self.db.list_returns():
                for doc in self.db.list_documents(ret["id"]):
                    sp = doc.get("stored_path")
                    if sp:
                        try:
                            migrate_vault_file_to_encrypted(sp, crypto=self.db.crypto)
                        except OSError:
                            pass
        except Exception:
            pass

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _is_auth_enabled(self) -> bool:
        return (
            self.db.get_setting("auth_enabled", "false") == "true"
            and bool(self.db.get_setting("auth_username", "").strip())
            and bool(self.db.get_setting("auth_password_hash", "").strip())
        )

    def _require_unlocked(self) -> None:
        if self._is_auth_enabled() and not self._unlocked:
            raise PermissionError("Application is locked. Please sign in first.")

    def _ingest_installer_seed(self) -> None:
        seed_path = self.db.db_path.parent / "installer_seed.json"
        if not seed_path.exists():
            return
        try:
            raw = seed_path.read_text(encoding="utf-8-sig")
            seed = json.loads(raw)
            if not isinstance(seed, dict):
                return
            first_init = self.db.get_setting("installer_initialized", "") == ""
            if first_init:
                theme_val = str(seed.get("theme", "")).lower()
                if theme_val in ("light", "dark") and self.db.get_setting("theme", "") == "":
                    self.db.set_setting("theme", theme_val)
                lang_val = str(seed.get("language", "")).lower()
                if lang_val in ("en", "es"):
                    self.db.set_setting("language", lang_val)
                self.db.set_setting("terms_accepted", "true")
                if not self.db.get_setting("terms_accepted_at", ""):
                    self.db.set_setting("terms_accepted_at", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
                self.db.set_setting("terms_accepted_version", APP_VERSION)
                self.db.set_setting("installer_initialized", "1")
            # Only initialize user/password if NO account exists yet (preserve existing credentials on updates)
            if not self.db.get_setting("auth_password_hash", "").strip():
                uname = str(seed.get("username", "") or "").strip()
                pw = str(seed.get("password", "") or "")
                if uname and len(pw) >= 4:
                    self.db.set_setting("auth_username", uname)
                    self.db.set_setting("auth_password_hash", _hash_password(pw))
                    self.db.set_setting("auth_enabled", "true")
        except (OSError, ValueError, TypeError):
            pass
        finally:
            try:
                seed_path.unlink(missing_ok=True)
            except OSError:
                pass

    # --- Internal calculation bundle ---
    def _compute_bundle(
        self,
        return_record: dict[str, Any],
        parsed_input: Optional[TaxReturnInput] = None,
    ) -> dict[str, Any]:
        inp = parsed_input if parsed_input is not None else TaxReturnInput.from_dict(return_record["input"])
        normalized_record = dict(return_record)
        normalized_record["input"] = {**inp.to_dict(), **(return_record.get("input") or {})}
        res_1040 = calculate_return(inp)
        res_w4 = calculate_w4(inp)
        res_1040es = calculate_1040es(inp, res_1040)
        res_4868 = calculate_4868(inp, res_1040)
        res_9465 = calculate_9465(inp, res_1040)
        docs = self.db.list_documents(return_record["id"])
        tools_data = self.db.get_profile_tools(return_record["id"])
        return {
            "return": normalized_record,
            "calc_1040": res_1040.to_dict(),
            "calc_w4": res_w4.to_dict(),
            "calc_1040es": res_1040es.to_dict(),
            "calc_4868": res_4868.to_dict(),
            "calc_9465": res_9465.to_dict(),
            "documents": docs,
            "tools_data": tools_data,
        }

    # --- App lifecycle & preferences ---
    def bootstrap(self) -> dict[str, Any]:
        self._ingest_installer_seed()
        supported_years = get_supported_tax_years()
        tax_year_meta = []
        for yr in supported_years:
            rules = get_tax_rules(yr)
            tax_year_meta.append({
                "tax_year": yr,
                "is_provisional": bool(rules.get("is_provisional", False)),
                "status_note_en": rules.get("status_note_en", ""),
                "status_note_es": rules.get("status_note_es", ""),
            })
        auth_enabled = self._is_auth_enabled()
        auth_username = self.db.get_setting("auth_username", "") if auth_enabled else ""
        terms_accepted = self.db.get_setting("terms_accepted", "") == "true"
        terms_accepted_at = self.db.get_setting("terms_accepted_at", "")
        if not terms_accepted and self.db.get_setting("installer_initialized", "") == "1":
            terms_accepted = True
            self.db.set_setting("terms_accepted", "true")
            if not terms_accepted_at:
                terms_accepted_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                self.db.set_setting("terms_accepted_at", terms_accepted_at)
        base_meta: dict[str, Any] = {
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "app_release_date": APP_RELEASE_DATE,
            "app_release_notes_en": APP_RELEASE_NOTES_EN,
            "app_release_notes_es": APP_RELEASE_NOTES_ES,
            "store_url": MICROSOFT_STORE_URL,
            "app_publisher": APP_PUBLISHER,
            "app_copyright": APP_COPYRIGHT,
            "language": self.db.get_setting("language", "en"),
            "theme": self.db.get_setting("theme", "light"),
            "terms_accepted": terms_accepted,
            "terms_accepted_at": terms_accepted_at,
            "terms_text": _load_terms_text() if not terms_accepted else "",
            "auth_enabled": auth_enabled,
            "auth_username": auth_username,
            "encryption_active": True,
            "encryption_algorithm": "AES-256-GCM + Windows DPAPI",
            "supported_tax_years": supported_years,
            "tax_year_meta": tax_year_meta,
            "exports_dir": str(get_exports_dir()),
        }
        if auth_enabled and not self._unlocked:
            base_meta["locked"] = True
            return base_meta

        self._unlocked = True
        active = self.db.ensure_default_return()
        base_meta["locked"] = False
        base_meta["returns"] = self.db.list_returns()
        base_meta["active"] = self._compute_bundle(active)
        return base_meta

    def login(self, username: str, password: str) -> dict[str, Any]:
        if not self._is_auth_enabled():
            self._unlocked = True
            self._failed_logins = 0
            self._login_cooldown_until = 0.0
            return {"ok": True, "bundle": self.bootstrap()}
        now = time.monotonic()
        if now < self._login_cooldown_until:
            retry_after = max(1, int(self._login_cooldown_until - now + 0.99))
            return {"ok": False, "error": "too_many_attempts", "retry_after": retry_after}
        expected_user = self.db.get_setting("auth_username", "").strip().lower()
        stored_hash = self.db.get_setting("auth_password_hash", "")
        ok = bool(
            (username or "").strip().lower() == expected_user
            and _verify_password(password or "", stored_hash)
        )
        if not ok:
            self._failed_logins += 1
            if self._failed_logins >= 5:
                self._login_cooldown_until = time.monotonic() + 15.0
                return {"ok": False, "error": "too_many_attempts", "retry_after": 15}
            return {"ok": False, "error": "invalid_credentials"}
        self._failed_logins = 0
        self._login_cooldown_until = 0.0
        self._unlocked = True
        return {"ok": True, "bundle": self.bootstrap()}

    def lock_session(self) -> dict[str, Any]:
        if not self._is_auth_enabled():
            return {"locked": False, "auth_enabled": False}
        self._unlocked = False
        self._form_preview_cache.clear()
        self._tdx_preview_cache.clear()
        return {"locked": True, "auth_enabled": True}

    def configure_auth(
        self,
        new_username: str,
        new_password: str,
        current_password: str = "",
    ) -> dict[str, Any]:
        self._require_unlocked()
        clean_user = (new_username or "").strip()
        if not clean_user:
            return {"ok": False, "error": "empty_username"}
        if len(new_password or "") < 4:
            return {"ok": False, "error": "weak_password"}
        if self._is_auth_enabled():
            stored_hash = self.db.get_setting("auth_password_hash", "")
            if not _verify_password(current_password or "", stored_hash):
                return {"ok": False, "error": "invalid_current_password"}
        self.db.set_setting("auth_username", clean_user)
        self.db.set_setting("auth_password_hash", _hash_password(new_password))
        self.db.set_setting("auth_enabled", "true")
        self._unlocked = True
        return {"ok": True, "auth_enabled": True, "auth_username": clean_user}

    def disable_auth(self, current_password: str) -> dict[str, Any]:
        self._require_unlocked()
        if self._is_auth_enabled():
            stored_hash = self.db.get_setting("auth_password_hash", "")
            if not _verify_password(current_password or "", stored_hash):
                return {"ok": False, "error": "invalid_current_password"}
        self.db.set_setting("auth_enabled", "false")
        self.db.set_setting("auth_username", "")
        self.db.set_setting("auth_password_hash", "")
        self._unlocked = True
        return {"ok": True, "auth_enabled": False, "auth_username": ""}

    def get_terms_and_conditions(self) -> dict[str, Any]:
        return {
            "text": _load_terms_text(),
            "accepted": self.db.get_setting("terms_accepted", "") == "true",
            "accepted_at": self.db.get_setting("terms_accepted_at", ""),
        }

    def accept_terms_and_conditions(self) -> dict[str, Any]:
        """Record one-time user acceptance of bilingual EULA & Disclaimer (Store/first-run)."""
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self.db.set_setting("terms_accepted", "true")
        self.db.set_setting("terms_accepted_at", now_utc)
        self.db.set_setting("terms_accepted_version", APP_VERSION)
        return {
            "accepted": True,
            "terms_accepted_at": now_utc,
            "terms_accepted_version": APP_VERSION,
        }

    def decline_terms_and_exit(self) -> dict[str, Any]:
        """Close the desktop window if the user declines Terms & Conditions on first run."""
        if self._window:
            try:
                self._window.destroy()
            except Exception:
                pass
        return {"declined": True}

    def set_language(self, lang: str) -> dict[str, str]:
        clean = "es" if str(lang).lower().startswith("es") else "en"
        self.db.set_setting("language", clean)
        return {"language": clean}

    def set_theme(self, theme: str) -> dict[str, str]:
        clean = "dark" if str(theme).lower() == "dark" else "light"
        self.db.set_setting("theme", clean)
        return {"theme": clean}

    # --- Profile & Return CRUD ---
    def list_returns(self) -> list[dict[str, Any]]:
        self._require_unlocked()
        return self.db.list_returns()

    def create_return(
        self,
        profile_name: str = "New 2026 Return",
        filing_status: str = "single",
        tax_year: int = 2026,
    ) -> dict[str, Any]:
        self._require_unlocked()
        try:
            fs = FilingStatus(str(filing_status).lower())
        except ValueError:
            fs = FilingStatus.SINGLE
        try:
            yr = int(tax_year)
        except (TypeError, ValueError):
            yr = 2026
        default_name = f"New {yr} Return"
        rec = self.db.create_return(
            TaxReturnInput(
                profile_name=(profile_name or default_name).strip(),
                filing_status=fs,
                tax_year=yr,
            )
        )
        return {
            "returns": self.db.list_returns(),
            "active": self._compute_bundle(rec),
        }

    def select_return(self, return_id: str) -> dict[str, Any]:
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError(f"Return not found: {return_id}")
        return {"active": self._compute_bundle(rec)}

    def delete_return(self, return_id: str) -> dict[str, Any]:
        self._require_unlocked()
        for d in self.db.list_documents(return_id):
            delete_vault_file(d["stored_path"])
        shutil.rmtree(get_vault_dir() / _safe_filename(return_id), ignore_errors=True)
        self.db.delete_return(return_id)
        active = self.db.ensure_default_return()
        return {
            "returns": self.db.list_returns(),
            "active": self._compute_bundle(active),
        }

    def save_tool_state(self, return_id: str, tool_key: str, payload: Any) -> dict[str, Any]:
        """Encrypt and persist per-profile tool state (notes, textodocx, adder, pending) in SQLite."""
        self._require_unlocked()
        clean_key = str(tool_key or "").strip().lower()
        if clean_key not in {"notes", "adder", "pending", "textodocx"}:
            raise ValueError(f"Unsupported tool key: {tool_key}")
        if not self.db.get_return(return_id):
            raise KeyError(f"Return not found: {return_id}")
        self.db.save_profile_tool(return_id, clean_key, payload)
        return {"ok": True}

    def delete_tool_state(self, return_id: str, tool_key: str) -> dict[str, Any]:
        """Remove a specific tool's encrypted state from the active profile."""
        self._require_unlocked()
        clean_key = str(tool_key or "").strip().lower()
        if clean_key not in {"notes", "adder", "pending", "textodocx"}:
            raise ValueError(f"Unsupported tool key: {tool_key}")
        self.db.delete_profile_tool(return_id, clean_key)
        return {"ok": True}

    def save_and_calculate(self, return_id: str, input_dict: dict[str, Any]) -> dict[str, Any]:
        self._require_unlocked()
        model = TaxReturnInput.from_dict(input_dict)
        rec = self.db.save_return_model(return_id, model)
        return {
            "returns": self.db.list_returns(),
            "active": self._compute_bundle(rec, parsed_input=model),
        }

    # --- Document Vault & Offline Auto-Extract ---
    def attach_document_from_path(
        self,
        return_id: str,
        file_path: str,
        hint_type: str = "AUTO",
        mode: str = "scan",
    ) -> dict[str, Any]:
        self._require_unlocked()
        src = Path(file_path)
        clean_mode = "reference" if str(mode).lower() == "reference" else "scan"
        if clean_mode == "reference" and src.suffix.lower() != ".pdf":
            raise ValueError("Reference attachment only accepts .pdf files.")
        stored = store_file_in_vault(src, return_id, crypto=self.db.crypto)
        hint = None if (not hint_type or hint_type.upper() == "AUTO") else hint_type.upper()
        if clean_mode == "reference":
            doc_type = classify_pdf_type_fast(src, hint_type=hint)
            rec = self.db.add_document_record(
                doc_id=stored.file_id,
                return_id=return_id,
                doc_type=doc_type,
                original_filename=stored.original_filename,
                stored_path=stored.stored_path,
                mime_type=stored.mime_type,
                size_bytes=stored.size_bytes,
                sha256=stored.sha256,
                parse_status="manual_reference",
                extracted_fields={},
            )
            return {
                "document": rec,
                "parsed": {
                    "detected_type": doc_type,
                    "parse_status": "manual_reference",
                    "confidence": 0.0,
                    "raw_text_preview": "",
                    "extracted_fields": {},
                    "notes": ["Attached as manual reference PDF (no auto-scan)."],
                },
                "documents": self.db.list_documents(return_id),
            }

        parsed = parse_tax_document(src, hint_type=hint)
        rec = self.db.add_document_record(
            doc_id=stored.file_id,
            return_id=return_id,
            doc_type=parsed.detected_type,
            original_filename=stored.original_filename,
            stored_path=stored.stored_path,
            mime_type=stored.mime_type,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            parse_status=parsed.parse_status,
            extracted_fields=parsed.extracted_fields,
        )
        return {
            "document": rec,
            "parsed": parsed.to_dict(),
            "documents": self.db.list_documents(return_id),
        }

    def pick_and_attach_document(
        self,
        return_id: str,
        hint_type: str = "AUTO",
        mode: str = "scan",
    ) -> dict[str, Any]:
        self._require_unlocked()
        if not self._window:
            raise RuntimeError("Window not initialized")
        clean_mode = "reference" if str(mode).lower() == "reference" else "scan"
        if clean_mode == "reference":
            file_types = (
                "PDF and DOCX Documents (*.pdf;*.docx)",
                "PDF Documents (*.pdf)",
                "OpenXML Documents (*.docx)",
            )
        else:
            file_types = (
                "Tax Documents (*.pdf;*.docx;*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp)",
                "All files (*.*)",
            )
        selection = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=file_types,
        )
        if not selection:
            return {"cancelled": True, "mode": clean_mode, "documents": self.db.list_documents(return_id)}

        attached = []
        docx_count = 0
        for fpath in selection:
            p = Path(str(fpath))
            if p.suffix.lower() == ".docx":
                doc_model = import_textodocx_docx(p)
                if not str(doc_model.get("title") or "").strip():
                    doc_model["title"] = p.stem
                out_name = f"{p.stem}.pdf"
                with tempfile.TemporaryDirectory() as tmp_dir:
                    tmp_pdf = Path(tmp_dir) / out_name
                    generate_textodocx_pdf(doc_model, tmp_pdf)
                    doc_rec = self._store_generated_pdf_in_vault(
                        return_id, tmp_pdf, out_name, doc_type="TEXTODOCX", parse_status="manual_reference"
                    )
                attached.append({"kind": "docx_converted", "document": doc_rec})
                docx_count += 1
            else:
                attached.append(self.attach_document_from_path(return_id, str(fpath), hint_type, mode=clean_mode))
        return {
            "cancelled": False,
            "mode": clean_mode,
            "attached": attached,
            "docx_count": docx_count,
            "documents": self.db.list_documents(return_id),
        }

    def attach_dropped_vault_file(
        self,
        return_id: str,
        filename: str,
        data_b64: str,
    ) -> dict[str, Any]:
        """Attach a dragged-and-dropped .pdf or .docx file into the active profile's encrypted Vault.

        - .pdf files are encrypted with AES-256-GCM and auto-detected across all 20 supported IRS forms.
        - .docx files are automatically converted to a clean US Letter PDF and stored encrypted in Vault.
        """
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")

        raw_name = Path(str(filename or "document.pdf")).name
        safe_name = "".join(c if c.isalnum() or c in " .-_()" else "_" for c in raw_name).strip() or "document.pdf"
        ext = Path(safe_name).suffix.lower()
        if ext not in (".pdf", ".docx"):
            return {
                "ok": False,
                "error": "unsupported_type",
                "filename": safe_name,
                "documents": self.db.list_documents(return_id),
            }

        b64_payload = str(data_b64 or "").strip()
        if "," in b64_payload and b64_payload.lower().startswith("data:"):
            b64_payload = b64_payload.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(b64_payload, validate=False)
        except Exception:
            return {"ok": False, "error": "invalid_data", "filename": safe_name}

        if not raw_bytes or len(raw_bytes) > 45 * 1024 * 1024:
            return {"ok": False, "error": "invalid_size", "filename": safe_name}

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_in = Path(tmp_dir) / safe_name
            tmp_in.write_bytes(raw_bytes)
            if ext == ".pdf":
                if not raw_bytes.lstrip().startswith(b"%PDF-"):
                    return {"ok": False, "error": "invalid_pdf", "filename": safe_name}
                attached = self.attach_document_from_path(return_id, str(tmp_in), hint_type="AUTO", mode="reference")
                return {
                    "ok": True,
                    "kind": "pdf",
                    "filename": safe_name,
                    "attached": attached,
                    "documents": self.db.list_documents(return_id),
                }
            # .docx -> parse with TextoDocx importer, render US Letter PDF, store encrypted in Vault
            doc_model = import_textodocx_docx(tmp_in)
            if not str(doc_model.get("title") or "").strip():
                doc_model["title"] = Path(safe_name).stem
            out_name = f"{Path(safe_name).stem}.pdf"
            tmp_pdf = Path(tmp_dir) / out_name
            generate_textodocx_pdf(doc_model, tmp_pdf)
            doc_rec = self._store_generated_pdf_in_vault(
                return_id, tmp_pdf, out_name, doc_type="TEXTODOCX", parse_status="manual_reference"
            )
            return {
                "ok": True,
                "kind": "docx_converted",
                "filename": out_name,
                "document": doc_rec,
                "documents": self.db.list_documents(return_id),
            }

    def get_document_preview(
        self,
        doc_id: str,
        page_index: int = 0,
        zoom: float = 1.5,
    ) -> dict[str, Any]:
        self._require_unlocked()
        doc = self.db.get_document(doc_id)
        if not doc or not Path(doc["stored_path"]).exists():
            return {"ok": False, "error": "File not found"}
        p = Path(doc["stored_path"])
        zoom_pct = int(round(max(0.6, min(3.0, float(zoom))) * 100))
        page_count, safe_idx, data_url, text_boxes = _render_preview_png(
            str(p),
            p.stat().st_mtime_ns,
            int(page_index),
            zoom_pct,
            str(self.db.crypto.key_dir),
        )
        return {
            "ok": True,
            "doc_id": doc["id"],
            "filename": doc["original_filename"],
            "doc_type": doc["doc_type"],
            "parse_status": doc["parse_status"],
            "page_count": page_count,
            "page_index": safe_idx,
            "zoom": zoom_pct / 100.0,
            "data_url": data_url,
            "text_boxes": text_boxes,
        }

    def preview_form_pdf_page(
        self,
        return_id: str,
        target: str,
        page_index: int = 0,
        zoom: float = 1.5,
        assistant_name: str = "",
    ) -> dict[str, Any]:
        """Render a single page of an individual IRS form or Liability Waiver in RAM without touching Vault or PC."""
        self._require_unlocked()
        clean_target = (target or "").strip().lower()
        form_labels: dict[str, tuple[str, str]] = {
            "1040": ("Form 1040", "FORM-1040"),
            "schedule_a": ("Schedule A", "SCH-A"),
            "schedule_b": ("Schedule B", "SCH-B"),
            "schedule_c": ("Schedule C", "SCH-C"),
            "schedule_d": ("Schedule D", "SCH-D"),
            "8949": ("Form 8949", "FORM-8949"),
            "schedule_se": ("Schedule SE", "SCH-SE"),
            "schedule_eic": ("Schedule EIC", "SCH-EIC"),
            "schedule_8812": ("Schedule 8812", "SCH-8812"),
            "schedule_1": ("Schedule 1", "SCH-1"),
            "schedule_1a": ("Schedule 1-A", "SCH-1A"),
            "schedule_2": ("Schedule 2", "SCH-2"),
            "schedule_3": ("Schedule 3", "SCH-3"),
            "schedule_3a": ("Schedule 3-A", "SCH-3A"),
            "8962": ("Form 8962", "FORM-8962"),
            "w4": ("Form W-4", "W-4"),
            "w4_secondary": ("Form W-4 (Secondary Job)", "W-4-2ND"),
            "1040es": ("Form 1040-ES", "1040-ES"),
            "4868": ("Form 4868", "FORM-4868"),
            "9465": ("Form 9465", "FORM-9465"),
            "waiver": ("Liability Waiver (EN + ES)", "WAIVER"),
        }
        if clean_target not in form_labels:
            return {"ok": False, "error": f"Unsupported form target: {target}"}

        rec = self.db.get_return(return_id)
        if not rec:
            return {"ok": False, "error": "Return not found"}

        inp = TaxReturnInput.from_dict(rec["input"])
        clean_asst = (assistant_name or "").strip()
        cache_key = (return_id, clean_target, str(rec.get("updated_at") or ""), clean_asst)
        cached = self._form_preview_cache.get("entry")
        if cached and cached.get("key") == cache_key:
            pdf_bytes: bytes = cached["pdf_bytes"]
        else:
            if clean_target == "waiver":
                with tempfile.TemporaryDirectory() as tmp_dir:
                    tmp_pdf = Path(tmp_dir) / "waiver_preview.pdf"
                    generate_waiver_pdf(inp, tmp_pdf, assistant_name=clean_asst)
                    pdf_bytes = tmp_pdf.read_bytes()
            else:
                kind: FormKind = clean_target  # type: ignore[assignment]
                pdf_bytes = generate_form_pdf_bytes(inp, kind)
            self._form_preview_cache["entry"] = {"key": cache_key, "pdf_bytes": pdf_bytes}

        zoom_pct = int(round(max(0.6, min(3.0, float(zoom))) * 100))
        scale = max(0.6, min(3.0, zoom_pct / 100.0))
        page_count, safe_idx, png_bytes, text_boxes = render_pdf_page_png_and_boxes(
            pdf_bytes, page_index=int(page_index), scale=scale
        )
        title_label, pill_code = form_labels[clean_target]
        display_name = (
            f"{title_label} ({inp.tax_year})"
            if clean_target != "waiver"
            else title_label
        )
        return {
            "ok": True,
            "preview_mode": True,
            "target": clean_target,
            "filename": display_name,
            "doc_type": pill_code,
            "page_count": page_count,
            "page_index": safe_idx,
            "zoom": zoom_pct / 100.0,
            "data_url": "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"),
            "text_boxes": text_boxes,
        }

    def apply_document_to_return(
        self,
        return_id: str,
        doc_id: str,
        doc_type: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        doc = self.db.get_document(doc_id)
        src_name = doc["original_filename"] if doc else doc_id
        new_id = uuid.uuid4().hex[:8]
        dt = doc_type.upper()

        if dt == "W-2":
            inp.w2s.append(
                W2Entry(
                    id=new_id,
                    owner=str(fields.get("owner", "taxpayer")),
                    employer_name=str(fields.get("employer_name", "")),
                    employer_ein=str(fields.get("employer_ein", "")),
                    wages_box1=float(fields.get("wages_box1", 0.0) or 0.0),
                    fed_withheld_box2=float(fields.get("fed_withheld_box2", 0.0) or 0.0),
                    ss_wages_box3=float(fields.get("ss_wages_box3", 0.0) or 0.0),
                    ss_tax_box4=float(fields.get("ss_tax_box4", 0.0) or 0.0),
                    medicare_wages_box5=float(fields.get("medicare_wages_box5", 0.0) or 0.0),
                    medicare_tax_box6=float(fields.get("medicare_tax_box6", 0.0) or 0.0),
                    dependent_care_box10=float(fields.get("dependent_care_box10", 0.0) or 0.0),
                    nonqualified_plan_box11=float(fields.get("nonqualified_plan_box11", 0.0) or 0.0),
                    qualified_tips_tp=float(fields.get("qualified_tips_tp", 0.0) or 0.0),
                    qualified_overtime_tt=float(fields.get("qualified_overtime_tt", 0.0) or 0.0),
                    medicaid_waiver_ii=float(fields.get("medicaid_waiver_ii", 0.0) or 0.0),
                    combat_pay_q=float(fields.get("combat_pay_q", 0.0) or 0.0),
                    adoption_benefits_t=float(fields.get("adoption_benefits_t", 0.0) or 0.0),
                    trump_account_ta=float(fields.get("trump_account_ta", 0.0) or 0.0),
                    retirement_plan_box13=bool(fields.get("retirement_plan_box13", False)),
                    statutory_employee_box13=bool(fields.get("statutory_employee_box13", False)),
                    ttoc_box14b=str(fields.get("ttoc_box14b", "")),
                    source_file=src_name,
                )
            )
        elif dt == "1099-INT":
            inp.form_1099_ints.append(
                Form1099IntEntry(
                    id=new_id,
                    payer_name=str(fields.get("payer_name", "")),
                    interest_box1=float(fields.get("interest_box1", 0.0) or 0.0),
                    early_withdrawal_penalty_box2=float(fields.get("early_withdrawal_penalty_box2", 0.0) or 0.0),
                    us_savings_bond_box3=float(fields.get("us_savings_bond_box3", 0.0) or 0.0),
                    fed_withheld_box4=float(fields.get("fed_withheld_box4", 0.0) or 0.0),
                    foreign_tax_paid_box6=float(fields.get("foreign_tax_paid_box6", 0.0) or 0.0),
                    tax_exempt_interest_box8=float(fields.get("tax_exempt_interest_box8", 0.0) or 0.0),
                    source_file=src_name,
                )
            )
        elif dt == "1099-DIV":
            inp.form_1099_divs.append(
                Form1099DivEntry(
                    id=new_id,
                    payer_name=str(fields.get("payer_name", "")),
                    ordinary_dividends_box1a=float(fields.get("ordinary_dividends_box1a", 0.0) or 0.0),
                    qualified_dividends_box1b=float(fields.get("qualified_dividends_box1b", 0.0) or 0.0),
                    capital_gain_dist_box2a=float(fields.get("capital_gain_dist_box2a", 0.0) or 0.0),
                    fed_withheld_box4=float(fields.get("fed_withheld_box4", 0.0) or 0.0),
                    foreign_tax_paid_box7=float(fields.get("foreign_tax_paid_box7", 0.0) or 0.0),
                    exempt_interest_dividends_box12=float(fields.get("exempt_interest_dividends_box12", 0.0) or 0.0),
                    source_file=src_name,
                )
            )
        elif dt == "1099-R":
            inp.form_1099_rs.append(
                Form1099REntry(
                    id=new_id,
                    owner=str(fields.get("owner", "taxpayer")),
                    payer_name=str(fields.get("payer_name", "")),
                    is_ira=bool(fields.get("is_ira", False)),
                    gross_distribution_box1=float(fields.get("gross_distribution_box1", 0.0) or 0.0),
                    taxable_amount_box2a=float(fields.get("taxable_amount_box2a", 0.0) or 0.0),
                    fed_withheld_box4=float(fields.get("fed_withheld_box4", 0.0) or 0.0),
                    dist_code_box7=str(fields.get("dist_code_box7", "")),
                    is_rollover=bool(fields.get("is_rollover", False)),
                    early_distribution_subject_to_10pct=bool(fields.get("early_distribution_subject_to_10pct", False)),
                    source_file=src_name,
                )
            )
        elif dt in ("1099-NEC", "1099-MISC", "1099-K"):
            inp.form_1099_necs.append(
                Form1099NecMiscKEntry(
                    id=new_id,
                    form_type=dt,
                    owner=str(fields.get("owner", "taxpayer")),
                    payer_name=str(fields.get("payer_name", "")),
                    payer_tin=str(fields.get("payer_tin", "")),
                    nonemployee_comp_or_gross=float(fields.get("nonemployee_comp_or_gross", 0.0) or 0.0),
                    fed_withheld=float(fields.get("fed_withheld", 0.0) or 0.0),
                    qualified_tips=float(fields.get("qualified_tips", 0.0) or 0.0),
                    qualified_overtime=float(fields.get("qualified_overtime", 0.0) or 0.0),
                    source_file=src_name,
                )
            )
        elif dt == "SSA-1099":
            inp.ssa_1099_box5_total += float(fields.get("ssa_1099_box5_total", 0.0) or 0.0)
            inp.ssa_fed_withheld += float(fields.get("ssa_fed_withheld", 0.0) or 0.0)
        elif dt == "1098":
            inp.form_1098_mortgages.append(
                Form1098MortgageEntry(
                    id=new_id,
                    lender_name=str(fields.get("lender_name", "")),
                    lender_tin=str(fields.get("lender_tin", "")),
                    mortgage_interest_box1=float(fields.get("mortgage_interest_box1", 0.0) or 0.0),
                    outstanding_principal_box2=float(fields.get("outstanding_principal_box2", 0.0) or 0.0),
                    origination_date_box3=str(fields.get("origination_date_box3", "")),
                    refund_of_overpaid_interest_box4=float(fields.get("refund_of_overpaid_interest_box4", 0.0) or 0.0),
                    mortgage_insurance_premiums_box5=float(fields.get("mortgage_insurance_premiums_box5", 0.0) or 0.0),
                    points_paid_box6=float(fields.get("points_paid_box6", 0.0) or 0.0),
                    property_taxes_box10=float(fields.get("property_taxes_box10", 0.0) or 0.0),
                    all_used_to_buy_build_improve=bool(fields.get("all_used_to_buy_build_improve", True)),
                    source_file=src_name,
                )
            )
        elif dt == "1098-VLI":
            inp.vehicle_loans.append(
                VehicleLoanEntry(
                    id=new_id,
                    vin=str(fields.get("vin", "")).upper(),
                    interest_paid_1098vli=float(fields.get("interest_paid_1098vli", 0.0) or 0.0),
                    source_file=src_name,
                )
            )
        elif dt == "1095-A":
            rows = fields.get("monthly_rows")
            ann_a = float(fields.get("annual_enrollment_a", 0.0) or 0.0)
            ann_b = float(fields.get("annual_slcsp_b", 0.0) or 0.0)
            ann_c = float(fields.get("annual_aptc_c", 0.0) or 0.0)
            cov_m = max(1, min(12, int(float(fields.get("covered_months", 12) or 12))))
            norm_rows: list[dict[str, float]] = []
            has_row_vals = isinstance(rows, list) and any(
                isinstance(r, dict)
                and (
                    float(r.get("a", 0.0) or 0.0) > 0
                    or float(r.get("b", 0.0) or 0.0) > 0
                    or float(r.get("c", 0.0) or 0.0) > 0
                )
                for r in rows
            )
            if has_row_vals:
                for i in range(12):
                    r = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
                    norm_rows.append({
                        "a": float(r.get("a", 0.0) or 0.0),
                        "b": float(r.get("b", 0.0) or 0.0),
                        "c": float(r.get("c", 0.0) or 0.0),
                    })
            else:
                for i in range(12):
                    if i < cov_m:
                        norm_rows.append({
                            "a": round(ann_a / cov_m, 2),
                            "b": round(ann_b / cov_m, 2),
                            "c": round(ann_c / cov_m, 2),
                        })
                    else:
                        norm_rows.append({"a": 0.0, "b": 0.0, "c": 0.0})
            inp.form_1095as.append(
                Form1095AEntry(
                    id=new_id,
                    marketplace_id=str(fields.get("marketplace_id", "")),
                    policy_number=str(fields.get("policy_number", "")),
                    recipient_name=str(fields.get("recipient_name", "")),
                    coverage_start_date=str(fields.get("coverage_start_date", "")),
                    coverage_termination_date=str(fields.get("coverage_termination_date", "")),
                    monthly_rows=norm_rows,
                    source_file=src_name,
                )
            )
        elif dt in ("1095-B", "1095-C"):
            pass  # Informational coverage statement stored safely in Vault; no direct Form 1040 entry required
        elif dt in ("1099-B", "1099-DA"):
            if dt == "1099-DA":
                inp.digital_assets_yes = True
            inp.form_1099_bs.append(
                Form1099BEntry(
                    id=new_id,
                    payer_name=str(fields.get("payer_name", "")),
                    description=str(fields.get("description", "")),
                    term=str(fields.get("term", "short")),
                    date_acquired=str(fields.get("date_acquired", "")),
                    date_sold=str(fields.get("date_sold", "")),
                    proceeds=float(fields.get("proceeds", 0.0) or 0.0),
                    cost_basis=float(fields.get("cost_basis", 0.0) or 0.0),
                    adj_code=str(fields.get("adj_code", "")),
                    wash_sale_adj=float(fields.get("wash_sale_adj", 0.0) or 0.0),
                    fed_withheld_box4=float(fields.get("fed_withheld_box4", 0.0) or 0.0),
                    basis_reported_to_irs=bool(fields.get("basis_reported_to_irs", True)),
                    source_file=src_name,
                )
            )
        elif dt == "1099-G":
            inp.sch1_unemployment_comp += float(fields.get("unemployment_box1", 0.0) or 0.0)
            inp.sch1_taxable_state_refunds += float(fields.get("state_local_refund_box2", 0.0) or 0.0)
            inp.other_withholding_w2g_8959_k1 += float(fields.get("fed_withheld_box4", 0.0) or 0.0)
        elif dt == "1098-E":
            inp.sch1_student_loan_interest_paid += float(fields.get("student_loan_interest_box1", 0.0) or 0.0)
        elif dt == "W-2G":
            inp.sch1_gambling_winnings += float(fields.get("gambling_winnings_box1", 0.0) or 0.0)
            inp.other_withholding_w2g_8959_k1 += float(fields.get("fed_withheld_box4", 0.0) or 0.0)
        elif dt == "1099-SA":
            inp.sch1_form8889_income += float(fields.get("taxable_hsa_8889", 0.0) or 0.0)
        elif dt == "1098-T":
            pass  # Stored safely in Vault as reference for Form 8863 Education Credits

        return self.save_and_calculate(return_id, inp.to_dict())

    def mark_document_reviewed(self, return_id: str, doc_id: str) -> dict[str, Any]:
        """Mark a Vault document as manually reviewed without importing extracted numbers."""
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        doc = self.db.get_document(doc_id)
        for marker in (doc_id, doc["original_filename"] if doc else ""):
            if marker and marker not in inp.reviewed_vault_docs:
                inp.reviewed_vault_docs.append(marker)
        return self.save_and_calculate(return_id, inp.to_dict())

    def delete_document(self, return_id: str, doc_id: str) -> dict[str, Any]:
        self._require_unlocked()
        doc = self.db.delete_document(doc_id)
        if doc:
            delete_vault_file(doc["stored_path"])
        return {"documents": self.db.list_documents(return_id)}

    def update_document_type(self, return_id: str, doc_id: str, doc_type: str) -> dict[str, Any]:
        """Allow manual re-tagging of an uploaded Vault PDF (e.g., scanned image detected as OTHER)."""
        self._require_unlocked()
        doc = self.db.get_document(doc_id)
        if not doc or doc.get("return_id") != return_id:
            raise KeyError("Document not found")
        if doc.get("doc_type") in ("FORM-1040", "TEXTODOCX", "NOTE"):
            raise ValueError("Generated Vault documents cannot be re-tagged.")
        clean_type = str(doc_type or "").strip().upper()
        if clean_type not in SUPPORTED_DOC_TYPES:
            raise ValueError(f"Unsupported form type: {doc_type}")
        updated = self.db.update_document_type(doc_id, clean_type)
        return {"document": updated, "documents": self.db.list_documents(return_id)}

    def open_document(self, doc_id: str) -> dict[str, Any]:
        self._require_unlocked()
        doc = self.db.get_document(doc_id)
        if not doc or not Path(doc["stored_path"]).exists():
            return {"opened": False, "error": "File not found"}
        # Vault files are AES-256-GCM encrypted at rest and never opened directly in external apps/browsers
        return {
            "opened": False,
            "error": "Encrypted Vault files open only inside the built-in RAM viewer or via Save to PC.",
        }

    def save_document_to_pc(self, doc_id: str, dest_path: Optional[str] = None) -> dict[str, Any]:
        self._require_unlocked()
        doc = self.db.get_document(doc_id)
        if not doc or not Path(doc["stored_path"]).exists():
            return {"cancelled": False, "ok": False, "error": "File not found"}

        if dest_path:
            out_path = Path(dest_path)
        elif self._window:
            dest_choice = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                directory=str(get_exports_dir()),
                save_filename=doc["original_filename"],
                file_types=("PDF Document (*.pdf)", "All files (*.*)"),
            )
            if not dest_choice:
                return {"cancelled": True}
            out_path = Path(dest_choice[0] if isinstance(dest_choice, (list, tuple)) else dest_choice)
        else:
            out_path = get_exports_dir() / doc["original_filename"]

        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_bytes = read_vault_file_bytes(doc["stored_path"], crypto=self.db.crypto)
        out_path.write_bytes(raw_bytes)
        return {"cancelled": False, "ok": True, "path": str(out_path), "size_bytes": out_path.stat().st_size}

    # --- Official IRS PDF Export ---
    def _resolve_export_dest(
        self,
        return_id: str,
        suffix: str,
        prompt_save_dialog: bool,
    ) -> tuple[TaxReturnInput, Optional[Path]]:
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        safe_profile = "".join(c if c.isalnum() or c in "-_" else "_" for c in inp.profile_name).strip("_") or "2026_Return"
        default_name = f"{safe_profile}_{suffix}.pdf"

        if prompt_save_dialog and self._window:
            dest_choice = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                directory=str(get_exports_dir()),
                save_filename=default_name,
                file_types=("PDF Document (*.pdf)",),
            )
            if not dest_choice:
                return inp, None
            out_path = Path(dest_choice[0] if isinstance(dest_choice, (list, tuple)) else dest_choice)
        else:
            out_path = get_exports_dir() / default_name
        return inp, out_path

    def _finalize_pdf_export(self, saved: Path, open_after: bool) -> dict[str, Any]:
        if open_after and os.name == "nt":
            try:
                os.startfile(str(saved))  # type: ignore[attr-defined]
            except OSError:
                pass
        return {"cancelled": False, "path": str(saved), "size_bytes": saved.stat().st_size}

    def _store_generated_pdf_in_vault(
        self,
        return_id: str,
        src_pdf: Path,
        display_filename: str,
        doc_type: str = "FORM-1040",
        parse_status: str = "generated_1040",
    ) -> dict[str, Any]:
        """Store a generated PDF copy inside the active profile's Vault."""
        stored = store_file_in_vault(src_pdf, return_id, crypto=self.db.crypto)
        return self.db.add_document_record(
            doc_id=stored.file_id,
            return_id=return_id,
            doc_type=doc_type,
            original_filename=display_filename,
            stored_path=stored.stored_path,
            mime_type="application/pdf",
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            parse_status=parse_status,
            extracted_fields={},
        )

    def export_pdf(
        self,
        return_id: str,
        target: str = "packet",
        prompt_save_dialog: bool = True,
        open_after: bool = True,
    ) -> dict[str, Any]:
        self._require_unlocked()
        inp, out_path = self._resolve_export_dest(return_id, target, prompt_save_dialog)
        if out_path is None:
            return {"cancelled": True}

        if target == "packet":
            saved = generate_all_packet_pdf(inp, out_path, include_unused_schedules=False)
        elif target == "packet_all":
            saved = generate_all_packet_pdf(inp, out_path, include_unused_schedules=True)
        else:
            kind: FormKind = target  # type: ignore[assignment]
            saved = generate_form_pdf(inp, kind, out_path)

        res = self._finalize_pdf_export(saved, open_after)
        if target == "packet":
            vault_doc = self._store_generated_pdf_in_vault(return_id, saved, saved.name)
            res["vault_document"] = vault_doc
            res["documents"] = self.db.list_documents(return_id)
        return res

    def generate_1040_to_vault(self, return_id: str) -> dict[str, Any]:
        """Generate official Form 1040 + active Schedules PDF and store it inside the Vault for review."""
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        safe_profile = "".join(c if c.isalnum() or c in "-_" else "_" for c in inp.profile_name).strip("_") or "Return"
        out_name = f"Form1040_{inp.tax_year}_{safe_profile}.pdf"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_pdf = Path(tmp_dir) / out_name
            generate_all_packet_pdf(inp, tmp_pdf, include_unused_schedules=False)
            doc_rec = self._store_generated_pdf_in_vault(return_id, tmp_pdf, out_name)

        return {
            "cancelled": False,
            "document": doc_rec,
            "documents": self.db.list_documents(return_id),
        }

    def save_note_to_vault(self, return_id: str, title: str = "", body: str = "") -> dict[str, Any]:
        """Render a user note as a UTF-8 PDF and store it strictly inside the active profile's Vault."""
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        clean_body = (body or "").strip()
        if not clean_body:
            raise ValueError("Note text cannot be empty.")
        inp = TaxReturnInput.from_dict(rec["input"])
        clean_title = (title or "").strip()
        now_local = datetime.now()
        stamp = now_local.strftime("%Y-%m-%d_%H%M")
        safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in clean_title).strip("_")
        out_name = f"Note_{safe_title}_{stamp}.pdf" if safe_title else f"Note_{stamp}.pdf"
        display_title = clean_title or f"TaxPrep Note ({now_local.strftime('%Y-%m-%d %H:%M')})"

        import textwrap
        lines: list[str] = []
        for raw_line in clean_body.splitlines():
            wrapped = textwrap.wrap(raw_line, width=84) if raw_line.strip() else [""]
            lines.extend(wrapped)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_pdf = Path(tmp_dir) / out_name
            page_w, page_h = 612.0, 792.0
            c = rl_canvas.Canvas(str(tmp_pdf), pagesize=(page_w, page_h), pageCompression=1)
            y = 54.0
            c.setFillColorRGB(0.08, 0.22, 0.55)
            c.setFont("Helvetica-Bold", 15)
            c.drawString(48, page_h - y, display_title)
            y += 18
            meta_line = f"Profile: {inp.profile_name} ({inp.tax_year})  |  {now_local.strftime('%Y-%m-%d %H:%M')}"
            c.setFillColorRGB(0.35, 0.42, 0.52)
            c.setFont("Helvetica", 9.5)
            c.drawString(48, page_h - y, meta_line)
            y += 10
            c.setStrokeColorRGB(0.78, 0.83, 0.9)
            c.setLineWidth(0.8)
            c.line(48, page_h - y, 564, page_h - y)
            y += 22
            c.setFillColorRGB(0.08, 0.12, 0.2)
            c.setFont("Helvetica", 11)
            for line in lines:
                if y > 744:
                    c.showPage()
                    c.setFillColorRGB(0.08, 0.12, 0.2)
                    c.setFont("Helvetica", 11)
                    y = 54.0
                c.drawString(48, page_h - y, line)
                y += 15.5
            c.save()
            doc_rec = self._store_generated_pdf_in_vault(
                return_id, tmp_pdf, out_name, doc_type="NOTE", parse_status="manual_reference"
            )

        return {
            "saved": True,
            "profile_name": inp.profile_name,
            "document": doc_rec,
            "documents": self.db.list_documents(return_id),
        }

    def _resolve_textodocx_dest(
        self,
        return_id: str,
        doc_model: dict[str, Any],
        ext: str,
        file_filter: str,
        prompt_save_dialog: bool,
    ) -> tuple[TaxReturnInput, Optional[Path]]:
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        raw_title = str((doc_model or {}).get("title") or "TextoDocx_Document").strip()
        safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_title).strip("_") or "TextoDocx_Document"
        default_name = f"{safe_title}.{ext}"
        if prompt_save_dialog and self._window:
            dest_choice = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                directory=str(get_exports_dir()),
                save_filename=default_name,
                file_types=(file_filter,),
            )
            if not dest_choice:
                return inp, None
            chosen = dest_choice[0] if isinstance(dest_choice, (list, tuple)) else dest_choice
            out_path = Path(str(chosen))
            if out_path.suffix.lower() != f".{ext}":
                out_path = out_path.with_suffix(f".{ext}")
            return inp, out_path
        return inp, get_exports_dir() / default_name

    def _list_tdx_recents_internal(self) -> list[dict[str, Any]]:
        raw = self.db.get_setting("textodocx_recents", "[]")
        try:
            items = json.loads(raw)
        except Exception:
            items = []
        if not isinstance(items, list):
            return []
        cleaned: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            p = Path(str(item["path"]))
            cleaned.append({
                "path": str(p),
                "name": str(item.get("name") or p.name),
                "title": str(item.get("title") or p.stem),
                "updated_at": str(item.get("updated_at") or ""),
                "word_count": int(item.get("word_count") or 0),
                "exists": p.exists(),
            })
        return cleaned[:15]

    def _add_tdx_recent(self, file_path: Path, title: str = "", word_count: int = 0) -> list[dict[str, Any]]:
        resolved = str(Path(file_path).resolve())
        norm_key = resolved.lower()
        existing = [r for r in self._list_tdx_recents_internal() if str(r["path"]).lower() != norm_key]
        entry = {
            "path": resolved,
            "name": Path(resolved).name,
            "title": (title or Path(resolved).stem).strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "word_count": max(0, int(word_count)),
        }
        updated = [entry, *existing][:15]
        stored = [{k: v for k, v in item.items() if k != "exists"} for item in updated]
        self.db.set_setting("textodocx_recents", json.dumps(stored, ensure_ascii=False))
        return self._list_tdx_recents_internal()

    def list_textodocx_recents(self) -> list[dict[str, Any]]:
        self._require_unlocked()
        return self._list_tdx_recents_internal()

    def remove_textodocx_recent(self, file_path: str) -> list[dict[str, Any]]:
        self._require_unlocked()
        norm_key = str(Path(file_path)).lower()
        remaining = [r for r in self._list_tdx_recents_internal() if str(r["path"]).lower() != norm_key]
        stored = [{k: v for k, v in item.items() if k != "exists"} for item in remaining]
        self.db.set_setting("textodocx_recents", json.dumps(stored, ensure_ascii=False))
        return self._list_tdx_recents_internal()

    def clear_textodocx_recents(self) -> list[dict[str, Any]]:
        self._require_unlocked()
        self.db.set_setting("textodocx_recents", "[]")
        return []

    def open_textodocx_docx(self, file_path: str = "") -> dict[str, Any]:
        """Open and parse an existing local .docx file into TextoDocx."""
        self._require_unlocked()
        chosen = str(file_path or "").strip()
        if not chosen:
            if not self._window:
                raise RuntimeError("Window not initialized")
            sel = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=str(get_exports_dir()),
                allow_multiple=False,
                file_types=("OpenXML Documents (*.docx)", "All files (*.*)"),
            )
            if not sel:
                return {"cancelled": True}
            chosen = str(sel[0] if isinstance(sel, (list, tuple)) else sel)

        p = Path(chosen)
        if not p.exists() or not p.is_file():
            return {"cancelled": False, "ok": False, "error": "file_not_found", "path": str(p)}
        doc_model = import_textodocx_docx(p)
        wc = count_document_words(doc_model)
        recents = self._add_tdx_recent(p, title=doc_model.get("title", p.stem), word_count=wc)
        return {
            "cancelled": False,
            "ok": True,
            "path": str(p.resolve()),
            "filename": p.name,
            "doc": doc_model,
            "recents": recents,
        }

    def open_textodocx_dropped_docx(self, filename: str, data_b64: str) -> dict[str, Any]:
        """Parse a dragged-and-dropped .docx file directly into the TextoDocx editor (100% local in RAM)."""
        self._require_unlocked()
        raw_name = Path(str(filename or "document.docx")).name
        safe_name = "".join(c if c.isalnum() or c in " .-_()" else "_" for c in raw_name).strip() or "document.docx"
        if Path(safe_name).suffix.lower() != ".docx":
            return {"ok": False, "error": "unsupported_type", "filename": safe_name}
        b64_payload = str(data_b64 or "").strip()
        if "," in b64_payload and b64_payload.lower().startswith("data:"):
            b64_payload = b64_payload.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(b64_payload, validate=False)
        except Exception:
            return {"ok": False, "error": "invalid_data", "filename": safe_name}
        if not raw_bytes or len(raw_bytes) > 30 * 1024 * 1024:
            return {"ok": False, "error": "invalid_size", "filename": safe_name}
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_docx = Path(tmp_dir) / safe_name
            tmp_docx.write_bytes(raw_bytes)
            doc_model = import_textodocx_docx(tmp_docx)
            if not str(doc_model.get("title") or "").strip():
                doc_model["title"] = Path(safe_name).stem
        return {
            "ok": True,
            "filename": safe_name,
            "doc": doc_model,
        }

    def export_textodocx_docx(
        self,
        return_id: str,
        doc_model: dict[str, Any],
        prompt_save_dialog: bool = True,
        current_path: str = "",
        save_as: bool = True,
    ) -> dict[str, Any]:
        """Export or save a TextoDocx structured document model to a local .docx file."""
        self._require_unlocked()
        out_path: Optional[Path] = None
        if current_path and not save_as:
            out_path = Path(current_path)
            if out_path.suffix.lower() != ".docx":
                out_path = out_path.with_suffix(".docx")
        else:
            _, out_path = self._resolve_textodocx_dest(
                return_id, doc_model, "docx", "OpenXML Document (*.docx)", prompt_save_dialog
            )
        if out_path is None:
            return {"cancelled": True}
        doc = dict(doc_model or {})
        doc["title"] = out_path.stem
        saved = generate_textodocx_docx(doc, out_path)
        wc = count_document_words(doc)
        recents = self._add_tdx_recent(saved, title=saved.stem, word_count=wc)
        return {
            "cancelled": False,
            "ok": True,
            "path": str(saved.resolve()),
            "filename": saved.name,
            "title": saved.stem,
            "recents": recents,
        }

    def export_textodocx_pdf(
        self,
        return_id: str,
        doc_model: dict[str, Any],
        prompt_save_dialog: bool = True,
    ) -> dict[str, Any]:
        """Export a TextoDocx structured document model to a local .pdf file."""
        self._require_unlocked()
        _, out_path = self._resolve_textodocx_dest(
            return_id, doc_model, "pdf", "PDF Document (*.pdf)", prompt_save_dialog
        )
        if out_path is None:
            return {"cancelled": True}
        saved = generate_textodocx_pdf(doc_model or {}, out_path)
        return {"cancelled": False, "ok": True, "path": str(saved.resolve()), "filename": saved.name}

    def open_textodocx_pdf_dialog(self) -> dict[str, Any]:
        """Open native file dialog to preview a local .pdf inside TextoDocx's integrated PDF viewer."""
        self._require_unlocked()
        if not self._window:
            raise RuntimeError("Window not initialized")
        sel = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=str(get_exports_dir()),
            allow_multiple=False,
            file_types=("PDF Documents (*.pdf)", "All files (*.*)"),
        )
        if not sel:
            return {"cancelled": True}
        chosen = str(sel[0] if isinstance(sel, (list, tuple)) else sel)
        return self.render_textodocx_pdf_page_api(chosen, 0, 1.5)

    def render_textodocx_pdf_page_api(
        self,
        pdf_path: str,
        page_index: int = 0,
        scale: float = 1.5,
    ) -> dict[str, Any]:
        self._require_unlocked()
        p = Path(str(pdf_path or "").strip())
        if not p.exists() or not p.is_file():
            return {"cancelled": False, "ok": False, "error": "file_not_found", "path": str(p)}
        res = render_textodocx_pdf_page(p, page_index=int(page_index or 0), scale=float(scale or 1.5))
        res["cancelled"] = False
        return res

    def preview_textodocx_pdf_page(
        self,
        doc_model: dict[str, Any],
        page_index: int = 0,
        scale: float = 1.5,
    ) -> dict[str, Any]:
        """Render a live in-RAM PDF preview of the active TextoDocx document without saving to disk."""
        self._require_unlocked()
        model = doc_model or {}
        cache_key = hashlib.sha256(
            json.dumps(model, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        pdf_bytes = self._tdx_preview_cache.get(cache_key)
        if pdf_bytes is None:
            pdf_bytes = generate_textodocx_pdf_bytes(model)
            if len(self._tdx_preview_cache) >= 4:
                self._tdx_preview_cache.clear()
            self._tdx_preview_cache[cache_key] = pdf_bytes
        raw_title = str(model.get("title") or "").strip()
        is_en = str(model.get("lang") or "es").lower().startswith("en")
        preview_suffix = "(Live Preview)" if is_en else "(Vista previa en RAM)"
        display_name = f"{raw_title or 'TextoDocx'}.pdf {preview_suffix}"
        res = render_textodocx_pdf_bytes_page(
            pdf_bytes,
            filename=display_name,
            page_index=int(page_index or 0),
            scale=float(scale or 1.5),
        )
        res["cancelled"] = False
        res["is_preview"] = True
        return res

    def import_textodocx_pdf_api(self, pdf_path: str) -> dict[str, Any]:
        self._require_unlocked()
        p = Path(str(pdf_path or "").strip())
        if not p.exists() or not p.is_file():
            return {"ok": False, "error": "file_not_found", "path": str(p)}
        doc_model = import_textodocx_pdf(p)
        return {"ok": True, "path": str(p.resolve()), "filename": p.name, "doc": doc_model}

    def reveal_file_in_explorer(self, file_path: str) -> dict[str, Any]:
        self._require_unlocked()
        p = Path(str(file_path or "").strip())
        if not p.exists():
            return {"ok": False, "error": "file_not_found"}
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(p.resolve())])
            return {"ok": True}
        return {"ok": False}

    def save_textodocx_to_vault(
        self,
        return_id: str,
        doc_model: dict[str, Any],
    ) -> dict[str, Any]:
        """Render a TextoDocx document as PDF and store it strictly inside the active profile's Vault."""
        self._require_unlocked()
        rec = self.db.get_return(return_id)
        if not rec:
            raise KeyError("Return not found")
        inp = TaxReturnInput.from_dict(rec["input"])
        raw_title = str((doc_model or {}).get("title") or "TextoDocx").strip()
        safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_title).strip("_") or "TextoDocx"
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        out_name = f"TextoDocx_{safe_title}_{stamp}.pdf"
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_pdf = Path(tmp_dir) / out_name
            generate_textodocx_pdf(doc_model or {}, tmp_pdf)
            doc_rec = self._store_generated_pdf_in_vault(
                return_id, tmp_pdf, out_name, doc_type="TEXTODOCX", parse_status="manual_reference"
            )
        return {
            "saved": True,
            "profile_name": inp.profile_name,
            "document": doc_rec,
            "documents": self.db.list_documents(return_id),
        }

    def pick_textodocx_image(self, image_path: str = "") -> dict[str, Any]:
        """Open native Windows file dialog to pick a PNG/JPG/WEBP image for TextoDocx (100% local)."""
        self._require_unlocked()
        chosen_path: Optional[Path] = None
        if image_path:
            chosen_path = Path(image_path)
        elif self._window:
            res = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("Image Files (*.png;*.jpg;*.jpeg;*.webp)",),
            )
            if not res:
                return {"cancelled": True}
            raw_choice = res[0] if isinstance(res, (list, tuple)) else res
            chosen_path = Path(str(raw_choice))
        else:
            return {"cancelled": True}

        if not chosen_path.exists() or not chosen_path.is_file():
            raise FileNotFoundError("Selected image file not found.")
        ext = chosen_path.suffix.lower().lstrip(".")
        mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}.get(ext, "image/png")
        b64 = base64.b64encode(chosen_path.read_bytes()).decode("ascii")
        return {
            "cancelled": False,
            "src": f"data:{mime};base64,{b64}",
            "alt": chosen_path.name,
        }

    def spellcheck_textodocx(
        self,
        doc_model: dict[str, Any],
        lang: str = "",
        ignored_words: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Run 100% offline ES/EN spellchecking on a TextoDocx structured document."""
        self._require_unlocked()
        return check_textodocx_spelling(doc_model or {}, lang=(lang or None), ignored_words=ignored_words)

    # --- 100% Offline Local IRS AI Assistant ---
    def get_assistant_bootstrap(
        self,
        return_id: str = "",
        lang: str = "",
        active_tab: str = "",
    ) -> dict[str, Any]:
        """Return lightweight local assistant metadata, annual IRS notice, and contextual chips."""
        self._require_unlocked()
        use_lang = (lang or self.db.get_setting("language", "en") or "en").strip().lower()
        tax_year = 2026
        if return_id:
            rec = self.db.get_return(return_id)
            if rec:
                tax_year = int(rec.get("input", {}).get("tax_year", 2026) or 2026)
        return {
            "ok": True,
            "meta": get_assistant_meta(tax_year=tax_year, lang=use_lang),
            "suggestions": get_assistant_suggestions(tax_year=tax_year, lang=use_lang, active_tab=active_tab),
        }

    def ask_local_assistant(
        self,
        return_id: str = "",
        question: str = "",
        lang: str = "",
        history: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Answer an IRS Form 1040, live profile, or TaxPrep Local question strictly offline in RAM."""
        self._require_unlocked()
        use_lang = (lang or self.db.get_setting("language", "en") or "en").strip().lower()
        inp: Optional[TaxReturnInput] = None
        calc = None
        vault_docs: Optional[list[dict[str, Any]]] = None
        tax_year = 2026
        if return_id:
            rec = self.db.get_return(return_id)
            if rec:
                inp = TaxReturnInput.from_dict(rec["input"])
                tax_year = int(inp.tax_year or 2026)
                calc = calculate_return(inp)
                vault_docs = self.db.list_documents(return_id)
        return ask_tax_assistant(
            question,
            lang=use_lang,
            tax_year=tax_year,
            active_input=inp,
            active_calc=calc,
            vault_docs=vault_docs,
            history=history if isinstance(history, list) else None,
        )

    def open_windows_language_settings(self) -> dict[str, Any]:
        """Open local Windows Language & Region Settings so users can install ES-MX/ES-ES speech."""
        self._require_unlocked()
        if sys.platform != "win32":
            return {"ok": False, "error": "Windows Language settings are only available on Windows 10/11."}
        try:
            os.startfile("ms-settings:regionlanguage")  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def trigger_windows_voice_typing(self, expected_lang: str = "") -> dict[str, Any]:
        """Trigger native Windows 10/11 Voice Typing (Win + H) for the currently focused field.

        Detects unsupported regional Spanish keyboard layouts (e.g. es-US 0x540A / es-PR 0x500A)
        where Windows Win+H shows a red error, and compares the active Windows keyboard language
        against `expected_lang` ('es' or 'en') so the UI can warn the user when mismatched.
        """
        self._require_unlocked()
        if sys.platform != "win32":
            return {"ok": False, "error": "Windows Voice Typing is only available on Windows 10/11."}
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            # Inspect active keyboard layout LCID (low 16 bits of HKL)
            lcid = 0
            try:
                hwnd = user32.GetForegroundWindow()
                tid = user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0
                hkl = user32.GetKeyboardLayout(tid)
                lcid = int(hkl) & 0xFFFF
            except Exception:
                lcid = 0

            primary_lang = lcid & 0x03FF if lcid else 0
            win_lang = "en" if primary_lang == 0x09 else ("es" if primary_lang == 0x0A else "")
            expected = str(expected_lang or "").strip().lower()

            # Primary language 0x0A = Spanish. Windows Win+H supports es-MX (0x080A) & es-ES (0x0C0A/0x040A),
            # NOT es-US (0x540A), es-PR (0x500A), etc.
            if win_lang == "es" and lcid not in (0x080A, 0x0C0A, 0x040A):
                return {
                    "ok": False,
                    "unsupported_spanish_layout": True,
                    "language_mismatch": False,
                    "win_lang": win_lang,
                    "expected_lang": expected,
                    "lcid": f"0x{lcid:04x}",
                }

            lcid_labels = {
                0x0409: "English (US)",
                0x0809: "English (UK)",
                0x1009: "English (Canada)",
                0x0C09: "English (Australia)",
                0x0C0A: "Español (España)",
                0x040A: "Español (España)",
                0x080A: "Español (México)",
            }
            lang_label = lcid_labels.get(lcid, "English" if win_lang == "en" else ("Español" if win_lang == "es" else ""))
            language_mismatch = bool(expected in ("es", "en") and win_lang in ("es", "en") and win_lang != expected)

            INPUT_KEYBOARD = 1
            KEYEVENTF_KEYUP = 0x0002
            VK_LWIN = 0x5B
            VK_H = 0x48
            ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

            class KEYBDINPUT(ctypes.Structure):
                _fields_ = [
                    ("wVk", wintypes.WORD),
                    ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR),
                ]

            class MOUSEINPUT(ctypes.Structure):
                _fields_ = [
                    ("dx", wintypes.LONG),
                    ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR),
                ]

            class HARDWAREINPUT(ctypes.Structure):
                _fields_ = [
                    ("uMsg", wintypes.DWORD),
                    ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD),
                ]

            class _INPUT_UNION(ctypes.Union):
                _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

            class INPUT(ctypes.Structure):
                _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

            def _make_key(vk: int, flags: int = 0) -> INPUT:
                inp_ev = INPUT()
                inp_ev.type = INPUT_KEYBOARD
                inp_ev.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
                return inp_ev

            seq = (INPUT * 4)(
                _make_key(VK_LWIN, 0),
                _make_key(VK_H, 0),
                _make_key(VK_H, KEYEVENTF_KEYUP),
                _make_key(VK_LWIN, KEYEVENTF_KEYUP),
            )
            sent = user32.SendInput(4, ctypes.byref(seq), ctypes.sizeof(INPUT))
            return {
                "ok": bool(sent == 4),
                "unsupported_spanish_layout": False,
                "language_mismatch": language_mismatch,
                "win_lang": win_lang,
                "expected_lang": expected,
                "lcid": f"0x{lcid:04x}",
                "lang_label": lang_label,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def export_waiver_pdf(
        self,
        return_id: str,
        assistant_name: str = "",
        prompt_save_dialog: bool = True,
        open_after: bool = True,
    ) -> dict[str, Any]:
        self._require_unlocked()
        inp, out_path = self._resolve_export_dest(
            return_id, "Liability_Waiver_EN_ES", prompt_save_dialog
        )
        if out_path is None:
            return {"cancelled": True}

        saved = generate_waiver_pdf(inp, out_path, assistant_name=assistant_name)
        return self._finalize_pdf_export(saved, open_after)

    def open_exports_folder(self) -> dict[str, Any]:
        self._require_unlocked()
        folder = get_exports_dir()
        if os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        return {"path": str(folder)}

    def open_external_url(self, url: str) -> dict[str, Any]:
        clean = (url or "").strip()
        if not (clean.startswith("https://www.irs.gov/") or clean == MICROSOFT_STORE_URL):
            raise ValueError("Only official irs.gov or TaxPrep Microsoft Store HTTPS links are allowed.")
        webbrowser.open(clean)
        return {"opened": True, "url": clean}

    def set_clipboard_text(self, text: str) -> dict[str, Any]:
        self._require_unlocked()
        val = str(text or "")
        if os.name == "nt":
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.EmptyClipboard.argtypes = []
            user32.EmptyClipboard.restype = wintypes.BOOL
            user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
            user32.SetClipboardData.restype = wintypes.HANDLE
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = wintypes.BOOL
            kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
            kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalLock.restype = wintypes.LPVOID
            kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalUnlock.restype = wintypes.BOOL
            kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalFree.restype = wintypes.HGLOBAL

            raw = (val + "\0").encode("utf-16-le")
            hmem = kernel32.GlobalAlloc(0x0002, len(raw))  # GMEM_MOVEABLE
            if not hmem:
                return {"ok": False}
            ptr = kernel32.GlobalLock(hmem)
            if not ptr:
                kernel32.GlobalFree(hmem)
                return {"ok": False}
            ctypes.memmove(ptr, raw, len(raw))
            kernel32.GlobalUnlock(hmem)

            for _ in range(5):
                if user32.OpenClipboard(None):
                    try:
                        user32.EmptyClipboard()
                        if user32.SetClipboardData(13, hmem):  # CF_UNICODETEXT
                            return {"ok": True}
                        kernel32.GlobalFree(hmem)
                        return {"ok": False}
                    finally:
                        user32.CloseClipboard()
                time.sleep(0.02)
            kernel32.GlobalFree(hmem)
            return {"ok": False}

        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=val, text=True, check=False)
            return {"ok": True}
        return {"ok": False}

    def get_clipboard_text(self) -> dict[str, Any]:
        self._require_unlocked()
        if os.name == "nt":
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
            user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
            user32.GetClipboardData.argtypes = [wintypes.UINT]
            user32.GetClipboardData.restype = wintypes.HANDLE
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = wintypes.BOOL
            kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalLock.restype = wintypes.LPVOID
            kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalUnlock.restype = wintypes.BOOL

            if not user32.IsClipboardFormatAvailable(13):
                return {"ok": True, "text": ""}
            for _ in range(5):
                if user32.OpenClipboard(None):
                    try:
                        hdata = user32.GetClipboardData(13)
                        if not hdata:
                            return {"ok": True, "text": ""}
                        ptr = kernel32.GlobalLock(hdata)
                        if not ptr:
                            return {"ok": True, "text": ""}
                        try:
                            txt = ctypes.wstring_at(ptr)
                        finally:
                            kernel32.GlobalUnlock(hdata)
                        return {"ok": True, "text": txt}
                    finally:
                        user32.CloseClipboard()
                time.sleep(0.02)
            return {"ok": False, "text": ""}

        if sys.platform == "darwin":
            proc = subprocess.run(["pbpaste"], capture_output=True, text=True, check=False)
            return {"ok": proc.returncode == 0, "text": proc.stdout}
        return {"ok": False, "text": ""}

    # --- Local Portable Backup / Restore (.zip) ---
    def export_backup_zip(
        self,
        prompt_save_dialog: bool = True,
        dest_path: Optional[str] = None,
    ) -> dict[str, Any]:
        self._require_unlocked()
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        default_name = f"TaxPrep_Backup_{today_str}.zip"
        if dest_path:
            out_zip = Path(dest_path)
        elif prompt_save_dialog and self._window:
            choice = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                directory=str(get_exports_dir()),
                save_filename=default_name,
                file_types=("Backup Archive (*.zip)",),
            )
            if not choice:
                return {"cancelled": True}
            out_zip = Path(choice[0] if isinstance(choice, (list, tuple)) else choice)
        else:
            out_zip = get_exports_dir() / default_name

        out_zip.parent.mkdir(parents=True, exist_ok=True)
        returns_meta = self.db.list_returns()
        bundle_returns: list[dict[str, Any]] = []
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for meta in returns_meta:
                full_ret = self.db.get_return(meta["id"])
                if not full_ret:
                    continue
                docs = self.db.list_documents(meta["id"])
                packed_docs: list[dict[str, Any]] = []
                for d in docs:
                    arc_name = ""
                    sp = Path(d["stored_path"])
                    if sp.exists() and sp.is_file():
                        arc_name = f"vault/{meta['id']}/{d['id']}_{sp.name}"
                        zf.writestr(arc_name, read_vault_file_bytes(sp, crypto=self.db.crypto))
                    packed_docs.append({
                        "doc_type": d["doc_type"],
                        "original_filename": d["original_filename"],
                        "mime_type": d["mime_type"],
                        "size_bytes": d["size_bytes"],
                        "sha256": d["sha256"],
                        "parse_status": d["parse_status"],
                        "extracted_fields": d.get("extracted_fields", {}),
                        "arc_name": arc_name,
                    })
                bundle_returns.append({
                    "input": full_ret["input"],
                    "documents": packed_docs,
                    "tools_data": self.db.get_profile_tools(meta["id"]),
                })
            manifest = {
                "app_name": APP_NAME,
                "app_version": APP_VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "language": self.db.get_setting("language", "en"),
                "returns": bundle_returns,
            }
            zf.writestr("backup.json", json.dumps(manifest, indent=2, ensure_ascii=False))

        return {"cancelled": False, "path": str(out_zip), "size_bytes": out_zip.stat().st_size, "count": len(bundle_returns)}

    def import_backup_zip(self, file_path: Optional[str] = None) -> dict[str, Any]:
        self._require_unlocked()
        if not file_path:
            if not self._window:
                raise RuntimeError("Window not initialized")
            choice = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("Backup Archive (*.zip)", "All files (*.*)"),
            )
            if not choice:
                return {"cancelled": True}
            file_path = str(choice[0] if isinstance(choice, (list, tuple)) else choice)

        src_zip = Path(file_path)
        if not src_zip.exists():
            raise FileNotFoundError(f"Backup archive not found: {src_zip}")

        imported_returns: list[dict[str, Any]] = []
        vault_root = get_vault_dir()
        max_entry_bytes = 50 * 1024 * 1024
        max_total_bytes = 250 * 1024 * 1024
        with zipfile.ZipFile(src_zip, "r") as zf:
            infos = {zi.filename: zi for zi in zf.infolist()}
            if "backup.json" not in infos:
                raise ValueError("Invalid TaxPrep backup archive (missing backup.json).")
            total_uncompressed = sum(max(0, int(zi.file_size)) for zi in infos.values())
            if total_uncompressed > max_total_bytes:
                raise ValueError("Backup archive exceeds safe maximum uncompressed size.")
            if infos["backup.json"].file_size > max_entry_bytes:
                raise ValueError("Backup manifest exceeds safe size limit.")
            manifest = json.loads(zf.read("backup.json").decode("utf-8"))
            for item in manifest.get("returns", []):
                inp = TaxReturnInput.from_dict(item.get("input", {}))
                rec = self.db.create_return(inp)
                new_rid = rec["id"]
                ret_vault = vault_root / new_rid
                ret_vault.mkdir(parents=True, exist_ok=True)
                for doc in item.get("documents", []):
                    arc = doc.get("arc_name") or ""
                    new_doc_id = uuid.uuid4().hex[:12]
                    orig_name = Path(str(doc.get("original_filename", "doc.pdf"))).name
                    dest_file = ret_vault / f"{new_doc_id}_{orig_name}"
                    raw_bytes = b""
                    if arc and arc in infos and infos[arc].file_size <= max_entry_bytes:
                        raw_bytes = zf.read(arc)
                        write_vault_file_bytes(dest_file, raw_bytes, crypto=self.db.crypto)
                    sha = hashlib.sha256(raw_bytes).hexdigest() if raw_bytes else str(doc.get("sha256", ""))
                    self.db.add_document_record(
                        doc_id=new_doc_id,
                        return_id=new_rid,
                        doc_type=str(doc.get("doc_type", "OTHER")),
                        original_filename=orig_name,
                        stored_path=str(dest_file),
                        mime_type=str(doc.get("mime_type", "application/octet-stream")),
                        size_bytes=len(raw_bytes) if raw_bytes else int(doc.get("size_bytes", 0)),
                        sha256=sha,
                        parse_status=str(doc.get("parse_status", "needs_manual_review")),
                        extracted_fields=dict(doc.get("extracted_fields", {})),
                    )
                raw_tools = item.get("tools_data")
                if isinstance(raw_tools, dict):
                    for tk, tv in raw_tools.items():
                        if str(tk) in {"notes", "adder", "pending", "textodocx"} and tv is not None:
                            self.db.save_profile_tool(new_rid, str(tk), tv)
                imported_returns.append(rec)

        active = self.db.get_return(imported_returns[0]["id"]) if imported_returns else self.db.ensure_default_return()
        return {
            "cancelled": False,
            "imported_count": len(imported_returns),
            "returns": self.db.list_returns(),
            "active": self._compute_bundle(active),  # type: ignore[arg-type]
        }


def launch_desktop_app(headless_check: bool = False) -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BastidasTaxPrepLocal.TaxPrep2026")
        except Exception:
            pass
    webview2_dir = get_app_data_dir() / "webview2"
    webview2_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", str(webview2_dir))

    api = TaxPrepApi()
    boot = api.bootstrap()
    if headless_check:
        ret_count = len(boot.get("returns", []))
        locked_tag = ", locked=True" if boot.get("auth_required") else ""
        print(f"OK headless bootstrap: {boot['app_name']} v{boot['app_version']}, returns={ret_count}{locked_tag}")
        return 0

    ico_path = UI_DIR / "taxprep_2026.ico"
    if not ico_path.exists():
        alt_ico = UI_DIR.parent.parent / "build" / "taxprep_2026.ico"
        if alt_ico.exists():
            ico_path = alt_ico

    saved_theme = "dark" if str(boot.get("theme") or "light").strip().lower() == "dark" else "light"
    win_bg = "#0e1526" if saved_theme == "dark" else "#eef2f7"
    index_path = (UI_DIR / "index.html").resolve()
    window = webview.create_window(
        title=f"{APP_NAME} — U.S. Federal Income Tax (100% Offline)",
        url=index_path.as_uri(),
        js_api=api,
        width=1360,
        height=880,
        min_size=(640, 620),
        background_color=win_bg,
    )
    api.attach_window(window)
    webview.start(
        debug=False,
        storage_path=str(webview2_dir),
        icon=str(ico_path) if ico_path.exists() else None,
    )
    return 0


if __name__ == "__main__":
    is_check = "--headless-check" in sys.argv
    raise SystemExit(launch_desktop_app(headless_check=is_check))
