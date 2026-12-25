"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.42"
APP_RELEASE_DATE = "2026-12-25"
APP_RELEASE_NOTES_EN = "Glossy 3D Executive UI Polish & Smarter Voice Typing: Upgraded all interactive buttons across TaxPrep Local, active sidebar tabs, Pre-Export Checklist buttons, the TP 1040 app logo tile, Basic Calculator keys, and TextoDocx controls with a cohesive pure-CSS Glossy 3D Executive finish in both Dark and Light modes. Added the glossy TP 1040 logo to TextoDocx, moved the Dictate button to the bottom-right status bar beside ES | EN, fixed contenteditable IME/composition handling so Windows Voice Typing (Win + H) never drops words mid-sentence, and added automatic Windows keyboard-language mismatch warnings with a 1-click Windows Language settings shortcut."
APP_RELEASE_NOTES_ES = "Nuevo acabado Glossy 3D Ejecutivo y Dictado por Voz más inteligente: se renovaron todos los botones interactivos de TaxPrep Local, la pestaña activa del menú lateral, los botones de la Lista de Verificación Pre-Exportación, el logo TP 1040, las teclas de la Calculadora Básica y los controles de TextoDocx con acabado Glossy 3D Ejecutivo en Modo Oscuro y Modo Claro (100 % CSS puro). Además, se añadió el logo glossy a TextoDocx, se movió el botón Dictar a la barra inferior junto a ES | EN, se protegió la composición IME para que el dictado de Windows (Win + H) no pierda palabras a mitad de frase, y se agregó detección automática de desajuste de idioma de teclado con acceso directo en 1 clic a Idioma de Windows."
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
