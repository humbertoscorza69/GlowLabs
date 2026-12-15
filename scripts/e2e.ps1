<#
.SYNOPSIS
  Run the browser tests (Edge and Chrome) against an isolated test stack.
.DESCRIPTION
  Starts API, worker and web on the usual loopback ports, but pointed at a
  disposable database (glowlabs_e2e, dropped and rebuilt on every run) and a
  disposable storage directory (.run\e2e-storage). The application database,
  the application's files and .env are not touched: the test settings exist
  only in this run's process environment.
  The application must be stopped first (the test stack uses the same ports),
  unless -Isolated is given: then the test stack uses its own ports (web 3200,
  API 8200), its own web build directory (apps\web\.next-isolated) and its own
  PID and log directory (.run\isolated), and a running application or demo is
  left alone. The two modes never share a disposable resource: -Isolated uses
  the database glowlabs_e2e_isolated and the storage directory
  .run/isolated/e2e-storage, so a standard run and an isolated run on the
  same database server cannot drop or rebuild each other's database.
  Everything this script starts is stopped at the end; the database server is
  left as it was found.
.EXAMPLE
  scripts\e2e.ps1
  scripts\e2e.ps1 -Engine docker      # use the Docker Compose database for this run
  scripts\e2e.ps1 -NoBuild            # reuse the existing web build
  scripts\e2e.ps1 -Isolated           # next to a running application or demo
#>
[CmdletBinding()]
param(
    [ValidateSet('', 'portable', 'docker')]
    [string]$Engine = '',
    [switch]$NoBuild,
    # Own ports, build directory and run directory; see the description.
    [switch]$Isolated
)
$callerRunDir = $env:GLOWLABS_RUN_DIR
if ($Isolated) { $env:GLOWLABS_RUN_DIR = Join-Path (Split-Path -Parent $PSScriptRoot) '.run\isolated' }
. "$PSScriptRoot\_common.ps1"

# One disposable database per mode: each run drops and rebuilds only its own.
$database = if ($Isolated) { 'glowlabs_e2e_isolated' } else { 'glowlabs_e2e' }
$storage  = Join-Path $RunDir 'e2e-storage'
# The deterministic fake provider is switched on for this disposable stack only.
$overrides = "GLOWLABS_DB_NAME=$database;GLOWLABS_STORAGE_ROOT=$storage;GLOWLABS_UPLOAD_MAX_BYTES=1048576;GLOWLABS_PROXY_JSON_MAX_BYTES=65536;GLOWLABS_SNAPSHOT_STEP_DELAY_MS=0;GLOWLABS_AI_PROVIDER=fake"
# The built-in stand-in for Meta is switched on for this disposable stack only,
# with a token key that exists for this run and is written nowhere.
$metaKeyBytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($metaKeyBytes)
$overrides += ";GLOWLABS_META_MODE=mock;GLOWLABS_META_TOKEN_KEY=$([Convert]::ToBase64String($metaKeyBytes))"
# With TRUSTED_PROXY_HOPS=0 every browser of the suite is one address, so the public
# endpoints' per-address limits are raised far above what the suite sends. The one
# test of the rate-limited message intercepts the request instead of hitting the limit.
$overrides += ';GLOWLABS_RATE_LIMIT_INSPECT_PER_ADDRESS=100000;GLOWLABS_RATE_LIMIT_START_PER_ADDRESS=100000;GLOWLABS_RATE_LIMIT_RESULT_PER_ADDRESS=100000;GLOWLABS_RATE_LIMIT_CALLBACK_PER_ADDRESS=100000;GLOWLABS_RATE_LIMIT_GLOBAL_PER_ENDPOINT=1000000'
if ($Engine) { $overrides += ";GLOWLABS_DB_ENGINE=$Engine" }
if ($Isolated) {
    $overrides += ';GLOWLABS_API_PORT=8200;GLOWLABS_WEB_PORT=3200;GLOWLABS_WEB_DIST_DIR=.next-isolated'
    $overrides += ';GLOWLABS_ALLOWED_ORIGINS=http://127.0.0.1:3200,http://localhost:3200'
}
# Keep overrides the caller already set for this process (for example another
# database port while Windows has reserved the configured one); ours win.
$callerOverrides = $env:GLOWLABS_TEST_OVERRIDES
if ($callerOverrides) { $overrides = "$callerOverrides;$overrides" }
$env:GLOWLABS_TEST_OVERRIDES = $overrides
$env:VIRTUAL_ENV = $null

$started = $false
$databaseWasRunning = $false
try {
    $cfg = Import-GlowEnv
    $dbPort = [int](Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432')
    # Recorded before anything can fail: the cleanup below stops the database
    # server only if this script started it, never one that was already running.
    $databaseWasRunning = Test-PortListening $dbPort
    foreach ($setting in 'GLOWLABS_API_PORT', 'GLOWLABS_WEB_PORT') {
        $port = [int]$cfg[$setting]
        if (Test-PortListening $port) {
            throw "Port $port is in use. Stop the application first: scripts\stop.ps1 -KeepDatabase"
        }
    }
    & "$PSScriptRoot\db.ps1" start

    # Disposable by name: this script only ever drops the database of its mode.
    if ($database -notin 'glowlabs_e2e', 'glowlabs_e2e_isolated') { throw "Refusing to rebuild '$database'." }
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.provision', '--database', $database, '--drop')
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.migrate', '--database', $database)
    Invoke-Native $VenvPython @('-m', 'glowlabs.seed', '--database', $database)
    if (Test-Path $storage) {
        Get-ChildItem $storage -Recurse -File | ForEach-Object { $_.IsReadOnly = $false }
        Remove-Item $storage -Recurse -Force
    }

    $started = $true
    if ($NoBuild) { & "$PSScriptRoot\start.ps1" } else { & "$PSScriptRoot\start.ps1" -Rebuild }
    Write-Host "== e2e (Edge, Chrome) on database '$database' =="
    Invoke-Native 'pnpm.cmd' @('test:e2e') $WebDir
} finally {
    if ($started) {
        if ($databaseWasRunning) { & "$PSScriptRoot\stop.ps1" -KeepDatabase } else { & "$PSScriptRoot\stop.ps1" }
    } elseif (-not $databaseWasRunning -and (Test-PortListening ([int](Get-GlowSetting (Read-GlowEnv) 'GLOWLABS_DB_PORT' '55432')))) {
        & "$PSScriptRoot\db.ps1" stop
    }
    $env:GLOWLABS_TEST_OVERRIDES = $callerOverrides
    $env:GLOWLABS_RUN_DIR = $callerRunDir
}
