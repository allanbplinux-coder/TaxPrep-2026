"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.45"
APP_RELEASE_DATE = "2026-12-26"
APP_RELEASE_NOTES_EN = "2026 IRS Planner Suite Completion (Forms 1040-ES, 4868 & 9465): Upgraded Form 1040-ES with 2025 Safe Harbor indicator (90% vs. 100%/110% + 'Not entered' badge), withholding vs. net balance breakdown, Line 11c Tax Rate Schedules vs. Tax Table tooltip, Qualified Farmer/Fisherman 66⅔% single Jan-15 schedule, dynamic Past-due / Next-due voucher badges, non-blocking $0 PDF notice, and Clear button; upgraded Form 4868 with official IRS Line 8 (Jun 15 → Oct 15) & Line 9 (Jun 15 → Dec 15) deadlines, remaining unpaid balance & filing-vs-payment warnings, $0 balance notice, and Clear button; redesigned Form 9465 into a 2-column executive layout with exposed Line 6 prior balances, fixed $0 OPA eligibility label, 72-month minimum warning with 1-click Apply, >$25k Direct Debit & 9-digit routing validation, Clear button, and 54 permanent automated & Playwright tests."
APP_RELEASE_NOTES_ES = "Suite Completa de Planificadores IRS 2026 (Formularios 1040-ES, 4868 y 9465): Form 1040-ES mejorado con indicador Safe Harbor 2025 (90% vs. 100%/110% e insignia 'No capturado'), desglose de retenciones vs. saldo neto, tooltip en Línea 11c (escala continua vs. Tax Table), calendario especial Agricultor/Pescador 66⅔% (1 pago 15 ene), insignias dinámicas Fecha pasada / Próximo vencimiento, aviso no bloqueante PDF en $0 y botón Limpiar; Form 4868 con fechas oficiales IRS Línea 8 (15 jun → 15 oct) y Línea 9 (15 jun → 15 dic), saldo remanente sin pagar, alerta declarar vs. pagar, nota saldo $0 y botón Limpiar; Form 9465 rediseñado en 2 columnas con Línea 6 visible, corrección de elegibilidad OPA en saldo $0, alerta >72 meses con botón Aplicar en 1 clic, validación Débito Directo >$25k y ruta de 9 dígitos, botón Limpiar y 54 pruebas automáticas y Playwright permanentes."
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
