"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.32"
APP_RELEASE_DATE = "2026-12-20"
APP_RELEASE_NOTES_EN = "New 100% offline TaxPrep AI Assistant (floating resizable chat in Tools & shortcut inside Form 1040 FAQs) powered by a local SQLite FTS5 engine with 39 cited IRS Form 1040 & related federal/state-bridge legal topics, live RAM-only profile diagnostics (zero SSN exposure), 3-level smart query recovery, and a once-per-session scope notice; streamlined Document Vault with automatic 2-page PDF form detection (removed manual form-type dropdown) and quick inline re-tagging for scanned OTHER PDFs."
APP_RELEASE_NOTES_ES = "Nuevo Asistente IA Local de TaxPrep 100 % offline (chat flotante redimensionable en Herramientas y acceso directo en Preguntas Frecuentes 1040) con motor local SQLite FTS5, 39 temas citados del IRS y leyes federales/estatales conexas, diagnóstico en vivo en memoria RAM sin exponer SSN, recuperación inteligente en 3 niveles y aviso de alcance 1 vez por sesión; Bóveda de Documentos simplificada con autodetección automática en páginas 1–2 (sin desplegable manual) y re-etiquetado rápido en tarjeta para escaneos OTHER."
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
