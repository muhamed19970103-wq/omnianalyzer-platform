<#
.SYNOPSIS
    Builds the OmniAnalyzer Windows installer: the app, then the setup file.

.DESCRIPTION
    Four steps, each one checked before the next starts:

      1. a build virtual environment next to the sources;
      2. the pinned wheels, installed with --only-binary so nothing compiles;
      3. PyInstaller, which produces dist\OmniAnalyzer\OmniAnalyzer.exe;
      4. NSIS, which produces dist\OmniAnalyzer-Setup-<version>.exe.

    The script prints the setup path, its size and its SHA256, because those are
    the three facts the person testing the build needs before double-clicking.

    The build is unsigned on purpose: code signing was dropped from the plan by
    the user's decision on 2026-12-11 (he will not pay for a certificate and
    accepts "unknown publisher"), so Windows SmartScreen will warn on first run.
    That is expected, not a failure.

.PARAMETER Python
    The interpreter used to create the build environment. Default: python.

.PARAMETER Venv
    The build environment folder. Default: .venv-win (git-ignored).

.PARAMETER SkipInstaller
    Stop after PyInstaller, when only the app folder is wanted.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build-win.ps1
#>
[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$Venv = ".venv-win",
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
Write-Host "repository: $root"

# The version the setup file carries comes from the program itself, so the two
# cannot drift apart. installer.nsi keeps a fallback for a hand-run makensis.
$init = Join-Path $root "src\omni\__init__.py"
$versionMatch = Select-String -Path $init -Pattern '__version__ = "([^"]+)"'
if (-not $versionMatch) { throw "could not read __version__ from $init" }
$version = $versionMatch.Matches[0].Groups[1].Value
Write-Host "version: $version"

Write-Host "== 1/4  build environment in $Venv"
if (-not (Test-Path $Venv)) {
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "could not create the build environment with $Python" }
}
$py = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $py)) { throw "no interpreter at $py" }

Write-Host "== 2/4  pinned wheels, no source builds"
& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
& $py -m pip install --only-binary=:all: -r "packaging\requirements-win-build.txt"
if ($LASTEXITCODE -ne 0) { throw "dependency install failed; the report above names the package" }
# The project itself, from its own metadata. Without this the build was driven by
# the pinned list alone: pyproject declared xlsxwriter and the list did not, so
# the exe raised ModuleNotFoundError on «تصدير Excel» while the CI build, which
# runs `pip install -e .`, had it. --no-deps keeps PySide6-Essentials from being
# replaced by the PySide6 metapackage the list deliberately avoids.
& $py -m pip install --only-binary=:all: --no-deps -e "."
if ($LASTEXITCODE -ne 0) { throw "installing the project itself failed" }

# The vendor's public key is an input from the owner, not something this script can
# invent. Without it the build cannot tell a real licence from a forged one, so the
# line below is loud on purpose — but the build continues: refusing here would stop
# every copy from reaching him while the key is still his to place.
$trusted = Join-Path $root "src\omni\commercial\trusted_keys"
if (-not (Test-Path $trusted) -or -not (Get-ChildItem $trusted -File -ErrorAction SilentlyContinue)) {
    Write-Warning "NO TRUSTED KEY: src\omni\commercial\trusted_keys is empty, so this build cannot verify a licence and the commercial edition is not active. Place the vendor public key there and build again before shipping."
}

Write-Host "== 3/4  PyInstaller"
& $py -m PyInstaller --noconfirm --clean "packaging\omnianalyzer.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$exe = Join-Path $root "dist\OmniAnalyzer\OmniAnalyzer.exe"
if (-not (Test-Path $exe)) { throw "PyInstaller produced no $exe" }

# The build must answer before it is packaged: a binary that cannot print its
# own version would fail the same way on the tester's machine.
Write-Host "== 3b   the built app answers --version"
& $exe --version
if ($LASTEXITCODE -ne 0) { throw "the built app exited with $LASTEXITCODE on --version" }

if ($SkipInstaller) {
    Write-Host "app folder: $(Split-Path -Parent $exe)"
    exit 0
}

Write-Host "== 4/4  NSIS installer"
$makensis = (Get-Command makensis -ErrorAction SilentlyContinue).Source
if (-not $makensis) {
    foreach ($candidate in @(
        "$env:ProgramFiles\NSIS\makensis.exe",
        "${env:ProgramFiles(x86)}\NSIS\makensis.exe"
    )) {
        if (Test-Path $candidate) { $makensis = $candidate; break }
    }
}
if (-not $makensis) { throw "makensis not found; install NSIS or pass it on PATH" }
& $makensis "/DVERSION=$version" "packaging\installer.nsi"
if ($LASTEXITCODE -ne 0) { throw "NSIS failed" }

$setup = Get-ChildItem "dist\OmniAnalyzer-Setup-*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $setup) { throw "no setup file in dist" }
$hash = (Get-FileHash $setup.FullName -Algorithm SHA256).Hash.ToLower()

Write-Host ""
Write-Host "setup  : $($setup.FullName)"
Write-Host "size   : $($setup.Length) bytes"
Write-Host "sha256 : $hash"
Write-Host "unsigned: SmartScreen will warn on first run; that is expected."
