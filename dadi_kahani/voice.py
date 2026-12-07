"""Dadi's voice: every line by Gemini TTS in one warm grandmother voice (she performs the characters too, as a real
dadi does), each line LISTENED to (transcribed back) and re-voiced if a word is dropped or invented. Also computes
each line's mouth curve (0..1 per video frame) from the audio itself, so lips follow the real voice.
Cached per line text+direction in <ep>/voice/."""
from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from google.genai import types

from dextora_chronicle import llm

log = logging.getLogger("dadi")
VOICE = "Gacrux"
SR = 48000
BASE = ("as a loving Indian grandmother in her seventies telling a bedtime story to her little grandson on a winter "
        "night, in natural warm Hindi, unhurried, smiling, a little husky with age, ")
CHAR = "doing the character's voice like a storyteller: "


def _read(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        return a.reshape(-1, w.getnchannels()).mean(axis=1) if w.getnchannels() > 1 else a


def _write(p: Path, a: np.ndarray, sr: int = SR) -> None:
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def _norm(s: str) -> str:
    return "".join(ch for ch in s if ch.isalnum())


def heard(wav: Path) -> str:
    def call():
        r = llm.client().models.generate_content(model="gemini-3.5-flash", contents=[
            types.Part.from_bytes(data=wav.read_bytes(), mime_type="audio/wav"),
            "Transcribe this Hindi speech exactly, in Devanagari. Return only the words."],
            config=types.GenerateContentConfig(temperature=0))
        return (r.text or "").strip()
    return llm._retry(call, what="listen")


def _close(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    if not b:
        return False
    common = sum(1 for ch in set(b) if ch in a) / max(1, len(set(b)))
    return abs(len(a) - len(b)) <= max(4, 0.22 * len(b)) and common > 0.8


def envelope(a: np.ndarray, fps: int) -> list[float]:
    """Mouth openness per video frame from the voice itself (RMS, gated, eased)."""
    hop = SR // fps
    n = len(a) // hop + 1
    rms = np.array([np.sqrt(np.mean(a[i * hop:(i + 1) * hop] ** 2)) if a[i * hop:(i + 1) * hop].size else 0 for i in range(n)])
    ref = np.percentile(rms[rms > 1e-4], 90) if np.any(rms > 1e-4) else 1
    v = np.clip(rms / (ref + 1e-9), 0, 1.2)
    v = np.where(v < 0.12, 0, v) ** 0.75
    out, acc = [], 0.0
    for x in v:                                   # quick open, slightly slower close
        acc = x if x > acc else acc * 0.55 + x * 0.45
        out.append(round(float(min(1, acc)), 2))
    return out


def _one(line: dict, out: Path, tts) -> dict:
    direction = BASE + (CHAR if line["who"] != "dadi" else "") + (line.get("tone") or "")
    key = hashlib.sha1(f"{VOICE}|{direction}|{line['text']}".encode()).hexdigest()[:14]
    wav, meta = out / f"{key}.wav", out / f"{key}.json"
    if wav.exists() and meta.exists():
        return json.loads(meta.read_text(encoding="utf-8"))
    raw = out / f"{key}.24k.wav"
    best = None
    for attempt in range(3):
        tts(llm.client(), SimpleNamespace(voice=VOICE, delivery=direction if attempt < 2 else BASE), line["text"], raw)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", str(wav)], check=True)
        a = _read(wav)
        nz = np.flatnonzero(np.abs(a) > 0.012)
        a = a[max(0, nz[0] - int(0.04 * SR)): nz[-1] + int(0.10 * SR)] if nz.size else a
        _write(wav, a)
        h = heard(wav)
        ok = _close(h, line["text"])
        best = {"text": line["text"], "heard": h, "verified": ok, "dur": round(len(a) / SR, 3), "file": wav.name}
        if ok:
            break
        log.info("  [voice] re-voicing (heard %r)", h[:60])
    raw.unlink(missing_ok=True)
    meta.write_text(json.dumps(best, ensure_ascii=False), encoding="utf-8")
    return best


def voice(lines: list[dict], out: Path, fps: int = 30) -> list[dict]:
    """lines: [{who, text, tone}] -> same list with dur, file, env (mouth curve), verified."""
    from dextora_cut.persona import tts
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda L: _one(L, out, tts), lines))
    for L, r in zip(lines, res):
        L.update(r)
        L["env"] = envelope(_read(out / r["file"]), fps)
    bad = [L["text"] for L in lines if not L["verified"]]
    if bad:
        log.warning("  [voice] %d line(s) not verified after 3 tries: %s", len(bad), bad)
    return lines
