"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.44"
APP_RELEASE_DATE = "2026-12-26"
APP_RELEASE_NOTES_EN = "2026 Form W-4 & IRS Publication 15-T Withholding Planner Overhaul: Complete IRS 2026 compliance with official Pub. 15-T Percentage Method projections, unified Form 1040 Tax Table parity, Step 1 pay frequency (52/26/24/12), remaining pay periods (with 0-period guard & quick YTD presets), pre-tax payroll deductions without Step 4(b) duplication, W-2 Box 1 & Box 2 bridge with per-field origin badges & Clear draft button, Step 2 mutually exclusive modes (2a/2b/2c) with fixed decimal brackets & Secondary Job W-4 PDF export, strict Step 3 under-17 CTC age audit ($2,200 / $500) with Form 1040 inheritance badge, 15-line Step 4(b) Deductions Worksheet auto-synced from Schedule A / 1098, official 2026 Exempt checkbox (clearing Steps 2-4), IRS Notice 1392 (NRA) support, field-by-field PDF map, and 52 permanent automated & Playwright visual tests."
APP_RELEASE_NOTES_ES = "Actualización Integral del Planificador Formulario W-4 (2026) y Publicación 15-T del IRS: Cumplimiento completo IRS 2026 con proyecciones oficiales Pub. 15-T, paridad exacta con la Tabla de Impuestos del Form 1040, frecuencia de pago (52/26/24/12), periodos restantes (con protección para 0 periodos y botones rápidos YTD), deducciones pre-tax sin duplicación en Paso 4(b), puente directo desde W-2 (Casilla 1 y 2) con etiquetas de origen y botón Limpiar borrador, selector excluyente Paso 2 (2a/2b/2c) con tablas decimales corregidas y exportación PDF para 2do Empleo, validación estricta de edad <17 en Paso 3 ($2,200 / $500) con insignia Desde perfil 1040, Hoja de Deducciones Paso 4(b) de 15 líneas autosincronizada desde Schedule A / 1098, casilla oficial Exempt 2026 (dejando Pasos 2-4 en blanco), soporte Aviso 1392 (NRA), mapa PDF campo por campo y 52 pruebas automáticas y visuales Playwright permanentes."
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
