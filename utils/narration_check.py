"""
Narration gate: does each scene's voice actually SAY its script line?

A restarted job once reused voice files from an earlier script, so the 1857 reel narrated one script over another's
pictures and captions; TTS can also skip or garble a sentence. Each English scene is transcribed (faster-whisper,
CPU) and compared word-for-word with its line; a low overlap means the audio is wrong for this scene.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

log = logging.getLogger(__name__)
_model = None
_lock = threading.Lock()
MIN_OVERLAP = 0.6           # matching narration measured 0.86–1.00 (misses are spellings); the stale 1857 audio 0.00–0.43


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def overlap(wav: Path, text: str, language: str = "en") -> float:
    """Share of the line's words heard in the audio (0..1)."""
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel("small", device="cpu", compute_type="int8")
        from utils.whisper_captions import load_audio
        segs, _ = _model.transcribe(load_audio(wav), language=language)
        heard = " ".join(s.text for s in segs)
    want = _words(text)
    return len(_words(heard) & want) / max(1, len(want))
