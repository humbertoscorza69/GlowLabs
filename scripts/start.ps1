<#
.SYNOPSIS
  Start GlowLabs locally: database, API, worker and web, all on loopback.
.DESCRIPTION
  Processes run in the background; PIDs go to .run\*.pid and output to
  .run\logs\*.log. Stop everything with scripts\stop.ps1.
.EXAMPLE
  scripts\start.ps1 -Migrate -Seed     # first run
  scripts\start.ps1                    # later runs
#>
[CmdletBinding()]
param(
    # Provision database roles and apply migrations before starting.
    [switch]$Migrate,
    # Load the synthetic two-organization fixtures.
    [switch]$Seed,
    # Run the Next.js dev server instead of the production build.
    [switch]$Dev,
    # Force a rebuild of the web app.
    [switch]$Rebuild
)
. "$PSScriptRoot\_common.ps1"

$cfg     = Import-GlowEnv
$apiHost = Get-GlowSetting $cfg 'GLOWLABS_API_HOST' '127.0.0.1'
$apiPort = [int](Get-GlowSetting $cfg 'GLOWLABS_API_PORT' '8100')
$webHost = Get-GlowSetting $cfg 'GLOWLABS_WEB_HOST' '127.0.0.1'
$webPort = [int](Get-GlowSetting $cfg 'GLOWLABS_WEB_PORT' '3100')
Assert-Loopback $apiHost 'GLOWLABS_API_HOST'
Assert-Loopback $webHost 'GLOWLABS_WEB_HOST'

if (-not (Test-Path $VenvPython)) { throw 'Python environment missing. Run scripts\bootstrap.ps1.' }
$nextBin = Join-Path $WebDir 'node_modules\next\dist\bin\next'
if (-not (Test-Path $nextBin)) { throw 'Web dependencies missing. Run scripts\bootstrap.ps1.' }
New-Item -ItemType Directory -Force $LogDir | Out-Null

function Start-Service-Process {
    param([string]$Name, [string]$File, [string]$Arguments, [string]$WorkingDirectory, [int]$Port)
    $pidFile = Join-Path $RunDir "$Name.pid"
    if (Test-Path $pidFile) {
        $existing = Get-Process -Id ([int](Get-Content $pidFile)) -ErrorAction SilentlyContinue
        if ($existing) { Write-Host "$Name already running (PID $($existing.Id))."; return }
    }
    if ($Port -and (Test-PortListening $Port)) { throw "Port $Port needed by $Name is already in use." }
    if ($Port) {
        $reserved = Get-ReservedPortRange $Port
        if ($reserved) { throw (Get-ReservedPortMessage $Port $reserved "GLOWLABS_$($Name.ToUpper())_PORT") }
    }
    # Redirect inside cmd.exe rather than with -RedirectStandard*: those make the
    # child inherit this script's output handles, and a caller that captures
    # our output (CI, another script) would then wait for the service to exit.
    $outLog = Join-Path $LogDir "$Name.log"
    $errLog = Join-Path $LogDir "$Name.err.log"
    $commandLine = "/d /c `"`"$File`" $Arguments > `"$outLog`" 2> `"$errLog`"`""
    $proc = Start-Process -FilePath $env:ComSpec -ArgumentList $commandLine `
        -WorkingDirectory $WorkingDirectory -WindowStyle Hidden -PassThru
    Set-Content -Path $pidFile -Value $proc.Id -Encoding ASCII
    Write-Host "Started $Name (PID $($proc.Id))."
}

function Wait-Http {
    param([string]$Url, [string]$Name, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { return }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    throw "$Name did not become ready at $Url. See $LogDir."
}

# 1. Database
& "$PSScriptRoot\db.ps1" start
if ($Migrate) { & "$PSScriptRoot\migrate.ps1" }
if ($Seed) { Invoke-Native $VenvPython @('-m', 'glowlabs.seed') }

# The code and the database schema must match. This only reads the revision
# (as the restricted application role); it never migrates. -Migrate above is
# the explicit way to apply migrations.
& $VenvPython -m glowlabs.db.schema_check
if ($LASTEXITCODE -ne 0) {
    throw "The database schema does not match this code (see the message above). Nothing was started. To apply migrations after a backup: scripts\backup.ps1, then scripts\start.ps1 -Migrate."
}

# 2. API and worker (project venv; never the Hermes Python)
Start-Service-Process 'api' $VenvPython '-m glowlabs.api.app' $BackendDir $apiPort
Start-Service-Process 'worker' $VenvPython '-m glowlabs.worker.main' $BackendDir 0
Wait-Http "http://${apiHost}:$apiPort/api/v1/health" 'API'

# 3. Web
$node = (Get-Command node).Source
if ($Dev) {
    Start-Service-Process 'web' $node "`"$nextBin`" dev -H $webHost -p $webPort" $WebDir $webPort
} else {
    # Build output directory (apps/web/next.config.ts reads the same setting).
    $distDir = Get-GlowSetting $cfg 'GLOWLABS_WEB_DIST_DIR' '.next'
    if ($Rebuild -or -not (Test-Path (Join-Path (Join-Path $WebDir $distDir) 'BUILD_ID'))) {
        Write-Host 'Building web app...'
        Invoke-Native $node @($nextBin, 'build') $WebDir
    }
    Start-Service-Process 'web' $node "`"$nextBin`" start -H $webHost -p $webPort" $WebDir $webPort
}
Wait-Http "http://${webHost}:$webPort/login" 'Web' 120

Write-Host ''
Write-Host "GlowLabs is running (loopback only):"
Write-Host "  Web  http://${webHost}:$webPort"
Write-Host "  API  http://${apiHost}:$apiPort/api/docs"
Write-Host "Stop with: scripts\stop.ps1"
