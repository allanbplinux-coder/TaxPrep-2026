"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.41"
APP_RELEASE_DATE = "2026-12-25"
APP_RELEASE_NOTES_EN = "Side-by-Side Workspace & Collapsible Sidebar Mode: Added a fixed top-left Toggle Sidebar button (Ctrl+B) to smoothly hide or restore the left navigation menu while preserving native Windows 11 Snap Layouts (Win + Left/Right) and TextoDocx Ctrl+B bold formatting. Lowered minimum window width to 640×620 px with automatic sidebar collapse below 880 px, an on-demand overlay drawer with quick close, a compact top-bar active profile indicator, and responsive compaction across KPI cards, Form 1040 Line-by-Line copy tables, forms, and Official IRS PDFs for effortless side-by-side filing with IRS Free File. Also added a matching '← Previous' wizard button below Individual IRS Forms on the Official IRS PDFs tab, verified by our permanent 48-test visual & functional audit gate."
APP_RELEASE_NOTES_ES = "Modo Lado a Lado y Barra Lateral Plegable: se agregó un botón fijo en la esquina superior izquierda (Ctrl+B) para ocultar o mostrar el menú lateral sin perder los Snap Layouts nativos de Windows 11 (Win + ← / →) ni el atajo Ctrl+B (Negrita) en TextoDocx. Se redujo el ancho mínimo de ventana a 640×620 px con ocultamiento automático por debajo de 880 px, menú superpuesto desplegable cuando lo necesites, encabezado compacto con el perfil activo y compactación responsiva de tarjetas KPI, tabla de copia rápida Línea por Línea 1040, formularios y PDFs Oficiales del IRS para trabajar cómodamente lado a lado con IRS Free File. Además, se añadió el botón estándar '← Anterior' debajo de Formularios Individuales del IRS, verificado en nuestra compuerta permanente de 48 pruebas."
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
