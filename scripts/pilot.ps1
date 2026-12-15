<#
.SYNOPSIS
  Run the pilot stack (API, worker, web) on localhost against glowlabs_pilot.
.DESCRIPTION
  scripts\pilot.ps1 start [-Mode mock|live]   scripts\pilot.ps1 stop   scripts\pilot.ps1 status

  Loopback only: no tunnel, no public port. Own ports (API 8300, web 3300),
  own web build (apps\web\.next-pilot), own PID/log directory (.run\pilot) and
  storage (.run\pilot\storage), so the application (3100/8100) and the browser
  tests (3200/8200) are left alone. Settings exist only in this run's process
  environment; .env is not touched. The database server is never stopped.
  Prepare the database first: scripts\pilot_db.ps1 [-Recreate]

  -Mode mock  the built-in stand-in for Meta, with a token key made for this
              run and written nowhere. Nothing leaves this machine.
  -Mode live  Meta's real Unified Login. Reads these from the process
              environment of THIS shell (or .env), by name only; values are
              never printed or written:
                GLOWLABS_META_APP_ID  GLOWLABS_META_APP_SECRET
                GLOWLABS_META_CONFIG_ID  GLOWLABS_META_REDIRECT_URI (https)
                GLOWLABS_META_TOKEN_KEY (32 random bytes, base64; keep it:
                losing it means authorizing again)
              optional: GLOWLABS_META_GRAPH_VERSION (default v27.0),
                GLOWLABS_PUBLIC_BASE_URL (default the web origin below).
              Meta sends the browser to the redirect address; that address
              being reachable from the browser is the owner's setup, not done
              by this script.
.EXAMPLE
  scripts\pilot.ps1 start -Mode mock
  scripts\pilot.ps1 status
  scripts\pilot.ps1 stop
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('start', 'stop', 'status')]
    [string]$Action,
    [ValidateSet('mock', 'live')]
    [string]$Mode = 'mock',
    [string]$Database = 'glowlabs_pilot',
    [int]$ApiPort = 8300,
    [int]$WebPort = 3300,
    # The https origin the browser uses, e.g. https://app.example.com. Required
    # for live mode: Meta returns the browser there. It becomes the public base
    # address and an allowed origin, and cookies become Secure. Something in
    # front (the owner's setup) must terminate TLS and forward to the web port.
    [string]$PublicOrigin = '',
    # Proxies in front of the API whose X-Forwarded-For entry is trusted (rate
    # limits). 0 unless every one of them is known to set the header itself.
    [ValidateRange(0, 5)]
    [int]$TrustedProxyHops = 0,
    # Reuse the existing pilot web build.
    [switch]$NoBuild
)
$callerRunDir = $env:GLOWLABS_RUN_DIR
$env:GLOWLABS_RUN_DIR = Join-Path (Split-Path -Parent $PSScriptRoot) '.run\pilot'
. "$PSScriptRoot\_common.ps1"
. "$PSScriptRoot\_pilot_common.ps1"

$LiveRequired = 'GLOWLABS_META_APP_ID', 'GLOWLABS_META_APP_SECRET', 'GLOWLABS_META_CONFIG_ID',
                'GLOWLABS_META_REDIRECT_URI', 'GLOWLABS_META_TOKEN_KEY'

function Test-LiveSettings {
    # Names only. Values are checked but never shown.
    $known = Read-GlowEnv
    $value = { param($n) $v = $known[$n]; if (-not $v) { $v = [Environment]::GetEnvironmentVariable($n, 'Process') }; $v }
    $missing = @($LiveRequired | Where-Object { -not (& $value $_) })
    if ($missing.Count) { throw "Live mode needs these settings in the environment of this shell: $($missing -join ', ')." }
    if (-not ((& $value 'GLOWLABS_META_REDIRECT_URI') -like 'https://*')) {
        throw 'GLOWLABS_META_REDIRECT_URI must be an https:// address.'
    }
    try { $ok = ([Convert]::FromBase64String((& $value 'GLOWLABS_META_TOKEN_KEY'))).Length -eq 32 } catch { $ok = $false }
    if (-not $ok) { throw 'GLOWLABS_META_TOKEN_KEY must be 32 random bytes, base64 encoded.' }
}

function Wait-PortsClosed {
    param([int[]]$Ports)
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $deadline) {
        if (-not ($Ports | Where-Object { Test-PortListening $_ })) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

$savedEnv = Save-GlowEnvironment
$callerOverrides = $env:GLOWLABS_TEST_OVERRIDES
try {
    Assert-PilotDatabase $Database
    foreach ($port in $ApiPort, $WebPort) {
        if ($port -in $ReservedPorts -or $port -lt 1024 -or $port -gt 65535) { throw "Port $port is not available to the pilot stack (3100/8100 application, 3200/8200 browser tests)." }
    }
    $envPorts = Read-GlowEnv
    foreach ($setting in 'GLOWLABS_API_PORT', 'GLOWLABS_WEB_PORT') {
        if ($envPorts.ContainsKey($setting) -and [int]$envPorts[$setting] -in $ApiPort, $WebPort) {
            throw "The pilot ports must differ from $setting of .env."
        }
    }

    switch ($Action) {
        'stop' {
            & "$PSScriptRoot\stop.ps1" -KeepDatabase
            if (Wait-PortsClosed @($ApiPort, $WebPort)) { Write-Host "Ports $ApiPort and $WebPort are closed." }
            else { Write-Host "WARNING: port $ApiPort or $WebPort is still listening."; exit 1 }
        }
        'status' {
            foreach ($name in 'api', 'worker', 'web') {
                $pidFile = Join-Path $RunDir "$name.pid"
                $state = 'stopped'
                if (Test-Path $pidFile) {
                    if (Get-Process -Id ([int](Get-Content $pidFile)) -ErrorAction SilentlyContinue) { $state = 'running' } else { $state = 'stale PID file' }
                }
                Write-Host ("{0,-7}{1}" -f $name, $state)
            }
            foreach ($port in $ApiPort, $WebPort) { Write-Host ("port {0}: {1}" -f $port, $(if (Test-PortListening $port) { 'listening' } else { 'closed' })) }
            try {
                $r = Invoke-WebRequest -Uri "http://127.0.0.1:$ApiPort/api/v1/health" -UseBasicParsing -TimeoutSec 3
                Write-Host "API health: HTTP $($r.StatusCode)"
            } catch { Write-Host 'API health: no answer' }
            Write-Host "database: $Database; run directory: $RunDir"
        }
        'start' {
            if ($Mode -eq 'live') {
                Test-LiveSettings
                if (-not $PublicOrigin) { throw 'Live mode needs -PublicOrigin https://<host> (the origin of GLOWLABS_META_REDIRECT_URI).' }
            }
            if ($PublicOrigin -and $PublicOrigin -notmatch '^https://[A-Za-z0-9.-]+(:\d+)?$') {
                throw '-PublicOrigin must look like https://host or https://host:port, with no path.'
            }
            $storage = Join-Path $RunDir 'storage'
            $overrides = Get-PilotDatabaseOverrides $Database $callerOverrides
            $overrides += ";GLOWLABS_API_PORT=$ApiPort;GLOWLABS_WEB_PORT=$WebPort;GLOWLABS_WEB_DIST_DIR=.next-pilot"
            $overrides += ";GLOWLABS_ALLOWED_ORIGINS=http://127.0.0.1:$WebPort,http://localhost:$WebPort"
            $overrides += ";GLOWLABS_STORAGE_ROOT=$storage;GLOWLABS_SNAPSHOT_STEP_DELAY_MS=0"
            $overrides += ";GLOWLABS_TRUSTED_PROXY_HOPS=$TrustedProxyHops"
            if ($PublicOrigin) {
                # The public origin goes first: it is the base of every link GlowLabs makes.
                $overrides = $overrides -replace 'GLOWLABS_ALLOWED_ORIGINS=', "GLOWLABS_ALLOWED_ORIGINS=$PublicOrigin,"
                $overrides += ";GLOWLABS_PUBLIC_BASE_URL=$PublicOrigin;GLOWLABS_COOKIE_SECURE=true"
            } else {
                $overrides += ';GLOWLABS_COOKIE_SECURE=false'
            }
            if ($Mode -eq 'mock') {
                # Made for this run, written nowhere. A mock connection does not
                # survive a restart of the stack; that is intended.
                $keyBytes = New-Object byte[] 32
                [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($keyBytes)
                $overrides += ";GLOWLABS_META_MODE=mock;GLOWLABS_META_TOKEN_KEY=$([Convert]::ToBase64String($keyBytes))"
            } else {
                # Mode only; the live values stay where the owner keeps them.
                $overrides += ';GLOWLABS_META_MODE=live'
            }
            $env:GLOWLABS_TEST_OVERRIDES = $overrides
            $env:VIRTUAL_ENV = $null
            $cfg = Import-GlowEnv
            if ($cfg['GLOWLABS_DB_NAME'] -ne $Database -or [int]$cfg['GLOWLABS_API_PORT'] -ne $ApiPort) {
                throw 'The pilot selection did not take effect; nothing was started.'
            }
            if ($Mode -eq 'live') {
                # Settings are validated here without showing a value: a failure
                # message of the settings loader can quote what it was given.
                $ErrorActionPreference = 'Continue'
                & $VenvPython -c 'from glowlabs.config import get_settings; get_settings()' *> $null
                $valid = ($LASTEXITCODE -eq 0)
                $ErrorActionPreference = 'Stop'
                if (-not $valid) { throw 'The live Meta settings are not accepted by GlowLabs (see docs\instagram.md, setup C). Nothing was started.' }
            }
            foreach ($port in $ApiPort, $WebPort) {
                if (Test-PortListening $port) { throw "Port $port is in use. Is the pilot stack already running? scripts\pilot.ps1 status" }
            }
            New-Item -ItemType Directory -Force $RunDir | Out-Null
            if (Test-Path $storage) {
                Get-ChildItem $storage -Recurse -File | ForEach-Object { $_.IsReadOnly = $false }
                Remove-Item $storage -Recurse -Force
            }
            # A web build rewrites apps\web	sconfig.json (it adds the include lines
            # of its build directory, reformatted). That file is not the pilot's:
            # its exact bytes are put back afterwards.
            $tsconfig = Join-Path $WebDir 'tsconfig.json'
            $tsconfigBytes = [System.IO.File]::ReadAllBytes($tsconfig)
            try {
                if ($NoBuild) { & "$PSScriptRoot\start.ps1" } else { & "$PSScriptRoot\start.ps1" -Rebuild }
            } finally {
                [System.IO.File]::WriteAllBytes($tsconfig, $tsconfigBytes)
            }
            Write-Host ''
            Write-Host "Pilot stack running, mode $Mode, database $Database."
            if ($PublicOrigin) {
                Write-Host "  Public origin $PublicOrigin (cookies are Secure: sign in there, not on the loopback address)"
                Write-Host "  Callback      $PublicOrigin/api/v1/meta/oauth/callback"
            }
            Write-Host "  Web  http://127.0.0.1:$WebPort/login    (login pilot-owner@glowlabs.test; password in $PilotDir\credentials.json)"
            Write-Host "  API  http://127.0.0.1:$ApiPort/api/docs"
            Write-Host 'Stop with: scripts\pilot.ps1 stop'
        }
    }
} finally {
    Restore-GlowEnvironment $savedEnv
    $env:GLOWLABS_RUN_DIR = $callerRunDir
}
