<#
.SYNOPSIS
  Run GlowLabs tests.
.DESCRIPTION
  backend  pytest against a real PostgreSQL. Creates and drops its own
           databases (glowlabs_test*); never touches the application database.
           Needs the database running: scripts\db.ps1 start
  web      TypeScript check and translation-catalog tests.
  e2e      Browser tests in installed Edge and Chrome. Needs the full stack
           running with fixtures: scripts\start.ps1 -Migrate -Seed
           Writes jobs into the application database.
.EXAMPLE
  scripts\test.ps1                 # backend + web
  scripts\test.ps1 -Suite e2e
#>
[CmdletBinding()]
param(
    [ValidateSet('default', 'backend', 'web', 'e2e', 'all')]
    [string]$Suite = 'default'
)
. "$PSScriptRoot\_common.ps1"
Import-GlowEnv | Out-Null
$env:VIRTUAL_ENV = $null

if ($Suite -in 'default', 'backend', 'all') {
    Write-Host '== backend (pytest) =='
    Invoke-Native $VenvPython @('-m', 'pytest') $BackendDir
}
if ($Suite -in 'default', 'web', 'all') {
    Write-Host '== web (typecheck, i18n catalogs) =='
    Invoke-Native 'pnpm.cmd' @('typecheck') $WebDir
    Invoke-Native 'pnpm.cmd' @('test:unit') $WebDir
}
if ($Suite -in 'e2e', 'all') {
    Write-Host '== e2e (Edge, Chrome) =='
    Invoke-Native 'pnpm.cmd' @('test:e2e') $WebDir
}
