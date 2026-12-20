"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.33"
APP_RELEASE_DATE = "2026-12-20"
APP_RELEASE_NOTES_EN = "UI, privacy & accuracy polish across all screens: password masking with show/hide toggle for SSN & ITIN in the Format Validator (auto-clears on close), fixed topbar tooltip stacking and hidden ghost tooltips while Tools menu is open, crisp accounting borders on Form 1040 subtotal rows in Dark Mode, Spanish localization of 1040-ES/4868 dates, updated 2026 IRS business mileage rate ($0.725/mi Jan–Jun · $0.76/mi Jul–Dec) in the Adder, uniform form-grid/button/Vault/TextoDocx alignment, plus the 100% offline TaxPrep AI Assistant and streamlined 2-page Vault auto-detection."
APP_RELEASE_NOTES_ES = "Pulido visual, de privacidad y precisión en todas las pantallas: ocultamiento tipo contraseña con botón de ojito para SSN e ITIN en el Validador (borra al cerrar), corrección de capas en tooltips de la barra superior y eliminación de tooltips detrás del menú Herramientas, filas de subtotal en Resumen 1040 limpias en Modo Oscuro, fechas de Vouchers 1040-ES y 4868 traducidas al español, tarifa oficial de millaje IRS 2026 ($0.725/mi Ene–Jun · $0.76/mi Jul–Dic) en la Sumadora, alineación uniforme en formularios, Bóveda y TextoDocx, además del Asistente IA TaxPrep 100% offline y autodetección de 20 formas en Bóveda."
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
