<#
.SYNOPSIS
  Stop the GlowLabs processes started by scripts\start.ps1, and the database.
#>
[CmdletBinding()]
param(
    # Leave PostgreSQL running (for example to run tests).
    [switch]$KeepDatabase
)
. "$PSScriptRoot\_common.ps1"

foreach ($name in 'web', 'worker', 'api') {
    $pidFile = Join-Path $RunDir "$name.pid"
    if (-not (Test-Path $pidFile)) { Write-Host "$name not running."; continue }
    $processId = [int](Get-Content $pidFile)
    if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
        Stop-ProcessTree $processId
        Write-Host "Stopped $name (PID $processId)."
    } else {
        Write-Host "$name was not running (stale PID file)."
    }
    Remove-Item $pidFile -Force
}

if (-not $KeepDatabase) {
    & "$PSScriptRoot\db.ps1" stop
}
