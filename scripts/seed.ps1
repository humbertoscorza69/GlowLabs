<#
.SYNOPSIS
  Load synthetic fixtures: two organizations, four users, three brands.
.DESCRIPTION
  Fixture users sign in with the value of GLOWLABS_SEED_PASSWORD from .env.
  Show it locally with:  (Select-String GLOWLABS_SEED_PASSWORD .env).Line
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"
Import-GlowEnv | Out-Null
Invoke-Native $VenvPython @('-m', 'glowlabs.seed')
