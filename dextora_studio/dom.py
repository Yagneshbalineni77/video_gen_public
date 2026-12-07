"""Physics and chemistry lessons as showtime HTML pages (the Stage API): our shell (Dextora Night look, safe regions,
word-timed reveal classes, KaTeX, karaoke captions, moving gradient and grain), with each scene's content written by
Gemini against showtime's real component reference. Scene times come from the voice, never from the model."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from dextora_board.author import _json
from dextora_studio import st

log = logging.getLogger(__name__)

TRANSITIONS = {"crossfade", "dip", "blur-dissolve", "push", "slide", "zoom-through", "iris", "wipe", "stagger",
               "match", "domain-warp", "light-leak", "morph-warp", "sdf-iris", "ripple"}

SHELL_CSS = """
/* FreeSans (GPL + font exception) draws what the body fonts lack: sub/superscript digits, arrows, math, Greek */
@font-face { font-family: 'Dextora Sym'; src: url(fonts/sym.ttf) format('truetype');
             unicode-range: U+2070-209F, U+2190-21FF, U+2200-22FF, U+0370-03FF, U+00B0, U+00B1, U+00B7, U+00D7, U+00F7; }
:root {
  --bg: #0e1620; --surface: #16222f; --surface-2: #1d2c3b; --ink: #f2efe8; --muted: #aab6c2;
  --accent: #ffb547; --accent-2: #4fd1c5; --accent-3: #ff7a8a; --accent-4: #8fb4ff; --accent-ink: #0e1620;
  --font-display: 'Bricolage Grotesque Variable', 'Dextora Sym', 'Inter Variable', sans-serif;
  --font-body: 'Inter Variable', 'Dextora Sym', sans-serif;
  --cap-accent: #ffb547; --cap-font: 'Inter Variable', 'Dextora Sym', sans-serif; --cap-weight: 700;
}
body { background: var(--bg); color: var(--ink); font-family: var(--font-body); }
.scene { position: absolute; inset: 0; padding: 0; container-type: size; overflow: hidden; }
.d-bg { position: absolute; inset: 0; opacity: .55; }
/* regions — everything stays above the caption band (y > 82%) and clear of the brand mark (top right) */
.d-head { position: absolute; left: 6.5cqw; top: 7cqh; right: 22cqw; }   /* margins survive the 6% hold drift */
.d-kicker { font: 600 2.7cqh/1 var(--font-body); letter-spacing: .14em; text-transform: uppercase; color: var(--accent-2); }
.d-h { font: 700 5.4cqh/1.08 var(--font-display); margin: 1.2cqh 0 0; color: var(--ink); }
.d-fig { position: absolute; left: 6cqw; top: 19cqh; width: 52cqw; height: 61cqh; }
.d-side { position: absolute; left: 61cqw; top: 19cqh; width: 33cqw; height: 61cqh; display: flex;
          flex-direction: column; justify-content: center; gap: 2.4cqh; }
.d-full { position: absolute; left: 6.5cqw; top: 19cqh; width: 87cqw; height: 61cqh; }
.d-center { position: absolute; left: 8cqw; right: 8cqw; top: 19cqh; height: 61cqh; display: grid;
            place-items: center; text-align: center; }
.d-svg { width: 100%; height: 100%; overflow: visible; }
.d-step { font: 500 3.4cqh/1.3 var(--font-body); color: var(--ink); }
.d-step .tex { font-size: 1.25em; }
.d-big { font: 700 7.5cqh/1.05 var(--font-display); color: var(--ink); }
.d-note { font: 500 2.7cqh/1.35 var(--font-body); color: var(--muted); }
.d-chip { display: inline-block; padding: .5cqh 1.6cqh; border-radius: 99px; background: var(--surface-2);
          font: 600 2.6cqh/1.3 var(--font-body); color: var(--ink); }
.d-card { background: var(--surface); border: 1px solid rgba(255,255,255,.08); border-radius: 2cqh; padding: 2.4cqh 3cqh; }
.d-photo { position: absolute; border-radius: 2cqh; overflow: hidden; box-shadow: 0 2cqh 6cqh rgba(0,0,0,.45); }
.d-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
.d-icon { width: 7cqh; height: 7cqh; }
.acc { color: var(--accent); } .acc2 { color: var(--accent-2); } .acc3 { color: var(--accent-3); } .acc4 { color: var(--accent-4); }
/* SVG text inside a figure (viewBox units: the figures use viewBox="0 0 1000 700") */
.d-svg text { font-family: var(--font-body); font-weight: 600; fill: var(--ink); }
.d-svg text.on { fill: var(--bg); }   /* a label ON a filled light shape (an atom, a box): dark ink */
.d-cam { position: absolute; inset: 0; }
.t-lbl { font-size: 34px; } .t-sm { font-size: 28px; fill: var(--muted); } .t-big { font-size: 46px; }
/* reveals — every one takes --at: seconds from its scene's start (use the word cue times) */
.rv   { animation: d-rv .6s cubic-bezier(.2,.8,.2,1) var(--at, 0s) both; }
.pop  { animation: d-pop .55s cubic-bezier(.3,1.5,.5,1) var(--at, 0s) both; transform-box: fill-box; transform-origin: center; }
.grow { animation: d-grow .8s cubic-bezier(.2,.8,.2,1) var(--at, 0s) both; transform-box: fill-box; transform-origin: var(--o, center); }
.draw { stroke-dasharray: 1; stroke-dashoffset: 1; animation: d-draw var(--dur, 1.2s) cubic-bezier(.45,0,.2,1) var(--at, 0s) forwards; }
.fade { animation: d-fade .5s ease var(--at, 0s) both; }
.out  { animation: d-out .45s ease var(--out, 99s) forwards; }
.hl   { animation: d-hl 1.1s ease var(--at, 0s) both; transform-box: fill-box; transform-origin: center; }
.mv   { animation: d-mv var(--dur, 1.4s) cubic-bezier(.45,0,.2,1) var(--at, 0s) both; }
@keyframes d-rv { from { opacity: 0; transform: translateY(2.4cqh); } }
@keyframes d-pop { from { opacity: 0; transform: scale(.4); } }
@keyframes d-grow { from { opacity: .2; transform: scale(0); } }
@keyframes d-draw { to { stroke-dashoffset: 0; } }
@keyframes d-fade { from { opacity: 0; } }
@keyframes d-out { to { opacity: .12; } }
@keyframes d-hl { 0% { filter: none; } 35% { filter: drop-shadow(0 0 14px var(--accent)) brightness(1.35); } 100% { filter: drop-shadow(0 0 6px var(--accent)); } }
@keyframes d-mv { from { transform: translate(var(--fx, 0), var(--fy, 0)); } to { transform: translate(var(--tx, 0), var(--ty, 0)); } }
.d-brand { position: absolute; right: 5.4cqw; top: 5.6cqh; font: 700 2.3cqh/1 var(--font-display); color: rgba(242,239,232,.6); letter-spacing: .02em; }
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<script src="/_st/stage.js"></script>
<link rel="stylesheet" href="/_st/themes/bold.css">
<link rel="stylesheet" href="/_lib/@fontsource-variable/inter/index.css">
<link rel="stylesheet" href="/_lib/@fontsource-variable/bricolage-grotesque/index.css">
<link rel="stylesheet" href="/_lib/katex/dist/katex.min.css">
<script src="/_lib/katex/dist/katex.min.js"></script>
<script type="module" src="/_st/components/index.js"></script>
<style>{shell}</style>
<style>{css}</style>
</head><body>
<div class="d-bg" data-st="mesh-gradient" data-start="0"></div>
{scenes}
<div data-st="caption-karaoke" data-src="voice/vo.words.json" data-style="clean-pop" data-skip-lines="ask"{emph}></div>
<div data-st="grain" data-start="0" data-opacity="0.05"></div>
<div class="d-brand" data-start="0">Dextora</div>
<script>document.querySelectorAll('.tex').forEach(e => katex.render(e.textContent, e, {{throwOnError: false, displayMode: false}}));</script>
</body></html>
"""

AUTHOR = """You are a senior motion designer making a premium animated {subject} lesson (3Blue1Brown / Kurzgesagt
quality) as a showtime HTML page. The narration is already voiced in Hinglish; you design what the viewer SEES.

WHAT YOU WRITE: the inner HTML of every scene (the <section> wrappers, their times, captions, background, grain
and brand mark are added for you) plus one CSS block. Return JSON:
{{"css": "<extra CSS, every selector prefixed by a scene id, e.g. #hook .ray {{…}}>",
  "scenes": {{"<line id>": {{"html": "<inner HTML>", "transition": "<transition name>"}}, …}},
  "emphasis": ["3-5 key words of the narration to colour in the captions"]}}

THE SHELL GIVES YOU (use these classes; see the CSS below):
- Regions: .d-head (.d-kicker + .d-h title, top left) · .d-fig (left 54% figure box) + .d-side (right column) ·
  .d-full · .d-center. Never put anything in the bottom 18% (captions) or the top-right corner (brand).
- Figures: <svg class="d-svg" viewBox="0 0 1000 700"> inside .d-fig (or viewBox="0 0 1600 700" inside .d-full).
  Draw real diagrams: rays with arrowheads (<marker>), objects, axes, graphs, particles, atoms (coloured circles
  with element symbols), beakers, force arrows, labelled angles. SVG text: class t-lbl / t-sm / t-big.
- Formulas: <span class="tex">LaTeX</span> (KaTeX) — e.g. <span class="tex">v = \\frac{{d}}{{t}}</span>.
- Text: .d-step (one line of working), .d-big (a key statement), .d-note, .d-chip, .d-card, colour spans .acc
  (amber, the thing being found / highlighted) .acc2 (teal) .acc3 (pink) .acc4 (blue).
- Reveals (CSS, frame-exact): add a class and style="--at: 2.35s" = seconds from THIS scene's start:
  .rv (rise in) .pop (spring in) .grow (scale from 0; --o: origin) .fade .draw (SVG stroke draws on; needs
  pathLength="1" on the path/line; --dur) .hl (glow highlight) .mv (move from --fx,--fy to --tx,--ty; --dur)
  .out (dims away at --out). Time EVERY reveal to the cue word it belongs to (cue times below).
- Assets listed per scene (real photos, icons): use them — <div class="d-photo" style="left:…;top:…;width:…;height:…">
  <img src="PATH"></div> for a photo (wrap it in a ken-burns component for slow motion), <img class="d-icon"
  src="PATH"> for an icon.
- showtime components (reference below): kinetic-type for the hook title, count-up for numbers that matter,
  camera (data-drift="hold" on a scene's main wrapper keeps long holds alive; a 5-6% push onto the result),
  ken-burns on photos, steps for a roadmap, question-beat in the "ask" scene (use exactly:
  <div data-st="question-beat" data-id="q1" data-label="Pause karke sochiye"></div> — it draws the question, the
  choices, the countdown and the answer itself in the lower half; do NOT write the question or choices again, keep
  the rest of that scene in the top half: a small figure or the kicker/title), end-card in the recap
  (data-text="Dextora", data-tagline="<the lesson's one-line takeaway>").

RULES (checked automatically; a violation sends the scene back to you):
- Something visibly changes every 2-4 s; the first change of a scene within 0.6 s of its start.
- Never write the narration on screen; show the payload (labels, numbers, formulas, a 3-6 word statement).
- Text sizes: never smaller than the classes give; at most ~5 short text lines on screen at once; no overlaps, no
  text crossing lines; everything inside its region; nothing in the caption band.
- Every number, formula, label, direction and angle must be physically/chemically correct and match the narration.
- Chemical formulas and equations: KaTeX (<span class="tex">2H_2 + O_2 \\rightarrow 2H_2O</span>) or <sub>/<sup>
  markup in text (H<sub>2</sub>O); in SVG use <tspan baseline-shift="sub" font-size="70%">2</tspan>.
- A label ON a filled light shape (an atom circle, a coloured box) gets class "on" (dark ink) — contrast >= 4.5:1.
- Each scene already sits inside a slowly drifting camera; still keep a new beat every 2-4 s.
- Same colour = same meaning across the whole lesson. Dark background: use the accent colours on it.
- Deterministic: no <script>, no JS, no CSS transitions, no infinite animations, no external URLs, no emoji text.
- Transitions (incoming scene): calm and premium — blur-dissolve (default), crossfade, dip (chapter change),
  light-leak (onto a photo), domain-warp (one signature moment), push/stagger (a sequence). The first scene: none.

=== SHELL CSS ===
{shell}

=== showtime Stage API (essentials) ===
{stage}

=== showtime components (reference) ===
{components}

=== THE LESSON (scene lengths are fixed by the voice; cue = word: seconds from the scene start) ===
{lesson}
"""

FIX = """Some scenes of this showtime lesson page failed automatic checks. Rewrite ONLY the listed scenes (keep
everything that is not mentioned), following every rule of the original brief. Return JSON
{{"css": "<the full CSS block, updated>", "scenes": {{"<id>": {{"html": "...", "transition": "..."}}}}}} with only the
rewritten scenes.

PROBLEMS:
{problems}

CURRENT CSS:
{css}

CURRENT SCENES:
{scenes}

BRIEF (unchanged):
{brief}
"""


def _lesson(plan: dict, timeline: dict, assets: dict) -> list[dict]:
    out = []
    for ln, tl in zip(plan["lines"], timeline["lines"]):
        s0 = tl["slot"]["start"]
        out.append({"id": ln["id"], "scene_seconds": round(tl["slot"]["duration"], 2),
                    "narration": ln["narration"], "on_screen": ln.get("on_screen", []), "picture": ln.get("picture", ""),
                    "cues": [f"{w['text']}: {w['start'] - s0:.2f}" for w in tl["words"]],
                    "assets": [{"path": a["path"], "what": a["desc"]} for a in assets.get(ln["id"], [])],
                    **({"question": ln["question"]} if ln.get("question") else {})})
    return out


def brief(subject: str, plan: dict, timeline: dict, assets: dict) -> str:
    stage = st.ref("stage-api.md", "## Essentials", "<!-- section lines")
    comps = (st.ref("components.md", "## 2. Text", "### typewriter")
             + st.ref("components.md", "### count-up", "## 4. Data")
             + st.ref("components.md", "## 6. Camera", "## 7. Looks"))
    return AUTHOR.format(subject=subject, shell=SHELL_CSS, stage=stage, components=comps,
                         lesson=json.dumps(_lesson(plan, timeline, assets), indent=1, ensure_ascii=False))


def author(client, model: str, subject: str, plan: dict, timeline: dict, assets: dict) -> dict:
    return _json(client, model, brief(subject, plan, timeline, assets), temperature=0.5)


def fix(client, model: str, page: dict, problems: dict[str, list[str]], the_brief: str) -> dict:
    bad = {k: v for k, v in page["scenes"].items() if k in problems}
    if any(k not in page["scenes"] for k in problems):          # a page-level problem: show every scene
        bad = dict(page["scenes"])
    out = _json(client, model, FIX.format(
        problems="\n".join(f"- {k}: {p}" for k, ps in problems.items() for p in ps), css=page.get("css", ""),
        scenes=json.dumps(bad, indent=1, ensure_ascii=False), brief=the_brief), temperature=0.4)
    new = {**page, "scenes": {**page["scenes"], **(out.get("scenes") or {})}}
    if out.get("css"):
        new["css"] = out["css"]
    return new


def write(project: Path, plan: dict, timeline: dict, page: dict) -> Path:
    """Assemble index.html + showtime.json from the authored page; times come from the voice timeline."""
    secs = []
    for i, tl in enumerate(timeline["lines"]):
        sc = page["scenes"].get(tl["id"], {})
        html = sc.get("html", "") if isinstance(sc, dict) else str(sc)
        html = re.sub(r"<script\b.*?</script>", "", html, flags=re.S | re.I)          # no page scripts, ever
        tr = (sc.get("transition") if isinstance(sc, dict) else "") or "blur-dissolve"
        tr = tr.split()[0] if tr.split() and tr.split()[0] in TRANSITIONS else "blur-dissolve"
        attr = "" if i == 0 else f' data-transition="{tr}"'
        # the drift camera keeps holds alive, but it would also zoom components that place themselves against the
        # frame (the quiz card and its countdown, the end card) off the edge
        if not any(k in html for k in ('data-st="camera"', 'data-st="question-beat"', 'data-st="end-card"')):
            html = f'<div class="d-cam" data-st="camera" data-drift="hold">\n{html}\n</div>'
        secs.append(f'<section class="scene" id="{tl["id"]}" data-start="{tl["slot"]["start"]:.4f}" '
                    f'data-dur="{tl["slot"]["duration"]:.4f}"{attr}>\n{html}\n</section>')
    emph = ",".join(w for w in (page.get("emphasis") or [])[:5] if isinstance(w, str))
    css = re.sub(r"</?style[^>]*>", "", page.get("css", ""))
    fonts = project / "fonts"
    fonts.mkdir(exist_ok=True)
    if not (fonts / "sym.ttf").exists():
        import shutil
        for cand in (Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
                     Path(__file__).resolve().parent.parent / "dextora_board" / "engine" / "fonts" / "STIXTwoText.ttf"):
            if cand.exists():
                shutil.copy(cand, fonts / "sym.ttf")
                break
    (project / "index.html").write_text(PAGE.format(title=plan["title"], shell=SHELL_CSS, css=css,
                                                    scenes="\n".join(secs),
                                                    emph=f' data-emphasis="{emph}"' if emph else ""))
    q = next((ln.get("question") for ln in plan["lines"] if ln["id"] == "ask" and ln.get("question")), None)
    cfg = {"width": 1920, "height": 1080, "fps": 30, "duration": timeline["duration"], "background": "#0e1620",
           "title": plan["title"], "poster": round(min(2.0, timeline["duration"] / 4), 2), "audio": "audio/mix.json",
           "master": {"lufs": -14, "true_peak": -1}}
    if q and isinstance(q.get("choices"), list) and isinstance(q.get("answer"), int):
        cfg["questions"] = [{"id": "q1", "at": "ask", "prompt": q.get("prompt", ""), "choices": q["choices"][:4],
                             "answer": q["answer"], "reply": q.get("reply", ""), "think": 3.5}]
    (project / "showtime.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False))
    return project / "index.html"
