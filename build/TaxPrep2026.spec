# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "templates"), "templates"),
    (str(ROOT / "data"), "data"),
    (str(ROOT / "app" / "ui"), "app/ui"),
    (str(ROOT / "app" / "dictionaries"), "app/dictionaries"),
]
binaries = []
hiddenimports = [
    "webview",
    "webview.platforms.edgechromium",
    "pythonnet",
    "clr_loader",
    "pypdfium2",
    "pypdf",
    "reportlab",
    "enchant",
    "spellchecker",
]

import spellchecker as _sc_pkg
_sc_res = Path(_sc_pkg.__file__).resolve().parent / "resources"
for _lang_gz in ("en.json.gz", "es.json.gz"):
    _gz_path = _sc_res / _lang_gz
    if _gz_path.exists():
        datas.append((str(_gz_path), "spellchecker/resources"))

for pkg in ("webview", "pypdfium2", "enchant"):
    p_datas, p_bins, p_hidden = collect_all(pkg)
    datas += p_datas
    binaries += p_bins
    hiddenimports += p_hidden

a = Analysis(
    [str(ROOT / "run_app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest", "tkinter", "playwright"],
    noarchive=False,
)
pyz = PYZ(a.pure)

_ver_file = ROOT / "build" / "version_info.txt"

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TaxPrep2026",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "build" / "taxprep_2026.ico"),
    version=str(_ver_file) if _ver_file.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="TaxPrep2026",
)
