# Shared helpers of scripts\pilot_db.ps1 and scripts\pilot.ps1. Dot-source AFTER
# _common.ps1. Windows PowerShell 5.1. Keep this file ASCII-only.

$script:PilotDir      = Join-Path $RepoRoot '.local\pilot'
$script:PilotRunDir   = Join-Path $RepoRoot '.run\pilot'
$script:PilotDbPort   = '65432'
# Ports of the application (3100/8100) and of the isolated browser tests
# (3200/8200) are never used by the pilot stack.
$script:ReservedPorts = @(3100, 8100, 3200, 8200)

function Assert-PilotDatabase {
    # Only a disposable pilot database, never the application's.
    param([string]$Name)
    if ($Name -cnotmatch '^glowlabs_pilot[a-z0-9_]{0,40}$') {
        throw "Refusing database '$Name': a pilot database is named glowlabs_pilot (lowercase, optional suffix)."
    }
    # The application's name is the one of .env (any override of this process
    # is ignored here: it may well be the pilot's own).
    $held = $env:GLOWLABS_TEST_OVERRIDES
    $env:GLOWLABS_TEST_OVERRIDES = $null
    try { $application = Get-GlowSetting (Read-GlowEnv) 'GLOWLABS_DB_NAME' 'glowlabs' }
    finally { $env:GLOWLABS_TEST_OVERRIDES = $held }
    if ($Name -eq $application) {
        throw "Refusing database '$Name': it is the application database name of this environment."
    }
}

function Save-GlowEnvironment {
    # Every GLOWLABS_* variable of this process, to be put back afterwards:
    # Import-GlowEnv leaves what it loads in the caller's shell.
    $saved = @{}
    foreach ($item in Get-ChildItem Env: | Where-Object { $_.Name -like 'GLOWLABS_*' }) { $saved[$item.Name] = $item.Value }
    return $saved
}

function Restore-GlowEnvironment {
    param([hashtable]$Saved)
    foreach ($item in @(Get-ChildItem Env: | Where-Object { $_.Name -like 'GLOWLABS_*' })) {
        if (-not $Saved.ContainsKey($item.Name)) { [Environment]::SetEnvironmentVariable($item.Name, $null, 'Process') }
    }
    foreach ($name in $Saved.Keys) { [Environment]::SetEnvironmentVariable($name, $Saved[$name], 'Process') }
}

function Get-PilotDatabaseOverrides {
    # Engine, port and name of the pilot database. The caller's own overrides
    # (for example another database port) are kept, except engine and name,
    # which are forced: the pilot never uses the Docker engine.
    param([string]$Database, [string]$CallerOverrides)
    $parts = @("GLOWLABS_DB_ENGINE=portable", "GLOWLABS_DB_PORT=$PilotDbPort")
    if ($CallerOverrides) { $parts += $CallerOverrides; $parts += "GLOWLABS_DB_ENGINE=portable" }
    $parts += "GLOWLABS_DB_NAME=$Database"
    return ($parts -join ';')
}
