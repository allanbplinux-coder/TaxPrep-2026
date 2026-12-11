"""Generate PyInstaller VSVersionInfo and Inno Setup metadata from app/config.py."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import APP_COPYRIGHT, APP_NAME, APP_PUBLISHER, APP_VERSION


def _parse_ver_tuple(ver: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in ver.split(".") if p.isdigit()]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def main() -> None:
    ver_tuple = _parse_ver_tuple(APP_VERSION)
    ver_str = ".".join(str(x) for x in ver_tuple)

    vs_content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={ver_tuple},
    prodvers={ver_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', {APP_PUBLISHER!r}),
          StringStruct('FileDescription', {f'{APP_NAME} - Offline U.S. Federal Tax Prep'!r}),
          StringStruct('FileVersion', {ver_str!r}),
          StringStruct('InternalName', 'TaxPrep2026'),
          StringStruct('LegalCopyright', {APP_COPYRIGHT!r}),
          StringStruct('OriginalFilename', 'TaxPrep2026.exe'),
          StringStruct('ProductName', {APP_NAME!r}),
          StringStruct('ProductVersion', {ver_str!r}),
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    out_vs = Path(__file__).resolve().parent / "version_info.txt"
    out_vs.write_text(vs_content, encoding="utf-8")

    iss_defs = (
        f'; Auto-generated from app/config.py\n'
        f'#ifndef MyAppName\n  #define MyAppName "{APP_NAME}"\n#endif\n'
        f'#ifndef MyAppVersion\n  #define MyAppVersion "{APP_VERSION}"\n#endif\n'
        f'#ifndef MyAppPublisher\n  #define MyAppPublisher "{APP_PUBLISHER}"\n#endif\n'
        f'#ifndef MyAppCopyright\n  #define MyAppCopyright "{APP_COPYRIGHT}"\n#endif\n'
    )
    out_iss = Path(__file__).resolve().parent / "version_defs.iss"
    # UTF-8 with BOM ensures Inno Setup 6 preserves copyright symbol cleanly
    out_iss.write_text(iss_defs, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
