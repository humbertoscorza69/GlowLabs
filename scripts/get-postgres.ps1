<#
.SYNOPSIS
  Download the pinned portable PostgreSQL binaries into .local\pgsql (no admin,
  no installer, no Windows service, nothing outside this repository).
.DESCRIPTION
  Source: EnterpriseDB "binaries" zip, the Windows build linked from
  postgresql.org. The archive is checked against a pinned SHA-256 and the
  extracted postgres.exe must carry a valid Authenticode signature.
  This is the development fallback while Docker Desktop is not installed.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

$Version = '17.12-2'
$Sha256  = '520C8C6F19ABB3B31FA83EC5E486E2F769EEDD7593D94E60A7CDA8A5BFB4DF91'
$Name    = "postgresql-$Version-windows-x64-binaries.zip"
$Url     = "https://get.enterprisedb.com/postgresql/$Name"

if (Test-Path (Join-Path $PgBin 'postgres.exe')) {
    Write-Host "PostgreSQL already present: $(& (Join-Path $PgBin 'postgres.exe') --version)"
    return
}

$downloads = Join-Path $LocalDir 'downloads'
New-Item -ItemType Directory -Force $downloads | Out-Null
$zip = Join-Path $downloads $Name

if (-not (Test-Path $zip)) {
    Write-Host "Downloading $Url (about 370 MB)..."
    Invoke-Native 'curl.exe' @('-L', '--fail', '--silent', '--show-error', '-o', $zip, $Url)
}

$actual = (Get-FileHash $zip -Algorithm SHA256).Hash
if ($actual -ne $Sha256) {
    throw "Checksum mismatch for $Name. Expected $Sha256, got $actual. File left in place for inspection."
}

Write-Host 'Extracting...'
Invoke-Native 'tar.exe' @('-xf', $zip, '-C', $LocalDir)

$signature = Get-AuthenticodeSignature (Join-Path $PgBin 'postgres.exe')
if ($signature.Status -ne 'Valid') {
    throw "postgres.exe signature is '$($signature.Status)'; refusing to use it."
}
Write-Host "Ready: $(& (Join-Path $PgBin 'postgres.exe') --version), signed by $($signature.SignerCertificate.Subject)"
