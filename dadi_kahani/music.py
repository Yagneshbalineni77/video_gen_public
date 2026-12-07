"""The score: one Lyria cue written for this story's own scene timings (lullaby in the courtyard, the story's moods
in the middle, the lullaby again as Chintu falls asleep). Instrumental only; cached in <ep>/music/score.mp3."""
from __future__ import annotations

import logging
from pathlib import Path

from google.genai import types

from config import settings
from dextora_chronicle import llm

log = logging.getLogger("dadi")
MODELS = [settings.MUSIC_MODEL, "lyria-3.5"]


def brief(track: dict, mood: str) -> str:
    parts = []
    for i, s in enumerate(track["scenes"]):
        a, b = s["start"], s["end"] - (2.6 if i == len(track["scenes"]) - 1 else 0)
        what = ("a cosy lullaby, night-time warmth, solo santoor over a soft string pad" if s["bg"] == "courtyard" and i == 0 else
                "the lullaby returns, slowing, gentle and tender, fading into sleep on a warm chord" if s["bg"] == "courtyard" else
                f"the story: {s['bg']} in the {s['time']}")
        parts.append(f"{a:.0f}-{b:.0f} s: {what}.")
    return (f"Original instrumental score for an Indian children's animated bedtime story told by a grandmother. "
            f"Exactly {track['dur']:.0f} seconds. Instruments: santoor, bansuri bamboo flute, soft fingertip tabla, "
            f"pizzicato strings, celesta, warm string pad. Gentle, sweet, never loud; it sits under a narrator's voice. "
            f"No vocals, no singing, no lyrics. The story's mood: {mood}. " + " ".join(parts) +
            f" {track['dur'] - 2.6:.0f}-{track['dur']:.0f} s: a soft final chord with a celesta sparkle.")


def score(track: dict, mood: str, out: Path) -> Path | None:
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "score.mp3"
    if dest.exists():
        return dest
    prompt = brief(track, mood)
    (out / "brief.txt").write_text(prompt, encoding="utf-8")
    for model in dict.fromkeys(MODELS):
        for _ in range(2):
            try:
                r = llm.client().models.generate_content(model=model, contents=[prompt],
                                                         config=types.GenerateContentConfig(response_modalities=["AUDIO"]))
                for p in r.candidates[0].content.parts:
                    if getattr(p, "inline_data", None) and p.inline_data.data:
                        dest.write_bytes(p.inline_data.data)
                        log.info("  [music] %s ok", model)
                        return dest
            except Exception as exc:  # noqa: BLE001
                log.warning("  [music] %s: %s", model, str(exc)[:140])
    log.warning("  [music] no score — the reel will have voice only")
    return None
