"""Ask what a video is ABOUT, once, before anything is rendered.

Nothing else in the pipeline ever asks. The subject is optional on the API, and when it is
missing every downstream decision falls back to counting keywords — which is how a Geography
script about "climate" and the "ecosystem" gets read as science and becomes eligible for
molecules, and how a UPSC Ethics script whose title says "ethics" only once does too. Keyword
counting cannot tell a topic from its vocabulary: "the atomic tug-of-war" is chemistry,
"Environmental ethics" is not, and both fool a word list.

So classify the thing properly, with the model, as its OWN question. That matters: the visual
director is handed the scenes and told "emit markers, but not for ethics" — one prompt asking a
model to both generate and police itself, and the policing is what it drops. Here the model is
asked one question with one word for an answer, which is the task it is most reliable at, and
CODE decides what to do with the answer (see settings.allows_truth_markers). The model
understands; it does not enforce.

The answer is constrained to the subjects settings already knows, so it feeds straight into
select_style and the science-visual gate. Any failure returns "" and the caller keeps today's
keyword behaviour — this can only add information, never break a render.
"""
from __future__ import annotations

import json
import logging
import re

from config import settings

log = logging.getLogger(__name__)

_CLIENT = None

# The subjects settings can act on. Keys of SUBJECT_BASE_STYLE, so a classification always maps
# to a real style and a real gate decision; "general" means "not sure" and changes nothing.
_SUBJECTS = (
    "physics", "chemistry", "biology", "mathematics", "computer science",
    "geography", "history", "polity", "economics", "sociology", "psychology",
    "ethics", "english", "business studies", "general",
)

_SYSTEM = """You label an educational video with the ONE school/UPSC subject it teaches.

Answer with the subject the video would be filed under in a syllabus — not the vocabulary it
happens to use. This distinction is the whole job:
- "Environmental ethics: our duty to the climate" mentions climate, but it teaches ETHICS.
- "Climate change and the ecosystem of the Western Ghats" is GEOGRAPHY, not chemistry.
- "Ionization Enthalpy: the atomic tug-of-war" says "tug-of-war", but it teaches CHEMISTRY.
- "Kohlberg's stages of moral development" is ETHICS (a psychology of morals used in UPSC GS4).
- "The Work-Energy Theorem" is PHYSICS.
Judge what a student would LEARN, not which words appear.

Use "general" only when it genuinely fits no subject.

Return ONLY JSON: {"subject": "<one of the allowed values>", "confidence": <0.0-1.0>}"""


def _client():
    global _CLIENT
    if _CLIENT is None:
        from google import genai
        _CLIENT = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    return _CLIENT


def classify(title: str = "", script_text: str = "") -> str:
    """The subject this video teaches — one of _SUBJECTS — or "" if it could not be determined.

    "" is a real answer meaning "no information": the caller must keep its existing behaviour
    rather than treat it as a subject.
    """
    blob = f"{(title or '').strip()}\n{(script_text or '')[:2500]}".strip()
    if not blob:
        return ""
    try:
        from google.genai import types
        resp = _client().models.generate_content(
            # The reasoning model: one call per video, and every downstream visual decision rests
            # on it being right.
            model=settings.GEMINI_REASONING_MODEL,
            contents=f"{_SYSTEM}\n\nALLOWED: {', '.join(_SUBJECTS)}\n\nVIDEO:\n{blob}",
            config=types.GenerateContentConfig(response_mime_type="application/json",
                                               temperature=0.0),
        )
        raw = resp.text or ""
        try:
            data = json.loads(raw)
        except Exception:
            m = re.search(r"\{.*\}", raw, re.S)
            data = json.loads(m.group(0)) if m else {}
        subj = str(data.get("subject") or "").strip().lower()
        if subj in _SUBJECTS and subj != "general":
            log.info("[domain] classified as '%s' (confidence %s)", subj, data.get("confidence"))
            return subj
        log.info("[domain] no confident subject (got %r) — keyword behaviour retained", subj)
        return ""
    except Exception as exc:
        log.warning("[domain] classification skipped (%s) — keyword behaviour retained", exc)
        return ""
