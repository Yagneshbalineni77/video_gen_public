"""Chronicle knobs: models, channel brand, stance briefs, look. Keys and model names come from config.settings."""
from __future__ import annotations

import os
from pathlib import Path

from config import settings

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
FONTS = PKG / "fonts"
OUTPUT = ROOT / "output" / "chronicle"

PRO = os.getenv("CHRONICLE_PRO_MODEL", settings.GEMINI_REASONING_MODEL or "gemini-3.1-pro-preview")
FLASH = os.getenv("CHRONICLE_FLASH_MODEL", "gemini-3.5-flash")
IMAGE_MODEL = os.getenv("CHRONICLE_IMAGE_MODEL", settings.GEMINI_IMAGE_MODEL or "gemini-3-pro-image")
TTS_MODEL = os.getenv("CHRONICLE_TTS_MODEL", "gemini-2.5-pro-preview-tts")
TTS_FALLBACK = os.getenv("CHRONICLE_TTS_FALLBACK", "gemini-2.5-flash-preview-tts")
# Cast on 2026-10-24 (`python -m dextora_chronicle cast`): Algenib on 2.5 Pro TTS with per-line direction scored
# 35/50 vs 24/50 for the old flat Charon narration ("more modulation" — the producer's note). Samples in
# output/chronicle/uttarakhand_at_26/casting/.
TTS_VOICE = os.getenv("CHRONICLE_VOICE", "Algenib")
MUSIC_MODEL = settings.MUSIC_MODEL

CHANNEL = os.getenv("CHRONICLE_CHANNEL", "Dextora Chronicle")
WPM = 140                                                     # Hindi narration pace we write for

# Licences a photo may carry to be used (Commons `LicenseShortName`, lower-cased prefix match).
OK_LICENCES = ("cc0", "public domain", "pd", "cc by", "cc-by", "godl", "attribution", "no restrictions")

STANCES = {
    "bjp_uttarakhand": {
        "region": "Uttarakhand, India",
        "audience": "Hindi-speaking viewers in Uttarakhand and north India, 18-55, on YouTube",
        "brief": (
            "Editorial line: a pro-BJP perspective. Foreground the decisions, delivery and outcomes of the BJP-led "
            "Uttarakhand government (Chief Minister Pushkar Singh Dhami) and the Union government (Prime Minister "
            "Narendra Modi) as they relate to the topic; frame them through Uttarakhand's development, safety, "
            "faith, culture and identity. Persuade through SELECTION and EMPHASIS of true, sourced facts, through "
            "clear storytelling and through contrast with documented past outcomes. Opposition criticism may be "
            "mentioned briefly, attributed to who said it, and answered with sourced facts."),
        "red_lines": (
            "Never invent or round up a fact, number, date, quote or event; every factual sentence must rest on a "
            "dossier claim. Never call a person a criminal, corrupt or guilty unless a court said so; allegations "
            "are attributed ('X के मुताबिक', 'आरोप है कि'). No communal, caste or religious hostility, no slurs, no "
            "mockery of any community, no calls to action against any group. No health/safety misinformation. "
            "Respectful about opponents as people; argue with facts, not insults."),
    },
}
DEFAULT_STANCE = "bjp_uttarakhand"
