<#
.SYNOPSIS
  Restore a GlowLabs export (database plus assets) into a NEW database and a
  NEW storage directory, and verify it.
.DESCRIPTION
  Never overwrites: the target database must not exist, the target storage
  directory must not exist or be empty, and it cannot be the application's own
  storage root. The export is checked against its manifest before anything is
  created; afterwards every asset row of the restored database is checked
  against the restored files. To use the restored copy, set GLOWLABS_DB_NAME
  and GLOWLABS_STORAGE_ROOT in .env and restart.
.EXAMPLE
  scripts\restore-export.ps1 -ExportDirectory backups\glowlabs-export-20261128T120000Z `
      -TargetDatabase glowlabs_restored -TargetStorage .local\storage-restored
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ExportDirectory,
    [Parameter(Mandatory = $true)][string]$TargetDatabase,
    [Parameter(Mandatory = $true)][string]$TargetStorage
)
. "$PSScriptRoot\_common.ps1"
$cfg = Import-GlowEnv
$env:VIRTUAL_ENV = $null
if ($TargetDatabase -notmatch '^[a-z][a-z0-9_]{0,62}$') { throw 'TargetDatabase must be lowercase letters, digits and underscores.' }
if (-not [System.IO.Path]::IsPathRooted($TargetStorage)) { $TargetStorage = Join-Path $RepoRoot $TargetStorage }

Invoke-Native $VenvPython @(
    '-m', 'glowlabs.storage.export', 'restore',
    '--export', (Resolve-Path $ExportDirectory).Path,
    '--target-database', $TargetDatabase,
    '--target-storage', $TargetStorage)
