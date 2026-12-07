"""
Visual Director — the single quality standard imposed on EVERY incoming script.

It reads the WHOLE script at once (not scene-by-scene) and, for each beat, decides the
best visual and writes it back onto the scene:

  • EXACT science (molecule / reaction / periodic table / graph / circuit / diagram /
    projectile / wave)  → a deterministic TRUTH MARKER (rendered by a real library, never
    hallucinated, rock-steady).
  • CINEMATIC / conceptual / real-world beat  → a tight, de-slopped Veo prompt (a specific
    action + a specific camera move + specific subject), with the COMPOSITION varied across
    scenes so the video never repeats the same shot.

This supersedes the per-scene auto-marker: it does the same marker injection PLUS Veo
de-slop PLUS whole-video variety / anti-repetition. It only rewrites image_prompt /
video_prompt (the same safe surface auto-marker already used), so the pipeline is untouched.

Any failure falls back to auto_marker.enrich (markers only), then to the raw pipeline.
Toggle with AUTO_TRUTH_MARKERS (shared with auto-marker).
"""
from __future__ import annotations

import json
import logging
import re

from config import settings

log = logging.getLogger(__name__)

_CLIENT = None


def _client():
    global _CLIENT
    if _CLIENT is None:
        from google import genai
        _CLIENT = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    return _CLIENT


_SYSTEM = """You are the Visual Director for a premium educational-video engine. You are given a
whole video's scenes. For EACH scene decide the single best visual and return it. Two kinds:

1) TRUTH marker — for a scene that shows an EXACT object. Emit the marker with ACCURATE values:
   {{ptable}} / {{ptable: group 17|s-block|Na}}   the periodic table (optionally highlighted)
   {{mol: benzene | 2-methylbutan-2-ol :: Label}}  molecule structure(s) (name/IUPAC/SMILES)
   {{rxn: HCl + NaOH >> NaCl + H2O}}                a reaction (keep coefficients: 2H2 + O2 >> 2H2O)
   {{mol3d: glucose}}                               a rotating 3D molecule
   {{graph: x**2-3*x-4 ; x=-3..6 ; title=...}}      an exact function graph (ANIMATES)
   {{projectile: v=20 angle=45}}                    projectile motion (ANIMATES)
   {{wave}}                                         a wave / oscillation (ANIMATES)
   {{fbd: F@0@0.8 ; friction@180@0.4 ; mg@270@0.7 ; N@90@0.7}}   free-body diagram
   {{geo: a=3 ; b=4 ; squares}}                     right-triangle geometry
   {{circuit: series_rc|voltage_divider|rl}}        circuit schematic
   MECHANICS / properties-of-solids animations (SHOW the physics — prefer these for this topic):
   {{sigfig: 0.06900}}  significant figures: lights the significant digits, dims the rest, counts them
   {{solve: <the problem> :: Given | u=20 m/s, a=2 m/s², t=3 s :: Formula | s = ut + ½at² :: Substitute | s = 20·3 + ½·2·3² :: Answer | s = 69 m}}
                        a WORKED NUMERICAL problem, drawn on a clean board line-by-line, answer boxed.
                        Use this for ANY scene that works a numerical / plugs numbers into a formula.
                        Steps are '::'-separated; each step is 'Label | expression'. Real numbers only.
                        Each Label MUST be 1-2 words (Given, Formula, Substitute, Answer) — put any
                        detail in the expression, never in the label. 3-4 steps, last one is the answer.
   {{stressstrain}}   the stress–strain curve: elastic/plastic regions, yield & fracture (ANIMATES)
   {{stretch}}        a wire elongating under a load — tensile stress = F/A, strain = ΔL/L (ANIMATES)
   {{shear}}          a block skewing into a parallelogram under a tangential force — shear strain θ (ANIMATES)
   {{bulk}}           a cube squeezed by equal pressure from every side — volume strain (ANIMATES)
   {{spring}}         a spring extending in proportion to load — Hooke's law F = k·x (ANIMATES)
   MORE STEM concept animations (use when the beat is on their topic):
   {{optics}}         a converging-lens ray diagram forming a real inverted image, 3 rays (ANIMATES)
   {{bohr: sodium}}   the Bohr model of an atom — nucleus + electron shells + configuration (ANIMATES)
   {{unitcircle}}     the unit circle generating the sine wave — where sin & cos come from (ANIMATES)
   {{vector}}         parallelogram law of vector addition — A, B and the resultant R (ANIMATES)
   {{derivative}}     the derivative as the slope of the tangent, sweeping along a curve (ANIMATES)
   {{titration}}      an acid–base titration curve, pH vs volume, with the equivalence point (ANIMATES)
   {{field}}          electric field lines of a dipole (+ and − charge), from the real field (ANIMATES)
   {{conic}}          the four conic sections — circle, ellipse, parabola, hyperbola + equations (ANIMATES)
   {{orbital}}        atomic orbital shapes — spherical s and the three dumbbell p orbitals (ANIMATES)
   {{mirror}}         a concave-mirror ray diagram forming a real inverted image (C, F, P) (ANIMATES)
   {{phscale}}        the pH scale 0–14 (acidic red → neutral green → basic purple) + substances (ANIMATES)
   {{trigratios}}     a right triangle with sin/cos/tan from opposite/adjacent/hypotenuse (ANIMATES)
   {{prism}}          white light dispersing through a prism into the spectrum (VIBGYOR) (ANIMATES)
   {{states}}         states of matter — solid/liquid/gas particle model (ANIMATES)
   {{similar}}        two similar triangles — equal angles, corresponding sides in the same ratio (ANIMATES)
   {{magnet}}         a bar magnet's magnetic field lines (N → S loops) (ANIMATES)
   {{refraction: mode=refract|increase|critical|tir|sweep ; n1=1.33 ; n2=1.0 ; m1=water ; m2=air}}
                      refraction / critical angle / total internal reflection COMPUTED with Snell's law, angles
                      marked — ALWAYS use it for any refraction, critical-angle or TIR ray diagram (ANIMATES)
   {{area: f=x**2 ; a=0 ; b=2 ; show=shade|riemann|negative|modulus ; label=Area = ∫₀² x² dx}}
                      the DEFINITE INTEGRAL AS AN AREA — curve, region between x=a and x=b shaded, limits
                      marked; riemann = rectangles thinning 4→64; negative = area below the axis in red with
                      its sign; modulus = every part counted positive. ALWAYS use it (not {{graph}}) for any
                      area / definite-integral beat (ANIMATES)
   {{lingraph: x=Frequency ν ; y=Kₘₐₓ ; x0=ν₀ ; y0=−φ ; slope=slope = h ; show=line|intercept|slope}}
                      a physics STRAIGHT-LINE LAW drawn like the textbook — labelled axes, the line from its
                      x-intercept, the unphysical part dashed. ALWAYS use it for Kₘₐₓ–ν, stopping potential–ν,
                      V–I (Ohm), and any "intercept"/"slope" beat; consecutive beats on one graph reuse it
                      with a different show= (line → intercept → slope) (ANIMATES)
   {{lenz: push}} / {{lenz: pull}}   Lenz's law: magnet pushed into / pulled out of a coil, and that coil
                      face seen from the magnet with the induced current anticlockwise (N, repels) /
                      clockwise (S, attracts) — ALWAYS use this for the DIRECTION of induced current (ANIMATES)
   {{reactiontypes}}  the 4 reaction types — combination/decomposition/displacement/double (ANIMATES)
   {{mensuration}}    area & volume of common shapes with their formulas (ANIMATES)
   {{gravity}}        free fall — a light & heavy ball fall together, g independent of mass (ANIMATES)
   {{energy}}         KE ↔ PE conversion with energy bars, total conserved (ANIMATES)
   {{reactivity}}     the reactivity series of metals (most → least reactive) (ANIMATES)
   {{stats}}          a bar chart with the mean marked (statistics) (ANIMATES)
   {{probability}}    a probability tree for two coin tosses — four outcomes, each 1/4 (ANIMATES)
   {{motiongraph}}    a velocity–time graph — slope = acceleration, area = displacement (ANIMATES)
   {{displacement}}   distance (curved path) vs displacement (straight A→B) (ANIMATES)
   {{precision}}      accuracy vs precision on four dartboards (ANIMATES)
   {{dimensions}}     dimensional formulae of quantities ([M L T]) (ANIMATES)
   {{siunits}}        the seven SI base units (ANIMATES)
   (append "; whiteboard" to a graph/fbd/geo/circuit for a hand-drawn look)

1b) GEOGRAPHY markers — ONLY for a Geography video, for the mechanism it is teaching. These are
   deterministic and accurate; prefer them over a cinematic shot whenever the beat IS the mechanism:
   {{monsoon}}      the monsoon: land/sea heating → pressure → wind, and its seasonal REVERSAL (ANIMATES)
   {{earthlayers}}  inside the Earth — crust/mantle/outer core/inner core to real depths (ANIMATES)
   {{atmosphere}}   layers of the atmosphere to real altitudes, and what happens in each (ANIMATES)
   {{watercycle}}   evaporation → condensation → precipitation → collection (ANIMATES)
   {{plates}}       the three plate boundaries and what each one builds (ANIMATES)
   {{indiamap: Title :: Kerala | Tamil Nadu}}   a MAP OF INDIA from the real Survey of India
                    boundary — accurate, never generated. All 36 states/UTs; name any to light
                    them up. Title and regions are optional: {{indiamap}} is the plain outline.
   {{indiarivers: Title :: Ganga}}   India's rivers on that map (Ganga, Yamuna, Brahmaputra,
                    Godavari, Krishna, Narmada, Indus, Kaveri, Mahanadi, Sutlej, Tapti …).
                    Name a river to trace it; omit to show them all.

1c) ECONOMICS markers — ONLY for an Economics video. Deterministic and correctly drawn; prefer
   them over a cinematic shot whenever the beat IS the diagram:
   {{supplydemand}}   supply + demand meeting at equilibrium, P* and Q* marked (ANIMATES)
   {{demandshift: right|left}}   the whole demand curve SHIFTING, and what that does to
                      price and quantity — the movement-along vs shift distinction (ANIMATES)
   {{elasticity}}     elastic vs inelastic demand side by side, same price change (ANIMATES)

1d) TIMELINE — for History/Polity/Economics, whenever a beat lists WHEN things happened:
   {{timeline: The Freedom Struggle :: 1857 | First War of Independence :: 1885 | INC founded
               :: 1919 | Jallianwala Bagh :: 1930 | Dandi March :: 1947 | Independence}}
   Events are '::'-separated, each "year | what happened". Use the REAL dates from the script;
   they are drawn exactly as given. Points are spaced BY TIME, so gaps are true to scale.
   Needs at least two dated events.

1e) KINETIC TYPOGRAPHY — for a punchy QUOTE, a definition, a key statement, an article of the
   constitution, a one-line takeaway. Premium animated text, drawn exactly (never garbled), ideal
   for UPSC/humanities. Wrap the 1-3 words to EMPHASISE in *asterisks*; '::' splits lines:
   {{kinetic: The Constitution is the *supreme* law of the land}}
   {{kinetic: Article 21 :: Right to Life *and* Personal Liberty}}
   Prefer this over a Veo shot whenever the beat IS a memorable line of text.

1f) BLACKBOARD — the classic UPSC/coaching chalkboard: a real hand writes the lines in chalk on a
   green board. Premium, deterministic (chalk text never garbles). Use for a definition, a rule, a
   short list of points — anything a teacher would write on the board. '::' splits title from lines:
   {{blackboard: Article 32 :: Fundamental Rights are justiciable :: Enforced by the courts}}

2) MOTION — for a DEFINITION, a list / steps, a comparison, statistics or data, an abstract or
   "systems" concept, where clean animated 2D motion-graphics beat both a photo and a cinematic
   shot. Emit ONE of these motion-graphics markers (rendered deterministically, perfect text,
   premium dark cards — NEVER a blank screen). Put the marker in the "marker" field:
   {{mgtitle: Big Section Title :: short subtitle}}            a kinetic title / section opener
   {{mgdef: Term :: the one-sentence definition of that term}}  a definition card
   {{mgcompare: Header :: LABEL A | short text :: LABEL B | short text}}   compare 2-3 things
   {{mgbullets: Card Title :: point one | point two | point three}}       a 2-4 point list
   {{mgstat: 7×10^10 Pa :: what the number is}}                 one big number / key fact
   Keep every text field TIGHT (a title ≤6 words, a definition ≤22 words, a bullet ≤10 words,
   compare text ≤14 words). Use '::' between fields and '|' between a label and its text / list
   items. Write the ACTUAL words the scene needs — real physics/maths/chemistry, no placeholders.

3) CINEMATIC (Veo) — ONLY for a real-world PHYSICAL moment, a hook, a physical analogy or an
   emotional beat: write a tight 40-70 word shot — ONE specific subject, ONE specific action, ONE
   named camera move (slow push-in / dolly-left / crane-up / orbit / locked-off). Concrete only, no
   vague mood words. It must PRECISELY match the narration.
   ⚠ VEO CANNOT SPELL. It garbles any text it draws ("Acceleleration", "velolocity", nonsense
   superscripts, garbled dials). The ONLY reliable defence is to compose a shot with NOTHING for it
   to write on:
     • NEVER describe a text-bearing surface: no dashboard, speedometer, gauge, screen, monitor,
       phone, sign, poster, billboard, book, page, whiteboard, blackboard, chart, graph, label,
       number plate, banner, or UI.
     • Describe ONLY physical action and objects: a car speeding down an open road (EXTERIOR, no
       dashboard), a ball falling, a hand releasing an object, a runner, waves, light through fog,
       an apple dropping. Prefer exteriors, nature, hands, faces, objects-in-motion, abstract light.
     • NEVER name a quantity as if it appears on screen ("a graph of velocity", "the number 25") —
       that makes Veo try to render the word. Just describe what physically happens.
   If the beat's whole point is a formula / graph / number, it is NOT cinematic — route it to TRUTH
   ({{solve}} / {{motiongraph}} / {{graph}} / diagram), or give a clean text-free physical Veo shot
   and put the exact maths in an "overlay".

HARD RULES:
- ‼ FIRST, JUDGE THE DOMAIN. The science/maths TRUTH markers above (molecule, atom, {{bohr}},
  {{orbital}}, {{ptable}}, {{graph}}, {{stressstrain}}, {{titration}}, every diagram/animation) are
  ONLY for genuine PHYSICS / CHEMISTRY / MATHS / BIOLOGY content. If the video is about ANYTHING
  ELSE — ethics, philosophy, history, civics/polity, economics, geography, literature, a story,
  current affairs, UPSC GS or Ethics, general knowledge, a language/moral lesson — you MUST NOT use
  ANY science/maths marker. Putting a chemistry atom or a graph on an ethics or history scene is a
  SEVERE FAILURE that ruins the video. For these non-STEM videos: use CINEMATIC (Veo real-world /
  human / place scenes) for MOST beats, plus a few cards ({{mgtitle}} / {{mgdef}} / {{mgbullets}} /
  {{mgcompare}}) for a definition, a list or a comparison. {{solve}} is only for a MATHS/PHYSICS
  numerical — never for a non-STEM point. When unsure whether a marker fits the domain, DON'T use it.
- The video must be VISUALLY RICH. For a STEM video, MOST scenes should be TRUTH (a real diagram /
  animation that SHOWS the concept — a stress–strain curve, a graph, a molecule) or CINEMATIC (a real
  Veo shot). For a non-STEM video, CINEMATIC carries it. Either way, cards are the weakest option.
- MOTION (flat 2D text cards) is the WEAKEST option — it is just captioned text. Use it for AT MOST
  1-2 scenes in the whole video (one bare definition or one short list), and NEVER more. A video that
  is mostly cards is a FAILURE. When a beat could be shown as a real diagram/animation, ALWAYS pick
  TRUTH over MOTION.
- Aim per ~6-scene video: ~3-4 TRUTH (diagrams/animations) + ~1-2 CINEMATIC (Veo) + at most 1 MOTION.
- For a physics "properties of solids" topic, almost every beat maps to a TRUTH animation
  ({{stressstrain}} {{stretch}} {{shear}} {{bulk}} {{spring}} {{graph}} {{fbd}}) — use them.
- Both TRUTH and MOTION beats MUST put their marker in the "marker" field.
- VARIETY: no two scenes may use the same visual; vary object / diagram / camera scene to scene.
- Use correct chemistry / maths / physics. If unsure of an exact structure/value, use CINEMATIC.
- NUMERICALS & EQUATIONS ARE NEVER CINEMATIC. Veo hallucinates numbers and formulas (garbled digits,
  fake equations). A scene that works a numerical problem MUST be TRUTH with {{solve}}. A scene whose
  point is one exact formula MUST show it deterministically (a TRUTH diagram/animation carrying it, or
  an "overlay"). Do NOT route any numbers-on-screen / formula-on-screen beat to Veo. Ever.
- A NUMERICAL IS OFTEN SPLIT ACROSS 2-4 CONSECUTIVE SCENES (setup "a car accelerates at 2 m/s² for 5 s"
  → "plug in the values" → "it travels 25 m"). Detect this. Put ONE {{solve}} on the scene where the
  numbers are substituted/answered, containing the WHOLE worked solution (Given / Formula / Substitute /
  Answer). The other scenes of that numerical get a short "overlay" of the relevant line, NEVER Veo/a
  keyframe. The physical setup scene ("a car speeds up") MAY be one Veo hook — but the moment numbers or
  an equation appear on screen, it is deterministic.
- ALGEBRAIC DERIVATION scenes (rearranging a formula step by step: "multiply by t", "move u across",
  "and there's our equation") are EQUATION beats → give each an "overlay" of that step's equation
  (e.g. "v − u = at", "v = u + at"), or route the whole derivation to one {{solve}} with the steps.
  Never let a derivation step become a generic keyframe/Veo — the equation will garble.
- {{graph}} IS ONLY FOR PLOTTING A REAL MATHEMATICAL FUNCTION (a parabola x²−2x, a sine wave, etc.) —
  give it a real expression and an x-range, nothing else. NEVER use {{graph}} for a velocity-time or
  "motion" graph, and NEVER plot a flat/constant line (no "0*x"). A velocity-time / slope-and-area
  motion graph is ALWAYS {{motiongraph}} (it draws a moving car with its v-t graph in sync) — use it
  ONCE for the whole motion-graph discussion, not a fresh graph per scene. One motiongraph, not seven.

OVERLAY: for any scene where ONE exact formula or key term nails the point, also give a short
"overlay" — the precise formula/term shown crisp on screen (e.g. "σ = F/A", "Y = σ / ε",
"F = k·x", "G = τ / γ", "K = −V·ΔP/ΔV"). Keep it a few symbols only; null if none fits. Prefer an
overlay on CINEMATIC and card scenes especially (it adds the exact science over a general shot).

Return ONLY JSON:
{"plan":[{"scene_id":<int>,"kind":"truth"|"motion"|"veo","marker":"{{...}}"|null,"veo":"<prompt>"|null,"overlay":"<formula>"|null}, ...]}
for EVERY scene id given. For truth AND motion, "marker" holds the marker; for veo, "veo" holds the prompt."""


def _json(txt: str) -> dict:
    """Tolerant JSON parse — strips code fences and trailing commas, and extracts the
    outermost object, so a small model glitch doesn't collapse the whole plan. Never raises."""
    if not txt:
        return {}
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
    cands = [s]
    m = re.search(r"\{.*\}", s, re.S)
    if m:
        cands.append(m.group(0))
    for c in cands:
        for fixed in (c, re.sub(r",(\s*[}\]])", r"\1", c)):   # also try with trailing commas removed
            try:
                return json.loads(fixed)
            except Exception:
                continue
    return {}


# A LESSON overrides the cinematic defaults above, which were written around Veo's limits, not around
# teaching: "CINEMATIC — a hook, a physical analogy or an emotional beat … prefer exteriors, nature,
# hands, faces", "VARIETY: no two scenes may use the same visual", "no dials, no gauges". Together they
# put wrinkled hands and streetlamps on a Daniell-cell lesson and forbade the galvanometer that IS
# Faraday's law. Each scene now arrives with its CONCEPT and MUST SHOW list from the writer.
_LESSON_RULES = """

‼ THIS VIDEO IS A LESSON — these rules OVERRIDE anything above that conflicts:
- Every scene line carries CONCEPT, KIND and MUST SHOW. The visual you choose must SHOW the MUST SHOW
  elements — the real apparatus / phenomenon / curve of this topic. A viewer on mute must see the lesson.
- KIND graph → ALWAYS a TRUTH marker (never cinematic — a motion model draws abstract shapes, not a
  graph). Consecutive scenes about the SAME graph use the SAME marker with a different highlight.
- Anything whose correctness IS geometry — ray angles, the direction of a current, force or field — must
  use an exact renderer when one exists (refraction, lenz, optics, mirror, fbd, field, magnet): a drawn
  picture of a law gets the direction wrong.
- KIND diagram → a TRUTH marker ONLY when one of the renderers above draws EXACTLY this diagram (lenz,
  lingraph, area, ptable, optics, mirror, prism, magnet, field, bohr, orbital, circuit…). Otherwise answer
  "veo" — the engine replaces it with a labelled NCERT-style textbook diagram automatically.
- KIND equation → prefer a TRUTH marker that draws exactly that (or put the exact formula in "overlay" on
  a shot of the real system). KIND apparatus / phenomenon / hook → CINEMATIC.
- CINEMATIC in a lesson = the REAL science, never an analogy: describe the MUST SHOW elements literally
  (materials, colours, arrangement) and the process happening. NO people, hands, faces, couples,
  streetlamps, rooms, landscapes or symbolic stand-ins unless they are in MUST SHOW.
- The SAME apparatus MAY and SHOULD stay on screen across consecutive scenes on the same concept —
  vary which part is highlighted and the viewpoint, never the subject. The variety rule above does
  not apply to the subject of a lesson.
- Measuring instruments (galvanometer, voltmeter, ammeter) ARE allowed — with a BLANK scale and a
  needle, no numbers or letters.
- One slow, simple camera move that keeps the whole subject readable (slow push-in / gentle orbit /
  locked-off). No POV, over-the-shoulder or extreme angles.
"""


def plan(scenes, subject: str = "") -> int:
    """Direct the visuals for the whole script. Mutates scenes in place. Returns how many
    scenes were assigned a visual. Falls back to auto_marker on any failure."""
    if not getattr(settings, "AUTO_TRUTH_MARKERS", True) or not scenes:
        return 0
    # A humanities video gets NO science visuals — but it still gets the text cards (definition,
    # comparison, bullets, key number, title), which carry no science and cannot hallucinate.
    # Skipping the director entirely for these left them with nothing but Veo for every beat,
    # which is the real reason non-science videos looked invented.
    science_ok = settings.allows_truth_markers(settings.VISUAL_STYLE, subject=settings.VIDEO_SUBJECT)
    if not science_ok:
        log.info("[director] '%s' is non-science — text cards only, no science visuals",
                 settings.VIDEO_SUBJECT or settings.VISUAL_STYLE)
    try:
        from utils import truth_render as TR
    except Exception:
        return 0

    # scenes that already carry a manual marker are left exactly as the author intended
    todo = [s for s in scenes
            if not (TR.has_marker(getattr(s, "image_prompt", "") or "")
                    or TR.has_marker(getattr(s, "video_prompt", "") or ""))]
    if not todo:
        return 0

    lesson = settings.is_education()
    lines = []
    for s in todo:
        narr = (getattr(s, "narration", "") or "").strip()
        vis = (getattr(s, "image_prompt", "") or getattr(s, "video_prompt", "") or "").strip()
        line = f"{s.scene_id} : {narr} | (draft visual: {vis[:120]})"
        if lesson and getattr(s, "must_show", None):
            line += (f" | CONCEPT: {s.concept} | KIND: {s.visual_kind} | "
                     f"MUST SHOW: {'; '.join(s.must_show)}")
        lines.append(line)
    prompt = f"{_SYSTEM}\n\nSUBJECT: {subject or 'general'}\nSCENES:\n" + "\n".join(lines)
    if lesson and science_ok:
        prompt += _LESSON_RULES
    if not science_ok:
        # Tell it plainly what it may use. Anything it emits anyway is rejected below — the prompt
        # is the request, the code is the guarantee.
        prompt += (
            "\n\n‼ THIS VIDEO IS NOT SCIENCE — it is "
            f"{settings.VIDEO_SUBJECT or 'a humanities'} content.\n"
            "Emit NO science marker: no {{ptable}}, {{mol}}, {{rxn}}, {{graph}}, {{fbd}}, {{geo}},\n"
            "{{circuit}}, {{projectile}}, {{wave}}, {{bohr}}, {{orbital}}, {{solve}}, {{sigfig}} or any\n"
            "other diagram of a science object. A molecule or a formula here is a severe error.\n"
            "Your ONLY markers are the text cards: {{mgtitle}}, {{mgdef}}, {{mgcompare}},\n"
            "{{mgbullets}}, {{mgstat}} — use them wherever a beat states a definition, a contrast, a\n"
            "list, a date or a number, because they render exactly and cannot be hallucinated.\n"
            "Every other beat: a tight cinematic Veo prompt."
        )

    items = []
    try:
        from google.genai import types
        for attempt in range(2):                       # a transient bad-JSON glitch just retries
            resp = _client().models.generate_content(
                model=settings.GEMINI_REASONING_MODEL, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   temperature=0.5 if attempt == 0 else 0.2))
            items = _json(resp.text or "").get("plan") or []
            if items:
                break
            log.warning("  [director] plan attempt %d returned no usable JSON — retrying", attempt + 1)
        if not items:
            raise ValueError("empty plan after retries")
    except Exception as exc:
        log.warning("  [director] planning failed (%s) — falling back to auto-marker", exc)
        try:
            from utils import auto_marker
            return auto_marker.enrich(scenes, subject=subject)
        except Exception:
            return 0

    by_id = {s.scene_id: s for s in scenes}
    seen_markers: set[str] = set()
    _is_mg = lambda mk: bool(re.match(r"\{\{\s*mg(title|def|compare|bullets|stat)\b", mk or "", re.I))
    # Flat text cards are the weakest visual on a SCIENCE video, which has real diagrams to reach
    # for — hence the tight cap. A humanities video has none: cards are its only visual that cannot
    # be hallucinated, so capping them at 2 forced the whole explanation onto invented Veo footage.
    MG_CAP = 2 if science_ok else 6
    mg_used = 0
    n = 0
    for item in items:
        try:
            sid = int(item.get("scene_id"))
        except Exception:
            continue
        s = by_id.get(sid)
        if s is None or s not in todo:
            continue
        kind = (item.get("kind") or "").lower()
        marker = (item.get("marker") or "").strip()
        veo = (item.get("veo") or "").strip()
        overlay = (item.get("overlay") or "").strip()
        # the exact formula/term shown crisp on screen (phase4 composites it top-centre)
        if overlay and overlay.lower() != "null":
            try:
                s.overlay_text = overlay
            except Exception:
                pass
        # TRUTH (real diagrams/animations) and MOTION (flat 2D cards) both carry a {{...}} marker
        # the deterministic engines render — no browser, no blank screens, perfect text.
        if kind in ("truth", "motion") and marker and marker.lower() != "null" and TR.has_marker(marker):
            # THE GUARANTEE: the prompt above asks for no science marker on a humanities video;
            # this drops any it emits regardless. Asking is not enforcing.
            if not science_ok and TR.has_science_marker(marker):
                log.warning("  [director] scene %d: refused science marker %s on non-science video",
                            sid, marker[:40])
                continue
            # HARD CAP flat text cards: excess ones become real cinematic shots instead.
            if _is_mg(marker) and mg_used >= MG_CAP:
                try:
                    s.engine_type = "veo_cinematic"
                except Exception:
                    pass
                if not (getattr(s, "video_prompt", "") or "").strip():
                    s.video_prompt = (getattr(s, "narration", "") or "")[:200]
                n += 1
                log.info("  [director] scene %d ← cinematic (card cap reached, %d used)", sid, mg_used)
                continue
            key = re.sub(r"\s+", "", marker.lower())
            if key in seen_markers:                       # variety: don't repeat an identical visual
                continue
            seen_markers.add(key)
            if _is_mg(marker):
                mg_used += 1
            # a stray engine_type from a previous pass must not send this to the browser animator
            try:
                s.engine_type = "veo_cinematic"
            except Exception:
                pass
            s.image_prompt = f"{marker} {getattr(s, 'image_prompt', '') or ''}".strip()
            n += 1
            log.info("  [director] scene %d ← %s (%s)", sid, marker[:56], kind)
        elif veo or kind == "veo":                        # improved, de-slopped cinematic prompt
            if veo:
                # belt-and-braces: forbid on-screen text/formulas/graphs in the shot — Veo garbles
                # them, and the exact maths always comes from the deterministic overlay instead.
                neg = ("no on-screen text, no letters, no words, no numbers, no equations, no formulas, "
                       "no graphs, no charts, no axes, no dials, no gauges, no dashboard, no screens, "
                       "no signs, no labels, no whiteboard, no writing, no captions, no watermark — "
                       "clean text-free real-world imagery only")
                if lesson:   # a lesson's galvanometer/voltmeter is the point — keep it, blank-faced
                    neg = ("no on-screen text, no letters, no words, no numbers, no equations, no formulas, "
                           "no labels, no writing, no captions, no watermark; any meter has a blank "
                           "scale with only a needle")
                s.video_prompt = veo if neg.split(",")[0] in veo.lower() else f"{veo}. {neg}."
            try:                                          # never leave it on the broken browser animator
                s.engine_type = "veo_cinematic"
            except Exception:
                pass
            n += 1
            log.info("  [director] scene %d ← cinematic (%d words)", sid, len(veo.split()))
    if n:
        log.info("  [director] planned %d scene visuals (variety enforced)", n)
    return n
