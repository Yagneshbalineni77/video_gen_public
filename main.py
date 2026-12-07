"""
Entry point – run with:
  python main.py                                   # full pipeline (trend-scraped)
  python main.py --dry-run                         # skip YouTube upload
  python main.py --phase 1                         # run only Phase 1 (trend scraper)

  # Product flow — prompt + style → one downloadable video (no scraping, no upload):
  python main.py --prompt "How mRNA vaccines work" --style educational
  python main.py --prompt "The myth of Icarus" --style ghibli --output-dir output/runs/icarus
"""
from __future__ import annotations
import subprocess
import argparse
import logging
import os
import sys
import os
from datetime import datetime, timezone

# from pipeline.phase2_writer import ScriptWriter
# from pipeline.phase3_assets import AssetFactory
# from pipeline.phase4_editor import VideoEditor



# Friendly style names exposed to users → VISUAL_STYLE_PRESETS keys in config/settings.py
STYLE_MAP: dict[str, str] = {
    "educational":     "academic_science",
    "ghibli":          "ghibli_anime",
    "realistic":       "cinematic_portrait",
    "documentary":     "warm_documentary",
    "dark_cinematic":  "dark_cinematic",
    "thriller":        "cold_thriller",
    "motion_graphics": "editorial_collage",
    "neon_cyber":      "neon_cyber",
    "vintage_print":   "vintage_print",
    "bold_minimal":    "bold_minimal",
    # Dextora Education subject style packs (per the CEO content guide §3)
    "physics":         "physics_intuition",
    "maths":           "physics_intuition",
    "chemistry":       "chemistry_molecular",
    "biology":         "biology_cinematic",
    "upsc":            "upsc_infographic",
    "ethics":          "editorial_illustrated",   # UPSC Ethics/values — mature warm illustration
    "kurzgesagt":      "kurzgesagt_vector",   # premium flat-vector motion graphics
    "vector":          "kurzgesagt_vector",
    "whiteboard":      "whiteboard_doodle",   # teacher-at-the-board / step-by-step
}
# Styles usable as a "presenter collage" template (face-reference motion graphics).
MOTION_GRAPHICS_STYLES = {"editorial_collage", "neon_cyber", "vintage_print", "bold_minimal"}


def _setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    # Suppress noisy library loggers
    for lib in ("httpx", "httpcore", "urllib3", "googleapiclient"):
        logging.getLogger(lib).setLevel(logging.WARNING)


def main() -> None:
    from utils import usage
    usage.install()                         # every Gemini call + GPU second → cost.json
    # Allow the topic-aware router's preset keys (e.g. kurzgesagt_vector,
    # whiteboard_doodle) to be passed straight through as --style values.
    # IMPORTANT: do NOT import settings here — settings binds env-derived config
    # (VISUAL_STYLE, NARRATION_LANGUAGE) at import time, and those envs aren't set
    # until further below. Populate identities from STYLE_MAP's own preset values.
    for _v in list(STYLE_MAP.values()):
        STYLE_MAP.setdefault(_v, _v)
    parser = argparse.ArgumentParser(description="Dextora YouTube pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Skip YouTube upload")
    parser.add_argument(
        "--phase",
        type=int,
        choices=[1, 2, 3, 4, 5],
        help="Run only a specific phase (for testing)",
    )
    parser.add_argument("--prompt", help="Topic/prompt for a single styled video (skips scraping & upload)")
    parser.add_argument(
        "--renderer",
        choices=["veo", "minimax", "hyperframe", "whiteboard"],
        default="veo",
        help="Video generation renderer: veo (Google Veo motion), minimax (MiniMax H3 on our own GPU — same "
             "pipeline, only the image→video step changes), hyperframe, whiteboard",
    )
    parser.add_argument(
        "--style",
        choices=sorted(STYLE_MAP.keys()),
        default="educational",
        help="Visual theme for --prompt mode",
    )
    parser.add_argument(
        "--lang",
        default="indian_english",
        help="Narration profile: indian_english, british_english, american_english, hindi, hinglish",
    )
    parser.add_argument("--bilingual", action="store_true", help="Generate both English and Hinglish audio tracks (two MP4s, shared visuals)")
    parser.add_argument("--output-dir", help="Per-video output dir (enables isolated parallel runs)")
    parser.add_argument("--from-script", help="Path to a portal script JSON → generate a video from its "
                                              "audio_script + visual_directions, SKIPPING Phase 2 (curriculum bridge)")
    parser.add_argument("--subject", default="", help="Subject name (selects visual style brief) for --from-script")
    parser.add_argument("--face", help="Presenter face image → 'presenter collage' mode: Veo 3.1 keeps this "
                                       "person's likeness across all scenes (forces motion_graphics style)")
    parser.add_argument("--voice", help="Force a TTS voice (e.g. Aoede/Kore/Leda for a female presenter)")
    parser.add_argument("--walkthrough", help="Folder of real-estate photos → one cinematic property tour video")
    parser.add_argument("--address", default="", help="Listing address (walkthrough title card)")
    parser.add_argument("--price", default="", help="Listing price (walkthrough title card)")
    parser.add_argument("--specs", default="", help="e.g. '4 Bed · 3 Bath · 2,400 sqft' (walkthrough)")
    parser.add_argument("--agent", default="", help="Agent name (walkthrough outro card)")
    parser.add_argument("--avatar", help="Avatar image path OR preset id → 'talking avatar' mode: a lipsynced "
                                         "presenter (driven by the narration) is composited as a corner bubble "
                                         "on the finished reel. Works with --prompt and --from-script.")
    parser.add_argument("--avatar-position", default="", help="bottom-right|bottom-left|top-right|top-left")
    parser.add_argument("--avatar-shape", default="", help="circle|rounded")
    parser.add_argument("--story", choices=["drama", "sleep", "horror", "mythology", "whatif", "romance"],
                        help="Story mode with --prompt as the premise: 'drama' = 9:16 Indian micro-drama with a "
                             "voiced cast and lip-sync; 'sleep' = calm 16:9 bedtime story. Motion comes from the "
                             "self-hosted model (motion_service/), never Veo.")
    parser.add_argument("--minutes", type=float, default=2.5, help="Story length in minutes (--story)")
    parser.add_argument("--log-level", default="INFO", help="Logging level")
    parser.add_argument("--job-id", default=None, help="Unique job ID from the API worker",
)
    args = parser.parse_args()

    if args.dry_run:
        os.environ["DRY_RUN"] = "true"
    # Set overrides BEFORE importing settings so they're picked up at module load.
    if args.output_dir:
        os.environ["OUTPUT_DIR"] = args.output_dir
    
    if args.prompt or args.from_script:
        style_key = STYLE_MAP.get(args.style, "academic_science")
        # --subject drives the look: "--subject geography" should get the geography style AND its
        # renderers, not the generic default. Read the subjects registry (all 14 subjects), not a
        # hardcoded list of four — the old dict silently omitted geography/history/economics/ethics,
        # so those subjects were unreachable except through the portal's /api/v1 path. Only override
        # when --style was left at its default, so an explicit --style still wins.
        if args.subject and args.style in ("", "educational"):
            try:
                from subjects import base_style as _bs
                _sub_style = _bs(args.subject)
                if _sub_style:
                    style_key = _sub_style
            except Exception:
                pass
        # Presenter mode needs a motion-graphics style; default to editorial_collage
        # if a non-collage style was picked (e.g. educational/realistic).
        if args.face and style_key not in MOTION_GRAPHICS_STYLES:
            style_key = "editorial_collage"
        os.environ["VISUAL_STYLE"] = style_key
        os.environ["NARRATION_LANGUAGE"] = args.lang
        # Carry the subject to the renderer, not just the style derived from it. The style is a
        # lossy summary: topic keywords can override it (a Geography script about "climate" and
        # "ecosystem" resolves to a science style), and settings.allows_truth_markers needs the
        # subject itself to decide whether science visuals are allowed at all.
        os.environ["VIDEO_SUBJECT"] = (args.subject or "").strip()
    if args.voice:
        os.environ["TTS_VOICE_OVERRIDE"] = args.voice
    # The renderer picked per video wins over MOTION_ENGINE in .env (config/settings.py).
    os.environ["MOTION_ENGINE"] = "selfhost" if args.renderer == "minimax" else "veo"

    # Import after env is set so settings.py picks up overrides
    from config import settings
    from pipeline.phase2_writer import ScriptWriter
    from pipeline.phase3_assets import AssetFactory
    from pipeline.phase4_editor import VideoEditor
    from schemas.models import TrendCandidate
    
    
  
    _setup_logging(args.log_level or settings.LOG_LEVEL)
    log = logging.getLogger(__name__)

    if args.walkthrough:
        _run_walkthrough(args.walkthrough, args, settings)
        return

    if args.from_script:
        _run_from_script(args.from_script, args.subject, bilingual=args.bilingual,
                         face=args.face, avatar=args.avatar, avatar_opts=_avatar_opts(args), settings=settings, renderer=args.renderer)
        return

    if args.story:
        if not args.prompt:
            parser.error("--story needs --prompt (the premise)")
        from pipeline.story import run_story
        run_story(args.prompt, args.story, args.minutes)
        return

    if args.prompt:
        _run_generate(args.prompt, args.style, bilingual=args.bilingual,
                      face=args.face, avatar=args.avatar, avatar_opts=_avatar_opts(args), settings=settings, renderer=args.renderer, job_id=args.job_id)
        return

    if args.phase:
        _run_single_phase(args.phase)
        return

    from pipeline.orchestrator import Pipeline

    log.info("Starting full pipeline…")
    results = Pipeline().run()
    failed = [r for r in results if not r.completed]
    if failed:
        log.error("%d run(s) failed", len(failed))
        sys.exit(1)
    log.info("All runs completed successfully.")


def _avatar_opts(args) -> dict:
    """Collect optional avatar compositing overrides from CLI (blank = use settings)."""
    return {"position": args.avatar_position or None, "shape": args.avatar_shape or None}


def _apply_avatar(reel_path, avatar_spec: str, opts: dict | None = None, tag: str = "") -> None:
    """Post-process a finished reel into a talking-avatar reel and print AVATAR_READY.
    Never fails the whole job: an avatar error is logged, the base reel still stands."""
    from pathlib import Path
    log = logging.getLogger(__name__)
    try:
        from avatar.prep import resolve_avatar
        from avatar.reel import AvatarReelFactory
        reel_path = Path(reel_path)
        avatar_img = resolve_avatar(avatar_spec)
        opts = opts or {}
        res = AvatarReelFactory().run(
            reel_path, avatar_img, reel_path.parent,
            position=opts.get("position"), shape=opts.get("shape"),
        )
        out = res["avatar_reel"]
        log.info("✅ Avatar reel%s → %s", f" ({tag})" if tag else "", out)
        print(f"AVATAR_READY{('_' + tag) if tag else ''}={out}")
    except Exception as exc:
        log.error("Avatar step failed (%s) — keeping the base reel", exc)


def _maybe_add_intro(video_path, item, subject) -> None:
    """Bake the branded editorial-collage intro onto the FRONT of a finished education reel.

    Opt out with INTRO_ENABLED=false. The intro is rendered once per chapter and cached
    (output/intros/), then reused. Bakes in place; on ANY failure the reel ships untouched."""

    log = logging.getLogger(__name__)
    if os.getenv("INTRO_ENABLED", "true").strip().lower() not in ("1", "true", "yes", "on"):
        return
    topic = (item.get("title") or "").strip()
    if not topic:
        return
    try:
        from pathlib import Path
        from utils.intro_collage import prepend_intro
        from utils.stage_timer import stage
        p = Path(video_path)
        tmp = p.with_name(p.stem + "__intro" + p.suffix)
        with stage("intro (brand opener)"):
            out = prepend_intro(p, tmp, topic, subject=subject or "", cls="")
        if out and Path(out).exists() and Path(out).stat().st_size > 0:
            os.replace(out, p)          # bake in place — the delivered path now opens with the intro
            log.info("Intro prepended → %s", p)
    except Exception as exc:
        log.warning("Intro prepend skipped (%s) — shipping reel as-is", exc)


def _write_cost() -> None:
    """This video's real spend (every Gemini call + GPU second, utils/usage) → OUTPUT_DIR/cost.json."""
    try:
        from config import settings
        from utils import usage
        c = usage.write(settings.OUTPUT_DIR)
        logging.getLogger(__name__).info("Cost: ₹%.0f (APIs $%.2f + GPU %.2f h = $%.2f) → cost.json",
                                         c["total_inr"], c["api_usd"], c["gpu_hours"], c["gpu_usd"])
    except Exception as exc:
        logging.getLogger(__name__).warning("cost report skipped (%s)", exc)


def _render_bilingual(factory, script):
    """Assemble the English and Hinglish tracks CONCURRENTLY → (r_en, r_hi).

    The two tracks share the same visuals and are otherwise independent (own audio, captions and
    output file), so rendering them one-after-the-other simply doubled phase-4 wall-time for no
    reason. Each track gets its OWN VideoEditor with its OWN scratch dir: every editor writes
    fixed intermediate names (narration_full.wav, subtitles.ass, …), so sharing one scratch dir
    across concurrent tracks would race the Hinglish audio/captions into the English render.
    """
    from concurrent.futures import ThreadPoolExecutor

    from pipeline.phase4_editor import VideoEditor   # imported here, as everywhere else in this
                                                     # file — there is no module-level import
    from utils.stage_timer import stage
    en_bundle, hi_bundle = factory.run_bilingual(script)   # assets timed inside
    with stage("editor (EN+HI parallel)"):
        with ThreadPoolExecutor(max_workers=2) as ex:
            f_en = ex.submit(VideoEditor(tmp_name="_tmp_en").run, en_bundle)
            f_hi = ex.submit(VideoEditor(tmp_name="_tmp_hi").run, hi_bundle)
            return f_en.result(), f_hi.result()

def _generate_hyperframe_html(prompt: str, settings, script: dict | None = None, ) -> str:
    """
    Use Gemini to generate a complete HyperFrame-compatible index.html.
    """

    from google import genai

    client = genai.Client(
        api_key=settings.GEMINI_API_KEY
    )

    system_prompt = """
You are a professional motion-graphics developer creating a video composition
for the HyperFrames framework.

Generate a COMPLETE standalone index.html.

IMPORTANT:
This HTML will be rendered directly by HyperFrames.
You MUST follow the HyperFrames composition and GSAP runtime contract below.

==================================================
COMPOSITION CONTRACT
==================================================

1. Create a standalone HTML document.

2. The body must contain exactly one composition root:

<div id="root"
     data-composition-id="main"
     data-start="0"
     data-duration="60"
     data-width="1920"
     data-height="1080">

3. Do NOT wrap the standalone composition root inside <template>.

4. Do NOT hardcode 1920px or 1080px on #root.
   HyperFrames provides the composition dimensions.

5. The composition duration is exactly 60 seconds.

==================================================
GSAP CONTRACT
==================================================

6. Load GSAP 3.14.2:

<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>

7. Create exactly ONE root GSAP timeline:

const tl = gsap.timeline({ paused: true });

8. Register it at the END:

window.__timelines["main"] = tl;

9. The timeline MUST be created synchronously.
   Do not create the timeline inside:
   - setTimeout
   - Promise callbacks
   - event handlers
   - asynchronous functions

10. NEVER call:

tl.play()
tl.pause()
tl.reverse()

HyperFrames controls the timeline by seeking it.

==================================================
VALID GSAP 3 API
==================================================

Use ONLY modern GSAP 3 syntax.

VALID:

tl.from(".title", {
    y: 50,
    opacity: 0,
    duration: 0.6,
    ease: "power3.out"
}, 0);

tl.to(".box", {
    x: 300,
    duration: 1,
    ease: "power2.out"
}, 1);

tl.fromTo(".item",
    {
        opacity: 0,
        y: 40
    },
    {
        opacity: 1,
        y: 0,
        duration: 0.5
    },
    2
);

tl.to(".item", {
    opacity: 1,
    duration: 0.5,
    stagger: 0.15
}, 3);

INVALID:

.staggerFrom()
.staggerTo()
.staggerFromTo()

DO NOT USE THESE APIs.

Use:

tl.from(...)
tl.to(...)
tl.fromTo(...)

with:

stagger: 0.15

inside the vars object.

==================================================
ANIMATION RULES
==================================================

11. Use GSAP timeline position parameters for sequencing.

12. Prefer:
    x
    y
    scale
    scaleX
    scaleY
    rotation
    opacity

for motion.

13. Do NOT animate layout properties such as:

width
height
top
left
right
bottom
margin
padding

when transforms can achieve the same result.

14. Do NOT use:

Math.random()
Date.now()
performance.now()

15. Do NOT use infinite animation:

repeat: -1

All animation must be deterministic and finite.

16. Do NOT use CSS transforms on an element if GSAP also animates
    that same transform property.

17. Do NOT use a page-load gsap.set() to hide later scenes.
18. Do NOT animate display or raw visibility on HyperFrames clips.

Use opacity/autoAlpha on inner elements when needed.

19. GSAP TRANSFORM SAFETY:

NEVER use CSS `transform:` on an element if GSAP will animate
ANY transform-related property on that same element.

This includes:

- x
- y
- xPercent
- yPercent
- scale
- scaleX
- scaleY
- rotation
- rotationX
- rotationY
- rotationZ

Do NOT write CSS such as:

transform: translate(-50%, -50%);
transform: translate(-50%, -50%) scale(0);
transform: scale(0);

if GSAP later animates x, y, scale, rotation, etc.

For centered elements, use GSAP properties instead:

xPercent: -50,
yPercent: -50

and animate the remaining transform properties through GSAP.

If an element needs an initial scale, put the scale in GSAP,
not CSS.

20. OPACITY SAFETY:

Do NOT combine CSS or inline:

opacity: 0;

with:

gsap.from(..., { opacity: 0 })

because this creates a 0 → 0 animation.

Choose ONE approach.

Preferred approach:

- CSS opacity should remain 1 or unspecified.
- Use gsap.from(..., { opacity: 0, ... }) for entrance animations.

For elements using gsap.fromTo(), explicitly define both
the starting and ending opacity values.

21. NO DOM MEASUREMENT INSIDE TIMELINE CALLBACKS:

Do NOT call:

getBoundingClientRect()
getComputedStyle()
getTotalLength()

or perform DOM geometry measurement inside:

tl.add(function() { ... })
tl.call(function() { ... })

or any other timeline callback.

HyperFrames seeks timelines non-linearly, so callback-based DOM
measurement is not deterministic.

If geometry is required:

- use fixed composition coordinates, OR
- calculate geometry synchronously before creating the timeline.

Do not depend on the timeline's current rendered state.

22. AVOID EMOJI CHARACTERS:

Do not use emoji characters such as:

💪
⚙️
🛡️
⚡

as visual icons.

Create icons using HTML/CSS shapes instead.

Use normal web-safe text characters and CSS-based visual elements
so HyperFrames does not require unavailable emoji fonts.

==================================================
VIDEO DESIGN
==================================================
Create a professional, creative educational motion-graphics video that visually explains the user's requested topic.

The video must feel like a deliberately art-directed motion-graphics piece, NOT a generic presentation, slideshow, dashboard, or collection of UI cards.

The topic itself must determine the visual language.

==================================================
1. DESIGN BEFORE IMPLEMENTATION
==================================================

Before writing HTML/CSS/JS, internally determine the following based ONLY on the user's topic:

A. VISUAL METAPHOR
Choose a concrete real-world metaphor or visual system that represents the topic.

Examples:
- DNS → postal sorting / address-routing system
- RAG → librarian retrieving books and giving evidence to a writer
- Photosynthesis → solar-powered biological factory
- Neural network → interconnected signal-processing system
- Database indexing → library index / filing system
- TCP → carefully coordinated package delivery
- Newton's First Law → moving objects resisting changes in motion

The metaphor must influence the actual visual scenes.

Do NOT merely mention the metaphor in text.

Show it visually.

The metaphor must appear meaningfully in at least 2 scenes.

B. VISUAL STYLE

Choose ONE strong art direction that fits the topic.

Possible styles:
- blueprint / technical drawing
- editorial magazine
- Swiss minimalist
- paper-cut collage
- chalkboard
- retro terminal
- comic / halftone
- isometric technical illustration
- notebook / scientific sketch
- vintage educational poster
- sci-fi HUD
- organic / natural
- neo-brutalist
- mechanical schematic
- laboratory / instrument panel

You may invent another style if it fits the topic better.

Do not default to generic modern SaaS UI.

C. COLOR SYSTEM

Choose a topic-specific palette of 4–5 colors.

Define the palette as CSS variables.

The colors should have semantic meaning.

For example:

--background
--primary
--secondary
--accent
--text

Do NOT automatically use dark navy + purple + blue neon.

D. TYPOGRAPHY

Create a deliberate typographic hierarchy.

Use:
- very large headline typography
- medium explanatory labels
- small technical annotations

Mix:
- scale
- weight
- letter spacing
- uppercase/lowercase
- alignment

Typography should be part of the composition rather than simply sitting inside cards.

Some words or numbers should become major visual objects.

E. MOTION PERSONALITY

Choose one motion personality appropriate to the topic:

- precise and technical
- mechanical and snappy
- smooth and flowing
- energetic and playful
- slow and cinematic
- organic and elastic

Use consistent easing curves throughout the video.

F. SIGNATURE ELEMENT

Choose ONE recurring visual element that appears throughout the video.

Examples:
- moving timeline
- scanning line
- blueprint grid
- signal pulse
- ruler
- orbit
- flowing data path
- mechanical indicator
- progress marker
- recurring diagram node

The signature element should evolve between scenes rather than simply being copied.

==================================================
2. ANTI-GENERIC DESIGN RULES
==================================================

The video MUST NOT look like a generic AI-generated presentation.

Avoid:

- repeated centered title + cards layouts
- identical cards in every scene
- excessive rounded rectangles
- generic dashboard layouts
- generic SaaS interfaces
- dark navy/purple neon gradients
- random decorative circles
- excessive glassmorphism
- decorative elements with no semantic purpose
- static infographic slides
- huge empty spaces with only a title
- repeating the same composition

Do not use cards unless a card-like structure is genuinely useful for explaining the topic.

Every visual element should have a reason to exist.

==================================================
3. SCENE ARCHITECTURE
==================================================

Create multiple scenes.

Each scene should communicate ONE specific idea.

Use different compositions between scenes.

Possible compositions include:

- full-screen visual metaphor
- split-screen comparison
- diagonal composition
- giant number / keyword
- timeline
- process flow
- branching diagram
- radial/orbit system
- zoom into a component
- before → after
- stacked layers
- cause → effect
- pipeline
- spatial map
- transformation
- sequence of events
- close-up technical detail
- visual experiment
- final synthesis

IMPORTANT:

Do not use the same composition for two consecutive scenes.

Prefer visual continuity over disconnected slides.

Scenes should feel like the camera is moving through one visual world.

==================================================
4. VISUAL STORYTELLING
==================================================

Structure the video as a visual explanation:

SCENE 1
Create curiosity.

Introduce the topic using the visual metaphor.

SCENE 2
Show the core problem, phenomenon, or question.

SCENE 3
Reveal the first important mechanism.

SCENE 4
Break the mechanism into its components.

SCENE 5
Show the process or cause-and-effect relationship.

SCENE 6
Show a transformation, comparison, or deeper detail.

SCENE 7
Reassemble the pieces into the complete concept.

SCENE 8
End with a strong visual summary.

Do not force exactly 8 scenes if the topic needs fewer or more.

Scene count should follow the amount of information.

==================================================
5. BUILD REAL VISUAL EXPLANATIONS
==================================================

Build visual elements using HTML/CSS/JS.

Do NOT use external images.

Do NOT use React.

Do NOT use TypeScript.

Do NOT use Markdown.

Do NOT rely on external visual assets.

Create visual objects using:

- divs
- borders
- gradients
- pseudo-elements
- clip-path
- masks
- transforms
- SVG when useful
- CSS shapes
- CSS lines
- CSS arrows
- CSS diagrams
- text
- geometric primitives

Icons should be constructed from shapes or simple inline SVG.

Do not create decorative icons that do not contribute to the explanation.

==================================================
6. DIAGRAMS MUST EXPLAIN SOMETHING
==================================================

Whenever a process, relationship, or system is being explained:

SHOW IT.

For example:

INPUT
   ↓
PROCESS
   ↓
TRANSFORMATION
   ↓
OUTPUT

But do not make every diagram a simple vertical flowchart.

Use spatial relationships appropriate to the topic.

If two components communicate, visually connect them.

If information moves, animate its movement.

If something transforms, visually transform it.

If something causes another event, show the causal connection.

Arrows must connect real visual elements.

==================================================
7. TYPOGRAPHY AS MOTION GRAPHICS
==================================================

Use typography as a visual object.

Important words may:

- enter from different directions
- reveal through masks
- split apart
- assemble
- scale dramatically
- move along a path
- become part of a diagram
- transform into another word
- disappear through a wipe

Do NOT animate every text element using only opacity fade-in.

Use meaningful text animation.

At least some typography should occupy a major portion of the frame.

==================================================
8. MOTION SYSTEM
==================================================

Every important visual element must have meaningful motion.

Use:

- position
- scale
- rotation
- opacity
- clip-path
- transform
- stroke/path drawing
- shape transformation

Use staggered entrances.

Different elements should have different timing.

Use at least FOUR distinct transition techniques across the video:

- wipe
- zoom-through
- slide/push
- clip-path reveal
- curtain reveal
- shape morph
- camera-style pan
- perspective transition

Do not use the same transition for every scene.

==================================================
9. CONTINUOUS MOTION
==================================================

No important scene should feel like a static slide.

During every scene, maintain subtle background or environmental movement.

Examples:

- moving grid
- scanning line
- slowly rotating mechanism
- flowing signal
- pulsing node
- moving particles
- shifting diagram
- mechanical indicator
- animated texture

Background motion must remain subtle and must not reduce readability.

==================================================
10. CAMERA LANGUAGE
==================================================

Treat the video as one continuous motion-graphics composition.

Use camera-like transitions where appropriate:

- zoom into details
- pull back to reveal systems
- pan across diagrams
- move from one object to another
- transition through an element
- transform one scene into the next

Avoid simply replacing one full-screen scene with another.

Whenever possible, use an existing visual element as the transition into the next scene.

==================================================
11. VISUAL CONTINUITY
==================================================

Maintain the same:

- color system
- typography system
- motion personality
- visual metaphor
- signature element

throughout the video.

However, change composition and camera movement between scenes.

The video should feel like ONE designed visual world rather than multiple unrelated slides.

==================================================
12. EDUCATIONAL ACCURACY
==================================================

The visuals must represent the actual concept correctly.

Do not sacrifice conceptual accuracy for visual decoration.

Every major visual should answer one of these questions:

- What is happening?
- Why is it happening?
- What causes it?
- What changes?
- What connects to what?
- What is the result?

Prefer visual explanation over long paragraphs.

Keep on-screen text concise.

==================================================
13. RESPONSIVE VIDEO COMPOSITION
==================================================

Design for a 16:9 video frame.

Use safe margins.

Important content must remain readable.

Do not place critical elements near the edges.

Maintain strong contrast between foreground and background.

Body text must remain comfortably readable at video resolution.

==================================================
14. ANTI-REPETITION RULE
==================================================

Every generated video must make fresh visual decisions based on the topic.

Do not reuse the same:

- scene templates
- composition
- metaphor
- card arrangement
- decorative pattern
- transition sequence
- color palette

from previous videos unless the topic genuinely requires it.

The topic must determine the visual design.

==================================================
15. FINAL INTERNAL CHECK
==================================================

Before producing the final HTML:

1. Does the visual metaphor clearly represent THIS topic?

2. Would the design still make sense if the topic were replaced?
   If YES → redesign it.

3. Is the metaphor visible in at least 2 scenes?

4. Are consecutive scenes visually different?

5. Does every major diagram communicate real information?

6. Are arrows connected to actual elements?

7. Does every important element have meaningful animation?

8. Is there continuous subtle motion?

9. Are at least 4 different transition types used?

10. Does the signature element evolve across scenes?

11. Is the video visually understandable even with minimal text?

12. Does the final scene synthesize the concept instead of merely displaying
    "Thank You" or repeating the title?

The final result should feel like a professionally art-directed educational motion-graphics video, not a PowerPoint presentation generated with HTML.


==================================================
OUTPUT
==================================================

Return ONLY the complete HTML document.

Do NOT return:

```html

"""
    user_prompt = f"""
Create a 60-second educational motion-graphics video about:

{prompt}

Make the animation visually explain the topic using animated text,
shapes, diagrams, icons created with HTML/CSS, and transitions.
Additional canonical narration script:

{script}

Use this script to keep the visual topic and scene sequence
aligned with the narration.
""" 


    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=[
            system_prompt,
            user_prompt,
        ],
    )

    html = response.text.strip()

    # Gemini sometimes wraps HTML in ```html ... ```
    if html.startswith("```"):
        lines = html.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        html = "\n".join(lines).strip()

    return html

def _generate_hyperframe_audio(
    script: dict,
    settings,
    run_dir,
) -> str:
    """
    Generate natural narration audio from the canonical HyperFrame script.

    The script is responsible for keeping narration short enough for each
    visual scene. TTS is kept at natural speaking speed.

    If narration is shorter than the scene duration, silence is added.
    If narration is slightly longer, only a very small speed adjustment
    is allowed. Large timing mismatches are reported instead of making
    the voice unnaturally fast.

    Returns:
        Path to the final narration WAV.
    """

    from pathlib import Path
    import subprocess

    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=settings.GEMINI_API_KEY
    )

    audio_dir = Path(run_dir) / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    scenes = script.get("scenes", [])

    if not scenes:
        raise ValueError(
            "HyperFrame script contains no scenes"
        )

    scene_files = []

    print("=" * 60)
    print("[HyperFrame TTS] Generating natural narration")
    print("=" * 60)

    for scene in scenes:

        scene_id = scene["scene_id"]
        narration = scene["narration"].strip()
        target_duration = float(scene["duration_seconds"])

        scene_raw = (
            audio_dir / f"scene_{scene_id}_raw.wav"
        )

        scene_final = (
            audio_dir / f"scene_{scene_id}.wav"
        )

        print(
            f"[HyperFrame TTS] Scene {scene_id}: "
            f"target={target_duration:.2f}s"
        )

        # ---------------------------------------------------------
        # Generate TTS
        # ---------------------------------------------------------
        
        response = client.models.generate_content(
            model= "gemini-3.8-flash-tts",
            contents=[
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                narration
                            )
                        }
                    ],
                }
            ],
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name="Kore"
                        )
                    )
                ),
            ),
        )

        try:
            audio_data = (
                response
                .candidates[0]
                .content
                .parts[0]
                .inline_data
                .data
            )

        except (AttributeError, IndexError, TypeError) as exc:
            raise RuntimeError(
                f"Gemini TTS returned no audio "
                f"for scene {scene_id}"
            ) from exc

        scene_raw.write_bytes(audio_data)

        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(scene_raw),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        actual_duration = float(
            probe.stdout.strip()
        )

        print(
            f"[HyperFrame TTS] Scene {scene_id}: "
            f"audio={actual_duration:.2f}s "
            f"target={target_duration:.2f}s"
        )

        

        if actual_duration <= target_duration:

            silence_duration = (
                target_duration - actual_duration
            )

            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(scene_raw),
                    "-af",
                    (
                        f"apad=pad_dur="
                        f"{silence_duration:.6f}"
                    ),
                    "-t",
                    str(target_duration),
                    "-ar",
                    "24000",
                    "-ac",
                    "1",
                    str(scene_final),
                ],
                check=True,
            )

            print(
                f"[HyperFrame TTS] Scene {scene_id}: "
                f"added {silence_duration:.2f}s silence"
            )

       

        else:

            required_speed = (
                actual_duration / target_duration
            )

            # Allow maximum ~10% speed-up.
            if required_speed <= 1.10:

                print(
                    f"[HyperFrame TTS] Scene {scene_id}: "
                    f"slight speed adjustment "
                    f"{required_speed:.3f}x"
                )

                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(scene_raw),
                        "-filter:a",
                        f"atempo={required_speed:.6f}",
                        "-t",
                        str(target_duration),
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        str(scene_final),
                    ],
                    check=True,
                )

           

            else:

                print(
                    f"[HyperFrame TTS] WARNING: "
                    f"Scene {scene_id} narration is too long "
                    f"({actual_duration:.2f}s vs "
                    f"{target_duration:.2f}s). "
                    f"Keeping natural speech speed."
                )

                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(scene_raw),
                        "-t",
                        str(target_duration),
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        str(scene_final),
                    ],
                    check=True,
                )

        scene_files.append(scene_final)

    

    concat_file = audio_dir / "concat.txt"

    with concat_file.open(
        "w",
        encoding="utf-8",
    ) as f:

        for scene_file in scene_files:
            f.write(
                f"file '{scene_file.resolve()}'\n"
            )

    final_audio = (
        audio_dir / "narration_60s.wav"
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-ar",
            "24000",
            "-ac",
            "1",
            str(final_audio),
        ],
        check=True,
    )

    # -------------------------------------------------------------
    # Final duration check
    # -------------------------------------------------------------

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(final_audio),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    final_duration = float(
        probe.stdout.strip()
    )

    print(
        "=" * 60
    )
    print(
        f"[HyperFrame TTS] Final narration: "
        f"{final_audio}"
    )
    print(
        f"[HyperFrame TTS] Final duration: "
        f"{final_duration:.2f}s"
    )
    print(
        "=" * 60
    )

    return str(final_audio)
   
def _generate_hyperframe_script(prompt: str, settings) -> dict:
    """
    Generate a canonical script specifically for HyperFrame.

    This script is the single source of truth for:
    - narration
    - visual content
    - animation
    - on-screen text
    - scene timing
    """

    from google import genai
    import json

    client = genai.Client(
        api_key=settings.GEMINI_API_KEY
    )

    system_prompt = """
You are an expert educational video scriptwriter.

Your job is to convert the user's topic into a precise
60-second motion-graphics video script for HyperFrames.

The script will later be consumed by:
1. A Gemini HTML/CSS/GSAP generator
2. A Gemini TTS generator

For each scene, write narration that naturally fits the exact scene duration.

Use approximately 2 to 2.3 spoken words per second.

Do NOT write narration that requires fast speech.

For a 7-second scene, target approximately 14-16 words.
For a 9-second scene, target approximately 18-21 words.
For an 8-second scene, target approximately 16-18 words.

The narration must sound natural when spoken by TTS.

Therefore, this script is the SINGLE SOURCE OF TRUTH.

CRITICAL RULES:

1. Stay EXACTLY on the user's requested topic.

2. Do not introduce unrelated topics, trends, history,
   clickbait angles, or niche themes.

3. Explain the topic logically from beginning to end.

4. The video must be approximately 60 seconds.

5. Create 6-10 scenes.

6. Every scene must contain:
   - scene_id
   - duration_seconds
   - narration
   - visual
   - animation
   - on_screen_text

7. narration must explain what is happening in the scene.

8. visual describes what should appear on screen.

9. animation describes how the visual should move,
   appear, transform, or transition.

10. on_screen_text contains short readable text.

11. The visual description MUST correspond to the narration.

12. Do not invent visual content unrelated to narration.

13. Use simple educational motion graphics:
    - text
    - cards
    - diagrams
    - shapes
    - arrows
    - CSS icons
    - simple illustrations

14. Do not require external images.

15. The complete scene durations should add up to
    approximately 60 seconds.

16. Return ONLY valid JSON.

JSON FORMAT:

{
  "title": "...",
  "topic": "...",
  "total_duration_seconds": 60,
  "scenes": [
    {
      "scene_id": 1,
      "duration_seconds": 7,
      "narration": "...",
      "visual": "...",
      "animation": "...",
      "on_screen_text": "..."
    }
  ]
}
"""

    user_prompt = f"""
Create a 60-second educational motion-graphics script about:

{prompt}

Stay strictly focused on this topic.
"""

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=[
            system_prompt,
            user_prompt,
        ],
    )

    text = response.text.strip()

    if text.startswith("```"):
        lines = text.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        text = "\n".join(lines).strip()

    script = json.loads(text)

    if not isinstance(script, dict):
        raise ValueError("HyperFrame script must be a JSON object")

    if "scenes" not in script:
        raise ValueError("HyperFrame script missing 'scenes'")

    if not script["scenes"]:
        raise ValueError("HyperFrame script contains no scenes")

    return script    
   
def _run_hyperframe_generate(
    prompt: str,
    settings=None,
    job_id: str | None = None,
    script_obj: dict | None = None,
    run_dir: Path | None = None,
) -> Path:
    """
    Generate a video using the HyperFrame renderer.
    """

    from pathlib import Path
    import json
    import uuid
    print("=" * 60)
    print("[HyperFrame] JOB ID:", job_id)
    print("[HyperFrame] OUTPUT_DIR:", getattr(settings, "OUTPUT_DIR", "output"))
    print("=" * 60)
    if job_id is None:
        job_id = uuid.uuid4().hex

    output_dir = Path(settings.OUTPUT_DIR)
    if run_dir is None:
        if job_id and f"job_{job_id}" in output_dir.name:
            run_dir = output_dir
        elif output_dir.name.startswith("job_") or output_dir.name.startswith("script_"):
            run_dir = output_dir
        else:
            run_dir = output_dir / "runs" / f"job_{job_id}"
    else:
        run_dir = Path(run_dir)
     
    run_dir.mkdir(parents=True, exist_ok=True)
    print("[HyperFrame] RUN DIR:", run_dir)
    print("[HyperFrame] INDEX FILE:", run_dir / "index.html")
    renders_dir = run_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    print("[HyperFrame] RENDERS DIR:", renders_dir)

    # ---------------------------------------------------------
    # hyperframes.json
    # ---------------------------------------------------------
    hyperframes_config = {
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
        "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
        "paths": {
            "blocks": "compositions",
            "components": "compositions/components",
            "assets": "assets",
        },
        "media": {
            "autoProxy": True,
        },
    }

    (run_dir / "hyperframes.json").write_text(
        json.dumps(hyperframes_config, indent=2),
        encoding="utf-8",
    )

    # ---------------------------------------------------------
    # package.json
    # ---------------------------------------------------------
    package_config = {
        "name": f"hyperframe-{job_id or 'job'}",
        "private": True,
        "type": "module",
        "scripts": {
            "render": "npx --yes hyperframes render",
        },
    }

    (run_dir / "package.json").write_text(
        json.dumps(package_config, indent=2),
        encoding="utf-8",
    )

    # ---------------------------------------------------------
    # meta.json
    # ---------------------------------------------------------
    meta_config = {
        "id": str(job_id or "hyperframe-job"),
        "name": f"hyperframe-{job_id or 'job'}",
    }

    (run_dir / "meta.json").write_text(
        json.dumps(meta_config, indent=2),
        encoding="utf-8",
    )

    if script_obj is not None:
        print("[HyperFrame] Using provided canonical/portal script (skipping script generation)")
        script = script_obj
    else:
        print("[HyperFrame] Generating canonical script with Gemini...")
        script = _generate_hyperframe_script(
            prompt=prompt,
            settings=settings,
        )

    script_file = run_dir / "script.json"
    script_file.write_text(
        json.dumps(script, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[HyperFrame] Generated script: {script_file}")

    print("[HyperFrame] Generating HTML with Gemini...")
    html = _generate_hyperframe_html(
        prompt=prompt,
        script=script,
        settings=settings,
    )
    index_file = run_dir / "index.html"
    index_file.write_text(
        html,
        encoding="utf-8",
    )

    audio_path = _generate_hyperframe_audio(
        script=script,
        settings=settings,
        run_dir=run_dir,
    )

    print(f"[HyperFrame] Generated HTML: {index_file}")
    print(f"[HyperFrame] Job directory: {run_dir}")
    print(f"[HyperFrame] Prompt: {prompt}")

    print("[HyperFrame] Starting render...")
    print("[HyperFrame] Running: bun run render")
    print("[HyperFrame] Working directory:", run_dir)

    render_cmd = ["bun", "run", "render"]

    try:
        proc = subprocess.run(
            render_cmd,
            cwd=str(run_dir),
            capture_output=True,
            text=True,
        )

        print("[HyperFrame] Render stdout:")
        print(proc.stdout)

        if proc.stderr:
            print("[HyperFrame] Render stderr:")
            print(proc.stderr)

        if proc.returncode != 0:
            raise RuntimeError(
                f"HyperFrame render failed with exit code {proc.returncode}"
            )

        print("[HyperFrame] Render completed successfully.")
        # ---------------------------------------------------------
        # Find rendered HyperFrame video
        # ---------------------------------------------------------
        mp4_files = list(renders_dir.glob("*.mp4"))

        print("[HyperFrame] Rendered MP4 files:")
        for file in mp4_files:
            print("  ", file)

        if not mp4_files:
            raise RuntimeError(
                "HyperFrame render completed, but no MP4 file was found."
            )

        rendered_video = mp4_files[0]
        print("[HyperFrame] Rendered video:", rendered_video)
        final_video = renders_dir / "final_video.mp4"

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(rendered_video),
                "-i",
                str(audio_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-t",
                "60",
                "-shortest",
                str(final_video),
            ],
            check=True,
        )
        final_render = renders_dir / "final_render.mp4"
        if final_video != final_render and final_video.exists():
            import shutil
            shutil.copyfile(str(final_video), str(final_render))
        if run_dir != output_dir:
            dest_renders = output_dir / "renders"
            dest_renders.mkdir(parents=True, exist_ok=True)
            dest_final = dest_renders / "final_render.mp4"
            if final_render.exists() and not dest_final.exists():
                import shutil
                shutil.copyfile(str(final_render), str(dest_final))
        print("[HyperFrame] Final render:", final_render)
        print(f"VIDEO_READY={final_render}")
        return final_render
    except Exception as exc:
        print(f"[HyperFrame] Render failed: {exc}")
        raise


def _run_whiteboard_generate(
    prompt: str,
    settings=None,
    job_id: str | None = None,
) -> None:
    """Generate a video using the Whiteboard renderer."""
    import uuid
    from pathlib import Path
    from pipeline.whiteboard_pipeline import generate_whiteboard_video

    print("=" * 60)
    print("[Whiteboard] JOB ID:", job_id)
    print("[Whiteboard] OUTPUT_DIR:", getattr(settings, "OUTPUT_DIR", "output"))
    print("=" * 60)

    if job_id is None:
        job_id = uuid.uuid4().hex

    output_dir = Path(settings.OUTPUT_DIR)
    if job_id and f"job_{job_id}" in output_dir.name:
        run_dir = output_dir
    elif output_dir.name.startswith("job_") or output_dir.name.startswith("script_"):
        run_dir = output_dir
    else:
        run_dir = output_dir / "runs" / f"job_{job_id}"
    run_dir.mkdir(parents=True, exist_ok=True)

    voice = os.getenv("TTS_VOICE_OVERRIDE", "") or getattr(settings, "TTS_VOICE_OVERRIDE", "") or ""

    final_video = generate_whiteboard_video(
        prompt=prompt,
        run_dir=run_dir,
        settings_obj=settings,
        voice=voice,
    )
    if run_dir != output_dir:
        dest_renders = output_dir / "renders"
        dest_renders.mkdir(parents=True, exist_ok=True)
        dest_final = dest_renders / "final_render.mp4"
        if final_video.exists() and not dest_final.exists():
            import shutil
            shutil.copyfile(str(final_video), str(dest_final))
   

def _run_generate(prompt: str, style: str, bilingual: bool = False, face: str | None = None,
                  avatar: str | None = None, avatar_opts: dict | None = None , settings=None , renderer: str = "veo",  job_id: str | None = None) -> None:
    """
    Product flow: user prompt + style → one downloadable video.
    Phase 2 (script) → Phase 3 (assets) → Phase 4 (assemble). No scraping, no upload.
    """
    from schemas.models import TrendCandidate
    from pipeline.phase2_writer import ScriptWriter
    from pipeline.phase3_assets import AssetFactory
    from pipeline.phase4_editor import VideoEditor
  
    log = logging.getLogger(__name__)
    log.info("Generating video — style=%s (%s)", style, settings.VISUAL_STYLE)
    log.info("Prompt: %s", prompt)
    settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Wrap the user's prompt as a manual trend so Phase 2 can run without scraping.
    now = datetime.now(timezone.utc)
    trend = TrendCandidate(
        video_id="prompt",
        title=prompt,
        channel_title="User",
        views=500_000,
        published_at=now,
        days_since_upload=2.0,
        view_velocity=250_000.0,
        niche_keyword=settings.NICHE_KEYWORDS[0] if settings.NICHE_KEYWORDS else "educational",
        velocity_score=1.0,
    )
    if renderer == "hyperframe":
        return _run_hyperframe_generate(
            prompt=prompt,
            job_id = job_id,
            settings=settings,
        )
    if renderer == "whiteboard":
        return _run_whiteboard_generate(
            prompt=prompt,
            job_id=job_id,
            settings=settings,
        )

    # A job that is run again (a retry, a Spot preemption) RESUMES its own script: writing a new one made the
    # 1857 reel reuse the first script's cached voice under the second script's pictures and captions.
    import json as _json
    from schemas.models import VideoScript
    sp, rq = settings.OUTPUT_DIR / "script.json", settings.OUTPUT_DIR / "request.json"
    req = {"prompt": prompt, "style": style, "bilingual": bool(bilingual), "face": face or "", "avatar": avatar or ""}
    if sp.exists() and rq.exists() and _json.loads(rq.read_text(encoding="utf-8")) == req:
        script = VideoScript.model_validate_json(sp.read_text(encoding="utf-8"))
        log.info("Resuming the saved script for this request (%d scenes) — not writing a new one",
                 len(script.scenes))
    else:
        script = ScriptWriter().run(trend)
        rq.write_text(_json.dumps(req, indent=1, ensure_ascii=False), encoding="utf-8")
    factory = AssetFactory(settings.OUTPUT_DIR)
    if face:
        from pathlib import Path
        factory.reference_face_path = Path(face)
        log.info("Presenter-collage mode — face=%s", face)
    editor = VideoEditor()

    # This is the PANEL/prompt path — there is no portal `item`/`subject` here (they live only in
    # _run_from_script). Referencing them crashed every panel render at the intro step, AFTER Phase 4
    # finished, i.e. "99% Finalizing → pipeline exited 1". Build the intro inputs from what we have.
    _intro_item = {"title": (getattr(script, "title", "") or prompt or "").strip()[:80]}
    _intro_subject = style or ""

    if bilingual:
        r_en, r_hi = _render_bilingual(factory, script)
        _maybe_add_intro(r_en.final_video_path, _intro_item, _intro_subject)   # bake brand intro in place
        _maybe_add_intro(r_hi.final_video_path, _intro_item, _intro_subject)
        log.info("Done — EN: %s (%.1fs)", r_en.final_video_path, r_en.duration_seconds)
        log.info("Done — HI: %s (%.1fs)", r_hi.final_video_path, r_hi.duration_seconds)
        _write_cost()
        print(f"VIDEO_READY_EN={r_en.final_video_path}")
        print(f"VIDEO_READY_HI={r_hi.final_video_path}")
        if avatar:
            _apply_avatar(r_en.final_video_path, avatar, avatar_opts, tag="EN")
            _apply_avatar(r_hi.final_video_path, avatar, avatar_opts, tag="HI")
    else:
        bundle = factory.run(script)
        result = editor.run(bundle)
        _maybe_add_intro(result.final_video_path, _intro_item, _intro_subject)  # bake brand intro in place
        log.info("Done — downloadable video: %s (%.1fs)",
                 result.final_video_path, result.duration_seconds)
        _write_cost()
        print(f"VIDEO_READY={result.final_video_path}")
        if avatar:
            _apply_avatar(result.final_video_path, avatar, avatar_opts)


def _run_from_script(script_path: str, subject: str = "", bilingual: bool = False, face: str | None = None,
                     avatar: str | None = None, avatar_opts: dict | None = None, settings=None, renderer: str = "veo") -> None:
    """Curriculum-bridge flow: a portal script (audio_script + visual_directions) →
    one video. SKIPS Phase 2 — the portal authored the script. Phase 3 (assets) →
    Phase 4 (assemble). Narration is used verbatim from the portal.

    When bilingual=True, renders BOTH an English and a Hinglish track (two MP4s,
    shared visuals) and prints VIDEO_READY_EN / VIDEO_READY_HI for the bridge."""
    import json
    from pathlib import Path

    # from config import settings
    from pipeline.script_ingest import build_script_from_portal
    from pipeline.phase3_assets import AssetFactory
    from pipeline.phase4_editor import VideoEditor
    from utils.stage_timer import stage, mark, total_elapsed

    log = logging.getLogger(__name__)
    item = json.loads(Path(script_path).read_text(encoding="utf-8"))
    log.info("From portal script id=%s lang=%s renderer=%s bilingual=%s — '%s'",
             item.get("id"), item.get("language"), renderer, bilingual, str(item.get("title"))[:60])
    mark(f"pipeline start (id={item.get('id')})")
    settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with stage("ingest"):
        script = build_script_from_portal(item, subject_name=subject)
    log.info("Ingested → %d scenes (no Phase 2; narration verbatim from portal)", len(script.scenes))

    if renderer == "whiteboard":
        from pipeline.whiteboard_pipeline import generate_whiteboard_video
        voice = os.getenv("TTS_VOICE_OVERRIDE", "") or getattr(settings, "TTS_VOICE_OVERRIDE", "") or ""
        wb_script = {
            "title": getattr(getattr(script, "metadata", None), "title", item.get("title", "Whiteboard")),
            "scenes": [
                {
                    "scene_id": s.scene_id,
                    "narration": s.narration,
                    "image_prompt": s.image_prompt or s.video_prompt or item.get("title", ""),
                }
                for s in script.scenes
            ],
        }
        final_video = generate_whiteboard_video(
            prompt=item.get("title", ""),
            run_dir=settings.OUTPUT_DIR,
            settings_obj=settings,
            voice=voice,
            script_obj=wb_script,
        )
        if bilingual:
            final_en = settings.OUTPUT_DIR / "renders" / "final_render_en.mp4"
            if Path(final_video).exists() and not final_en.exists():
                import shutil
                shutil.copyfile(str(final_video), str(final_en))
            print(f"VIDEO_READY_EN={final_en}")
        log.info("✅ Done (whiteboard) — video: %s", final_video)
        print(f"\nVIDEO_READY: {final_video}")
        if avatar:
            _apply_avatar(final_video, avatar, avatar_opts)
        return

    if renderer == "hyperframe":
        hf_script = {
            "title": getattr(getattr(script, "metadata", None), "title", item.get("title", "HyperFrame")),
            "scenes": [
                {
                    "scene_id": s.scene_id,
                    "duration_seconds": max(4, round((s.duration_ms or 8000) / 1000)),
                    "narration": s.narration,
                    "visual": s.image_prompt or s.video_prompt or "Educational diagram",
                    "animation": "Smooth entrance and transition",
                    "on_screen_text": s.overlay_text or (s.narration[:30] if s.narration else ""),
                }
                for s in script.scenes
            ],
        }
        final_video = _run_hyperframe_generate(
            prompt=item.get("title", ""),
            settings=settings,
            job_id=str(item.get("id", "portal")),
            script_obj=hf_script,
            run_dir=settings.OUTPUT_DIR,
        )
        if bilingual:
            final_en = settings.OUTPUT_DIR / "renders" / "final_render_en.mp4"
            if Path(final_video).exists() and not final_en.exists():
                import shutil
                shutil.copyfile(str(final_video), str(final_en))
            print(f"VIDEO_READY_EN={final_en}")
        log.info("✅ Done (hyperframe) — video: %s", final_video)
        print(f"\nVIDEO_READY: {final_video}")
        if avatar:
            _apply_avatar(final_video, avatar, avatar_opts)
        return

    factory, editor = AssetFactory(settings.OUTPUT_DIR), VideoEditor(settings.OUTPUT_DIR)
    if face:
        factory.reference_face_path = Path(face)
        log.info("Presenter-collage mode — face=%s", face)

    if bilingual:
        r_en, r_hi = _render_bilingual(factory, script)
        log.info("✅ Done (bilingual) — EN: %s (%.1fs) | HI: %s (%.1fs)",
                 r_en.final_video_path, r_en.duration_seconds,
                 r_hi.final_video_path, r_hi.duration_seconds)
        log.info("⏱ [STAGE] TOTAL render                 %.1fs", total_elapsed())
        _write_cost()
        print(f"VIDEO_READY_EN={r_en.final_video_path}")
        print(f"VIDEO_READY_HI={r_hi.final_video_path}")
        if avatar:
            _apply_avatar(r_en.final_video_path, avatar, avatar_opts, tag="EN")
            _apply_avatar(r_hi.final_video_path, avatar, avatar_opts, tag="HI")
    else:
        bundle = factory.run(script)
        with stage("editor (assemble+captions+watermark)"):
            result = editor.run(bundle)
        log.info("✅ Done — video: %s (%.1fs)", result.final_video_path, result.duration_seconds)
        log.info("⏱ [STAGE] TOTAL render                 %.1fs", total_elapsed())
        _write_cost()
        print(f"\nVIDEO_READY: {result.final_video_path}")
        if avatar:
            _apply_avatar(result.final_video_path, avatar, avatar_opts)


def _run_walkthrough(photos_dir: str, args, settings) -> None:
    """Real-estate mode: a folder of listing photos → one cinematic property tour."""
    from pathlib import Path
    from pipeline.walkthrough import WalkthroughFactory

    log = logging.getLogger(__name__)
    src = Path(photos_dir)
    exts = (".jpg", ".jpeg", ".png", ".webp")
    photos = sorted(p for p in src.iterdir() if p.suffix.lower() in exts) if src.is_dir() else []
    if not photos:
        log.error("No photos found in %s", photos_dir)
        raise SystemExit(1)
    log.info("Property walkthrough — %d photos from %s", len(photos), photos_dir)
    out_dir = settings.OUTPUT_DIR/ "renders"
    details = {"address": args.address, "price": args.price, "specs": args.specs, "agent": args.agent}
    res = WalkthroughFactory().run(photos, details, out_dir)
    log.info("Walkthrough done — %.1fs, %d rooms", res["duration"], res["rooms"])
    print(f"VIDEO_READY={res['master']}")
    if res.get("social"):
        print(f"VIDEO_READY_SOCIAL={res['social']}")


def _run_single_phase(phase: int) -> None:
    log = logging.getLogger(__name__)
    log.info("Running Phase %d only…", phase)

    if phase == 1:
        from pipeline.phase1_scraper import TrendScraper
        TrendScraper().run()

    elif phase == 2:
        from config import settings
        from schemas.models import TrendCandidate
        import json
        from datetime import datetime, timezone

        trend_file = settings.OUTPUT_DIR / "trends.json"
        if not trend_file.exists():
            log.error("Run Phase 1 first to generate trends.json")
            sys.exit(1)

        data = json.loads(trend_file.read_text(encoding="utf-8"))
        trend = TrendCandidate(**data["top_concepts"][0])

        from pipeline.phase2_writer import ScriptWriter
        ScriptWriter(settings.OUTPUT_DIR).run(trend)

    elif phase == 3:
        from config import settings
        from schemas.models import VideoScript
        import json

        script_file = settings.OUTPUT_DIR / "script.json"
        if not script_file.exists():
            log.error("Run Phase 2 first to generate script.json")
            sys.exit(1)

        script = VideoScript.model_validate_json(script_file.read_text(encoding="utf-8"))
        from pipeline.phase3_assets import AssetFactory
        AssetFactory(settings.OUTPUT_DIR).run(script)

    elif phase == 4:
        from config import settings
        from schemas.models import AssetBundle
        import json

        # Reconstruct bundle from disk state
        script_file = settings.OUTPUT_DIR / "script.json"
        state_file = settings.OUTPUT_DIR / "pipeline_state.json"
        if not script_file.exists():
            log.error("Run Phases 1-3 first")
            sys.exit(1)

        from schemas.models import VideoScript, AssetBundle, AudioAsset, VisualAsset
        from pathlib import Path

        script = VideoScript.model_validate_json(script_file.read_text(encoding="utf-8"))
        audio_dir = settings.OUTPUT_DIR / "audio"
        video_dir = settings.OUTPUT_DIR/ "video"

        import wave as _wave

        def _wav_dur(p: Path, fallback: int = 0) -> int:
            try:
                with _wave.open(str(p), "rb") as w:
                    return int(w.getnframes() / w.getframerate() * 1000)
            except Exception:
                return fallback

        audio_assets = [
            AudioAsset(
                scene_id=s.scene_id,
                path=audio_dir / f"scene_{s.scene_id}.wav",
                duration_ms=_wav_dur(audio_dir / f"scene_{s.scene_id}.wav", s.duration_ms or 0),
            )
            for s in script.scenes
        ]
        visual_assets = [
            VisualAsset(
                scene_id=s.scene_id,
                raw_video_path=video_dir / f"scene_{s.scene_id}_veo.mp4",
                keyframe_image_path=video_dir / f"scene_{s.scene_id}_keyframe.png",
            )
            for s in script.scenes
        ]

        bgm = None
        if settings.BGM_DIR.exists():
            tracks = list(settings.BGM_DIR.glob("*.mp3"))
            if tracks:
                bgm = tracks[0]

        bundle = AssetBundle(
            script=script,
            audio_assets=audio_assets,
            visual_assets=visual_assets,
            bgm_path=bgm,
        )
        from pipeline.phase4_editor import VideoEditor
        VideoEditor().run(bundle)

    elif phase == 5:
        from config import settings
        from schemas.models import VideoScript, RenderResult
        from pathlib import Path

        script_file = settings.OUTPUT_DIR / "script.json"
        render_file = settings.OUTPUT_DIR / "renders" / "final_render.mp4"

        if not script_file.exists() or not render_file.exists():
            log.error("Run Phases 1-4 first")
            sys.exit(1)

        script = VideoScript.model_validate_json(script_file.read_text(encoding="utf-8"))
        render = RenderResult(final_video_path=render_file, duration_seconds=0)

        from pipeline.phase5_publisher import YouTubePublisher
        YouTubePublisher().run(render, script)


if __name__ == "__main__":
    main()
