"""The lesson is written in three passes, each by the strongest text model we have:

  plan    → beats: id, on-screen title, narration with [[marks]] before the words the picture waits for, and a
            precise description of what is drawn and how it changes;
  review  → a separate fact-checker pass over every number, claim and drawing (wrong maths is never voiced);
  code    → the lesson page itself (engine JS), written against the engine reference and two real chapters,
            with the voiced timings in hand so every action lands on its word.

fix() rewrites the page from concrete problems found by qa.py (errors, overlaps, out-of-frame text, a picture that
does not match the words)."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)
ENGINE = Path(__file__).parent / "engine"
USAGE: list[dict] = []        # real token counts of every call this run (thinking included) → usage.json

PLAN_PROMPT = """You are an expert {subject} teacher and an animation storyboard writer. Plan a short animated lesson
video for {audience} on: "{topic}".

The video is a narrated chalkboard animation (dark green board, chalk-white lines, a few soft accent colours), drawn
with SVG: shapes, lines, arrows, number lines, coordinate planes, geometric figures, formulas, labels, simple
objects{sprites}. No photos, no people talking, no interaction.

Teach through CHANGE in the picture: rearrange, split, balance, count, compare, move, measure. The animation is the
argument, not decoration: the viewer should SEE why it is true. One idea per beat; show it, then name it.

Shape ({seconds} seconds in total, about {words} spoken words):
- "intro": title card + one hook line (a question the lesson answers).
- 4 to 6 lesson beats, each 12–25 s, building one idea at a time, with a concrete worked example with real numbers.
- "check": a question about what was taught, ending with "Pause the video and think." (nothing after it — the
  video holds the question on screen for a few seconds).
- "answer": the worked answer to the check, step by step.
- "wrap": two or three numbered takeaways.

Narration: spoken English for Indian school students — warm, clear, short sentences, no greetings like "Hello
students". It is read aloud by a voice, so write EVERYTHING as words: "a squared plus b squared equals c squared",
"three squared", "nine plus sixteen", "nine point eight metres per second squared", "F equals m a". NEVER put symbols
or formulas in the narration (no ², ³, √, +, −, =, ×, ÷, /, ^, %, π, θ); the picture shows the symbols. Put [[name]] marks
(lowercase ascii, unique within the beat) right BEFORE the word an action waits for — 2 to 5 per beat.
Every number, unit, formula and claim must be correct and within {audience} scope.

Return JSON: {{"title": "...", "hook": "...", "beats": [{{"id": "intro|short_ascii_snake_case|check|answer|wrap",
"title": "short on-screen title (max 6 words)", "narration": "... [[mark]]word ...",
"picture": "exactly what is drawn, where on a 1600x900 board, and what changes at each [[mark]]"}}]}}"""

REVIEW_PROMPT = """You are the strict fact-checker and editor of an animated {subject} lesson for {audience}.
Check EVERY number, unit, formula, definition, worked example and drawing description below. Fix anything wrong,
misleading, out of syllabus scope or not drawable as described; make sure each beat's picture actually shows what its
narration says, and that every [[mark]] in the narration is used by its picture description. The narration is read
aloud: rewrite any symbol or formula in it as words (no ², √, +, =, ×, ÷, /, ^, π in narration). The "check" beat must
end with the question and "Pause the video and think." — its answer belongs in the "answer" beat. Keep the same JSON shape,
beat ids and order unless a beat is wrong. Return JSON {{"plan": <the corrected plan>, "changes": ["what you fixed"]}}.

PLAN:
{plan}"""

CODE_RULES = """You write ONE lesson page for the Dextora Board engine (an SVG timeline animation engine; reference
below). The page becomes a narrated VIDEO: there is NO interaction. Never use `ask`, quiz, choice, blanks, grid, tap,
finishCard or any question card. The "check" beat shows the question with a "Pause and think" tag; its clip ends
with 4 s of silence (D includes it), so draw a small countdown ring that empties over the last 4 s (prog). The
"answer" beat then works the answer out step by step.

OUTPUT only JavaScript: the body of the page's <script>. Start with 'use strict'; end with boot();
Define: const CHAPTER = {{ number: 1, title: {title_js}, minutes: {minutes}, language: 'en' }}; your helpers; then
const BEATS = [ [id, title, (m, D) => {{ ... }}], ... ].map(([id, title, run, extra]) => ({{ id, title, run, ...extra }}));
with EXACTLY these beats, in this order: {ids}.

ALREADY LOADED — never redeclare these names (a duplicate const/function stops the page): everything in engine.js
(G, path, T, M, F, R, E, mk, put, tw, show, hide, draw, pop, pulse, prog, panel, scene, S, COL, UI, MATH, out, io,
back, lin, numberLine, X, Y0, tick, dot, move, brace, plane, axes, rect, arc, fit, slot, eqLine, frac, chip, tokens,
...), figures.js and physics.js (PH, OL, PX, dk, lt, mix, phBlock, phLabel, phSprite, phPerson, phPose, phCar,
phTruck, phBall, phStopwatch, phRoad, phSun, txt, runs, arrowPath, walkTo, meterTrack, wfrac, simClock, ramp,
arrowAt, forceArrow, crate, phActor, phBike, ...), geo.js (every name starting with g: gSquareOn, gPoly, ...) and
board.js (R_FULL, R_FIG, R_SIDE, R_TOP, R_BOTTOM, dTitle, dTitleCard, dSteps, dFit, dLabel, dSprite, dCountdown,
dTakeaways, dBB, dBox).
Prefix EVERY helper and constant you declare with d_ (d_title,
d_GY, ...).

LAYOUT — use board.js (source below); it places things safely by construction:
- Every lesson beat: const p = panel(0); dTitle(p, '<beat title>'); then a figure and/or working in REGIONS:
  R_FIG (left) + R_SIDE (right), or R_TOP + R_BOTTOM, or R_FULL. Never place two things in the same region.
- Figures: const f = dFit(R_FIG, w, h) maps your own figure coordinates into the region (scaled, centred, with
  room for labels); build points with f([x, y]) and draw them with geo.js (gPoly, gSeg, gSquareOn, gLabelSide,
  gLabelIn, gRightAngle, gAngle, gMorph).
- ALL working, formulas, equations and notes go through dSteps(p, R_SIDE or R_BOTTOM, [{{math | text, t: m('…')}}])
  — never place formula or text lines by hand.
- intro: dTitleCard(p, title, hook, m('…')). check: the question with dSteps + dCountdown(p, D). wrap: dTakeaways.
- Physics sprites: dSprite(p, name, {{x, ground, h}}) with h 100-220 px; move them with tw(e, {{x}}, t0, dur).
- Free-hand drawing is allowed only inside a region's box.

FRAME RULES — checked automatically, a violation sends the page back to you:
- Stage 1600x900. Keep everything inside x 60..1540 and y 60..770: y > 780 is the caption band, and the top-right
  corner (x > 1330, y < 85) holds the brand mark.
- Readable on a phone: formulas 52-76 px, titles 44-56, labels and notes >= 30. At most 4-5 lines of text at once.
- USE THE BOARD: the main figure is big (420-650 px tall) and a finished beat spans most of x 60..1540, y 60..770.
  A small figure in a sea of empty board is rejected. Two figures side by side: each about 600 px wide.
- No text may overlap other text or cross a line through its letters; leave 16 px around labels.
- Each beat that changes the picture starts with const p = panel(0); and shows its subject within 0.6 s.
- Use every [[mark]] of the beat's narration with m('name') in THAT beat; never ask for a mark the beat lacks.
- Deterministic: no Math.random, Date, setTimeout, setInterval, requestAnimationFrame, fetch, Audio. Create objects
  and tweens only inside run(m, D) through the engine. Anything a later beat reuses goes on S.
- Draw to scale; say "not to scale" on screen when it is not. Units go in T() text, never inside M().
- Same colour, same meaning across the lesson (e.g. COL.task = what is being found, COL.good = a result).
- Every element you create must be visibly placed (x/y) — nothing left piled at (0,0).
- GEOMETRY: never hand-compute derived vertices. Use geo.js (source below): gSquareOn(A, B, away) for a square built
  outward on a side, gLabelSide / gLabelIn for labels, gRightAngle, gAngle, gPoly, gSeg, gMorph for rearrangements,
  gFit to scale a figure into a box. Choose the few base points, derive the rest with these.
- Maths notation: inside M() parts write exponents as E('2') (never ^ or **), roots as R('25'), fractions as
  F('22', '7'), and ×, ÷, π, ≈, ° as the characters themselves. Titles are Sentence case ("Area of a circle").
- Engine signatures: path(parent, d, attrs, state) — attributes go in the 3rd argument, engine state ({{o: 0}} or
  {{d: 0}}) in the 4th; T/M take {{x, y, size, fill, anchor, o}} in one object.

Style: like the examples — calm chalkboard, one new thing at a time, the picture explains through change."""

FIX_PROMPT = """The lesson page below was checked automatically and has these problems. Fix ALL of them, keep
everything else the same, follow every FRAME RULE, and return the COMPLETE corrected JavaScript (only code).

PROBLEMS:
{problems}

Rewrite only what the problems need; copy every beat that has no problem exactly as it is.

PAGE:
```js
{code}
```"""


def record(resp, model: str) -> None:
    """Adds one call's real token counts (thinking included) to USAGE; every studio call goes through here."""
    u = getattr(resp, "usage_metadata", None)
    if u is not None:
        USAGE.append({"model": model, "in": u.prompt_token_count or 0,
                      "out": u.candidates_token_count or 0, "thinking": u.thoughts_token_count or 0})


def _gen(client, model: str, prompt: str, json_out: bool = False, temperature: float = 0.6) -> str:
    from google.genai import types
    cfg = dict(temperature=temperature, max_output_tokens=60000)
    if json_out:
        cfg["response_mime_type"] = "application/json"
    for attempt in range(3):
        try:
            resp = client.models.generate_content(model=model, contents=prompt,
                                                  config=types.GenerateContentConfig(**cfg))
            record(resp, model)
            if resp.text:
                return resp.text
        except Exception as exc:
            log.warning("  [author] %s attempt %d failed: %s", model, attempt + 1, str(exc)[:200])
    raise RuntimeError(f"{model} returned nothing")


def _json(client, model: str, prompt: str, temperature: float) -> dict:
    """JSON from the model; a malformed reply (a raw newline inside a string) is parsed leniently, then retried."""
    last = None
    def unwrap(v):          # the model sometimes wraps the object in a list: [{...}] → {...}
        return v[0] if isinstance(v, list) and len(v) == 1 and isinstance(v[0], dict) else v
    for _ in range(3):
        text = _gen(client, model, prompt, json_out=True, temperature=temperature)
        try:
            return unwrap(json.loads(text, strict=False))
        except json.JSONDecodeError as exc:
            last = exc
            m = re.search(r"\{.*\}", text, re.S)
            if m:
                try:
                    return unwrap(json.loads(m.group(0), strict=False))
                except json.JSONDecodeError:
                    pass
            log.warning("  [author] malformed JSON (%s) — asking again", exc)
    raise RuntimeError(f"no valid JSON from {model}: {last}")


def _audience(subject: str, grade: int | None) -> str:
    return f"CBSE Class {grade} students" if grade else "Indian high-school students"


def plan(client, model: str, topic: str, subject: str, grade: int | None, seconds: int = 120) -> dict:
    sprites = (" and pixel-art sprites (car, truck, bicycle, runner, two kids, ball, crate, tree, house, lamp, Earth, "
               "Sun, stopwatch, apple, feather, stone)" if subject == "physics" else "")
    p = _json(client, model, PLAN_PROMPT.format(
        subject=subject, audience=_audience(subject, grade), topic=topic, seconds=seconds,
        words=int(seconds * 2.3), sprites=sprites), temperature=0.7)
    return p


def review(client, model: str, the_plan: dict, subject: str, grade: int | None) -> tuple[dict, list[str]]:
    r = _json(client, model, REVIEW_PROMPT.format(
        subject=subject, audience=_audience(subject, grade), plan=json.dumps(the_plan, indent=1, ensure_ascii=False)),
        temperature=0.2)
    fixed = r.get("plan") or the_plan
    old = {b["id"] for b in the_plan["beats"]}
    if not fixed.get("beats") or any(not re.fullmatch(r"[a-z][a-z0-9_]*", b.get("id", "")) for b in fixed["beats"]):
        log.warning("  [review] malformed plan back — keeping the original")
        return the_plan, []
    if {b["id"] for b in fixed["beats"]} != old:
        log.info("  [review] beats changed: %s", [b["id"] for b in fixed["beats"]])
    return fixed, r.get("changes", [])


def _reference() -> str:
    ref = (ENGINE / "engine.md").read_text()
    for sec in ("## Questions", "## Player"):                       # a video has neither
        a = ref.find(sec)
        if a >= 0:
            b = ref.find("\n## ", a + 3)
            ref = ref[:a] + (ref[b + 1:] if b > 0 else "")
    guide = (ENGINE / "authoring.md").read_text()
    guide = guide[:guide.find("## Narration")] if "## Narration" in guide else guide
    return ref + "\n\n" + guide


def _code_block(text: str) -> str:
    m = re.search(r"```(?:js|javascript)?\s*\n(.*?)```", text, re.S)
    code = (m.group(1) if m else text).strip()
    if not code.startswith("'use strict'"):
        code = "'use strict';\n" + code
    return code


def code(client, model: str, the_plan: dict, timings: dict, subject: str) -> str:
    beats = [{"id": b["id"], "title": b["title"], "narration": b["narration"], "picture": b["picture"],
              "seconds": timings[b["id"]]["dur"], "mark_times": timings[b["id"]]["marks"]}
             for b in the_plan["beats"]]
    total = sum(b["seconds"] for b in beats)
    rules = CODE_RULES.format(title_js=json.dumps(the_plan["title"]), minutes=max(1, round(total / 60)),
                              ids=", ".join(b["id"] for b in beats))
    helpers = _helpers(subject)
    examples = ("\n\n=== EXAMPLE lesson page (maths) ===\n" + (ENGINE / "examples" / "maths_multiples.js").read_text()
                + "\n\n=== EXAMPLE lesson page (physics, excerpt) ===\n"
                + (ENGINE / "examples" / "physics_forces_excerpt.js").read_text())
    prompt = (rules + "\n\n=== ENGINE REFERENCE ===\n" + _reference() + helpers + examples
              + "\n\n=== THE LESSON TO BUILD (narration is already voiced: seconds and mark_times are final) ===\n"
              + json.dumps(beats, indent=1, ensure_ascii=False)
              + "\n\nWrite the complete page script now.")
    return _code_block(_gen(client, model, prompt, temperature=0.4))


def _helpers(subject: str) -> str:
    out = ("\n\n=== board.js (already loaded) ===\n" + (ENGINE / "lib" / "board.js").read_text()
           + "\n\n=== geo.js (already loaded) ===\n" + (ENGINE / "lib" / "geo.js").read_text())
    if subject == "physics":
        out += ("\n\n=== figures.js (already loaded) ===\n" + (ENGINE / "lib" / "figures.js").read_text()
                + "\n\n=== physics.js (already loaded) ===\n" + (ENGINE / "lib" / "physics.js").read_text())
    return out


def fix(client, model: str, js: str, problems: list[str], subject: str = "maths") -> str:
    full = CODE_RULES.format(title_js="(keep the page's)", minutes="(keep)", ids="(keep the page's beats)")
    rules = full[full.index("LAYOUT —"):]
    rules += "\n\n=== ENGINE REFERENCE ===\n" + _reference() + _helpers(subject)
    prompt = (rules + "\n\n" + FIX_PROMPT.format(problems="\n".join(f"- {p}" for p in problems),
                                                                  code=js))
    return _code_block(_gen(client, model, prompt, temperature=0.3))


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="../lib/engine.css">
</head>
<body>
<script src="../lib/engine.js"></script>
<script src="../lib/figures.js"></script>
<script src="../lib/actors.js"></script>
<script src="../lib/physics.js"></script>
<script src="../lib/geo.js"></script>
<script src="../lib/board.js"></script>
<script src="audio/en/timings.js"></script>
<script>
{code}
</script>
</body>
</html>
"""


def write_page(lesson_dir: Path, title: str, js: str) -> Path:
    import html
    import shutil
    root = lesson_dir.parent
    for sub in ("lib", "img", "fonts"):                     # the engine sits next to the lesson, as the page expects
        if not (root / sub).exists():
            shutil.copytree(ENGINE / sub, root / sub)
    page = lesson_dir / "index.html"
    page.write_text(PAGE.format(title=html.escape(title), code=js))
    return page
