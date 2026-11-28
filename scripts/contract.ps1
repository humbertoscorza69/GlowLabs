<#
.SYNOPSIS
  Regenerate (or check) the API contract and the web client's types.
.DESCRIPTION
  contracts\openapi.json is produced from the backend's request and response
  models; apps\web\src\lib\api-types.gen.ts is produced from that file. Both
  are committed. Run this after changing an API model, and commit the result.
  With -Check nothing is written: the script fails if either file is out of
  date. Does not need the database or any running service.
.EXAMPLE
  scripts\contract.ps1
  scripts\contract.ps1 -Check
#>
[CmdletBinding()]
param([switch]$Check)
. "$PSScriptRoot\_common.ps1"
$env:VIRTUAL_ENV = $null

if ($Check) {
    Invoke-Native $VenvPython @('-m', 'glowlabs.api.openapi', '--check')
    Invoke-Native 'node' @('tools/gen-api-types.mjs', '--check') $WebDir
} else {
    Invoke-Native $VenvPython @('-m', 'glowlabs.api.openapi')
    Invoke-Native 'node' @('tools/gen-api-types.mjs') $WebDir
}
