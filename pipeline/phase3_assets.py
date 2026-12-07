"""
Phase 3 – Asset Factory (Google-only stack)
1. Dextora TTS  → per-scene narration .wav files
2. mutagen     → exact duration measurement → written back into script JSON
3. Prompt Enrichment → Gemini enhances each video_prompt for Veo
4. Dextora     → per-scene video clips (via AI Studio API key)

v2: Adds prompt enrichment step — uses Gemini to transform Phase 2's video
    prompts into hyper-detailed Veo-optimized cinematic descriptions before
    generating each clip.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
import wave
import shutil
import threading
from pathlib import Path

from google import genai
from google.genai import types
from tenacity import (
    retry,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_random_exponential,
)

from config import settings
from schemas.models import AssetBundle, AudioAsset, CharacterRef, SceneScript, Storyboard, VideoScript, VisualAsset
from utils.image_gen import ImageGenBlocked, generate_image_png
from utils.stage_timer import timed
import time

log = logging.getLogger(__name__)

# Camera angle variants cycled across multi-clip scenes so each 8-second
# clip shows the same subject from a DIFFERENT angle — prevents visible footage loops.
# DIVERSITY ENGINE — a rotating shot grammar so consecutive scenes cannot look alike.
# Enrichment runs per scene with no memory of the others, so every scene converged on the same
# "default" composition for its style and the video read as one image repeated. Rotating the shot
# TYPE structurally (not by hope) plus an anti-repeat ledger forces visible variety.
_SHOT_GRAMMAR = [
    "EXTREME MACRO — fill the frame with one small telling detail",
    "WIDE ESTABLISHING — the whole subject in its context, generous negative space",
    "OVERHEAD TOP-DOWN — looking straight down on the arrangement",
    "LOW ANGLE looking up, the subject towering and dominating the frame",
    "SLOW TRACKING SHOT moving laterally alongside the subject",
    "FIRST-PERSON / over-the-shoulder point of view",
    "CROSS-SECTION CUTAWAY revealing the hidden inside",
    "TIGHT TWO-SHOT of the two things interacting at the moment of contact",
]

_CLIP_ANGLE_VARIANTS = [
    "wide establishing shot, slow push-in",
    "medium close-up, gentle orbit left",
    "tight close-up macro detail, slow zoom out",
    "low angle dramatic upshot, creeping dolly",
    "high angle overhead bird's-eye, descending crane",
    "side profile tracking shot, parallax movement",
    "three-quarter angle, slow arc right",
    "eye-level direct, subtle handheld drift",
]


# Real people's names make Veo refuse outright:
#   "Sorry, we can't create videos with real people's names or likenesses."
# The enrichment prompt tells the model to strip them — but when ENRICHMENT FAILS we fall back to
# the raw Phase 2 prompt, which still carries them, and the scene is lost to a safety block. (That
# is exactly how a biology taxonomy render lost scene 4.) This strips the common ones deterministically
# on the fallback path. Only capitalised occurrences go: the lowercase unit "newton" must survive.
_FAMOUS_NAMES = (
    "Newton|Einstein|Linnaeus|Darwin|Mendel|Bohr|Rutherford|Curie|Faraday|Ohm|Hertz|Pascal|"
    "Archimedes|Galileo|Kepler|Watson|Crick|Lavoisier|Dalton|Avogadro|Boyle|Kelvin|Joule|Ampere|"
    "Volta|Coulomb|Planck|Heisenberg|Schrodinger|Schrödinger|Maxwell|Doppler|Pythagoras|Euclid|"
    "Ramanujan|Aryabhata|Bernoulli|Hooke|Fleming|Pasteur|Hubble|Tesla|Edison|Fibonacci|Gauss|"
    "Gandhi|Nehru|Ambedkar|Tagore|Bose|Raman|Sarabhai|Kalam"
)
_NAME_RE = re.compile(rf"\b(?:{_FAMOUS_NAMES})(?:'s|\u2019s)?\b")


def _strip_person_names(text: str) -> str:
    """Remove real people's names from a prompt Veo will see (safety-filter trigger)."""
    if not text:
        return text
    out = _NAME_RE.sub("", text)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    return out.strip()


def _valid_png(path) -> bool:
    """True only if the file exists, is non-empty and actually decodes as an image."""
    try:
        from pathlib import Path as _P
        p = _P(path)
        if not p.exists() or p.stat().st_size == 0:
            return False
        from PIL import Image
        with Image.open(p) as im:
            im.verify()
        return True
    except Exception:
        return False


def _root_cause(exc: BaseException) -> str:
    """Name the REAL exception behind tenacity's RetryError.

    Prod logged 'TTS failed (RetryError[<Future at 0x... raised RuntimeError>])' — which says only
    that it retried, not why. A chemistry render shipped with 19.2s of silence and the cause was
    unknowable from the log. Unwrap the last attempt so the actual error (quota, safety block, bad
    model, network) is visible."""
    try:
        from tenacity import RetryError
        if isinstance(exc, RetryError) and exc.last_attempt is not None:
            inner = exc.last_attempt.exception()
            if inner is not None:
                return f"{type(inner).__name__}: {inner}"
    except Exception:
        pass
    return f"{type(exc).__name__}: {exc}"


def _split_narration(text: str, n: int) -> list[str]:
    """Split a scene's narration into n roughly-equal, sentence-aligned segments.

    A scene longer than 8s needs several Veo clips, and every clip used to get the SAME prompt
    (only the camera angle changed) — so ~24s of narration covering three different points was
    illustrated by one idea shot from three angles. That is the "visuals don't match what is being
    said" and "content is not rich enough" complaint. Segmenting lets each clip illustrate the line
    actually being spoken over it."""
    t = (text or "").strip()
    if n <= 1 or not t:
        return [t] * max(1, n)
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]
    if len(sents) >= n:
        # Enough sentences: cut into n CONTIGUOUS, non-overlapping groups. (A greedy word-count
        # bucketing here left the last bucket short and padded it by repeating the tail — two clips
        # got the identical line, which is the very repetition this function exists to kill.)
        out = []
        per = len(sents) / n
        for i in range(n):
            a, b = int(round(i * per)), int(round((i + 1) * per))
            b = max(b, a + 1)
            out.append(" ".join(sents[a:b]))
        return out
    words = t.split()                         # fewer sentences than clips → split on words
    per_w = max(1, math.ceil(len(words) / n))
    return [" ".join(words[i * per_w:(i + 1) * per_w]) or t for i in range(n)]


def _split_two(text: str) -> list[str]:
    """Split one 8s beat into two ~4s halves at the most natural boundary.

    A raw halve-by-word-count gives fragments like "Gravity pulls every mass" / "toward every other
    mass" — neither is a visualizable idea, so Veo gets nothing to hold onto. Prefer a sentence
    break, then a clause marker (comma / and / but / which / because) near the middle, and only fall
    back to the word midpoint. Returns ["", ""]-safe: the second half is "" when the line is too
    short to carry two shots, and the caller then renders a single beat."""
    t = (text or "").strip()
    words = t.split()
    if len(words) < 8:
        return [t, ""]
    if len(re.findall(r"(?<=[.!?])\s+", t)) >= 1:      # 2+ sentences → sentence-aligned halves
        return _split_narration(t, 2)
    mid = len(words) / 2.0
    best, best_d = None, 1e9
    for i in range(2, len(words) - 2):
        w = words[i].lower().strip(",;:")
        if words[i - 1].endswith((",", ";", ":")) or w in (
                "and", "but", "so", "which", "while", "then", "because", "as", "until", "before"):
            d = abs(i - mid)
            if d < best_d:
                best, best_d = i, d
    if best is None or best_d > len(words) * 0.35:      # no clean clause near the middle
        best = int(round(mid))
    return [" ".join(words[:best]).strip(" ,;:"), " ".join(words[best:]).strip()]


def _vary_clip_prompt(base_prompt: str, clip_idx: int) -> str:
    """Append a unique camera direction to each clip of a multi-clip scene.
    This prevents Veo from generating visually identical footage when the same
    subject needs multiple clips to cover a long narration window."""
    angle = _CLIP_ANGLE_VARIANTS[clip_idx % len(_CLIP_ANGLE_VARIANTS)]
    return f"{base_prompt}. Camera: {angle}."


class _RateLimiter:
    """Thread-safe token bucket that paces API calls below a sustained RPM.

    The 5-key pool shares one Google Cloud project, so it shares the TTS model's
    per-minute quota — bursting 38 calls (19 scenes × 2 languages) trips 429s,
    which used to fall back to silent scenes. This spaces calls out so the
    sustained rate stays under the model limit, while still allowing a small
    burst. Adaptive: a 429 shrinks the rate, sustained success slowly restores it."""

    def __init__(self, rate_per_sec: float, burst: float) -> None:
        self._base_rate = float(rate_per_sec)
        self._rate = float(rate_per_sec)
        self._capacity = float(burst)
        self._tokens = float(burst)
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """Block until a token is available, then consume it."""
        while True:
            with self._lock:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._rate)
                self._last = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                # how long until the next token tops up
                wait = (1.0 - self._tokens) / self._rate
            time.sleep(min(wait, 2.0))

    def penalize(self) -> None:
        """A 429 was seen — halve the sustained rate (floor at 1/8 base) so the
        herd backs off the shared quota."""
        with self._lock:
            self._rate = max(self._base_rate / 8.0, self._rate * 0.5)

    def recover(self) -> None:
        """A call succeeded — nudge the rate back toward base."""
        with self._lock:
            if self._rate < self._base_rate:
                self._rate = min(self._base_rate, self._rate * 1.15)


def _is_rate_limit_error(exc: Exception) -> bool:
    s = str(exc).lower()
    return any(t in s for t in ("429", "resource_exhausted", "rate limit", "quota", "exhausted"))


def _is_spend_cap_error(exc: Exception) -> bool:
    """A key whose project has hit its monthly SPEND CAP is dead for the rest of
    this run — retrying or pacing it is futile (only a billing change in AI Studio
    revives it). Detect it so we quarantine the key instead of burning calls on it."""
    s = str(exc).lower()
    return ("spend" in s and "cap" in s) or "spending cap" in s or "billing" in s


# Known-good Veo model to fall forward to if the configured VEO_MODEL is dead
# (e.g. a stale .env still pointing at veo-3.0, which was shut down → 404).
_VEO_SAFE_MODEL = "veo-3.1-fast-generate-preview"


def _write_clip_sidecar(clip: Path, **meta) -> None:
    """scene_N_clipM.prompt.json next to each clip: the exact prompt, negatives and start frame the
    motion model got. Nothing else stored these, so a past Veo render couldn't be replayed on another
    model — with this, every render is a ready-made benchmark case (tools/motion_benchmark.py).
    Best-effort: a failed write must never cost the clip."""
    import json
    try:
        if meta.get("start_image") is not None:
            meta["start_image"] = str(meta["start_image"])
        meta["render_sec"] = round(float(meta.get("render_sec") or 0), 1)
        clip.with_suffix(".prompt.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    except Exception as exc:
        log.debug("clip sidecar write failed for %s: %s", clip.name, exc)


def _is_bad_model_error(exc: Exception) -> bool:
    """The configured model was rejected (deprecated / not found / invalid). We can
    recover by retrying with a known-good model instead of falling back to a still."""
    s = str(exc).lower()
    return any(t in s for t in (
        "not found", "not_found", "404", "deprecated", "is not supported",
        "invalid model", "does not exist", "unavailable model",
    )) and "model" in s


class VeoBlockedError(RuntimeError):
    """Veo completed but returned no video — a safety/RAI filter block.
    Re-submitting the same prompt is pointless, so this is NOT retried."""


class SelfHostMotionError(VeoBlockedError):
    """The self-hosted motion service (MOTION_ENGINE=selfhost) failed. Subclasses VeoBlockedError
    ONLY so the Veo retry decorators skip it: _gen_veo × _fetch_veo_clip is up to 18 attempts, and
    at minutes-per-clip on one GPU that would hang a render for hours. The scene falls back to its
    Ken-Burns keyframe at once (or to Veo, if MOTION_FALLBACK_TO_VEO)."""


class ImagenBlockedError(RuntimeError):
    """Imagen returned no images — a safety filter block. Deterministic for a
    given prompt, so this is NOT retried (avoids a multi-hour retry hang)."""

# Deep dramatic voices available in Dextora TTS
# Charon = deep dramatic male, Fenrir = intense male, Kore = calm female
_TTS_VOICE = settings.GEMINI_TTS_VOICE

# Authenticity layer for PHOTOREAL styles — the single biggest lever against the
# tell-tale "AI-generated" look (waxy over-smoothed skin, plastic surfaces, too-perfect
# symmetry, flat even lighting). We push real-camera physics + natural human/world
# imperfection so Imagen/Veo land in "shot on a real camera" territory, not "rendered".
# The single no-text rule, used by BOTH the keyframe (Imagen) and the clip (Veo).
#
# It existed only on the keyframe path, and a comment elsewhere in this file asserted "Veo renders
# no text". Veo does render text: handed a clean keyframe it paints labels on as it animates, and
# in text-to-video mode there is no keyframe at all. Real renders came back with "Cp", "Et", "So"
# and "OPK" written across the atoms. Veo's negative list said "text overlay", which only ever
# meant "no overlaid caption" — it never covered a label drawn ON an object, and a negative is
# weaker than an instruction anyway.
#
# One constant, both paths — so they cannot drift apart again. Every real formula, label and
# caption is added afterwards as a crisp overlay ([[ ]]) or subtitle, where it is correct.
#
# The first version of this rule FAILED against real Veo output: a test clip of a precipitate
# still came back with "soun", "cittoall" and "00" written across the beaker. The instruction was
# fighting the subject and the subject won — a REAL beaker has graduation marks and a brand name,
# so a model drawing a realistic beaker draws writing on it. Forbidding "text" is not enough when
# the thing you asked for has text on it; the objects themselves must be specified BLANK.
NO_TEXT_RULE = ("\n\nNO TEXT: do NOT draw any words, letters, numbers, formulas, labels, "
                "captions, signs, watermarks, logos, chemical or element symbols, or UI text "
                "anywhere — not floating, and NOT written on any object. Every object in frame "
                "must be BLANK and UNMARKED: no graduation marks, no measurement scales, no "
                "printed markings, no brand names, no engraved numbers. Choose angles and props "
                "that carry no writing. Show ONLY the visual subject; all text is added "
                "separately.")


_PHOTOREAL_AUTHENTICITY = (
    "shot on a real cinema camera (ARRI Alexa / Sony VENICE) with a prime lens, "
    "true-to-life natural skin showing pores, fine lines, subtle blemishes and asymmetry, "
    "realistic subsurface scattering, candid unposed human moments, imperfect motivated "
    "lighting with soft falloff and real shadows, authentic material wear and environmental "
    "detail, natural color science, gentle film grain and subtle lens characteristics "
    "(mild bokeh, faint halation), shallow naturalistic depth of field — NOT glossy, NOT "
    "over-smoothed, NOT plastic, NOT an obvious 3D/AI render"
)


def _build_enrichment_system(style: dict, lesson: bool = False) -> str:
    """Build the enrichment system prompt for the ACTIVE visual style.

    The render medium is the single biggest lever on style consistency: a
    hardcoded photoreal prompt drags Ghibli/3D-textbook scenes back toward
    live-action. So we make the medium mandatory and adapt the subject rules
    to whether the style is photoreal or illustrated/rendered."""
    medium = style.get("medium", "photorealistic cinematic film")
    photoreal = style.get("photoreal", True)

    if photoreal:
        subject_rule = (
            "- When a person is present, capture authentic emotion via micro-expressions "
            "and natural candid faces — real skin with pores and slight asymmetry, never waxy or perfect\n"
            f"- AUTHENTICITY (mandatory): the frame must read as {_PHOTOREAL_AUTHENTICITY}\n"
            "- Use concrete real-camera language: named lens, depth-of-field, film grain, bokeh, motivated lighting"
        )
    else:
        subject_rule = (
            f"- Render EVERY element strictly in this medium: {medium}\n"
            "- Do NOT describe photorealistic skin, real-camera lenses, film grain, or live-action realism\n"
            "- Keep the illustrated/rendered look identical in every described element"
        )

    return f"""You are a veteran art director writing prompts for Dextora, Google's
state-of-the-art AI video generator. Transform draft descriptions into hyper-detailed,
production-ready prompts whose every frame matches ONE consistent visual medium.

RENDER MEDIUM (MANDATORY — every frame MUST look exactly like this):
{medium}

RULES:
- Output ONLY the rewritten prompt (60-100 words). No explanations, no labels.
- The prompt MUST OPEN by naming the render medium above, then the camera move.
- Describe ONLY visible, tangible physical objects and environments.
{subject_rule}
{_ENRICH_LESSON_RULES if lesson else _ENRICH_FILM_RULES}
- SAFETY: avoid graphic/violent/terrifying wording (no "raw terror", "screaming",
  "panic"); express emotion safely (tears, subtle smiles, longing).
- NEVER depict a periodic table of elements — AI image generators cannot render
  accurate chemical symbols (they hallucinate fake ones). Instead show: 3D molecular
  models, glowing atomic orbitals, chemistry lab glassware, molecular lattice
  structures, or coloured electron-cloud diagrams. Replace any "periodic table"
  reference with one of these visually accurate alternatives."""


# Style presets carry bans written for mood reels — chemistry_molecular says "NO vessel, NO beaker,
# NO flask, NO rim or edge of any container" and negates "beaker, flask, … measurement scale". A Daniell
# cell IS two beakers and a salt bridge. In a lesson, a ban that contradicts the scene's MUST SHOW is
# lifted for that scene (the rest of the style — look, light, texture — stays).
_UNBAN_GROUPS = [
    ("beaker", "flask", "test tube", "container", "vessel", "glassware", "glass", "rim", "edge",
     "u-tube", "salt bridge", "tube", "cell", "jar"),
    ("meter", "galvanometer", "voltmeter", "ammeter", "scale", "dial", "gauge", "needle", "graduation"),
    ("molecule", "molecular", "atom", "atoms", "ion", "ions", "electron", "electrons", "bond", "particle"),
    ("graph", "curve", "axis", "axes", "plot", "chart"),
    ("diagram", "ray", "rays", "lens", "field line"),
]


def _ray_marker(text: str) -> str:
    """A lesson diagram about refraction / critical angle / TIR → the exact {{refraction}} marker
    (an optical-fibre or prism diagram is a different picture — left to the textbook engine)."""
    t = text.lower()
    if re.search(r"fib(re|er)|prism|lens|mirror|mirage|diamond", t):
        return ""
    glass = "glass" in t
    media = "n1=1.5 ; m1=glass" if glass else "n1=1.33 ; m1=water"
    if "critical angle" in t or "grazing" in t:
        mode = "critical"
    elif "total internal reflection" in t or re.search(r"\btir\b", t):
        mode = "tir"
    elif "refract" in t:
        mode = "increase" if "increas" in t else "refract"
    else:
        return ""
    return f"{{{{refraction: mode={mode} ; {media} ; n2=1.0 ; m2=air}}}}"


def _lesson_style(style: dict, scene) -> dict:
    """Copy of `style` with every ban that would forbid this lesson scene's MUST SHOW lifted."""
    must = " ".join(getattr(scene, "must_show", None) or []).lower()
    if not must:
        return style

    def has(text: str, w: str) -> bool:      # whole words: "solution" must not match "ion"
        return re.search(rf"\b{re.escape(w)}s?\b", text) is not None

    hit = [g for g in _UNBAN_GROUPS if any(has(must, w) for w in g)]
    if not hit:
        return style
    words = {w for g in hit for w in g}
    lifts = lambda t: any(has(t.lower(), w) for w in words) and not _TEXT_BAN.search(t)
    st = dict(style)
    if st.get("medium"):
        # drop "NO …" / "NOT …" clauses that mention a lifted word, then tidy the punctuation left behind
        m = re.sub(r"\s*\bNOT? [^.;—]*?(?=(?:,\s*NOT?\b)|[.;—]|$)",
                   lambda x: "" if lifts(x.group(0)) else x.group(0), st["medium"])
        m = re.sub(r"\.\s*[.,]+", ".", m)
        m = re.sub(r",\s*(?=,)|^[\s,]+|\s{2,}", "", m)
        st["medium"] = m.strip(" ,")
    if st.get("negative_extra"):
        st["negative_extra"] = ", ".join(t for t in (x.strip() for x in st["negative_extra"].split(","))
                                         if t and not lifts(t))
    return st


# bans on TEXT are never lifted — a lesson can show a beaker, never the garbled print on it
_TEXT_BAN = re.compile(r"mark|print|number|label|brand|text|letter|engrav|writ", re.I)


_ENRICH_FILM_RULES = """- Name the lighting technique (chiaroscuro, volumetric, rim light, dappled, etc.).
- State the dominant color palette for the shot.
- End with a brief ambient audio cue.
- Every element must be SPECIFIC to the narration context — not generic atmosphere.
- Mandate smooth, dynamic camera movement so the shot is never static."""

# A lesson's shot exists to SHOW the concept. The film rules above (dynamic camera, ambient audio,
# atmosphere) plus the rotating shot grammar and the anti-repeat ledger optimised camera choreography
# and novelty — "do NOT repeat these subjects" pushed every scene of a Daniell-cell lesson AWAY from the
# Daniell cell. Lessons get the subject first and a camera that keeps it readable.
_ENRICH_LESSON_RULES = """- This is a LESSON shot: depict the REAL science of the topic — the listed MUST SHOW elements,
  concretely (materials, colours, spatial arrangement) — and the visible process the narration states.
- NO people, hands, faces, analogies, symbolic stand-ins, scenery or decorative extras unless listed.
- ONE slow, simple camera move (slow push-in / gentle orbit / slow pull-back / locked-off) that keeps
  every listed element fully in frame and readable. No POV, over-the-shoulder or extreme angles.
- Clean, even lighting that keeps the subject legible. No weather, fog, smoke, haze or audio cues.
- Meters are ANALOG with a blank dial and one needle — never a digital multimeter or display. Magnet poles
  are shown by colour (red north, blue south), never with N/S letters.
- No text, numbers, labels or symbols on anything; measuring instruments have blank scales; glassware is
  plain and unmarked (no printed scale, graduations or numbers — the motion model adds them otherwise)."""


class AssetFactory:
    def __init__(self, output_path: str | None = None) -> None:   # the dir comes from settings.OUTPUT_DIR
        # Key pool: one client per API key. Calls round-robin across them to spread
        # load past per-key rate limits (see settings.GEMINI_API_KEYS).
        self._clients = [genai.Client(api_key=k) for k in settings.GEMINI_API_KEYS]
        self._client = self._clients[0]          # primary (default / non-rotated)
        self._key_i = 0
        self._key_lock = threading.Lock()
        self._dead_keys: set[int] = set()   # indices quarantined this run (spend cap)
        if len(self._clients) > 1:
            log.info("  [keys] API key pool active: %d keys (round-robin)", len(self._clients))
        # Shared pacer for TTS so parallel EN+HI threads don't burst past the
        # shared per-minute quota (the prime cause of silent-scene fallbacks).
        self._tts_rl = _RateLimiter(settings.TTS_RATE_PER_SEC, settings.TTS_BURST)
        # what previous scenes already showed — fed back so a scene cannot repeat them
        self._shot_ledger: list[str] = []
        self._audio_dir = settings.OUTPUT_DIR / "audio"
        self._video_dir = settings.OUTPUT_DIR/ "video"
        self._char_dir = settings.OUTPUT_DIR / "characters"
        self._audio_dir.mkdir(parents=True, exist_ok=True)
        self._video_dir.mkdir(parents=True, exist_ok=True)
        self._char_dir.mkdir(parents=True, exist_ok=True)
        # Presenter-collage mode: when set to a face image, every scene clip is
        # generated with Veo 3.1 ASSET reference so the presenter's likeness is
        # preserved across the whole video (set by main.py --face).
        self.reference_face_path: Path | None = None

    def _next_client(self):
        """Thread-safe round-robin over the LIVE key pool. One-shot calls (TTS,
        Imagen, enrichment) rotate per call; a Veo clip grabs one client for its
        whole generate→poll→download lifecycle (the operation handle is key-bound).

        Keys quarantined this run (spend cap exceeded) are skipped — they cannot
        recover without a billing change, so routing to them only wastes time and
        causes silent-scene fallbacks."""
        if len(self._clients) == 1:
            return self._clients[0]
        with self._key_lock:
            live = [i for i in range(len(self._clients)) if i not in self._dead_keys]
            if not live:                       # all capped — let it error explicitly
                live = list(range(len(self._clients)))
            idx = live[self._key_i % len(live)]
            self._key_i += 1
            return self._clients[idx]

    def _quarantine_client(self, client) -> None:
        """Remove a spend-capped key from rotation for the rest of this run."""
        with self._key_lock:
            for i, c in enumerate(self._clients):
                if c is client and i not in self._dead_keys:
                    self._dead_keys.add(i)
                    live = len(self._clients) - len(self._dead_keys)
                    log.warning("  [keys] key[%d] QUARANTINED — monthly spend cap exceeded "
                                "(fix at ai.studio/spend). %d live key(s) left", i, live)
                    break

    # ── public ──────────────────────────────────────────────────────────────

    def run(self, script: VideoScript) -> AssetBundle:
        log.info("Phase 3 – generating assets for %d scenes", len(script.scenes))

        audio_assets = self._generate_audio(script)   # timed inside (assets:tts)
        script = self._annotate_durations(script, audio_assets)
        self._save_script(script)          # persist duration_ms so Phase 4 can read it

        # Generate character reference portraits for visual consistency
        if script.storyboard and script.storyboard.characters:
            self._generate_character_references(script.storyboard)

        visual_assets = self._generate_visuals(script)  # timed inside (assets:visuals)
        # Persist AGAIN: the visual director adds overlays and diagram markers during the call above.
        # Saving only before it meant a resumed render lost every director overlay.
        self._save_script(script)
        bgm = self._pick_bgm()

        bundle = AssetBundle(
            script=script,
            audio_assets=audio_assets,
            visual_assets=visual_assets,
            bgm_path=bgm,
        )
        log.info("Phase 3 done – %d audio, %d visual assets", len(audio_assets), len(visual_assets))
        return bundle

    @staticmethod
    def _save_script(script: VideoScript) -> None:
        out = settings.OUTPUT_DIR / "script.json"
        out.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        log.info("Script (with durations) saved -> %s", out)

    # ── audio via Dextora TTS ─────────────────────────────────────────────────

    @staticmethod
    def _tts_style() -> tuple[str, str]:
        """Resolve (voice, delivery-tone) for the active visual style.
        TTS_VOICE_OVERRIDE wins (e.g. forcing a female voice for a woman presenter)."""
        override = settings.TTS_VOICE_OVERRIDE
        preset = settings.TTS_STYLE_PRESETS.get(settings.VISUAL_STYLE)
        if preset:
            return (override or preset["voice"]), preset["tone"]
        # No style-specific entry → fall back to env voice + the default tone.
        return (override or settings.GEMINI_TTS_VOICE), settings.TTS_DEFAULT["tone"]

    # ── cache binding: a cached file is reused only if it was made from the CURRENT text ──────────────────────
    # Files are cached by scene number. A restarted job once wrote a NEW script and reused the old one's voice
    # files: the 1857 reel narrated one script over another's pictures and captions. Every cached asset now
    # carries a fingerprint of what it was made from (<file>.key); a stale one is set aside and remade.
    @staticmethod
    def _key(*parts) -> str:
        import hashlib
        return hashlib.sha1("\x1f".join(str(x) for x in parts).encode("utf-8")).hexdigest()

    def _fresh(self, path: Path, key: str, min_secs: float = 0.0) -> bool:
        if not path.exists():
            return False
        side = path.with_name(path.name + ".key")
        ok = (not side.exists()) or side.read_text().strip() == key        # no sidecar: an older render, trusted
        if ok and min_secs > 0 and path.suffix == ".mp4":
            try:
                import subprocess as _sp
                dur = float(_sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                     "csv=p=0", str(path)], capture_output=True, text=True).stdout or 0)
                ok = dur + 0.3 >= min_secs                                  # too short would be LOOPED in the edit
            except Exception:
                pass
        if not ok:
            stale = path.parent / "stale"
            stale.mkdir(exist_ok=True)
            path.replace(stale / path.name)
            side.unlink(missing_ok=True)
            log.warning("  [cache] %s was made for different content — remade", path.name)
        return ok

    @staticmethod
    def _stamp(path: Path, key: str) -> None:
        if path.exists():
            path.with_name(path.name + ".key").write_text(key)

    def _scene_key(self, scene: SceneScript) -> str:
        return self._key(scene.scene_id, scene.narration, scene.concept, "|".join(scene.must_show or []))

    @timed("assets:tts")
    def _generate_audio(self, script: VideoScript) -> list[AudioAsset]:
        voice, tone = self._tts_style()
        log.info("  [audio] voice=%s, directed delivery for style '%s'", voice, settings.VISUAL_STYLE)
        assets: list[AudioAsset] = []
        for scene in script.scenes:
            wav_path = self._audio_dir / f"scene_{scene.scene_id}.wav"
            akey = self._key(scene.narration, voice, tone)
            if self._fresh(wav_path, akey):
                log.info("  [audio] scene %d cached", scene.scene_id)
            else:
                try:
                    self._tts(scene.narration, wav_path, voice, tone)
                    self._stamp(wav_path, akey)
                    log.info("  [audio] scene %d -> %s", scene.scene_id, wav_path.name)
                except Exception as exc:  # blocked/empty TTS — never kill the whole video
                    log.warning("  [audio] scene %d TTS failed (%s); retrying as plain read",
                                scene.scene_id, _root_cause(exc))
                    try:
                        self._tts(scene.narration, wav_path, voice, plain=True)
                        self._stamp(wav_path, akey)
                        log.info("  [audio] scene %d -> %s (plain)", scene.scene_id, wav_path.name)
                    except Exception as exc2:
                        secs = max(2.0, len(scene.narration.split()) / 2.6)
                        log.warning("  [audio] scene %d TTS unrecoverable (%s); writing %.1fs "
                                    "silence so the video still completes (subtitle still shows)",
                                    scene.scene_id, _root_cause(exc2), secs)
                        self._write_silence(wav_path, secs)

            duration_ms = self._wav_duration_ms(wav_path)
            assets.append(AudioAsset(scene_id=scene.scene_id, path=wav_path, duration_ms=duration_ms))

        # Self-heal any scene that fell back to silence (regenerate over cooldown
        # rounds), then refresh durations from the regenerated WAVs.
        heal_items = [(s.scene_id, s.narration, self._audio_dir / f"scene_{s.scene_id}.wav", voice, tone)
                      for s in script.scenes]
        self._heal_silent_scenes(heal_items, label="audio")
        for a in assets:
            a.duration_ms = self._wav_duration_ms(a.path)
        if "english" in str(getattr(settings, "NARRATION_LANGUAGE", "indian_english")).lower():
            self._check_narration([(sc.scene_id, sc.narration, self._audio_dir / f"scene_{sc.scene_id}.wav", voice, tone)
                                   for sc in script.scenes], label="audio")
            for a in assets:
                a.duration_ms = self._wav_duration_ms(a.path)
        return assets

    @retry(stop=stop_after_attempt(5), wait=wait_random_exponential(multiplier=2, min=4, max=45))
    def _tts(self, text: str, dest: Path, voice: str | None = None,
             tone: str | None = None, plain: bool = False) -> None:
        voice = voice or settings.GEMINI_TTS_VOICE
        if plain:
            # Fallback path: drop the PERFORMANCE directive (the usual safety-filter trigger) but
            # KEEP the accent/language one. Dropping both made a healed scene read flat and
            # un-accented while every other scene was a directed Indian-English performance — the
            # same voice, a different register, which is heard as "the voice changed mid-video".
            profile = settings.narration_profile()
            accent = profile.get("tts_directive") or ""
            contents = f"{accent}:\n\n{text}" if accent else text
        else:
            # Style prompt: Dextora TTS interprets a leading directive as DELIVERY guidance
            # (it speaks only the text after it). This turns flat read-aloud into a
            # directed performance — the biggest single TTS quality lever, and free.
            # The active narration profile adds the accent/language (e.g. Indian English).
            directive = tone or settings.TTS_DEFAULT["tone"]
            profile = settings.narration_profile()
            if profile.get("tts_directive"):
                directive = f"{directive}, {profile['tts_directive']}"
            contents = f"{directive}:\n\n{text}"
        # Pace below the quota; on a spend-cap 429 quarantine the dead key, on a
        # plain rate-limit 429 shrink the rate so the herd backs off.
        self._tts_rl.acquire()
        client = self._next_client()
        try:
            response = client.models.generate_content(
                model=settings.GEMINI_TTS_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                        )
                    ),
                ),
            )
        except Exception as exc:
            if _is_spend_cap_error(exc):
                self._quarantine_client(client)
            elif _is_rate_limit_error(exc):
                self._tts_rl.penalize()
            raise
        self._tts_rl.recover()
        audio_data = self._extract_audio(response)
        with wave.open(str(dest), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(audio_data)

    @staticmethod
    def _extract_audio(response) -> bytes:
        """Pull PCM bytes out of a TTS response, defensively.

        A blocked/empty candidate has ``content is None`` (the old code did
        ``response.candidates[0].content.parts[0]`` and threw AttributeError,
        killing the whole job). Here we surface *why* and raise a retryable
        error instead, so transient empties retry and the caller can fall back."""
        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) if content else None
            for part in (parts or []):
                inline = getattr(part, "inline_data", None)
                data = getattr(inline, "data", None) if inline else None
                if data:
                    return data
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        feedback = getattr(response, "prompt_feedback", None)
        raise RuntimeError(
            f"TTS returned no audio (finish_reason={finish}, prompt_feedback={feedback})"
        )

    @staticmethod
    def _write_silence(dest: Path, seconds: float) -> None:
        """Write a mono 24 kHz 16-bit silent WAV so a failed scene still has a
        valid, correctly-timed audio track and the render completes."""
        rate = 24000
        frames = int(rate * max(0.5, seconds))
        with wave.open(str(dest), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(b"\x00\x00" * frames)

    @staticmethod
    def _wav_duration_ms(path: Path) -> int:
        with wave.open(str(path), "rb") as w:
            frames = w.getnframes()
            rate = w.getframerate()
            return int(frames / rate * 1000)

    @staticmethod
    def _is_silent_wav(path: Path) -> bool:
        """True if the WAV is missing, empty, or pure silence (the failure
        fallback). Used by the self-healing pass to find scenes to regenerate.
        Checks peak amplitude over a sampled subset of 16-bit frames."""
        try:
            if not path.exists():
                return True
            with wave.open(str(path), "rb") as w:
                n = w.getnframes()
                if n == 0:
                    return True
                raw = w.readframes(n)
        except Exception:
            return True
        # 16-bit signed little-endian; sample ~4000 frames for a fast peak check.
        total = len(raw) // 2
        if total == 0:
            return True
        stride = max(1, total // 4000)
        for i in range(0, total, stride):
            val = int.from_bytes(raw[i * 2:i * 2 + 2], "little", signed=True)
            if abs(val) > 250:        # real speech easily exceeds this
                return False
        return True

    # ── script annotation ────────────────────────────────────────────────────

    @staticmethod
    def _annotate_durations(script: VideoScript, audio_assets: list[AudioAsset]) -> VideoScript:
        dur_map = {a.scene_id: a.duration_ms for a in audio_assets}
        for scene in script.scenes:
            scene.duration_ms = dur_map.get(scene.scene_id)
        return script

    # ── character reference portraits ────────────────────────────────────────

    def _generate_character_references(self, storyboard: Storyboard) -> None:
        """Generate a reference portrait for each character in the cast.
        These anchors ensure visual consistency across all scene keyframes."""
        for char in storyboard.characters:
            ref_path = self._char_dir / f"{char.name.lower().replace(' ', '_')}_ref.png"
            if ref_path.exists():
                log.info("  [character] '%s' reference cached", char.name)
                char.reference_image_path = ref_path
                continue

            log.info("  [character] generating reference portrait for '%s'", char.name)
            prompt = (
                f"Professional character reference portrait, photorealistic, neutral gray background, "
                f"soft studio lighting, 16:9 aspect ratio.\n\n"
                f"CHARACTER: {char.physical_description}\n\n"
                f"Show the character in a neutral standing or seated pose, facing slightly left, "
                f"with clear visibility of face, hair, clothing, and build. "
                f"No text, no labels, no props. Clean background."
            )

            try:
                image_bytes = generate_image_png(
                    self._next_client(), settings.GEMINI_IMAGE_MODEL, prompt, "16:9")
                ref_path.write_bytes(image_bytes)
                char.reference_image_path = ref_path
                log.info("  [character] '%s' reference -> %s", char.name, ref_path.name)
            except Exception as exc:
                log.warning("  [character] failed to generate reference for '%s': %s", char.name, exc)
                # Non-fatal — we'll still use text descriptions as fallback

    def _build_character_anchor(self, script: VideoScript, scene: SceneScript) -> str:
        """Build a text block describing exactly which characters appear in this scene
        with their locked physical descriptions. This is prepended to image/video prompts
        to enforce visual consistency."""
        if not script.storyboard or not script.storyboard.characters:
            return ""

        # Find which characters are in this scene
        comp = next(
            (sc for sc in script.storyboard.scene_compositions if sc.scene_id == scene.scene_id),
            None,
        )
        if not comp or not comp.characters_present:
            return ""

        char_map = {c.name: c for c in script.storyboard.characters}
        lines = ["CHARACTERS IN THIS SCENE (use these EXACT descriptions):"]
        for name in comp.characters_present:
            char = char_map.get(name)
            if char:
                lines.append(f"  • {char.name}: {char.physical_description}")

        return "\n".join(lines)

    # ── prompt enrichment ────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _enrich_video_prompt(
        self,
        scene: SceneScript,
        style_brief: str,
        character_anchor: str = "",
        prev_narration: str = "",
        next_narration: str = "",
    ) -> str:
        """Transform a Phase 2 prompt into a Veo-optimized cinematic prompt.

        Accepts adjacent scene narrations to produce visuals that flow
        naturally from the previous scene and bridge into the next."""

        style = settings.VISUAL_STYLE_PRESETS.get(
            settings.VISUAL_STYLE,
            settings.VISUAL_STYLE_PRESETS["dark_cinematic"],
        )

        char_block = ""
        if character_anchor:
            char_block = (
                f"\n{character_anchor}\n\n"
                f"CRITICAL: Use EXACT physical descriptions above for any character. "
                f"Do NOT alter appearance, clothing, age, or features.\n"
            )

        continuity_block = ""
        if prev_narration:
            continuity_block += (
                f"\nPREVIOUS SCENE (for visual continuity — start visually near where that ended):\n"
                f'"{prev_narration}"\n'
            )
        if next_narration:
            continuity_block += (
                f"\nNEXT SCENE (visually lead INTO this — end on a frame that transitions naturally):\n"
                f'"{next_narration}"\n'
            )

        lesson = settings.is_education() and bool(scene.must_show)
        if lesson:
            style = _lesson_style(style, scene)
        medium = style.get("medium", "photorealistic cinematic film")
        if lesson:
            # No shot grammar, no anti-repeat ledger, no cross-scene bridging — see _ENRICH_LESSON_RULES.
            prompt = (
                f"RENDER MEDIUM (every frame must look like this): {medium}\n"
                f"VISUAL STYLE DNA: {style_brief}\n"
                f"Color palette: {style['color_palette']}\n"
                f"Lighting: {style['lighting']}\n"
                f"Textures: {style['texture']}\n\n"
                f"THIS SCENE TEACHES: {scene.concept}\n"
                f'NARRATION: "{scene.narration}"\n'
                f"MUST SHOW (each clearly visible and recognisable; nothing competing with them):\n"
                + "".join(f"  - {m}\n" for m in scene.must_show)
                + f'\nDRAFT PROMPT: "{scene.video_prompt}"\n\n'
                f"Rewrite as a 60-100 word prompt: OPEN with the render medium, then the MUST SHOW elements "
                f"concretely, then the visible process this narration describes, then ONE slow simple camera "
                f"move. Real science only. Output ONLY the prompt."
            )
        authenticity_line = (
            f"AUTHENTICITY (this frame must look {_PHOTOREAL_AUTHENTICITY}):\n"
            if style.get("photoreal", True) else ""
        )
        # DIVERSITY: rotate the shot grammar by scene so consecutive scenes differ structurally,
        # and hand back what earlier scenes already showed so this one cannot repeat them.
        _shot = _SHOT_GRAMMAR[(scene.scene_id or 0) % len(_SHOT_GRAMMAR)]
        _seen = [t for t in self._shot_ledger[-5:] if t]
        variety_block = (
            f"SHOT TYPE FOR THIS SCENE (compose for it): {_shot}\n"
            + (("ALREADY SHOWN IN THIS VIDEO — do NOT repeat these subjects, compositions or camera "
                "moves; this scene must look visibly DIFFERENT:\n"
                + "".join(f"  - {t}\n" for t in _seen)) if _seen else "")
        )
        if not lesson:
          prompt = (
            f"RENDER MEDIUM (every frame must look like this): {medium}\n"
            f"{authenticity_line}"
            f"VISUAL STYLE DNA: {style_brief}\n"
            f"Color palette: {style['color_palette']}\n"
            f"Lighting: {style['lighting']}\n"
            f"Lens/medium: {style['lens']}\n"
            f"Textures: {style['texture']}\n"
            f"{char_block}"
            f"{continuity_block}\n"
            f"{variety_block}"
            f"CURRENT NARRATION (visual must illustrate this PRECISELY):\n"
            f'"{scene.narration}"\n\n'
            f"DRAFT PROMPT to enhance:\n"
            f'"{scene.video_prompt}"\n\n'
            f"Rewrite as a 60-100 word Dextora prompt. Requirements:\n"
            f"- OPEN by naming the render medium above, so the style stays consistent\n"
            + ("- Bake in real-camera AUTHENTICITY (real skin/texture imperfection, motivated "
               "lighting, film grain, named lens) so it never looks like an AI/3D render\n"
               if style.get("photoreal", True) else "")
            + f"- ZERO vague mood words — describe ONLY what the camera sees\n"
            f"- Start the action with an explicit camera move; end with an ambient audio cue\n"
            f"- No real names of public figures (safety filter risk)\n"
            f"- Visual must PRECISELY match the current narration\n"
            f"- Camera movement must naturally BRIDGE from previous scene and LEAD INTO next\n"
            f"Output ONLY the rewritten prompt, nothing else."
        )

        response = self._next_client().models.generate_content(
            # The prompt this writes IS the shot. Flash was chosen here for latency, which quietly
            # made the most creative call in the pipeline the cheapest one — see GEMINI_VISUAL_MODEL.
            model=settings.GEMINI_VISUAL_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=_build_enrichment_system(style, lesson=lesson),
                temperature=0.7,
                # Thinking stays off on Flash: it used to leak its reasoning preamble ("THINKING
                # PROCESS: ...") straight into the text handed to Veo. _sanitize_enriched scrubs
                # that, but a leak here corrupts the shot itself, so this keeps the safe path.
                # Pro / 3.x models REJECT a zero budget ("only works in thinking mode") — that 400
                # silently dropped every scene to its plainer Phase 2 prompt — so they keep thinking
                # on; their thoughts come back as separate parts, not in .text.
                **({"thinking_config": types.ThinkingConfig(thinking_budget=0)}
                   if "flash" in settings.GEMINI_VISUAL_MODEL else {}),
            ),
        )
        enriched = self._sanitize_enriched(getattr(response, "text", None), scene)
        # Remember what this scene showed so later scenes are told not to repeat it.
        self._shot_ledger.append(" ".join(enriched.split())[:170])
        log.info(
            "  [enrich] scene %d: %d->%d words | shot: %s",
            scene.scene_id,
            len(scene.video_prompt.split()),
            len(enriched.split()),
            "LESSON (concept-first)" if lesson
            else _SHOT_GRAMMAR[(scene.scene_id or 0) % len(_SHOT_GRAMMAR)].split("—")[0].strip(),
        )
        return enriched

    @staticmethod
    def _sanitize_enriched(text: str | None, scene: SceneScript) -> str:
        """Defend against a polluted enrichment response.

        Even with thinking disabled, the model can occasionally prepend a
        reasoning preamble or run far over length. A valid Veo prompt is ~60-100
        words; if the output is clearly broken we drop the preamble, and as a last
        resort fall back to the clean Phase 2 video_prompt."""
        import re

        t = (text or "").strip().strip('"').strip("'")

        # Drop a leaked reasoning preamble — keep the final paragraph (the real prompt).
        if re.match(r"(?i)^\s*(think|thinking process|reasoning|here'?s|okay|the user)\b", t):
            paras = [p.strip() for p in t.split("\n\n") if p.strip()]
            if paras:
                t = paras[-1]

        # Hard length guard: anything wildly over a prompt's length is polluted.
        if not t or len(t.split()) > 160:
            log.warning(
                "  [enrich] scene %d enriched prompt unusable (%d words) — using Phase 2 prompt",
                scene.scene_id, len(t.split()),
            )
            t = scene.video_prompt

        return t

    # ── visuals via Dextora & Dextora ───────────────────────────────────────

    @timed("assets:visuals")
    def _generate_visuals(self, script: VideoScript) -> list[VisualAsset]:
        """Concurrent two-pass generation:
        Pass 1 — enrich prompt + generate Imagen keyframe for every veo scene (parallel).
        Pass 2 — generate Veo videos (parallel); blocked/failed scenes fall back to the
                  keyframe (Ken Burns in Phase 4) instead of crashing the run.

        Veo polling is I/O-bound, so a thread pool of VEO_CONCURRENCY workers turns a
        serial N×(render time) wait into roughly one clip's wall-time."""
        from concurrent.futures import ThreadPoolExecutor

        workers = max(2, settings.VEO_CONCURRENCY)
        scene_map = {s.scene_id: s for s in script.scenes}

        # ── Presenter-collage mode: Veo 3.1 ASSET reference keeps one face ────
        if self.reference_face_path and self.reference_face_path.exists():
            return self._generate_presenter_visuals(script, workers)

        # ── AUTO-SOTA: analyse the incoming script and auto-inject truth markers where a
        # scene depicts an EXACT object (molecule/reaction/periodic-table/graph/circuit/…),
        # so ANY portal script uses the deterministic engines with no manual markers.
        # HARD DOMAIN GATE (code, not a prompt): the injectors below are LLM calls, and an LLM told
        # "return null for non-science" still emits a molecule occasionally — that is how chemistry
        # lands on a UPSC Ethics video. For humanities styles we never call them at all.
        # Judge the CONTENT as well as the style: with no subject, select_style falls back to a
        # science preset, so a UPSC Ethics script would otherwise pass a style-only check.
        _topic_blob = " ".join(filter(None, [
            getattr(getattr(script, "metadata", None), "title", "") or "",
            " ".join((s.narration or "")[:220] for s in script.scenes[:12]),
        ]))
        _stem_ok = settings.allows_truth_markers(settings.VISUAL_STYLE, _topic_blob,
                                                 settings.VIDEO_SUBJECT)
        if getattr(settings, "AUTO_TRUTH_MARKERS", True) and _stem_ok:
            try:
                from pipeline import visual_director
                visual_director.plan(script.scenes,
                                     subject=(getattr(script, "visual_style_brief", "") or settings.VISUAL_STYLE))
            except Exception as exc:
                log.warning("  [visual] visual-director skipped (%s)", exc)
        elif not _stem_ok:
            # Humanities video: the director above still ran and assigned text cards — strip only
            # the SCIENCE markers that arrived with the script, never the cards. Stripping every
            # marker left these videos with nothing but Veo for every beat, which is what made
            # them look invented.
            stripped = 0
            try:
                from utils import truth_render as _TRg
                for s in script.scenes:
                    for _attr in ("image_prompt", "video_prompt"):
                        _t = getattr(s, _attr, "") or ""
                        if _TRg.has_science_marker(_t):
                            setattr(s, _attr, _TRg.strip_science_markers(_t))
                            stripped += 1
            except Exception as exc:
                log.warning("  [visual] domain-gate strip failed (%s)", exc)
            log.info("  [visual] DOMAIN GATE: '%s' is non-science — science visuals off, text "
                     "cards kept%s", settings.VIDEO_SUBJECT or settings.VISUAL_STYLE,
                     f" ({stripped} science marker(s) stripped)" if stripped else "")

        # ── TRUTH MARKERS: render EXACT scenes — molecules, reactions, graphs, periodic
        # tables, circuits, free-body diagrams — deterministically instead of Imagen/Veo,
        # so they can NEVER hallucinate. Scenes with a {{...}} marker (manual OR auto-
        # injected above) take this path; every other scene is completely unchanged.
        truth_assets: dict[int, VisualAsset] = {}
        try:
            from utils import truth_render as _TR
            for s in script.scenes:
                mtext = next((t for t in (s.image_prompt, s.video_prompt) if _TR.has_marker(t)), None)
                if not mtext and getattr(s, "truth_marker", ""):
                    mtext = s.truth_marker                         # resumed render: same diagram again
                if not mtext:
                    continue
                s.truth_marker = next(iter(re.findall(r"\{\{.*?\}\}", mtext, re.S)), mtext)
                out = _TR.render(mtext, str(self._video_dir / f"scene_{s.scene_id}_truth"),
                                 duration_ms=getattr(s, "duration_ms", None))
                if not out:
                    continue
                path, is_video = out
                s.image_prompt = _TR.strip_markers(s.image_prompt)   # marker never reaches a model
                s.video_prompt = _TR.strip_markers(s.video_prompt)
                if is_video:
                    truth_assets[s.scene_id] = VisualAsset(scene_id=s.scene_id, raw_video_path=Path(path), static=True)
                else:
                    ph = self._video_dir / f"scene_{s.scene_id}_veo.mp4"   # nonexistent → Phase 4 uses the keyframe
                    truth_assets[s.scene_id] = VisualAsset(scene_id=s.scene_id, raw_video_path=ph,
                                                           keyframe_image_path=Path(path), static=True)
                log.info("  [visual] scene %d → TRUTH engine (deterministic, static)", s.scene_id)
        except Exception as exc:
            log.warning("  [visual] truth-marker pass skipped (%s)", exc)

        # ── TEXTBOOK DIAGRAMS: a lesson's "diagram" scenes with no exact renderer become a clean, labelled,
        # animated NCERT-style diagram (utils/textbook_diagram.py) — "see it" on real footage, then
        # "understand it" on the diagram. They never reach the motion model.
        if settings.is_education() and getattr(settings, "TEXTBOOK_DIAGRAMS", True):
            # Backstop for the director: a diagram whose correctness IS ray geometry goes to the exact
            # Snell's-law renderer, never the image model (it drew water→air bending TOWARD the normal).
            try:
                from utils import truth_render as _TRx
                for s in script.scenes:
                    if s.visual_kind != "diagram" or s.scene_id in truth_assets:
                        continue
                    mk = _ray_marker(" ".join([s.concept, *s.must_show]))
                    if not mk:
                        continue
                    out = _TRx.render(mk, str(self._video_dir / f"scene_{s.scene_id}_truth"),
                                      duration_ms=getattr(s, "duration_ms", None))
                    if out and out[1]:
                        s.truth_marker = mk
                        truth_assets[s.scene_id] = VisualAsset(scene_id=s.scene_id, raw_video_path=Path(out[0]),
                                                               static=True)
                        log.info("  [visual] scene %d → %s (exact ray geometry)", s.scene_id, mk)
            except Exception as exc:
                log.warning("  [visual] ray-diagram backstop skipped (%s)", exc)
            tb = [s for s in script.scenes if s.visual_kind == "diagram" and s.scene_id not in truth_assets
                  and s.must_show]
            if tb:
                with ThreadPoolExecutor(max_workers=3) as ex:
                    for sid, asset in ex.map(self._textbook_asset, tb):
                        if asset is not None:
                            truth_assets[sid] = asset
                log.info("  [visual] %d/%d lesson diagram scenes → textbook engine",
                         sum(1 for s in tb if s.scene_id in truth_assets), len(tb))

        veo_scenes = [s for s in script.scenes
                      if s.engine_type == "veo_cinematic" and s.scene_id not in truth_assets]
        veo_scene_ids = [s.scene_id for s in veo_scenes]

        enriched_map: dict[int, str] = {}
        self._enriched_map = enriched_map           # the final review re-renders a scene from the same prompt
        keyframe_map: dict[int, Path | None] = {}   # None for direct (text-to-video) scenes

        # ── Pass 1: enrich (always) + keyframe (skip for direct scenes) ──────
        def _prep(scene: SceneScript) -> tuple[int, str, Path | None]:
            idx = veo_scene_ids.index(scene.scene_id)
            prev_n = scene_map[veo_scene_ids[idx - 1]].narration if idx > 0 else ""
            next_n = scene_map[veo_scene_ids[idx + 1]].narration if idx + 1 < len(veo_scene_ids) else ""
            anchor = self._build_character_anchor(script, scene)
            try:
                enriched = self._enrich_video_prompt(scene, script.visual_style_brief, anchor, prev_n, next_n)
            except Exception as exc:
                # Enrichment (Gemini text) rate-limited/failed — fall back to the clean
                # Phase 2 video_prompt instead of crashing the whole job.
                log.warning("  [enrich] scene %d failed (%s) — using Phase 2 prompt", scene.scene_id, _root_cause(exc))
                enriched = _strip_person_names(scene.video_prompt)   # fallback bypasses the LLM's name rule
            if scene.veo_mode == "direct" and not settings.SKIP_VEO:
                return scene.scene_id, enriched, None   # text-to-video → no keyframe needed
            try:
                kf = self._gen_keyframe_image(scene, enriched, anchor)
                # a scene whose clip is already rendered keeps its keyframe: re-gating it on a resume only
                # redrew start frames that no clip would use (the final review judges the clip itself)
                if settings.is_education() and scene.must_show and \
                        not (self._video_dir / f"scene_{scene.scene_id}_veo.mp4").exists():
                    kf = self._lesson_keyframe_gate(scene, enriched, anchor, kf)
            except Exception as exc:
                # Imagen blocked/failed — render a fallback slide so the scene is still
                # covered and the video completes (never crash the whole run on one scene).
                log.warning("  [visual/dextora] scene %d keyframe failed (%s) — fallback slide", scene.scene_id, _root_cause(exc))
                kf = self._make_fallback_slide(scene)
            return scene.scene_id, enriched, kf

        # Our own GPU renders a scene from ITS keyframe alone (the next scene's keyframe only matters to Veo's
        # optional last-frame mode), so a scene's render can start the moment its keyframe passes its gate,
        # instead of the GPU idling until every keyframe is done. Same inputs, same seed → the same clips.
        overlap = (settings.MOTION_ENGINE == "selfhost" and not settings.SKIP_VEO
                   and not settings.VEO_LAST_FRAME)
        if not overlap:
            log.info("  [visual] Pass 1 – enrich+keyframe for %d scenes (%d workers)", len(veo_scenes), workers)
            with ThreadPoolExecutor(max_workers=workers) as ex:
                for sid, enriched, kf in ex.map(_prep, veo_scenes):
                    enriched_map[sid] = enriched
                    keyframe_map[sid] = kf

        # ── FAST MODE: skip Veo, every scene is its keyframe + Ken Burns ─────
        if settings.SKIP_VEO:
            log.info("  [visual] FAST MODE (SKIP_VEO) – %d scenes use keyframe + Ken Burns, no Dextora render", len(veo_scenes))
            veo_assets: dict[int, VisualAsset] = {}
            for scene in veo_scenes:
                sid = scene.scene_id
                kf = keyframe_map.get(sid) or self._make_fallback_slide(scene)
                # nonexistent path → Phase 4 Ken-Burns animates the keyframe
                veo_path = self._video_dir / f"scene_{sid}_veo.mp4"
                veo_assets[sid] = VisualAsset(scene_id=sid, raw_video_path=veo_path, keyframe_image_path=kf)
            anim_assets = {}
            anim_scenes = [s for s in script.scenes
                           if s.engine_type == "code_animator" and s.scene_id not in truth_assets]
            for scene in anim_scenes:
                kf = self._make_fallback_slide(scene)
                veo_path = self._video_dir / f"scene_{scene.scene_id}_veo.mp4"
                anim_assets[scene.scene_id] = VisualAsset(
                    scene_id=scene.scene_id, raw_video_path=veo_path, keyframe_image_path=kf)
            assets: list[VisualAsset] = []
            for scene in script.scenes:
                assets.append(truth_assets.get(scene.scene_id)
                              or veo_assets.get(scene.scene_id) or anim_assets[scene.scene_id])
            return self._final_review(script, assets)

        # ── Pass 2: Veo clips (parallel, with graceful fallback) ─────────────
        def _veo(scene: SceneScript) -> VisualAsset:
            sid = scene.scene_id
            idx = veo_scene_ids.index(sid)
            next_kf = keyframe_map.get(veo_scene_ids[idx + 1]) if idx + 1 < len(veo_scene_ids) else None
            kf = keyframe_map.get(sid)   # None → Veo text-to-video (direct mode)
            try:
                veo_path = self._gen_veo(scene, enriched_map[sid], kf, next_kf)
            except Exception as exc:
                log.exception(
                    "  [visual/dextora] scene %d (%s) failed (%s) — falling back to keyframe card",
                    sid, scene.veo_mode, exc,
                )
                # Direct scenes have no keyframe to Ken-Burns; make a text card so the
                # scene is still covered. Keyframe-mode scenes already have their slide.
                if kf is None:
                    kf = self._make_fallback_slide(scene)
                veo_path = self._video_dir / f"scene_{sid}_veo.mp4"  # nonexistent → Phase 4 fallback
            return VisualAsset(scene_id=sid, raw_video_path=veo_path, keyframe_image_path=kf)

        # Self-hosted motion: one clip per GPU at a time, so don't flood the box's queue.
        motion_workers = (max(1, settings.MOTION_CONCURRENCY)
                          if settings.MOTION_ENGINE == "selfhost" else workers)
        if overlap:
            from concurrent.futures import as_completed
            log.info("  [visual] Pass 1 + 2 – enrich+keyframe (%d workers) feeding the Dextora render "
                     "(%d workers, engine=%s) for %d scenes", workers, motion_workers, settings.MOTION_ENGINE,
                     len(veo_scenes))
            with ThreadPoolExecutor(max_workers=workers) as prep_ex, \
                    ThreadPoolExecutor(max_workers=motion_workers) as ex:
                preps = {prep_ex.submit(_prep, s): s for s in veo_scenes}
                renders = []
                for f in as_completed(preps):
                    sid, enriched, kf = f.result()
                    enriched_map[sid] = enriched          # set before its render is submitted
                    keyframe_map[sid] = kf
                    renders.append(ex.submit(_veo, preps[f]))
                veo_assets = {a.scene_id: a for a in (r.result() for r in renders)}
        else:
            log.info("  [visual] Pass 2 – Dextora render for %d scenes (%d workers, engine=%s)",
                     len(veo_scenes), motion_workers, settings.MOTION_ENGINE)
            with ThreadPoolExecutor(max_workers=motion_workers) as ex:
                veo_assets = {a.scene_id: a for a in ex.map(_veo, veo_scenes)}

        # Visibility: a Veo failure silently degrades a scene to a still Ken-Burns frame.
        # If many scenes fail, the whole video becomes a "slideshow" — make that LOUD so it
        # is never shipped unnoticed (the usual cause is a bad VEO_MODEL, quota, or blocks).
        _fail = [sid for sid, a in veo_assets.items()
                 if not (a.raw_video_path and a.raw_video_path.exists())]
        if _fail:
            lvl = log.error if len(_fail) >= max(1, len(veo_assets) // 2) else log.warning
            lvl("  [visual] ⚠ %d/%d scenes got NO Veo motion (still Ken-Burns) — scenes %s. "
                "Video is %s. Check VEO_MODEL, Veo quota, and safety blocks.",
                len(_fail), len(veo_assets), _fail,
                "MOSTLY A SLIDESHOW" if len(_fail) >= max(1, len(veo_assets) // 2) else "partly stills")
        else:
            log.info("  [visual] all %d scenes animated with Veo motion ✓", len(veo_assets))

        # ── code_animator scenes → deterministic motion-graphics cards ───────────
        # The old LLM-writes-HTML → headless-browser animator rendered BLANK (near-black)
        # frames, so it is disabled. Any scene still flagged code_animator (writer-chosen,
        # or a director fallback) now renders a clean, on-brand motion-graphics card in
        # ~seconds — never a blank screen, never a 3-minute browser recording.
        anim_assets: dict[int, VisualAsset] = {}
        anim_scenes = [s for s in script.scenes
                       if s.engine_type == "code_animator" and s.scene_id not in truth_assets]
        for scene in anim_scenes:
            try:
                anim_assets[scene.scene_id] = self._mg_card_asset(scene)
            except Exception as exc:
                log.warning("  [motion-gfx] scene %d card failed (%s) — Veo fallback",
                            scene.scene_id, exc)
                anim_assets[scene.scene_id] = self._veo_fallback_asset(scene, script)

        # ── reassemble in original scene order (truth scenes take priority) ──────
        assets: list[VisualAsset] = []
        for scene in script.scenes:
            if scene.scene_id in truth_assets:
                assets.append(truth_assets[scene.scene_id])
            elif scene.scene_id in veo_assets:
                assets.append(veo_assets[scene.scene_id])
            else:
                assets.append(anim_assets[scene.scene_id])
        return self._final_review(script, assets)

    # ── final scene review: look at what will actually be shown, repair, else fall back ──────────────────────
    def _final_review(self, script: VideoScript, assets: list[VisualAsset]) -> list[VisualAsset]:
        """Every scene's finished visual is reviewed frame by frame against its narration (utils/scene_review);
        a confirmed defect is repaired (re-rendered with a new seed; the second repair also redraws the keyframe /
        the diagram); a scene still failing after two repairs falls back to its approved still, or to a clean
        text card. Exact deterministic diagrams are correct by construction and are not re-judged."""
        if os.getenv("FINAL_SCENE_REVIEW", "true").lower() != "true":
            return assets
        from concurrent.futures import ThreadPoolExecutor
        from utils import scene_review as SR
        by_id = {s.scene_id: s for s in script.scenes}
        out = list(assets)
        audience = "Indian students and competitive-exam aspirants"
        report: dict[str, dict] = {}

        def src_of(a: VisualAsset) -> Path | None:
            if a.raw_video_path and a.raw_video_path.exists():
                return a.raw_video_path
            return a.keyframe_image_path if a.keyframe_image_path and a.keyframe_image_path.exists() else None

        def reviewable(a: VisualAsset) -> bool:
            src = src_of(a)
            exact = a.static and not (a.raw_video_path and a.raw_video_path.name.endswith("_textbook.mp4"))
            return src is not None and not exact

        def judge(a: VisualAsset):
            sc = by_id[a.scene_id]
            try:
                return a.scene_id, SR.review(self._next_client(), settings.TEXTBOOK_POINT_MODEL,
                                             settings.GEMINI_REASONING_MODEL, src_of(a), sc.narration,
                                             sc.concept or "", audience)
            except Exception as exc:
                log.error("  [final-review] scene %d could NOT be reviewed (%s) — kept unchecked", a.scene_id,
                          _root_cause(exc))
                report.setdefault(str(a.scene_id), {})["unchecked"] = str(exc)[:200]
                return a.scene_id, ([], [])

        todo = {a.scene_id for a in out if reviewable(a)}
        for rnd in range(3):
            with ThreadPoolExecutor(max_workers=4) as ex:
                results = dict(ex.map(judge, [a for a in out if a.scene_id in todo]))
            bad = {sid: kept for sid, (kept, dropped) in results.items() if kept}
            for sid, (kept, dropped) in results.items():
                r = report.setdefault(str(sid), {})
                r.setdefault("rounds", []).append({"confirmed": kept, "dropped": dropped})
                for d in dropped:
                    log.info("  [final-review] scene %d: not confirmed, dropped — %s", sid, d[:120])
            if not bad:
                break
            for i, a in enumerate(out):
                if a.scene_id not in bad:
                    continue
                sc = by_id[a.scene_id]
                log.warning("  [final-review] scene %d: %s", a.scene_id, bad[a.scene_id][0][:160])
                if rnd < 2:
                    out[i] = self._repair_visual(script, sc, a, rnd)
                    report[str(a.scene_id)]["repaired"] = rnd + 1
                else:
                    out[i] = self._fallback_visual(sc, a, audience)
                    report[str(a.scene_id)]["fallback"] = out[i].keyframe_image_path.name if out[i].keyframe_image_path else "card"
            todo = set(bad) if rnd < 1 else {sid for sid in bad if "fallback" not in report.get(str(sid), {})}
        (settings.OUTPUT_DIR / "final_review.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
        fb = sorted(int(k) for k, v in report.items() if "fallback" in v)
        log.info("  [final-review] %d scenes reviewed; repaired %s; fallbacks %s",
                 sum(1 for a in assets if reviewable(a)),
                 sorted(int(k) for k, v in report.items() if "repaired" in v) or "none", fb or "none")
        return out

    def _repair_visual(self, script: VideoScript, scene: SceneScript, a: VisualAsset, rnd: int) -> VisualAsset:
        sid = scene.scene_id
        rej = self._video_dir / "rejected"
        rej.mkdir(exist_ok=True)

        def shelve(*paths):
            for f in paths:
                if f and Path(f).exists():
                    Path(f).replace(rej / f"r{rnd + 1}_{Path(f).name}")
        try:
            if a.raw_video_path and a.raw_video_path.name.endswith("_textbook.mp4"):
                shelve(a.raw_video_path, self._video_dir / f"scene_{sid}_diagram.png",
                       *self._video_dir.glob(f"scene_{sid}_diagram_try*.png"))
                _, new = self._textbook_asset(scene)
                return new or self._fallback_visual(scene, a, "Indian students and competitive-exam aspirants")
            if a.raw_video_path and a.raw_video_path.name.endswith("_veo.mp4") and a.raw_video_path.exists():
                shelve(a.raw_video_path, *self._video_dir.glob(f"scene_{sid}_clip*.mp4"))
                enriched = (getattr(self, "_enriched_map", {}) or {}).get(sid) or scene.video_prompt
                kf = a.keyframe_image_path
                if rnd >= 1 and kf is not None:            # the second repair also redraws the start frame
                    shelve(kf)
                    anchor = self._build_character_anchor(script, scene)
                    kf = self._gen_keyframe_image(scene, enriched, anchor)
                    if settings.is_education() and scene.must_show:
                        kf = self._lesson_keyframe_gate(scene, enriched, anchor, kf)
                self._seed_offset = 7919 * (rnd + 1)       # a repair never re-draws the same take
                try:
                    path = self._gen_veo(scene, enriched, kf, None)
                finally:
                    self._seed_offset = 0
                return VisualAsset(scene_id=sid, raw_video_path=path, keyframe_image_path=kf)
        except Exception as exc:
            log.warning("  [final-review] scene %d repair failed (%s)", sid, _root_cause(exc))
        return self._fallback_visual(scene, a, "Indian students and competitive-exam aspirants")

    def _fallback_visual(self, scene: SceneScript, a: VisualAsset, audience: str) -> VisualAsset:
        """The approved still (slow camera move in Phase 4) if it passes the same review; else a clean text card."""
        from utils import scene_review as SR
        sid = scene.scene_id
        none = self._video_dir / f"scene_{sid}_still.mp4"         # never created: Phase 4 animates the keyframe
        kf = a.keyframe_image_path
        if kf and kf.exists() and not (a.raw_video_path and a.raw_video_path.name.endswith("_textbook.mp4")):
            try:
                kept, _ = SR.review(self._next_client(), settings.TEXTBOOK_POINT_MODEL,
                                    settings.GEMINI_REASONING_MODEL, kf, scene.narration, scene.concept or "", audience)
                if not kept:
                    log.info("  [final-review] scene %d → its approved still", sid)
                    return VisualAsset(scene_id=sid, raw_video_path=none, keyframe_image_path=kf)
            except Exception as exc:
                log.warning("  [final-review] scene %d still could not be reviewed (%s)", sid, _root_cause(exc))
        log.info("  [final-review] scene %d → clean text card", sid)
        return VisualAsset(scene_id=sid, raw_video_path=none, keyframe_image_path=self._make_fallback_slide(scene))

    @staticmethod
    def _active_style() -> dict:
        """The active VISUAL_STYLE preset (falls back to dark_cinematic)."""
        return settings.VISUAL_STYLE_PRESETS.get(
            settings.VISUAL_STYLE, settings.VISUAL_STYLE_PRESETS["dark_cinematic"]
        )

    def _mg_card_asset(self, scene: SceneScript) -> VisualAsset:
        """Render a code_animator scene as a clean deterministic motion-graphics card
        (Pillow → ffmpeg, ~seconds) instead of the removed blank-screen browser animator.
        Picks a template from the scene's content: a bulleted brief → a bullet card, an
        'A vs B' brief → a comparison, otherwise a definition card. Never blank."""
        import re as _re

        from utils import motion_graphics as MG
        dur = getattr(scene, "duration_ms", None) or 8000
        secs = max(4.0, min(30.0, dur / 1000.0))
        dest = str(self._video_dir / f"scene_{scene.scene_id}_mg.mp4")
        narr = (scene.narration or "").strip()
        brief = (scene.video_prompt or "").strip()
        title = (getattr(scene, "overlay_text", "") or "").strip() or " ".join(narr.split()[:6]) or "Key idea"
        title = title[:42]
        source = brief if len(brief) > 20 else narr

        out = None
        # a "X vs Y" beat → comparison card
        vs = _re.search(r"\b(.{2,26}?)\s+(?:vs\.?|versus)\s+(.{2,26})\b", source, _re.IGNORECASE)
        sents = [s.strip() for s in _re.split(r"(?<=[.!?])\s+", narr) if s.strip()]
        if vs:
            a, b = vs.group(1).strip(" .,"), vs.group(2).strip(" .,")
            half = len(sents) // 2 or 1
            out = MG.render_compare(
                [(a.upper()[:18], " ".join(sents[:half])[:120] or a),
                 (b.upper()[:18], " ".join(sents[half:])[:120] or b)],
                dest, seconds=secs, header=title)
        elif len(sents) >= 3:                    # several short beats → a bullet card
            bullets = [s[:90] for s in sents[:4]]
            out = MG.render_bullets(title, bullets, dest, seconds=secs)
        if not out:                              # default → a definition card
            body = " ".join(sents[:2])[:200] or narr[:200] or title
            out = MG.render_definition(title, body, dest, seconds=secs)
        if out:
            log.info("  [motion-gfx] scene %d → deterministic card ✓", scene.scene_id)
            return VisualAsset(scene_id=scene.scene_id, raw_video_path=Path(out), static=True)
        raise RuntimeError("motion-graphics card returned no output")

    def _veo_fallback_asset(self, scene: SceneScript, script: VideoScript) -> VisualAsset:
        """Run one scene through the full Veo path (enrich → keyframe → Veo) with all
        the usual fallbacks. Used when the code_animator path fails for a scene."""
        anchor = self._build_character_anchor(script, scene)
        try:
            enriched = self._enrich_video_prompt(scene, script.visual_style_brief, anchor)
        except Exception as exc:
            log.warning("  [animator→veo] scene %d enrich failed (%s) — using Phase 2 prompt", scene.scene_id, exc)
            enriched = _strip_person_names(scene.video_prompt)   # fallback bypasses the LLM's name rule
        try:
            keyframe = self._gen_keyframe_image(scene, enriched, anchor)
        except Exception as exc:
            log.warning("  [animator→veo] scene %d keyframe failed (%s) — fallback slide", scene.scene_id, exc)
            keyframe = self._make_fallback_slide(scene)
        try:
            veo_path = self._gen_veo(scene, enriched, keyframe, None)
        except Exception as exc:
            log.warning("  [animator→veo] scene %d Veo failed (%s) — Ken Burns keyframe", scene.scene_id, exc)
            veo_path = self._video_dir / f"scene_{scene.scene_id}_veo.mp4"  # nonexistent → Phase 4 fallback
        return VisualAsset(scene_id=scene.scene_id, raw_video_path=veo_path, keyframe_image_path=keyframe)

    @retry(
        # Many keyframes fire at once across parallel jobs → Imagen rate-limits (429
        # ClientError). Retry hard with JITTERED backoff so the herd spreads out and
        # transient limits recover, instead of mass-falling-back to slides.
        # (A real safety block raises ImagenBlockedError, which is NOT retried.)
        stop=stop_after_attempt(3),
        wait=wait_random_exponential(multiplier=2, min=4, max=120),
        retry=retry_if_not_exception_type(ImagenBlockedError),
    )
    def _textbook_asset(self, scene: SceneScript) -> tuple[int, VisualAsset | None]:
        """Draw → check → point → animate one labelled textbook diagram. None on failure (the scene then
        falls back to the normal keyframe → motion path, so a diagram failure never loses a scene)."""
        from utils import textbook_diagram as TD
        sid = scene.scene_id
        dest = self._video_dir / f"scene_{sid}_textbook.mp4"
        img = self._video_dir / f"scene_{sid}_diagram.png"
        tkey = self._scene_key(scene)
        if self._fresh(dest, tkey, min_secs=(scene.duration_ms or 0) / 1000.0):
            return sid, VisualAsset(scene_id=sid, raw_video_path=dest, keyframe_image_path=img, static=True)
        if img.exists() and not self._fresh(img, tkey):
            pass                                             # a drawing made for other content was set aside
        try:
            prompt = TD.DRAW_PROMPT.format(concept=scene.concept or scene.narration,
                                           parts="; ".join(scene.must_show))
            # a drawing already checked on an earlier run is reused — a label / heading fix redraws only the labels
            best = (1.0, img) if img.exists() and _valid_png(img) else None
            clean = best is not None                         # a drawing checked on an earlier run
            for attempt in range(0 if best else 3):
                png = generate_image_png(self._next_client(), settings.GEMINI_IMAGE_MODEL, prompt, "16:9")
                img.write_bytes(png)
                if not _valid_png(img):
                    continue
                score, missing, unrelated, text = self._lesson_relevance(img, scene)
                keep = self._video_dir / f"scene_{sid}_diagram_try{attempt}.png"
                shutil.copy(img, keep)
                if not unrelated and not text and (not clean or best is None or score > best[0]):
                    best, clean = (score, keep), True          # only a try with nothing wrong can be used
                if not missing and not unrelated and not text:
                    break
                log.warning("  [textbook] scene %d try %d: missing %s%s%s", sid, attempt + 1, missing or "—",
                            " + unrelated" if unrelated else "", " + text" if text else "")
                prompt += (" It MUST clearly show: " + "; ".join(missing) + "." if missing else "") \
                    + (" Remove every letter, number and label." if text else "") \
                    + (" Show only the parts listed." if unrelated else "")
            if best is None or not clean:
                # every try showed something wrong (a map of the wrong country, empty boxes, garbled text): the
                # scene takes the normal illustrated path instead of shipping a wrong diagram
                log.warning("  [textbook] scene %d: no drawing passed — normal visual path instead", sid)
                img.unlink(missing_ok=True)
                return sid, None
            if best[1] != img:
                shutil.copy(best[1], img)
            labels = [l for l in (scene.labels or []) if l.strip()] or \
                TD.derive_labels(self._next_client(), settings.TEXTBOOK_POINT_MODEL,
                                 scene.concept or scene.narration, scene.must_show)
            scene.labels = labels                                  # saved with the script → stable on resume
            points = TD.locate(self._next_client(), settings.TEXTBOOK_POINT_MODEL, img.read_bytes(), labels)
            if not points:
                return sid, None
            from pipeline.phase4_editor import _pretty_math
            heading = _pretty_math(scene.overlay_text) if scene.overlay_text else ""
            secs = max(4.0, (scene.duration_ms or 6000) / 1000.0 + 1.0)
            out = TD.render(img, points, dest, secs, heading=heading)
            if not out:
                return sid, None
            self._stamp(dest, tkey)
            self._stamp(img, tkey)
            log.info("  [textbook] scene %d: diagram with %d/%d labels (%s)", sid, len(points), len(labels),
                     ", ".join(points))
            return sid, VisualAsset(scene_id=sid, raw_video_path=dest, keyframe_image_path=img, static=True)
        except Exception as exc:
            log.warning("  [textbook] scene %d failed (%s) — normal motion path instead", sid, _root_cause(exc))
            return sid, None

    def _lesson_relevance(self, img: Path, scene: SceneScript) -> tuple[float, list[str], bool, bool]:
        """Vision check: does this keyframe SHOW the lesson? → (score 0-1, missing elements, unrelated
        subject present). Nothing checked relevance before — a frame of wrinkled hands passed as a
        Daniell-cell scene and the GPU spent minutes animating it."""
        items = list(scene.must_show)
        resp = self._next_client().models.generate_content(
            model=settings.GEMINI_SCRIPT_MODEL,
            contents=[types.Part.from_bytes(data=img.read_bytes(), mime_type="image/png"),
                      f"This frame must illustrate a science lesson.\nConcept: {scene.concept}\n"
                      f"For EACH element below, is it clearly visible and recognisable in the image?\n"
                      + "".join(f"{i}. {m}\n" for i, m in enumerate(items))
                      + "Also: does a prominent subject appear that is NOT part of this lesson (people, "
                        "hands, faces, an analogy's objects, lab glassware or equipment this concept does not use, "
                        "unrelated scenery or decoration)? Count as unrelated too: a MAP of the wrong place (the "
                        "lesson is about India but the map shows Russia, Europe or an invented landmass), a "
                        "building, landmark, flag or symbol of the wrong country (a domed US-Capitol-style building "
                        "for India's Parliament), and empty placeholder boxes or blank panels. And is ANY "
                        "text visible — letters, digits, words, scale numbers, dial or button labels, "
                        "printed markings — even small or garbled?"],
            config=types.GenerateContentConfig(
                response_mime_type="application/json", temperature=0,
                **({"thinking_config": types.ThinkingConfig(thinking_budget=0)}
                   if "flash" in settings.GEMINI_SCRIPT_MODEL else {}),
                response_schema={"type": "object", "properties": {
                    "visible": {"type": "array", "items": {"type": "boolean"}},
                    "unrelated_subject": {"type": "boolean"}, "text_visible": {"type": "boolean"}},
                    "required": ["visible", "unrelated_subject", "text_visible"]}))
        r = json.loads(resp.text)
        vis = (list(r.get("visible") or []) + [False] * len(items))[:len(items)]
        missing = [m for m, ok in zip(items, vis) if not ok]
        # text on an instrument passed the old check and the motion model then animated it into garble
        # ("OFF", "200", "ROOR" on a chemistry reel's multimeter)
        text = bool(r.get("text_visible"))
        score = (sum(vis) / max(1, len(items)) - (0.5 if r.get("unrelated_subject") else 0.0)
                 - (0.4 if text else 0.0))
        return score, missing, bool(r.get("unrelated_subject")), text

    def _lesson_keyframe_gate(self, scene: SceneScript, enriched: str, anchor: str, kf: Path) -> Path:
        """Keep a lesson keyframe only if it shows its MUST SHOW elements. Up to 2 regenerations, each
        naming exactly what was missing / what to remove; the best-scoring attempt wins either way."""
        best = None
        prompt = enriched
        for attempt in range(3):
            try:
                score, missing, unrelated, text = self._lesson_relevance(kf, scene)
            except Exception as exc:
                log.debug("lesson QA unavailable (%s) — keeping scene %d keyframe", exc, scene.scene_id)
                return kf
            keep = self._video_dir / f"scene_{scene.scene_id}_kf_try{attempt}.png"
            shutil.copy(kf, keep)
            if best is None or score > best[0]:
                best = (score, keep)
            if not missing and not unrelated and not text:
                log.info("  [lesson-qa] scene %d keyframe shows all %d must-show elements", scene.scene_id,
                         len(scene.must_show))
                break
            log.warning("  [lesson-qa] scene %d try %d: missing %s%s%s", scene.scene_id, attempt + 1,
                        missing or "—", " + unrelated subject" if unrelated else "",
                        " + visible text" if text else "")
            if attempt == 2:
                break
            prompt = (enriched + "\n\nCORRECTION — the image MUST clearly show: " + "; ".join(scene.must_show)
                      + (". It was MISSING: " + "; ".join(missing) if missing else "")
                      + (". REMOVE any people, hands, faces, analogy objects or unrelated scenery." if unrelated else "")
                      + (". REMOVE ALL text: no letters, digits, scale numbers, dial or button labels or "
                         "printed markings anywhere — instruments have blank faces with only a needle."
                         if text else "")
                      + " Show the real science only.")
            kf.unlink(missing_ok=True)
            kf = self._gen_keyframe_image(scene, prompt, anchor)
        shutil.copy(best[1], kf)
        return kf

    def _gen_keyframe_image(self, scene: SceneScript, enriched_prompt: str, character_anchor: str = "") -> Path:
        dest = self._video_dir / f"scene_{scene.scene_id}_keyframe.png"
        if self._fresh(dest, self._scene_key(scene)):
            log.info("  [visual/dextora] scene %d keyframe cached", scene.scene_id)
            return dest

        # Lead with the render medium so Imagen locks the style for this keyframe;
        # the keyframe is Veo's start image, so getting the style right here anchors
        # the whole clip. For illustrated/non-photoreal styles, bookend the prompt
        # with the medium + texture + a hard "not 3D/photoreal" clause — Imagen's
        # default 3D-render prior otherwise leaks in on some scenes.
        style = self._active_style()
        if settings.is_education():
            style = _lesson_style(style, scene)
        medium = style.get("medium", "")
        medium_line = f"RENDER STYLE: {medium}\n\n" if medium else ""
        body = (
            f"{character_anchor}\n\nSCENE VISUAL:\n{enriched_prompt}"
            if character_anchor else enriched_prompt
        )
        full_prompt = f"{medium_line}{body}"
        if medium and not style.get("photoreal", True):
            texture = style.get("texture", "")
            neg = style.get("negative_extra", "")
            enforce = f"\n\nThe ENTIRE image MUST be rendered as: {medium}."
            if texture:
                enforce += f" Surface treatment: {texture}."
            if neg:
                enforce += f" Absolutely NOT: {neg}."
            full_prompt += enforce
        elif style.get("photoreal", True):
            # Photoreal keyframe: push real-camera authenticity so Imagen's default
            # glossy/over-smoothed prior doesn't produce the tell-tale "AI look".
            full_prompt += f"\n\nAUTHENTICITY (mandatory): {_PHOTOREAL_AUTHENTICITY}."

        # NO-TEXT GUARD (the #1 source of "hallucinated garbage"): image models garble
        # any words/letters/numbers they try to draw. Every real on-screen formula, label
        # and caption is added LATER as a crisp overlay ([[ ]]) or subtitle — so forbid the
        # AI from drawing text entirely. Styles where text is intrinsic (whiteboard equations,
        # infographic map labels) opt out with allow_text=True.
        if not style.get("allow_text", False):
            full_prompt += NO_TEXT_RULE

        log.info("  [visual/dextora] scene %d generating keyframe…", scene.scene_id)
        client = self._next_client()
        try:
            image_bytes = generate_image_png(
                client, settings.GEMINI_IMAGE_MODEL, full_prompt, "16:9")
        except ImageGenBlocked:
            # Safety filter — deterministic, do not retry; caller makes a fallback slide.
            raise ImagenBlockedError(
                f"Image model returned no image for scene {scene.scene_id} "
                f"(safety filter). Prompt: {full_prompt[:200]}"
            )
        except Exception as exc:
            if _is_spend_cap_error(exc):
                self._quarantine_client(client)
            raise
        dest.write_bytes(image_bytes)
        # VALIDATE before anyone downstream trusts this file. A truncated/empty payload used to be
        # written happily, and Phase 4 then died on it with
        #   "scene_N_keyframe.png: Invalid data found when processing input"
        # which killed the scene's image->video fallback AND its hand-overlay. Better to raise here,
        # where @retry can get a fresh image, than to hand a corrupt file forward.
        if not _valid_png(dest):
            try:
                dest.unlink()
            except Exception:
                pass
            raise RuntimeError(
                f"Image model returned a corrupt/undecodable PNG for scene {scene.scene_id} "
                f"({len(image_bytes)} bytes) — discarded"
            )
        self._stamp(dest, self._scene_key(scene))
        return dest

    @staticmethod
    def _load_font(size: int, devanagari: bool = False):
        """Best-available TrueType font (Devanagari-capable when needed)."""
        from PIL import ImageFont
        latin = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
        deva = [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        ]
        for path in (deva + latin) if devanagari else latin:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
        return ImageFont.load_default()

    def _make_fallback_slide(self, scene: SceneScript) -> Path:
        """When Imagen blocks/fails, render the scene's NARRATION as a clean text card
        (not a blank gradient) so the scene always has meaningful, on-topic visual that
        matches the audio. Guarantees the video never shows 'audio but nothing on screen'."""
        from PIL import Image, ImageDraw

        dest = self._video_dir / f"scene_{scene.scene_id}_keyframe.png"
        W, H = 1920, 1080
        img = Image.new("RGB", (W, H), (10, 14, 28))
        try:
            draw = ImageDraw.Draw(img)
            for y in range(H):  # subtle vertical gradient
                shade = int(10 + 22 * (y / H))
                draw.line([(0, y), (W, y)], fill=(shade, shade + 4, shade + 14))
            draw.rectangle([60, 60, W - 60, H - 60], outline=(70, 90, 140), width=3)

            text = (scene.narration or "").strip()
            is_deva = any("ऀ" <= ch <= "ॿ" for ch in text)
            font = self._load_font(64, devanagari=is_deva)

            # word-wrap to fit within the inner margin
            max_w = W - 360
            words, lines, cur = text.split(), [], ""
            for w in words:
                trial = f"{cur} {w}".strip()
                if draw.textlength(trial, font=font) <= max_w:
                    cur = trial
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            lines = lines[:6] or [" "]

            line_h = int(font.size * 1.4)
            total_h = line_h * len(lines)
            y = (H - total_h) // 2
            for ln in lines:
                w = draw.textlength(ln, font=font)
                x = (W - w) // 2
                draw.text((x + 2, y + 2), ln, font=font, fill=(0, 0, 0))      # shadow
                draw.text((x, y), ln, font=font, fill=(235, 233, 245))         # text
                y += line_h
        except Exception as exc:
            # never let the last-resort slide raise — fall back to a plain solid card
            log.exception("  [visual] fallback slide render degraded (%s) — plain card", exc)
            img = Image.new("RGB", (W, H), (10, 14, 28))

        img.save(str(dest))
        log.info("  [visual/dextora] scene %d -> text-card fallback", scene.scene_id)
        return dest

    # @retry(
    #     # Veo was the ONE model call with neither retry nor pacing: its caller catches any
    #     # exception and drops the scene to a still keyframe, so a single transient 429 silently
    #     # cost that scene its motion. Imagen already retries hard for exactly this reason
    #     # (see _gen_keyframe_image) — mirror it, with jittered backoff so parallel scenes spread
    #     # out instead of re-colliding. A real RAI block raises VeoBlockedError: that is
    #     # deterministic for a given prompt, so it is NOT retried and still falls back at once.
    #     stop=stop_after_attempt(6),
    #     wait=wait_random_exponential(multiplier=2, min=4, max=120),
    #     retry=retry_if_not_exception_type(VeoBlockedError),
    # )
    def _gen_veo(
        self,
        scene: SceneScript,
        enriched_prompt: str,
        keyframe_path: Path | None,
        next_keyframe_path: Path | None = None,
    ) -> Path:
        # keyframe_path is None for veo_mode="direct" scenes → Veo text-to-video.
        dest = self._video_dir / f"scene_{scene.scene_id}_veo.mp4"
        vkey = self._key(self._scene_key(scene), str(keyframe_path.name if keyframe_path else ""))
        if self._fresh(dest, vkey, min_secs=(scene.duration_ms or 0) / 1000.0):
            log.info("  [visual/dextora] scene %d cached", scene.scene_id)
            return dest
        for old in self._video_dir.glob(f"scene_{scene.scene_id}_clip*.mp4"):     # its parts belong to the old take
            self._fresh(old, vkey)

        audio_secs = (scene.duration_ms or 8000) / 1000.0
        n_clips = max(1, math.ceil(audio_secs / 8))

        log.info(
            "  [visual/dextora] scene %d – %d clip(s) for %.1fs, prompt: %s…",
            scene.scene_id, n_clips, audio_secs, enriched_prompt[:120],
        )

        clips: list[Path] = []
        # CONTINUE the shot across clips. Veo caps a clip at ~8s, so a long scene needs several —
        # and every one used to start from this same keyframe, so the footage snapped back to the
        # identical opening picture every 8s and read as the video looping. Varying the camera
        # WORDING cannot fix that: in image-to-video the start image decides the first frame. So
        # each clip now begins on the previous clip's last frame, giving one continuous take.
        start_img = keyframe_path
        # Bind each 8s beat to the line actually spoken over it (see _split_narration): varying only
        # the camera gave one idea from N angles while the narration moved on.
        beats = _split_narration(scene.narration or "", n_clips)
        for i in range(n_clips):
            # Only the final clip of the scene uses last_frame to bridge into next scene
            use_last_frame = (i == n_clips - 1)
            beat = beats[i] if i < len(beats) else ""
            base = enriched_prompt
            lesson = settings.is_education()
            if beat and lesson:
                # ONE shot per clip in a lesson. The two-beat split forced "a DIFFERENT specific image"
                # at 4 s — with no concrete subject for beat B the model drew whatever it liked.
                base = (f"{enriched_prompt}\n\nThis clip illustrates EXACTLY the line spoken over it: "
                        f"\"{beat}\" — show that, on the SAME subject, in one continuous shot.")
            elif beat:
                # TWO BEATS PER 8s CLIP: a new visual every ~4s without halving duration_seconds.
                # Halving would double the chained last-frame handoffs (each clip is generated FROM
                # the previous clip's final frame), and that degradation compounds — the end of a
                # scene would look visibly worse than its start. Instead one 8s generation carries
                # two shots, each bound to the half of the narration actually spoken over it.
                halves = _split_two(beat)
                if halves[1]:
                    base = (
                        f"{enriched_prompt}\n\nTHIS 8-SECOND CLIP CONTAINS TWO DISTINCT VISUAL BEATS. "
                        f"The shot MUST CHANGE at the midpoint (~4s) — a decisive switch of subject, "
                        f"scale or angle, NOT a slow drift:\n"
                        f"  BEAT A (0–4s), spoken over it: \"{halves[0]}\" — show exactly what this line says.\n"
                        f"  BEAT B (4–8s), spoken over it: \"{halves[1]}\" — show a DIFFERENT specific image "
                        f"for this line; do not continue beat A's framing or subject."
                    )
                    log.info("  [visual/dextora] scene %d clip %d: A=%s… | B=%s…",
                             scene.scene_id, i, halves[0][:38], halves[1][:38])
                else:
                    base = (
                        f"{enriched_prompt}\n\nThis clip must illustrate EXACTLY the line spoken over "
                        f"it: \"{beat}\" — show precisely what THAT line describes."
                    )
                    log.info("  [visual/dextora] scene %d clip %d beat → %s…",
                             scene.scene_id, i, beat[:70])
            # Vary camera perspective per clip so multi-clip scenes don't repeat footage.
            clip_prompt = _vary_clip_prompt(base, i) if n_clips > 1 else base
            # Self-hosted motion is paid per generated frame, and the old fixed 8 s clip was trimmed to
            # the narration anyway: render this clip's real share (+1 s for the crossfade), ≥5 s for H3.
            clip_secs = min(8.0, max(5.0, audio_secs - i * 8 + 1.0))
            clip = self._fetch_veo_clip(
                scene, clip_prompt, start_img, i,
                next_keyframe_path if use_last_frame else None,
                seconds=clip_secs,
            )
            self._stamp(clip, vkey)
            clips.append(clip)
            if not use_last_frame:
                from utils.ffmpeg_helpers import extract_last_frame   # imported here, as elsewhere
                nxt = self._video_dir / f"scene_{scene.scene_id}_clip{i}_tail.png"
                start_img = extract_last_frame(clip, nxt) or keyframe_path
                if start_img is keyframe_path:
                    log.warning("  [visual/dextora] scene %d clip %d: no tail frame — next clip "
                                "restarts from the keyframe", scene.scene_id, i)

        if len(clips) == 1:
            clips[0].rename(dest)
        else:
            self._concat_clips(clips, dest)
            for c in clips:
                c.unlink(missing_ok=True)
        self._stamp(dest, vkey)

        log.info("  [visual/dextora] scene %d -> %s", scene.scene_id, dest.name)
        return dest

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=10, max=60),
        retry=retry_if_not_exception_type(VeoBlockedError),
    )
    def _fetch_veo_clip(
        self,
        scene: SceneScript,
        prompt: str,
        keyframe_path: Path | None,
        clip_idx: int,
        next_keyframe_path: Path | None = None,
        seconds: float = 8.0,
    ) -> Path:
        dest = self._video_dir / f"scene_{scene.scene_id}_clip{clip_idx}.mp4"
        if dest.exists():
            return dest

        # One key for this clip's whole lifecycle (generate → poll → download):
        # the operation handle is bound to the key/project that created it.
        client = self._next_client()

        # keyframe_path None → text-to-video (direct mode); else image-to-video.
        start_image = (
            types.Image(image_bytes=keyframe_path.read_bytes(), mime_type="image/png")
            if keyframe_path else None
        )

        # last_frame (first+last-frame interpolation) gives perfect scene-to-scene
        # handoff, BUT it is Veo's slow/expensive path (10x+ render time). It is
        # OFF by default; the xfade dissolve in Phase 4 + prompt-level continuity
        # already produce smooth transitions. Enable via VEO_LAST_FRAME=true only
        # if you need frame-exact handoffs and accept the render-time cost.
        last_frame = None
        if settings.VEO_LAST_FRAME and next_keyframe_path and next_keyframe_path.exists():
            last_frame = types.Image(
                image_bytes=next_keyframe_path.read_bytes(), mime_type="image/png"
            )

        # Style-aware negatives: each style declares exactly what to push Veo AWAY
        # from (e.g. Ghibli negates 3D/photoreal; academic 3D negates photoreal but
        # NOT "3D render"). Keeps the animation from drifting off the keyframe style.
        style = self._active_style()
        if settings.is_education():
            style = _lesson_style(style, scene)
        medium = style.get("medium", "")
        negatives = (
            # "text overlay" only ever meant "do not overlay a caption". It never covered a LABEL
            # PAINTED ON AN OBJECT — which is how "Cp", "Et", "So" and "OPK" ended up written
            # across the atoms in real renders. Name every form of it.
            "text overlay, watermark, logo, any text, letters, words, numbers, labels on objects, "
            "chemical symbols, element symbols, formulas, equations, captions, signage, "
            "handwriting, gibberish text, garbled letters, fake writing, "
            "blurry, low quality, pixelated, "
            "compression artifacts, static frame, no motion, handheld shake, "
            "jump cut, duplicate frames, distorted proportions, "
            # anti-slop — the AI 'cheap / uncanny' tells that make Veo look bad
            "warped faces, morphing, melting, flickering, wobbling, jittering, "
            "extra limbs, extra fingers, deformed hands, uncanny motion, "
            "generic stock-footage look, plastic 3D render, oversaturated, "
            "cheap CGI, floaty physics, inconsistent lighting, ghosting, seams"
        )
        if style.get("negative_extra"):
            negatives += ", " + style["negative_extra"]

        # NOTE: generate_audio is NOT supported on AI Studio (Developer API) keys —
        # only on Vertex/Enterprise. We omit it; Veo's audio track is discarded in
        # Phase 4 (normalize_clip uses -an) since we supply our own narration + BGM.
        veo_config = types.GenerateVideosConfig(
            aspect_ratio="16:9",
            duration_seconds=8,
            number_of_videos=1,
            negative_prompt=negatives,
            last_frame=last_frame,  # None unless VEO_LAST_FRAME enabled
        )

        # Lead the Veo prompt with the render medium so the style holds.
        medium_prefix = f"{medium}. " if medium else ""
        if start_image is not None:
            # image-to-video: animate the keyframe, preserve its exact style
            veo_prompt = (
                f"{medium_prefix}Smooth camera movement animating this scene while keeping "
                f"the exact visual style of the source image. "
                f"Add subtle environmental motion (particles, haze, gentle drift). "
                + prompt
            ) if not settings.is_education() else (
                f"{medium_prefix}Animate exactly the process described, keeping every object of the "
                f"source image recognisable and fully in frame, with one slow, simple camera move. "
                f"No haze, fog or decorative particles. "
                # only where there IS lab equipment: the motion model has no negative prompt, so naming
                # glassware in every lesson prompt made it DRAW glassware (flasks appeared over an ENSO map)
                + ("Glassware and instruments stay plain and unmarked — never add printed scales, graduations "
                   "or numbers. " if re.search(r"\b(flask|beaker|test.?tube|burette|pipette|glassware|apparatus|"
                                               r"thermometer|measuring cylinder|instrument|meter)\b", prompt, re.I)
                   else "") + prompt
            )
        else:
            # direct text-to-video: no source frame — describe the living moment directly
            veo_prompt = (
                f"{medium_prefix}Cinematic footage with natural, dynamic motion true to the moment. "
                + prompt
            )

        # THE SAME no-text rule the keyframe gets. This was missing here entirely: the guard lived
        # only in _gen_keyframe_image, and a comment elsewhere in this file even asserts "Veo
        # renders no text" — it does. Veo takes a clean keyframe and paints labels onto it as it
        # animates ("Cp", "Et", "So", "OPK" across the atoms in real renders), and in
        # text-to-video mode there is no keyframe to be clean in the first place. A negative
        # ("text overlay") is far weaker than an instruction, and did not cover a label drawn ON
        # an object. Every real label is added later as a crisp overlay or subtitle.
        if not style.get("allow_text", False):
            veo_prompt += NO_TEXT_RULE

        # Self-hosted motion (under test): the SAME prompt + negatives + start frame go to our GPU
        # box instead of Veo, so the benchmark compares models, not prompts.
        if settings.MOTION_ENGINE == "selfhost":
            # Some style mediums carry a parenthetical list of EXAMPLE subjects ("a lens and its rays, a
            # mass on a spring, …"). Veo reads it as examples; H3 draws them — an EMI clip cut to a lens
            # and a spring at its 4 s beat change. Drop such lists (3+ items) from what H3 sees.
            h3_prompt = (veo_prompt.replace(medium, re.sub(r"\s*\([^()]*,[^()]*,[^()]*\)", "", medium), 1)
                         if medium else veo_prompt)
            try:
                return self._fetch_selfhost_clip(scene, clip_idx, h3_prompt, negatives, keyframe_path, dest,
                                                 seconds=seconds)
            except SelfHostMotionError as exc:
                if not settings.MOTION_FALLBACK_TO_VEO:
                    raise
                log.warning("  [motion] %s — falling back to Veo for this clip", exc)

        t_submit = time.time()
        # A style may pin a higher-tier Veo model (e.g. editorial_collage → Veo Standard for the
        # premium collage look). Falls back to the global VEO_MODEL for every other style.
        _veo_model = style.get("veo_model") or settings.VEO_MODEL
        gen_kwargs = {"model": _veo_model, "prompt": veo_prompt, "config": veo_config}
        if start_image is not None:
            gen_kwargs["image"] = start_image   # omit entirely for text-to-video
        try:
            operation = client.models.generate_videos(**gen_kwargs)
        except Exception as exc:
            # Resilience: a stale/deprecated VEO_MODEL (e.g. veo-3.0, shut down) 404s.
            # Fall FORWARD to the known-good model so the whole video never silently
            # degrades to a still-image slideshow because of one config line.
            if _is_bad_model_error(exc) and gen_kwargs["model"] != _VEO_SAFE_MODEL:
                log.warning("  [dextora] VEO_MODEL '%s' rejected (%s) — falling forward to %s",
                            gen_kwargs["model"], exc, _VEO_SAFE_MODEL)
                gen_kwargs["model"] = _VEO_SAFE_MODEL
                operation = client.models.generate_videos(**gen_kwargs)
            else:
                raise

        # Poll up to ~10 min, logging progress at INFO so a slow job is visible.
        max_polls = 120
        for attempt in range(max_polls):
            operation = client.operations.get(operation)
            if operation.done:
                break
            if attempt and attempt % 6 == 0:  # every ~30s
                log.info(
                    "  [dextora] scene %d clip %d still rendering (%.0fs elapsed)",
                    scene.scene_id, clip_idx, time.time() - t_submit,
                )
            time.sleep(5)
        else:
            raise TimeoutError(
                f"Veo timed out for scene {scene.scene_id} clip {clip_idx} "
                f"after {time.time() - t_submit:.0f}s"
            )

        if operation.error:
            raise RuntimeError(f"Veo error scene {scene.scene_id} clip {clip_idx}: {operation.error}")
        if not (operation.response and operation.response.generated_videos):
            resp = operation.response
            reasons = getattr(resp, "rai_media_filtered_reasons", None) if resp else None
            count = getattr(resp, "rai_media_filtered_count", None) if resp else None
            raise VeoBlockedError(
                f"Veo returned no video for scene {scene.scene_id} clip {clip_idx} "
                f"(safety filter). filtered_count={count} reasons={reasons}"
            )

        video_bytes = client.files.download(file=operation.response.generated_videos[0])
        dest.write_bytes(video_bytes)
        log.info(
            "  [dextora] scene %d clip %d done in %.0fs (%d bytes)",
            scene.scene_id, clip_idx, time.time() - t_submit, len(video_bytes),
        )
        _write_clip_sidecar(dest, engine="veo", model=gen_kwargs["model"], prompt=veo_prompt,
                            negative=negatives, start_image=keyframe_path, scene_id=scene.scene_id,
                            clip_idx=clip_idx, render_sec=time.time() - t_submit)
        return dest

    def _fetch_selfhost_clip(self, scene: SceneScript, clip_idx: int, prompt: str, negatives: str,
                             start_image: Path | None, dest: Path, seconds: float = 8.0) -> Path:
        """One clip from the GPU motion service (motion_service/, LTX-2.5) — the Veo replacement."""
        from utils.motion_client import MotionServiceError, render_clip
        tries = 3
        for k in range(tries):
            log.info("  [motion] scene %d clip %d → %s (%s)%s", scene.scene_id, clip_idx,
                     settings.MOTION_SERVICE_URL, settings.MOTION_MODE, f" take {k + 1}" if k else "")
            try:
                meta = render_clip(settings.MOTION_SERVICE_URL, prompt=prompt, negative=negatives,
                                   image=start_image, dest=dest, seconds=seconds, mode=settings.MOTION_MODE,
                                   width=settings.MOTION_WIDTH, height=settings.MOTION_HEIGHT,
                                   timeout=settings.MOTION_TIMEOUT_SEC,
                                   seed=42 + 1009 * k + getattr(self, "_seed_offset", 0))
            except MotionServiceError as exc:
                raise SelfHostMotionError(f"scene {scene.scene_id} clip {clip_idx}: {exc}") from exc
            log.info("  [motion] scene %d clip %d done: GPU %.0fs, wall %.0fs", scene.scene_id, clip_idx,
                     meta["render_sec"], meta["wall_sec"])
            why = self._clip_drift(scene, start_image, dest) if start_image is not None else ""
            if not why:
                break
            log.warning("  [motion] scene %d clip %d take %d REJECTED — %s", scene.scene_id, clip_idx, k + 1, why[:140])
            rej = dest.with_name(f"{dest.stem}_rejected{k}.mp4")
            dest.replace(rej)
        else:
            # no clean take: the scene shows its approved keyframe (Phase 4 animates the still) instead
            raise SelfHostMotionError(f"scene {scene.scene_id} clip {clip_idx}: no take without invented objects")
        _write_clip_sidecar(dest, engine="selfhost", model=f"{meta['model']}/{meta['mode']}",
                            prompt=prompt, negative=negatives, start_image=start_image,
                            scene_id=scene.scene_id, clip_idx=clip_idx, render_sec=meta["render_sec"])
        return dest

    def _clip_drift(self, scene: SceneScript, start_image: Path, clip: Path) -> str:
        """The motion model sometimes INVENTS things the keyframe never had (lab flasks grew over an ENSO map,
        cued by a word in its prompt) or turns the subject into something else. The approved keyframe + three
        frames of the clip + the narration → "" if the clip only animates what was there, else what went wrong."""
        import json as _json
        import subprocess
        import time
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(clip)], capture_output=True, text=True).stdout or 5)
        parts = [types.Part.from_bytes(data=start_image.read_bytes(), mime_type="image/png")]
        for f in (0.35, 0.65, 0.95):
            jpg = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{dur * f:.2f}", "-i", str(clip), "-frames:v", "1",
                                  "-vf", "scale=768:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                                 capture_output=True).stdout
            if jpg:
                parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
        ask = (f"The first image is the approved start frame of a lesson clip; the others are frames from the "
               f"animated clip. The narration over it: \"{scene.narration}\".\n"
               "Reject the clip ONLY if the animation clearly ADDED a prominent object, person, creature or text "
               "that is not in the start frame AND does not belong to this narration (e.g. lab glassware appearing "
               "over a map), or turned the main subject into something different. Camera moves, the start frame's "
               "own objects moving, and arrows/clouds/water that the narration describes are fine. "
               "JSON {\"ok\": true|false, \"problem\": \"...\"}")
        for k in range(4):
            try:
                resp = self._next_client().models.generate_content(
                    model=settings.TEXTBOOK_POINT_MODEL, contents=parts + [ask],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
                r = _json.loads(resp.text)
                r = r[0] if isinstance(r, list) and r else r
                return "" if (not isinstance(r, dict) or r.get("ok", True)) else (r.get("problem") or "invented content")
            except Exception as exc:
                log.warning("  [motion] drift check retry (%s)", str(exc)[:90])
                time.sleep(4 * 2 ** k)
        log.error("  [motion] scene %d: drift check could not run — clip kept UNCHECKED", scene.scene_id)
        return ""

    # ── presenter-collage (Veo 3.1 face reference) ───────────────────────────

    def _generate_presenter_visuals(self, script: VideoScript, workers: int) -> list[VisualAsset]:
        """Every scene → a Veo 3.1 clip with the presenter's face as an ASSET
        reference, in the editorial paper-collage style. The presenter's likeness
        is preserved across scenes; real on-screen typography is added later by
        Phase 4's overlay (Veo can't spell, so we don't rely on its text)."""
        from concurrent.futures import ThreadPoolExecutor
        from utils.ffmpeg_helpers import overlay_image_on_video
        from PIL import Image
        import io
        # Resolve reference image(s): a directory → up to 3 images of the SAME person
        # (Veo 3.1 supports up to 3 ASSET refs → stronger identity), else a single file.
        p = self.reference_face_path
        if p.is_dir():
            ref_files = sorted(f for f in p.iterdir()
                               if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))[:3]
        else:
            ref_files = [p]
        face_blobs: list[bytes] = []
        for f in ref_files:
            try:
                im = Image.open(f).convert("RGB")
                buf = io.BytesIO(); im.save(buf, format="PNG"); face_blobs.append(buf.getvalue())
            except Exception as exc:
                log.warning("  [presenter] skipping bad reference %s (%s)", f.name, exc)
        if not face_blobs:
            face_blobs = [p.read_bytes()]
        log.info("  [presenter] using %d reference image(s)", len(face_blobs))
        # Use the ACTIVE motion-graphics style so presenter mode works with any
        # template (editorial_collage / neon_cyber / vintage_print / bold_minimal).
        style = self._active_style()
        if not style.get("medium"):
            style = settings.VISUAL_STYLE_PRESETS.get("editorial_collage", {})
        medium = style.get("medium", "paper-collage editorial motion graphics")
        log.info("  [presenter] style=%s", settings.VISUAL_STYLE)
        log.info("  [presenter] collage mode – %d scenes, face=%s (Veo 3.1 ASSET ref)",
                 len(script.scenes), self.reference_face_path.name)

        # Punchy 2-4 word headlines. (Veo DOES render text — it painted labels onto atoms until
        # NO_TEXT_RULE was applied to its prompt too — so we forbid it there and overlay
        # correct typography here.)
        headlines = self._punchy_headlines(script)
        # Concrete per-scene visual brief + emotion so each clip ILLUSTRATES its line
        # and the character's expression/gesture MATCHES the feeling of what's said.
        briefs = self._scene_visual_briefs(script)

        def _one(scene: SceneScript) -> VisualAsset:
            sid = scene.scene_id
            dest = self._video_dir / f"scene_{sid}_presenter.mp4"
            try:
                clip = self._video_dir / f"scene_{sid}_presenter_raw.mp4"
                b = briefs.get(sid, {})
                self._gen_presenter_clip(scene, face_blobs, style, clip,
                                         b.get("v", ""), b.get("e", ""))
                # Burn a correct, bold editorial headline over the clip.
                hl = headlines.get(sid, "")
                if hl:
                    try:
                        png = self._render_editorial_headline(hl, sid)
                        overlay_image_on_video(clip, png, dest)
                    except Exception as exc:
                        log.warning("  [presenter] scene %d headline overlay failed (%s)", sid, exc)
                        import shutil; shutil.copy2(clip, dest)
                else:
                    import shutil; shutil.copy2(clip, dest)
                return VisualAsset(scene_id=sid, raw_video_path=dest, keyframe_image_path=None)
            except Exception as exc:
                log.warning("  [presenter] scene %d failed (%s) — fallback slide", sid, exc)
                kf = self._make_fallback_slide(scene)
                ghost = self._video_dir / f"scene_{sid}_presenter.mp4"  # nonexistent → Phase 4 Ken-Burns
                return VisualAsset(scene_id=sid, raw_video_path=ghost, keyframe_image_path=kf)

        with ThreadPoolExecutor(max_workers=workers) as ex:
            assets = {a.scene_id: a for a in ex.map(_one, script.scenes)}
        return [assets[s.scene_id] for s in script.scenes]

    def _punchy_headlines(self, script: VideoScript) -> dict[int, str]:
        """One bold 2-4 word UPPERCASE headline per scene for the editorial overlay."""
        lines = "\n".join(f"{s.scene_id}: {s.narration}" for s in script.scenes)
        prompt = (
            "For each numbered scene below, write ONE punchy headline of EXACTLY 2 or 3 words, "
            "UPPERCASE, that captures its core idea (editorial motion-graphics style, like a magazine "
            "cover hook). Never more than 3 words. Return ONLY 'N: HEADLINE' per line.\n\n" + lines
        )
        out: dict[int, str] = {}
        try:
            resp = self._next_client().models.generate_content(
                model=settings.GEMINI_SCRIPT_MODEL, contents=prompt)
            for line in resp.text.strip().splitlines():
                if ":" in line:
                    h, _, b = line.partition(":")
                    try:
                        out[int(h.strip())] = b.strip().strip('"').upper()[:24]
                    except ValueError:
                        pass
        except Exception as exc:
            log.warning("  [presenter] headline generation failed (%s) — using keywords", exc)
        # Fallback: first 2 words of the narration
        for s in script.scenes:
            out.setdefault(s.scene_id, " ".join(s.narration.split()[:2]).upper())
        return out

    def _scene_visual_briefs(self, script: VideoScript) -> dict[int, dict]:
        """Per scene: a concrete VISUAL brief (literal objects to depict) + an EMOTION
        (facial expression / gesture) that matches the feeling of the line — so the
        character is expressive and the visuals follow the script. Returns
        {scene_id: {"v": visual, "e": emotion}}."""
        lines = "\n".join(f"{s.scene_id}: {s.narration}" for s in script.scenes)
        prompt = (
            "For each numbered scene narration below give TWO things separated by ' | ':\n"
            "(1) VISUAL: 3-5 concrete, literal visual elements that directly illustrate the line "
            "(objects, actions, settings — not mood words);\n"
            "(2) EMOTION: one short phrase for the speaker's facial expression + gesture that matches "
            "the feeling (e.g. 'warm confident smile, open hands', 'determined, fist raised', "
            "'excited, eyes wide, leaning in').\n"
            "Do NOT include any person's name, brand, company or place name — only generic concepts. "
            "Return ONLY 'N: <visual> | <emotion>' per line.\n\n" + lines
        )
        out: dict[int, dict] = {}
        try:
            resp = self._next_client().models.generate_content(
                model=settings.GEMINI_SCRIPT_MODEL, contents=prompt)
            for line in resp.text.strip().splitlines():
                if ":" in line:
                    h, _, body = line.partition(":")
                    try:
                        sid = int(h.strip())
                    except ValueError:
                        continue
                    v, _, e = body.partition("|")
                    out[sid] = {"v": v.strip(), "e": e.strip()}
            log.info("  [presenter] visual+emotion briefs for %d/%d scenes", len(out), len(script.scenes))
        except Exception as exc:
            log.warning("  [presenter] brief generation failed (%s) — using safe generic", exc)
        # Safe fallback — never raw narration (it may contain real names/brands → Veo block)
        for s in script.scenes:
            out.setdefault(s.scene_id, {"v": "professional figure and relevant objects illustrating the topic",
                                        "e": "confident, warm expression"})
        return out

    def _render_editorial_headline(self, text: str, scene_id: int) -> Path:
        """Full-frame RGBA PNG: bold uppercase headline with electric-yellow highlight
        blocks behind charcoal words, top band, the WHOLE group rotated once — editorial
        stamp look. Sits in the top ~third so it clears the presenter and bottom captions."""
        from PIL import Image, ImageDraw
        W, H = 1920, 1080
        pad, gap = 12, 8
        max_w = int(W * 0.42)   # title occupies at most ~40% width → never dominates
        # Stacked editorial look: one word per line (max 3), like a magazine cover.
        # Always narrow → fits; auto-shrink below is a safety net for long words.
        lines = text.split()[:3]

        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

        def _measure(size):
            f = self._overlay_font(size)
            s = []
            for ln in lines:
                bb = probe.textbbox((0, 0), ln, font=f)
                s.append((ln, bb, bb[2] - bb[0], bb[3] - bb[1]))
            return f, s

        # smaller, refined title (was oversized + dominating the frame)
        size = 72
        font, sized = _measure(size)
        while max(tw for _, _, tw, _ in sized) + 2 * pad > max_w and size > 30:
            size -= 4
            font, sized = _measure(size)

        block_w = max(tw for _, _, tw, _ in sized) + 2 * pad
        block_h = sum(th + 2 * pad for _, _, _, th in sized) + gap * (len(sized) - 1)

        group = Image.new("RGBA", (block_w, block_h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(group)
        y = 0
        for ln, bb, tw, th in sized:
            gd.rounded_rectangle([0, y, tw + 2 * pad, y + th + 2 * pad], radius=10,
                                 fill=(247, 224, 23, 255))                        # electric yellow
            gd.text((pad - bb[0], y + pad - bb[1]), ln, font=font, fill=(20, 20, 20, 255))  # charcoal
            y += th + 2 * pad + gap
        # Alternate placement + tilt per scene so the title isn't always in the same
        # spot — keeps the sequence visually diverse. All kept in the top band, clear
        # of the centered presenter and the bottom captions.
        gw, gh = group.size
        # Corners only → center stays clear for the presenter; alternate per scene.
        spots = [
            (70, 70, -3),                        # top-left
            (W - gw - 70, 70, 3),                # top-right
            (70, H - gh - 230, -2),              # lower-left (above captions)
            (W - gw - 70, H - gh - 230, 3),      # lower-right (above captions)
        ]
        x, y, tilt = spots[(scene_id - 1) % len(spots)]
        group = group.rotate(tilt - (-3), expand=True, resample=Image.BICUBIC)  # net extra tilt
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        img.alpha_composite(group, (max(0, x), max(0, y)))
        dest = self._video_dir / f"scene_{scene_id}_headline.png"
        img.save(str(dest))
        return dest

    @staticmethod
    def _overlay_font(size: int):
        from PIL import ImageFont
        for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                  "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
        return ImageFont.load_default()

    @retry(stop=stop_after_attempt(3), wait=wait_random_exponential(multiplier=2, min=4, max=60),
           retry=retry_if_not_exception_type(VeoBlockedError))
    def _gen_presenter_clip(self, scene: SceneScript, face_blobs: list[bytes], style: dict,
                            dest: Path, visual_brief: str = "", emotion: str = "") -> Path:
        if dest.exists():
            return dest
        client = self._next_client()
        refs = [types.VideoGenerationReferenceImage(
                    image=types.Image(image_bytes=b, mime_type="image/png"), reference_type="ASSET")
                for b in face_blobs[:3]]
        # Pull the look from the ACTIVE style so presenter mode works with any
        # template (editorial collage / neon / vintage / minimal).
        medium = style.get("medium", "paper-collage editorial motion graphics")
        palette = style.get("color_palette", "")
        texture = style.get("texture", "")
        movement = style.get("movement", "")
        # The visual brief makes the clip ILLUSTRATE this exact line (props/imagery).
        # Never fall back to raw narration: it can contain a real name → Veo blocks it.
        illustrate = visual_brief.strip() or "professional figure and relevant objects illustrating the topic"
        feeling = emotion.strip() or "confident, warm, engaging expression"
        prompt = (
            f"{medium}. "
            f"The single large central figure IS the EXACT SAME PERSON from the reference images — "
            f"preserve their precise face, gender, hair, and likeness identically; never replace them "
            f"with a different person, never change their gender, never invent a new face. "
            f"That same person is the clear focal point in the centre/foreground — big, face fully visible, "
            f"facing the camera, recognizable, well-lit, never small or turned away. "
            f"EXPRESSION & GESTURE (must vividly match the line's feeling): {feeling}. "
            f"Lively, expressive body language and natural hand gestures — energetic, not stiff. "
            f"Around them, cut-out PROPS/SETTING that illustrate this line: {illustrate} "
            f"(props only — do not turn these into other people). "
            + (f"Colour palette: {palette}. " if palette else "")
            + (f"Texture: {texture}. " if texture else "")
            + (f"Motion: {movement}. " if movement else "")
            + f"Show ONLY this one person — no other people, no extra faces. "
            f"CRITICAL: render NO text, NO words, NO letters, NO captions, NO typography anywhere in the "
            f"frame — keep clean empty space in a top corner for a title to be added later."
        )
        log.info("  [presenter] scene %d rendering (Veo 3.1)…", scene.scene_id)
        t = time.time()
        op = client.models.generate_videos(
            model=settings.VEO_REFERENCE_MODEL, prompt=prompt,
            config=types.GenerateVideosConfig(
                aspect_ratio="16:9", number_of_videos=1, reference_images=refs),
        )
        for attempt in range(120):
            op = client.operations.get(op)
            if op.done:
                break
            if attempt and attempt % 6 == 0:
                log.info("  [presenter] scene %d still rendering (%.0fs)", scene.scene_id, time.time() - t)
            time.sleep(5)
        else:
            raise TimeoutError(f"Veo 3.1 timed out for scene {scene.scene_id}")
        if op.error:
            raise RuntimeError(f"Veo 3.1 error scene {scene.scene_id}: {op.error}")
        if not (op.response and op.response.generated_videos):
            raise VeoBlockedError(f"Veo 3.1 returned no video for scene {scene.scene_id} (safety filter)")
        client.files.download(file=op.response.generated_videos[0].video)
        op.response.generated_videos[0].video.save(str(dest))
        log.info("  [presenter] scene %d done in %.0fs", scene.scene_id, time.time() - t)
        return dest

    def _concat_clips(self, clips: list[Path], dest: Path) -> None:
        from utils.ffmpeg_helpers import run_ffmpeg
        list_file = dest.parent / f"_concat_{dest.stem}.txt"
        list_file.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in clips),
            encoding="utf-8",
        )
        run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(list_file),
             "-c:v", "copy", "-an", str(dest)],
            desc=f"concat {len(clips)} clips for scene",
        )
        list_file.unlink(missing_ok=True)

    # ── bilingual EN+HI ──────────────────────────────────────────────────────

    def _translate_to_hinglish(self, script: "VideoScript") -> dict[int, str]:
        lines = "\n".join(f"{s.scene_id}: {s.narration}" for s in script.scenes)
        prompt = (
            "Translate each numbered scene narration below to natural Hinglish — a conversational "
            "mix of Hindi and English as spoken by young urban Indians, written entirely in Roman "
            "(English) script (no Devanagari). Keep educational accuracy and tone identical. "
            "Example style: 'Yeh concept bahut interesting hai, let's understand it step by step'. "
            "Return ONLY the translations, one per line, in the exact format: 'N: <hinglish text>'\n\n"
            + lines
        )
        try:
            resp = self._next_client().models.generate_content(
                model=settings.GEMINI_SCRIPT_MODEL, contents=prompt
            )
            result: dict[int, str] = {}
            for line in resp.text.strip().split("\n"):
                if ":" in line:
                    head, _, body = line.partition(":")
                    try:
                        result[int(head.strip())] = body.strip()
                    except ValueError:
                        pass
            log.info("  [bilingual] translated %d/%d scenes to Hinglish", len(result), len(script.scenes))
            return result
        except Exception as exc:
            log.warning("  [bilingual] translation failed (%s) — using English as fallback", exc)
            return {}

    def _gen_audio_scene_lang(self, scene_id: int, text: str, dest: Path, voice: str, tone: str) -> "AudioAsset":
        from schemas.models import AudioAsset
        akey = self._key(text, voice, tone)
        if self._fresh(dest, akey):
            log.info("  [audio] scene %d cached (%s)", scene_id, dest.name)
            return AudioAsset(scene_id=scene_id, path=dest, duration_ms=self._wav_duration_ms(dest))
        try:
            self._tts(text, dest, voice=voice, tone=tone)
            self._stamp(dest, akey)
        except Exception as exc:
            log.warning("  [audio] scene %d TTS failed (%s); plain retry", scene_id, _root_cause(exc))
            try:
                self._tts(text, dest, voice=voice, plain=True)
                self._stamp(dest, akey)
            except Exception as exc2:
                secs = max(2.0, len(text.split()) / 2.6)
                log.warning("  [audio] scene %d unrecoverable (%s); silence %.1fs", scene_id, _root_cause(exc2), secs)
                self._write_silence(dest, secs)
        return AudioAsset(scene_id=scene_id, path=dest, duration_ms=self._wav_duration_ms(dest))

    def _check_narration(self, items: list, *, label: str = "audio-en") -> None:
        """Narration gate (utils/narration_check): each English scene's voice must SAY its line. A mismatch (a
        stale cached file, a skipped or garbled sentence) is regenerated once and re-checked. items: (scene_id,
        text, dest, voice, tone)."""
        if os.getenv("NARRATION_CHECK", "true").lower() != "true":
            return
        from utils import narration_check as NC
        bad_final = []
        for sid, text, dest, voice, tone in items:
            if not dest.exists() or self._is_silent_wav(dest):
                continue
            try:
                ov = NC.overlap(dest, text)
            except Exception as exc:
                log.warning("  [%s] scene %d narration check unavailable (%s)", label, sid, _root_cause(exc))
                continue
            if ov >= NC.MIN_OVERLAP:
                continue
            log.warning("  [%s] scene %d: the voice does not say its line (%.0f%% of words) — regenerating",
                        label, sid, ov * 100)
            stale = dest.parent / "stale"
            stale.mkdir(exist_ok=True)
            dest.replace(stale / dest.name)
            dest.with_name(dest.name + ".key").unlink(missing_ok=True)
            try:
                self._tts(text, dest, voice=voice, tone=tone)
                self._stamp(dest, self._key(text, voice, tone))
                ov = NC.overlap(dest, text)
            except Exception as exc:
                log.warning("  [%s] scene %d regeneration failed (%s)", label, sid, _root_cause(exc))
                ov = 0.0
            if ov < NC.MIN_OVERLAP:
                bad_final.append(sid)
        if bad_final:
            log.error("  [%s] scenes %s still do not match their lines after regeneration", label, bad_final)

    def _heal_silent_scenes(self, items: list, *, label: str = "audio") -> int:
        """Self-healing TTS: after the first pass, find every scene whose WAV is
        silent (the 429 fallback) and regenerate it across cooldown rounds until
        none remain. Returns how many were still silent at the end.

        items: list of (scene_id, text, dest_path, voice, tone)."""
        for rnd in range(1, settings.TTS_HEAL_ROUNDS + 1):
            bad = [it for it in items if self._is_silent_wav(it[2])]
            if not bad:
                return 0
            log.warning("  [%s] healing round %d/%d — %d silent scene(s): %s",
                        label, rnd, settings.TTS_HEAL_ROUNDS, len(bad), [it[0] for it in bad])
            time.sleep(settings.TTS_HEAL_COOLDOWN_SEC)   # let the quota window reset
            for sid, text, dest, voice, tone in bad:
                try:
                    dest.unlink(missing_ok=True)
                except Exception:
                    pass
                try:
                    self._tts(text, dest, voice=voice, tone=tone)
                    self._stamp(dest, self._key(text, voice, tone))
                    log.info("  [%s] scene %d healed (round %d)", label, sid, rnd)
                except Exception:
                    try:
                        self._tts(text, dest, voice=voice, plain=True)
                        self._stamp(dest, self._key(text, voice, tone))
                        log.info("  [%s] scene %d healed plain (round %d)", label, sid, rnd)
                    except Exception as exc:
                        log.warning("  [%s] scene %d still failing (%s)", label, sid, _root_cause(exc))
        # Last resort: any scene still silent gets proportional silence so the
        # subtitle timing stays correct and the render completes.
        still = [it for it in items if self._is_silent_wav(it[2])]
        for sid, text, dest, voice, tone in still:
            secs = max(2.0, len(text.split()) / 2.6)
            self._write_silence(dest, secs)
        if still:
            log.warning("  [%s] %d scene(s) unrecoverable after %d rounds — silence written: %s",
                        label, len(still), settings.TTS_HEAL_ROUNDS, [it[0] for it in still])
        return len(still)

    def run_bilingual(self, script: "VideoScript") -> tuple["AssetBundle", "AssetBundle"]:
        from concurrent.futures import ThreadPoolExecutor
        from schemas.models import AssetBundle
        log.info("Phase 3 (bilingual EN+Hinglish) – %d scenes", len(script.scenes))

        # 1. Translate to Hinglish (Roman script, no Devanagari) — cached, so a resumed render keeps the same
        #    Hinglish its cached audio was spoken from
        hi_file = settings.OUTPUT_DIR / "hinglish.json"
        if hi_file.exists():
            hi_map = {int(k): v for k, v in json.loads(hi_file.read_text(encoding="utf-8")).items()}
        else:
            hi_map = self._translate_to_hinglish(script)
            if hi_map:
                hi_file.write_text(json.dumps(hi_map, indent=1, ensure_ascii=False), encoding="utf-8")

        # Both tracks use the same Charon voice — Hinglish is Indian-accented English
        # with Hindi words mixed in, so the Indian English voice sounds natural for both.
        en_prof = settings.NARRATION_PROFILES.get("indian_english", {})
        en_voice = en_prof.get("voice") or settings.GEMINI_TTS_VOICE
        hi_voice = en_voice  # Charon handles Hinglish naturally
        en_tone = settings.TTS_STYLE_PRESETS.get(settings.VISUAL_STYLE, {}).get("tone") or settings.TTS_DEFAULT.get("tone", "engaging educator")
        hi_tone = en_tone

        # 2. Generate EN + Hinglish audio in parallel
        en_text = {s.scene_id: s.narration for s in script.scenes}
        hi_text = {s.scene_id: (hi_map.get(s.scene_id) or s.narration) for s in script.scenes}

        def _gen_lang(lang_key: str, voice: str, tone: str, narration_map: dict) -> list:
            assets = []
            for scene in script.scenes:
                text = narration_map.get(scene.scene_id) or scene.narration
                dest = self._audio_dir / f"scene_{scene.scene_id}_{lang_key}.wav"
                assets.append(self._gen_audio_scene_lang(scene.scene_id, text, dest, voice, tone))
            return assets

        from utils.stage_timer import stage
        with stage("assets:tts (EN+HI)"):
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_en = ex.submit(_gen_lang, "en", en_voice, en_tone, en_text)
                f_hi = ex.submit(_gen_lang, "hi", hi_voice, hi_tone, hi_map)
                en_audio = f_en.result()
                hi_audio = f_hi.result()

            # 2b. Self-heal any scene that fell back to silence (the audio-gap bug).
            # Regenerate silent scenes over cooldown rounds so NO scene ships silent.
            en_items = [(s.scene_id, en_text[s.scene_id], self._audio_dir / f"scene_{s.scene_id}_en.wav", en_voice, en_tone) for s in script.scenes]
            hi_items = [(s.scene_id, hi_text[s.scene_id], self._audio_dir / f"scene_{s.scene_id}_hi.wav", hi_voice, hi_tone) for s in script.scenes]
            self._heal_silent_scenes(en_items, label="audio-en")
            self._heal_silent_scenes(hi_items, label="audio-hinglish")
            self._check_narration(en_items, label="audio-en")
        # Refresh durations from the (possibly regenerated) WAVs before sync.
        for a in en_audio:
            a.duration_ms = self._wav_duration_ms(a.path)
        for a in hi_audio:
            a.duration_ms = self._wav_duration_ms(a.path)

        # 3. Set scene.duration_ms = max(EN, Hinglish) per scene so visuals are long enough
        en_dur = {a.scene_id: a.duration_ms for a in en_audio}
        hi_dur = {a.scene_id: a.duration_ms for a in hi_audio}
        for scene in script.scenes:
            scene.duration_ms = max(en_dur.get(scene.scene_id, 4000), hi_dur.get(scene.scene_id, 4000))
        self._save_script(script)

        # 4. Generate visuals ONCE at max durations (shared between both tracks)
        visual_assets = self._generate_visuals(script)
        bgm = self._pick_bgm()

        en_bundle = AssetBundle(script=script, audio_assets=en_audio, visual_assets=visual_assets, bgm_path=bgm, language="en")
        hi_bundle = AssetBundle(script=script, audio_assets=hi_audio, visual_assets=visual_assets, bgm_path=bgm, language="hi")
        log.info("Phase 3 (bilingual) done – EN:%d Hinglish:%d audio assets", len(en_audio), len(hi_audio))
        return en_bundle, hi_bundle

    # ── BGM ──────────────────────────────────────────────────────────────────

    def _pick_bgm(self) -> Path | None:
        bgm_dir = settings.BGM_DIR
        if not bgm_dir.exists():
            log.warning("No BGM directory at %s – skipping background music", bgm_dir)
            return None
        tracks = list(bgm_dir.glob("*.mp3")) + list(bgm_dir.glob("*.wav"))
        if not tracks:
            return None
        import random
        track = random.choice(tracks)
        log.info("BGM: %s", track.name)
        return track


# ── helpers ───────────────────────────────────────────────────────────────────

def _write_wav(dest: Path, pcm_data: bytes, sample_rate: int, channels: int, sampwidth: int) -> None:
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
