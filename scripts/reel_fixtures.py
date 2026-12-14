"""Reel fixtures: build 4 SYNTHETIC vertical Reels for the invented brand
"Cafe Lumen (invented account)" from tests/fixtures/reels/manifest.json.

Synthetic fixtures, local tools only, rule-based:
- backgrounds + on-screen text: ffmpeg (color/gradients + drawtext);
- voice: Windows built-in System.Speech.Synthesis (Microsoft Helena Desktop, es-ES);
- no network, no downloads, no paid or AI-provider calls, no third-party media.

Output (git-ignored): .local/reels/videos/<id>.mp4 and
.local/reels/fixtures/<id>/ (tts wavs, text files, fixture_timing.json).
The timing file records what the fixture builder actually produced; the evidence
step never reads it (evidence is extracted from the video files only).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import textwrap
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tests" / "fixtures" / "reels" / "manifest.json"
OUT = ROOT / ".local" / "reels"
FONT = "C\\:/Windows/Fonts/arialbd.ttf"  # escaped for the ffmpeg filter syntax

TTS_PS1 = r"""
param([string]$JobsFile, [string]$Voice)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice($Voice)
$jobs = Get-Content -Raw -Encoding UTF8 -LiteralPath $JobsFile | ConvertFrom-Json
foreach ($j in @($jobs)) {
  $s.SetOutputToWaveFile($j.out)
  $s.Speak($j.text)
  $s.SetOutputToNull()
}
$s.Dispose()
"""


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        sys.stderr.write(f"command failed ({p.returncode}): {' '.join(cmd[:4])} ...\n{p.stderr[-1500:]}\n")
        raise SystemExit(1)
    return p


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def synthesize(manifest: dict, work: Path) -> None:
    """One PowerShell call renders every scene's speech to a WAV."""
    jobs = []
    for reel in manifest["reels"]:
        d = work / reel["id"]
        d.mkdir(parents=True, exist_ok=True)
        for i, sc in enumerate(reel["scenes"], 1):
            jobs.append({"text": sc["speech"], "out": str(d / f"speech_{i}.wav")})
    jobs_file = work / "tts_jobs.json"
    jobs_file.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    ps1 = work / "tts.ps1"
    ps1.write_text(TTS_PS1, encoding="utf-8-sig")
    voice = manifest["_meta"]["voice"]["name"]
    run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1),
         "-JobsFile", str(jobs_file), "-Voice", voice])


def color(hexstr: str) -> str:
    return "0x" + hexstr.lstrip("#")


def build_reel(reel: dict, meta: dict, work: Path, video_out: Path) -> dict:
    v = meta["video"]
    size = f"{v['width']}x{v['height']}"
    d = work / reel["id"]
    n = len(reel["scenes"])
    durs, starts, speech_spans = [], [], []
    t = 0.0
    for i, sc in enumerate(reel["scenes"], 1):
        sp = wav_seconds(d / f"speech_{i}.wav")
        dur = round(max(sc["dur"], sc["speech_delay"] + sp + 0.3), 1)
        starts.append(round(t, 3))
        durs.append(dur)
        speech_spans.append([round(t + sc["speech_delay"], 2), round(t + sc["speech_delay"] + sp, 2)])
        t += dur
    total = round(t, 1)

    graph, ins = [], []
    for i, sc in enumerate(reel["scenes"]):
        # large on-screen text, wrapped by hand (drawtext does not wrap), UTF-8 file
        (d / f"text_{i + 1}.txt").write_text("\n".join(textwrap.wrap(sc["text"], 15)), encoding="utf-8")
        bg = sc["bg"]
        if len(bg) == 1:
            src = f"color=c={color(bg[0])}:s={size}:r={v['fps']}:d={durs[i]}"
        else:
            src = (f"gradients=s={size}:r={v['fps']}:d={durs[i]}:c0={color(bg[0])}:c1={color(bg[1])}"
                   f":x0=0:y0=0:x1=0:y1={v['height']}:speed=0")
        graph.append(
            f"{src},format=yuv420p,drawtext=fontfile='{FONT}':textfile=text_{i + 1}.txt:fontsize=48:"
            f"fontcolor={color(sc.get('fg', '#ffffff'))}:line_spacing=14:x=(w-text_w)/2:y=(h-text_h)/2:"
            f"enable='gte(t,{sc['text_delay']})'[v{i}]")
        ins += ["-i", f"speech_{i + 1}.wav"]
        ms = int(sc["speech_delay"] * 1000)
        graph.append(
            f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,adelay={ms},"
            f"apad=whole_dur={durs[i]},atrim=0:{durs[i]},asetpts=N/SR/TB[a{i}]")
    cat = "".join(f"[v{i}][a{i}]" for i in range(n))
    graph.append(f"{cat}concat=n={n}:v=1:a=1[v][a]")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *ins,
           "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
           "-r", str(v["fps"]), "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
           str(video_out)]
    run(cmd, cwd=d)  # relative text/wav names keep the filter free of drive-letter escaping
    timing = {
        "synthetic": True,
        "scene_starts_s": starts,
        "scene_durations_s": durs,
        "speech_spans_s": speech_spans,
        "total_s": total,
    }
    (d / "fixture_timing.json").write_text(json.dumps(timing, indent=2), encoding="utf-8")
    return timing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    out = Path(a.out)
    (out / "videos").mkdir(parents=True, exist_ok=True)
    work = out / "fixtures"
    work.mkdir(parents=True, exist_ok=True)
    print("fixtures: SYNTHETIC media, local ffmpeg + Windows TTS only")
    synthesize(manifest, work)
    for reel in manifest["reels"]:
        dest = out / "videos" / f"{reel['id']}.mp4"
        timing = build_reel(reel, manifest["_meta"], work, dest)
        total = timing["total_s"]
        if not 12.0 <= total <= 20.0:
            sys.stderr.write(f"{reel['id']}: duration {total}s outside 12-20 s\n")
            return 1
        print(f"  {reel['id']}: {len(reel['scenes'])} scenes, {total}s, {dest.stat().st_size // 1024} KiB -> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
