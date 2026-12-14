"""Reel evidence: extract timestamped evidence from the VIDEO FILES ONLY.

Synthetic fixtures, local tools only, rule-based: ffprobe/ffmpeg (facts, scene
detection, frames, audio), Windows built-in OCR (Windows.Media.Ocr) and the
Windows offline es-ES recognizer (System.Speech.Recognition). No network, no
downloads, no AI-provider calls.

Evidence comes from the media alone. The manifest script text is read ONLY in
evaluate(), to score the transcript (word error rate) and the OCR; that result
is stored under "evaluation", separate from the evidence items. Recognizer and
OCR output is kept verbatim and never "corrected".

Writes .local/reels/<id>/evidence.json per reel.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tests" / "fixtures" / "reels" / "manifest.json"
OUT = ROOT / ".local" / "reels"
SCENE_THRESHOLD = 0.25
OCR_FPS = 4

OCR_PS1 = r"""
param([string]$ListFile, [string]$OutFile, [string]$Lang)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) {
  $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Lang))
if ($engine -eq $null) { throw "no OCR engine for $Lang" }
$files = Get-Content -Raw -Encoding UTF8 -LiteralPath $ListFile | ConvertFrom-Json
$res = @()
foreach ($f in @($files)) {
  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($f)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $r = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $lines = @(); foreach ($l in $r.Lines) { $lines += $l.Text }
  $res += [pscustomobject]@{ file = $f; text = ($lines -join ' '); lines = $lines }
  $stream.Dispose()
}
$json = ConvertTo-Json -InputObject @{ engine = $engine.RecognizerLanguage.LanguageTag; frames = @($res) } -Depth 6
[IO.File]::WriteAllText($OutFile, $json, (New-Object Text.UTF8Encoding $false))
"""

ASR_PS1 = r"""
param([string]$Wav, [string]$OutFile, [double]$TotalSeconds)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$eng = New-Object System.Speech.Recognition.SpeechRecognitionEngine((New-Object System.Globalization.CultureInfo('es-ES')))
$eng.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$eng.SetInputToWaveFile($Wav)
$null = Register-ObjectEvent -InputObject $eng -EventName SpeechRecognized -SourceIdentifier sr
$null = Register-ObjectEvent -InputObject $eng -EventName SpeechRecognitionRejected -SourceIdentifier rej
$null = Register-ObjectEvent -InputObject $eng -EventName RecognizeCompleted -SourceIdentifier done
# async + Multiple: Result.Audio.AudioPosition is then relative to the start of the stream
$eng.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
$phrases = @(); $rejected = 0; $fin = $false; $timedOut = $false
while (-not $fin) {
  $ev = Wait-Event -Timeout 120
  if ($ev -eq $null) { $timedOut = $true; break }
  $r = $ev.SourceEventArgs.Result
  switch ($ev.SourceIdentifier) {
    'sr' {
      $words = @(); foreach ($w in $r.Words) { $words += [pscustomobject]@{ text = $w.Text; confidence = [double]$w.Confidence } }
      $phrases += [pscustomobject]@{ text = $r.Text; confidence = [double]$r.Confidence; t_start = $r.Audio.AudioPosition.TotalSeconds; duration = $r.Audio.Duration.TotalSeconds; words = $words }
    }
    'rej' { $rejected++ }
    'done' { $fin = $true }
  }
  Remove-Event -EventIdentifier $ev.EventIdentifier
}
$info = $eng.RecognizerInfo
$json = ConvertTo-Json -InputObject @{ recognizer = @{ name = $info.Name; id = $info.Id; culture = $info.Culture.Name; description = $info.Description }; rejected_segments = $rejected; timed_out = $timedOut; phrases = @($phrases) } -Depth 6
[IO.File]::WriteAllText($OutFile, $json, (New-Object Text.UTF8Encoding $false))
"""


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        sys.stderr.write(f"command failed ({p.returncode}): {' '.join(cmd[:3])} ...\n{p.stderr[-1500:]}\n")
        raise SystemExit(1)
    return p


def run_ps(script: str, name: str, work: Path, args: list[str]) -> subprocess.CompletedProcess:
    ps1 = work / f"{name}.ps1"
    ps1.write_text(script, encoding="utf-8-sig")
    return run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), *args])


def as_list(x) -> list:
    return [] if x is None else (x if isinstance(x, list) else [x])


def normalize_words(text: str) -> list[str]:
    s = unicodedata.normalize("NFD", text.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", s)


def word_error_rate(ref: list[str], hyp: list[str]) -> dict:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
            prev, d[j] = d[j], cur
    dist = d[len(hyp)]
    return {"wer": round(dist / len(ref), 4) if ref else None, "edit_distance": dist,
            "ref_words": len(ref), "hyp_words": len(hyp)}


def probe(video: Path) -> dict:
    p = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(video)])
    j = json.loads(p.stdout)
    streams = []
    for s in j["streams"]:
        keep = ("codec_type", "codec_name", "width", "height", "r_frame_rate", "pix_fmt", "sample_rate", "channels", "duration")
        streams.append({k: s[k] for k in keep if k in s})
    return {"duration_s": round(float(j["format"]["duration"]), 3), "size_bytes": int(j["format"]["size"]),
            "format": j["format"]["format_name"], "streams": streams}


def detect_scenes(video: Path, duration: float) -> list[float]:
    p = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-an",
             "-vf", f"select='gt(scene,{SCENE_THRESHOLD})',showinfo", "-f", "null", "-"])
    changes = [round(float(m), 3) for m in re.findall(r"pts_time:([0-9.]+)", p.stderr)]
    return [t for t in changes if 0.2 < t < duration - 0.2]


def ocr_frames(frames: list[Path], work: Path, lang: str) -> dict:
    lst = work / "ocr_list.json"
    lst.write_text(json.dumps([str(f) for f in frames]), encoding="utf-8")
    out = work / "ocr_out.json"
    run_ps(OCR_PS1, "ocr", work, ["-ListFile", str(lst), "-OutFile", str(out), "-Lang", lang])
    return json.loads(out.read_text(encoding="utf-8-sig"))


def merge_ocr(samples: list[tuple[float, str]], step: float) -> list[dict]:
    """Merge consecutive near-identical OCR samples into time intervals (verbatim, most frequent text)."""
    runs, cur = [], None
    for t, text in samples:
        key = " ".join(normalize_words(text))
        if len(key) < 3:
            cur = None
            continue
        if cur and difflib.SequenceMatcher(None, cur["key"], key).ratio() >= 0.85:
            cur["texts"].append(text)
            cur["t_end"] = t + step
        else:
            cur = {"key": key, "texts": [text], "t_start": t, "t_end": t + step}
            runs.append(cur)
    return [{"t_start": round(r["t_start"], 3), "t_end": round(r["t_end"], 3),
             "text": Counter(r["texts"]).most_common(1)[0][0]} for r in runs]


def evaluate(reel_id: str, items: list[dict], manifest: dict | None) -> dict:
    """Scores against the manifest script. NOT evidence; kept apart under 'evaluation'."""
    if not manifest:
        return {"note": "manifest not available: no evaluation"}
    reel = next((r for r in manifest["reels"] if r["id"] == reel_id), None)
    if not reel:
        return {"note": f"{reel_id} not in manifest"}
    ref = normalize_words(" ".join(s["speech"] for s in reel["scenes"]))
    hyp = normalize_words(" ".join(i["text"] for i in items if i["kind"] == "speech"))
    ocr_texts = [i["text"] for i in items if i["kind"] == "on_screen_text"]
    matched = 0
    for s in reel["scenes"]:
        want = " ".join(normalize_words(s["text"]))
        if any(difflib.SequenceMatcher(None, want, " ".join(normalize_words(t))).ratio() >= 0.8 for t in ocr_texts):
            matched += 1
    return {
        "reference": "manifest script text (never used as evidence)",
        "transcript": {**word_error_rate(ref, hyp), "normalization": "lowercase, accents stripped, punctuation dropped"},
        "ocr_scene_text_found": {"matched_scenes": matched, "scenes": len(reel["scenes"]), "similarity_threshold": 0.8},
    }


def process(video: Path, out: Path, manifest: dict | None) -> dict:
    rid = video.stem
    work = out / rid
    for sub in ("frames", "ocr_frames", "audio"):
        shutil.rmtree(work / sub, ignore_errors=True)
        (work / sub).mkdir(parents=True, exist_ok=True)
    limits: list[str] = []
    media = probe(video)
    dur = media["duration_s"]
    src = {"file": str(video)}
    items: list[dict] = []

    # 1. scenes + one frame per scene
    changes = detect_scenes(video, dur)
    bounds = [0.0, *changes, dur]
    for n in range(len(bounds) - 1):
        a, b = bounds[n], bounds[n + 1]
        mid = round((a + b) / 2, 2)
        frame = work / "frames" / f"scene{n + 1:02d}_t{mid:06.2f}.jpg"
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(mid), "-i", str(video),
             "-frames:v", "1", "-q:v", "3", str(frame)])
        items.append({"id": f"{rid}:scene{n + 1}", "kind": "visual_scene", "t_start": round(a, 3), "t_end": round(b, 3),
                      "text": None, "confidence": None, "frame": str(frame), "frame_t": mid,
                      "source": {"tool": f"ffmpeg scene detection gt(scene,{SCENE_THRESHOLD})", **src}})

    # 2. on-screen text (Windows OCR, sampled frames)
    ocr_info = None
    if shutil.which("powershell.exe"):
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf", f"fps={OCR_FPS}",
             "-q:v", "3", str(work / "ocr_frames" / "f_%04d.jpg")])
        frames = sorted((work / "ocr_frames").glob("f_*.jpg"))
        try:
            ocr = ocr_frames(frames, work, "es-ES")
            ocr_info = ocr.get("engine")
            samples = [(i / OCR_FPS, f["text"] or "") for i, f in enumerate(as_list(ocr["frames"]))]
            for n, r in enumerate(merge_ocr(samples, 1.0 / OCR_FPS), 1):
                items.append({"id": f"{rid}:ocr{n}", "kind": "on_screen_text", **r, "confidence": None,
                              "source": {"tool": "Windows.Media.Ocr (es-ES)", **src}})
            limits.append(f"on-screen text: Windows.Media.Ocr engine {ocr_info}, sampled at {OCR_FPS} fps "
                          f"(time resolution 0.25 s); the engine returns no confidence")
        except SystemExit:
            limits.append("on-screen text not extracted: Windows OCR call failed (see stderr)")
    else:
        limits.append("on-screen text not extracted: no OCR language installed")

    # 3. audio -> 16 kHz mono WAV -> Windows es-ES recognizer
    wav = work / "audio" / f"{rid}.wav"
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(wav)])
    asr_out = work / "asr_out.json"
    run_ps(ASR_PS1, "asr", work, ["-Wav", str(wav), "-OutFile", str(asr_out), "-TotalSeconds", str(dur)])
    asr = json.loads(asr_out.read_text(encoding="utf-8-sig"))
    rec = asr["recognizer"]
    phrases = as_list(asr.get("phrases"))
    for n, ph in enumerate(phrases, 1):
        items.append({"id": f"{rid}:speech{n}", "kind": "speech", "t_start": round(ph["t_start"], 3),
                      "t_end": round(ph["t_start"] + ph["duration"], 3), "text": ph["text"],
                      "confidence": round(ph["confidence"], 4), "words": as_list(ph.get("words")),
                      "source": {"tool": f"System.Speech.Recognition {rec['name']} ({rec['culture']}) dictation grammar", **src}})
    limits.append(f"speech: recognizer '{rec['name']}' id {rec['id']} culture {rec['culture']}, offline dictation grammar; "
                  f"phrase-level timings only (no word timings), machine transcript, may contain errors")
    if not phrases:
        limits.append("speech: the recognizer returned no phrases for this audio")
    if asr.get("rejected_segments"):
        limits.append(f"speech: the recognizer rejected {asr['rejected_segments']} segment(s) as unrecognizable (dropped, no text)")
    if asr.get("timed_out"):
        limits.append("speech: recognition timed out before completion; transcript may be truncated")
    limits.append("not extracted: music/sound events, objects, faces, camera motion, speaker identity")

    items.sort(key=lambda i: (i["t_start"], i["kind"]))
    evidence = {"schema": "reel-evidence/1", "reel_id": rid, "synthetic": True, "media": media, "items": items,
                "limits": limits, "evaluation": evaluate(rid, items, manifest)}
    (work / "evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    return evidence


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--manifest", default=str(MANIFEST), help="used ONLY for the separate evaluation block")
    a = ap.parse_args()
    out = Path(a.out)
    mp = Path(a.manifest)
    manifest = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else None
    videos = sorted((out / "videos").glob("*.mp4"))
    if not videos:
        sys.stderr.write(f"no videos in {out / 'videos'}; run reel_fixtures.py first\n")
        return 1
    print("evidence: from video files only (ffprobe/ffmpeg, Windows OCR, Windows es-ES recognizer)")
    for v in videos:
        ev = process(v, out, manifest)
        kinds = Counter(i["kind"] for i in ev["items"])
        e = ev["evaluation"].get("transcript", {})
        o = ev["evaluation"].get("ocr_scene_text_found", {})
        print(f"  {ev['reel_id']}: {dict(kinds)} WER={e.get('wer')} (ref {e.get('ref_words')} words) "
              f"OCR scene text {o.get('matched_scenes')}/{o.get('scenes')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
