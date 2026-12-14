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
# The deterministic fake provider is switched on for this disposable stack only.
$overrides = "GLOWLABS_DB_NAME=$database;GLOWLABS_STORAGE_ROOT=$storage;GLOWLABS_SNAPSHOT_STEP_DELAY_MS=0;GLOWLABS_AI_PROVIDER=fake"
# The built-in stand-in for Meta is switched on for this disposable stack only,
# with a token key that exists for this run and is written nowhere.
$metaKeyBytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($metaKeyBytes)
$overrides += ";GLOWLABS_META_MODE=mock;GLOWLABS_META_TOKEN_KEY=$([Convert]::ToBase64String($metaKeyBytes))"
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
    # Recorded before anything can fail: the cleanup below stops the database
    # server only if this script started it, never one that was already running.
    $databaseWasRunning = Test-PortListening $dbPort
    foreach ($setting in 'GLOWLABS_API_PORT', 'GLOWLABS_WEB_PORT') {
        if (Test-PortListening ([int]$cfg[$setting])) {
            throw "Port $($cfg[$setting]) is in use. Stop the application first: scripts\stop.ps1 -KeepDatabase"
        }
    }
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
    Write-Host ''
    Write-Host '== Offline provider slice (F2-01): synthetic jobs with the fake provider =='
    Invoke-Native $VenvPython @((Join-Path $PSScriptRoot 'demo_f201.py'))
    Write-Host ''
    Write-Host '== Offline conversation workflow: synthetic comments, simulated replies =='
    Invoke-Native $VenvPython @((Join-Path $PSScriptRoot 'demo_conversation.py'))
    Write-Host ''
    Write-Host '== Read-only Instagram connection: mock authorization, sync, revoked access =='
    Invoke-Native $VenvPython @((Join-Path $PSScriptRoot 'demo_instagram.py'))
    Write-Host ''
    Write-Host '== Client connection link and history import: two browsers, mock authorization =='
    Invoke-Native $VenvPython @((Join-Path $PSScriptRoot 'demo_instagram_link.py'))
    $passed = $true
} finally {
    if ($started -and $KeepRunning -and $passed) {
        Write-Host ''
        Write-Host "The demo stack is still running: http://$($cfg['GLOWLABS_WEB_HOST']):$($cfg['GLOWLABS_WEB_PORT'])"
        Write-Host 'Fixture users: owner@aurora.test, editor@aurora.test, viewer@aurora.test, owner@boreal.test'
        Write-Host 'Password: (Select-String GLOWLABS_SEED_PASSWORD .env).Line'
        # This script restores the caller's overrides when it returns, so a bare
        # scripts\stop.ps1 would use the engine and port of .env, which need
        # not be the ones this demo runs on. Print a command that names both.
        $stopOverrides = "GLOWLABS_DB_ENGINE=$(Get-GlowSetting $cfg 'GLOWLABS_DB_ENGINE' 'portable');GLOWLABS_DB_PORT=$dbPort"
        $stopCommand = 'scripts\stop.ps1'
        if ($databaseWasRunning) { $stopCommand += ' -KeepDatabase' }
        Write-Host ''
        Write-Host 'To stop this demo (web, API, worker and its database), run this one line from the repository root, in any PowerShell window:'
        Write-Host ''
        Write-Host "  `$o = `$env:GLOWLABS_TEST_OVERRIDES; `$env:GLOWLABS_TEST_OVERRIDES = '$stopOverrides'; $stopCommand; `$env:GLOWLABS_TEST_OVERRIDES = `$o"
        Write-Host ''
        if ($databaseWasRunning) { Write-Host 'The database server was already running before the demo, so that line leaves it running.' }
        Write-Host 'It names the engine and port this demo uses, and puts your own setting back afterwards. Data and volumes are kept.'
    } elseif ($started) {
        if ($databaseWasRunning) { & "$PSScriptRoot\stop.ps1" -KeepDatabase } else { & "$PSScriptRoot\stop.ps1" }
    } elseif (-not $databaseWasRunning -and (Test-PortListening ([int](Get-GlowSetting (Read-GlowEnv) 'GLOWLABS_DB_PORT' '55432')))) {
        & "$PSScriptRoot\db.ps1" stop
    }
    $env:GLOWLABS_TEST_OVERRIDES = $callerOverrides
}
