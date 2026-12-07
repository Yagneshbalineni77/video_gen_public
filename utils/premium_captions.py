"""
Premium captions (main-app side).

Produces a premium, perfectly-voice-synced ASS subtitle file for a narration track:
  • English video   → English captions (Montserrat), aligned to the voice.
  • Hindi video      → Devanagari captions (Noto Sans Devanagari), aligned.
  • Hinglish video   → the spoken Roman Hinglish is transliterated to Devanagari
                       (Gemini) so captions read in Hindi script, then aligned.

The heavy WhisperX forced-alignment + ASS rendering runs in an isolated venv via
`utils/caption_worker.py` (subprocess), so the main app keeps its lean deps. We pass
the EXACT known narration text, so caption text is always correct and only the timing
comes from alignment.

Env:
    CAPTIONS_PYTHON   python of the whisperx venv (default /opt/captions-venv/bin/python)
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

CAPTIONS_PYTHON = os.getenv("CAPTIONS_PYTHON", "/opt/captions-venv/bin/python")
_WORKER = str(Path(__file__).with_name("caption_worker.py"))

# Brand accent (lime #d8f24e) expressed in ASS BGR for the active-word highlight.
_ACCENT_BGR = os.getenv("CAPTION_ACCENT_BGR", "4ef2d8")


def _to_devanagari(roman_hinglish: str) -> str:
    """Transliterate Roman-script Hinglish into Devanagari, preserving the exact
    spoken words (so captions match the voice word-for-word). Falls back to the
    original text if the model call fails."""
    try:
        from google import genai
        from config import settings

        client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
        prompt = (
            "Convert this Hinglish line (Hindi + English mixed, written in Roman/English "
            "letters) into Devanagari script. Keep the SAME words in the SAME order — this "
            "is transliteration to match spoken audio, NOT translation. Write English loan-"
            "words the way they are pronounced in Devanagari (e.g. 'payment' -> 'पेमेंट', "
            "'UPI' -> 'यूपीआई'). Output ONLY the Devanagari text, nothing else.\n\n"
            f"{roman_hinglish}"
        )
        resp = client.models.generate_content(
            model=settings.GEMINI_SCRIPT_MODEL, contents=prompt)
        out = (resp.text or "").strip()
        return out or roman_hinglish
    except Exception as exc:
        log.warning("[captions] Hinglish->Devanagari failed (%s) — using original text", exc)
        return roman_hinglish


def premium_captions(audio_path: Path, dest: Path, known_text: str,
                     video_lang: str = "en", landscape: bool = True) -> Path:
    """Build a premium, voice-synced ASS file. `video_lang` ∈ {en, hindi, hinglish}."""
    known_text = " ".join((known_text or "").split())
    if video_lang == "hindi":
        align_lang, font, text = "hi", "Noto Sans Devanagari", known_text
    elif video_lang == "hinglish":
        align_lang, font, text = "hi", "Noto Sans Devanagari", _to_devanagari(known_text)
    else:
        align_lang, font, text = "en", "Montserrat", known_text

    job = {
        "audio": str(Path(audio_path).resolve()),
        "text": text,
        "align_lang": align_lang,
        "dest": str(Path(dest).resolve()),
        "landscape": landscape,
        "font": font,
        "accent": _ACCENT_BGR,
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as jf:
        json.dump(job, jf)
        job_path = jf.name

    log.info("[captions] premium (%s, font=%s) → %s", video_lang, font, dest.name)
    proc = subprocess.run(
        [CAPTIONS_PYTHON, _WORKER, job_path],
        capture_output=True, text=True,
    )
    try:
        os.unlink(job_path)
    except OSError:
        pass
    if proc.returncode != 0 or not Path(dest).exists():
        raise RuntimeError(
            f"premium caption worker failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout)[-800:]}"
        )
    return dest
