<#
.SYNOPSIS
  Provision database roles (idempotent) and apply all migrations.
.DESCRIPTION
  Role provisioning uses the cluster superuser from .env; migrations run as the
  schema owner. The database must be running (scripts\db.ps1 start).
#>
[CmdletBinding()]
param(
    # Target database (defaults to GLOWLABS_DB_NAME).
    [string]$Database
)
. "$PSScriptRoot\_common.ps1"
Import-GlowEnv | Out-Null

$extra = @()
if ($Database) { $extra = @('--database', $Database) }
Invoke-Native $VenvPython (@('-m', 'glowlabs.db.provision') + $extra)
Invoke-Native $VenvPython (@('-m', 'glowlabs.db.migrate') + $extra)
