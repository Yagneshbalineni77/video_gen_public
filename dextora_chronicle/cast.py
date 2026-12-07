"""Voice casting: the same short passage voiced by several voices on each TTS model (plus the old flat delivery
as a baseline), judged by a model that LISTENS to all of them and ranks them for engagement, expressiveness,
natural Hindi and clarity. The samples are kept for a human to hear (output/chronicle/_casting/).

  python -m dextora_chronicle cast --episode output/chronicle/<slug>"""
from __future__ import annotations

import json
import logging
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import config, llm
from . import voice as V

log = logging.getLogger("chronicle")
VOICES = ["Charon", "Orus", "Algenib", "Sadaltager", "Fenrir", "Iapetus"]
MODELS = ["gemini-2.5-pro-preview-tts", "gemini-3.8-flash-tts"]
FLAT = ("in the calm, deep, measured voice of a serious Hindi documentary narrator — authoritative and warm, "
        "unhurried")

JUDGE = """You are casting the narrator of a Hindi YouTube documentary. The producer's note on the current voice:
"Thoda sa voice modulation, make it more interesting and engaging." Each candidate below reads the SAME five
lines (a suspense hook, a grave line, a number reveal, a proud line, a question to the viewer).
Candidates in order: {names}
Listen to every candidate fully. Score each 0-10 on: engagement (would a viewer keep watching), modulation
(pitch/energy/pace variety that FITS each line's mood — not random), hindi (natural pronunciation and flow, no
foreign accent), clarity, and defects (10 = none: no glitches, no read-aloud instructions, nothing cut off).
Return {{"candidates": [{{"name": "...", "engagement": 0, "modulation": 0, "hindi": 0, "clarity": 0,
"defects": 0, "note": "one line"}}], "winner": "name", "why": "..."}}"""


def _passage(beats: list[dict], directions: dict) -> list[dict]:
    want = ["suspense", "grave", "punchy", "proud", "curious"]
    picked = []
    for tone in want:
        b = next((b for b in beats if directions.get(b["id"], {}).get("tone") == tone and 6 <= len(b["hi"].split()) <= 16
                  and b not in picked), None)
        if b:
            picked.append(b)
    return picked


def cast(beats: list[dict], directions: dict, dest: Path) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    lines = _passage(beats, directions)
    cands = [("baseline-flat-Charon", MODELS[0], "Charon", True)]
    cands += [(f"{v}@{'pro25' if '2.5' in m else 'flash38'}", m, v, False) for m in MODELS for v in VOICES]

    def take(c):
        name, model, voice, flat = c
        out = dest / f"{name}.wav"
        if out.exists():
            return name, out
        chunks = []
        for i, b in enumerate(lines):
            d = directions[b["id"]]
            direction = f"Say this {FLAT}:" if flat else V.ladder(d, b["hi"])
            f = dest / "parts" / f"{name}_{i}.wav"
            try:
                if not f.exists():
                    V.tts(b["hi"], direction, f, model=model, voice=voice)
                with wave.open(str(f)) as w:
                    chunks.append(np.frombuffer(w.readframes(w.getnframes()), np.int16))
                chunks.append(np.zeros(int(24000 * d["pause"]), np.int16))
            except Exception as exc:
                log.warning("  [cast] %s line %d failed: %s", name, i, str(exc)[:80])
                return name, None
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(np.concatenate(chunks).tobytes())
        return name, out
    with ThreadPoolExecutor(4) as ex:
        got = [(n, f) for n, f in ex.map(take, cands) if f]
    names = [n for n, _ in got]
    res = llm.ask_json(JUDGE.format(names=", ".join(names)), model=config.PRO, temperature=0.0,
                       audio=[f.read_bytes() for _, f in got], what="voice-casting", expect="candidates")
    for c in res["candidates"]:
        c["total"] = sum(c.get(k, 0) for k in ("engagement", "modulation", "hindi", "clarity", "defects"))
    res["candidates"].sort(key=lambda c: -c["total"])
    res["lines"] = [b["hi"] for b in lines]
    (dest / "casting.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res
