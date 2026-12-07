"""
Whisper caption generator – produces styled ASS subtitle files.
Uses faster-whisper for word-level timestamps.
Pattern adapted from numbpill3d/ffmpeg-ai captions.py.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

PAUSE_THRESHOLD = 0.2  # seconds between words to force a new caption chunk
MAX_CHUNK_WORDS = 4    # 3 felt choppy; 4 reads smoother while staying punchy
# Narration pace, for estimating a scene's length when its duration is unknown. ~150 wpm is
# normal for the measured, explanatory delivery these videos use.
_WORDS_PER_SEC = 2.5
# Whisper model size. MUST match the model pre-cached in the Dockerfile ("base"): anything else
# triggers a runtime download from the HuggingFace Hub, which throttles unauthenticated requests
# and HANGS the render indefinitely at the caption step. Default to "base" = zero download, never
# hangs. Only override to "small" (more accurate) if you ALSO pre-cache it in the image / set HF_TOKEN.
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")


def load_audio(path) -> "np.ndarray":
    """Audio file → 16 kHz mono float32 samples for faster-whisper, decoded by ffmpeg. faster-whisper decodes a
    path with PyAV itself, and a newer PyAV than it supports crashes there (open() got 'metadata_errors')."""
    import subprocess
    import numpy as np
    # 16-bit, then / 32768: the same samples faster-whisper's own decoder produces, so the word times match it
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

# Strip stray timestamp tokens (e.g. "0:05", "1:23-2:45", "00:12") that can leak
# from portal visual-directions into the narration → showing up mid-caption.
_TS_TOKEN = re.compile(r"^\d{1,2}:\d{2}(?:[-–]\d{1,2}:\d{2})?$")

import os

WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")  # "auto" | "cuda" | "cpu"
WHISPER_COMPUTE = os.getenv("WHISPER_COMPUTE_TYPE", "")  # override if you want

def _load_whisper_model():
    """Prefer GPU; fall back to CPU cleanly if CUDA/cuDNN aren't available in this
    venv so the render never hangs on a broken GPU setup."""
    device = WHISPER_DEVICE
    if device == "auto":
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            device = "cpu"

    compute = WHISPER_COMPUTE or ("float16" if device == "cuda" else "int8")
    try:
        log.info("[whisper] loading model (%s) on %s (%s)", WHISPER_MODEL, device, compute)
        return WhisperModel(WHISPER_MODEL, device=device, compute_type=compute)
    except Exception as exc:
        if device == "cuda":
            log.warning("[whisper] CUDA load failed (%s) — falling back to CPU int8", exc)
            return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        raise
def _clean_word(w: str) -> str:
    w = (w or "").strip()
    if not w or _TS_TOKEN.match(w):
        return ""
    return w


@dataclass
class CaptionChunk:
    words: list[str] = field(default_factory=list)
    start: float = 0.0
    end: float = 0.0

    def text(self) -> str:
        return " ".join(w for w in self.words if w)


def transcribe_to_ass(audio_path: Path, dest: Path, landscape: bool = True, language: str = "en") -> Path:
    """
    Transcribe audio with faster-whisper, chunk into caption groups,
    and write an ASS file with karaoke-style word highlighting.

    language: ASR language so subtitles match the narration (e.g. "hi" for Hindi
    gives Devanagari captions; "en" for English/Hinglish).
    """
    from faster_whisper import WhisperModel

    log.info("[whisper] loading model (%s)…", WHISPER_MODEL)
    # model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    model = _load_whisper_model()

    log.info("[whisper] transcribing %s (lang=%s)", audio_path.name, language)
    segments, _info = model.transcribe(
        load_audio(audio_path),
        word_timestamps=True,
        beam_size=5,
        language=language,
    )

    chunks = _build_chunks(segments)
    # Devanagari (Hindi) needs a script-capable font or it renders as tofu boxes.
    font = "Noto Sans Devanagari" if language == "hi" else "Arial"
    ass_content = _render_ass(chunks, landscape=landscape, font=font)
    dest.write_text(ass_content, encoding="utf-8")
    log.info("[whisper] subtitles -> %s (%d chunks)", dest.name, len(chunks))
    return dest


def subtitles_from_scenes(items: list[tuple[str, int]], dest: Path,
                          landscape: bool = True, font: str = "Arial") -> Path:
    """Build subtitles from the KNOWN narration text + per-scene durations.

    Used for languages where ASR is unreliable (Hindi/Hinglish): we already have
    the exact script, so transcribing is both lossy and wrong-script. Each scene's
    narration is split into short chunks spread evenly across that scene's audio
    window, giving accurate captions in the correct script for any language.

    items: list of (narration_text, duration_ms) in scene order.
    """
    chunks: list[CaptionChunk] = []
    t = 0.0
    for text, dur_ms in items:
        words = [w for w in (_clean_word(x) for x in (text or "").split()) if w]
        groups = [words[i:i + MAX_CHUNK_WORDS] for i in range(0, len(words), MAX_CHUNK_WORDS)] or [[""]]
        # A missing duration means UNKNOWN, not "a tenth of a second". The old floor of max(0.1, …)
        # took it literally: a scene with no duration packed its whole script into 100ms, so every
        # caption for the video flashed by in the first fraction of a second and the rest played
        # bare. Estimate from the word count instead — wrong by a little, never by 100x.
        dur = (dur_ms / 1000.0) if dur_ms and dur_ms > 0 else max(1.5, len(words) / _WORDS_PER_SEC)
        # Weight each chunk by how long it takes to SAY, not by how many chunks there are. Spread
        # evenly, "a stable octet" held the screen as long as "electronegativity increases across
        # a period", so captions drifted against the voice within a scene.
        weights = [max(1, sum(len(w) for w in g)) for g in groups]
        total = sum(weights)
        start = t
        for g, w in zip(groups, weights):
            span = dur * (w / total)
            chunks.append(CaptionChunk(words=g, start=start, end=start + span))
            start += span
        t += dur
    dest.write_text(_render_ass(chunks, landscape=landscape, font=font), encoding="utf-8")
    log.info("[subs] built from script text -> %s (%d chunks, font=%s)", dest.name, len(chunks), font)
    return dest


# ── internal helpers ──────────────────────────────────────────────────────────

def _build_chunks(segments) -> list[CaptionChunk]:
    chunks: list[CaptionChunk] = []
    current = CaptionChunk()
    prev_end = 0.0

    for segment in segments:
        for word_info in (segment.words or []):
            word = _clean_word(word_info.word)
            if not word:
                continue

            gap = word_info.start - prev_end
            full = len(current.words) >= MAX_CHUNK_WORDS
            pause = gap > PAUSE_THRESHOLD and current.words

            if full or pause:
                if current.words:
                    chunks.append(current)
                current = CaptionChunk(
                    words=[word],
                    start=word_info.start,
                    end=word_info.end,
                )
            else:
                if not current.words:
                    current.start = word_info.start
                current.words.append(word)
                current.end = word_info.end

            prev_end = word_info.end

    if current.words:
        chunks.append(current)

    return chunks


def _ts(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _render_ass(chunks: list[CaptionChunk], landscape: bool = True, font: str = "Arial") -> str:
    """
    Modern caption style (CapCut/Reels-grade):
    - Big bold white text, heavy black outline + soft drop shadow (no dated box)
    - Snappy pop-in animation per caption (fade + scale bounce)
    - Lower-third, readable on any background
    """
    if landscape:
        res_x, res_y = 1920, 1080
        font_size = 68
        margin_v = 110
    else:
        res_x, res_y = 1080, 1920
        font_size = 74
        margin_v = 260

    # ASS colours are &HAABBGGRR.
    #   Primary = white, Outline = near-black (heavy), Back = soft black shadow.
    # BorderStyle 1 = outline+shadow (clean modern look, no opaque box).
    # Devanagari needs 0 letter-spacing so conjuncts don't break.
    spacing = 0 if "Devanagari" in font else 0.6

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {res_x}
PlayResY: {res_y}
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},&H00FFFFFF,&H00FFFFFF,&H00141414,&H99000000,-1,0,0,0,100,100,{spacing},0,1,5,3,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Per-caption: fade in + a quick scale "pop" (112% → 100%) for a snappy modern feel.
    POP = r"{\fad(60,40)\t(0,90,\fscx112\fscy112)\t(90,180,\fscx100\fscy100)\blur0}"
    lines: list[str] = []
    for chunk in chunks:
        lines.append(
            f"Dialogue: 0,{_ts(chunk.start)},{_ts(chunk.end)},Default,,0,0,0,,{POP}{chunk.text()}"
        )

    return header + "\n".join(lines) + "\n"
