<#
.SYNOPSIS
  Prepare the disposable pilot database (glowlabs_pilot) on the portable
  PostgreSQL engine: create, migrate to head, verify, seed one member.
.DESCRIPTION
  Never touches .env, the Docker engine or the application databases. Only a
  database named glowlabs_pilot... that is not the application's database name
  is accepted. The engine is started if it is not running; it is never stopped.
  Seeded: one organization (pilot-studio), one owner member, one brand
  (pilot-brand). The generated password is written only to
  .local\pilot\credentials.json (git-ignored) and is never printed.
  Without -Recreate an existing database is migrated and kept (data and
  password stay). With -Recreate it is dropped and rebuilt, and the password
  is replaced.
.EXAMPLE
  scripts\pilot_db.ps1              # create or bring up to date
  scripts\pilot_db.ps1 -Recreate    # drop and rebuild: a clean start
#>
[CmdletBinding()]
param(
    [string]$Database = 'glowlabs_pilot',
    # Drop the pilot database and build it again.
    [switch]$Recreate
)
. "$PSScriptRoot\_common.ps1"
. "$PSScriptRoot\_pilot_common.ps1"

Assert-PilotDatabase $Database
$savedEnv = Save-GlowEnvironment
$callerOverrides = $env:GLOWLABS_TEST_OVERRIDES
try {
    $env:GLOWLABS_TEST_OVERRIDES = Get-PilotDatabaseOverrides $Database $callerOverrides
    $env:VIRTUAL_ENV = $null
    $cfg = Import-GlowEnv
    if ($cfg['GLOWLABS_DB_NAME'] -ne $Database -or $cfg['GLOWLABS_DB_ENGINE'] -ne 'portable') {
        throw 'The database selection did not take effect; nothing was changed.'
    }
    $dbPort = Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' $PilotDbPort
    Write-Host "== Pilot database '$Database' on the portable engine, port $dbPort =="

    & "$PSScriptRoot\db.ps1" start

    $provision = @('-m', 'glowlabs.db.provision', '--database', $Database)
    if ($Recreate) { $provision += '--drop' }
    Invoke-Native $VenvPython $provision
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.migrate', '--database', $Database)

    $tool = Join-Path $PSScriptRoot 'pilot_db_tool.py'
    $seedArgs = @($tool, 'seed', '--database', $Database)
    if ($Recreate) { $seedArgs += '--rotate' }
    Invoke-Native $VenvPython $seedArgs

    # Verification: the revision as the schema owner, and the runtime role's
    # own compatibility check (the one the API and worker make when they start).
    Invoke-Native $VenvPython @($tool, 'revision', '--database', $Database)
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.schema_check', '--database', $Database, '--role', 'app')

    Write-Host ''
    Write-Host "Pilot database ready: $Database (revision recorded in $PilotDir\pilot.json)."
    Write-Host "Login: pilot-owner@glowlabs.test, password in $PilotDir\credentials.json (not printed)."
    Write-Host ''
    Write-Host 'Process-scoped overrides that select this database (nothing is written to .env):'
    Write-Host ''
    Write-Host "  `$env:GLOWLABS_TEST_OVERRIDES = '$(Get-PilotDatabaseOverrides $Database '')'"
    Write-Host ''
    Write-Host 'scripts\pilot.ps1 sets these itself, plus its own ports, storage and Meta mode:'
    Write-Host '  scripts\pilot.ps1 start -Mode mock     # or: -Mode live (see the header of scripts\pilot.ps1)'
} finally {
    Restore-GlowEnvironment $savedEnv
}
