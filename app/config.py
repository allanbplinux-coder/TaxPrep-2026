"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.34"
APP_RELEASE_DATE = "2026-12-21"
APP_RELEASE_NOTES_EN = "Major TaxPrep AI Local Reasoning & UX upgrade (100% offline, 0 MB bloat): live RAM 'What-If' Form 1040 scenario simulator (wages, 1099-NEC, dependents, IRA/HSA, mortgage, charity, tips/overtime & filing status switches with zero saved-return mutation and smart empty-income guidance), multi-turn conversational memory, open-profile personalization, compound 2-topic synthesis, built-in 34-term bilingual Tax & App-Field Glossary, IRS paper vs. digital signature rules (40 topics), natural greetings & off-topic guard, fast typing effect with one-click copy, sidebar quick-access AI button, Step-by-Step Guide consolidated inside FAQs (?), and responsive Export/Official Links layout."
APP_RELEASE_NOTES_ES = "Gran mejora de razonamiento y fluidez en TaxPrep IA (100% offline, 0 MB extra): simulador Form 1040 '¿Qué pasa si…?' en RAM (salarios, 1099-NEC, dependientes, IRA/HSA, hipoteca, caridad, propinas/horas extra y cambio de estado civil sin tocar tu declaración y con aviso inteligente si faltan ingresos), memoria conversacional multi-turno, personalización al perfil abierto, síntesis de preguntas compuestas, Diccionario Fiscal y de Campos bilingüe (34 entradas), guía oficial de firma digital vs. tinta en papel (40 temas), saludos naturales y filtro fuera de tema, efecto de escritura rápida con botón copiar, acceso directo al Asistente IA en la barra lateral, Guía Paso a Paso unificada en Preguntas Frecuentes (?) y layout responsivo en Exportación."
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
