<#
.SYNOPSIS
  Run the trading bot loop for one mode, appending output to work/live/<mode>/bot.log.
.EXAMPLE
  pwsh -NoProfile -File '.\scripts\bot\run-bot.ps1' -Mode paper
#>
param(
    [ValidateSet('paper', 'testnet', 'live')][string]$Mode = 'paper',
    [string]$Python = '',
    [string]$Account = ''
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
if (-not $Python) { $Python = Join-Path $repoRoot '.venv\Scripts\python.exe' }
$folder = if ($Account) { $Mode + '-' + $Account } else { $Mode }
$logDir = Join-Path $repoRoot (Join-Path 'work\live' $folder)
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'bot.log'
Set-Location -LiteralPath $repoRoot
$botArgs = @('-m', 'tb.cli', 'bot', 'run', '--mode', $Mode)
if ($Account) { $botArgs += @('--account', $Account) }
& $Python @botArgs *>> $log
exit $LASTEXITCODE
