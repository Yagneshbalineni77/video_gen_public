"""Voice gate: every narration line is measured and LISTENED to before it can reach the film.

Measured (free): pace (seconds per word — a TTS that drawls or rushes is wrong), a silent gap inside the line
(a dropout), clipping. Listened (Gemini hears the WAV against the script): missing / extra / garbled words, wrong
language, a cut-off ending, the voice reading its own direction aloud, glitches. A failing line's cache is cleared
and it is voiced again (two rounds); what still fails is reported, never silently kept."""
from __future__ import annotations

import json
import logging
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import config, llm

log = logging.getLogger("chronicle")

LISTEN = """You are checking one line of Hindi documentary narration produced by text-to-speech.
The script for this line is:
{text}
Listen to the audio and compare. An English loanword written in Devanagari (टूरिस्ट, प्रोजेक्ट) is the same as the
English word — never a mismatch. Not ok if: any word is missing, added, replaced or garbled; a number or year is
read wrongly; the line is cut off before its end; it is not Hindi (English loanwords like "project" or "CBI" are
fine); the voice reads stage directions or instructions aloud; there are glitches, robotic artefacts, long
stutters or noise. Small differences in pause or emphasis are fine.
Return {{"ok": true/false, "problem": "what is wrong, briefly (empty if ok)"}}"""


def _read(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        return (a.reshape(-1, w.getnchannels()).mean(axis=1) if w.getnchannels() > 1 else a), w.getframerate()


def measure(wav: Path, text: str) -> list[str]:
    a, sr = _read(wav)
    secs, words = len(a) / sr, max(1, len(text.split()))
    out = []
    spw = max(0.0, secs - 0.4) / words                           # a short line carries a natural pause
    if words >= 3 and (spw < 0.2 or spw > 0.95):
        out.append(f"pace {spw:.2f} s/word is outside 0.20–0.95 ({secs:.1f}s for {words} words)")
    if np.sum(np.abs(a) >= 0.999) > 3:
        out.append("clipped")
    win = int(0.05 * sr)
    if len(a) > 4 * win:
        rms = np.sqrt(np.convolve(a ** 2, np.ones(win) / win, mode="valid"))
        voiced = np.flatnonzero(rms > 0.01)
        if voiced.size:
            inner = rms[voiced[0]:voiced[-1]] < 0.004
            run, best = 0, 0
            for q in inner:                                      # longest silent run inside the speech
                run = run + 1 if q else 0
                best = max(best, run)
            if best / sr > 1.1:
                out.append(f"a {best / sr:.1f}s silence inside the line (dropout)")
    return out


UNHEARD = "not heard: the listen check could not run"


def listen(wav: Path, text: str) -> str:
    """'' = the line is right; otherwise what is wrong — or UNHEARD (never silently passed)."""
    try:
        r = llm.ask_json(LISTEN.format(text=text), model=config.FLASH, temperature=0.0,
                         audio=[wav.read_bytes()], what="voice-listen")
    except Exception as exc:
        log.warning("  [voice-qa] listen failed: %s", str(exc)[:100])
        return UNHEARD
    return "" if r.get("ok") else (r.get("problem") or "failed the listen check")


def review(project: Path, timeline: dict) -> dict[str, list[str]]:
    vdir = project / "voice"

    def one(ln):
        wav = vdir / ln["file"]
        if not wav.exists():
            return ln["id"], ["audio file missing"]
        probs = measure(wav, ln["text"])
        heard = listen(wav, ln["text"])
        if heard and not listen(wav, ln["text"]):
            heard = ""                         # the listener is not perfectly consistent: a fault needs two votes
        elif heard == UNHEARD:
            heard = listen(wav, ln["text"]) or ""        # one more try before reporting it unheard
        return ln["id"], probs + ([heard] if heard else [])
    with ThreadPoolExecutor(8) as ex:
        res = dict(ex.map(one, timeline["lines"]))
    return {k: v for k, v in res.items() if v}


def gate(project: Path, beats: list[dict], directions: dict[str, dict], out: Path, rounds: int = 2) -> tuple[dict, dict]:
    """Voice every scene, review every line, re-voice the failures (twice). Returns (timeline, problems still open)."""
    from . import voice as V
    cache = project / ".voice_cache"
    timeline = V.voice(beats, directions, project / "voice")
    report, left = [], {}
    for rnd in range(1, rounds + 2):
        left = review(project, timeline)
        report.append({"round": rnd, "problems": left})
        log.info("[voice-qa] round %d: %d of %d lines with problems", rnd, len(left), len(timeline["lines"]))
        if not left or rnd > rounds:
            break
        by_id = {b["id"]: b for b in beats}
        bad = [bid for bid, ps in left.items() if any(p != UNHEARD for p in ps)]   # unheard ≠ bad: not re-voiced
        if not bad:
            break
        for bid in bad:
            V.forget(by_id[bid]["hi"], directions[bid], cache)
            if rnd >= 2:                           # failed twice with the same direction: step down the ladder
                directions[bid]["_level"] = int(directions[bid].get("_level", 0)) + 1
        timeline = V.voice(beats, directions, project / "voice")
    (out / "voice_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return timeline, left
