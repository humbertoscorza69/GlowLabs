<#
.SYNOPSIS
  Read-only diagnostics for the GlowLabs Windows development/server host.
.DESCRIPTION
  Changes nothing: no installs, no services started, no ports opened, and no
  secret values printed. Exit code 0 when every REQUIRED check passes.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

$results = New-Object System.Collections.Generic.List[object]
function Add-Check {
    param([string]$Name, [string]$Status, [string]$Detail)
    $results.Add([pscustomobject]@{ Check = $Name; Status = $Status; Detail = $Detail })
}
function Get-Version {
    param([string]$File, [string[]]$Arguments)
    # Windows PowerShell turns native stderr into errors; relax that locally.
    $ErrorActionPreference = 'Continue'
    try { return ((& $File @Arguments 2>$null) | Select-Object -First 1) } catch { return $null }
}

# Runtimes ---------------------------------------------------------------------
$os = Get-CimInstance Win32_OperatingSystem
Add-Check 'Windows' 'INFO' "$($os.Caption) $($os.Version) $($os.OSArchitecture)"

foreach ($tool in 'git', 'node', 'pnpm') {
    $cmd = Get-Command $tool -ErrorAction SilentlyContinue
    if ($cmd) { Add-Check $tool 'OK' "$(Get-Version $tool @('--version'))" }
    else { Add-Check $tool 'FAIL' 'not found on PATH' }
}

$uv = Find-Uv
if ($uv) { Add-Check 'uv' 'OK' "$(Get-Version $uv @('--version')) at $uv" }
else { Add-Check 'uv' 'FAIL' 'not found (the copy inside Hermes is deliberately ignored)' }

$pathPython = Get-Command python -ErrorAction SilentlyContinue
if ($pathPython -and $pathPython.Source -match '\\hermes\\') {
    Add-Check 'python on PATH' 'INFO' 'resolves to the Hermes environment; GlowLabs never uses it'
}
if (Test-Path $VenvPython) {
    # The launcher file can exist while its base interpreter does not, so run it.
    $venvVersion = Get-Version $VenvPython @('--version')
    $venvHome = Get-VenvBaseHome
    $insideRepo = $venvHome -and $venvHome.StartsWith($PythonHome, [StringComparison]::OrdinalIgnoreCase)
    if (-not $venvVersion) {
        Add-Check 'Project Python' 'FAIL' "venv cannot start (base interpreter '$venvHome' missing); run scripts\bootstrap.ps1"
    } elseif (-not $insideRepo) {
        Add-Check 'Project Python' 'FAIL' "base interpreter is outside .local\python ('$venvHome'); other programs may not see it. Run scripts\bootstrap.ps1"
    } elseif ($venvVersion -ne "Python $PythonVersion") {
        Add-Check 'Project Python' 'FAIL' "$venvVersion, expected $PythonVersion; run scripts\bootstrap.ps1"
    } else {
        Add-Check 'Project Python' 'OK' "$venvVersion in services\backend\.venv, runtime in .local\python"
    }
} else {
    Add-Check 'Project Python' 'FAIL' 'services\backend\.venv missing; run scripts\bootstrap.ps1'
}
if (Test-Path (Join-Path $WebDir 'node_modules\next')) { Add-Check 'Web dependencies' 'OK' 'apps\web\node_modules present' }
else { Add-Check 'Web dependencies' 'FAIL' 'run scripts\bootstrap.ps1' }

# Configuration ----------------------------------------------------------------
$cfg = Read-GlowEnv
if ($cfg.Count -eq 0) {
    Add-Check '.env' 'FAIL' 'missing; run scripts\bootstrap.ps1'
} else {
    $placeholders = @($cfg.Keys | Where-Object { $cfg[$_] -eq 'CHANGE_ME' })
    if ($placeholders.Count) { Add-Check '.env' 'FAIL' "placeholder values: $($placeholders -join ', ')" }
    else { Add-Check '.env' 'OK' "$($cfg.Count) settings (values not shown)" }
}
foreach ($name in 'GLOWLABS_DB_HOST', 'GLOWLABS_API_HOST', 'GLOWLABS_WEB_HOST') {
    $value = Get-GlowSetting $cfg $name '127.0.0.1'
    if ($value -in @('127.0.0.1', 'localhost', '::1')) { Add-Check "$name loopback" 'OK' $value }
    else { Add-Check "$name loopback" 'FAIL' "'$value' is not loopback" }
}
$tracked = & git -C $RepoRoot ls-files -- .env
if ($tracked) { Add-Check '.env not in git' 'FAIL' '.env is tracked by git' }
else { Add-Check '.env not in git' 'OK' 'untracked' }

# Database engine --------------------------------------------------------------
$engine = Get-GlowSetting $cfg 'GLOWLABS_DB_ENGINE' 'portable'
$docker = Find-Docker
if ($docker) {
    $server = Get-Version $docker @('version', '--format', '{{.Server.Version}}')
    $compose = Get-Version $docker @('compose', 'version', '--short')
    if ($server) { Add-Check 'Docker Engine' 'OK' "server $server, compose $compose" }
    else { Add-Check 'Docker Engine' 'WARN' "CLI at $docker but the engine is not running" }
} else {
    $stale = Get-StartApps | Where-Object { $_.Name -match 'Docker Desktop' }
    $detail = 'CLI not found'
    if ($stale) { $detail += '; a Start menu entry exists but its target is gone (uninstalled)' }
    $level = 'INFO'
    if ($engine -eq 'docker') { $level = 'FAIL' }
    Add-Check 'Docker Engine' $level $detail
}
if ($engine -eq 'portable') {
    if (-not (Test-PortablePathSupported)) { Add-Check 'Install path' 'FAIL' $PortablePathMessage }
    $postgres = Join-Path $PgBin 'postgres.exe'
    if (Test-Path $postgres) {
        Add-Check 'Portable PostgreSQL' 'OK' "$(Get-Version $postgres @('--version'))"
        if (Test-Path (Join-Path $PgData 'PG_VERSION')) { Add-Check 'Data directory' 'OK' '.local\pgdata initialized' }
        else { Add-Check 'Data directory' 'WARN' 'not initialized; run scripts\db.ps1 init' }
    } else {
        Add-Check 'Portable PostgreSQL' 'FAIL' 'missing; run scripts\get-postgres.ps1'
    }
}

# Ports and disk ---------------------------------------------------------------
$ports = [ordered]@{
    'Database' = [int](Get-GlowSetting $cfg 'GLOWLABS_DB_PORT' '55432')
    'API'      = [int](Get-GlowSetting $cfg 'GLOWLABS_API_PORT' '8100')
    'Web'      = [int](Get-GlowSetting $cfg 'GLOWLABS_WEB_PORT' '3100')
}
foreach ($name in $ports.Keys) {
    $listeners = @(Get-NetTCPConnection -LocalPort $ports[$name] -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) {
        $reserved = Get-ReservedPortRange $ports[$name]
        if ($reserved) {
            $setting = @{ 'Database' = 'GLOWLABS_DB_PORT'; 'API' = 'GLOWLABS_API_PORT'; 'Web' = 'GLOWLABS_WEB_PORT' }[$name]
            Add-Check "$name port $($ports[$name])" 'FAIL' (Get-ReservedPortMessage $ports[$name] $reserved $setting)
        } else { Add-Check "$name port $($ports[$name])" 'INFO' 'free (service not running)' }
        continue
    }
    $addresses = ($listeners.LocalAddress | Sort-Object -Unique) -join ', '
    $exposed = @($listeners | Where-Object { $_.LocalAddress -notin @('127.0.0.1', '::1') })
    if ($exposed.Count) { Add-Check "$name port $($ports[$name])" 'FAIL' "listening on $addresses (not loopback only)" }
    else { Add-Check "$name port $($ports[$name])" 'OK' "listening on $addresses" }
}
# Schema revision (read-only; only when the database is already running) --------
if (-not (Test-PortListening $ports['Database'])) {
    Add-Check 'Database schema' 'INFO' 'database not running; not checked (scripts\db.ps1 start, then run this again)'
} elseif (-not (Test-Path $VenvPython)) {
    Add-Check 'Database schema' 'INFO' 'not checked: project Python missing'
} else {
    $ErrorActionPreference = 'Continue'
    # The check must look at the same host, port and database as every other
    # script: give it the effective settings (.env plus process overrides).
    foreach ($key in $cfg.Keys) { [Environment]::SetEnvironmentVariable($key, $cfg[$key], 'Process') }
    $schemaOut = @(& $VenvPython -m glowlabs.db.schema_check 2>&1 | ForEach-Object { "$_" })
    $schemaCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $schemaText = ($schemaOut -join ' ') -replace '^Schema check: \w+\. ', ''
    if ($schemaCode -eq 0) { Add-Check 'Database schema' 'OK' $schemaText }
    else { Add-Check 'Database schema' 'FAIL' $schemaText }
}
$drive = Get-PSDrive -Name $RepoRoot.Substring(0, 1)
$freeGb = [math]::Round($drive.Free / 1GB, 1)
$diskStatus = 'OK'
if ($freeGb -lt 10) { $diskStatus = 'WARN' }
Add-Check 'Free disk' $diskStatus "$freeGb GB on $($drive.Name):"

$results | Format-Table -AutoSize -Wrap
$failed = @($results | Where-Object Status -eq 'FAIL')
if ($failed.Count) { Write-Host "$($failed.Count) required check(s) failed."; exit 1 }
Write-Host 'All required checks passed.'
