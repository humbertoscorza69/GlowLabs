# Shared helpers for GlowLabs lifecycle scripts. Dot-source from other scripts.
# Windows PowerShell 5.1 compatible. Keep this file ASCII-only.

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:RepoRoot   = Split-Path -Parent $PSScriptRoot
$script:EnvFile    = Join-Path $RepoRoot '.env'
$script:RunDir     = Join-Path $RepoRoot '.run'
# A second, isolated stack (scripts\e2e.ps1 -Isolated) keeps its PID files and
# logs apart from the application's, so stopping one never stops the other.
if ($env:GLOWLABS_RUN_DIR) { $script:RunDir = $env:GLOWLABS_RUN_DIR }
$script:LogDir     = Join-Path $RunDir 'logs'
$script:LocalDir   = Join-Path $RepoRoot '.local'
$script:PgHome     = Join-Path $LocalDir 'pgsql'
$script:PgBin      = Join-Path $PgHome 'bin'
$script:PgData     = Join-Path $LocalDir 'pgdata'
# The Python runtime lives inside the repository, not in uv's default
# %APPDATA%\uv\python. A packaged (MSIX) app such as an agent desktop client
# gets a private, redirected copy of %APPDATA%: an interpreter installed from
# there does not exist for any other program, and the venv breaks for them.
$script:PythonHome    = Join-Path $LocalDir 'python'
$script:PythonVersion = '3.12.13'
$script:BackendDir = Join-Path $RepoRoot 'services\backend'
$script:WebDir     = Join-Path $RepoRoot 'apps\web'
$script:VenvPython = Join-Path $BackendDir '.venv\Scripts\python.exe'
$script:ComposeFile = Join-Path $RepoRoot 'infra\compose\compose.yaml'

function Read-GlowEnv {
    # Parse .env into a hashtable. Does not print values.
    $values = @{}
    if (-not (Test-Path $EnvFile)) { return $values }
    foreach ($line in Get-Content $EnvFile -Encoding UTF8) {
        $trimmed = $line.Trim()
        if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }
        $idx = $trimmed.IndexOf('=')
        if ($idx -lt 1) { continue }
        $values[$trimmed.Substring(0, $idx).Trim()] = $trimmed.Substring($idx + 1).Trim()
    }
    # Test-only overrides, e.g. "GLOWLABS_DB_NAME=glowlabs_e2e;GLOWLABS_STORAGE_ROOT=.run/e2e".
    # Set by scripts\e2e.ps1 for its own run so an isolated test stack never
    # needs an edit of .env. Nothing sets this variable in normal use.
    if ($env:GLOWLABS_TEST_OVERRIDES) {
        foreach ($pair in $env:GLOWLABS_TEST_OVERRIDES.Split(';')) {
            $idx = $pair.IndexOf('=')
            if ($idx -lt 1) { continue }
            $key = $pair.Substring(0, $idx).Trim()
            if ($key -notlike 'GLOWLABS_*') { throw "Test override '$key' is not a GLOWLABS_ setting." }
            $values[$key] = $pair.Substring($idx + 1).Trim()
        }
    }
    return $values
}

function Import-GlowEnv {
    # Load .env into this process so child processes inherit it.
    if (-not (Test-Path $EnvFile)) {
        throw ".env not found. Run scripts\bootstrap.ps1 first."
    }
    $values = Read-GlowEnv
    foreach ($key in $values.Keys) {
        [Environment]::SetEnvironmentVariable($key, $values[$key], 'Process')
    }
    return $values
}

function Get-GlowSetting {
    param([hashtable]$Values, [string]$Name, [string]$Default)
    if ($Values.ContainsKey($Name) -and $Values[$Name] -ne '') { return $Values[$Name] }
    return $Default
}

function Assert-Loopback {
    param([string]$HostName, [string]$Setting)
    if ($HostName -notin @('127.0.0.1', 'localhost', '::1')) {
        throw "$Setting must be a loopback address (got '$HostName'). Exposing services is not authorized."
    }
}

function Test-PortablePathSupported {
    # PostgreSQL on Windows cannot initialize or run a cluster whose program or
    # data directory contains characters outside ASCII (initdb fails with
    # "invalid byte sequence for encoding UTF8"). Spaces are fine.
    return (($PgHome + $PgData) -notmatch '[^\x00-\x7F]')
}

$script:PortablePathMessage = "Portable PostgreSQL cannot run from a folder whose path has characters outside ASCII (accents, n with tilde, ...): '$RepoRoot'. Move the GlowLabs folder to a path with plain letters (spaces are fine), or use GLOWLABS_DB_ENGINE=docker."

function Find-Uv {
    # Any uv on PATH except the one that ships inside the Hermes agent install.
    $candidates = @(Get-Command uv -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notmatch '\\hermes\\' })
    if ($candidates.Count -eq 0) { return $null }
    return $candidates[0].Source
}

function Get-VenvBaseHome {
    # 'home' recorded in the venv: the directory of its base interpreter.
    $cfgFile = Join-Path $BackendDir '.venv\pyvenv.cfg'
    if (-not (Test-Path $cfgFile)) { return $null }
    $line = Get-Content $cfgFile | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
    if (-not $line) { return $null }
    return ($line -split '=', 2)[1].Trim()
}

function Sync-GlowPython {
    # Install the pinned interpreter into .local\python (no registry entry, no
    # PATH shim) and build services\backend\.venv from uv.lock with it.
    param([string]$Uv)
    $env:VIRTUAL_ENV = $null
    $env:UV_PYTHON_INSTALL_DIR = $PythonHome
    Invoke-Native $Uv @('python', 'install', $PythonVersion, '--no-bin', '--no-registry')
    $dir = Get-ChildItem $PythonHome -Directory -Filter "cpython-$PythonVersion-*" | Select-Object -First 1
    if (-not $dir) { throw "Python $PythonVersion was not installed into $PythonHome." }
    $python = Join-Path $dir.FullName 'python.exe'
    Invoke-Native $Uv @('sync', '--project', $BackendDir, '--locked', '--python', $python)
}

function Find-Docker {
    $cmd = Get-Command docker -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    # A shell opened before Docker Desktop was installed has a stale PATH, so
    # also check the per-machine and per-user install locations.
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Test-PortListening {
    param([int]$Port)
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

function Get-ReservedPortRange {
    # Windows can reserve TCP port ranges (Hyper-V, WSL, Docker); nothing can
    # listen inside one, and the ranges may change after a restart. Returns
    # "start-end" of the range that contains the port, or $null.
    param([int]$Port)
    $ErrorActionPreference = 'Continue'
    $lines = & netsh.exe interface ipv4 show excludedportrange protocol=tcp 2>$null
    foreach ($line in $lines) {
        if ($line -match '^\s*(\d+)\s+(\d+)') {
            if ($Port -ge [int]$Matches[1] -and $Port -le [int]$Matches[2]) { return "$($Matches[1])-$($Matches[2])" }
        }
    }
    return $null
}

function Get-ReservedPortMessage {
    param([int]$Port, [string]$Range, [string]$Setting)
    return "Windows has reserved TCP ports $Range, which includes $Setting=$Port, so nothing can listen there. Choose a port outside the reserved ranges (list them with: netsh interface ipv4 show excludedportrange protocol=tcp): set $Setting in .env, or for this PowerShell session only: `$env:GLOWLABS_TEST_OVERRIDES = '$Setting=65432'. Use the same setting for every script."
}

function Invoke-Native {
    # Run a native command and fail on a non-zero exit code.
    param([string]$File, [string[]]$Arguments, [string]$WorkingDirectory)
    if ($WorkingDirectory) { Push-Location $WorkingDirectory }
    try {
        & $File @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$File exited with code $LASTEXITCODE" }
    } finally {
        if ($WorkingDirectory) { Pop-Location }
    }
}

function New-RandomSecret {
    param([int]$Bytes = 24)
    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    return (($buffer | ForEach-Object { $_.ToString('x2') }) -join '')
}

function Stop-ProcessTree {
    param([int]$ProcessId)
    if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
        & taskkill.exe /PID $ProcessId /T /F 2>$null | Out-Null
    }
}
