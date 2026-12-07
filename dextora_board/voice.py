"""Narration → one clip per beat + timings.js (the engine's input: clip length, the time of every [[mark]], and
one caption cue per sentence).

The voice is Gemini TTS (dextora_cut.persona.tts), which gives no word times, so faster-whisper listens to each
clip and the words it hears are aligned to the words we wrote. A mark lands on the start of the word after it;
a word the recogniser missed is placed between its matched neighbours, so a mark is never lost."""
from __future__ import annotations

import difflib
import json
import logging
import re
import wave
from pathlib import Path
from types import SimpleNamespace

log = logging.getLogger(__name__)

MARK = re.compile(r"\[\[(\w+)\]\]")
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "12": "twelve"}
_model = None
THINK = 4            # seconds of silence after the check question: the viewer's time to think


def _norm(w: str) -> str:
    w = re.sub(r"[^\w]", "", w.lower())
    return NUM.get(w, w)


def _words(text: str) -> tuple[list[str], dict[str, int], str]:
    """'Say [[a]]this.' → (spoken words, {mark: index of the word after it}, clean text)."""
    words, marks = [], {}
    for tok in re.split(r"(\[\[\w+\]\])", text):
        m = MARK.fullmatch(tok)
        if m:
            marks[m.group(1)] = len(words)
        else:
            words += tok.split()
    return words, marks, " ".join(words)


def _heard(wav: Path, prompt: str) -> list[tuple[float, str]]:
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        from utils.whisper_captions import WHISPER_MODEL
        _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    from utils.whisper_captions import load_audio
    segs, _ = _model.transcribe(load_audio(wav), word_timestamps=True, beam_size=5, language="en",
                                initial_prompt=prompt[:400])
    return [(w.start, w.word.strip()) for s in segs for w in (s.words or [])]


def align(words: list[str], heard: list[tuple[float, str]], dur: float) -> list[float]:
    """Start time of every written word."""
    a, b = [_norm(w) for w in words], [_norm(w) for _, w in heard]
    t: list[float | None] = [None] * len(words)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            t[blk.a + k] = heard[blk.b + k][0]
    known = [(i, v) for i, v in enumerate(t) if v is not None] or [(0, 0.05)]
    known = [(-1, 0.05)] + known + [(len(words), dur)]
    out = []
    for i in range(len(words)):
        if t[i] is not None:
            out.append(t[i]); continue
        lo = max((k for k in known if k[0] < i), key=lambda k: k[0])
        hi = min((k for k in known if k[0] > i), key=lambda k: k[0])
        out.append(lo[1] + (hi[1] - lo[1]) * (i - lo[0]) / (hi[0] - lo[0]))
    return out


MAX_CUE_WORDS = 10    # one caption line at 34 px on a 1400 px bar; a two-line caption covered the lowest formula


def _cues(words: list[str], times: list[float]) -> list[list]:
    """Caption cues: a sentence per cue, long sentences split at a comma or every MAX_CUE_WORDS words, so a caption
    is always one line."""
    cues, cur, t0 = [], [], None
    for k, (w, t) in enumerate(zip(words, times)):
        if not cur:
            t0 = t
        cur.append(w)
        left = len(words) - k - 1
        end = bool(re.search(r"[.!?]$", w))
        soft = bool(re.search(r"[,;:]$", w)) and len(cur) >= 5
        if end or (soft and left >= 3) or (len(cur) >= MAX_CUE_WORDS and left >= 3):
            cues.append([round(t0, 3), " ".join(cur)]); cur = []
    if cur:
        cues.append([round(t0, 3), " ".join(cur)])
    return cues


def voice(beats: list[dict], audio_dir: Path, client, voice_name: str = "Aoede",
          delivery: str = "like a warm, clear Indian school teacher explaining to a student, unhurried") -> dict:
    """beats: [{"id", "narration"}]. Writes <id>.wav per beat (cached) and timings.js. → TIMINGS dict."""
    from dextora_cut.persona import tts
    audio_dir.mkdir(parents=True, exist_ok=True)
    who = SimpleNamespace(voice=voice_name, delivery=delivery)
    timings = {}
    for b in beats:
        words, marks, clean = _words(b["narration"])
        wav = audio_dir / f"{b['id']}.wav"
        meta = audio_dir / f"{b['id']}.json"
        cached = json.loads(meta.read_text()) if meta.exists() and wav.exists() else None
        if not cached or cached.get("text") != clean or cached.get("voice") != voice_name:
            tts(client, who, clean, wav)
            if b["id"] == "check":                            # "pause and think" is a real pause on screen
                with wave.open(str(wav)) as w:
                    params, frames = w.getparams(), w.readframes(w.getnframes())
                with wave.open(str(wav), "wb") as w:
                    w.setparams(params)
                    w.writeframes(frames + b"\x00" * (params.sampwidth * params.nchannels * params.framerate * THINK))
            with wave.open(str(wav)) as w:
                dur = w.getnframes() / w.getframerate()
            times = align(words, _heard(wav, clean), dur)
            cached = {"text": clean, "voice": voice_name, "dur": round(dur, 3), "times": [round(t, 3) for t in times]}
            meta.write_text(json.dumps(cached))
        times = cached["times"]
        timings[b["id"]] = {"dur": cached["dur"],
                            "marks": {k: (times[i] if i < len(times) else cached["dur"]) for k, i in marks.items()},
                            "cues": _cues(words, times)}
        log.info("  [voice] %s: %.1fs, %d marks", b["id"], cached["dur"], len(marks))
    (audio_dir / "timings.js").write_text("window.TIMINGS = " + json.dumps(timings, indent=1) + ";\n")
    return timings
