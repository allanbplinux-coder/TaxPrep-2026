<#
.SYNOPSIS
  Build TaxPrep 2026 Windows 11 EXE bundle + versioned Inno Setup installer.
  Reads APP_VERSION directly from app\config.py so app & installer always match.
  Runs the permanent pytest audit suite before compiling (use -SkipTests only if explicitly needed).
#>
param(
    [switch]$SkipTests
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Version = & .\.venv\Scripts\python.exe -c "from app.config import APP_VERSION; print(APP_VERSION)"
$Version = $Version.Trim()
if (-not $Version) { throw "Could not read APP_VERSION from app/config.py" }

if (-not $SkipTests) {
    Write-Host "Running permanent pytest audit suite before building v$Version..."
    & .\.venv\Scripts\python.exe -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Automated tests failed (exit code $LASTEXITCODE); aborting installer build." }

    Write-Host "Running headless bootstrap check before building v$Version..."
    & .\.venv\Scripts\python.exe run_app.py --headless-check
    if ($LASTEXITCODE -ne 0) { throw "Headless bootstrap check failed (exit code $LASTEXITCODE); aborting installer build." }
}

Write-Host "Generating version & copyright metadata for v$Version..."
& .\.venv\Scripts\python.exe build\gen_version_info.py
if ($LASTEXITCODE -ne 0) { throw "gen_version_info.py failed with exit code $LASTEXITCODE" }
Write-Host "Building TaxPrep 2026 v$Version..."

& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean build\TaxPrep2026.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$IsccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found." }

& $Iscc "/DMyAppVersion=$Version" "build\TaxPrep2026.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }

$OutExe = Join-Path $Root "installer\TaxPrep2026_Setup_v$Version.exe"
Write-Host "SUCCESS: $OutExe"
