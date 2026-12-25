"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.40"
APP_RELEASE_DATE = "2026-12-24"
APP_RELEASE_NOTES_EN = "Major TaxPrep AI Assistant reasoning, coaching, Copilot Glass UI, and native Windows Voice Typing upgrade: TaxPrep AI now features causal 'Why?' diagnostics (exact mortgage/Schedule A dollar gap, refund/balance withholding & SE tax breakdown, CTC/EIC eligibility reasons), a live RAM Tax Optimizer ranking real legal savings (HOH vs. Single, Traditional IRA, HSA, Line 12f cash charity, Schedule 1-A) with clear informational disclaimers, a direct Filing Status Comparator (Single vs. HOH, MFJ vs. MFS), compound multi-variable What-If simulations, a Form W-4 Step 4(c) per-paycheck withholding advisor, true multi-turn conversational memory, an interactive step-by-step Form 1040 Guided Coach that inspects live profile progress in RAM, a safe basic arithmetic evaluator with a 1-click Open Calculator button, 59 curated IRS 2026 topics (including missing W-2 / Form 4852, W-2 vs. 1099 work expenses, Deduction vs. Credit, IRS refund timing & tracking, and transparent offline security/model answers), colloquial ES/EN & typo tolerance, a modernized Copilot Glass chat design (Dark & Light parity), native Windows Voice Typing (Win + H) microphone buttons in both TaxPrep AI and TextoDocx with smart keyboard-layout guidance, and an expanded permanent 48-test pre-build gate auditing 420+ clickable AI chips, zero PII leaks, zero RAM mutation, Basic Calculator, and 2026 Mileage Adder."
APP_RELEASE_NOTES_ES = "Gran actualización de razonamiento, Copiloto interactivo, diseño Copilot Glass y dictado por voz en TaxPrep IA: ahora ofrece diagnóstico causal ('¿Por qué?' con brecha exacta de hipoteca/Schedule A, causas de reembolso o saldo a pagar y reglas de CTC/EIC), Optimizador Fiscal en RAM con oportunidades reales de ahorro legal (HOH vs. Soltero, IRA Tradicional, HSA, Caridad Línea 12f y Schedule 1-A) con nota informativa clara, Comparador directo de Estado Civil (Soltero vs. HOH, MFJ vs. MFS), simulaciones combinadas multi-variable, ayudante de retención W-4 Paso 4(c) por cheque, memoria conversacional de varios turnos, Copiloto Interactivo Paso a Paso en vivo que revisa tu avance en RAM y arma un plan personalizado, evaluador aritmético seguro con botón directo 'Abrir Calculadora', 59 temas oficiales del IRS 2026 (incluyendo W-2 faltante/Form 4852, uniformes/combustible W-2 vs. 1099, Deducción vs. Crédito, plazos y rastreo de reembolso del IRS, seguridad AES-256 y motor híbrido 100 % offline), comprensión coloquial y de errores ortográficos, nueva interfaz Copilot Glass para TaxPrep IA (Modo Oscuro y Claro), botón de micrófono con Dictado de Windows (Win + H) en TaxPrep IA y TextoDocx con detección inteligente del idioma de teclado, y compuerta permanente de 48 pruebas auditando 420+ chips clicables, cero fugas PII, Calculadora Básica y Sumadora de Millas 2026."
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
