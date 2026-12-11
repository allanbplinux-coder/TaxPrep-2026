# Empaquetado `.msix` para Microsoft Store — TaxPrep 2026

Esta carpeta (`build/msix/`) contiene los archivos iniciales preparados para empaquetar **TaxPrep 2026** en formato `.msix` para **Microsoft Store** (registro individual gratuito de `$0` + licencia Open Source **GNU AGPL-3.0**).

## Archivos incluidos
- `LICENSE` (en la raíz del proyecto): licencia oficial **GNU Affero General Public License v3.0 (AGPL-3.0)**.
- `PRIVACY.md` (en la raíz del proyecto): política de privacidad bilingüe (EN/ES) 100% offline. **Recuerda** reemplazar `[INSERT CONTACT EMAIL OR GITHUB ISSUES URL...]` antes de subirla a Microsoft Store.
- `build/msix/AppxManifest.xml`: plantilla del manifiesto MSIX (`runFullTrust` + `packagedClassicApp`, Windows 10/11 `x64`, recursos `en-US` y `es-US`).
- `build/msix/Assets/`: **50 archivos PNG** generados desde `master_icon_512.png` (`StoreLogo`, `Square44x44Logo` con variantes `targetsize` y `altform-unplated`, `Square150x150Logo`, `SmallTile`, `LargeTile`, `Wide310x150Logo`, `SplashScreen` y `StoreListing_512x512.png`).
- `build/msix/generate_msix_assets.py`: script reproducible en Python (`Pillow`) para regenerar todos los PNG.
- `build/build_msix.ps1`: script de staging y empaquetado `.msix`.

## Qué debes completar cuando Microsoft Partner Center apruebe tu cuenta
1. En **Microsoft Partner Center** -> reserva el nombre **TaxPrep 2026** -> entra a **Product management -> Product Identity** y copia:
   - `Package/Identity/Name` (ejemplo: `12345TuNombre.TaxPrep2026`)
   - `Package/Identity/Publisher` (ejemplo: `CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`)
   - `Package/Properties/PublisherDisplayName` (tu nombre registrado en Partner Center)
2. Crea un archivo `build/msix/store_identity.json` (opcional pero recomendado para no editar la plantilla cada vez):
   ```json
   {
     "IdentityName": "12345TuNombre.TaxPrep2026",
     "Publisher": "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX",
     "PublisherDisplayName": "Tu Nombre Registrado"
   }
   ```
3. Instala el **Windows SDK** (contiene `makeappx.exe`, necesario solo cuando vayas a construir el `.msix` final):
   ```powershell
   winget install Microsoft.WindowsSDK.10.0.26100
   ```
4. Ejecuta el script para generar `installer\TaxPrepLocal_v1.3.19_x64.msix`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File "build\build_msix.ps1" -SkipPyInstaller
   ```
   *(Microsoft Store firma el `.msix` automáticamente al subirlo a Partner Center; no necesitas comprar certificado EV).*
