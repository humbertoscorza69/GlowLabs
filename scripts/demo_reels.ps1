# Reel analysis demo: SYNTHETIC fixtures -> evidence -> rule-based analysis (no language model).
# Local tools only (ffmpeg, Windows speech/OCR). No network, no downloads, no paid or AI-provider calls.
# Re-runnable: overwrites .local\reels. Exits non-zero if any step fails.
param([string]$Manifest = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'services\backend\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { Write-Host "FAIL: python not found at $py"; exit 1 }
foreach ($t in 'ffmpeg', 'ffprobe') {
  if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { Write-Host "FAIL: $t not on PATH"; exit 1 }
}
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location $root
$results = @()
$mArgs = @()
if ($Manifest) { $mArgs = @('--manifest', $Manifest) }
$sw = [System.Diagnostics.Stopwatch]::StartNew()

function Invoke-Step([string]$Name, [string[]]$PyArgs) {
  Write-Host ""
  Write-Host "=== $Name ==="
  & $py @PyArgs | Out-Host
  $ok = ($LASTEXITCODE -eq 0)
  $script:results += [pscustomobject]@{ Step = $Name; Status = $(if ($ok) { 'PASS' } else { 'FAIL' }) }
  return $ok
}

$steps = @(
  @('fixtures (synthetic media)', (@('scripts\reel_fixtures.py') + $mArgs)),
  @('evidence (video files only)', (@('scripts\reel_evidence.py') + $mArgs)),
  @('analysis: ig_reels_avg_watch_time_ratio (default metric)', (@('scripts\reel_analysis.py') + $mArgs)),
  @('analysis: saves_per_1000_reach', (@('scripts\reel_analysis.py', '--metric', 'saves_per_1000_reach', '--tag', 'saves') + $mArgs))
)
$ok = $true
foreach ($st in $steps) {
  if ($ok) { $ok = Invoke-Step $st[0] $st[1] }
  else { $results += [pscustomobject]@{ Step = $st[0]; Status = 'SKIP' } }
}

if ($ok) {
  Write-Host ""
  Write-Host "=== per-reel transcript accuracy and OCR status (this run) ==="
  Write-Host "(WER = word error rate of the Windows es-ES recognizer vs the manifest script; lower is better)"
  foreach ($f in (Get-ChildItem (Join-Path $root '.local\reels') -Directory | Sort-Object Name)) {
    $p = Join-Path $f.FullName 'evidence.json'
    if (-not (Test-Path $p)) { continue }
    $e = Get-Content -Raw -Encoding UTF8 $p | ConvertFrom-Json
    $t = $e.evaluation.transcript; $o = $e.evaluation.ocr_scene_text_found
    $ocrLimit = @($e.limits | Where-Object { $_ -like 'on-screen text*' })[0]
    Write-Host ("{0}: WER={1} ({2} ref words, {3} hyp words); OCR scene text {4}/{5}; OCR: {6}" -f $e.reel_id, $t.wer, $t.ref_words, $t.hyp_words, $o.matched_scenes, $o.scenes, $ocrLimit)
  }
}

Write-Host ""
Write-Host "=== results ($([math]::Round($sw.Elapsed.TotalSeconds, 1)) s) ==="
foreach ($r in $results) { Write-Host ("{0}  {1}" -f $r.Status, $r.Step) }
Write-Host "outputs: $root\.local\reels\out (analysis*.json, analysis*.md)"
if (-not $ok) { exit 1 }
exit 0
