"""Maths lessons in Manim through showtime's st_manim kit: scenes run on our Hinglish voice's clock (self.beat /
self.at on the spoken words), equations typeset with LaTeX and morphed term by term."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from dextora_board.author import _gen
from dextora_studio import st

log = logging.getLogger(__name__)

AUTHOR = """You are a 3Blue1Brown-level Manim animator. Write scenes.py for a narrated maths lesson, using showtime's
st_manim kit (reference and a complete example below). The narration is already voiced (Hinglish); every line id
below is a beat. Return ONLY the Python file.

REQUIREMENTS
- `from st_manim import *`; scene classes derive from ShowScene (never Scene). Group the lines into 3-5 scene
  classes in narration order (one idea each); a class's FIRST statement is self.beat("<its first line id>"), and
  every line id appears in exactly one self.beat(), in order. Name the classes in CamelCase.
- Time every reveal to its spoken word with self.at("<word>") / self.fit(anim, until="<word>") using ONLY words
  from that line's cue list (exactly as listed, without punctuation; "word#2" for a second occurrence).
- Something visibly changes every 2-4 s (no still over 2.5 s mid-video); first motion within 0.5 s of a beat.
- Equations: eq(r"...") and morph(a, b), one change per step, every frame a true statement. Use LaTeX for maths.
- Place by region (place(mob, "top"|"main"|"left"|"right"|...), region(), fit_width) — the frame's short side is 8
  units; keep everything inside safe_box(); leave the bottom 15% clear (captions are burned there later), so never
  use region "bottom".
- LAYOUT (a reviewer rejected labels printed over the titles): the scene title goes in "top" and NOTHING else may
  enter the top 1.6 units. Build the figure WITH its braces and labels as one VGroup, then fit that whole group
  into region("main") shrunk by 0.4 units on every side (scale it down until its full height, labels included,
  fits under the title) — never place a figure first and add labels above it afterwards. Equations go beside the
  figure (left/right halves of "main"), not under it.
- Make it rich: a soft glow on the thing being found (glow(mob)), colour-filled areas, Indicate / Circumscribe on
  the part being talked about, smooth TransformMatchingTex for equation steps.
- On screen: titles <= 4 words, labels <= 3, callouts <= 8 English words; never the narration itself.
- Colours: bind concepts in COLORS (returned in a comment block, see below) and use T.var("<name>") / T.hue(i);
  T.emph for the single thing being found.
- The "ask" beat: show the question (and choices A/B/C) and hold it; it has ~4 s of silence for thinking — keep
  something subtly moving (a countdown ring via a ValueTracker or a slow glow). The "answer" beat works it out.
- The last beat ends on a designed hold (the result boxed or the key formula), self.mark("poster") at the hook.
- No add_sound, no randomness without a seed, no file I/O, no network.
At the very top of the file put a comment line: # COLORS: {{"a": "hue1", "b": "hue2", "c": "emph"}} (concept → colour
token: hue1..hue6, emph, muted).

=== showtime Manim guide ===
{guide}

=== Complete example (another topic) ===
{example}

=== Patterns ===
{patterns}

=== THE LESSON (beats in order; cue words = the exact spoken words you may cue on) ===
{lesson}
"""

FIX = """This st_manim scenes.py failed automatic checks. Fix ALL problems and return the COMPLETE corrected file
(only code). Keep every beat, the narration order and everything that works.

PROBLEMS:
{problems}

FILE:
```python
{code}
```

BRIEF (unchanged):
{brief}
"""


def _py(text: str) -> str:
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip() + "\n"


def _lesson(plan: dict, timeline: dict) -> list[dict]:
    out = []
    for ln, tl in zip(plan["lines"], timeline["lines"]):
        words = [re.sub(r"[^\w']", "", w["text"]) for w in tl["words"]]
        out.append({"id": ln["id"], "seconds": tl["slot"]["duration"], "narration": ln["narration"],
                    "on_screen": ln.get("on_screen", []), "picture": ln.get("picture", ""),
                    "cue_words": [w for w in words if w],
                    **({"question": ln["question"]} if ln.get("question") else {})})
    return out


def brief(plan: dict, timeline: dict) -> str:
    ex = st.SKILL / "templates" / "manim"
    guide = st.ref("manim.md", "## 3. The project", "## 13. Setup")
    patterns = "\n\n".join(f"# --- {p.name}\n{p.read_text()}" for p in sorted((ex / "patterns").glob("*.py"))
                           if p.name in ("equation.py", "refine.py", "graph.py"))
    return AUTHOR.format(guide=guide, example=(ex / "example" / "scenes.py").read_text(), patterns=patterns,
                         lesson=json.dumps(_lesson(plan, timeline), indent=1, ensure_ascii=False))


def author(client, model: str, plan: dict, timeline: dict) -> str:
    return _py(_gen(client, model, brief(plan, timeline), temperature=0.4))


def fix(client, model: str, code: str, problems: list[str], the_brief: str) -> str:
    return _py(_gen(client, model, FIX.format(problems="\n".join(f"- {p}" for p in problems), code=code,
                                              brief=the_brief), temperature=0.3))


def write(project: Path, plan: dict, code: str) -> None:
    (project / "scenes.py").write_text(code)
    classes = re.findall(r"^class (\w+)\((?:Show\w*Scene)\)", code, re.M)
    colors = {}
    m = re.search(r"#\s*COLORS:\s*(\{.*\})", code)
    if m:
        try:
            colors = json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    (project / "manim.json").write_text(json.dumps({
        "title": plan["title"], "file": "scenes.py", "scenes": classes, "aspect": "16:9", "fps": 30,
        "voice": "voice/timeline.json", "narration": "narration.md", "mix": "audio/mix.json", "colors": colors},
        indent=1, ensure_ascii=False))
