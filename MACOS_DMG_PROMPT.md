# Guía y Prompt para Compilar TaxPrep 2026 en macOS (Apple Silicon M1 — `.dmg`)

> **Cómo usar este archivo en tu MacBook Air M1 (para el usuario):**
> 1. Copia la carpeta `IRS proyecto` desde el USB a tu Mac (por ejemplo, en `~/Documents/IRS proyecto`).
> 2. Abre esa carpeta en **Google Antigravity** (versión Apple Silicon).
> 3. Escribe en el chat exactamente esto:
>    > **`Lee el archivo MACOS_DMG_PROMPT.md y ejecuta paso a paso todo lo necesario para adaptar, probar y compilar el instalador .dmg en esta MacBook Air M1.`**

---

## Prompt y Especificación Técnica para el Agente en macOS (Antigravity M1)

**Objetivo:** Adaptar esta aplicación de escritorio Python (`pywebview` + `pypdfium2` + `reportlab` + `pypdf` + SQLite) para **macOS Apple Silicon (`arm64`)**, verificar que todas las pruebas pasen, compilar `TaxPrep2026.app` con PyInstaller y empaquetar el instalador offline `installer/TaxPrep2026_v<APP_VERSION>_macOS_arm64.dmg`.

### Contexto exacto del proyecto (estado v1.3.14 desde Windows)
- **Marca / Copyright:** `APP_NAME = "TaxPrep 2026"`, `APP_VERSION = "1.3.2"`, `APP_PUBLISHER = "Bastidas TaxPrep Local"`, `APP_COPYRIGHT = "© 2026 Bastidas TaxPrep Local. All rights reserved."` (definidos en `app/config.py`). Incluye soporte completo para Form 1040, Schedules A, C, D, SE, 1, 1-A, 2, 3, Form 8962 (1095-A), Form 1099-B, Form W-4, Form 1040-ES, Form 4868, Form 9465, Exención Bilingüe, SSN oculto por defecto con botón individual, Modo Claro / Oscuro, bloqueo por Usuario y Contraseña (`PBKDF2-HMAC-SHA256`), botón rápido `🔒`, Ajustes (`⚙️`) con Respaldo portátil (`.zip`) y Términos (`data/EULA_bilingual.txt`), tarjetas flotantes instantáneas de ayuda y Guía de 9 pasos con salto directo a Ajustes.
- **Regla estricta del propietario sobre PDFs:** NO estampar avisos de `©` ni marcas comerciales dentro de ningún PDF generado (ni formularios oficiales del IRS ni el PDF bilingüe de Exención de Responsabilidad / Liability Waiver). El aviso `©` va únicamente en el pie de la barra lateral de la UI (`app/ui/index.html` + `app/ui/i18n.js`) y en los metadatos del `.app` (`Info.plist`).
- **Arquitectura multi-año offline:** `data/rules_2026.json` y `data/rules_2027.json` cargados por `app/engine/rules_loader.py` + `templates/*.pdf`. Todo debe quedar empaquetado dentro del `.app` sin llamadas automáticas a internet.

---

### Paso 1: Crear entorno Python nativo para Apple Silicon (`arm64`)
1. Confirmar arquitectura y Python en la Mac:
   ```bash
   uname -m          # debe mostrar arm64
   python3 --version # recomendado Python 3.12+
   ```
2. Crear `.venv` nuevo (NO reutilizar entornos de Windows) e instalar dependencias:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   pip install pyinstaller pyobjc-framework-Cocoa pyobjc-framework-WebKit
   ```
   *(Opcional para OCR de fotos/escaneos en Mac: `pip install pyobjc-framework-Vision` o comprobar si `tesseract` está disponible).*

---

### Paso 2: 4 adaptaciones concretas de código para `sys.platform == "darwin"`
Mantener compatibilidad total con Windows (`os.name == "nt"`) para que el mismo código fuente sirva en ambas plataformas:

1. **`app/config.py` (`get_app_data_dir()`):**
   - Cuando `IS_FROZEN` y `sys.platform == "darwin"`, usar la ruta estándar de macOS:
     `Path.home() / "Library" / "Application Support" / "TaxPrep2026"`
   - En fallback `except OSError:` también respaldar en `~/Library/Application Support/TaxPrep2026` si `sys.platform == "darwin"`.

2. **`app/main.py` (abrir PDFs, carpetas y diálogos Cocoa):**
   - Importar `subprocess`.
   - Crear un helper pequeño `_open_with_os(path: Path | str)` y usarlo en `open_document()`, `_finalize_pdf_export()` y `open_exports_folder()`:
     - `if os.name == "nt": os.startfile(str(path))`
     - `elif sys.platform == "darwin": subprocess.run(["open", str(path)], check=False)`
   - Revisar `create_file_dialog` en `pick_and_attach_document()` y `_resolve_export_dest()` con `pywebview` Cocoa en macOS: verificar que el formato de `file_types` (por ejemplo `'PDF Document (*.pdf)'`) funcione sin errores en el backend Cocoa de `pywebview >= 6.2.0` (algunas versiones de macOS Cocoa prefieren extensiones sin paréntesis complejos si falla el filtro; probar en vivo).

3. **`app/documents/parser.py` (OCR de imágenes JPG/PNG en macOS):**
   - Los PDFs digitales (`pypdfium2` + `pypdf`) ya funcionan igual en macOS.
   - `_ocr_image_windows(image_path)` actualmente invoca `powershell.exe` con `Windows.Media.Ocr`.
   - En `_extract_text_from_file()`, cuando `sys.platform == "darwin"`, usar una función `_ocr_image_macos(path)` basada en **Apple Vision (`VNRecognizeTextRequest` vía `pyobjc-framework-Vision`)** o `tesseract` como fallback, devolviendo `""` de forma segura si ninguno está disponible.

4. **Ícono macOS (`.icns`) y PyInstaller `BUNDLE`:**
   - Generar `build/taxprep_2026.icns` a partir de `app/ui/logo.png` (que mide 22 KB en `app/ui/`), usando `sips` + `iconutil` (creando `taxprep_2026.iconset` con tamaños 16, 32, 64, 128, 256, 512, 1024 `@1x`/`@2x`) o Pillow.
   - Crear `build/TaxPrep2026_mac.spec`:
     - Incluir `datas`: `templates/`, `data/`, `app/ui/`, `app/dictionaries/`.
     - Usar `collect_all("webview")`, `collect_all("pypdfium2")` y `collect_all("enchant")`.
     - **NO** incluir `pythonnet` ni `clr_loader` (son exclusivos de Windows WebView2).
     - En `EXE(...)`, `exclude_binaries=True`, `console=False`, `icon="build/taxprep_2026.icns"`, `target_arch="arm64"`.
     - Agregar `COLLECT(...)` y `BUNDLE(...)` con:
       - `name="TaxPrep2026.app"`
       - `icon="build/taxprep_2026.icns"`
       - `bundle_identifier="com.bastidas.taxprep2026"`
       - `version=APP_VERSION` (leído de `app/config.py`)
       - `info_plist`:
         - `CFBundleName`: `"TaxPrep 2026"`
         - `CFBundleDisplayName`: `"TaxPrep 2026"`
         - `CFBundleShortVersionString`: `APP_VERSION`
         - `CFBundleVersion`: `APP_VERSION`
         - `NSHumanReadableCopyright`: `APP_COPYRIGHT`
         - `NSHighResolutionCapable`: `True`

---

### Paso 3: Script de compilación `.dmg` (`build/build_macos_dmg.sh`)
Crear un script reproducible `build/build_macos_dmg.sh` que:
1. Lea `APP_VERSION` desde `app/config.py`.
2. Regenere `build/taxprep_2026.icns` si hace falta desde `app/ui/logo.png`.
3. Ejecute `.venv/bin/pyinstaller --noconfirm --clean build/TaxPrep2026_mac.spec`.
4. Aplique firma ad-hoc (`codesign --force --deep --sign - dist/TaxPrep2026.app`) si no hay certificado Apple Developer configurado (para que corra localmente sin corrupción de firma en Apple Silicon; documentar cómo usar `Developer ID Application` + `xcrun notarytool` si el usuario luego obtiene cuenta de Apple Developer).
5. Cree carpeta temporal de staging con `TaxPrep2026.app` y enlace simbólico `Applications -> /Applications`.
6. Genere `installer/TaxPrep2026_v${VERSION}_macOS_arm64.dmg` usando:
   ```bash
   hdiutil create -volname "TaxPrep 2026 v${VERSION}" \
     -srcfolder "$STAGING_DIR" \
     -ov -format UDZO \
     "installer/TaxPrep2026_v${VERSION}_macOS_arm64.dmg"
   ```

---

### Paso 4: Verificación obligatoria en macOS antes de entregar
1. Ejecutar `.venv/bin/pytest tests/ -v` y confirmar que todas las pruebas pasan (20+ tests, sin skips ni fallos).
2. Ejecutar prueba headless del binario compilado:
   `dist/TaxPrep2026.app/Contents/MacOS/TaxPrep2026 --headless-check`
3. Montar `installer/TaxPrep2026_v<VERSION>_macOS_arm64.dmg` con `hdiutil attach`, verificar que contiene `TaxPrep2026.app` y `/Applications`, verificar `Info.plist` (`CFBundleShortVersionString`, `NSHumanReadableCopyright`) y `file` (`arm64`), y desmontar con `hdiutil detach`.
4. Probar apertura real de `TaxPrep2026.app` en macOS (ventana WebKit, selector de idioma, selector de año fiscal 2026/2027, generación de PDF y apertura en Vista Previa).
