"""Local paths and application constants."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TaxPrep Local"
APP_VERSION = "1.3.37"
APP_RELEASE_DATE = "2026-12-22"
APP_RELEASE_NOTES_EN = "IRS official 2026/2027 updates, 3-layer tax-engine audit fixes, Side-by-Side PDF / UX polish & pre-build 43-test verification gate: official final 2026 Form 8962 and Schedule D templates; official IRS Rev. Proc. 2026-35 & Notice 2026-66 Tax Year 2027 rules ($16,600/$33,200 std ded, $2,300 CTC, $192,300 SS base); 2026 mid-year mileage presets (Jan–Jun $0.725 / Jul–Dec $0.76 via Announcement 2026-11) with improved ES/EN TaxPrep AI mileage routing; geometric blue-box PDF text selection (preserves spaces & never crosses into adjacent form boxes), single Move toggle + Spacebar pan shortcut; high-contrast dark pen cursor on signature pads; Spouse Signature shown only for MFJ; Third-Party Designee tooltip, collapsible fields & expanded AI guidance; Exported PDFs shortcut in Vault; disabled red browser spellcheck on tax fields; fixed EIC Medicaid waiver sign, MFJ spouse-SSN CTC, MFJ spousal IRA earned-income cap, $350 2026 Educator Expense label, and automatic 43-test pre-build quality gate."
APP_RELEASE_NOTES_ES = "Actualizaciones oficiales IRS 2026/2027, correcciones de auditoría fiscal de 3 capas, pulido del visor PDF/formularios y compuerta automática de 43 pruebas antes de compilar: plantillas finales 2026 de Form 8962 y Schedule D; cifras oficiales IRS Rev. Proc. 2026-35 y Notice 2026-66 para 2027 ($16,600/$33,200 ded. estándar, CTC $2,300, base SS $192,300); botones rápidos de millaje 2026 en dos semestres (Ene–Jun $0.725 / Jul–Dic $0.76 según Announcement 2026-11) y mejora de respuestas de millaje ES/EN en TaxPrep IA; selección por recuadro azul en visor PDF (respeta espacios y nunca invade cuadros vecinos) con interruptor único Mover + barra espaciadora; cursor de bolígrafo oscuro en firmas; Firma del Cónyuge solo para MFJ; tooltip, campos desplegables y guía en TaxPrep IA para Tercero Autorizado; acceso a Carpeta de PDFs Exportados en Bóveda; sin subrayado rojo del navegador en casillas; corrección de EIC Medicaid, CTC en MFJ con SSN del cónyuge, tope IRA MFJ, etiqueta $350 Educador 2026 y suite permanente de 43 pruebas."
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
