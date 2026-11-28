<#
.SYNOPSIS
  Prepare an isolated GlowLabs development environment on Windows.
.DESCRIPTION
  Idempotent. Creates .env with random local passwords (if missing), installs
  locked Python and Node dependencies into project-local folders, and
  initializes the database directory. Does not start services, install
  machine-wide software, or open ports.
#>
[CmdletBinding()]
param(
    # Skip dependency installation (only create .env and init the database).
    [switch]$SkipInstall
)
. "$PSScriptRoot\_common.ps1"

# 1. .env ---------------------------------------------------------------------
if (-not (Test-Path $EnvFile)) {
    $lines = Get-Content (Join-Path $RepoRoot '.env.example') -Encoding UTF8
    $lines = $lines | ForEach-Object {
        if ($_ -match '^(GLOWLABS_[A-Z_]+)=CHANGE_ME$') { "$($Matches[1])=$(New-RandomSecret)" } else { $_ }
    }
    [System.IO.File]::WriteAllLines($EnvFile, [string[]]$lines, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host 'Created .env with generated local passwords (gitignored).'
} else {
    Write-Host '.env already exists; left unchanged.'
}
$cfg = Import-GlowEnv

if (-not $SkipInstall) {
    # 2. Python: project-local .venv, never the Hermes environment -------------
    $uv = Find-Uv
    if (-not $uv) { throw 'uv not found (excluding the Hermes copy). See https://docs.astral.sh/uv/ and README.' }
    Write-Host "Installing Python $PythonVersion into .local\python and syncing dependencies with $uv ..."
    Sync-GlowPython $uv

    # 3. Node: frozen lockfile -------------------------------------------------
    if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) { throw 'pnpm not found on PATH.' }
    Write-Host 'Installing web dependencies...'
    Invoke-Native 'pnpm.cmd' @('install', '--frozen-lockfile') $WebDir
}

# 4. Database directory --------------------------------------------------------
$engine = Get-GlowSetting $cfg 'GLOWLABS_DB_ENGINE' 'portable'
if ($engine -eq 'portable') {
    if (-not (Test-Path (Join-Path $PgBin 'postgres.exe'))) {
        Write-Warning 'Portable PostgreSQL missing. Run scripts\get-postgres.ps1, then scripts\bootstrap.ps1 again.'
    } else {
        & "$PSScriptRoot\db.ps1" init
    }
}

Write-Host ''
Write-Host 'Bootstrap finished. Next: scripts\start.ps1 -Migrate -Seed'
