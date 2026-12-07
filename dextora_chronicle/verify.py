"""Final gate: the finished MP4 is inspected as a file, not trusted because the steps before it said "ok".

  streams   H.264 1920x1080 @ 30 fps + AAC audio, nothing missing
  length    within 0.5 s of the narration timeline
  loudness  -17..-13 LUFS integrated, true peak <= -0.8 dBFS
  picture   no black stretch > 0.4 s; no frozen stretch > 6 s
  sound     no silence > 2.5 s before the end card (a dropped line)
  fidelity  one frame per scene from the MP4 matches the frame QA approved (same picture rendered)

Returns {"ok": bool, "checks": {...}, "problems": [...], "fix": "remix" | "rerender" | None}."""
from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path

import numpy as np

log = logging.getLogger("chronicle")


def _ff(args: list[str]) -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="ignore").stderr


def _probe(video: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
                          "-of", "json", str(video)], capture_output=True, text=True).stdout
    return json.loads(out or "{}")


def _frame(video: Path, t: float) -> np.ndarray | None:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                          "-vf", "scale=320:180", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(180, 320, 3).astype(np.float32) if len(raw) == 320 * 180 * 3 else None


def check(video: Path, timeline: dict, qa_raw: Path | None) -> dict:
    checks, problems, fix = {}, [], None
    if not video.exists():
        return {"ok": False, "checks": {}, "problems": ["video file missing"], "fix": "rerender"}
    p = _probe(video)
    vs = [s for s in p.get("streams", []) if s.get("codec_type") == "video"]
    au = [s for s in p.get("streams", []) if s.get("codec_type") == "audio"]
    dur = float(p.get("format", {}).get("duration", 0))
    checks["streams"] = {"video": vs[0] if vs else None, "audio": bool(au)}
    if not vs or vs[0].get("width") != 1920 or vs[0].get("height") != 1080 or vs[0].get("r_frame_rate") != "30/1":
        problems.append(f"video stream wrong: {vs[0] if vs else 'missing'}"); fix = "rerender"
    if not au:
        problems.append("no audio stream"); fix = fix or "remix"
    want = timeline["duration"]
    checks["duration"] = {"video": round(dur, 2), "timeline": round(want, 2)}
    if abs(dur - want) > 0.5:
        problems.append(f"length {dur:.1f}s ≠ timeline {want:.1f}s"); fix = "rerender"

    err = _ff(["-i", str(video), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    lufs, peak = (float(i[-1]) if i else None), (float(pk[-1]) if pk else None)
    checks["loudness"] = {"lufs": lufs, "true_peak": peak}
    if lufs is None or not -17 <= lufs <= -13 or peak is None or peak > -0.8:
        problems.append(f"loudness {lufs} LUFS / peak {peak} dBFS out of range"); fix = fix or "remix"

    err = _ff(["-i", str(video), "-an", "-vf", "blackdetect=d=0.4:pix_th=0.06,freezedetect=n=0.002:d=6", "-f", "null", "-"])
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)
    freezes = re.findall(r"freeze_start: ([\d.]+)", err)
    frozen_scenes = []
    for f in freezes:                                         # a freeze is a property of a scene, not of a render
        sid = next((ln["id"] for ln in timeline["lines"] if ln["slot"]["start"] <= float(f) < ln["slot"]["end"]), None)
        if sid and sid not in frozen_scenes:
            frozen_scenes.append(sid)
    checks["picture"] = {"black": blacks, "frozen": freezes, "frozen_scenes": frozen_scenes}
    if blacks:
        problems.append(f"black frames at {blacks[:3]}"); fix = "rerender"
    if freezes:
        problems.append(f"frozen picture in scenes {frozen_scenes} (from {freezes[:3]}s)"); fix = fix or "motion"

    err = _ff(["-i", str(video), "-vn", "-af", "silencedetect=n=-45dB:d=2.5", "-f", "null", "-"])
    end_card = timeline["lines"][-1]["slot"]["start"] if timeline.get("lines") else dur
    silences = [float(s) for s in re.findall(r"silence_start: ([\d.]+)", err) if float(s) < end_card - 1]
    checks["silence"] = silences
    if silences:
        problems.append(f"silence > 2.5 s at {silences[:3]}"); fix = fix or "remix"

    if qa_raw and qa_raw.exists():
        shots = {round(float(f.stem[1:-1]), 2): f for f in qa_raw.glob("t*.jpg")}
        diffs, bad = [], []
        for ln in timeline["lines"]:
            mid = round((ln["slot"]["start"] + ln["slot"]["end"]) / 2, 2)
            if mid not in shots:
                continue
            from PIL import Image
            a = np.asarray(Image.open(shots[mid]).convert("RGB").resize((320, 180)), np.float32)
            b = _frame(video, mid)
            if b is None:
                continue
            d = float(np.abs(a - b).mean())
            diffs.append(d)
            if d > 28:                                            # a different picture, not encoding noise
                bad.append((ln["id"], round(d, 1)))
        checks["fidelity"] = {"compared": len(diffs), "mean_diff": round(float(np.mean(diffs)), 2) if diffs else None,
                              "mismatched": bad}
        if bad:
            problems.append(f"{len(bad)} scenes differ from what QA approved: {bad[:5]}"); fix = fix or "rerender"
    ok = not problems
    log.info("[verify] %s — %s", "PASS" if ok else "FAIL", "; ".join(problems) or
             f"{dur:.1f}s, {lufs} LUFS, peak {peak}, fidelity {checks.get('fidelity', {}).get('mean_diff')}")
    return {"ok": ok, "checks": checks, "problems": problems, "fix": fix}
