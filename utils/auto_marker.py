"""
Auto-marker enrichment — makes EVERY incoming script use the SOTA truth engines
automatically, with no manual markers from the portal team.

Given a script's scenes, one Gemini pass decides, per scene, whether it depicts an EXACT
object that should be rendered deterministically (a molecule, reaction, the periodic table,
a graph, a circuit, a free-body diagram, a right triangle) and, if so, emits the precise
marker. The marker is injected into the scene's image_prompt; Phase 3's truth-marker path
then renders it exactly (never hallucinated) and holds it rock-steady.

Cinematic / conceptual / emotional beats get NO marker → they stay full Veo motion.

Safe by design: any failure (or an unparseable marker) falls straight back to the normal
pipeline. Toggle with AUTO_TRUTH_MARKERS (default on).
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


_SYSTEM = """You add "truth markers" to an educational video script. A truth marker renders
an EXACT, computer-generated visual (never AI-hallucinated) for a scene. Add a marker ONLY to a
scene that clearly shows one of these EXACT objects; otherwise return null (the scene stays a
cinematic Veo shot).

MARKERS (use REAL, ACCURATE values):
- {{ptable}}  or  {{ptable: <hl>}}    periodic table. <hl> = an element (Na), a group ("group 1"),
    a period ("period 3"), or a category ("noble gases","halogens","alkali","lanthanide").
- {{mol: <name-or-SMILES> :: <Label> | ...}}   molecule structure(s). Use a common name
    (benzene, glucose, ethanol, methane, NaOH) or a valid SMILES (CCO). Up to 4, "|"-separated.
- {{rxn: A + B >> C + D}}              a balanced-ish reaction. Names or SMILES (HCl, NaOH, CH4, O2, glucose).
- {{mol3d: <name>}}                    a rotating 3D molecule (use for "3D shape / geometry of a molecule").
- {{graph: <sympy-expr> ; x=min..max ; title=...}}   an exact function graph that ANIMATES (draws on).
    expr is python/sympy (x**2, sin(x), 0.5*x, 1/x). Use for plots, curves, "straight line",
    proportionality, trends, derivatives.
- {{projectile: v=<m/s> angle=<deg>}}   an animated projectile following its real parabolic path.
    Use for projectile motion / "throw a ball" / trajectory scenes.
- {{wave}}   an animated travelling wave. Use for waves / oscillation / SHM scenes.
- {{fbd: label@angle@mag ; ...}}       physics free-body diagram. angle 0=right,90=up,180=left,270=down; mag 0-1.
- {{geo: a=<n> ; b=<n> ; squares}}     a right triangle (Pythagoras). Add "squares" to show area squares.
- {{circuit: series_rc | voltage_divider | rl}}   a circuit schematic.
Add "; whiteboard" to a graph/fbd/geo/circuit marker for a hand-drawn look.

RULES:
- ‼ DOMAIN GATE: these markers are ONLY for genuine Physics / Chemistry / Maths / Biology content.
  If the video is about ethics, philosophy, history, civics/polity, economics, geography, literature,
  a story, current affairs, UPSC GS/Ethics, general knowledge or any non-science topic, return null
  for EVERY scene — a molecule or graph on an ethics/history scene is a severe error.
- Prefer null. Only mark a scene that is clearly ABOUT that exact science object.
- Use CORRECT chemistry/maths. If you are not sure of the exact structure/formula/function, return null.
- Never mark hooks, analogies, real-world stories, or emotional beats.
- At most ONE marker per scene.

Return ONLY JSON: {"markers":[{"scene_id":<int>,"marker":"{{...}}" or null}, ...]} for every scene id given."""


def _extract_json(txt: str) -> dict:
    try:
        return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}", txt or "", re.S)
        return json.loads(m.group(0)) if m else {}


def enrich(scenes, subject: str = "") -> int:
    """Inject truth markers into scene.image_prompt where an exact visual is warranted.
    Mutates `scenes` in place. Returns the number of markers injected."""
    if not getattr(settings, "AUTO_TRUTH_MARKERS", True) or not scenes:
        return 0
    # Humanities video → never inject a science marker. The _SYSTEM prompt's DOMAIN GATE rule asks
    # the model for this, but asking is not enforcing: this check is what actually guarantees it.
    if not settings.allows_truth_markers(settings.VISUAL_STYLE, subject=settings.VIDEO_SUBJECT):
        log.info("[auto-marker] non-STEM style '%s' — skipped (no science markers)", settings.VISUAL_STYLE)
        return 0
    try:
        from utils import truth_render as TR
    except Exception:
        return 0
    # already-marked scenes are left alone
    lines = []
    for s in scenes:
        if TR.has_marker(getattr(s, "image_prompt", "") or "") or TR.has_marker(getattr(s, "video_prompt", "") or ""):
            continue
        narr = (getattr(s, "narration", "") or "").strip()
        vis = (getattr(s, "image_prompt", "") or getattr(s, "video_prompt", "") or "").strip()
        lines.append(f'{s.scene_id} : {narr} | {vis[:160]}')
    if not lines:
        return 0
    prompt = f"{_SYSTEM}\n\nSUBJECT: {subject or 'general'}\nSCENES:\n" + "\n".join(lines)
    try:
        from google.genai import types
        resp = _client().models.generate_content(
            model=settings.GEMINI_SCRIPT_MODEL, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"))
        data = _extract_json(resp.text or "")
    except Exception as exc:
        log.warning("[auto-marker] enrichment skipped (%s)", exc)
        return 0

    by_id = {s.scene_id: s for s in scenes}
    n = 0
    for item in (data.get("markers") or []):
        try:
            sid = int(item.get("scene_id"))
            marker = (item.get("marker") or "").strip()
        except Exception:
            continue
        if not marker or marker.lower() == "null" or sid not in by_id:
            continue
        if not TR.has_marker(marker):        # only accept a well-formed marker
            continue
        s = by_id[sid]
        # prepend so Phase 3 detects it; the original description is harmless (ignored for
        # deterministic scenes, and stripped before any model sees it).
        s.image_prompt = f"{marker} {getattr(s, 'image_prompt', '') or ''}".strip()
        n += 1
        log.info("  [auto-marker] scene %d ← %s", sid, marker[:60])
    if n:
        log.info("  [auto-marker] injected %d truth marker(s) automatically", n)
    return n
