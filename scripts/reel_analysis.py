"""Reel analysis: rule-based, deterministic, no language model.

Synthetic fixtures, local tools only, rule-based. Reads the per-reel
evidence.json files (video-derived) plus the synthetic metrics of the manifest,
and produces observations (each citing evidence ids + timestamps), a metric
comparison over an explicit window, the feature differences that hold between
the stronger and weaker halves, and ONE recording brief built only from the
differences that hold. A tiny synthetic sample proves nothing about a real
audience; this is correlation in a tiny sample.

Outputs: <out>/analysis[_tag].json and analysis[_tag].md (default .local/reels/out).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tests" / "fixtures" / "reels" / "manifest.json"
OUT = ROOT / ".local" / "reels"
METHOD = "rule-based, no language model"
HOOK_WINDOW = 3.0
REQUIRED_METRICS = ("reach", "views", "saved", "shares", "total_interactions",
                    "ig_reels_avg_watch_time", "like_count", "comments_count")
REASONS = ("not_returned_by_api", "permission_not_granted", "not_supported_for_media_type", "request_failed")
METRICS = {
    "ig_reels_avg_watch_time_ratio": "average watch time (ig_reels_avg_watch_time, ms) / 1000 / video duration (s, measured from the file); only where the metric is available",
    "saves_per_1000_reach": "saved / reach * 1000; only where both are available and reach > 0",
}
CAVEAT = ("A handful of synthetic reels prove nothing about a real audience. This is correlation in a tiny sample, "
          "not a cause; treat every difference below as a hypothesis to test, not a finding.")

CTA_LEXICON = {  # accent-free, lower case; ES + EN, explicit and small on purpose
    "reserva", "reservar", "reserve", "reservalo", "pide", "pedir", "pidelo", "escribe", "escribenos", "comenta",
    "comentanos", "guarda", "guardalo", "comparte", "compartelo", "enlace", "link", "perfil", "visita", "visitanos",
    "compra", "compralo", "sigue", "siguenos", "follow", "book", "order", "comment", "save", "share", "dm",
}
QUESTION_STARTS = ("qué", "por qué", "cómo", "cuándo", "cuánto", "cuánta", "cuántos", "cuántas", "cuál", "cuáles",
                   "quién", "quiénes", "dónde", "sabes", "sabías", "quieres")
NUMBER_WORDS = {"uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "veinte", "treinta",
                "cuarenta", "cincuenta", "noventa", "cien", "mil", "one", "two", "three", "four", "five", "six",
                "seven", "eight", "nine", "ten"}
FEATURES = {  # name -> human description
    "first_speech_lt_1s": "first speech starts before 1.0 s",
    "onscreen_text_in_first_3s": "on-screen text appears within the first 3.0 s",
    "first_scene_change_lt_4s": "first scene change before 4.0 s",
    "hook_question": "hook (first 3.0 s) contains a question (spoken or on screen)",
    "hook_number": "hook (first 3.0 s) contains a number (spoken or on screen)",
    "cta_detected": "a CTA is detected (spoken or on screen)",
    "cta_spoken": "a CTA is spoken",
    "cta_on_screen": "a CTA is shown on screen",
}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", strip_accents(s))


# ---------------------------------------------------------------- metrics input
def validate_metrics_item(item: dict) -> list[str]:
    """Value XOR reason per metric. Returns a list of error strings (empty = valid)."""
    errs, m, u = [], item.get("metrics") or {}, item.get("unavailable") or {}
    if item.get("media_product_type") != "REELS":
        errs.append(f"{item.get('id', '?')}: media_product_type must be REELS")
    for name in REQUIRED_METRICS:
        has_v, has_r = name in m, name in u
        if has_v and has_r:
            errs.append(f"{name}: has both a value and an unavailable reason")
        elif not has_v and not has_r:
            errs.append(f"{name}: neither a value nor an unavailable reason")
        elif has_v and (isinstance(m[name], bool) or not isinstance(m[name], (int, float)) or m[name] < 0):
            errs.append(f"{name}: value must be a non-negative number, got {m[name]!r}")
        elif has_r and u[name] not in REASONS:
            errs.append(f"{name}: unknown reason {u[name]!r}")
    for name in list(m) + list(u):
        if name not in REQUIRED_METRICS:
            errs.append(f"{name}: unknown metric")
    try:
        parse_time(item.get("posted_at", ""))
    except ValueError:
        errs.append(f"posted_at not parseable: {item.get('posted_at')!r}")
    return errs


def parse_time(s: str) -> datetime:
    return datetime.strptime(s.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")


def compute_metric(metric: str, item: dict, duration_s: float) -> tuple[float | None, str | None]:
    """(value, None) or (None, reason it cannot be computed)."""
    m, u = item["metrics"], item.get("unavailable", {})
    if metric == "ig_reels_avg_watch_time_ratio":
        if "ig_reels_avg_watch_time" not in m:
            return None, f"metric unavailable: ig_reels_avg_watch_time ({u.get('ig_reels_avg_watch_time', 'unknown')})"
        if not duration_s:
            return None, "video duration unknown"
        return round(m["ig_reels_avg_watch_time"] / 1000.0 / duration_s, 4), None
    if metric == "saves_per_1000_reach":
        for need in ("saved", "reach"):
            if need not in m:
                return None, f"metric unavailable: {need} ({u.get(need, 'unknown')})"
        if m["reach"] == 0:
            return None, "reach is 0: ratio undefined"
        return round(m["saved"] / m["reach"] * 1000.0, 3), None
    raise ValueError(f"unknown metric {metric}; choose one of {sorted(METRICS)}")


def in_window(posted_at: str, as_of: datetime, days: int) -> bool:
    t = parse_time(posted_at)
    return as_of - timedelta(days=days) <= t <= as_of


def rank_and_split(values: dict[str, float]) -> dict:
    """Rank high->low (ties by id). Top n//2 = stronger, bottom n//2 = weaker; the middle one is left out when n is odd."""
    order = sorted(values, key=lambda k: (-values[k], k))
    h = len(order) // 2
    return {"ranking": order, "stronger": order[:h], "weaker": order[len(order) - h:] if h else [],
            "left_out": order[h:len(order) - h] if h else list(order)}


# ---------------------------------------------------------------- observations
def items_of(ev: dict, kind: str) -> list[dict]:
    return [i for i in ev["items"] if i["kind"] == kind]


def has_question(text: str) -> bool:
    t = text.lower().strip()
    return "?" in t or "¿" in t or any(re.match(rf"^{re.escape(q)}\b", t) for q in QUESTION_STARTS)


def has_number(text: str) -> bool:
    return bool(re.search(r"\d", text)) or any(w in NUMBER_WORDS for w in tokens(text))


def hook_of(ev: dict, window: float = HOOK_WINDOW) -> dict:
    speech, text, scenes = items_of(ev, "speech"), items_of(ev, "on_screen_text"), items_of(ev, "visual_scene")
    said = [i for i in speech if i["t_start"] < window]
    shown = [i for i in text if i["t_start"] < window]
    changes = [s["t_start"] for s in scenes if s["t_start"] > 0]
    joined = [i["text"] for i in said + shown]
    return {
        "window_s": window,
        "said": [{"id": i["id"], "t_start": i["t_start"], "t_end": i["t_end"], "text": i["text"], "confidence": i["confidence"]} for i in said],
        "shown": [{"id": i["id"], "t_start": i["t_start"], "t_end": i["t_end"], "text": i["text"]} for i in shown],
        "first_speech_t": min((i["t_start"] for i in speech), default=None),
        "first_on_screen_text_t": min((i["t_start"] for i in text), default=None),
        "first_scene_change_t": min(changes, default=None),
        "has_question": any(has_question(t) for t in joined),
        "has_number": any(has_number(t) for t in joined),
        "evidence": [i["id"] for i in said + shown] + [s["id"] for s in scenes if s["t_start"] == min(changes, default=-1)],
        "note": "question/number rules are heuristics over machine transcript + OCR text",
    }


def detect_cta(ev: dict) -> dict:
    dur = ev["media"]["duration_s"]
    hits = []
    for i in items_of(ev, "speech") + items_of(ev, "on_screen_text"):
        found = sorted({w for w in tokens(i["text"]) if w in CTA_LEXICON})
        if found:
            hits.append({"id": i["id"], "modality": "spoken" if i["kind"] == "speech" else "on_screen",
                         "t_start": i["t_start"], "t_end": i["t_end"], "seconds_from_end": round(dur - i["t_start"], 2),
                         "words": found, "text": i["text"]})
    hits.sort(key=lambda h: (h["t_start"], h["modality"]))
    return {"detected": bool(hits), "spoken": [h for h in hits if h["modality"] == "spoken"],
            "on_screen": [h for h in hits if h["modality"] == "on_screen"],
            "summary": "no CTA detected" if not hits else f"CTA words {sorted({w for h in hits for w in h['words']})}"}


def structure_of(ev: dict, cta: dict) -> dict:
    scenes = items_of(ev, "visual_scene")
    cta_t = min((h["t_start"] for h in cta["spoken"] + cta["on_screen"]), default=None)
    cta_idx = next((n for n, s in enumerate(scenes) if cta_t is not None and s["t_start"] <= cta_t < s["t_end"] + 1e-6), None)
    segs = []
    for n, s in enumerate(scenes):
        if cta_idx is not None and n == cta_idx and n != 0:
            label = "CTA"
        elif n == 0:
            label = "hook"
        elif cta_idx is not None and n > cta_idx:
            label = "outro"
        elif cta_idx is None and n == len(scenes) - 1 and len(scenes) > 2:
            label = "outro"
        else:
            label = "body"
        inside = [i["id"] for i in ev["items"] if i["kind"] != "visual_scene" and s["t_start"] - 0.05 <= i["t_start"] < s["t_end"]]
        segs.append({"segment": label, "t_start": s["t_start"], "t_end": s["t_end"], "evidence": [s["id"], *inside]})
    n = len(scenes)
    return {"segments": segs, "scene_count": n,
            "avg_scene_length_s": round(ev["media"]["duration_s"] / n, 2) if n else None,
            "rule": "first scene = hook; scene containing the first CTA = CTA; later scenes = outro; others = body"}


def spoken_script(ev: dict) -> dict:
    sp = items_of(ev, "speech")
    return {"machine_transcript": True, "warning": "recognizer output, verbatim, may contain errors",
            "phrases": [{"id": i["id"], "t_start": i["t_start"], "t_end": i["t_end"], "text": i["text"], "confidence": i["confidence"]} for i in sp],
            "mean_confidence": round(sum(i["confidence"] for i in sp) / len(sp), 3) if sp else None}


def features_of(hook: dict, cta: dict) -> dict:
    f = hook["first_speech_t"], hook["first_on_screen_text_t"], hook["first_scene_change_t"]
    return {
        "first_speech_lt_1s": f[0] is not None and f[0] < 1.0,
        "onscreen_text_in_first_3s": f[1] is not None and f[1] < HOOK_WINDOW,
        "first_scene_change_lt_4s": f[2] is not None and f[2] < 4.0,
        "hook_question": hook["has_question"], "hook_number": hook["has_number"],
        "cta_detected": cta["detected"], "cta_spoken": bool(cta["spoken"]), "cta_on_screen": bool(cta["on_screen"]),
    }


def analyze_reel(ev: dict) -> dict:
    hook, cta = hook_of(ev), detect_cta(ev)
    return {"reel_id": ev["reel_id"], "duration_s": ev["media"]["duration_s"], "hook": hook,
            "structure": structure_of(ev, cta), "spoken_script": spoken_script(ev), "cta": cta,
            "features": features_of(hook, cta), "limits": ev["limits"]}


# ---------------------------------------------------------------- comparison
def compare_features(reels: dict[str, dict], stronger: list[str], weaker: list[str]) -> list[dict]:
    """A difference 'holds' only if it separates the halves perfectly (all of one half, none of the other) with n >= 2 per half."""
    out = []
    for name, desc in FEATURES.items():
        s = [reels[r]["features"][name] for r in stronger]
        w = [reels[r]["features"][name] for r in weaker]
        ks, kw = sum(s), sum(w)
        row = {"feature": name, "description": desc, "stronger": f"{ks}/{len(s)}", "weaker": f"{kw}/{len(w)}",
               "n_stronger": len(s), "n_weaker": len(w), "direction": None, "holds": False, "why_not": None}
        if len(s) < 2 or len(w) < 2:
            row["why_not"] = f"n too small (need >= 2 per half, have {len(s)} vs {len(w)})"
        elif ks == len(s) and kw == 0:
            row["holds"], row["direction"] = True, "stronger_has"
        elif ks == 0 and kw == len(w):
            row["holds"], row["direction"] = True, "weaker_has"
        else:
            row["why_not"] = "does not separate the halves"
        row["evidence"] = {r: _feature_evidence(reels[r], name) for r in stronger + weaker}
        out.append(row)
    return out


def _feature_evidence(r: dict, name: str) -> list[str]:
    h, c = r["hook"], r["cta"]
    if name == "first_speech_lt_1s":
        return [i["id"] for i in h["said"][:1]] or [i["id"] for i in r["spoken_script"]["phrases"][:1]]
    if name == "onscreen_text_in_first_3s":
        return [i["id"] for i in h["shown"]] or [s["evidence"][0] for s in r["structure"]["segments"][:1]]
    if name == "first_scene_change_lt_4s":
        return [s["evidence"][0] for s in r["structure"]["segments"][:2]]
    if name in ("hook_question", "hook_number"):
        return h["evidence"]
    return [x["id"] for x in {"cta_spoken": c["spoken"], "cta_on_screen": c["on_screen"]}.get(name, c["spoken"] + c["on_screen"])]


def build_brief(diffs: list[dict], reels: dict[str, dict], stronger: list[str]) -> dict | None:
    """ONE idea + recording brief + ONE CTA, built ONLY from differences that hold (stronger_has).
    Features that do not hold are never used."""
    use = {d["feature"]: d for d in diffs if d["holds"] and d["direction"] == "stronger_has"}
    avoid = [d for d in diffs if d["holds"] and d["direction"] == "weaker_has"]
    if not use:
        return None

    def ev_ids(name: str) -> list[str]:
        return sorted({e for r in stronger for e in use[name]["evidence"][r]})

    def ref(name: str) -> str:
        return f"from difference '{name}' ({use[name]['stronger']} stronger vs {use[name]['weaker']} weaker); evidence {ev_ids(name)}"

    shots, parts = [], []
    if "first_scene_change_lt_4s" in use:
        t = max(reels[r]["hook"]["first_scene_change_t"] for r in stronger)
        shots.append({"shot": "hook shot, then first cut", "target_t": f"0.0-{t:.1f} s", "from": ref("first_scene_change_lt_4s")})
        parts.append(f"first cut by {t:.1f} s")
    if "first_speech_lt_1s" in use:
        t = max(reels[r]["hook"]["first_speech_t"] for r in stronger)
        shots.append({"shot": "start speaking immediately (no greeting)", "target_t": f"first word before 1.0 s (stronger reels: {t:.2f} s at the latest)", "from": ref("first_speech_lt_1s")})
        parts.append("speech from the first second")
    hook_line = None
    if "hook_question" in use:
        hook_line = {"line": "open with a question to the viewer (in the first 3 s)",
                     "reference_examples_machine_output": [p["text"] for r in stronger for p in reels[r]["hook"]["said"][:1]],
                     "from": ref("hook_question")}
        parts.append("a question hook")
    on_screen = None
    if "onscreen_text_in_first_3s" in use:
        t = max(reels[r]["hook"]["first_on_screen_text_t"] for r in stronger)
        on_screen = {"text": "large on-screen text visible within the first 3 s", "target_t": f"from {t:.1f} s at the latest",
                     "reference_examples_ocr": [p["text"] for r in stronger for p in reels[r]["hook"]["shown"][:1]],
                     "from": ref("onscreen_text_in_first_3s")}
        parts.append("on-screen text from the start")
    cta = None
    mods = [m for m in ("cta_spoken", "cta_on_screen") if m in use]
    if mods or "cta_detected" in use:
        names = mods or ["cta_detected"]
        top = reels[stronger[0]]["cta"]  # best-ranked stronger reel supplies the single reference CTA
        hits = [h for r in stronger for h in reels[r]["cta"]["spoken"] + reels[r]["cta"]["on_screen"]]
        pick = (top["on_screen"] or top["spoken"])[:1]
        cta_from = "; ".join(ref(n) for n in names)
        how = " and ".join({"cta_spoken": "spoken", "cta_on_screen": "on screen"}[m] for m in mods) or "spoken or on screen (modality not separated)"
        cta = {"one_cta": f"one explicit CTA, {how}, in the last scene",
               "reference_example": [{"id": h["id"], "text": h["text"], "modality": h["modality"]} for h in pick],
               "words_in_stronger": sorted({w for h in hits for w in h["words"]}),
               "from": cta_from}
        shots.append({"shot": "closing CTA shot", "target_t": "last 3-4 s", "from": cta_from})
        parts.append("one explicit CTA")
    if not (shots or hook_line or on_screen or cta):
        return None
    dur = [reels[r]["duration_s"] for r in stronger]
    return {
        "idea": "Short Cafe Lumen reel (topic chosen by the owner; the analysis says nothing about topics) with " + ", ".join(parts),
        "recording_brief": {
            "length": f"{min(dur):.0f}-{max(dur):.0f} s (range of the stronger reels; reference only, length was not tested as a difference)",
            "shot_list": shots, "hook_line": hook_line, "on_screen_text": on_screen,
            "spoken_script_outline": [s for s in ("hook", "body (free: not derived from any difference)",
                                                  "CTA" if cta else None) if s],
        },
        "cta": cta,
        "avoid": [{"feature": d["feature"], "note": f"present in {d['weaker']} weaker and {d['stronger']} stronger: " + d["description"]} for d in avoid],
        "unused_differences": [d["feature"] for d in diffs if not (d["holds"] and d["direction"] == "stronger_has")],
        "note": "machine-extracted references; review before recording",
    }


# ---------------------------------------------------------------- orchestration
def run_analysis(evidence: dict[str, dict], manifest: dict, metric: str, window_days: int, as_of: str | None) -> dict:
    items = {r["id"]: r for r in manifest["reels"]}
    errs = [f"{r['id']}: {e}" for r in manifest["reels"] for e in validate_metrics_item({**r})]
    if errs:
        raise ValueError("invalid metrics input:\n  " + "\n  ".join(errs))
    as_of_t = parse_time(as_of) if as_of else max(parse_time(r["posted_at"]) for r in items.values())
    reels = {rid: analyze_reel(ev) for rid, ev in sorted(evidence.items())}
    included, excluded, values = [], [], {}
    for rid in reels:
        it = items.get(rid)
        if not it:
            excluded.append({"reel_id": rid, "reason": "no metrics item in manifest"})
        elif not in_window(it["posted_at"], as_of_t, window_days):
            excluded.append({"reel_id": rid, "reason": f"outside window (posted {it['posted_at']})"})
        else:
            v, why = compute_metric(metric, it, evidence[rid]["media"]["duration_s"])
            if v is None:
                excluded.append({"reel_id": rid, "reason": why})
            else:
                included.append(rid)
                values[rid] = v
    split = rank_and_split(values)
    diffs = compare_features(reels, split["stronger"], split["weaker"]) if split["stronger"] else []
    brief = build_brief(diffs, reels, split["stronger"]) if diffs else None
    return {"schema": "reel-analysis/1", "method": METHOD, "synthetic": True, "caveat": CAVEAT,
            "comparison": {"metric": metric, "metric_definition": METRICS[metric], "window_days": window_days,
                           "as_of": as_of_t.isoformat(), "window_start": (as_of_t - timedelta(days=window_days)).isoformat(),
                           "included": included, "excluded": excluded, "values": values, **split,
                           "n": len(values), "differences": diffs},
            "brief": brief, "reels": reels}


def render_md(a: dict) -> str:
    c, L = a["comparison"], []
    L += [f"# Reel analysis ({a['method']})", "", f"SYNTHETIC fixtures. {a['caveat']}", "",
          f"- metric: `{c['metric']}` = {c['metric_definition']}",
          f"- window: {c['window_days']} days back from {c['as_of']} (start {c['window_start']})",
          f"- included ({len(c['included'])}): {', '.join(c['included']) or 'none'}"]
    L += [f"- excluded: {e['reel_id']} - {e['reason']}" for e in c["excluded"]] or ["- excluded: none"]
    L += ["", "| rank | reel | value | half | duration s | CTA | hook speech t | hook text t |", "|---|---|---|---|---|---|---|---|"]
    for n, rid in enumerate(c["ranking"], 1):
        r = a["reels"][rid]
        half = "stronger" if rid in c["stronger"] else "weaker" if rid in c["weaker"] else "left out (odd n)"
        L.append(f"| {n} | {rid} | {c['values'][rid]} | {half} | {r['duration_s']} | {r['cta']['summary']} | {r['hook']['first_speech_t']} | {r['hook']['first_on_screen_text_t']} |")
    L += ["", f"## Differences (n = {len(c['stronger'])} stronger vs {len(c['weaker'])} weaker)", ""]
    if not c["differences"]:
        L.append("No split possible (need at least 2 included reels).")
    for d in c["differences"]:
        L.append(f"- {d['description']}: {d['stronger']} stronger vs {d['weaker']} weaker -> "
                 + (f"HOLDS ({d['direction']})" if d["holds"] else f"not supported ({d['why_not']})"))
    b = a["brief"]
    L += ["", "## Next video (built only from differences that hold)", ""]
    if not b:
        L.append("No difference holds with this sample, so no brief is produced. Nothing is invented to fill the gap.")
    else:
        rb = b["recording_brief"]
        L += [f"- idea: {b['idea']}", f"- length: {rb['length']}"]
        L += [f"- shot: {s['shot']} @ {s['target_t']} [{s['from']}]" for s in rb["shot_list"]]
        if rb["hook_line"]:
            L.append(f"- hook line: {rb['hook_line']['line']}; examples (machine): {rb['hook_line']['reference_examples_machine_output']} [{rb['hook_line']['from']}]")
        if rb["on_screen_text"]:
            L.append(f"- on-screen text: {rb['on_screen_text']['text']} {rb['on_screen_text']['target_t']}; examples (OCR): {rb['on_screen_text']['reference_examples_ocr']} [{rb['on_screen_text']['from']}]")
        L.append(f"- spoken script outline: {' -> '.join(rb['spoken_script_outline'])}")
        if b["cta"]:
            L.append(f"- CTA: {b['cta']['one_cta']}; reference (machine text): {b['cta']['reference_example']} [{b['cta']['from']}]")
        L += [f"- avoid: {x['note']}" for x in b["avoid"]]
        L.append(f"- not used (not supported): {', '.join(b['unused_differences']) or 'none'}")
    L += ["", "## Per reel observations (machine output, verbatim)", ""]
    for rid, r in a["reels"].items():
        h = r["hook"]
        L += [f"### {rid} ({r['duration_s']} s)",
              f"- hook <{h['window_s']}s: said {[(x['id'], x['t_start'], x['text']) for x in h['said']]}; shown {[(x['id'], x['t_start'], x['text']) for x in h['shown']]}",
              f"- first speech {h['first_speech_t']} s, first on-screen text {h['first_on_screen_text_t']} s, first scene change {h['first_scene_change_t']} s, question={h['has_question']}, number={h['has_number']}",
              f"- structure: {[(s['segment'], s['t_start'], s['t_end']) for s in r['structure']['segments']]}; {r['structure']['scene_count']} scenes, avg {r['structure']['avg_scene_length_s']} s",
              f"- spoken script (MACHINE TRANSCRIPT, mean confidence {r['spoken_script']['mean_confidence']}): "
              + " | ".join(f"[{p['t_start']}-{p['t_end']} c={p['confidence']}] {p['text']}" for p in r["spoken_script"]["phrases"]),
              f"- CTA: {r['cta']['summary']}; " + "; ".join(f"{x['modality']} {x['id']} @ {x['t_start']} s ({x['seconds_from_end']} s from end): {x['text']}" for x in r["cta"]["spoken"] + r["cta"]["on_screen"]), ""]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reels-dir", default=str(OUT))
    ap.add_argument("--manifest", default=str(MANIFEST), help="synthetic metrics only")
    ap.add_argument("--metric", default="ig_reels_avg_watch_time_ratio", choices=sorted(METRICS))
    ap.add_argument("--window-days", type=int, default=90)
    ap.add_argument("--as-of", default=None, help="ISO time; default = newest posted_at in the set")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--tag", default="")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    root = Path(a.reels_dir)
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    evidence = {}
    for r in manifest["reels"]:
        p = root / r["id"] / "evidence.json"
        if p.exists():
            evidence[r["id"]] = json.loads(p.read_text(encoding="utf-8"))
    if not evidence:
        sys.stderr.write("no evidence.json found; run reel_evidence.py first\n")
        return 1
    try:
        res = run_analysis(evidence, manifest, a.metric, a.window_days, a.as_of)
    except ValueError as e:
        sys.stderr.write(f"{e}\n")
        return 1
    out = Path(a.out_dir) if a.out_dir else root / "out"
    out.mkdir(parents=True, exist_ok=True)
    suffix = f"_{a.tag}" if a.tag else ""
    (out / f"analysis{suffix}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_md(res)
    (out / f"analysis{suffix}.md").write_text(md, encoding="utf-8")
    if not a.quiet:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(md.split("## Per reel")[0])
    print(f"wrote {out / f'analysis{suffix}.json'} and .md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
