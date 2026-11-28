<#
.SYNOPSIS
  Back up the GlowLabs database to backups\ (pg_dump custom format) with a
  SHA-256 manifest.
.DESCRIPTION
  The dump contains schema, data, policies and grants. It contains no role
  passwords and nothing from .env. Session rows hold only token digests.
  Requires the portable PostgreSQL client tools (.local\pgsql\bin). With the
  docker engine, run pg_dump inside the container instead (see README).
#>
[CmdletBinding()]
param(
    [string]$Database,
    [string]$OutputDirectory
)
. "$PSScriptRoot\_common.ps1"
$cfg = Import-GlowEnv
if (-not $Database) { $Database = Get-GlowSetting $cfg 'GLOWLABS_DB_NAME' 'glowlabs' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $RepoRoot 'backups' }
$pgDump = Join-Path $PgBin 'pg_dump.exe'
if (-not (Test-Path $pgDump)) { throw 'pg_dump not found in .local\pgsql\bin (run scripts\get-postgres.ps1).' }

New-Item -ItemType Directory -Force $OutputDirectory | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$dump  = Join-Path $OutputDirectory "$Database-$stamp.dump"

$env:PGPASSWORD = $cfg['GLOWLABS_DB_MIGRATOR_PASSWORD']
try {
    Invoke-Native $pgDump @(
        '-h', (Get-GlowSetting $cfg 'GLOWLABS_DB_HOST' '127.0.0.1'),
        '-p', (Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432'),
        '-U', 'glowlabs_migrator', '-Fc', '-f', $dump, $Database)
} finally {
    $env:PGPASSWORD = $null
}

$hash = (Get-FileHash $dump -Algorithm SHA256).Hash
$manifest = [ordered]@{
    database   = $Database
    created_at = $stamp
    file       = (Split-Path -Leaf $dump)
    sha256     = $hash
    bytes      = (Get-Item $dump).Length
    format     = 'pg_dump custom (-Fc), PostgreSQL 17'
}
$manifest | ConvertTo-Json | Out-File -FilePath "$dump.manifest.json" -Encoding ascii
Write-Host "Backup written: $dump"
Write-Host "SHA-256: $hash"
