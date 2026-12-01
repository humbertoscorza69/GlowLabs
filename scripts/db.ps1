<#
.SYNOPSIS
  Manage the local PostgreSQL instance: init | start | stop | status.
.DESCRIPTION
  Engine comes from GLOWLABS_DB_ENGINE in .env:
    portable  PostgreSQL binaries in .local\pgsql, data in .local\pgdata
    docker    Docker Compose (infra\compose\compose.yaml)
  Both listen on loopback only.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('init', 'start', 'stop', 'status')]
    [string]$Action
)
. "$PSScriptRoot\_common.ps1"

$cfg    = Import-GlowEnv
$engine = Get-GlowSetting $cfg 'GLOWLABS_DB_ENGINE' 'portable'
$dbHost = Get-GlowSetting $cfg 'GLOWLABS_DB_HOST' '127.0.0.1'
$port   = [int](Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432')
Assert-Loopback $dbHost 'GLOWLABS_DB_HOST'

function Test-PortableRunning {
    if (-not (Test-Path (Join-Path $PgData 'PG_VERSION'))) { return $false }
    # Windows PowerShell turns native stderr into errors; relax that locally.
    $ErrorActionPreference = 'Continue'
    & (Join-Path $PgBin 'pg_ctl.exe') -D $PgData status *> $null
    return ($LASTEXITCODE -eq 0)
}

function Initialize-Portable {
    if (-not (Test-Path (Join-Path $PgBin 'initdb.exe'))) {
        throw "Portable PostgreSQL not found. Run scripts\get-postgres.ps1 first."
    }
    if (Test-Path (Join-Path $PgData 'PG_VERSION')) {
        Write-Host "Data directory already initialized: $PgData"
        return
    }
    if (-not (Test-PortablePathSupported)) { throw $PortablePathMessage }
    $adminUser = Get-GlowSetting $cfg 'GLOWLABS_DB_ADMIN_USER' 'postgres'
    $pwFile = Join-Path $LocalDir ('pwfile-' + [guid]::NewGuid().ToString('N'))
    try {
        # initdb reads the superuser password from a file; remove it right after.
        [System.IO.File]::WriteAllText($pwFile, $cfg['GLOWLABS_DB_ADMIN_PASSWORD'])
        Invoke-Native (Join-Path $PgBin 'initdb.exe') @(
            '-D', $PgData, '-U', $adminUser, '--auth=scram-sha-256', "--pwfile=$pwFile",
            '--encoding=UTF8', '--locale=C')
    } finally {
        Remove-Item $pwFile -Force -ErrorAction SilentlyContinue
    }
    Add-Content -Path (Join-Path $PgData 'postgresql.conf') -Encoding ASCII -Value @(
        '', '# GlowLabs: loopback only', "listen_addresses = '127.0.0.1'", "port = $port")
}

function Invoke-Compose {
    param([string[]]$ComposeArgs)
    $docker = Find-Docker
    if (-not $docker) { throw 'Docker CLI not found. Install Docker Desktop or set GLOWLABS_DB_ENGINE=portable.' }
    # Docker needs its helpers (docker-credential-desktop) on PATH. A shell
    # opened before the install does not have them; fix this process only.
    $dockerBin = Split-Path -Parent $docker
    if (($env:Path -split ';') -notcontains $dockerBin) { $env:Path = "$dockerBin;$env:Path" }
    Invoke-Native $docker (@('compose', '-f', $ComposeFile, '--env-file', $EnvFile) + $ComposeArgs)
}

New-Item -ItemType Directory -Force $LogDir | Out-Null
function Get-PortableRunningPort {
    # The port the running server really listens on (line 4 of postmaster.pid),
    # which is not necessarily the one configured now.
    $pidFile = Join-Path $PgData 'postmaster.pid'
    if (-not (Test-Path $pidFile)) { return $null }
    $lines = @(Get-Content $pidFile)
    if ($lines.Count -ge 4 -and $lines[3] -match '^\s*(\d+)\s*$') { return [int]$Matches[1] }
    return $null
}

switch ("$engine/$Action") {
    'portable/init'   { Initialize-Portable }
    'portable/start'  {
        Initialize-Portable
        if (Test-PortableRunning) {
            $actual = Get-PortableRunningPort
            if ($actual -and $actual -ne $port) {
                throw "PostgreSQL is already running on port $actual, but GLOWLABS_DB_PORT is $port. Stop it (scripts\db.ps1 stop) and start again, or use the same port setting for every command."
            }
            Write-Host "PostgreSQL already running on 127.0.0.1:$port"; break
        }
        if (Test-PortListening $port) { throw "Port $port is already in use by another process." }
        $reserved = Get-ReservedPortRange $port
        if ($reserved) { throw (Get-ReservedPortMessage $port $reserved 'GLOWLABS_DB_PORT') }
        # Start-Process (not the call operator): the server must not inherit this
        # script's output handles, or a caller capturing output waits forever.
        # The port is passed explicitly so GLOWLABS_DB_PORT is what decides it,
        # also when it differs from the value written into postgresql.conf at
        # init time (for example a process-level override while Windows has
        # reserved the configured port).
        $pgCtlArgs = "-D `"$PgData`" -l `"$(Join-Path $LogDir 'postgres.log')`" -o `"-p $port`" -w -t 60 start"
        $proc = Start-Process -FilePath (Join-Path $PgBin 'pg_ctl.exe') -ArgumentList $pgCtlArgs `
            -WindowStyle Hidden -PassThru
        $proc.WaitForExit()
        if (-not (Test-PortableRunning)) { throw "PostgreSQL failed to start. See $LogDir\postgres.log" }
        Write-Host "PostgreSQL started on 127.0.0.1:$port"
    }
    'portable/stop'   {
        if (Test-PortableRunning) {
            Invoke-Native (Join-Path $PgBin 'pg_ctl.exe') @('-D', $PgData, '-m', 'fast', '-w', 'stop')
        } else { Write-Host 'PostgreSQL is not running.' }
    }
    'portable/status' {
        if (Test-PortableRunning) {
            $actual = Get-PortableRunningPort
            if ($actual -and $actual -ne $port) { Write-Host "running (portable) on 127.0.0.1:$actual - NOT the configured port $port" }
            else { Write-Host "running (portable) on 127.0.0.1:$port" }
        }
        else { Write-Host 'stopped (portable)' }
    }
    'docker/init'     { Write-Host 'Nothing to initialize: the Compose volume is created on first start.' }
    'docker/start'    {
        $reserved = Get-ReservedPortRange $port
        if ($reserved -and -not (Test-PortListening $port)) { throw (Get-ReservedPortMessage $port $reserved 'GLOWLABS_DB_PORT') }
        Invoke-Compose @('up', '-d', '--wait')
    }
    'docker/stop'     { Invoke-Compose @('stop') }
    'docker/status'   { Invoke-Compose @('ps') }
    default           { throw "Unknown GLOWLABS_DB_ENGINE '$engine' (use portable or docker)." }
}
