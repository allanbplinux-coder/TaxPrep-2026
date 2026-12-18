"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.30"
APP_RELEASE_DATE = "2026-12-18"
APP_RELEASE_NOTES_EN = "Symmetrical single-row top bar with 4 geometric SVG buttons (Lock, 1040 FAQs, Tools & Settings); single-line Tools dropdown; full Light & Dark polish for Amount/Mileage Adder, Days & Months, Format Validator (custom dropdown), Missing Docs, and Quick Notes (custom corner resize handle); fixed duplicate password eye in WebView2, ultra-thin 5px scrollbars without arrows, refined Settings & New Profile modals with custom dropdowns, and updated 11-step Guide starting with Create Profile."
APP_RELEASE_NOTES_ES = "Barra superior simétrica en una sola línea con 4 iconos SVG geométricos (Candado, FAQs 1040, Herramientas y Ajustes); menú de Herramientas en una sola línea; acabado moderno en modo claro y oscuro para Sumadora, Días y Meses, Validador (desplegable propio), Documentos Pendientes y Bloc de Notas (redimensión discreta en esquina); corrección de ojo duplicado en contraseñas, scrollbars finos de 5px sin flechas, modales Ajustes y Nuevo Perfil refinados y Guía de 11 pasos iniciando en Crear Perfil."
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
