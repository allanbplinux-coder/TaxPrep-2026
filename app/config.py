"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.35"
APP_RELEASE_DATE = "2026-12-21"
APP_RELEASE_NOTES_EN = "Modernized TaxPrep AI chat interface & sidebar visual polish (100% offline, full dark/light parity): cleaner chat hierarchy with softer user bubbles, narrower cards, and generous message spacing; editorial borderless welcome view; numbered steps without double bullets; lightweight follow-up chips (max 3) shown outside the card on the latest active turn only; uniform monochrome SVG icons across header controls and copy actions; unified chat composer bar with subtle focus ring and slim scrollbar; clean card footer grouping Source, Copy, and Action link; larger 52px TaxPrep Local sidebar brand header; and dedicated tag icon for Schedule 1 & 1-A."
APP_RELEASE_NOTES_ES = "Modernización de la interfaz de TaxPrep IA y pulido visual del menú lateral (100 % offline, paridad total modo oscuro y claro): jerarquía de chat más limpia con burbujas suaves, tarjetas menos anchas y mayor aire entre mensajes; bienvenida editorial sin caja pesada; pasos numerados sin doble viñeta; máximo 3 preguntas sugeridas ligeras fuera de la tarjeta y solo en el último turno; iconos SVG monocromáticos uniformes en cabecera y acciones; barra de entrada unificada con foco sutil y scrollbar fino; pie de tarjeta limpio con Fuente, Copiar y enlace de acción; encabezado ampliado (logo 52 px) en la barra lateral e icono dedicado 🏷️ para Schedule 1 y 1-A."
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
