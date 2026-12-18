"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.31"
APP_RELEASE_DATE = "2026-12-18"
APP_RELEASE_NOTES_EN = "Major TextoDocx upgrade: offline ES/EN Hunspell dictionaries with Spanish accent restoration, inline red zigzag spellcheck underlines with hover-to-correct, left/right wrapped images with drag-to-resize, Open .docx & Recent Documents, integrated offline PDF viewer, and right-margin block controls; full local PDF engine migration (ReportLab + pypdfium2 + pypdf); and pre-save legal notice on Form 1040 Save-to-PC buttons in the Vault and PDF viewer."
APP_RELEASE_NOTES_ES = "Gran mejora en TextoDocx: diccionarios offline ES/EN con restauración de tildes y eñes, subrayado rojo en zigzag con corrección al pasar el cursor, imágenes alineadas con texto lateral y redimensión por esquina, Abrir .docx, Recientes, visor PDF integrado y controles de bloque en el margen derecho; migración completa del motor PDF local (ReportLab + pypdfium2 + pypdf); y aviso legal preventivo en los botones Guardar en PC del Form 1040 en la Bóveda y en el visor PDF."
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
