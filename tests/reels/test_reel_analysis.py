"""Tests for the SYNTHETIC reel analysis demo (rule-based, no language model).

Pure-function tests run on hand-written evidence documents (standard library
only, no database). The media pipeline test needs ffmpeg + Windows speech and
is skipped when those tools are missing.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import reel_analysis as ra  # noqa: E402


def ev(rid, dur=15.0, speech=(), text=(), scene_starts=(0.0, 4.0)):
    """Hand-written evidence document: speech/text are (t_start, t_end, text)."""
    items, bounds = [], [*scene_starts, dur]
    for n in range(len(bounds) - 1):
        items.append({"id": f"{rid}:scene{n + 1}", "kind": "visual_scene", "t_start": bounds[n], "t_end": bounds[n + 1],
                      "text": None, "confidence": None, "source": {"tool": "t", "file": "f"}})
    for n, (a, b, t) in enumerate(speech, 1):
        items.append({"id": f"{rid}:speech{n}", "kind": "speech", "t_start": a, "t_end": b, "text": t, "confidence": 0.6,
                      "source": {"tool": "t", "file": "f"}})
    for n, (a, b, t) in enumerate(text, 1):
        items.append({"id": f"{rid}:ocr{n}", "kind": "on_screen_text", "t_start": a, "t_end": b, "text": t, "confidence": None,
                      "source": {"tool": "t", "file": "f"}})
    items.sort(key=lambda i: i["t_start"])
    return {"reel_id": rid, "media": {"duration_s": dur}, "items": items, "limits": ["test"]}


def metrics_item(rid, posted="2026-11-20T10:00:00+0000", **over):
    m = {"reach": 1000, "views": 1500, "saved": 50, "shares": 5, "total_interactions": 90,
         "ig_reels_avg_watch_time": 6000, "like_count": 40, "comments_count": 4}
    u = {}
    for k, v in over.items():
        if isinstance(v, str):
            m.pop(k)
            u[k] = v
        else:
            m[k] = v
    return {"id": rid, "ig_media_id": rid, "media_product_type": "REELS", "posted_at": posted, "metrics": m, "unavailable": u}


# ---- CTA lexicon -----------------------------------------------------------
def test_cta_spanish_spoken_and_on_screen():
    e = ev("r", dur=14, speech=[(11.0, 13.0, "reserva tu cata en el enlace del perfil")],
           text=[(11.0, 14.0, "Reserva tu cata en el enlace del perfil")])
    c = ra.detect_cta(e)
    assert c["detected"] and len(c["spoken"]) == 1 and len(c["on_screen"]) == 1
    assert c["spoken"][0]["seconds_from_end"] == 3.0 and c["spoken"][0]["id"] == "r:speech1"
    assert {"reserva", "enlace", "perfil"} <= set(c["spoken"][0]["words"])


def test_cta_english_and_accents():
    c = ra.detect_cta(ev("r", speech=[(10, 12, "Follow us and book now")]))
    assert c["detected"] and c["spoken"][0]["words"] == ["book", "follow"]
    assert ra.detect_cta(ev("r", text=[(10, 12, "Síguenos")]))["detected"]


def test_cta_none():
    c = ra.detect_cta(ev("r", speech=[(1, 3, "gracias por vernos")], text=[(1, 3, "Nos vemos pronto")]))
    assert not c["detected"] and c["summary"] == "no CTA detected" and c["spoken"] == [] and c["on_screen"] == []


# ---- hook window ------------------------------------------------------------
def test_hook_window_only_first_three_seconds():
    e = ev("r", speech=[(0.2, 2.0, "sabes por que tu cafe sabe amargo"), (3.4, 5.0, "tres trucos")],
           text=[(0.0, 3.2, "¿Por qué amargo?"), (3.5, 6.0, "Paso 1")], scene_starts=(0.0, 3.2))
    h = ra.hook_of(e)
    assert [x["id"] for x in h["said"]] == ["r:speech1"] and [x["id"] for x in h["shown"]] == ["r:ocr1"]
    assert h["first_speech_t"] == 0.2 and h["first_on_screen_text_t"] == 0.0 and h["first_scene_change_t"] == 3.2
    assert h["has_question"] and not h["has_number"]


def test_hook_number_and_late_start():
    h = ra.hook_of(ev("r", speech=[(1.5, 4.0, "hola a todos")], text=[(3.6, 6.0, "Café Lumen")]))
    assert not h["has_question"] and h["said"][0]["t_start"] == 1.5 and h["shown"] == []
    assert ra.hook_of(ev("r", text=[(0.0, 2.0, "93 grados")]))["has_number"]
    assert ra.hook_of(ev("r", speech=[(0.0, 2.0, "en tres pasos")]))["has_number"]
    feats = ra.features_of(h, ra.detect_cta(ev("r")))
    assert not feats["first_speech_lt_1s"] and not feats["onscreen_text_in_first_3s"]


# ---- metrics: unavailable, window, validation -------------------------------
def test_metric_unavailable_is_excluded_with_reason():
    manifest = {"reels": [metrics_item("a"), metrics_item("b", ig_reels_avg_watch_time="request_failed")]}
    res = ra.run_analysis({"a": ev("a"), "b": ev("b")}, manifest, "ig_reels_avg_watch_time_ratio", 90, None)
    c = res["comparison"]
    assert c["included"] == ["a"] and c["values"] == {"a": 0.4}
    assert c["excluded"] == [{"reel_id": "b", "reason": "metric unavailable: ig_reels_avg_watch_time (request_failed)"}]


def test_zero_is_a_value_not_unknown():
    v, why = ra.compute_metric("saves_per_1000_reach", metrics_item("a", saved=0), 10)
    assert v == 0.0 and why is None
    v, why = ra.compute_metric("saves_per_1000_reach", metrics_item("a", reach=0), 10)
    assert v is None and "reach is 0" in why


def test_window_exclusion():
    manifest = {"reels": [metrics_item("new", "2026-11-20T10:00:00+0000"), metrics_item("mid", "2026-10-01T10:00:00+0000"),
                          metrics_item("old", "2026-06-01T10:00:00+0000")]}
    res = ra.run_analysis({k: ev(k) for k in ("new", "mid", "old")}, manifest, "saves_per_1000_reach", 90, None)
    assert sorted(res["comparison"]["included"]) == ["mid", "new"]
    assert res["comparison"]["excluded"][0]["reel_id"] == "old" and "outside window" in res["comparison"]["excluded"][0]["reason"]
    res2 = ra.run_analysis({k: ev(k) for k in ("new", "mid", "old")}, manifest, "saves_per_1000_reach", 30, None)
    assert res2["comparison"]["included"] == ["new"]
    res3 = ra.run_analysis({k: ev(k) for k in ("new", "mid", "old")}, manifest, "saves_per_1000_reach", 30, "2026-10-05T00:00:00+0000")
    assert res3["comparison"]["included"] == ["mid"]  # explicit --as-of; the newer reel is after as-of


def test_validation_value_xor_reason():
    assert ra.validate_metrics_item(metrics_item("a")) == []
    assert ra.validate_metrics_item(metrics_item("a", ig_reels_avg_watch_time="not_returned_by_api")) == []
    both = metrics_item("a")
    both["unavailable"]["reach"] = "request_failed"
    assert any("both a value and an unavailable reason" in e for e in ra.validate_metrics_item(both))
    neither = metrics_item("a")
    del neither["metrics"]["views"]
    assert any(e.startswith("views: neither") for e in ra.validate_metrics_item(neither))
    bad = metrics_item("a", ig_reels_avg_watch_time="because")
    assert any("unknown reason" in e for e in ra.validate_metrics_item(bad))
    assert any("non-negative number" in e for e in ra.validate_metrics_item(metrics_item("a", reach=None)))
    with pytest.raises(ValueError, match="invalid metrics input"):
        ra.run_analysis({"a": ev("a")}, {"reels": [both]}, "saves_per_1000_reach", 90, None)


def test_shipped_manifest_is_valid():
    manifest = json.loads((ROOT / "tests" / "fixtures" / "reels" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["reels"]) == 6
    for r in manifest["reels"]:
        assert ra.validate_metrics_item(r) == [], r["id"]
    assert sum("ig_reels_avg_watch_time" in r["unavailable"] for r in manifest["reels"]) == 1


# ---- ranking / split ---------------------------------------------------------
def test_rank_and_split_even_odd_and_ties():
    s = ra.rank_and_split({"a": 1.0, "b": 4.0, "c": 3.0, "d": 2.0})
    assert s["ranking"] == ["b", "c", "d", "a"] and s["stronger"] == ["b", "c"] and s["weaker"] == ["d", "a"] and s["left_out"] == []
    s = ra.rank_and_split({"a": 1.0, "b": 2.0, "c": 3.0})
    assert s["stronger"] == ["c"] and s["weaker"] == ["a"] and s["left_out"] == ["b"]
    assert ra.rank_and_split({"x": 1.0})["stronger"] == [] and ra.rank_and_split({"x": 1.0})["weaker"] == []
    assert ra.rank_and_split({"b": 1.0, "a": 1.0})["ranking"] == ["a", "b"]


# ---- differences and brief ---------------------------------------------------
def four_reels(strong_hook_number=(True, False)):
    """2 stronger (early speech, question, spoken+shown CTA) vs 2 weaker; hook_number differs only within stronger."""
    docs = {}
    for rid, num in zip(("s1", "s2"), strong_hook_number):
        docs[rid] = ev(rid, 15, speech=[(0.2, 2.5, "sabes por que tu cafe sabe amargo" if not num else "quieres cafe en tres pasos"),
                                        (11.0, 13.0, "reserva tu cata en el enlace")],
                       text=[(0.0, 3.0, "¿Por qué amargo?"), (11.0, 14.0, "Reserva tu cata")], scene_starts=(0.0, 3.0, 11.0))
    for rid in ("w1", "w2"):
        docs[rid] = ev(rid, 15, speech=[(1.6, 4.0, "hola a todos")], text=[(3.6, 6.0, "Café Lumen")], scene_starts=(0.0, 6.0))
    return docs


def analyses(docs):
    return {k: ra.analyze_reel(v) for k, v in docs.items()}


def test_differences_hold_only_when_halves_separate():
    reels = analyses(four_reels())
    diffs = {d["feature"]: d for d in ra.compare_features(reels, ["s1", "s2"], ["w1", "w2"])}
    assert diffs["first_speech_lt_1s"]["holds"] and diffs["first_speech_lt_1s"]["stronger"] == "2/2" and diffs["first_speech_lt_1s"]["weaker"] == "0/2"
    assert diffs["cta_spoken"]["holds"] and diffs["cta_on_screen"]["holds"]
    assert not diffs["hook_number"]["holds"] and diffs["hook_number"]["why_not"] == "does not separate the halves"
    small = {d["feature"]: d for d in ra.compare_features(reels, ["s1"], ["w1"])}
    assert not small["first_speech_lt_1s"]["holds"] and "n too small" in small["first_speech_lt_1s"]["why_not"]


def test_unsupported_difference_is_not_used_in_brief():
    reels = analyses(four_reels())
    diffs = ra.compare_features(reels, ["s1", "s2"], ["w1", "w2"])
    brief = ra.build_brief(diffs, reels, ["s1", "s2"])
    assert "hook_number" in brief["unused_differences"]
    assert "number" not in brief["idea"] and "number" not in json.dumps(brief["recording_brief"])
    # every supported line cites the difference and evidence ids it comes from
    for shot in brief["recording_brief"]["shot_list"]:
        assert "from difference" in shot["from"] and ":" in shot["from"]
    assert brief["cta"]["from"].count("evidence") >= 1
    # drop the CTA differences: the brief must not mention a CTA any more
    no_cta = [d for d in diffs if not d["feature"].startswith("cta_")]
    b2 = ra.build_brief(no_cta, reels, ["s1", "s2"])
    assert b2["cta"] is None and "CTA" not in b2["idea"] and "unused_differences" in b2


def test_no_supported_difference_means_no_brief():
    docs = four_reels()
    docs["w1"], docs["w2"] = docs["s1"] | {"reel_id": "w1"}, docs["s2"] | {"reel_id": "w2"}
    reels = analyses(docs)
    diffs = ra.compare_features(reels, ["s1", "s2"], ["w1", "w2"])
    assert not any(d["holds"] for d in diffs)
    assert ra.build_brief(diffs, reels, ["s1", "s2"]) is None


def test_full_run_and_markdown_mentions_method_and_caveat():
    docs = four_reels()
    ms = [metrics_item("s1", saved=90), metrics_item("s2", saved=70), metrics_item("w1", saved=10), metrics_item("w2", saved=5)]
    res = ra.run_analysis(docs, {"reels": ms}, "saves_per_1000_reach", 90, None)
    assert res["method"] == "rule-based, no language model"
    assert res["comparison"]["stronger"] == ["s1", "s2"] and res["comparison"]["weaker"] == ["w1", "w2"]
    md = ra.render_md(res)
    assert "rule-based, no language model" in md and "prove nothing about a real audience" in md and "n = 2 stronger vs 2 weaker" in md


# ---- media pipeline (needs ffmpeg + Windows speech) ----------------------------
def _tools_present():
    return sys.platform == "win32" and all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "powershell.exe"))


@pytest.mark.skipif(not _tools_present(), reason="needs ffmpeg/ffprobe on PATH and Windows speech (powershell.exe)")
def test_media_pipeline_end_to_end(tmp_path):
    py = sys.executable
    out = tmp_path / "reels"
    scripts = ROOT / "scripts"
    for cmd in ([py, str(scripts / "reel_fixtures.py"), "--out", str(out)],
                [py, str(scripts / "reel_evidence.py"), "--out", str(out)],
                [py, str(scripts / "reel_analysis.py"), "--reels-dir", str(out), "--metric", "saves_per_1000_reach", "--quiet"]):
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert p.returncode == 0, p.stderr[-800:]
    for rid in ("lumen_r1", "lumen_r2", "lumen_r3", "lumen_r4", "lumen_r5", "lumen_r6"):
        e = json.loads((out / rid / "evidence.json").read_text(encoding="utf-8"))
        assert 12 <= e["media"]["duration_s"] <= 20
        kinds = {i["kind"] for i in e["items"]}
        assert {"visual_scene", "on_screen_text", "speech"} <= kinds
        assert sum(i["kind"] == "visual_scene" for i in e["items"]) >= 3
        assert "transcript" in e["evaluation"] and 0 <= e["evaluation"]["transcript"]["wer"] <= 1
        for i in e["items"]:
            assert {"id", "kind", "t_start", "t_end", "text", "confidence", "source"} <= set(i)
    a = json.loads((out / "out" / "analysis.json").read_text(encoding="utf-8"))
    assert a["method"] == "rule-based, no language model" and a["comparison"]["n"] == 5
    # the designed difference is recoverable from the video files alone
    r = a["reels"]
    assert r["lumen_r1"]["features"]["first_speech_lt_1s"] and not r["lumen_r3"]["features"]["first_speech_lt_1s"]
    assert r["lumen_r1"]["cta"]["detected"] and not r["lumen_r4"]["cta"]["detected"]
    # default metric: 1 outside window, 1 metric unavailable, 4 included, 2 vs 2
    p = subprocess.run([py, str(scripts / "reel_analysis.py"), "--reels-dir", str(out), "--quiet"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stderr[-800:]
    c = json.loads((out / "out" / "analysis.json").read_text(encoding="utf-8"))["comparison"]
    reasons = {e["reel_id"]: e["reason"] for e in c["excluded"]}
    assert "outside window" in reasons["lumen_r6"] and "request_failed" in reasons["lumen_r4"]
    assert c["n"] == 4 and len(c["stronger"]) == 2 and len(c["weaker"]) == 2
