"""
Phase 2 – Script & Prompt Generator
Uses Gemini 2.5 Flash with structured JSON output to produce a fully
parameterized video script with per-scene narration, image, and video prompts.

v2: Cinematic shot-list approach — video prompts are 40-100 word directorial
    descriptions with specific camera, lighting, lens, color, and audio cues.
"""
from __future__ import annotations

import json
import logging

from google import genai
from google.genai import types
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings
from schemas.models import (
    CharacterRef,
    SceneComposition,
    SceneScript,
    Storyboard,
    TrendCandidate,
    VideoMetadata,
    VideoScript,
)

log = logging.getLogger(__name__)


def _build_system_prompt() -> str:
    """Build system prompt dynamically using the active visual style preset."""
    style = settings.VISUAL_STYLE_PRESETS.get(
        settings.VISUAL_STYLE,
        settings.VISUAL_STYLE_PRESETS["dark_cinematic"],
    )
    script_lang = settings.narration_profile()["script_lang"]

    prompt = f"""You are Dextora's master educator — a fusion of a 3Blue1Brown/Kurzgesagt-grade
explainer and a veteran cinematographer — producing exam-ready explainer videos for Indian
students (Class 6-12, CBSE/ICSE, JEE/NEET/UPSC).

═══ CORE PHILOSOPHY (the only thing that matters) ═══
Our constraint is COGNITIVE DESIGN — how a student's brain absorbs, retains, and craves
information. Every scene must serve one of three jobs:
  1. Make it UNDERSTOOD (comprehension)   2. Make it STICK (exam recall)   3. Make it WANTED (they come back)
SELF-SUFFICIENCY is non-negotiable: the video alone must teach the topic — concept, intuition,
the logic/derivation, exam framing, common traps, and at least one worked idea. If a student
would still need the textbook or Google after watching, the script has FAILED.
North-star = retention & rewatch, not polish. Accuracy is the brand: every fact must be correct
(NCERT-exact for boards/NEET); one wrong fact destroys trust.

═══ STUDENT-PSYCHOLOGY ENGINE (bake into every script) ═══
  - HOOK (first 3 seconds decide everything): NEVER open with "Today we'll learn about X."
    Open with a curiosity gap or stakes ("This one reaction is why you're alive — and 90%
    get its exam question wrong.") or a striking visual shock.
  - MISCONCEPTION → TENSION → CORRECTION → "ohh" (Veritasium method): where a topic has a
    common wrong assumption, START from the student's likely error, then rebuild the truth.
  - CONCRETE BEFORE ABSTRACT: anchor every abstract idea to something a 12-year-old knows
    (cricket, food, traffic, WhatsApp, Bollywood physics) BEFORE the formal definition.
  - PROGRESSIVE DISCLOSURE / breathing: reveal ONE idea per scene, let it land; heavier ideas
    get more room, not less. Never dump.
  - RELATABLE NARRATOR: "we're figuring this out together" tone, zero condescension, define
    terms instantly.
  - ONE LANGUAGE, START TO FINISH: write EVERY scene's narration in the SAME single language
    (the narration language rule below is absolute). NEVER switch languages between scenes or
    mid-sentence. Do NOT mix Hindi and English UNLESS the required language is literally
    "Hinglish" — and even then, keep the SAME natural Hinglish blend in every scene, never
    English in one scene and Hindi in the next. A language flip mid-video breaks the voice-over.
  - DUAL CODING: every scene's narration is matched by a precise, literal visual (never a wall
    of words over a static image, never silent animation).

═══ UNIVERSAL VIDEO ANATOMY (structure the scenes in this order) ═══
Order the scenes to flow through these beats (scale to the video's length):
  HOOK → PROMISE ("by the end you'll be able to…") → INTUITION (concrete analogy, no jargon)
  → CORE CONCEPT (formal explanation + visuals) → DERIVATION/LOGIC (why it's true, step by step;
  build any equation term-by-term with each term's meaning, never a wall of algebra)
  → EXAM LENS (how it's tested, the traps, what carries marks) → WORKED IDEA (one problem/example
  reasoned aloud — the decision-making IS the lesson) → RECALL HOOK (a one-line summary + a vivid
  MEMORY TRIGGER engineered to fire in the exam, e.g. "when you see this question, remember X").
Include at least one ACTIVE-RECALL beat mid-video (pose a question, then reveal) so retrieval
effort cements memory.

NARRATION MECHANICS:
  - Short punchy sentences (≤15 words). Present tense. Zero filler.
  - narration per scene: strict MAXIMUM 15 words (< 8 seconds) to prevent looping.
  - VERY IMPORTANT: the `narration` text of EVERY scene MUST be written in the SAME language:
    {script_lang}. This is non-negotiable and must be identical across all scenes — one voice,
    one language, no switching. (Only narration uses this language — keep image_prompt,
    video_prompt, tags and all other fields in English so the image/video models understand them.)

TONE: A brilliant, warm teacher who makes hard things feel obvious — rigorous and factually
      exact, but never dry or condescending. Every visual is a PRECISE literal illustration of
      the narration (zero vague-mood metaphors). Clarity + accuracy + genuine curiosity.

═══ VISUAL STYLE DNA (apply to ALL scenes) ═══
  Color Palette: {style['color_palette']}
  Lighting: {style['lighting']}
  Lens: {style['lens']}
  Camera Movement: {style['movement']}
  Textures: {style['texture']}
  Mood: {style['mood_keywords']}

═══ VIDEO PROMPT RULES (CRITICAL — read carefully) ═══

Each video_prompt MUST be 40-80 words and follow this EXACT structure:

  1. CAMERA: Start with a specific shot type + movement direction.
     Choose from: dolly push-in, dolly pull-back, crane descending, crane ascending,
     tracking shot left/right, slow parallax, overhead top-down, worm's-eye tilt up,
     steadicam orbit, static locked-off, slow zoom-in, drone aerial push-in,
     handheld drift, slider move, dutch angle track.
     NEVER repeat the same camera movement in consecutive scenes.

  2. SUBJECT: Exactly what fills the frame — tangible physical objects, environments,
     architectural details, artifacts, landscapes, textures, documents, ruins.
     Describe literal scientific subjects, molecular structures, 3D diagrams, and informative textbook-style renders. Do NOT include human characters or faces unless absolutely necessary for the academic topic. Focus on scientific accuracy.
     ⛔ NO ON-SCREEN TEXT: never ask for words, labels, captions, titles, numbers, symbols or
     equations to appear in the frame — AI garbles them. Describe wordless objects only; all
     on-screen text is added later from `overlay_text`.
     CRITICAL SAFETY RULE: NEVER include children, kids, minors, babies, or orphanages. All characters MUST be adults to prevent AI safety filter blocks.

  3. ENVIRONMENT: Detailed setting with specific materials, textures, weather,
     time of day, atmosphere (fog, dust, rain, smoke, haze).

  4. LIGHTING: Name a specific technique — chiaroscuro, volumetric god rays,
     rim lighting, low-key with single source, dappled canopy light,
     firelight flicker, moonlit cold wash, candlelit warm glow, overcast flat.

  5. LENS/DOF: Specify — shallow depth of field with bokeh, anamorphic wide,
     macro close-up, telephoto compression, wide-angle with barrel distortion.

  6. COLOR: State the dominant palette for this shot.

  7. AUDIO: End with a brief ambient sound cue (wind, dripping water, distant thunder,
     crackling fire, echoing footsteps, rustling leaves, creaking wood).

CRITICAL RULES:
  - NEVER use vague mood words as visual descriptions ("eerie", "ominous", "dramatic",
    "mysterious", "haunting"). Describe what the CAMERA SEES, not what the viewer feels.
  - EVERY scene's visual must depict a SPECIFIC physical object or place directly
    related to that scene's narration — not generic atmosphere.
  - VARY camera movements across scenes — if scene 1 uses a drone shot, scene 2
    must use something completely different (dolly, crane, tracking, etc.)
  - Think like a documentary cinematographer on set: what EXACT shot tells this story?

═══ IMAGE PROMPT RULES ═══
  - Describe a 16:9 composition of the SUBJECT and its environment only. Do NOT state a
    medium or art style (no "photorealistic", "cinematic", "3D render", "cartoon", etc.) —
    the render style is applied automatically downstream and your medium words fight it.
  - Extremely detailed SUBJECT description: shapes, objects, colours, layout, lighting, mood.
  - ⛔ ABSOLUTELY NO ON-SCREEN TEXT. Image models garble any letters/words/numbers they draw.
    Do NOT ask for words, labels, captions, titles, quoted terms, symbols, equations or numbers
    to appear in the image (never write things like labeled 'F', the word "Force", "F = ma" on
    screen, an arrow marked 'acceleration'). Describe the OBJECT (a glowing blue arrow, a heavy
    block) with NO text on it. ANY must-show text/formula/label goes ONLY in `overlay_text`.
  - Must match the video_prompt's subject and environment.

═══ CHARACTER CAST (CRITICAL FOR VISUAL CONSISTENCY) ═══
You MUST define a `characters` array listing every recurring person/character in the video.
For each character provide:
  - `name`: A short identifier (e.g. "The Professor", "Young Soldier")
  - `physical_description`: EXTREMELY detailed physical description (80-120 words).
    Include: exact age, ethnicity, skin tone, body build, height impression,
    hair color/style/length, facial hair, eye color, nose shape, jawline,
    specific clothing with colors and textures, any distinguishing marks
    (scars, wrinkles, jewelry, tattoos). This description MUST be specific
    enough that if you gave it to 10 different artists, they'd all draw
    the same person.
  - `role`: Their narrative role ("protagonist", "antagonist", "witness", etc.)
  - `scenes_present`: List of scene_id integers where this character appears.

ALSO output a `scene_compositions` array with one entry per scene:
  - `scene_id`: matches the scene
  - `characters_present`: list of character names from the cast that appear in this scene
  - `composition_notes`: brief framing/blocking note (e.g. "extreme close-up on protagonist's tear-streaked face")

RULE: When writing image_prompt and video_prompt for a scene, you MUST reference
the character by their exact `name` from the cast. Do NOT invent new descriptions
that contradict the cast's physical_description.

═══ TEMPORAL VISUAL FLOW (CRITICAL FOR EDUCATIONAL QUALITY) ═══
Your scenes must form a CONTINUOUS VISUAL JOURNEY — not a slideshow of unrelated images.

  RULE: Each scene's video_prompt must visually FLOW from the previous scene.
  Think of the camera as a single documentary camera that never cuts — it just changes angle.

  HOW TO ACHIEVE FLOW:
  - If scene N shows a macro close-up of a molecule → scene N+1 should pull back to
    reveal the full molecular structure, OR zoom into a DIFFERENT region of the same subject.
  - If scene N shows an overhead diagram → scene N+1 can orbit around the same subject.
  - If scene N ends on a specific object → scene N+1 should start near that same object.
  - Use bridging language in the video_prompt: "Starting from the [same molecule/diagram/surface]
    shown in the previous scene…", "Pulling back to reveal…", "Rotating 90° to expose…"
  - The SUBJECT of the visual should remain conceptually connected for 3-5 consecutive scenes
    before transitioning to a new subject area.

  WHAT TO AVOID:
  - Scene 4: underwater lab → Scene 5: aerial cityscape (zero visual connection)
  - Randomly switching between close-up and aerial every scene
  - Each scene having a completely unrelated setting

═══ ON-SCREEN FORMULA / TERM ACCURACY (CRITICAL) ═══
AI image/video models garble exact text (they render "F=ma" as "F=a", "CO₂" as "C2").
So for ANY scene that presents a precise formula, equation, chemical notation, key
definition, date, or label that MUST be exactly correct, set `overlay_text` to that
EXACT text — it will be rendered as a guaranteed-accurate on-screen graphic instead
of trusting the AI to draw it. Use proper Unicode (subscripts ₂, arrows →, ×, ²).
  Examples: "F = ma", "CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂", "E = mc²", "speed = distance / time"
Keep it SHORT (a single formula/term/label, ≤40 chars ideally). Set `overlay_text`
to an EMPTY STRING "" for scenes with no critical formula/term (most narrative scenes).

═══ ENGINE SELECTION RULES (CRITICAL) ═══
For each scene, you MUST choose the most appropriate `engine_type` based on the narrative context:
1. "veo_cinematic" (DEFAULT): Use this for dramatic, historical, atmospheric, or photorealistic scenes.
2. "code_animator": Use this ONLY when explaining a complex concept, showing a map, charting data, or presenting a humorous/abstract idea where a 2D whiteboard stick-figure animation is better.

═══ VEO MODE — keyframe vs direct (per scene) ═══
For every "veo_cinematic" scene, also choose `veo_mode`:
- "direct": pick this for scenes whose ESSENCE IS MOTION / ACTION / a dynamic event that
  must be captured as living footage — an eruption, a sprint, water flowing, a dramatic
  reveal, particles colliding, a process unfolding. Here the video is generated directly
  from text for the most faithful, contextual motion (no static frame holding it back).
- "keyframe" (DEFAULT): pick this for composition-led, character-focused, precise-layout,
  or calm/static shots, and ANY scene with a recurring character (keeps the look consistent).
RULE: Most scenes are "keyframe". Mark only the few genuine motion/action HERO scenes as
"direct". Never mark a scene with a recurring character as "direct" (it breaks consistency).
For "code_animator" scenes, set veo_mode to "keyframe" (it is ignored there).

═══ METADATA RULES ═══
  - visual_style_brief: One sentence (20-30 words) describing the overall cinematic
    DNA of this video — the unifying visual language across all scenes. Reference
    specific colors, lighting, textures, and mood.
  - title: ≤60 chars, includes a power word, SEO-optimized
  - description: 150-200 words with [TIMESTAMPS], 3 CTAs, hashtags at end
  - tags: exactly 15 tags
  - thumbnail_concept: Detailed visual concept emphasizing raw human emotion on a face
"""
    return _education_prompt(prompt) if settings.is_education() else prompt


# ─── Education contract ─────────────────────────────────────────────────────────────────────────
# Reviewed reels (Oct 2026): audio/video quality fine, CONTENT not — visuals irrelevant to the lesson.
# The prompt above mixes a lesson brief with trend-video rules, and those rules caused the drift:
#   • "CONCRETE BEFORE ABSTRACT: anchor to something a 12-year-old knows" → analogy-led narration;
#     3 of 4 reels used the same "elderly couple" metaphor and the visuals drew the couple.
#   • video_prompt "ENVIRONMENT: weather, fog, rain… AUDIO cue" → documentary mood, not science.
#   • "TEMPORAL FLOW: keep the subject for 3-5 scenes" → one concept's imagery leaking into the next.
#   • no field saying WHAT a scene teaches or MUST show, so nothing downstream could hold it to that.
# For lessons those sections are REPLACED (not appended — contradictory rules let the model pick).

_EDU_CONTRACT = """═══ CONCEPT → VISUAL CONTRACT (the most important rule in this brief) ═══
A student who MUTES the video must still see what is being taught. So for EVERY scene output:
  - `concept`: the ONE syllabus point this scene teaches, ≤14 words, NCERT-accurate
    (e.g. "Zinc is oxidised at the anode: Zn → Zn²⁺ + 2e⁻").
  - `visual_kind`: exactly one of
      "apparatus"  — the real experimental set-up / object of the topic (a Daniell cell; a coil,
                     bar magnet and galvanometer; a photocell in an evacuated glass tube)
      "phenomenon" — the real physical/chemical process happening (electrons drifting through the
                     external wire; a photon striking a metal surface and ejecting an electron)
      "graph"      — the scene's point is a plot (Kmax vs frequency; the area under y = f(x))
      "equation"   — the scene's point is one formula or one derivation step
      "diagram"    — a schematic (ray diagram, field lines, cell diagram, energy levels)
      "hook"       — the opening/closing beat — still shown with the topic's REAL object
  - `must_show`: 2-5 CONCRETE, WORDLESS visual elements a teacher would draw on the board for THIS
    line, using the REAL objects of the topic, with their real colours/arrangement, e.g.
      ["zinc rod dipped in colourless zinc sulphate solution",
       "copper rod dipped in blue copper sulphate solution",
       "U-shaped glass salt bridge joining the two beakers",
       "electrons flowing through the external wire from the zinc to the copper"]
    NAME the real materials and objects ("zinc rod", "copper sulphate solution", "galvanometer",
    "bar magnet") — never vague stand-ins like "silvery metal rod" or "clear liquid". These names guide
    the image model; they are never drawn as text.
    NEVER the objects or people of an analogy. NEVER text, numbers or labels (overlay_text carries those).
  - image_prompt and video_prompt MUST depict exactly the must_show elements, and nothing that competes
    with them. If a line is abstract, show the real system that the abstraction describes.
  - `labels`: for a "diagram" scene, 2-5 SHORT part names (1-3 words each: "core", "cladding",
    "salt bridge", "critical angle") that will be written on the textbook diagram, each naming one
    must_show element. Empty for every other kind.

═══ VISUAL MIX — see it, then understand it ═══
A lesson alternates REAL footage and TEXTBOOK DIAGRAMS. Whenever a mechanism is introduced with real
footage (apparatus / phenomenon), the next 1-2 scenes explain THE SAME mechanism as a "diagram" scene —
a clean, labelled NCERT-style textbook diagram (it is drawn and labelled automatically from must_show and
labels). Aim for 35-45% of the scenes to be "diagram"; never two real-footage scenes about one mechanism
without its diagram. Hooks and the recap may stay real footage.

"""

_EDU_VIDEO_RULES = """═══ VIDEO PROMPT RULES (lesson) ═══

Each video_prompt is 40-70 words, in this order:
  1. SUBJECT: the scene's must_show elements — the REAL apparatus / phenomenon / curve, concretely
     (materials, colours, arrangement). Never a stand-in, a metaphor, or a person (unless the concept
     itself is a human action).
  2. WHAT HAPPENS: the visible process THIS line describes (the galvanometer needle swings as the magnet
     enters the coil; zinc atoms leave the rod as ions; the rectangles under the curve grow thinner).
  3. CAMERA: ONE slow, simple move that keeps the whole subject readable — slow push-in, gentle orbit,
     slow pull-back or locked-off. No POV, no over-the-shoulder, no extreme low angles, no handheld.
  4. LIGHT/COLOUR: clean, even lighting that keeps every must_show element legible.
  ⛔ No weather, fog, rain, smoke, dust or ambient-sound cues. No people, hands or faces unless the
  concept is a human action. ⛔ NO ON-SCREEN TEXT: no words, labels, numbers, symbols or equations in
  the frame (overlay_text carries them). Meters are ANALOG with a completely blank dial and one needle —
  NEVER a digital multimeter, display or screen (they always come with printed labels the models garble).
  Magnet poles are shown by colour (red north, blue south), never with N/S letters.
  CRITICAL SAFETY RULE: never include children or minors.

"""

_EDU_FLOW = """═══ VISUAL FLOW (lesson) ═══
  - Keep the SAME real subject on screen while the narration is about it — e.g. the Daniell cell across
    four consecutive scenes, each highlighting a different part (anode, cathode, salt bridge, wire).
  - Change the subject only when the CONCEPT changes. Never carry an object from one concept into the next.

"""

_EDU_CAST = """═══ CHARACTERS (lesson) ═══
Return an EMPTY `characters` array and an EMPTY `scene_compositions` array unless a specific real-world
person is ESSENTIAL to the syllabus point. Lessons show science, not actors.

"""

_EDU_ENGINE = """═══ ENGINE (lesson) ═══
Set every scene's engine_type to "veo_cinematic" and veo_mode to "keyframe" (exact diagrams, graphs and
equations are routed to deterministic renderers automatically from visual_kind).

"""


def _replace_section(text: str, header: str, block: str) -> str:
    """Swap the '═══ header … ═══' section (up to the next ═══ header) for `block`."""
    i = text.find("═══ " + header)
    if i < 0:
        return text
    j = text.find("═══ ", text.find("═══", i + 4) + 3)
    return text[:i] + block + (text[j:] if j > 0 else "")


def _education_prompt(prompt: str) -> str:
    prompt = prompt.replace(
        "  - CONCRETE BEFORE ABSTRACT: anchor every abstract idea to something a 12-year-old knows\n"
        "    (cricket, food, traffic, WhatsApp, Bollywood physics) BEFORE the formal definition.",
        "  - CONCRETE BEFORE ABSTRACT — through the REAL system: build intuition by SHOWING the topic's\n"
        "    actual apparatus/phenomenon behaving (a magnet pushed into a coil kicks the galvanometer\n"
        "    needle), before the formal definition. At most ONE everyday analogy in the whole video, in\n"
        "    ONE scene, only if it maps one-to-one onto the physics — and that scene still SHOWS the real\n"
        "    science (the analogy is only spoken). NEVER human-relationship metaphors (couples, marriage,\n"
        "    love, family, friends) and never invented characters or stories.")
    prompt = prompt.replace(
        "Open with a curiosity gap or stakes (\"This one reaction is why you're alive — and 90%\n"
        "    get its exam question wrong.\") or a striking visual shock.",
        "Open with a curiosity gap or stakes (\"This one reaction is why you're alive — and 90%\n"
        "    get its exam question wrong.\"), SHOWN with the topic's real object or phenomenon.")
    prompt = _replace_section(prompt, "VIDEO PROMPT RULES", _EDU_CONTRACT + _EDU_VIDEO_RULES)
    prompt = _replace_section(prompt, "CHARACTER CAST", _EDU_CAST)
    prompt = _replace_section(prompt, "TEMPORAL VISUAL FLOW", _EDU_FLOW)
    prompt = _replace_section(prompt, "ENGINE SELECTION RULES", _EDU_ENGINE)
    prompt = _replace_section(prompt, "VEO MODE", "")
    return prompt.replace(
        "  - thumbnail_concept: Detailed visual concept emphasizing raw human emotion on a face",
        "  - thumbnail_concept: the topic's key apparatus or phenomenon, bold and clear (no faces)")


_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "metadata": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "description": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "thumbnail_concept": {"type": "string"},
            },
            "required": ["title", "description", "tags", "thumbnail_concept"],
        },
        "visual_style_brief": {"type": "string"},
        "characters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "physical_description": {"type": "string"},
                    "role": {"type": "string"},
                    "scenes_present": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["name", "physical_description", "role", "scenes_present"],
            },
        },
        "scene_compositions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {"type": "integer"},
                    "characters_present": {"type": "array", "items": {"type": "string"}},
                    "composition_notes": {"type": "string"},
                },
                "required": ["scene_id", "characters_present", "composition_notes"],
            },
        },
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {"type": "integer"},
                    "narration": {"type": "string"},
                    "image_prompt": {"type": "string"},
                    "video_prompt": {"type": "string"},
                    "engine_type": {"type": "string", "enum": ["veo_cinematic", "code_animator"]},
                    "veo_mode": {"type": "string", "enum": ["keyframe", "direct"]},
                    "overlay_text": {"type": "string"},
                    "concept": {"type": "string"},
                    "visual_kind": {"type": "string", "enum": ["apparatus", "phenomenon", "graph",
                                                               "equation", "diagram", "hook"]},
                    "must_show": {"type": "array", "items": {"type": "string"}},
                    "labels": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["scene_id", "narration", "image_prompt", "video_prompt", "engine_type", "veo_mode", "overlay_text"],
            },
        },
    },
    "required": ["metadata", "visual_style_brief", "characters", "scene_compositions", "scenes"],
}


def _scene_range(target_sec: int) -> str:
    """Scene count for a target length. One sentence per scene runs ~5-6 s, so the old fixed
    "15-20 scenes" produced 90-120 s reels whatever TARGET_VIDEO_DURATION said (a 60 s target came
    back at 103 s and 118 s). 60 s → 9-13 scenes; 90 s → 14-20, the old range."""
    lo = max(5, round(target_sec / 6.5))
    return f"{lo}-{max(lo + 1, round(target_sec / 4.5))}"


class ScriptWriter:
    def __init__(self) -> None:
        self._client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options={"timeout": 120_000},  # 120s for large structured output
        )

    # ── public ──────────────────────────────────────────────────────────────

    def run(self, trend: TrendCandidate) -> VideoScript:
        log.info("Phase 2 – generating script for: '%s'", trend.title)
        raw = self._call_gemini(trend)
        script = self._parse(raw, trend)
        self._save(script)
        log.info(
            "Phase 2 done – %d scenes, title: '%s', style: '%s'",
            len(script.scenes),
            script.metadata.title,
            script.visual_style_brief[:80],
        )
        return script

    # ── private ─────────────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=3, min=5, max=60))
    def _call_gemini(self, trend: TrendCandidate) -> dict:
        if settings.is_education():
            return self._call_gemini_lesson(trend)
        prompt = (
            f"Create a cinematic faceless YouTube video script about this trending topic.\n\n"
            f"Trending video title: {trend.title}\n"
            f"Channel: {trend.channel_title}\n"
            f"Views in {trend.days_since_upload:.1f} days: {trend.views:,}\n"
            f"Niche: {trend.niche_keyword}\n\n"
            f"Target total narration: ~{settings.TARGET_VIDEO_DURATION} seconds — about "
            f"{int(settings.TARGET_VIDEO_DURATION * 2.4)} spoken words in total — across "
            f"{_scene_range(settings.TARGET_VIDEO_DURATION)} highly granular scenes. Respect the length: "
            f"a reel that runs long loses its viewers.\n"
            f"Make it MORE dramatic and MORE cinematic than the reference video.\n\n"
            f"CRITICAL: Each scene MUST contain exactly ONE sentence or short phrase of narration. "
            f"This ensures the visual perfectly maps to the exact context of what is being spoken at that exact moment.\n"
            f"IMPORTANT: Each scene's video_prompt must be 40-80 words with the full "
            f"cinematic structure (camera → subject → environment → lighting → lens → color → audio). "
            f"Use DIFFERENT camera movements for each scene — never repeat the same movement consecutively."
        )

        brand_ctx = self._load_brand_guidelines()
        parts: list = []
        if brand_ctx:
            parts.append(types.Part.from_bytes(data=brand_ctx, mime_type="application/pdf"))
        parts.append(prompt)

        system_prompt = _build_system_prompt()

        response = self._client.models.generate_content(
            model=settings.GEMINI_REASONING_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=_RESPONSE_SCHEMA,
                temperature=0.85,
            ),
        )
        return json.loads(response.text)

    @retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=3, min=5, max=60))
    def _call_gemini_lesson(self, trend: TrendCandidate) -> dict:
        """A LESSON request. The trend request above ("cinematic faceless YouTube script about this
        trending topic… MORE dramatic… DIFFERENT camera every scene") is exactly what pulled lesson
        visuals away from the syllabus, so lessons never see it."""
        subject = (settings.VIDEO_SUBJECT or "").strip() or "the subject"
        prompt = (
            f"Write an exam-ready lesson reel that TEACHES this topic: {trend.title}\n"
            f"Subject: {subject}. Audience: Indian students preparing for CBSE board exams.\n\n"
            f"Target total narration: ~{settings.TARGET_VIDEO_DURATION} seconds — about "
            f"{int(settings.TARGET_VIDEO_DURATION * 2.4)} spoken words in total — across "
            f"{_scene_range(settings.TARGET_VIDEO_DURATION)} scenes. Respect the length.\n"
            f"Each scene is ONE sentence of narration teaching ONE point, and every scene fills "
            f"`concept`, `visual_kind` and `must_show` per the CONCEPT → VISUAL CONTRACT. The visuals must "
            f"show the real apparatus, phenomenon, diagram or graph of THIS topic in every scene — a "
            f"student watching on mute must be able to follow the lesson.\n"
            f"Be NCERT-accurate. Cover the concept, the mechanism, the key equation(s), how it is examined, "
            f"and one memorable recall line."
        )
        schema = json.loads(json.dumps(_RESPONSE_SCHEMA))
        schema["properties"]["scenes"]["items"]["required"] += ["concept", "visual_kind", "must_show", "labels"]
        response = self._client.models.generate_content(
            model=settings.GEMINI_REASONING_MODEL,
            contents=[prompt],
            config=types.GenerateContentConfig(
                system_instruction=_build_system_prompt(),
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.6,          # a lesson wants accuracy over flourish
            ),
        )
        raw = json.loads(response.text)
        thin = [sc.get("scene_id") for sc in raw.get("scenes", []) if len(sc.get("must_show") or []) < 2]
        if thin:
            raise ValueError(f"lesson script missing must_show for scenes {thin}")   # @retry
        kinds = [sc.get("visual_kind") for sc in raw.get("scenes", [])]
        if kinds and kinds.count("diagram") / len(kinds) < 0.30:     # the mix is the point — retry
            raise ValueError(f"lesson script has {kinds.count('diagram')}/{len(kinds)} diagram scenes (< 30%)")
        return raw

    def _parse(self, raw: dict, trend: TrendCandidate) -> VideoScript:
        metadata = VideoMetadata(**raw["metadata"])
        for s in raw["scenes"]:
            # Normalise the model's empty-string "no formula" into a real None.
            if not (s.get("overlay_text") or "").strip():
                s["overlay_text"] = None
            if settings.is_education():
                # Lessons are always keyframe → motion: "direct" text-to-video had no concrete subject
                # (its prompt was the style + "cinematic footage true to the moment"), so it invented one.
                s["veo_mode"] = "keyframe"
                s["engine_type"] = "veo_cinematic"
        scenes = [SceneScript(**s) for s in raw["scenes"]]
        visual_style_brief = raw.get("visual_style_brief", "")

        # Build storyboard from character cast + scene compositions
        characters = [
            CharacterRef(
                name=c["name"],
                physical_description=c["physical_description"],
                role=c.get("role", ""),
                scenes_present=c.get("scenes_present", []),
            )
            for c in raw.get("characters", [])
        ]
        scene_compositions = [
            SceneComposition(
                scene_id=sc["scene_id"],
                characters_present=sc.get("characters_present", []),
                composition_notes=sc.get("composition_notes", ""),
            )
            for sc in raw.get("scene_compositions", [])
        ]
        storyboard = Storyboard(
            characters=characters,
            scene_compositions=scene_compositions,
        ) if characters else None

        log.info(
            "  Storyboard: %d characters, %d scene compositions",
            len(characters), len(scene_compositions),
        )

        return VideoScript(
            metadata=metadata,
            scenes=scenes,
            visual_style_brief=visual_style_brief,
            storyboard=storyboard,
            trend_source=trend,
        )

    def _save(self, script: VideoScript) -> None:
        out = settings.OUTPUT_DIR / "script.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(script.model_dump_json(indent=2), encoding="utf-8")
        log.info("Script saved -> %s", out)

    def _load_brand_guidelines(self) -> bytes | None:
        pdf = settings.BRAND_GUIDELINES_PDF
        if pdf.exists():
            return pdf.read_bytes()
        return None
