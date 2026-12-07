"""The soundtrack: a licensed music bed from showtime's produced catalogue (credited automatically), ducked under the
voice, a few restrained effects on the moments that matter, mastered to -14 LUFS."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from dextora_studio import st

log = logging.getLogger(__name__)


def pick(duration: float) -> str | None:
    for args in (("--shelf", "ambient,piano,documentary,inspiring", "--energy", "0.15-0.5"), ()):
        rc, r = st.run_json("audio", "music", "pick", "--for", "explainer", "--dur", f"{duration:.0f}",
                            "--vocals", "none", *args, timeout=300)
        tid = r.get("id") if isinstance(r, dict) else (r[0].get("id") if r else None)
        if tid:
            return tid
    return None


def write_mix(project: Path, timeline: dict, include_voice: bool) -> Path:
    """include_voice: True for HTML pages; Manim adds the voice itself from the cues."""
    lines = {l["id"]: l for l in timeline["lines"]}
    tracks = []
    if include_voice:
        tracks.append({"id": "vo", "kind": "voice", "file": "voice/vo.wav", "start": 0})
    tid = pick(timeline["duration"])
    if tid:
        tracks.append({"id": "bed", "kind": "music", "catalog": tid, "fit": True, "gain_db": -2,
                       "duck": {"under": "voice", "depth_db": 14}, "fade_out": 2.0})
        log.info("  [audio] music bed: %s", tid)
    else:
        tracks.append({"id": "bed", "kind": "music", "compose": {"style": "underscore", "seed": 7},
                       "duck": {"under": "voice", "depth_db": 14}, "fade_out": 2.0})
        log.info("  [audio] music bed: composed underscore (catalogue unavailable)")
    tracks.append({"kind": "sfx", "synth": {"type": "whoosh", "intensity": 0.35, "seed": 3}, "at": 0.35,
                   "align": "hit", "gain_db": -9})
    if "answer" in lines:
        tracks.append({"kind": "sfx", "synth": {"type": "thock", "seed": 5}, "at": lines["answer"]["slot"]["start"] + 0.2,
                       "align": "hit", "gain_db": -8})
    if "recap" in lines:
        tracks.append({"kind": "sfx", "synth": {"type": "logo-sting", "key": "D", "seed": 9},
                       "at": max(0.5, timeline["duration"] - 2.6), "align": "hit", "gain_db": -10})
    mix = {"sample_rate": 48000, "tracks": tracks, "master": {"lufs": -14, "true_peak": -1}}
    p = project / "audio" / "mix.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(mix, indent=1))
    return p
