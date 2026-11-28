<#
.SYNOPSIS
  Restore a GlowLabs backup into a NEW database and verify it.
.DESCRIPTION
  Never overwrites an existing database: the target must not exist. Checks the
  dump against its SHA-256 manifest, restores in a single transaction, then
  prints row counts per table so they can be compared with the source.
  To switch the application to the restored copy, set GLOWLABS_DB_NAME in .env
  and restart.
.EXAMPLE
  scripts\restore.ps1 -BackupFile backups\glowlabs-20261126T190000Z.dump -TargetDatabase glowlabs_restored
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$BackupFile,
    [Parameter(Mandatory = $true)][string]$TargetDatabase
)
. "$PSScriptRoot\_common.ps1"
$cfg = Import-GlowEnv
if ($TargetDatabase -notmatch '^[a-z][a-z0-9_]{0,62}$') { throw 'TargetDatabase must be lowercase letters, digits and underscores.' }
$BackupFile = (Resolve-Path $BackupFile).Path
$pgRestore = Join-Path $PgBin 'pg_restore.exe'
$psql      = Join-Path $PgBin 'psql.exe'
if (-not (Test-Path $pgRestore)) { throw 'pg_restore not found in .local\pgsql\bin.' }

$manifestPath = "$BackupFile.manifest.json"
if (Test-Path $manifestPath) {
    $expected = (Get-Content $manifestPath -Raw | ConvertFrom-Json).sha256
    $actual = (Get-FileHash $BackupFile -Algorithm SHA256).Hash
    if ($expected -ne $actual) { throw "Checksum mismatch: backup file is corrupt or was modified." }
    Write-Host 'Checksum verified.'
} else {
    Write-Warning 'No manifest next to the backup; checksum not verified.'
}

$connection = @(
    '-h', (Get-GlowSetting $cfg 'GLOWLABS_DB_HOST' '127.0.0.1'),
    '-p', (Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432'),
    '-U', 'glowlabs_migrator')
$env:PGPASSWORD = $cfg['GLOWLABS_DB_MIGRATOR_PASSWORD']
try {
    $exists = & $psql @connection -d postgres -At -c "SELECT 1 FROM pg_database WHERE datname = '$TargetDatabase'"
    if ($exists -eq '1') { throw "Database '$TargetDatabase' already exists. Choose a new name; this script never overwrites." }

    # Empty database owned by the schema owner, with the standard roles.
    Invoke-Native $VenvPython @('-m', 'glowlabs.db.provision', '--database', $TargetDatabase)
    Invoke-Native $pgRestore (@($connection) + @('-d', $TargetDatabase, '--exit-on-error', '--single-transaction', $BackupFile))

    Write-Host "Restored into '$TargetDatabase'. Row counts:"
    $tables = 'users', 'sessions', 'organizations', 'memberships', 'brands', 'jobs', 'job_results', 'audit_events', 'usage_events'
    $query = ($tables | ForEach-Object { "SELECT '$_' AS table_name, count(*) FROM $_" }) -join ' UNION ALL '
    Invoke-Native $psql (@($connection) + @('-d', $TargetDatabase, '-c', "$query ORDER BY 1"))
    Invoke-Native $psql (@($connection) + @('-d', $TargetDatabase, '-At', '-c', "SELECT 'schema revision: ' || version_num FROM alembic_version"))
} finally {
    $env:PGPASSWORD = $null
}
