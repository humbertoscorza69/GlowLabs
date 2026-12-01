<#
.SYNOPSIS
  Run the VS-01 demo on an isolated stack with synthetic fixtures.
.DESCRIPTION
  Starts API, worker and web on the usual loopback ports, pointed at a
  disposable database (glowlabs_demo, dropped and rebuilt on every run) and a
  disposable storage directory (.run\demo-storage). The application database,
  the application's files and .env are not touched: the demo settings exist
  only in this run's process environment.
  Then runs the scripted walk-through (scripts\demo_vs01.py), which prints one
  PASS line per step. See docs\demo-vs01.md for what each step shows.
  The application must be stopped first (the demo uses the same ports).
.EXAMPLE
  scripts\demo.ps1                 # run the walk-through, then stop everything
  scripts\demo.ps1 -KeepRunning    # leave the demo stack up to click through it
  scripts\demo.ps1 -Engine docker  # use the Docker Compose database for this run
#>
[CmdletBinding()]
param(
    [ValidateSet('', 'portable', 'docker')]
    [string]$Engine = '',
    # Leave the stack running afterwards; stop it with scripts\stop.ps1.
    [switch]$KeepRunning,
    # Reuse the existing web build.
    [switch]$NoBuild
)
. "$PSScriptRoot\_common.ps1"

$database = 'glowlabs_demo'
$storage  = Join-Path $RunDir 'demo-storage'
$overrides = "GLOWLABS_DB_NAME=$database;GLOWLABS_STORAGE_ROOT=$storage;GLOWLABS_SNAPSHOT_STEP_DELAY_MS=0"
if ($Engine) { $overrides += ";GLOWLABS_DB_ENGINE=$Engine" }
# Keep overrides the caller already set (for example another database port).
$callerOverrides = $env:GLOWLABS_TEST_OVERRIDES
if ($callerOverrides) { $overrides = "$callerOverrides;$overrides" }
$env:GLOWLABS_TEST_OVERRIDES = $overrides
$env:VIRTUAL_ENV = $null

$started = $false
$passed = $false
$databaseWasRunning = $false
try {
    $cfg = Import-GlowEnv
    $dbPort = [int](Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432')
    foreach ($setting in 'GLOWLABS_API_PORT', 'GLOWLABS_WEB_PORT') {
        if (Test-PortListening ([int]$cfg[$setting])) {
            throw "Port $($cfg[$setting]) is in use. Stop the application first: scripts\stop.ps1 -KeepDatabase"
        }
    }
    $databaseWasRunning = Test-PortListening $dbPort
    & "$PSScriptRoot\db.ps1" start

    # Disposable by name: this script only ever drops glowlabs_demo.
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.provision', '--database', $database, '--drop')
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.migrate', '--database', $database)
    Invoke-Native $VenvPython @('-m', 'glowlabs.seed', '--database', $database)
    if (Test-Path $storage) {
        Get-ChildItem $storage -Recurse -File | ForEach-Object { $_.IsReadOnly = $false }
        Remove-Item $storage -Recurse -Force
    }

    $started = $true
    if ($NoBuild) { & "$PSScriptRoot\start.ps1" } else { & "$PSScriptRoot\start.ps1" -Rebuild }
    Write-Host ''
    Write-Host "== VS-01 demo on database '$database' =="
    Invoke-Native $VenvPython @((Join-Path $PSScriptRoot 'demo_vs01.py'))
    $passed = $true
} finally {
    if ($started -and $KeepRunning -and $passed) {
        Write-Host ''
        Write-Host "The demo stack is still running: http://$($cfg['GLOWLABS_WEB_HOST']):$($cfg['GLOWLABS_WEB_PORT'])"
        Write-Host 'Fixture users: owner@aurora.test, editor@aurora.test, viewer@aurora.test, owner@boreal.test'
        Write-Host 'Password: (Select-String GLOWLABS_SEED_PASSWORD .env).Line'
        Write-Host 'Stop it with scripts\stop.ps1 in a PowerShell window with the same GLOWLABS_TEST_OVERRIDES, or close this session and run scripts\stop.ps1.'
    } elseif ($started) {
        if ($databaseWasRunning) { & "$PSScriptRoot\stop.ps1" -KeepDatabase } else { & "$PSScriptRoot\stop.ps1" }
    } elseif (-not $databaseWasRunning -and (Test-PortListening ([int](Get-GlowSetting (Read-GlowEnv) 'GLOWLABS_DB_PORT' '55432')))) {
        & "$PSScriptRoot\db.ps1" stop
    }
    $env:GLOWLABS_TEST_OVERRIDES = $callerOverrides
}
