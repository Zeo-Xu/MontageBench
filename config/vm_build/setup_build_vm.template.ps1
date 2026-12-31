#Requires -RunAsAdministrator
<#
.SYNOPSIS
  MontageBench Build VM baseline policy & self-test CLI setup (Windows x64).
.DESCRIPTION
  Configures deterministic browser/OS policies (disables EdgeUpdate, Windows Update,
  autofill, password manager, first-run UI, startup boost, background mode, and
  Windows Error Reporting popups), guarantees the Replay-only WebView2 CDP policy is
  absent, installs the open-source `cua-driver` self-test CLI to C:\Benchmark\bin on
  PATH (unless -WithoutSelfTest is specified), and checks pinned runtimes.
#>
param(
    [switch]$WithoutSelfTest,
    [string]$BinDir = "C:\Benchmark\bin"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "[1/6] Disabling EdgeUpdate and Windows Update services/tasks..."
foreach ($svc in @("edgeupdate", "edgeupdatem", "wuauserv")) {
    $s = Get-Service -Name $svc -ErrorAction SilentlyContinue
    if ($null -ne $s) {
        Stop-Service -Name $svc -Force -ErrorAction SilentlyContinue
        Set-Service -Name $svc -StartupType Disabled -ErrorAction SilentlyContinue
    }
}
Get-ScheduledTask -ErrorAction SilentlyContinue |
    Where-Object { $_.TaskName -like "*EdgeUpdate*" } |
    Disable-ScheduledTask -ErrorAction SilentlyContinue | Out-Null

Write-Host "[2/6] Applying HKLM Edge, Windows Update, and ErrorMode policies..."
function Set-PolicyDword([string]$Path, [string]$Name, [int]$Value) {
    if (-not (Test-Path $Path)) { New-Item -Path $Path -Force | Out-Null }
    New-ItemProperty -Path $Path -Name $Name -Value $Value -PropertyType DWord -Force | Out-Null
}

Set-PolicyDword "HKLM:\SOFTWARE\Policies\Microsoft\EdgeUpdate" "UpdateDefault" 0
foreach ($kv in @(
    @("AutofillAddressEnabled", 0),
    @("AutofillCreditCardEnabled", 0),
    @("PasswordManagerEnabled", 0),
    @("HideFirstRunExperience", 1),
    @("StartupBoostEnabled", 0),
    @("BackgroundModeEnabled", 0)
)) {
    Set-PolicyDword "HKLM:\SOFTWARE\Policies\Microsoft\Edge" $kv[0] $kv[1]
}
Set-PolicyDword "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU" "NoAutoUpdate" 1
Set-PolicyDword "HKLM:\SYSTEM\CurrentControlSet\Control\Windows" "ErrorMode" 2

Write-Host "[3/6] Ensuring Replay-only WebView2 CDP policy is NOT set on Build VM..."
$wv2Path = "HKLM:\SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
if (Test-Path $wv2Path) {
    Remove-Item -Path $wv2Path -Recurse -Force
    Write-Warning "Removed unexpected WebView2 AdditionalBrowserArguments policy from Build VM."
}

Write-Host "[4/6] Configuring open-source desktop self-test CLI (cua-driver)..."
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
if ($WithoutSelfTest) {
    foreach ($f in @("cua_driver.py", "cua-driver.cmd", "cua-driver.exe")) {
        $p = Join-Path $BinDir $f
        if (Test-Path $p) { Remove-Item -Path $p -Force }
    }
    Write-Host "WithoutSelfTest enabled: cua-driver omitted from $BinDir."
} else {
    $srcPy = Join-Path $ScriptDir "cua_driver.py"
    $srcCmd = Join-Path $ScriptDir "cua-driver.cmd"
    if ((Test-Path $srcPy) -and (Test-Path $srcCmd)) {
        Copy-Item -Path $srcPy -Destination (Join-Path $BinDir "cua_driver.py") -Force
        Copy-Item -Path $srcCmd -Destination (Join-Path $BinDir "cua-driver.cmd") -Force
        $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
        if (-not ($machinePath -split ";" | Where-Object { $_.TrimEnd("\") -ieq $BinDir.TrimEnd("\") })) {
            [Environment]::SetEnvironmentVariable("Path", "$machinePath;$BinDir", "Machine")
            $env:Path = "$env:Path;$BinDir"
        }
        Write-Host "Installed cua-driver CLI to $BinDir and added to machine PATH."
    } else {
        Write-Warning "cua_driver.py / cua-driver.cmd not found beside setup script ($ScriptDir); skipped install."
    }
}

Write-Host "[5/6] Checking Microsoft Edge installation..."
$edgeExe = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if (Test-Path $edgeExe) {
    $ver = (Get-Item $edgeExe).VersionInfo.ProductVersion
    Write-Host "Installed Microsoft Edge version: $ver (auto-update disabled via HKLM policy)"
} else {
    Write-Warning "Microsoft Edge not found at $edgeExe"
}

Write-Host "[6/6] Checking Node.js and Python runtimes..."
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCmd) {
    Write-Host "Node.js version: $(& node -v) (expected: v24.x)"
} else {
    Write-Warning "Node.js not found on PATH"
}
$pyExe = if (Test-Path "C:\Python312\python.exe") { "C:\Python312\python.exe" } else { "python" }
try {
    Write-Host "Python version: $(& $pyExe --version)"
} catch {
    Write-Warning "Python 3.12 not found"
}

Write-Host "Build VM setup complete. Run verify_build_vm.template.py to validate."
