"""Chronicle narration: a DIRECTED Hindi documentary voice.

The Director (director.py) gives every scene a tone, a pace, the words to stress and the pause after it —
suspense in the cold open, gravity for the tragedy, pride for the outcomes, a lift on the questions, a beat of
silence before a reveal. Each line is voiced with its own direction (Gemini TTS), levelled
to -16 LUFS PEAK-SAFE (scaled, never clipped), trimmed, and assembled into showtime's voice format
(voice/timeline.json, vo.wav, vo.words.json) so the studio renderer runs on it unchanged.

Every take is cached by (model, voice, direction, text): changing one line's direction re-voices only that line."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import config, llm

log = logging.getLogger("chronicle")
SR = 48000
LEAD_IN, TAIL = 0.3, 3.2
PEAK = 0.89                                   # ≈ -1 dBFS: loud lines are scaled down, never clipped

# Tone → the direction the TTS model hears. Written for a Hindi documentary narrator.
TONES = {
    "suspense": "in a gripping, hushed, suspenseful voice, slightly lower, as if revealing something the viewer does not know yet",
    "grave": "slowly and gravely, with quiet sorrow and respect, letting the words land",
    "urgent": "with rising urgency and tension, a little faster, alarmed but controlled",
    "proud": "with warmth, pride and rising energy, confident and uplifting",
    "curious": "with genuine curiosity, a questioning lift at the end, drawing the viewer in",
    "punchy": "crisp and emphatic, landing the key number or fact with a beat of weight",
    "story": "as an engaging storyteller, lively natural rhythm with clear rises and falls",
    "warm": "warmly and directly to the viewer, friendly and smiling",
}
PACE = {"slow": "Speak slowly.", "normal": "", "brisk": "Speak a little faster than usual."}
BASE = ("You are a celebrated Hindi documentary narrator with a rich, expressive male voice. Natural Hindi; English "
        "words pronounced the Indian way. Vary pitch and energy like a gifted storyteller — never flat or monotone.")

def instruction(d: dict, text: str = "") -> str:
    s = f"{BASE} Say this line {TONES[d['tone']]}. {PACE[d['pace']]}"
    stress = [w for w in d.get("stress") or [] if not text or w in text]     # never ask to stress absent words
    if stress:
        s += " Put clear emphasis on: " + ", ".join(f"“{w}”" for w in stress) + "."
    return s.strip()


def ladder(d: dict, text: str) -> list[str]:
    """Directions to try, richest first. The full direction occasionally makes the TTS give up on a line
    (finish_reason OTHER, no audio) while a shorter one works — a line is always voiced, as expressively as possible."""
    return [instruction(d, text), f"Say this {TONES[d['tone']]}:", "Say this as a Hindi documentary narrator:"]


def tts(text: str, direction: str | list[str], dest: Path, model: str | None = None, voice: str | None = None) -> Path:
    """One line → 24 kHz WAV, trying each direction (richest first) on the main then the fallback model.
    2.5 models take the direction as a preface, 3.x models as a [direction] tag."""
    from google.genai import types
    model, voice = model or config.TTS_MODEL, voice or config.TTS_VOICE
    last = None
    for level, direction_text in enumerate([direction] if isinstance(direction, str) else direction):
        for m in dict.fromkeys((model, config.TTS_FALLBACK)):
            contents = f"{direction_text}\n\n{text}" if "2.5" in m else f"[{direction_text}] {text}"
            for _ in range(2):
                try:
                    r = llm.client().models.generate_content(
                        model=m, contents=contents, config=types.GenerateContentConfig(
                            response_modalities=["AUDIO"], speech_config=types.SpeechConfig(
                                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=voice)))))
                    pcm = next((p.inline_data.data for c in r.candidates or [] if c.content
                                for p in (c.content.parts or []) if p.inline_data and p.inline_data.data), b"")
                    secs = len(pcm) / 2 / 24000
                    if not pcm or secs > 3.0 + len(text.split()) * 1.1:    # no audio, or it read the direction aloud
                        raise RuntimeError(f"bad take ({secs:.1f}s)")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with wave.open(str(dest), "wb") as w:
                        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
                    if level:
                        log.info("  [voice] %r voiced with direction level %d (%s)", text[:30], level, m)
                    return dest
                except Exception as exc:
                    last = exc
    raise RuntimeError(f"TTS failed for {text[:40]!r}: {last}")


def _read(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        return a.reshape(-1, w.getnchannels()).mean(axis=1) if w.getnchannels() > 1 else a


def _write(p: Path, a: np.ndarray) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def _lufs(p: Path) -> float:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    return float(m[-1]) if m else -20.0


def key(text: str, direction: str, model: str | None = None, voice: str | None = None) -> str:
    return hashlib.sha1(f"{model or config.TTS_MODEL}|{voice or config.TTS_VOICE}|{direction}|{text}".encode()).hexdigest()[:16]


def line(text: str, d: dict, cache: Path) -> np.ndarray:
    """A levelled, peak-safe, trimmed 48 kHz take of one line (cached by the direction it starts from).
    d["_level"] (set by the voice gate after a bad take) starts the ladder lower: an expressive direction
    occasionally makes the TTS improvise words; a calmer one does not."""
    steps = ladder(d, text)[min(int(d.get("_level", 0)), 2):]
    k = key(text, steps[0])
    raw, wav = cache / f"{k}.24k.wav", cache / f"{k}.wav"
    if not wav.exists():
        if not raw.exists():
            tts(text, steps, raw)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", str(wav)], check=True)
        a = _read(wav)
        a *= 10 ** ((-16 - _lufs(wav)) / 20)
        peak = float(np.abs(a).max() or 1)
        if peak > PEAK:
            a *= PEAK / peak                                       # scaled, never clipped
        nz = np.flatnonzero(np.abs(a) > 0.01)
        a = a[max(0, nz[0] - int(0.05 * SR)): nz[-1] + int(0.12 * SR)] if nz.size else a
        _write(wav, a)
    return _read(wav)


def forget(text: str, d: dict, cache: Path) -> None:
    k = key(text, ladder(d, text)[min(int(d.get("_level", 0)), 2)])
    for s in (".24k.wav", ".wav"):
        (cache / f"{k}{s}").unlink(missing_ok=True)


def voice(beats: list[dict], directions: dict[str, dict], out: Path) -> dict:
    """Voice every beat (4 in parallel) and assemble showtime's voice files in out/ (project/voice)."""
    out.mkdir(parents=True, exist_ok=True)
    cache = out.parent / ".voice_cache"
    jobs = [(b["hi"], directions[b["id"]]) for b in beats]
    with ThreadPoolExecutor(4) as ex:
        takes = list(ex.map(lambda j: line(j[0], j[1], cache), jobs))
    t, parts, tl_lines, all_words = LEAD_IN, [], [], []
    for i, (b, a) in enumerate(zip(beats, takes), 1):
        dur, words = len(a) / SR, b["hi"].split()
        pause = directions[b["id"]]["pause"]
        f = out / "lines" / f"{i:03d}-{b['id']}.wav"
        _write(f, a)
        span = max(0.1, dur - 0.15)                              # no captions: words spaced evenly over the line
        ws = [{"text": w, "start": round(t + 0.05 + span * k / len(words), 3),
               "end": round(t + 0.05 + span * (k + 1) / len(words), 3), "line": b["id"]} for k, w in enumerate(words)]
        tl_lines.append({"id": b["id"], "index": i, "text": b["hi"], "source_text": b["hi"], "voice": config.TTS_VOICE,
                         "engine": "gemini", "lang": "hi", "speed": 1.0, "style": directions[b["id"]]["tone"],
                         "start": round(t, 3), "end": round(t + dur, 3), "duration": round(dur, 3),
                         "speech_start": round(t, 3), "speech_end": round(t + dur, 3), "pause_after": pause,
                         "file": f"lines/{f.name}", "timing": "even", "wps": round(len(words) / max(dur, 0.1), 3),
                         "words": ws})
        all_words += ws
        parts.append((t, a))
        t += dur + pause
    total = t - tl_lines[-1]["pause_after"] + TAIL
    for k, ln in enumerate(tl_lines):
        end = tl_lines[k + 1]["start"] if k + 1 < len(tl_lines) else total
        start = 0.0 if k == 0 else ln["start"]
        ln["slot"] = {"start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3)}
    vo = np.zeros(int(total * SR) + 1, np.float32)
    for st0, a in parts:
        i0 = int(st0 * SR)
        vo[i0:i0 + len(a)] += a
    _write(out / "vo.wav", vo)
    timeline = {"version": 1, "file": "vo.wav", "sample_rate": SR, "duration": round(total, 3), "lead_in": LEAD_IN,
                "tail": TAIL, "loudness": -16.0, "script": "../narration.md", "words": all_words, "lines": tl_lines}
    (out / "timeline.json").write_text(json.dumps(timeline, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "vo.words.json").write_text(json.dumps({"source": "vo.wav", "duration": round(total, 3), "language": "hi",
                                                   "model": "dextora-chronicle-voice",
                                                   "words": [{**w, "type": "word"} for w in all_words]},
                                                  indent=1, ensure_ascii=False), encoding="utf-8")
    (out.parent / "narration.md").write_text("".join(f"## {b['id']} ({directions[b['id']]['tone']})\n{b['hi']}\n\n"
                                                     for b in beats), encoding="utf-8")
    log.info("  [voice] %d lines, %.1f s (tones: %s)", len(beats), total,
             ", ".join(f"{k} {v}" for k, v in sorted(_count(directions, beats).items())))
    return timeline


def _count(directions: dict, beats: list[dict]) -> dict[str, int]:
    c: dict[str, int] = {}
    for b in beats:
        c[directions[b["id"]]["tone"]] = c.get(directions[b["id"]]["tone"], 0) + 1
    return c
