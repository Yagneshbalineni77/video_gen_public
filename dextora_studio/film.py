"""Physics and chemistry lessons as showtime canvas films (runtime/film.js): one continuous world drawn on a canvas
as a pure function of time, a camera that flies between its parts, particles that show what flows, eased reveals
on the spoken words — the way showtime's best explainers are made. Gemini writes scenes.js against the Film API
reference and a complete example film; every time comes from our voice's cue table (voice/cues.js, VO)."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from dextora_board.author import _gen
from dextora_studio import st

log = logging.getLogger(__name__)
KIT = Path(__file__).resolve().parent / "kit" / "dextora_kit.js"
EXAMPLE = Path("/home/yagneshbalineni007/ref/showtime-examples/examples/02-explainer-heat-pump/project/scenes.js")

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<link rel="stylesheet" href="/_lib/@fontsource-variable/inter/index.css">
<link rel="stylesheet" href="/_lib/@fontsource/instrument-serif/index.css">
<link rel="stylesheet" href="/_lib/@fontsource/instrument-serif/400-italic.css">
<script src="/_st/stage.js"></script>
<script src="/_st/film.js"></script>
<script type="module" src="/_st/components/index.js"></script>
<style>:root {{ --cap-accent: #ffb547; --cap-font: 'Inter Variable', sans-serif; --cap-weight: 700; }}
body {{ font-family: 'Inter Variable', sans-serif; background: #0b1420; }}</style>
</head><body>
<div data-st="caption-karaoke" data-src="voice/vo.words.json" data-style="clean-pop" data-skip-lines="ask"></div>
<script src="voice/cues.js"></script>
<script>var F = Film;   /* top-level helpers may use F too (it is also every scene function's parameter) */</script>
<script src="kit.js"></script>
<script src="scenes.js"></script>
<script>
  // A scene may be handed to F.sequence directly, which calls it as (local, progress, T): every scene_* function is
  // wrapped so it always receives (T, Film) however it is called.
  Object.keys(window).filter(function (k) {{ return /^scene_/.test(k) && typeof window[k] === 'function'; }})
    .forEach(function (k) {{
      var f = window[k];
      window[k] = function (a, b, c) {{
        return (b && typeof b === 'object') ? f(a, b) : f(typeof c === 'number' ? c : a, Film);
      }};
    }});
</script>
<script>
  Film.start({{
    look: {{ base: 'film', grain: 0.03, grainFps: 0, weave: 0, leak: 0.1, dust: 0.08, vignette: 0.4 }},
    design: [1920, 1080],
    palette: {{ bg: '#0b1420', ink: '#f2ece0', muted: '#b9c2cc', accent: '#ffae52', accent2: '#4fc3ff' }},
    fonts: ['400 1em "Instrument Serif"', 'italic 400 1em "Instrument Serif"', '500 1em "Inter Variable"',
            '600 1em "Inter Variable"', '700 1em "Inter Variable"', '800 1em "Inter Variable"'],
    acts: {acts},
    scenes: drawFilm,
  }});
</script>
</body></html>
"""

AUTHOR = """You are the motion designer behind showtime's best explainer films. Write scenes.js for a premium
narrated {subject} lesson for {audience}, as a showtime canvas film (Film API reference and a complete example film
below). The narration is already voiced in Hinglish; you design what the viewer SEES. Return ONLY the JavaScript file.

LAYOUT BY CONSTRUCTION (mandatory): every scene draws K.title(kicker, title, p) for its heading, then ALL its
content inside K.stage(function () {{ … }}) using STAGE coordinates: x 0..1600, y 0..600 (centre 800, 300). The
stage sits between the title band and the captions and clips to itself, so nothing can cover a title or a caption.
Fill the stage: the main subject spans most of its 600 px height. A camera (F.withCamera) goes INSIDE K.stage.

THE DEXTORA KIT (loaded before your file, global K) — premium, consistent science pieces. COMPOSE THE FILM FROM
THEM; use raw F.* drawing only for what the kit has no piece for:
  K.backdrop(T, {{floor: y}})            first call in drawFilm: the lit night-lab ground for the whole frame
  K.title(kicker, title, p)            top-left kicker + headline on a soft plate (every chapter)
  K.statement(text, x, y, p, {{size}})   a big centred statement      K.tag(text, x, y, p, {{color, size}}) a label pill
  K.formula('2H2 + O2 -> 2H2O', x, y, {{size, color, alpha, align}})   true subscripts (digits after a letter),
                                       ^2 superscripts, '->' drawn arrow — use it for EVERY formula
  K.tile(label, value, x, y, p, {{color}})            a count tile ("H", 4)
  K.summary(head, ['item', …], x, y, w, p)          numbered recap card
  optics: K.medium({{x,y,w,h}}, 'Water', K.C.water, p, {{labelX, labelY}}) · K.normal(x, y, halfLen, p) ·
          K.ray([[x,y], [x,y], …], p, {{color}}) glowing ray with arrowheads · K.angle(x, y, deg1, deg2, r, p,
          'i = 45°', color, labelDeg) arc + label (degrees: 0 = right, 90 = down, -90 = up) ·
          K.along(x, y, deg, dist) → point · K.beaker(x, y, w, h, {{level, liquid}}) → {{surface}}
          PHYSICS IS COMPUTED BY THE KIT — never draw a refracted ray or a bent pencil by hand:
          K.refraction(x, y, iDeg, n1, n2, p, {{down: true|false, len1, len2}}) normal + incident + refracted ray
          (Snell's law) + both labelled angle arcs; down: false = light going UP (e.g. water 1.33 -> air 1.0) ·
          K.snell(iDeg, n1, n2) → refraction angle (null = total internal reflection) ·
          K.pencilInWater(x0, y0, tipX, tipY, surfaceY, p, {{real: 0..1}}) the apparent bent pencil (the part under
          water looks RAISED, towards the surface), optionally the real position dashed
  chemistry: K.atom('O', x, y, r, p) glossy atom · K.molecule('H2O'|'H2'|'O2'|'CO2'|'CH4'|'NH3'|'HCl'|'NaCl'|
          'N2'|'Cl2', x, y, r, p, {{rot, name}}) · K.group(['H2','H2','O2'], cx, cy, r, p, {{cols, ps}}) neat rows ·
          K.balance(x, y, w, null, p, ['H2','H2','O2'], ['H2O','H2O'], {{ps: [...], psR: [...]}}) — give molecule
          LISTS: the kit lays them out on the pans and tilts by real atomic mass (level when balanced)
  colours: K.C.amber K.C.teal K.C.blue K.C.pink K.C.green K.C.violet K.C.ink K.C.muted K.C.water
Sizes: atoms r 40-70, formulas 72-110 px, rays width 10+ — big.
Separate molecules are never touching: centres at least 5 r apart (K.group does it) — two molecules drawn close
read as one wrong molecule. Count tiles must always equal the atoms drawn at that moment.

THE CRAFT (this is what makes the example beautiful — do the same):
- Build ONE continuous world for the lesson (e.g. a glass of water on a table under a window for refraction; a lab
  bench with flasks and floating molecules for a reaction) and let a camera (F.withCamera with keyframes) fly
  between its parts — push in to a detail, pan to the next part, pull back for the whole picture. Use F.sequence
  only for real chapter changes (2-4 in the film), with soft transitions.
- Show what flows: particles (F.field, dots moving along paths), glowing light rays drawn on with F.path, arrows,
  F.glow on the thing that matters right now, labels in rounded pills, numbered badges, F.counter for numbers.
- Depth and atmosphere: a lit background (radial glows), a ground/table, soft shadows, parallax layers.
- SCALE: the subject fills the frame. Molecules, rays, objects and diagrams are BIG (the thing being explained
  spans 50-80% of the frame height); push the camera in on details instead of drawing small things in empty space.
  Never leave large empty dark areas.
- Every reveal eases (F.seg with 'outCubic' / 'inOutSine' / 'camera'), entrances decelerate, exits are faster.
- Times: never type a number of seconds. Every scene and reveal is cued from the voice's table VO (loaded before
  your file): VO.lines.<id>.start / .end / .slot_end, and VO.words.<id>[k] = [word, start, end] (k = index of the
  word in that line). Build your own cue object from it at the top, e.g.
  var W = function (id, word, n) {{ … find the n-th word in VO.words[id] … }}; var C = {{ hook: VO.lines.hook.start, … }}.
  The film's total length is VO.duration.
- The "ask" line: draw the question scene and call F.questionBeat(T, 'q1', {{ label: 'Pause karke sochiye' }})
  during it — it draws the question card, choices, countdown and the reveal itself, in the lower half: keep the rest
  of that scene in the upper half, and keep something gently moving the whole time (camera drift, molecules bobbing,
  a glow pulsing) — the 4 s think pause must not freeze.
- The "recap" line ends on a designed hold: the key result big, with "Dextora" as a small wordmark.

STRUCTURE (repairs replace single scenes, so keep this shape exactly):
- One top-level function per narration line: function scene_<lineid>(T, F) {{ … }} — it draws everything shown
  during that line (the world, the camera for that stretch, labels). Shared pieces (the world, the cue helper,
  constants) are separate top-level functions/vars ABOVE the scenes, so a scene can be rewritten alone.
- drawFilm(T, g, F) = K.backdrop(T, …) then F.sequence(T, [ {{t0: VO.lines.<id>.start (0 for the first),
  t1: next line's start (VO.duration for the last), draw: function () {{ scene_<id>(T, F); }}, in: …}}, … ]).

RULES (checked automatically; a violation sends the file back to you):
- Pure function of T: no Math.random, Date, timers, no state kept between frames (use F.rng(seed), F.noise).
- Text (1920x1080 design units): body >= 36 px, labels >= 32, headlines >= 76; never write the narration on
  screen — show the payload (labels, numbers, formulas, a 3-6 word statement); English labels.
- Keep everything that must be read above y = 860 (the captions sit below) and away from the top-right corner.
- NEVER draw captions or subtitles of the narration: the shell overlays the Hinglish captions itself.
- Never put symbols (arrows, ✓, →) inside text: draw them with F.glyph or paths. Subscripts: draw the digit
  smaller and lower (e.g. "H" then a small "2"), or write "H2O" with a small offset 2.
- Something visibly changes every 2-4 s; the first change within 0.3 s of a scene.
- Every number, formula, ray direction, angle, label and chemical formula must be correct and match the narration.
- Define function drawFilm(T, g, F) (the shell calls Film.start({{ scenes: drawFilm }})). Use only the Film API.

=== Film API reference ===
{api}

=== A complete film by showtime (heat pump explainer, 45 s): study how it builds a world and moves the camera ===
{example}

=== THE LESSON (VO line ids, in order; times are in VO — never copy the numbers below into your code) ===
{lesson}
"""

FIX = """This showtime canvas film (scenes.js) failed automatic checks. Fix ALL problems and return the COMPLETE
corrected file (only code). Keep everything that works, the world, the camera and the cues from VO.

PROBLEMS:
{problems}

FILE:
```js
{code}
```

BRIEF (unchanged):
{brief}
"""


def _js(text: str) -> str:
    m = re.search(r"```(?:js|javascript)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip() + "\n"


def _lesson(plan: dict, timeline: dict) -> list[dict]:
    out = []
    for ln, tl in zip(plan["lines"], timeline["lines"]):
        out.append({"id": ln["id"], "seconds": round(tl["slot"]["duration"], 1), "narration": ln["narration"],
                    "on_screen": ln.get("on_screen", []), "picture": ln.get("picture", ""),
                    "words": [w["text"] for w in tl["words"]],
                    **({"question": ln["question"]} if ln.get("question") else {})})
    return out


def brief(subject: str, audience: str, plan: dict, timeline: dict) -> str:
    return AUTHOR.format(subject=subject, audience=audience, api=(st.REF / "film-api.md").read_text(),
                         example=EXAMPLE.read_text(),
                         lesson=json.dumps(_lesson(plan, timeline), indent=1, ensure_ascii=False))


def author(client, model: str, the_brief: str) -> str:
    return _js(_gen(client, model, the_brief, temperature=0.5))


FIX_SCENES = """Some scenes of this showtime canvas film failed automatic checks. Rewrite ONLY the scene functions
named below (and add any new helper you need), following every rule of the brief. Never redefine an existing
top-level function or variable — other scenes use them; a new helper gets a NEW name. Return JSON
{{"functions": {{"scene_<id>": "function scene_<id>(T, F) {{ … }}", …}}, "helpers": "<new top-level helper
functions or vars, or empty>"}}.

PROBLEMS:
{problems}

THE WHOLE FILE (for context; keep the world, cues and helpers it defines):
```js
{code}
```

BRIEF (unchanged):
{brief}
"""


def _span(code: str, name: str) -> tuple[int, int] | None:
    """Start/end of a top-level `function name(` … matching closing brace (strings and comments skipped)."""
    m = re.search(r"^function\s+" + re.escape(name) + r"\s*\(", code, re.M)
    if not m:
        return None
    i, depth, n = code.index("{", m.end()), 0, len(code)
    while i < n:
        ch = code[i]
        if ch in "'\"`":
            q, i = ch, i + 1
            while i < n and code[i] != q:
                i += 2 if code[i] == "\\" else 1
        elif code.startswith("//", i):
            i = code.find("\n", i)
            i = n if i < 0 else i
        elif code.startswith("/*", i):
            i = code.find("*/", i) + 1 or n
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return m.start(), i + 1
        i += 1
    return None


def fix(client, model: str, code: str, problems: list[str], the_brief: str) -> str:
    """Rewrite only the failing scene functions when the file has them; the whole file otherwise."""
    ids = sorted({p.split(":", 1)[0].strip() for p in problems})
    names = [f"scene_{i}" for i in ids if _span(code, f"scene_{i}")]
    whole = [p for p in problems if p.split(":", 1)[0].strip() in ("general", "page")]
    if names and not whole:
        from dextora_board.author import _json
        out = _json(client, model, FIX_SCENES.format(problems="\n".join(f"- {p}" for p in problems), code=code,
                                                     brief=the_brief), temperature=0.3)
        new = code
        for name, body in (out.get("functions") or {}).items():
            sp = _span(new, name)
            body = _js(body)
            if sp and body.startswith("function"):
                new = new[:sp[0]] + body.rstrip() + "\n" + new[sp[1]:]
        helpers = (out.get("helpers") or "").strip()
        if helpers:
            # a helper that reuses an existing top-level name would silently change every scene that calls it
            # (the last JS definition wins): keep only the genuinely new ones
            existing = set(re.findall(r"^(?:function\s+|var\s+|let\s+|const\s+)(\w+)", new, re.M))
            kept, chunk = [], []
            for line in _js(helpers).splitlines():
                m = re.match(r"(?:function\s+|var\s+|let\s+|const\s+)(\w+)", line)
                if m and chunk:
                    kept.append(chunk); chunk = []
                chunk.append(line)
            if chunk:
                kept.append(chunk)
            fresh = []
            for c in kept:
                m = re.match(r"(?:function\s+|var\s+|let\s+|const\s+)(\w+)", c[0])
                if m and m.group(1) in existing:
                    log.warning("  [film] repair tried to redefine %s — kept the original", m.group(1))
                    continue
                fresh.append("\n".join(c))
            helpers = "\n".join(fresh).strip()
        if helpers:
            first = min((sp[0] for nm in names if (sp := _span(new, nm))), default=len(new))
            new = new[:first] + _js(helpers) + "\n" + new[first:]
        if new != code:
            return new
    return _js(_gen(client, model, FIX.format(problems="\n".join(f"- {p}" for p in problems), code=code,
                                              brief=the_brief), temperature=0.3))


def write(project: Path, plan: dict, timeline: dict, code: str) -> Path:
    import shutil
    shutil.copy(KIT, project / "kit.js")
    voice_dir = project / "voice"
    if not (voice_dir / "cues.js").exists():
        st.run("voice", "cues", str(voice_dir / "timeline.json"), "-o", str(voice_dir / "cues.js"), check=True)
    (project / "scenes.js").write_text(code)
    by_id = {l["id"]: l for l in plan["lines"]}
    acts = [[round(tl["slot"]["start"], 3), (by_id[tl["id"]].get("on_screen") or [tl["id"]])[0][:40]]
            for tl in timeline["lines"]]
    (project / "index.html").write_text(PAGE.format(title=plan["title"], acts=json.dumps(acts, ensure_ascii=False)))
    q = next((ln.get("question") for ln in plan["lines"] if ln["id"] == "ask" and ln.get("question")), None)
    cfg = {"width": 1920, "height": 1080, "fps": 30, "duration": timeline["duration"], "background": "#0b1420",
           "title": plan["title"], "poster": round(min(2.0, timeline["duration"] / 4), 2), "audio": "audio/mix.json",
           "master": {"lufs": -14, "true_peak": -1}}
    if q and isinstance(q.get("choices"), list) and isinstance(q.get("answer"), int):
        cfg["questions"] = [{"id": "q1", "at": "ask", "prompt": q.get("prompt", ""), "choices": q["choices"][:4],
                             "answer": q["answer"], "reply": q.get("reply", ""), "think": 3.5}]
    (project / "showtime.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False))
    return project / "index.html"
