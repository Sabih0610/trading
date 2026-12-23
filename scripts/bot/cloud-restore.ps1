<#
.SYNOPSIS
  GitHub job step: fetch the paper accounts' saved state, or stop. Never starts from nothing.
#>
param(
    [Parameter(Mandatory)][ValidateSet('previous', 'seed')][string]$StartFrom,
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
function Invoke-Gh {
    $output = & gh @args
    if ($LASTEXITCODE -ne 0) { throw "gh failed ($LASTEXITCODE): $($args[0..1] -join ' ')" }
    $output
}
$repo = Invoke-Gh api "repos/$Repository" | ConvertFrom-Json
if ($repo.private) { throw 'This job is approved for the free public runner only.' }
# Only state saved by this repository's own main branch counts; a fork cannot supply it.
$found = Invoke-Gh api "repos/$Repository/actions/artifacts?name=paper-state&per_page=100" | ConvertFrom-Json
$saved = @($found.artifacts | Where-Object {
        -not $_.expired -and $_.name -eq 'paper-state' -and $_.workflow_run.head_branch -eq 'main' -and
        $_.workflow_run.head_repository_id -eq $repo.id
    } | Sort-Object { [datetime]$_.created_at } -Descending)
if ($StartFrom -eq 'seed') {
    if ($saved.Count) { throw 'Saved state already exists on GitHub; starting again would discard its days.' }
    Invoke-Gh release download paper-seed --repo $Repository --pattern paper-seed.zip --dir $env:RUNNER_TEMP
    Expand-Archive -LiteralPath (Join-Path $env:RUNNER_TEMP 'paper-seed.zip') -DestinationPath $Destination
} else {
    if (-not $saved.Count) { throw 'No saved paper state was found. Refusing to start from nothing.' }
    Invoke-Gh run download $saved[0].workflow_run.id --repo $Repository --name paper-state --dir $Destination
    Write-Host "Using the state saved at $($saved[0].created_at)."
}
