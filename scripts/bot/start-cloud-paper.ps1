<#
.SYNOPSIS
  Owner step: copy the laptop's paper accounts to GitHub and switch the scheduled paper job on.
.DESCRIPTION
  Run once, after the job file is on the main branch. The laptop bots keep running untouched.
#>
param([string]$Repository = 'Sabih0610/trading', [string]$Python = '')
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
if (-not $Python) { $Python = Join-Path $repoRoot '.venv\Scripts\python.exe' }
& gh api "repos/$Repository/contents/.github/workflows/paper-bot.yml?ref=main" --silent
if ($LASTEXITCODE -ne 0) { Write-Host 'The job is not on the main branch yet. Merge it first.'; exit 1 }
Write-Host 'This puts a copy of your four PAPER accounts (simulated money) on your PUBLIC GitHub project.'
if ((Read-Host 'Type YES to continue') -cne 'YES') { Write-Host 'Stopped. Nothing was changed.'; exit 1 }
$work = Join-Path ([IO.Path]::GetTempPath()) ('paper-seed-' + [guid]::NewGuid().ToString('N'))
$folder = Join-Path $work 'state'
New-Item -ItemType Directory -Path $folder | Out-Null
Set-Location -LiteralPath $repoRoot
& $Python -m tb.cli bot paper-export $folder
if ($LASTEXITCODE -ne 0) { Write-Host 'Could not copy the paper accounts. Nothing was sent.'; exit 1 }
$zip = Join-Path $work 'paper-seed.zip'
Compress-Archive -Path (Join-Path $folder '*') -DestinationPath $zip
& gh release view paper-seed --repo $Repository *> $null
if ($LASTEXITCODE -eq 0) { & gh release upload paper-seed $zip --clobber --repo $Repository }
else {
    & gh release create paper-seed $zip --repo $Repository --target main --prerelease `
        --title 'Paper account starting state' --notes 'Simulated-money bot state. Not a software release.'
}
if ($LASTEXITCODE -ne 0) { Write-Host 'GitHub did not accept the copy. The job is still off.'; exit 1 }
& gh variable set PAPER_BOT_APPROVED --body true --repo $Repository
if ($LASTEXITCODE -ne 0) { Write-Host 'Could not switch the job on.'; exit 1 }
& gh workflow run paper-bot.yml --repo $Repository --ref main -f start_from=seed
if ($LASTEXITCODE -ne 0) { Write-Host 'Switched on, but the first run did not start.'; exit 1 }
Write-Host "Started. Watch it here: https://github.com/$Repository/actions/workflows/paper-bot.yml"
