"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.29"
APP_RELEASE_DATE = "2026-12-17"
APP_RELEASE_NOTES_EN = "Full Light & Dark UI modernization across every screen, form, modal, Calculator, and TextoDocx (single-row compact toolbar, refined style rail, elevated US Letter sheet, unified buttons & discreet scrollbars); official TaxPrep Local branding with 1040 badge; AES-256-GCM encrypted per-profile storage & .zip backup for Notes, TextoDocx, Adder & Checklist; guided 3-step TextoDocx Save (Document Name -> PC/Vault -> Format); updated 10-step Guide + quick search in Guide & FAQs."
APP_RELEASE_NOTES_ES = "Modernización visual completa en modo claro y oscuro para todas las pantallas, formularios, botones, Calculadora y TextoDocx (barra superior en una sola fila, panel de estilos refinado, hoja Carta con profundidad y barras discretas); marca oficial TaxPrep Local con insignia 1040; cifrado AES-256-GCM por perfil y respaldo .zip para Notas, TextoDocx, Sumador y Lista de Pendientes; guardado guiado en TextoDocx (Título -> PC/Bóveda -> Formato); Guía paso a paso (10 pasos) y búsqueda rápida en Guía y FAQs."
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
