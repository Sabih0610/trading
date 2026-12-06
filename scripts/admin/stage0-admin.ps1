<#
.SYNOPSIS
  One-time Stage 0 administrator steps after the 2026-11 drive move (run once, elevated).

.DESCRIPTION
  1. Enables Windows long paths (the test suite writes temp paths longer than 260 characters).
  2. Restores read access to reports/backtests/P06-toy-20261021 (ACL left by the old Windows account).
  3. Removes leftover worktree folders that contain only a locked .pytest_cache.
  4. Installs machine-wide PowerShell 7, then re-registers the sealed XAUT recorder task so it also
     starts at boot without a logon (S4U). The recorder code, sealed files and archive are not touched.

  Run from an elevated PowerShell:
    pwsh -NoProfile -File '.\scripts\admin\stage0-admin.ps1'
  or, before PowerShell 7 is on PATH for administrators:
    powershell -NoProfile -ExecutionPolicy Bypass -File '.\scripts\admin\stage0-admin.ps1'
#>
param(
    [string]$CollectorRoot = '',
    [string[]]$LeftoverNames = @('trading-p11e', 'trading-p11i', 'trading-p11k')
)
$ErrorActionPreference = 'Stop'

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw 'Run this script from an elevated (Run as administrator) PowerShell.' }

$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$parent = Split-Path -Parent $repoRoot
if (-not $CollectorRoot) { $CollectorRoot = Join-Path $parent 'trading-p11d' }
$user = $identity.Name
$results = [ordered]@{}

# 1. Long paths
Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name 'LongPathsEnabled' -Value 1 -Type DWord
$results['long_paths'] = 'enabled (new processes pick it up)'

# 2. P06 report ACL
$p06 = Join-Path $repoRoot 'reports\backtests\P06-toy-20261021'
if (Test-Path -LiteralPath $p06) {
    takeown /f "$p06" /r /d y | Out-Null
    icacls "$p06" /grant "${user}:(OI)(CI)F" /t /q | Out-Null
    # Stage 0 marked these tracked files skip-worktree while unreadable; clear that now.
    $tracked = @(git -C "$repoRoot" ls-files -- 'reports/backtests/P06-toy-20261021')
    if ($tracked.Count -gt 0) { git -C "$repoRoot" update-index --no-skip-worktree -- $tracked }
    $results['p06_acl'] = 'owner and full control restored for ' + $user + '; skip-worktree cleared'
} else {
    $results['p06_acl'] = 'folder not found (nothing to do)'
}

# 3. Leftover folders that contain only a locked .pytest_cache
foreach ($name in $LeftoverNames) {
    $folder = Join-Path $parent $name
    if (-not (Test-Path -LiteralPath $folder)) { $results["leftover_$name"] = 'already gone'; continue }
    takeown /f "$folder" /r /d y | Out-Null
    icacls "$folder" /grant "${user}:(OI)(CI)F" /t /q | Out-Null
    $children = @(Get-ChildItem -LiteralPath $folder -Force | Select-Object -ExpandProperty Name)
    if ($children.Count -eq 0 -or ($children.Count -eq 1 -and $children[0] -eq '.pytest_cache')) {
        Remove-Item -LiteralPath $folder -Recurse -Force
        $results["leftover_$name"] = 'removed'
    } else {
        $results["leftover_$name"] = 'KEPT: contains ' + ($children -join ', ')
    }
}

# 4. Machine-wide PowerShell 7 and boot-time recorder task
$machinePwsh = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'
if (-not (Test-Path -LiteralPath $machinePwsh)) {
    winget install --id Microsoft.PowerShell -e --source winget --scope machine --installer-type wix --force --silent --accept-package-agreements --accept-source-agreements | Out-Null
}
if (-not (Test-Path -LiteralPath $machinePwsh)) {
    $results['recorder_boot'] = 'SKIPPED: machine-wide PowerShell 7 not found; the logon/crash task stays as is'
} elseif (-not (Test-Path -LiteralPath (Join-Path $CollectorRoot 'scripts\install-sealed-xaut-task.ps1'))) {
    $results['recorder_boot'] = 'SKIPPED: collector checkout not found at ' + $CollectorRoot
} else {
    $env:Path = (Split-Path -Parent $machinePwsh) + ';' + $env:Path
    $output = & $machinePwsh -NoProfile -File (Join-Path $CollectorRoot 'scripts\install-sealed-xaut-task.ps1') 2>&1
    $results['recorder_boot'] = ($output | Select-Object -Last 2) -join ' | '
    $task = Get-ScheduledTask -TaskName 'TradingBot-P11d-Sealed-XAUT' -ErrorAction SilentlyContinue
    if ($task) {
        $results['recorder_task'] = 'logon type ' + $task.Principal.LogonType + '; triggers ' + (($task.Triggers | ForEach-Object { $_.CimClass.CimClassName -replace 'MSFT_Task', '' }) -join ', ')
    }
}

$results.GetEnumerator() | ForEach-Object { '{0,-24} {1}' -f $_.Key, $_.Value }
'Done. Open a new terminal so the long-path setting applies; then run: git -C "' + $repoRoot + '" status --short'
