"""Our Gemini Hinglish voice, delivered to showtime in its own format (voice/timeline.json, vo.wav, lines/,
vo.words.json): showtime then fits scenes, Manim beats, captions and music ducking to it as if it had voiced it.

Each line is voiced once (cached by text), levelled to -16 LUFS, and its words timed by faster-whisper aligned to
the words we wrote (the captions show our spelling of the Hinglish, never the recogniser's)."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

log = logging.getLogger(__name__)
SR = 48000
PAUSE = 0.45            # between lines
THINK = 4.0             # silence after the "ask" line: the viewer's time to think
LEAD_IN = 0.25
TAIL = 1.2
DELIVERY = ("like a warm, lively Indian teacher explaining to her students, speaking natural Hinglish with an "
            "Indian accent, clear and unhurried")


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


def _line(client, text: str, cache: Path, voice_name: str) -> tuple[np.ndarray, list[float], list[str]]:
    """One line → (48 kHz audio at -16 LUFS, start time of each written word, the written words)."""
    from dextora_cut.persona import tts
    from dextora_board.voice import _heard, align
    key = hashlib.sha1(f"{voice_name}|{text}".encode()).hexdigest()[:16]
    raw, wav48, meta = cache / f"{key}.24k.wav", cache / f"{key}.wav", cache / f"{key}.json"
    words = text.split()
    if not (wav48.exists() and meta.exists()):
        cache.mkdir(parents=True, exist_ok=True)
        tts(client, SimpleNamespace(voice=voice_name, delivery=DELIVERY), text, raw)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", str(wav48)],
                       check=True)
        a = _read(wav48)
        a *= 10 ** ((-16 - _lufs(wav48)) / 20)
        nz = np.flatnonzero(np.abs(a) > 0.01)                      # trim the TTS model's silent edges
        a = a[max(0, nz[0] - int(0.05 * SR)): nz[-1] + int(0.12 * SR)] if nz.size else a
        _write(wav48, a)
        times = align(words, _heard(wav48, text), len(a) / SR)
        meta.write_text(json.dumps({"text": text, "times": times}))
    return _read(wav48), json.loads(meta.read_text())["times"], words


def voice(lines: list[dict], out: Path, client, voice_name: str = "Aoede") -> dict:
    """lines: [{"id", "narration"}] in order. Writes out/{vo.wav, timeline.json, vo.words.json, lines/}."""
    out.mkdir(parents=True, exist_ok=True)
    cache = out.parent / ".voice_cache"
    t = LEAD_IN
    parts, tl_lines, all_words = [], [], []
    for i, ln in enumerate(lines, 1):
        a, times, words = _line(client, ln["narration"], cache, voice_name)
        dur = len(a) / SR
        pause = THINK if ln["id"] == "ask" else PAUSE
        f = out / "lines" / f"{i:02d}-{ln['id']}.wav"
        _write(f, a)
        ws = []
        for k, (w, st) in enumerate(zip(words, times)):
            end = times[k + 1] - 0.03 if k + 1 < len(times) else dur - 0.1
            ws.append({"text": w, "start": round(t + st, 3), "end": round(t + max(st + 0.08, end), 3), "line": ln["id"]})
        tl_lines.append({"id": ln["id"], "index": i, "text": ln["narration"], "source_text": ln["narration"],
                         "voice": voice_name, "engine": "gemini", "lang": "hi-en", "speed": 1.0, "style": "teacher",
                         "start": round(t, 3), "end": round(t + dur, 3), "duration": round(dur, 3),
                         "speech_start": ws[0]["start"] if ws else round(t, 3),
                         "speech_end": ws[-1]["end"] if ws else round(t + dur, 3),
                         "pause_after": pause, "file": f"lines/{f.name}", "timing": "aligned",
                         "wps": round(len(words) / max(dur, 0.1), 3), "words": ws})
        all_words += ws
        parts.append((t, a))
        log.info("  [voice] %s: %.1fs, %d words", ln["id"], dur, len(words))
        t += dur + pause
    total = t - (tl_lines[-1]["pause_after"] if tl_lines else 0) + TAIL
    for k, ln in enumerate(tl_lines):                               # a line's slot runs until the next line starts
        end = tl_lines[k + 1]["start"] if k + 1 < len(tl_lines) else total
        start = 0.0 if k == 0 else ln["start"]
        ln["slot"] = {"start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3)}
    vo = np.zeros(int(total * SR) + 1, np.float32)
    for st, a in parts:
        i0 = int(st * SR)
        vo[i0:i0 + len(a)] += a
    _write(out / "vo.wav", vo)
    timeline = {"version": 1, "file": "vo.wav", "sample_rate": SR, "duration": round(total, 3), "lead_in": LEAD_IN,
                "tail": TAIL, "loudness": -16.0, "script": "../narration.md", "words": all_words, "lines": tl_lines}
    (out / "timeline.json").write_text(json.dumps(timeline, indent=1, ensure_ascii=False))
    (out / "vo.words.json").write_text(json.dumps({"source": "vo.wav", "duration": round(total, 3), "language": "en",
                                                   "model": "dextora-gemini-voice",
                                                   "words": [{**w, "type": "word"} for w in all_words]},
                                                  indent=1, ensure_ascii=False))
    (out.parent / "narration.md").write_text("".join(f"## {l['id']}\n{l['narration']}\n\n" for l in lines))
    return timeline
