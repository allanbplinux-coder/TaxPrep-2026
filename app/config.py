"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.39"
APP_RELEASE_DATE = "2026-12-24"
APP_RELEASE_NOTES_EN = "Major TextoDocx PDF/DOCX engine upgrade, zero-flash Dark/Light startup, enhanced IRS Free File Copy Hub in Line-by-Line Form 1040 Summary, stronger sensitive-field privacy, and 47-test visual pre-build quality gate: TextoDocx now renders with real Windows TrueType fonts (Arial, Calibri, Georgia, Times New Roman with native €, — and • bullets), true full justification, keep-with-next headings (no orphan titles), proportional tables with inline bold/italic/links and repeated headers across pages, lossless centered image caption round-trip, discreet multi-page numbering (Page X of Y), live in-RAM PDF preview from View PDF, mailto: link support, and refined ES/EN spellcheck; Line-by-Line 1040 Summary redesigned for side-by-side IRS Free File entry with 'Only with data' tab filtering, new Personal Info & Entered Forms (W-2, 1098, 1099) tabs, 'Hide $0 lines' enabled by default, masked SSN/IP PIN/Bank Account with eye toggle, and green ✓ copied-row tracking; instant flash-free startup matching the saved theme; Bank Account (35d) and IRS IP PIN inputs masked with eye toggle; and permanent 47-test pre-build gate including automated Playwright Dark/Light visual & UI audit."
APP_RELEASE_NOTES_ES = "Gran mejora del motor PDF/DOCX de TextoDocx, arranque instantáneo sin destello blanco, nuevo centro de copiado rápido para IRS Free File en el Resumen Línea por Línea 1040, mayor privacidad en datos sensibles y compuerta de 47 pruebas con auditoría visual: TextoDocx ahora usa fuentes TrueType reales de Windows (Arial, Calibri, Georgia y Times New Roman con soporte nativo de €, — y viñetas •), justificado real, cero títulos huérfanos, tablas proporcionales con formato inline y repetición automática de encabezados al cruzar página, round-trip sin pérdidas en pies de foto de imágenes centradas, numeración discreta de páginas (Página X de Y), vista previa instantánea en RAM desde Ver PDF, soporte de enlaces mailto: y corrector ES/EN afinado; Resumen Línea por Línea 1040 renovado para copiar hacia IRS Free File con filtro 'Solo con datos', nuevas pestañas Datos Personales y Formularios (W-2, 1098, 1099), 'Ocultar líneas en $0' activo por defecto, SSN/IP PIN/Cuenta Bancaria ocultos con ojo 👁 y marca ✓ verde por fila copiada; arranque directo al tema guardado sin destello; campos 35d. Número de Cuenta e IP PIN protegidos con ojo 👁; y compuerta permanente de 47 pruebas con auditoría visual Playwright en Modo Oscuro y Claro."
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
