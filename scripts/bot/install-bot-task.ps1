<#
.SYNOPSIS
  Register a Windows scheduled task that keeps the trading bot running (boot, logon, crash restart).
.DESCRIPTION
  One task per mode: TradingBot-Bot-<mode>. The bot itself refuses to start a second copy for the
  same mode, and live mode still refuses unless the go-live gate passes.
.EXAMPLE
  pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper
#>
param(
    [ValidateSet('paper', 'testnet', 'live')][string]$Mode = 'paper',
    [ValidatePattern('^[a-z0-9-]{0,20}$')][string]$Account = ''
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$runner = Join-Path $repoRoot 'scripts\bot\run-bot.ps1'
$pwsh = (Get-Command pwsh).Source
$taskName = 'TradingBot-Bot-' + $Mode + $(if ($Account) { '-' + $Account } else { '' })
$arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $runner + '" -Mode ' + $Mode
if ($Account) { $arguments += ' -Account ' + $Account }
$action = New-ScheduledTaskAction -Execute $pwsh -Argument $arguments -WorkingDirectory $repoRoot
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
try {
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
    $triggers = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn -User $user))
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Settings $settings -Principal $principal -Description ('Trading bot, ' + $Mode + ' mode.') -Force -ErrorAction Stop | Out-Null
    Write-Output 'Boot and logon triggers registered.'
}
catch {
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $triggers = @(New-ScheduledTaskTrigger -AtLogOn -User $user)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Settings $settings -Principal $principal -Description ('Trading bot, ' + $Mode + ' mode (logon only).') -Force -ErrorAction Stop | Out-Null
    Write-Output 'Logon trigger registered (boot trigger needs an elevated shell).'
}
Start-ScheduledTask -TaskName $taskName
Write-Output ($taskName + ' started. Check it with: uv run tb bot status --mode ' + $Mode)
