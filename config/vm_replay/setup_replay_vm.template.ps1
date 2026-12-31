#Requires -RunAsAdministrator
<#
.SYNOPSIS
  MontageBench Replay VM baseline policy setup (Windows x64, v1.0).
.DESCRIPTION
  Applies deterministic Edge/WindowsUpdate/ErrorMode policies AND the Replay-only
  EdgeWebView2 CDP 9333 HKLM Group Policy, verifies zero agent credentials or CLI
  profiles exist, and checks pinned Edge / Python / Node runtimes.
  NEVER run this script on a Build VM.
#>
param(
    [string]$AgentsRoot = "C:\Benchmark\agents"
)

$ErrorActionPreference = "Stop"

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
function Set-PolicyString([string]$Path, [string]$Name, [string]$Value) {
    if (-not (Test-Path $Path)) { New-Item -Path $Path -Force | Out-Null }
    New-ItemProperty -Path $Path -Name $Name -Value $Value -PropertyType String -Force | Out-Null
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

Write-Host "[3/6] Applying Replay-only EdgeWebView2 CDP 9333 Group Policy..."
Set-PolicyString `
    "HKLM:\SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments" `
    "*" `
    "--remote-debugging-port=9333 --remote-allow-origins=*"

Write-Host "[4/6] Verifying zero agent profiles or LLM credentials exist on Replay VM..."
$userRoots = @($env:USERPROFILE) | Where-Object { $_ } | Select-Object -Unique
$forbidden = @($AgentsRoot)
foreach ($root in $userRoots) {
    foreach ($dot in @(".claude", ".codex", ".codebuddy", ".zcode", ".dsh", "dsh_home", ".config\muse")) {
        $forbidden += (Join-Path $root $dot)
    }
}
foreach ($path in $forbidden) {
    if (Test-Path $path) {
        Write-Warning "Replay VM isolation warning: unexpected agent directory present at $path"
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

Write-Host "[6/6] Checking Python and Node.js runtimes..."
$pyExe = if (Test-Path "C:\Python312\python.exe") { "C:\Python312\python.exe" } else { "python" }
try {
    Write-Host "Python version: $(& $pyExe --version)"
} catch {
    Write-Warning "Python 3.12 not found"
}
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCmd) {
    Write-Host "Node.js version: $(& node -v) (expected: v24.x)"
} else {
    Write-Warning "Node.js not found on PATH"
}

Write-Host "Replay VM baseline setup complete. Run replay_smoke.template.py to validate."
