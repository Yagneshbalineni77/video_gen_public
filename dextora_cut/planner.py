"""Beat planner — one Gemini call decides, for every sentence, its role, the presenter state and what
fills the screen. Output is cached as beats.json next to the render so a re-render never re-plans."""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

ROLES = ["hook", "explain", "show", "number", "rule", "contrast", "example", "recap", "outro"]
PRESENTER = ["full", "card", "circle", "off"]
INFO = ["footage", "diagram", "formula", "number", "checklist", "keyword", "none"]

PROMPT = """You are the editor of a short vertical (9:16) lesson video for Indian school students (CBSE).
A teacher presenter speaks every line. For EACH beat below, decide how the screen looks while it is spoken.

Presenter states:
- full   : the teacher fills the screen, talking to the student. For hooks, rules, conclusions, recaps, warnings.
- card   : split screen — the visual on top, the teacher in a card below. For explaining while showing.
- circle : the visual fills the screen, the teacher in a small corner circle. For detailed visuals.
- off    : the visual alone. For pure demonstration or a dense diagram the student must study.
Principle: talking TO the student → show the teacher; SHOWING the student something → the visual leads.

Info layer (what the visual is):
- footage   : the beat's real-world shot (use when visual_kind is phenomenon / apparatus / hook footage)
- diagram   : the beat's diagram (use when visual_kind is diagram / graph)
- formula   : a big formula card (the beat states an equation)
- number    : a big number card (the beat gives one key value)
- checklist : 2-4 short items revealed one by one (lists, conditions, recap)
- keyword   : one or two big words (a punchy idea with no visual)
- none      : only with presenter "full"

Rules:
- Open with a hook. The first beat is "card" with its footage — the striking shot stops the scroll.
- Close with the teacher in "full" for the last beat.
- Somewhere in the middle, give one warning, exam tip or rule to the teacher in "full" — the student needs to
  see the teacher talk to them, not only about pictures.
- Never use "off" or "circle" for more than 2 beats in a row; the teacher must stay present.
- Do NOT use "full" for two beats in a row unless the second is a short punchline.
- A beat whose visual_kind is diagram or graph must use info "diagram" with presenter "off" or "circle"
  (diagrams need the space).
- Footage beats look best as "card" or "off".
- headline: at most 5 words, the beat's idea, sentence case, no full stop. Empty for "full" beats unless
  it is a rule or recap.
- keywords: 1-2 words copied EXACTLY from the narration that carry the meaning; they get highlighted.
- formula: plain Unicode (n = 1 / sin c, i > c), only for info "formula", otherwise "".
- number: e.g. "48.8°" with number_label "critical angle of water", only for info "number".
- items: 2-4 items of at most 4 words each, only for info "checklist".

BEATS:
{beats}
"""

SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "beat": {"type": "integer"},
            "role": {"type": "string", "enum": ROLES},
            "presenter": {"type": "string", "enum": PRESENTER},
            "info": {"type": "string", "enum": INFO},
            "headline": {"type": "string"},
            "keywords": {"type": "array", "items": {"type": "string"}},
            "formula": {"type": "string"},
            "number": {"type": "string"},
            "number_label": {"type": "string"},
            "items": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["beat", "role", "presenter", "info", "headline", "keywords"],
    },
}


def plan(scenes: list[dict], dest: Path, client, model: str) -> list[dict]:
    """scenes: [{beat, narration, visual_kind, concept, overlay}] → beats (cached at dest)."""
    if dest.exists():
        return json.loads(dest.read_text())
    from google.genai import types
    lines = "\n".join(
        f"{s['beat']}. [{s.get('visual_kind') or '-'}] \"{s['narration']}\"  (concept: {s.get('concept', '')}"
        f"{'; formula on screen: ' + s['overlay'] if s.get('overlay') else ''})" for s in scenes)
    resp = client.models.generate_content(
        model=model, contents=PROMPT.format(beats=lines),
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=SCHEMA,
                                           temperature=0.3))
    beats = {b["beat"]: b for b in json.loads(resp.text)}
    out = []
    for s in scenes:
        b = beats.get(s["beat"]) or {"role": "explain", "presenter": "card", "info": "footage",
                                     "headline": "", "keywords": []}
        b["beat"] = s["beat"]
        b["keywords"] = [k for k in b.get("keywords", []) if k.lower() in s["narration"].lower()][:2]
        out.append(b)
    _enforce(out, scenes)
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    return out


def _enforce(beats: list[dict], scenes: list[dict]) -> None:
    """The rules the model is told, applied for certain — a plan that breaks them still renders well."""
    for b, s in zip(beats, scenes):
        if s.get("visual_kind") in ("diagram", "graph"):
            b["info"] = "diagram"
            # a 16:9 diagram in a 9:16 frame is width-limited: sending the teacher away only adds empty space
            b["presenter"] = "circle"
        if b["info"] == "none" and b["presenter"] != "full":
            b["info"] = "keyword" if b.get("keywords") else "footage"
    if beats:
        # a hook with real footage shows it: the striking shot is what stops the scroll
        if beats[0]["presenter"] == "off" or (beats[0]["presenter"] == "full"
                                              and scenes[0].get("visual_kind") not in ("diagram", "graph")):
            beats[0]["presenter"], beats[0]["info"] = "card", "footage"
        beats[-1]["presenter"] = "full"
    run = 0
    for b in beats:                                    # the teacher never vanishes for more than 2 beats
        run = run + 1 if b["presenter"] in ("off",) else 0
        if run > 2:
            b["presenter"], run = "circle", 0
