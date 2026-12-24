param(
    [string]$IdentityName = "BastidasTaxPrepLocal.TaxPrep2026",
    [string]$Publisher = "CN=BastidasTaxPrepLocal",
    [string]$PublisherDisplayName = "Bastidas TaxPrep Local",
    [switch]$SkipPyInstaller,
    [switch]$SkipTests,
    [switch]$StageOnly
)

$ErrorActionPreference = "Stop"

$BuildDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$MsixDir = Join-Path $BuildDir "msix"
$RootDir = Split-Path -Parent $BuildDir
Set-Location $RootDir

$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment Python not found at $PythonExe"
}

$Version = & $PythonExe -c "import sys; sys.path.insert(0, '.'); from app.config import APP_VERSION; print(APP_VERSION)"
$Version = ($Version | Out-String).Trim()
if (-not $Version) {
    throw "Could not read APP_VERSION from app/config.py"
}

if (-not $SkipTests) {
    Write-Host "Running permanent pytest audit suite before building MSIX v$Version..."
    & $PythonExe -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Automated tests failed (exit code $LASTEXITCODE); aborting MSIX build." }

    Write-Host "Running headless bootstrap check before building MSIX v$Version..."
    & $PythonExe (Join-Path $RootDir "run_app.py") --headless-check
    if ($LASTEXITCODE -ne 0) { throw "Headless bootstrap check failed (exit code $LASTEXITCODE); aborting MSIX build." }
}

Write-Host "Preparing MSIX staging for TaxPrep 2026 v$Version..."

# Ensure optional Partner Center config overrides placeholders if present
$IdentityJson = Join-Path $MsixDir "store_identity.json"
if (Test-Path $IdentityJson) {
    $cfg = Get-Content $IdentityJson -Raw | ConvertFrom-Json
    if ($cfg.IdentityName -and $IdentityName -eq "BastidasTaxPrepLocal.TaxPrep2026") { $IdentityName = $cfg.IdentityName }
    if ($cfg.Publisher -and $Publisher -eq "CN=BastidasTaxPrepLocal") { $Publisher = $cfg.Publisher }
    if ($cfg.PublisherDisplayName -and $PublisherDisplayName -eq "Bastidas TaxPrep Local") { $PublisherDisplayName = $cfg.PublisherDisplayName }
}

if (-not $SkipPyInstaller) {
    & $PythonExe (Join-Path $BuildDir "gen_version_info.py")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $PythonExe -m PyInstaller --noconfirm --clean (Join-Path $BuildDir "TaxPrep2026.spec")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$DistDir = Join-Path $RootDir "dist\TaxPrep2026"
if (-not (Test-Path (Join-Path $DistDir "TaxPrep2026.exe"))) {
    throw "PyInstaller output not found at $DistDir\TaxPrep2026.exe"
}

# Regenerate visual assets if Assets directory is missing
$AssetsSrc = Join-Path $MsixDir "Assets"
if (-not (Test-Path (Join-Path $AssetsSrc "StoreLogo.png"))) {
    & $PythonExe (Join-Path $MsixDir "generate_msix_assets.py")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$StagingDir = Join-Path $MsixDir "staging"
if (Test-Path $StagingDir) {
    Remove-Item $StagingDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $StagingDir | Out-Null

# Copy app binary + _internal dependencies
Copy-Item (Join-Path $DistDir "*") $StagingDir -Recurse -Force

# Copy Store visual assets (exclude raw authoring file master_icon_512.png and StoreListing_512x512.png from MSIX payload)
$StagingAssets = Join-Path $StagingDir "Assets"
New-Item -ItemType Directory -Force -Path $StagingAssets | Out-Null
Get-ChildItem $AssetsSrc -Filter "*.png" | Where-Object {
    $_.Name -ne "master_icon_512.png" -and $_.Name -ne "StoreListing_512x512.png"
} | ForEach-Object {
    Copy-Item $_.FullName (Join-Path $StagingAssets $_.Name) -Force
}

# Render AppxManifest.xml
$ManifestTemplate = Get-Content (Join-Path $MsixDir "AppxManifest.xml") -Raw -Encoding UTF8
$ManifestRendered = $ManifestTemplate `
    -replace "__STORE_IDENTITY_NAME__", $IdentityName `
    -replace "__STORE_PUBLISHER__", $Publisher `
    -replace "__STORE_PUBLISHER_DISPLAY_NAME__", $PublisherDisplayName `
    -replace "__APP_VERSION__", $Version
$ManifestOut = Join-Path $StagingDir "AppxManifest.xml"
[System.IO.File]::WriteAllText($ManifestOut, $ManifestRendered, (New-Object System.Text.UTF8Encoding($false)))

Write-Host "MSIX staging ready at: $StagingDir"

if ($StageOnly) {
    Write-Host "StageOnly specified; skipping makeappx.exe."
    exit 0
}

$MakeAppx = Get-Command makeappx.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $MakeAppx) {
    $SearchRoots = @(
        (Join-Path $env:LOCALAPPDATA "TaxPrepBuildTools\win_sdk_buildtools\bin"),
        "C:\Program Files (x86)\Windows Kits\10\bin",
        (Join-Path $env:USERPROFILE ".nuget\packages\microsoft.windows.sdk.buildtools")
    )
    foreach ($root in $SearchRoots) {
        if (Test-Path $root) {
            $SdkBins = Get-ChildItem $root -Filter "makeappx.exe" -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match "\\x64\\" } |
                Sort-Object FullName -Descending
            if ($SdkBins) {
                $MakeAppx = $SdkBins[0].FullName
                break
            }
        }
    }
}

if (-not $MakeAppx) {
    Write-Warning "makeappx.exe (Windows 10/11 SDK BuildTools) was not found on this PC."
    Write-Host "Staging folder is ready at $StagingDir"
    exit 2
}

$MakePri = Join-Path (Split-Path -Parent $MakeAppx) "makepri.exe"
if (Test-Path $MakePri) {
    $PriConfig = Join-Path $MsixDir "priconfig.xml"
    & $MakePri createconfig /cf $PriConfig /dq "en-US" /pv "10.0.0" /o
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    # Remove <packaging> split rules so a single unified resources.pri is generated for single-.msix Store upload
    $priXml = Get-Content $PriConfig -Raw -Encoding UTF8
    $priXml = [regex]::Replace($priXml, "<packaging>[\s\S]*?</packaging>\s*", "")
    [System.IO.File]::WriteAllText($PriConfig, $priXml, (New-Object System.Text.UTF8Encoding($false)))
    & $MakePri new /pr $StagingDir /cf $PriConfig /mn $ManifestOut /of (Join-Path $StagingDir "resources.pri") /o
    if (Test-Path $PriConfig) { Remove-Item $PriConfig -Force }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$OutDir = Join-Path $RootDir "installer"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$MsixOut = Join-Path $OutDir "TaxPrepLocal_v${Version}_x64.msix"
if (Test-Path $MsixOut) {
    Remove-Item $MsixOut -Force
}

& $MakeAppx pack /o /d $StagingDir /p $MsixOut
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path $StagingDir) {
    Remove-Item $StagingDir -Recurse -Force
}
Write-Host "SUCCESS: $MsixOut"
