<#
.SYNOPSIS
    Builds the two OmniAnalyzer MSI installers (machine-wide and per-user).

.DESCRIPTION
    The application is built once by PyInstaller (packaging\build-win.ps1 does
    that, or this script does it when -SkipBuild is not given), and then the same
    dist\OmniAnalyzer folder is packed twice:

        dist\OmniAnalyzer-<version>-x64.msi           machine-wide (elevation)
        dist\OmniAnalyzer-<version>-x64-peruser.msi   per-user (no elevation)

    Each MSI prints its size and SHA-256 at the end, because those are the facts
    the person testing the build needs before double-clicking.

    WiX is pinned to 5.x on purpose. WiX 7 refuses to run until the Open Source
    Maintenance Fee agreement is accepted, and WiX 6 introduced the same
    agreement; 5.x is the last release that builds without it. The pin is in
    $WixVersion below, not in a floating "latest".

.PARAMETER Version
    The product version stamped into the MSI and into HKLM\Software\OmniAnalyzer.
    Default: the version in src\omni\__init__.py.

.PARAMETER SkipBuild
    Use the dist\OmniAnalyzer folder that is already there instead of running
    PyInstaller again.

.PARAMETER SmokeTest
    Install the per-user MSI silently, run OmniAnalyzer.exe --version, then
    uninstall it. This is what proves the MSI works, not just that it compiled.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build-msi.ps1 -SmokeTest
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [switch]$SkipBuild,
    [switch]$SmokeTest
)

$ErrorActionPreference = "Stop"
$WixVersion = "5.0.2"
$WixUiExtension = "WixToolset.UI.wixext/$WixVersion"

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
Write-Host "repository: $root"

if (-not $Version) {
    $init = Join-Path $root "src\omni\__init__.py"
    $match = Select-String -Path $init -Pattern '__version__ = "([^"]+)"'
    if (-not $match) { throw "could not read __version__ from $init" }
    $Version = $match.Matches[0].Groups[1].Value
}
Write-Host "version: $Version"

if (-not $SkipBuild) {
    Write-Host "== 1/4  PyInstaller (packaging\build-win.ps1 -SkipInstaller)"
    & powershell -ExecutionPolicy Bypass -File "packaging\build-win.ps1" -SkipInstaller
    if ($LASTEXITCODE -ne 0) { throw "the application build failed; the installer is not built from a broken app" }
}

$appFolder = Join-Path $root "dist\OmniAnalyzer"
$exe = Join-Path $appFolder "OmniAnalyzer.exe"
if (-not (Test-Path $exe)) { throw "no $exe; run the build first or drop -SkipBuild" }
Write-Host "== 1b   application folder: $appFolder"

Write-Host "== 2/4  WiX $WixVersion"
$wix = (Get-Command wix -ErrorAction SilentlyContinue).Source
if (-not $wix) {
    Write-Host "installing the WiX toolset as a global dotnet tool"
    & dotnet tool install --global wix --version $WixVersion
    if ($LASTEXITCODE -ne 0) { throw "could not install WiX; is the .NET SDK on PATH? (winget install Microsoft.DotNet.SDK.8)" }
    $wix = (Get-Command wix -ErrorAction SilentlyContinue).Source
}
if (-not $wix) { throw "wix is still not on PATH; open a new shell and try again" }
& wix --version
& wix extension add -g $WixUiExtension
if ($LASTEXITCODE -ne 0) { throw "could not add $WixUiExtension" }

Write-Host "== 3/4  the two packages"
$targets = @(
    @{ Wxs = "packaging\wix\OmniAnalyzer.wxs";         Out = "dist\OmniAnalyzer-$Version-x64.msi" },
    @{ Wxs = "packaging\wix\OmniAnalyzer-peruser.wxs"; Out = "dist\OmniAnalyzer-$Version-x64-peruser.msi" }
)
foreach ($target in $targets) {
    Write-Host "-- $($target.Wxs)"
    & wix build $target.Wxs `
        -arch x64 `
        -ext WixToolset.UI.wixext `
        -bindpath "app=$appFolder" `
        -d "Version=$Version" `
        -culture en-US `
        -o $target.Out
    if ($LASTEXITCODE -ne 0) { throw "wix build failed for $($target.Wxs)" }
    if (-not (Test-Path $target.Out)) { throw "wix reported success but $($target.Out) is not there" }
    & wix msi validate $target.Out
    if ($LASTEXITCODE -ne 0) { throw "the MSI built but did not validate: $($target.Out)" }
}

Write-Host "== 4/4  what was produced"
foreach ($target in $targets) {
    $file = Get-Item $target.Out
    $hash = (Get-FileHash $file.FullName -Algorithm SHA256).Hash.ToLower()
    Write-Host ("{0}`n  size   : {1} bytes`n  sha256 : {2}" -f $file.FullName, $file.Length, $hash)
}

if ($SmokeTest) {
    Write-Host "== smoke: silent per-user install, run, uninstall"
    $msi = (Get-Item "dist\OmniAnalyzer-$Version-x64-peruser.msi").FullName
    $log = Join-Path $env:TEMP "omni-msi-install.log"
    $process = Start-Process msiexec.exe -ArgumentList "/i `"$msi`" /qn /norestart /l*v `"$log`"" -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "silent install failed with $($process.ExitCode); see $log" }

    $installed = Join-Path $env:LOCALAPPDATA "Programs\OmniAnalyzer\OmniAnalyzer.exe"
    if (-not (Test-Path $installed)) { throw "the MSI installed but $installed is not there" }
    & $installed --version
    if ($LASTEXITCODE -ne 0) { throw "the installed app exited with $LASTEXITCODE on --version" }

    $registry = Get-ItemProperty "HKCU:\Software\OmniAnalyzer"
    Write-Host "registry version: $($registry.Version) scope: $($registry.Scope)"

    $remove = Start-Process msiexec.exe -ArgumentList "/x `"$msi`" /qn /norestart" -Wait -PassThru
    if ($remove.ExitCode -ne 0) { throw "uninstall failed with $($remove.ExitCode)" }
    if (Test-Path (Join-Path $env:LOCALAPPDATA "Programs\OmniAnalyzer")) {
        throw "uninstall left the install folder behind"
    }
    $stateFolder = Join-Path $env:LOCALAPPDATA "OmniAnalyzer"
    Write-Host "user data folder kept after uninstall: $(Test-Path $stateFolder) ($stateFolder)"
}

Write-Host ""
Write-Host "installer unsigned by decision (P15-9): SmartScreen will warn on first run."
