from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from datetime import datetime
from datetime import datetime, UTC
load_dotenv()

ROOT = Path(__file__).parent.parent

# ── Google AI ─────────────────────────────────────────────────────────────────
GEMINI_API_KEY: str = os.environ["GEMINI_API_KEY"]
OUTPUT_DIR: Path = ROOT / os.getenv("OUTPUT_DIR", "output")
def run_dir1( run_id: str) -> Path:
        path = OUTPUT_DIR / "runs" / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path




# run_id = datetime.now(UTC).strftime("%Y%m%d_%H%M%S") 
# run_dir  = run_dir1(run_id)      
def _gemini_api_keys() -> list[str]:
    """Key pool for spreading API load across multiple keys to dodge per-key rate
    limits. Set GEMINI_API_KEYS="key1,key2,key3" to enable round-robin; otherwise
    falls back to the single GEMINI_API_KEY. NOTE: keys must be from SEPARATE Google
    Cloud projects to actually multiply quota — keys in one project share its limit."""
    raw = os.getenv("GEMINI_API_KEYS", "")
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    return keys or [GEMINI_API_KEY]


# Pool of API keys (>=1). Phase 3 round-robins its calls across these.
GEMINI_API_KEYS: list[str] = _gemini_api_keys()
GEMINI_SCRIPT_MODEL: str = os.getenv("GEMINI_SCRIPT_MODEL", "gemini-2.5-flash")
# Higher-reasoning model for the quality-critical, few-per-video calls: the Visual Director
# (which concept each beat needs), the script writer, and the QA judge. Pro is ~2× slower but
# noticeably better at recognising content→concept matches — worth it for these. High-volume
# per-scene calls (enrichment, translation, captions) stay on GEMINI_SCRIPT_MODEL to control
# latency + rate limits. Revert with GEMINI_REASONING_MODEL=gemini-2.5-flash, or put EVERYTHING
# on Pro with GEMINI_SCRIPT_MODEL=gemini-2.5-pro.
# NOTE 2026-07: models/gemini-2.5-pro now 404s for these projects ("no longer available to new
# users") — it silently killed enrichment, the visual director and QA on every render, so every
# scene fell back to the raw Phase 2 prompt (generic, repetitive visuals). Default is now Flash,
# which is confirmed working on prod. Point this at a current Pro model via the env var once you
# know its exact id.
GEMINI_REASONING_MODEL: str = os.getenv("GEMINI_REASONING_MODEL", "gemini-2.5-flash")
# Model that writes the VEO/IMAGEN prompt for every scene (_enrich_video_prompt). This was
# lumped in with the high-volume per-scene calls and left on Flash — but it is not bookkeeping
# like translation or captions: it is the single call that decides what each shot actually looks
# like. The best script and the best director are wasted if the prompt handed to Veo is generic,
# which is what "the visuals are boring" comes down to. It runs once per scene (~15/video), not
# per word, so Pro's extra latency is affordable where its judgement shows on screen.
# Set GEMINI_VISUAL_MODEL=gemini-2.5-flash to trade quality back for speed.
GEMINI_VISUAL_MODEL: str = os.getenv("GEMINI_VISUAL_MODEL", GEMINI_REASONING_MODEL)
# Keyframe image model. Default Imagen 4 ULTRA — renders text/formulas (CO2, F=ma) far
# more reliably than the standard model. NOTE: Imagen 4 is deprecated and shuts down
# 2026-08-17 — migrate to Gemini 2.5 Flash Image ("Nano Banana") before then by setting
# GEMINI_IMAGE_MODEL=gemini-2.5-flash-image. Both backends work via utils/image_gen.py,
# so it's a one-env-var switch (verify the Gemini path with a live render first).
GEMINI_IMAGE_MODEL: str = os.getenv("GEMINI_IMAGE_MODEL")
GEMINI_TTS_MODEL: str = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
# Main-reel motion model. Veo 3.0 was SHUT DOWN 2026-06-30 — default is now Veo 3.1 Fast
# (matches VEO_REFERENCE_MODEL). Set VEO_MODEL=veo-3.1-generate-preview for higher-quality
# (Standard) motion at ~2.6x the per-second cost.
VEO_MODEL: str = os.getenv("VEO_MODEL", "veo-3.1-fast-generate-preview")
# Veo 3.1 supports reference images (ASSET = preserve a person's face). Used by the
# "presenter collage" mode to keep the uploaded presenter's likeness across scenes.
VEO_REFERENCE_MODEL: str = os.getenv("VEO_REFERENCE_MODEL", "veo-3.1-fast-generate-preview")
GEMINI_TTS_VOICE: str = os.getenv("GEMINI_TTS_VOICE", "Charon")
# Force a specific TTS voice regardless of style (e.g. a female presenter's video).
# Gemini female voices: Aoede (warm), Kore (firm), Leda (youthful). Male: Charon, Puck, Fenrir.
TTS_VOICE_OVERRIDE: str = os.getenv("TTS_VOICE_OVERRIDE", "")

# ── Veo / Vertex AI ───────────────────────────────────────────────────────────
VEO_SERVICE_ACCOUNT_PATH: Path = ROOT / os.getenv(
    "VEO_SERVICE_ACCOUNT_PATH", "credentials/veo-service-account.json"
)
VEO_PROJECT_ID: str = os.getenv("VEO_PROJECT_ID", "veo-test-487816")
VEO_LOCATION: str = os.getenv("VEO_LOCATION", "us-central1")
# First+last-frame interpolation for perfect scene handoffs. OFF by default:
# it is Veo's slow/expensive path (10x+ render time). Phase 4 xfade handles transitions.
VEO_LAST_FRAME: bool = os.getenv("VEO_LAST_FRAME", "false").lower() == "true"
# How many Veo/Imagen jobs to run concurrently in Phase 3. Veo polling is I/O-bound,
# so concurrency turns a serial 15-min render into ~one-clip wall-time. Keep modest to
# avoid 429 rate-limit errors on AI Studio keys; raise on Vertex with provisioned quota.
# Scenes rendered through Veo at once, within ONE video. Veo is poll-until-ready I/O, not CPU, so
# this looks free — but it MULTIPLIES with PORTAL_GEN_WORKERS: the real load on the shared per-minute
# quota is workers × this. The key pool shares one Google Cloud project (see _RateLimiter), so a
# batch at 4×8=32 in flight just trips 429s and burns the backoff. For batch work the throughput
# lever is workers (more videos at once), not this (more scenes within one video) — so keep this
# modest: 4×4=16 in flight is ~2× the old sustained load and still paces cleanly. Raise only for
# single-video latency on an idle box, or once the pool spans separate projects.
VEO_CONCURRENCY: int = int(os.getenv("VEO_CONCURRENCY", "4"))
# FAST MODE: skip Veo motion entirely and build every scene from its Imagen keyframe
# (Ken Burns zoom/pan in Phase 4) + narration + subtitles. Drops the multi-minute
# per-clip Veo render — the pipeline's slowest stage — at the cost of full motion.
# Videos are still narrated, subtitled, watermarked, with formula overlays.
SKIP_VEO: bool = os.getenv("SKIP_VEO", "false").lower() == "true"

# ── Self-hosted motion (Veo replacement, UNDER TEST) ─────────────────────────
# Which engine animates the Imagen keyframe into a clip. Everything else in the pipeline
# (script, TTS, Imagen, assembly) is identical either way.
#   MOTION_ENGINE=veo       → Google Veo (default — production is unchanged)
#   MOTION_ENGINE=selfhost  → our GPU box running MiniMax H3 (motion_service/), POST /i2v
# The same prompt + negatives Veo would get are sent, so a side-by-side is apples to apples.
MOTION_ENGINE: str = os.getenv("MOTION_ENGINE", "veo").lower()
# Music for story/reel formats (pipeline/story.py): a custom instrumental score per piece.
MUSIC_MODEL: str = os.getenv("MUSIC_MODEL", "lyria-3-pro-preview")
# Lesson diagram scenes → utils/textbook_diagram.py. The pointing model finds where each label goes;
# gemini-3.x lands ON lines and vertices, 2.5-flash missed a light ray by ~20% of the frame.
TEXTBOOK_DIAGRAMS: bool = os.getenv("TEXTBOOK_DIAGRAMS", "true").lower() == "true"
TEXTBOOK_POINT_MODEL: str = os.getenv("TEXTBOOK_POINT_MODEL", "gemini-3.5-flash")
# Tried when GEMINI_TTS_MODEL returns no audio for a line (the 2.5 TTS models do this on some fragments).
TTS_FALLBACK_MODEL: str = os.getenv("TTS_FALLBACK_MODEL", "gemini-3.8-flash-tts")
MOTION_SERVICE_URL: str = os.getenv("MOTION_SERVICE_URL", "http://127.0.0.1:8700")
# fast = distilled (8+4 steps, ignores negatives) · quality = two-stage with CFG (negatives work)
MOTION_MODE: str = os.getenv("MOTION_MODE", "quality")
# Frame size sent to the GPU box. MiniMax H3's native canvas is 768 px on the short edge (1344x768);
# Phase 4 scales every clip to the output resolution anyway.
MOTION_WIDTH: int = int(os.getenv("MOTION_WIDTH", "1344"))
MOTION_HEIGHT: int = int(os.getenv("MOTION_HEIGHT", "768"))
# Scenes sent to the GPU box at once (replaces VEO_CONCURRENCY for the motion pass only; Imagen
# keyframes stay parallel). The service renders ONE clip per GPU at a time and queues the rest, so
# sending more than the GPU count only makes requests wait in its queue and hit the timeout.
MOTION_CONCURRENCY: int = int(os.getenv("MOTION_CONCURRENCY", "1"))
# Per clip, including model load (the CLI reloads weights each clip). An A100 clip takes minutes.
MOTION_TIMEOUT_SEC: int = int(os.getenv("MOTION_TIMEOUT_SEC", "1800"))
# If the self-hosted clip fails, retry that clip on Veo instead of dropping to a still. OFF by
# default: during the benchmark a silent Veo fallback would hide exactly the failures we're measuring.
MOTION_FALLBACK_TO_VEO: bool = os.getenv("MOTION_FALLBACK_TO_VEO", "false").lower() == "true"

# Formula/term overlays are written on-screen by a hand+marker (VideoScribe look) instead of a
# static top-centre graphic. Deterministic, so the maths never garbles. Flip off to use the static
# overlay (faster: no per-frame recomposite).
HANDWRITE_OVERLAYS: bool = os.getenv("HANDWRITE_OVERLAYS", "true").lower() == "true"

# ── YouTube ───────────────────────────────────────────────────────────────────
YOUTUBE_API_KEY: str = os.getenv("YOUTUBE_API_KEY", "")
YOUTUBE_CLIENT_SECRETS_PATH: Path = ROOT / os.getenv(
    "YOUTUBE_CLIENT_SECRETS_PATH", "credentials/client_secrets.json"
)
YOUTUBE_TOKEN_PATH: Path = ROOT / os.getenv(
    "YOUTUBE_TOKEN_PATH", "credentials/youtube_token.json"
)

# ── Pipeline ──────────────────────────────────────────────────────────────────
NICHE_KEYWORDS: list[str] = [
    k.strip()
    for k in os.getenv("NICHE_KEYWORDS", "dark history,untold history").split(",")
    if k.strip()
]
TOP_TRENDS_COUNT: int = int(os.getenv("TOP_TRENDS_COUNT", "1"))
TARGET_VIDEO_DURATION: int = int(os.getenv("TARGET_VIDEO_DURATION", "90"))


BGM_DIR: Path = ROOT / os.getenv("BGM_DIR", "assets/bgm")
BRAND_GUIDELINES_PDF: Path = ROOT / os.getenv(
    "BRAND_GUIDELINES_PDF", "config/brand_guidelines.pdf"
)

# ── YouTube upload ────────────────────────────────────────────────────────────
YT_CATEGORY_ID: str = os.getenv("YT_CATEGORY_ID", "27")
YT_DEFAULT_LANGUAGE: str = os.getenv("YT_DEFAULT_LANGUAGE", "en")
YT_PRIVACY_STATUS: str = os.getenv("YT_PRIVACY_STATUS", "public")

# ── Misc ──────────────────────────────────────────────────────────────────────
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
DRY_RUN: bool = os.getenv("DRY_RUN", "false").lower() == "true"

# Brand watermark burned into the top-right of every video. Set WATERMARK_TEXT="" to disable.
WATERMARK_TEXT: str = os.getenv("WATERMARK_TEXT", "Dextora")

# ── Talking Avatar (Wan / InfiniteTalk) ───────────────────────────────────────
# The avatar step (photo + narration → lipsynced talking head) is the ONLY GPU
# stage. It runs as a microservice on a separate GPU box; this app just calls it.
#   AVATAR_ENGINE=remote      → POST to the GPU service (production)
#   AVATAR_ENGINE=placeholder → CPU fake (default) so the full reel pipeline can be
#                               built/reviewed before the GPU box is provisioned.
AVATAR_ENGINE: str = os.getenv("AVATAR_ENGINE", "placeholder")
AVATAR_SERVICE_URL: str = os.getenv("AVATAR_SERVICE_URL", "http://127.0.0.1:8600")
AVATAR_TIMEOUT_SEC: int = int(os.getenv("AVATAR_TIMEOUT_SEC", "900"))
# Corner-bubble compositing (creator-reel look). Sizes are fractions of the frame's
# short edge so they hold for both 9:16 and 16:9.
AVATAR_POSITION: str = os.getenv("AVATAR_POSITION", "bottom-right")  # bottom-right|bottom-left|top-right|top-left
AVATAR_SIZE: float = float(os.getenv("AVATAR_SIZE", "0.30"))         # bubble diameter ÷ frame short edge
AVATAR_SHAPE: str = os.getenv("AVATAR_SHAPE", "circle")             # circle|rounded
AVATAR_ACCENT: str = os.getenv("AVATAR_ACCENT", "#d8f24e")          # brand ring colour
AVATAR_MARGIN: float = float(os.getenv("AVATAR_MARGIN", "0.04"))    # edge inset ÷ frame short edge
AVATAR_TARGET_SIZE: int = int(os.getenv("AVATAR_TARGET_SIZE", "720"))  # portrait px sent to the model
AVATAR_RESOLUTION: int = int(os.getenv("AVATAR_RESOLUTION", "480"))    # talking-head render res (480 fits 24GB)
AVATAR_DIR: Path = ROOT / os.getenv("AVATAR_DIR", "assets/avatars")    # preset avatar library

# ── Visual Style ──────────────────────────────────────────────────────────
VISUAL_STYLE: str = os.getenv("VISUAL_STYLE", "cinematic_portrait")
# The subject this render was launched with ("geography", "ethics", "chemistry", …), set by
# main.py. VISUAL_STYLE alone is not a safe substitute: topic keywords can override the subject's
# base style, so the subject is kept intact for allows_truth_markers to gate on.
VIDEO_SUBJECT: str = os.getenv("VIDEO_SUBJECT", "")

# Styles that only ever make lessons. An education video is held to a CONTENT contract (a concept
# per scene + what must be visible) instead of the cinematic/trend rules — see is_education().
EDU_STYLES = {"academic_science", "physics_intuition", "chemistry_molecular", "biology_cinematic",
              "kurzgesagt_vector", "whiteboard_doodle", "upsc_infographic", "editorial_illustrated"}


def is_education() -> bool:
    """True for a lesson (a subject was given, or the style is a lesson style). Lessons get the
    concept→visual contract end to end: the writer states each scene's concept and must-show
    elements, and the director, enrichment, keyframe QA and motion all hold the visual to them."""
    return bool((VIDEO_SUBJECT or "").strip()) or VISUAL_STYLE in EDU_STYLES

# Auto-SOTA: analyse every incoming script and automatically inject deterministic "truth
# markers" (molecules, reactions, periodic table, graphs, circuits, diagrams) where a scene
# depicts an EXACT object — so any portal script uses the truth engines with no manual
# markers. Cinematic beats stay full Veo. Set AUTO_TRUTH_MARKERS=false to disable.
AUTO_TRUTH_MARKERS: bool = os.getenv("AUTO_TRUTH_MARKERS", "true").lower() == "true"

# Bilingual by default: every education video renders BOTH an English and a Hinglish track
# (shared visuals, two MP4s) so the portal always gets both. Set AUTO_BILINGUAL=false to
# make bilingual opt-in per request again.
AUTO_BILINGUAL: bool = os.getenv("AUTO_BILINGUAL", "true").lower() == "true"

VISUAL_STYLE_PRESETS: dict = {
    "cinematic_portrait": {
        "medium": "photorealistic live-action cinematography, real human actors, shot on a digital cinema camera",
        "photoreal": True,
        "color_palette": "natural skin tones, rich emotional contrast, soft warm highlights",
        "lighting": "soft diffused lighting, Rembrandt lighting, subtle rim light to separate subject from background",
        "lens": "85mm portrait lens, very shallow depth of field, beautiful bokeh, anamorphic widescreen",
        "movement": "extremely slow and subtle handheld breathing, lingering push-ins on faces",
        "texture": "hyper-realistic skin details, raw organic textures, film grain, capturing tears or sweat",
        "mood_keywords": "intimate, emotional, raw, authentic, profound",
    },
    "dark_cinematic": {
        "medium": "photorealistic cinematic film, live-action, shot on anamorphic lenses",
        "photoreal": True,
        "color_palette": "teal-orange with deep shadows, desaturated midtones, crushed blacks",
        "lighting": "low-key chiaroscuro, volumetric fog, god rays through gaps, rim lighting on edges",
        "lens": "anamorphic widescreen, shallow depth of field, subtle lens flare, cinematic bokeh",
        "movement": "extremely slow deliberate camera movements, smooth dolly and crane work",
        "texture": "photorealistic textures, weathered surfaces, dust particles in light beams",
        "mood_keywords": "haunting, solemn, oppressive, ancient, decayed",
    },
    "ghibli_anime": {
        "medium": "hand-painted 2D Studio Ghibli anime, cel-shaded, traditional hand-drawn animation, watercolor backgrounds — STRICTLY NOT photorealistic, NOT 3D render, NOT live-action",
        "photoreal": False,
        "negative_extra": "photorealistic, photograph, live-action footage, realistic human skin, real camera, 3D render, CGI, octane render",
        "color_palette": "Vibrant greens, lush earth tones, soft pastel skies, deep watercolors",
        "lighting": "Warm glowing sunlight, dappled forest shadows, soft and atmospheric",
        "lens": "Hand-painted 2D anime illustration, Studio Ghibli style, traditional animation layout",
        "texture": "Watercolor backgrounds, highly detailed foliage, cel-shaded foreground elements",
        "movement": "Slow pans, wind blowing through grass, gentle character breathing, subtle parallax",
        "mood_keywords": "magical, nostalgic, peaceful, wondrous, lush",
    },
    "editorial_illustrated": {   # UPSC Ethics / values — mature, dignified, human (NOT childish)
        "medium": "sophisticated hand-illustrated 2D editorial animation, warm painterly character illustration in a mature literary graphic-novel / New Yorker editorial style, dignified and grounded — STRICTLY NOT anime, NOT chibi, NOT cutesy, NOT a kids' cartoon, NOT 3D render, NOT photorealistic",
        "photoreal": False,
        "negative_extra": "anime, chibi, cute, cutesy, childish, kids cartoon, saturated cartoon, big eyes, mascot, 3D render, CGI, octane render, photorealistic, cluttered, on-screen text, captions, letters, numbers",
        "color_palette": "warm muted earth tones, restrained sophisticated palette, golden dignified light, deep teal and ochre accents",
        "lighting": "soft warm directional light, golden-hour warmth, gentle low-contrast modelling on faces",
        "lens": "hand-illustrated 2D editorial illustration, clean confident composition, generous negative space",
        "texture": "subtle paper and gouache texture, refined restrained brushwork, mature line work",
        "movement": "slow, deliberate, contemplative motion, quiet character gestures, subtle parallax",
        "mood_keywords": "dignified, humane, reflective, serious, empathetic, grounded, adult",
    },
    "warm_documentary": {
        "medium": "photorealistic documentary film, live-action, natural 35mm film stock",
        "photoreal": True,
        "color_palette": "warm amber and golden tones, rich earth colors, soft highlights",
        "lighting": "golden hour natural light, soft diffused window light, warm practicals",
        "lens": "35mm film grain, medium depth of field, natural vignette",
        "movement": "handheld subtle drift, slow push-ins, gentle parallax",
        "texture": "organic textures, warm wood, aged paper, natural materials",
        "mood_keywords": "intimate, nostalgic, reverent, contemplative",
    },
    "cold_thriller": {
        "medium": "photorealistic cinematic film, live-action, clinical surveillance aesthetic",
        "photoreal": True,
        "color_palette": "cold blue-steel, high contrast, crushed blacks, desaturated",
        "lighting": "harsh overhead fluorescent, neon accents, strong rim lighting, clinical",
        "lens": "wide-angle slight distortion, deep focus, surveillance camera aesthetic",
        "movement": "slow tracking shots, occasional dutch angle, static surveillance holds",
        "texture": "concrete, metal, glass, rain-wet surfaces, reflections",
        "mood_keywords": "paranoid, clinical, sterile, oppressive, voyeuristic",
    },
    "neon_cyber": {
        "medium": ("futuristic neon-glow motion graphics on a deep dark background, sleek 2D/3D "
                   "hybrid, glowing edges and HUD elements — NOT photorealistic, NOT paper, NOT live-action"),
        "photoreal": False,
        "negative_extra": "photorealistic, paper collage, daylight, washed-out, live-action footage",
        "color_palette": "near-black background, electric cyan and magenta neon, hot-pink and violet glow accents",
        "lighting": "neon rim glow, volumetric light beams, soft bloom, dark contrast",
        "lens": "sleek HUD overlays, glowing grid lines, futuristic UI panels, motion trails",
        "texture": "glassy glow, scanlines, subtle glitch, light streaks",
        "movement": "fast glowing wipes, parallax depth pushes, glitch cuts, energetic neon pulses",
        "mood_keywords": "futuristic, high-tech, premium, energetic, sleek",
    },
    "vintage_print": {
        "medium": ("retro vintage screen-print poster motion graphics, halftone risograph look, "
                   "1970s editorial print — NOT photorealistic, NOT 3D render, NOT live-action"),
        "photoreal": False,
        "negative_extra": "photorealistic, 3D render, glossy, neon, live-action footage",
        "color_palette": "warm cream paper, mustard yellow, burnt orange, faded teal, brick red",
        "lighting": "flat even print lighting, slight ink misregistration, vintage warmth",
        "lens": "bold retro poster composition, thick condensed type blocks, halftone dots",
        "texture": "risograph grain, halftone dots, paper grain, screen-print ink texture",
        "movement": "snappy cut-out shifts, retro slide transitions, bouncy print stamps",
        "mood_keywords": "retro, nostalgic, warm, characterful, hand-printed",
    },
    "bold_minimal": {
        "medium": ("clean minimalist flat-design motion graphics, bold geometric shapes and generous "
                   "negative space, premium corporate explainer — NOT photorealistic, NOT 3D, NOT live-action"),
        "photoreal": False,
        "negative_extra": "photorealistic, 3D render, paper texture, clutter, live-action footage",
        "color_palette": "clean off-white or soft pastel background, one bold accent colour, charcoal text",
        "lighting": "flat even studio light, crisp clean edges, subtle soft shadow",
        "lens": "lots of negative space, big bold flat shapes, precise alignment, modern grid",
        "texture": "perfectly flat vector, smooth gradients, no grain",
        "movement": "smooth eased slides, clean shape morphs, confident minimal transitions",
        "mood_keywords": "minimal, premium, modern, confident, clean corporate",
    },
    # Editorial mixed-media collage (the "Motion Graphics" style) — our version of the reference
    # workflow (SOP-VIS-030). Veo shoots the tactile paper-    collage MOTION and cutouts; because
    # allow_text defaults False it draws NO legible words, so the crisp ransom-note headlines are
    # added by the deterministic overlay (never garbled). With --face the presenter becomes the
    # cutout character: floating-head cutouts, a bobblehead, a full-body paper puppet, a taped
    # Polaroid, a halftone portrait — the SAME real face reused throughout, never a new invented one.
    "editorial_collage": {
        "medium": ("agile stop-motion paper-collage editorial motion graphics, 12fps snappy "
                   "frame-by-frame animation, handmade cut-paper aesthetic with intentional jitter "
                   "and no motion blur, premium editorial mixed-media collage in the manner of a top "
                   "motion-design studio; show ONLY cut-paper objects, cutout characters and imagery — "
                   "NO title banners, NO headline cards, NO lettered word strips (headlines are added "
                   "separately) — STRICTLY NOT photorealistic, NOT 3D render, NOT live-action, NOT smooth"),
        "photoreal": False,
        "negative_extra": ("photorealistic, photograph, live-action footage, 3D render, CGI, octane render, "
                           "smooth motion blur, realistic skin, cinematic film, gibberish text, garbled letters, "
                           "misspelled words, fake writing, watermark, "
                           # Veo keeps slapping a garbled ransom-note HEADLINE banner on this style (it
                           # can't spell) — name every form of it so it shows imagery only; our overlay
                           # adds the real headline crisply afterwards.
                           "headline banner, title card, title text, ransom-note headline, paper label with "
                           "writing, newspaper headline text, big lettered word strip, caption bar, text banner, "
                           # our education makeover: no empty photo booths — the hero is the SUBJECT, drawn
                           "empty black photo frame, blank Polaroid, empty picture frame, black rectangle placeholder, "
                           "empty photo card, vacant portrait frame"),
        "color_palette": ("off-white and kraft paper, charcoal black ink, electric yellow emphasis accents; "
                          "occasional muted red or teal only for contrast, yellow stays dominant"),
        "lighting": "flat even editorial print lighting, subtle paper drop-shadows, halftone print shading",
        "lens": ("flat 2D collage composition, layered torn-paper cutouts on a kraft/newsprint board, "
                 "ONE clear hero object per beat with generous negative space, macro close-ups of paper "
                 "texture, masking tape, rubber stamps and torn cutout edges"),
        "texture": ("torn newspaper and kraft-paper edges, yellow masking-tape strips, halftone dot cutouts, "
                    "rubber-stamp ink, cut-paper illustration cards showing the actual subject (never blank or "
                    "black photo frames), paperclips, visible paper grain, paper label captions"),
        # Dynamic, scroll-stopping camera + one strong hero action per beat is what makes this land as a
        # premium viral reel rather than a static slide. Verified on live Veo Standard renders.
        "movement": ("SCROLL-STOPPING energy: a fast crash-zoom onto the hero object, whip-pan between beats, "
                     "quick punch-ins and snap pull-backs, a rotating collage-board turn — never static, one "
                     "clear hero action per beat. The subject appears as paper-cutout forms — a floating-head "
                     "cutout, a bobblehead, a full-body paper puppet moving like a marionette, a taped Polaroid, "
                     "a halftone portrait — heads bouncing/rotating/scaling, Polaroid frames SLAPPING on, tape "
                     "strips peeling and SNAPPING down, torn-paper wipes, objects rocketing across with motion trails"),
        "mood_keywords": ("high-energy, bold, tactile, premium editorial, scroll-stopping, attention-grabbing, "
                          "expensive-looking, fast, playful, handmade, magazine-cutout, top motion-design studio"),
        # Premium collage deserves the higher-fidelity model — Veo Standard gives richer paper detail and
        # more dynamic motion than Fast (verified side-by-side). Costs more; this style opts into it.
        "veo_model": "veo-3.1-generate-preview",
    },
    "academic_science": {
        # DEFAULT fallback style. Deliberately NOT a glossy 3D render (that "Pixar-grade
        # studio-lit 3D" look reads as cheap stock animation) — a clean flat editorial look.
        "medium": "clean flat 2D vector motion-graphics explainer, TED-Ed / Kurzgesagt educational style, crisp geometric shapes with clear labelled diagrams — NOT a glossy 3D render, NOT Pixar-style CGI, NOT a studio product shot, NOT live-action",
        "photoreal": False,
        "negative_extra": "glossy 3D render, Pixar-style 3D, plastic CGI, studio-lit product render, generic stock 3D animation, floating studio softboxes, photorealistic photograph, live-action footage",
        "color_palette": "clean deep-navy or soft-white canvas, one or two vivid flat accent colours, high contrast, generous negative space",
        "lighting": "flat even editorial lighting, subtle soft shadow, no glossy studio rims",
        "lens": "clean flat / orthographic framing, perfectly legible, no lens distortion",
        "movement": "elements build in one at a time — labels, arrows and shapes ease in, diagrams assemble step by step",
        "texture": "clean flat vector fills, crisp edges, precise labels, subtle grain-free shapes",
        "mood_keywords": "clean, editorial, educational, informative, precise, uncluttered, TED-Ed",
    },
    # ── Subject style packs (Dextora Education — per the CEO content guide §3) ────
    # Distinct aesthetic per subject so each feels purpose-built, not generic.
    # These are ordinary style presets (same keys) — the pipeline consumes them
    # identically; only the visual DNA differs. Routed by subject in portal_bridge.
    # Physics & Maths.
    #
    # A real test clip came back with garbled "X | X" and "→·y" floating beside the vectors —
    # the SAME mechanism as chemistry's beaker: a vector carries a label (v, x, y) in every
    # physics diagram Veo ever trained on, so asking for "vectors and arrows" asks for labels,
    # and Veo's labels are gibberish. Instructions cannot win against the subject.
    #
    # And it was competing with our own renderers to lose: {{fbd}}, {{projectile}}, {{vector}},
    # {{graph}}, {{motiongraph}} and {{solve}} already draw those diagrams exactly, with real
    # labels. So Veo is no longer asked for a DIAGRAM at all — it does the thing no renderer can:
    # abstract glowing motion, fields, particles, energy in dark space. Every annotated diagram
    # comes from the deterministic layer, where the label is correct by construction.
    "physics_intuition": {  # Physics & Maths — 3Blue1Brown / MinutePhysics school
        # LOOK, not subject — same fix as chemistry. "abstract glowing forms / flowing energy" meant a
        # pulley, a pendulum, a lens or a braking car all came back as the same glowing blobs.
        "medium": "clean minimalist 2D motion-graphics, 3Blue1Brown / MinutePhysics aesthetic — whatever THIS scene's narration describes, rendered as one clear elegant subject moving against dark space (a real mechanism, a wave, a lens and its rays, a mass on a spring, a force acting on a body — chosen to match THIS line), with glowing accents only where they clarify. NOT a labelled diagram, NOT a vector diagram with annotations, NOT a graph, NOT live-action, NOT photoreal",
        "photoreal": False,
        "negative_extra": "labelled vector, annotated arrow, axis labels, graph, chart, plotted curve with ticks, free-body diagram, photorealistic photograph, live-action footage, real human actors, cluttered decoration, busy background, glossy 3D render, Pixar-style 3D, plastic CGI, generic stock 3D animation, text, letters, labels, equations, numbers, garbled letters",
        "color_palette": "deep near-black background, one or two vivid accent colours (electric blue, warm yellow, red/green vectors), high contrast, lots of negative space",
        "lighting": "flat even self-illuminated glow, luminous lines and vectors, subtle bloom on glowing elements",
        "lens": "clean orthographic / flat 2D framing, perfectly legible, no lens distortion",
        # No "graphs morph in real time" and no "mathematical notation": {{graph}}, {{fbd}},
        # {{motiongraph}} and {{solve}} draw those exactly, and allow_text=False forbids the model
        # any notation anyway — asking for it here just contradicted the guard in the same prompt.
        "movement": "elements build one at a time — shapes grow, arrows sweep, forms flow, smooth eased transforms",
        "texture": "crisp vector lines, glowing strokes, clean flat fills, subtle grid",
        "mood_keywords": "minimalist, intuitive, elegant, focused-on-the-core-idea, precise, calm, 3Blue1Brown",
    },
    # Chemistry.
    #
    # This used to ASK the model for the chemistry: "accurate 3D molecular animation,
    # ball-and-stick and electron-cloud rendering", "smooth 3D atoms", "glossy glassware". It even
    # listed "wrong bond angles, random atoms" as a NEGATIVE — conceding the model gets them wrong
    # while still commissioning them. The result is the polished 3D blob: a glossy, plausible,
    # chemically meaningless molecule. And the "generic 3D" negative that academic_science already
    # carries (glossy 3D render / Pixar / plastic CGI) was never applied here.
    #
    # RDKit draws every molecule correctly from its real structure ({{mol}}, {{rxn}}, {{mol3d}}),
    # so the model must not draw one at all. It shoots what it IS good at and what RDKit cannot:
    # the real laboratory — a flame test, a precipitate dropping out of solution, gas bubbling
    # through a delivery tube. Real chemistry footage + computed structures, instead of one model
    # faking both.
    # NO VESSEL IN FRAME — this is the fix for garbled text, and it is compositional, not verbal.
    #
    # Three real Veo clips, identical prompt except the framing:
    #   beaker in shot            -> markings written on the glass
    #   macro INSIDE the liquid   -> zero text
    #   macro on the flame alone  -> zero text
    # Veo draws text on objects that normally CARRY text, and a beaker is such an object in its
    # training data. Two rounds of forbidding text ("NO TEXT", then "unmarked glass, no
    # graduations") only reduced it — "soun"/"cittoall" went, "00" stayed. Instructions lose to
    # the subject. Remove the object and the problem does not exist: there is nothing to write on.
    # It is also simply the better shot — inside the reaction beats looking at a jar of it.
    #
    # The look has a POINT OF VIEW, deliberately. "Cinematic macro photography of a real
    # laboratory" is a DESCRIPTION, and a description produces stock footage — competent, generic,
    # forgettable. A style earns its keep the way Ghibli does: by making you FEEL something before
    # you have read a word. Here that feeling is chemistry as beautiful and slightly dangerous —
    # near-total darkness, one saturated reagent colour owning the frame, hard rim light carving
    # the glass out of black, smoke drifting through the backlight. Chosen against a warm
    # apothecary alternative by looking at real renders of the same flame.
    "chemistry_molecular": {
        # LOOK, not subject. This used to hard-code the CONTENT ("inside a real reaction… only fluid,
        # ink-plumes, precipitate, fire"), and because the enrichment step opens every prompt by naming
        # the medium, EVERY chemistry scene came back as the same generic swirling-liquid explosion —
        # whether the line was about covalent bonds, the periodic table or Avogadro's number. The
        # medium now describes the photographic treatment only; WHAT is on screen comes from the
        # narration of that specific scene.
        "medium": "extreme macro cinematography shot like Breaking Bad — whatever this scene's narration describes emerges from near-total darkness and FILLS THE FRAME as real photographed matter (a crystal lattice growing, a flame's inner cone, a metal surface oxidising, a droplet's meniscus, an electrode, laboratory apparatus detail — chosen to match THIS line). NO vessel, NO beaker, NO flask, NO rim or edge of any container anywhere in shot. NOT a molecular model, NOT a 3D render, NOT a diagram, NOT a generic swirling liquid explosion unless the narration is literally about that reaction",
        "photoreal": True,
        "allow_text": False,
        "negative_extra": "beaker, flask, test tube, container, vessel, glassware rim, glass edge, molecule, molecular model, ball-and-stick, atoms, chemical bonds, electron clouds, chemical structure diagram, graduation marks, measurement scale, printed markings on glass, brand name, engraved numbers, glossy 3D render, Pixar-style 3D, plastic CGI, studio-lit product render, generic stock 3D animation, bright even lighting, flat white lab, clip-art",
        "color_palette": "crushed blacks; ONE saturated colour from the reaction itself owns the frame — a copper flame's blue-green, a chromate yellow — set against warm amber bokeh, everything else falling away to black",
        "lighting": "hard rim light carving the glassware out of darkness, backlit smoke, an anamorphic flare across the frame, deep chiaroscuro — never bright, never even",
        "lens": "anamorphic macro, so close that no container edge is visible — the reaction alone fills the frame, background dissolving to bokeh",
        "movement": "a slow, patient push into the vessel; the chemistry moves, the camera barely does",
        "texture": "real glass, meniscus, condensation, drifting smoke, suspended particulate, cinematic grain",
        "mood_keywords": "beautiful and dangerous, high-contrast, anamorphic, Breaking Bad, premium, the reaction is the hero",
    },
    # Biology.
    #
    # "Kurzgesagt-meets-medical-animation" was a contradiction: Kurzgesagt is FLAT 2D VECTOR,
    # medical animation is GLOSSY 3D. Veo resolved it toward plastic — a real test clip came back
    # as shiny salmon-and-teal blobs, exactly the polished-3D look this pipeline is trying to kill.
    # It was also the only style with no generic-3D guard, which chemistry and physics both got.
    #
    # Resolved toward ONE thing: organic cellular machinery with real depth, the BBC/Harvard cell
    # film, explicitly never plastic or toy-like. No text here either — a "medical animation" is
    # covered in labels in the training data, and Veo's labels are gibberish; the real ones come
    # from the deterministic layer.
    "biology_cinematic": {
        # LOOK, not subject — same fix as chemistry. This hard-coded "cellular machinery, membranes,
        # organelles", so photosynthesis, digestion, genetics and ecology ALL rendered as generic
        # cells regardless of the line being spoken.
        "medium": "cinematic scientific animation in the manner of a high-end BBC / Harvard natural-history film — whatever THIS scene's narration describes, rendered organically and alive with real depth and scale (a leaf's inner tissue, a root drawing water, a beating heart, an organism in its habitat, a cell's organelles — chosen to match THIS line, not a default). Organic and alive, NEVER plastic or toy-like. NOT a glossy product render, NOT live-action, NOT a hand-drawn sketch, NOT a labelled diagram",
        "photoreal": False,
        "negative_extra": "glossy 3D render, plastic CGI, Pixar-style 3D, shiny toy-like blobs, waxy surfaces, studio-lit product render, generic stock 3D animation, rubbery shapes, photorealistic photograph, live-action footage, real human actors, gory realism, flat lifeless diagram, labels, text, letters, numbers",
        "color_palette": "warm biological palette — soft ambers, teals, corals and greens, gentle depth haze, clean but vivid",
        "lighting": "warm cinematic biological lighting, soft volumetric glow, gentle subsurface translucency on membranes",
        "lens": "smooth documentary flythrough lens, shallow depth of field, immersive first-person cellular journeys",
        # No "labels appear": allow_text=False forbids the model any text, and every real label is
        # added afterwards as a crisp overlay. Asking for labels here only produced garbled ones.
        "movement": "camera glides through the cell organelle by organelle, processes run as living assembly lines, each part entering in turn",
        "texture": "soft organic membranes, translucent cytoplasm, detailed but clean organelles, gentle particle life",
        "mood_keywords": "cinematic, alive, wondrous, Kurzgesagt, medical-animation, NCERT-accurate, immersive",
    },
    # UPSC & Humanities (geography · history · polity · economics · sociology).
    #
    # This used to ask the AI for "animated maps, timelines, typographic labels" with
    # allow_text=True — i.e. it opted OUT of the no-text guard that the guard's own comment calls
    # "the #1 source of hallucinated garbage", and then requested the two things an image model is
    # worst at: MAPS (it invents coastlines and countries) and TEXT (it garbles every word). Five
    # subjects rendered that way. That was the geography hallucination, by design.
    #
    # The division of labour is now honest: Veo/Imagen shoot the WORLD — the Ghats under monsoon
    # cloud, a river in flood, a parliament facade — which is what they are genuinely superb at,
    # and they draw NO text at all. Every map, timeline, label and number comes from the
    # deterministic layer (utils/geo_anim, the mg* cards, the [[ ]] overlays), where it is correct
    # by construction. Beautiful footage + true diagrams, instead of one model faking both.
    "upsc_infographic": {
        "medium": "cinematic documentary photography of the real place, subject or artefact — BBC Earth / National Geographic grade — NOT an infographic, NOT a diagram, NOT a map, NOT a chart",
        "photoreal": True,
        "allow_text": False,          # never let the model draw words — see the note above
        "negative_extra": "maps, map outlines, coastlines, country borders, charts, graphs, diagrams, timelines, infographic panels, labels, callouts, arrows with text, clip-art, childish cartoon",
        "color_palette": "rich natural colour, deep editorial grade, desaturated blues and warm earth tones, one strong accent of natural light",
        "lighting": "natural motivated light — golden hour, monsoon overcast, shafts through cloud; dramatic but true to the place",
        "lens": "35mm or 85mm documentary framing, shallow depth of field, patient composition with generous headroom",
        "movement": "slow deliberate camera — a drifting aerial, a gentle push in, a long lateral track; the subject moves, the camera observes",
        "texture": "real surfaces — wet rock, silt-heavy water, weathered stone, dust in low sun; fine natural grain",
        "mood_keywords": "serious, observational, grand, documentary, respects-your-time, evidence not decoration",
    },
    "kurzgesagt_vector": {  # Premium flat 2D vector motion-graphics — Kurzgesagt / TED-Ed
        "medium": "flat 2D vector motion-graphics illustration, Kurzgesagt / TED-Ed aesthetic, clean geometric vector shapes — NOT photorealistic, NOT a 3D render, NOT hand-drawn sketch",
        "photoreal": False,
        "negative_extra": "photorealistic photograph, live-action footage, 3D render, realistic textures, pixelated edges, hand-drawn pencil sketch, harsh outlines",
        "color_palette": "vibrant highly-saturated analogous palette — deep oceanic blues with neon green, purple and orange accents, rich but harmonious",
        "lighting": "soft radial gradients on every shape, glowing bioluminescent inner/outer glows on key subjects, luminous accents, gentle ambient depth glow",
        "lens": "simulated macro depth-of-field — foreground and deep-background shapes heavily gaussian-blurred, crisp sharp mid-ground subject, generous negative space",
        "movement": "smooth slow drift and parallax between layers, gentle floating/rotation of organisms, subtle scale-in, elements ease in one at a time — never busy or jittery",
        "texture": "clean flat vector fills, soft gradients, semi-transparent overlapping layers, crisp edges, glowing particles, no grain",
        "mood_keywords": "premium, clean, vibrant, bioluminescent, modern educational infographic, Kurzgesagt, TED-Ed, expensive-looking",
    },
    "whiteboard_doodle": {  # Teacher-at-the-board / Numberphile — step-by-step problem solving
        "medium": "hand-drawn whiteboard explainer animation, a marker drawing on a clean white board, doodle/sketch-note style, Numberphile / MinutePhysics-doodle aesthetic — NOT photoreal, NOT 3D render, NOT live-action",
        "photoreal": False,
        "allow_text": True,
        "negative_extra": "photorealistic photograph, live-action footage, 3D render, glossy CGI, dark background, neon glow",
        "color_palette": "clean white or warm paper background, bold black marker ink, two or three highlighter accents (blue, red, warm yellow)",
        "lighting": "flat even board lighting, soft paper shadow, honest and legible",
        "lens": "flat straight-on board framing, generous margins, hand-written labels and arrows, perfectly legible",
        "movement": "elements are drawn on stroke by stroke as if by a teacher's hand, arrows and underlines appear, steps build one line at a time",
        "texture": "marker strokes, sketch shading, hand-drawn arrows and circles, notebook doodles, clean line-art",
        "mood_keywords": "friendly, step-by-step, teacher-explaining, credible, clear, worked-example, tutorial, Numberphile",
    },
}

# ── Topic-aware style routing (config-only; the pipeline is untouched) ─────────
# Subject picks a BASE style; strong TOPIC keywords in the title/script can OVERRIDE
# it to a better-suited look. This is what makes style selection feel "invincible":
# a biology topic about microbes gets the vibrant Kurzgesagt vector look, one about
# human organs gets cinematic-medical, and a "solve this / derivation" topic gets the
# whiteboard teacher look — automatically, from the prompt text.
SUBJECT_BASE_STYLE: dict = {
    "physics": "physics_intuition", "mathematics": "physics_intuition", "maths": "physics_intuition",
    "computer science": "physics_intuition", "informatics practices": "physics_intuition",
    "chemistry": "chemistry_molecular",
    "biology": "biology_cinematic",
    "history": "upsc_infographic", "geography": "upsc_infographic",
    "political science": "upsc_infographic", "polity": "upsc_infographic",
    "economics": "upsc_infographic", "sociology": "upsc_infographic", "psychology": "upsc_infographic",
    "business studies": "bold_minimal", "accountancy": "bold_minimal",
    "english": "ghibli_anime", "hindi": "ghibli_anime",
    # Ethics / values / moral (UPSC aspirants — ADULTS) → a warm but MATURE, dignified editorial
    # illustration. NOT the kids' ghibli look, NOT cold infographic. Human, serious, adult.
    "ethics": "editorial_illustrated", "values": "editorial_illustrated",
    "ethics and values": "editorial_illustrated", "ethics and integrity": "editorial_illustrated",
    "moral science": "editorial_illustrated", "moral": "editorial_illustrated",
    "gs4": "editorial_illustrated", "general studies 4": "editorial_illustrated",
    "civics": "editorial_illustrated", "upsc": "editorial_illustrated",
}

# style_key -> topic keywords that make that style the BEST fit. A style must clearly
# out-score the subject's base (≥2 keyword hits) to override it, so a stray word never
# flips the look. Order matters only for ties (earlier = preferred).
STYLE_TOPIC_RULES: dict = {
    "kurzgesagt_vector": [   # microscopic / cosmic / big-idea wonder
        "cell", "microbe", "bacteria", "virus", "viral", "immune", "antibody", "dna", "gene", "genetic",
        "evolution", "photosynthesis", "enzyme", "protein", "microscopic", "nanoscale", "universe", "galaxy",
        "cosmos", "cosmic", "black hole", "planet", "solar system", "big bang", "climate", "ecosystem",
        "extinction", "pandemic", "existential", "how big", "how small",
    ],
    "biology_cinematic": [   # human body / organs / physiology
        "organ", "heart", "brain", "lung", "kidney", "liver", "blood", "nerve", "neuron", "muscle",
        "digestive", "circulatory", "respiratory", "nervous system", "anatomy", "physiology", "hormone",
        "tissue", "skeleton", "human body", "disease", "cancer", "reproduction", "nephron", "alveoli",
    ],
    "chemistry_molecular": [
        "reaction", "bond", "molecule", "molecular", "electron", "periodic", "acid", "base", "organic",
        "compound", "ion", "oxidation", "reduction", "equilibrium", "hydrocarbon", "polymer", "catalyst",
        "isomer", "titration", "valence",
    ],
    "neon_cyber": [          # computer science / tech / AI
        "computer", "algorithm", "data structure", "programming", "code", "coding", "software", "internet",
        "network", "artificial intelligence", "machine learning", "cybersecurity", "encryption", "database",
        "binary", "cpu", "digital", "blockchain", "operating system",
    ],
    "whiteboard_doodle": [   # step-by-step worked problems / tutorials
        "solve", "solved", "solving", "step by step", "step-by-step", "worked example", "how to calculate",
        "derivation", "derive", "proof", "prove that", "shortcut", "trick to", "numerical", "problem solving",
        "practice problem", "find the value",
    ],
    "physics_intuition": [   # mechanics / fields / maths intuition
        "force", "motion", "velocity", "acceleration", "gravity", "newton", "momentum", "friction", "electric",
        "magnet", "circuit", "current", "voltage", "wave", "optics", "lens", "quantum", "relativity", "vector",
        "calculus", "derivative", "integral", "algebra", "equation", "geometry", "theorem", "trigonometry",
        "graph", "function", "probability", "matrix", "pythagoras",
    ],
    "upsc_infographic": [
        "history", "war", "empire", "revolution", "civilization", "civilisation", "dynasty", "treaty",
        "constitution", "article", "parliament", "election", "geography", "monsoon", "river", "mountain",
        "plateau", "economy", "gdp", "inflation", "budget", "map", "timeline", "freedom struggle", "mughal",
        "colonial", "democracy",
    ],
    "editorial_illustrated": [   # UPSC Ethics / GS4 / values — mature humanities
        "ethics", "ethical", "integrity", "honesty", "morality", "moral values", "virtue", "dilemma",
        "empathy", "compassion", "conscience", "accountability", "probity", "governance", "public service",
        "civil servant", "aptitude", "emotional intelligence", "corruption", "duty", "justice", "citizen",
        # GS4 vocabulary that scored ZERO before: "Kohlberg's stages of moral development" and
        # "Attitude: content, structure, function and persuasion" are core syllabus topics that
        # matched nothing, so they resolved to a science style and became eligible for molecules.
        "moral", "attitude", "kohlberg", "persuasion", "human values", "value system",
        "public administration", "philosophy", "philosopher", "thinker", "upsc", "gs4",
    ],
    "ghibli_anime": [
        "story", "poem", "poetry", "literature", "novel", "fable", "mythology", "legend",
        "narrative", "prose", "folk tale", "moral of the story", "panchatantra",
    ],
    "bold_minimal": [
        "business", "finance", "marketing", "management", "entrepreneur", "startup", "productivity",
        "supply and demand", "profit", "investment",
    ],
}


# Styles whose content is HUMANITIES, never science: UPSC Ethics/GS4, history/polity/geography/
# economics, literature, business. Truth markers render an EXACT science object (molecule, reaction,
# periodic table, function graph, circuit, free-body diagram) — every one of those is simply WRONG on
# an ethics or history scene.
#
# The marker injectors (pipeline.visual_director, utils.auto_marker) are LLM calls whose only defence
# was a "DOMAIN GATE" sentence in the prompt asking the model to return null for non-science topics.
# A model asked nicely still emits a molecule now and then — which is exactly how chemistry ends up on
# a UPSC Ethics video. So the gate has to be CODE, not a request: for these styles we never call an
# injector at all, and strip any marker that arrives with the script. A molecule then becomes
# impossible rather than merely discouraged.
NON_STEM_STYLES: frozenset = frozenset({
    "editorial_illustrated",   # UPSC Ethics · GS4 · values · civics
    "upsc_infographic",        # history · polity · geography · economics
    "ghibli_anime",            # literature · story · mythology
    "bold_minimal",            # business · finance · management
})


# Subjects whose base style is a humanities one — derived from SUBJECT_BASE_STYLE rather than
# retyped, so adding a subject there can never leave this list silently stale. Covers ethics,
# values, gs4, civics, upsc AND history, geography, polity, economics, sociology, psychology,
# english, hindi, business studies, accountancy.
NON_STEM_SUBJECTS: frozenset = frozenset(
    subj for subj, base in SUBJECT_BASE_STYLE.items() if base in NON_STEM_STYLES
)


def _kw(*style_keys) -> tuple:
    """Flatten the topic keywords of several styles into one tuple (reuses STYLE_TOPIC_RULES —
    one source of truth for what a subject sounds like)."""
    out = []
    for k in style_keys:
        out.extend(STYLE_TOPIC_RULES.get(k, []))
    return tuple(out)


_HUMANITIES_KW = _kw("editorial_illustrated", "upsc_infographic", "ghibli_anime", "bold_minimal")
_STEM_KW = _kw("physics_intuition", "chemistry_molecular", "biology_cinematic",
               "kurzgesagt_vector", "whiteboard_doodle", "neon_cyber")


# Words that settle the question on their own. Every one is a humanities term that a genuine
# Physics/Chemistry/Maths/Biology script has no reason to use — unlike "war", "duty" or "justice",
# which science borrows as metaphor. One hit here means no science visuals, whatever else the text
# is flavoured with.
_DECISIVE_HUMANITIES_KW = (
    "ethics", "ethical", "morality", "moral", "virtue", "conscience", "probity", "integrity",
    "empathy", "compassion", "dilemma", "kohlberg", "attitude", "emotional intelligence",
    "civil servant", "public administration", "governance", "philosophy", "philosopher",
    "aptitude", "corruption", "human values", "value system", "upsc", "gs4",
)


def _kw_hits(keywords, blob: str) -> int:
    """Count keywords present as WHOLE WORDS.

    Plain `k in blob` silently matched inside longer words: "ion" fired on "administration",
    "function" and "persuasion"; "motion" fired on "emotional". "Emotional intelligence in
    administration" thus scored 2 science hits and 1 humanities hit, and a UPSC Ethics topic
    was ruled science by its own vocabulary.
    """
    return sum(1 for k in keywords if re.search(rf"\b{re.escape(k)}\b", blob))


def is_humanities_text(text: str = "") -> bool:
    """True when the CONTENT itself reads as humanities, whatever style got resolved.

    Needed because the style is not trustworthy on its own: the subject is optional, and with no
    subject select_style falls back to `academic_science` — a science preset. A UPSC Ethics script
    pushed (or regenerated) without a subject therefore resolves to a STEM style and would sail
    through a style-only gate. Overriding the base also needs >=2 keyword hits, so a title that
    says "Ethics" once does not save itself either. Judge the words instead: clear humanities
    signal and no stronger science signal means no science visuals.
    """
    blob = f" {(text or '').lower()} "
    if not blob.strip():
        return False
    # Decisive words settle it outright. Counting alone cannot: "Environmental ethics: our duty to
    # the climate and the ecosystem" scores 2 science hits against 1, yet is obviously an Ethics
    # video. A script that says "ethics" or "moral" is never a chemistry lesson.
    if _kw_hits(_DECISIVE_HUMANITIES_KW, blob):
        return True
    # Otherwise weigh the vocabulary, and let science win ties — the humanities lists carry words
    # science borrows as metaphor ("the atomic tug-of-war" hit "war"), and wrongly stripping a
    # chemistry video's periodic table is a real cost, not a safe default.
    hum = _kw_hits(_HUMANITIES_KW, blob)
    stem = _kw_hits(_STEM_KW, blob)
    return hum >= 1 and hum > stem


def allows_truth_markers(style: str = "", text: str = "", subject: str = "") -> bool:
    """True only when this video can genuinely contain an exact science object.

    Checked in order of authority:

    1. SUBJECT — decisive when supplied. It is the one fact the caller actually knows, and no
       keyword count may overrule it. This matters because select_style lets topic keywords
       override the subject's base style: "Climate change and the ecosystem of the Western Ghats"
       scores two science hits, flipping a GEOGRAPHY video to kurzgesagt_vector and re-opening a
       style-only gate. Geography is geography however science-flavoured its vocabulary.
    2. STYLE  — catches callers that pass no subject.
    3. TEXT   — catches a science style resolved from a humanities script (see is_humanities_text).
    """
    from subjects import science_visuals_allowed          # data-only package; no import cycle
    # A humanities subject settles it. A SCIENCE subject does not: the subject is metadata and can
    # be wrong, and a script about Kohlberg filed under "physics" is still an ethics script. So a
    # science subject only means "not blocked yet" — the text still gets a veto below. The gate
    # may block on any signal; no single signal may force it open.
    if science_visuals_allowed(subject) is False:
        return False
    if (style or "").strip().lower() in NON_STEM_STYLES:
        return False
    return not is_humanities_text(text)


def select_style(subject: str = "", text: str = "") -> str:
    """Best VISUAL_STYLE_PRESETS key for a topic: subject → base style, strong topic
    keywords (≥2 hits) override. Returns a key guaranteed to exist in the presets."""
    base = SUBJECT_BASE_STYLE.get((subject or "").strip().lower(), "academic_science")
    if base not in VISUAL_STYLE_PRESETS:
        base = "academic_science"
    blob = f" {(text or '').lower()} "
    best, best_score = base, 1               # base prior — a topic style must beat this
    for style, kws in STYLE_TOPIC_RULES.items():
        if style not in VISUAL_STYLE_PRESETS:
            continue
        score = sum(1 for kw in kws if kw in blob)
        if style == base:
            score += 1                       # base reinforces itself, never loses a tie
        if score > best_score:
            best, best_score = style, score
    return best

# ── TTS voice + delivery per style ───────────────────────────────────────────
# Gemini TTS accepts natural-language delivery direction (a "style prompt"), which
# is the single biggest quality lever — it turns flat read-aloud into a directed
# performance. Each style maps to a fitting prebuilt voice + a delivery instruction.
# Override the whole thing with GEMINI_TTS_VOICE env if you want one fixed voice.
# ── Narration profiles (accent + language) ───────────────────────────────────
# A profile drives BOTH the script language Phase 2 writes AND how Phase 3 TTS
# speaks it. Accents (Indian/British/American) keep an English script; Hindi and
# Hinglish change the script language itself (so subtitles match the audio).
#   script_lang   → injected into the Phase 2 system prompt (what language to write)
#   tts_directive → woven into the Gemini TTS delivery prompt (how to speak)
#   whisper_lang  → ASR language for subtitle transcription
NARRATION_PROFILES: dict = {
    "indian_english": {
        "label": "Indian English",
        "script_lang": "English",
        "tts_directive": "speaking in a natural, clear Indian English accent",
        "whisper_lang": "en", "use_asr": False, "sub_font": "Arial",
        "voice": "Charon",
    },
    "british_english": {
        "label": "British English",
        "script_lang": "English",
        "tts_directive": "speaking in a refined British English (Received Pronunciation) accent",
        "whisper_lang": "en", "use_asr": False, "sub_font": "Arial",
        "voice": "Charon",
    },
    "american_english": {
        "label": "American English",
        "script_lang": "English",
        "tts_directive": "speaking in a neutral American English accent",
        "whisper_lang": "en", "use_asr": False, "sub_font": "Arial",
        "voice": "Charon",
    },
    "hindi": {
        "label": "Hindi",
        "script_lang": "Hindi, written in Devanagari script (natural spoken Hindi, not overly formal)",
        "tts_directive": "speaking naturally and fluently in Hindi",
        # ASR (Whisper base) is unreliable for Hindi (wrong script) — build subtitles
        # from the known Devanagari script text instead, rendered with a Devanagari font.
        "whisper_lang": "hi", "use_asr": False, "sub_font": "Noto Sans Devanagari",
        "voice": "Kore",
    },
    "hinglish": {
        "label": "Hinglish",
        "script_lang": ("Hinglish — a natural conversational mix of Hindi and English as spoken by "
                        "young urban Indians, written in Roman (English) script "
                        "(e.g. 'Yeh concept bahut interesting hai, let's understand it step by step')"),
        "tts_directive": "speaking in a natural Indian accent, blending Hindi and English casually",
        # Roman script but Hindi words → ASR mis-hears; use the known text.
        "whisper_lang": "en", "use_asr": False, "sub_font": "Arial",
    },
}
NARRATION_LANGUAGE: str = os.getenv("NARRATION_LANGUAGE", "indian_english")


def narration_profile() -> dict:
    """Active narration profile (falls back to Indian English)."""
    return NARRATION_PROFILES.get(NARRATION_LANGUAGE, NARRATION_PROFILES["indian_english"])


TTS_DEFAULT = {
    "voice": "Charon",
    "tone": "Read this aloud as a clear, confident narrator with a natural, measured pace",
}

# TTS request pacing — the key pool shares one project's per-minute quota, so we
# pace calls below the model RPM instead of bursting (which trips 429 → silent
# scenes). Tunable via env. ~1 call/sec sustained with a small burst is safe for
# gemini-2.5-flash-preview-tts; raise if the keys are in SEPARATE projects.
TTS_RATE_PER_SEC = float(os.getenv("TTS_RATE_PER_SEC", "1.0"))
TTS_BURST = float(os.getenv("TTS_BURST", "3"))
# Self-healing: how many extra rounds to regenerate any scene that fell back to
# silence, and how long to cool down between rounds (lets the quota window reset).
TTS_HEAL_ROUNDS = int(os.getenv("TTS_HEAL_ROUNDS", "3"))
TTS_HEAL_COOLDOWN_SEC = float(os.getenv("TTS_HEAL_COOLDOWN_SEC", "20"))
TTS_STYLE_PRESETS: dict = {
    "editorial_collage":  {"voice": "Puck",   "tone": "Read this aloud with bold, punchy, high-energy delivery — fast-paced, confident and snappy, like a premium editorial explainer"},
    "neon_cyber":         {"voice": "Fenrir", "tone": "Read this aloud with a sleek, confident, energetic tech delivery — crisp and modern, like a premium product launch"},
    "vintage_print":      {"voice": "Puck",   "tone": "Read this aloud with a warm, characterful, upbeat retro delivery — friendly and lively"},
    "bold_minimal":       {"voice": "Charon", "tone": "Read this aloud with a calm, confident, premium corporate delivery — clear, measured and modern"},
    "academic_science":   {"voice": "Charon", "tone": "Read this aloud as a clear, authoritative science educator — measured pace, confident and articulate, with crisp diction"},
    "cinematic_portrait": {"voice": "Aoede",  "tone": "Read this aloud as a warm, intimate narrator — natural, reflective, unhurried, with genuine feeling"},
    "warm_documentary":   {"voice": "Aoede",  "tone": "Read this aloud as a warm, nostalgic documentary narrator — gentle, reverent and contemplative"},
    "ghibli_anime":       {"voice": "Leda",   "tone": "Read this aloud as a warm, gentle storyteller narrating a magical fable — soft, wonder-filled and soothing"},
    "dark_cinematic":     {"voice": "Charon", "tone": "Read this aloud as a deep, dramatic documentary narrator — measured, suspenseful and weighty, with gravitas"},
    "cold_thriller":      {"voice": "Fenrir", "tone": "Read this aloud in a tense, hushed, urgent tone — clipped, serious and controlled"},
    "whiteboard_doodle":  {"voice": "Charon", "tone": "Read this aloud as a friendly teacher working through a problem at the board — warm, clear, step-by-step, patient and encouraging"},
}
