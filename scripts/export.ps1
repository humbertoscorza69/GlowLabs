<#
.SYNOPSIS
  Export the GlowLabs database and all asset files, with a checksum manifest.
.DESCRIPTION
  Writes a new directory under backups\ (gitignored) containing database.dump,
  the asset files and manifest.json (format "glowlabs.export", version 1).
  The database list of assets and the dump come from one snapshot. Contains no
  role passwords and nothing from .env. Never overwrites an existing export.
  Needs the database running and the PostgreSQL client tools (.local\pgsql\bin).
.EXAMPLE
  scripts\export.ps1
  scripts\export.ps1 -Verify backups\glowlabs-export-20261128T120000Z
#>
[CmdletBinding()]
param(
    [string]$OutputDirectory,
    [string]$Database,
    [string]$Verify
)
. "$PSScriptRoot\_common.ps1"
$cfg = Import-GlowEnv
$env:VIRTUAL_ENV = $null

if ($Verify) {
    Invoke-Native $VenvPython @('-m', 'glowlabs.storage.export', 'verify', '--export', (Resolve-Path $Verify).Path)
    return
}
if (-not $OutputDirectory) {
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $OutputDirectory = Join-Path $RepoRoot "backups\glowlabs-export-$stamp"
}
$arguments = @('-m', 'glowlabs.storage.export', 'export', '--out', $OutputDirectory)
if ($Database) { $arguments += @('--database', $Database) }
Invoke-Native $VenvPython $arguments
