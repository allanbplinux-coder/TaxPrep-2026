"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep 2026"
APP_VERSION = "1.3.28"
APP_RELEASE_DATE = "2026-12-16"
APP_RELEASE_NOTES_EN = "Polished TextoDocx studio: Word-like blank page with blinking caret, guided 2-step Save dialog (PC .docx/.pdf & encrypted Vault PDF, Ctrl+S), clean right-click Copy/Cut/Paste across all floating tools, crisp accented PDF/DOCX exports without raw HTML tags, high-contrast drag hand, full ES/EN tooltips, and updated bilingual EULA intellectual property terms."
APP_RELEASE_NOTES_ES = "Mejoras clave en TextoDocx: hoja inicial limpia estilo Word con cursor parpadeando, botón Guardar guiado en 2 pasos (PC .docx/.pdf y Bóveda PDF cifrado, Ctrl+S), clic derecho Copiar/Cortar/Pegar en todas las herramientas, exportación .docx/.pdf impecable con acentos y saltos de línea exactos, manita de arrastre visible, descripciones ES/EN en cada botón y cláusula 6 bilingüe del EULA actualizada."
MICROSOFT_STORE_URL = "https://apps.microsoft.com/detail/9P1TG0PH7JL8"
APP_PUBLISHER = "Bastidas TaxPrep Local"
APP_COPYRIGHT = "© 2026 Bastidas TaxPrep Local. All rights reserved."

IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT_DIR = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR)) if IS_FROZEN else ROOT_DIR

TEMPLATES_DIR = BUNDLE_DIR / "templates"
DATA_DIR = BUNDLE_DIR / "data"
UI_DIR = (BUNDLE_DIR / "app" / "ui") if IS_FROZEN else (Path(__file__).resolve().parent / "ui")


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
