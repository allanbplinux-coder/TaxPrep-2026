"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.38"
APP_RELEASE_DATE = "2026-12-23"
APP_RELEASE_NOTES_EN = "Streamlined 6-step Form 1040 workflow, in-RAM PDF previews for all 19 individual IRS forms & Liability Waiver, wide Tools Planner modal & 109-term TaxPrep AI Glossary: app now starts on Personal & Dependents followed by Documents (Vault) right before Income; Pre-Export Checklist now tracks live Line-by-Line 1040 Summary verification (auto-resets if numbers change); collapsible Individual IRS Forms section with live 'Has data' badges, 'All | With data' quick filter, and zero-Vault-clutter in-RAM View previews; W-4, 1040-ES, Form 4868 & Form 9465 Planner moved to Tools in a wide rectangular modal with interactive 'How to use' info pills and View PDF buttons (Missing Docs removed); single-row Vault card buttons with uniform SVG icons; larger centered TaxPrep AI window (740x630) with Expand/Restore toggle, 'What can I ask you?' guide, 109 bilingual IRS/app/checkbox glossary terms (817 aliases with typo tolerance), and 45-test pre-build quality gate."
APP_RELEASE_NOTES_ES = "Flujo simplificado de 6 pasos para el Form 1040, vista previa PDF en RAM en las 19 formas individuales y Exención, Planificador en modal amplio y Diccionario TaxPrep IA ampliado a 109 términos: la app abre en Datos Personales y Dependientes seguido de Documentos (Bóveda) justo antes de Ingresos; la Lista Pre-Exportación ahora verifica el Resumen Línea por Línea 1040 (se reinicia sola si cambian los montos); bloque desplegable plegado de Formularios Individuales con etiquetas 'Con datos', filtro rápido 'Todos | Solo con datos' y botones 'Ver' en RAM; Planificador W-4, 1040-ES, 4868 y 9465 reubicado en Herramientas en modal rectangular amplio con pastillas '¿Para qué sirve?' y botones 'Ver' (eliminando Documentos Pendientes); botones de tarjetas de Bóveda en una sola fila simétrica con íconos SVG; TaxPrep IA más grande y centrado (740x630) con botón expandir/restaurar, guía '¿Qué te puedo preguntar?', 109 términos y casillas del diccionario bilingüe (817 alias con tolerancia ortográfica) y compuerta automática de 45 pruebas."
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
