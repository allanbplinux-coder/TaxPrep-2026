"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.43"
APP_RELEASE_DATE = "2026-12-25"
APP_RELEASE_NOTES_EN = "Drag & Drop File Import for Vault & TextoDocx: Drag and drop one or multiple tax PDFs or .docx files straight from Windows File Explorer into Documents Vault (or select both .pdf and .docx from the native file picker)—tax PDFs are AES-256-GCM encrypted and auto-detected across all 20 supported IRS forms, while .docx documents are automatically converted to clean US Letter PDFs and stored encrypted in Vault. TextoDocx now also supports dragging and dropping .docx files to open directly for editing and images (.png, .jpg, .webp) to insert as image blocks, with global WebView2 navigation protection and a permanent pywebview file-filter validation guard across all 49 automated tests."
APP_RELEASE_NOTES_ES = "Arrastrar y Soltar (Drag & Drop) en Bóveda y TextoDocx: ahora puedes arrastrar uno o varios archivos PDF fiscales o .docx directamente desde el Explorador de Windows a la Bóveda de Documentos (o elegir tanto .pdf como .docx desde el selector nativo)—los PDFs fiscales se cifran con AES-256-GCM y se autodetectan entre las 20 formas oficiales del IRS, mientras que los .docx se convierten automáticamente a PDF Carta limpio y se guardan cifrados en Bóveda. TextoDocx también permite soltar archivos .docx para abrirlos al instante y soltar imágenes (.png, .jpg, .webp) para insertarlas como bloques, con protección global en WebView2 y 49 pruebas automáticas permanentes."
MICROSOFT_STORE_URL = "https://apps.microsoft.com/detail/9P1TG0PH7JL8"
APP_PUBLISHER = "Bastidas TaxPrep Local"
APP_COPYRIGHT = "© 2026 Bastidas TaxPrep Local. All rights reserved."

IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT_DIR = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR)) if IS_FROZEN else ROOT_DIR

TEMPLATES_DIR = BUNDLE_DIR / "templates"
DATA_DIR = BUNDLE_DIR / "data"
UI_DIR = (BUNDLE_DIR / "app" / "ui") if IS_FROZEN else (Path(__file__).resolve().parent / "ui")


def get_dictionaries_dir() -> Path:
    """Return directory containing bundled offline ES/EN Hunspell dictionaries."""
    return (BUNDLE_DIR / "app" / "dictionaries") if IS_FROZEN else (Path(__file__).resolve().parent / "dictionaries")


def get_app_data_dir() -> Path:
    """Return local user data directory (uses %LOCALAPPDATA%\\TaxPrep2026 when installed/frozen)."""
    override = os.environ.get("TAXPREP_DATA_DIR")
    if override:
        path = Path(override)
    elif IS_FROZEN or bool(getattr(sys, "frozen", False)):
        local_app = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        path = (Path(local_app) / "TaxPrep2026") if local_app else (Path.home() / "TaxPrep2026")
    else:
        path = ROOT_DIR / "user_data"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            path = Path(local_app) / "TaxPrep2026"
            path.mkdir(parents=True, exist_ok=True)
        else:
            raise
    return path


def get_vault_dir() -> Path:
    """Return directory for attached W-2 / 1099 / generated PDFs."""
    vault = get_app_data_dir() / "vault"
    vault.mkdir(parents=True, exist_ok=True)
    return vault


def get_exports_dir() -> Path:
    """Return directory for generated official PDFs."""
    exports = get_app_data_dir() / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    return exports
