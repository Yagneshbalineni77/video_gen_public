"""The lesson plan: one narration line per beat, in natural Hinglish (Roman script), with what the picture does on
which spoken word. A second pass fact-checks it before anything is voiced."""
from __future__ import annotations

import json
import logging
import re

from dextora_board.author import _json

log = logging.getLogger(__name__)

HINGLISH = """LANGUAGE — natural classroom Hinglish in ROMAN script, the way a friendly Indian teacher really speaks in a
good coaching class or a popular YouTube lesson: Hindi sentence structure, with the subject's English terms kept in
English (refraction, velocity, molecule, triangle, square, formula, reaction, energy). Never bookish Hindi (no
'pratyek', 'upyog', 'avashyak', 'samikaran'), never Devanagari. The speaker is a woman: use the matching verb forms
(batati hoon, samjhati hoon, dikhati hoon). Write every number, unit, symbol and formula as SPOKEN words ("a square
plus b square equals c square", "nine point eight metre per second square", "H two O") — no digits, symbols or
maths notation in the narration."""

PLAN_PROMPT = """You are an award-winning {subject} teacher and an explainer-video director (think 3Blue1Brown pacing
for Indian students). Plan a {seconds}-second animated lesson for {audience} on: "{topic}".

The picture is precise motion graphics: {medium}. No photos, no people, no interaction. Teach through CHANGE on
screen — build, move, split, compare, transform; the animation is the argument, the viewer SEES why it is true. One
idea per line; something visibly changes every 2-5 seconds.

{language}

Lines, in this order:
- "hook": the puzzle or question that makes a student want the answer (it is answered at the end).
- 4 to 6 teaching lines, each one idea, building on the last, with one concrete worked example with real numbers.
- "ask": a short question for the viewer, ending exactly with "Video pause karke sochiye." (the video holds silent
  for four seconds after it).
- "answer": the worked answer, step by step.
- "recap": two or three takeaways, closing the hook's question.

Each line: 14-32 spoken words (5-12 seconds). About {words} words in total.
ids: lowercase ascii, 3-12 letters, NEVER a word the narration says (an id is a name, not a cue).
For each line also give:
- "on_screen": the payload shown, never the narration itself — a title of at most 4 words for the line, and the key
  labels / numbers / formulas (formulas in LaTeX, e.g. "a^2 + b^2 = c^2"); English labels.
- "picture": exactly what is drawn and how it changes, with the TRIGGER for every change written as the exact word
  from this line's narration in double quotes (e.g. when she says "square", the square grows on side a).
- "assets" (optional): real material that makes the scene richer — {{"kind": "photo", "query": "..."}} for a REAL
  photograph from public-domain archives where seeing the real thing helps (the hook, a real-world application;
  1-3 in the whole lesson, none for pure maths), {{"kind": "icon", "name": "<lucide icon name>"}} for simple
  symbols (0-6 in the lesson).
- the "ask" line also has "question" in PLAIN TEXT (no LaTeX; use Unicode like H₂O, x², →): {{"prompt": "short
  question (max 12 words)", "choices": ["..", "..", ".."],
  "answer": <index of the right choice>, "reply": "why, in at most 8 words"}} — three choices, one right, the two
  wrong ones are the classic mistakes.
Every number, formula, unit and claim must be correct for {audience}.

Return JSON: {{"title": "short English title", "lines": [{{"id": "...", "narration": "...", "on_screen": ["..."],
"picture": "...", "assets": [...]}}]}}"""

REVIEW_PROMPT = """You are the strict fact-checker and script editor of a Hinglish {subject} lesson for {audience}.
1. Check EVERY number, unit, formula, definition, date, name, article, case, place and drawing against the standard
   sources (NCERT, the Constitution, official data): fix anything wrong, uncertain or out of scope.
2. Make the Hinglish natural and spoken (rules below); no digits, symbols or notation inside "narration".
3. Every trigger word quoted in a "picture" must appear exactly in that line's narration; fix the picture or the line.
4. ids: lowercase ascii, never a word any narration says. Keep the line order hook … ask, answer, recap; "ask" ends
   with "Video pause karke sochiye." and has a "question" whose right "answer" index is correct.
{language}
Return JSON {{"plan": <the corrected plan, same shape>, "changes": ["what you fixed"]}}.

PLAN:
{plan}"""

UPSC_MEDIUM = ("an animated explainer board for exam revision: accurate maps of India (states, rivers, places, "
               "routes) and of the world (land, oceans, winds and currents, sea lanes), timelines placed by year, "
               "cause-and-effect chains, process flows and cycles, hierarchies (institutions, courts), tables, "
               "charts from real data, article and case cards")

UPSC_PLAN_PROMPT = """You are India's best UPSC Civil Services faculty and an explainer-video director. Plan a
{seconds}-second animated lesson for {audience} on: "{topic}".

The picture is precise motion graphics: {medium}. No photos, no people. Something visibly changes every 2-5 seconds.

What an aspirant needs: the exact facts examiners ask — years, names, articles, schedules, committees, cases,
places, rivers, numbers, definitions — stated precisely, plus the WHY (causes, significance, consequences) and the
links Mains answers need. Accuracy is everything: never invent a fact, a date, a name or a number; if a figure is
uncertain, leave it out. Prefer the standard sources (NCERT, Laxmikanth, Spectrum, the Constitution's text,
government data).

{language}
Keep English the terms an aspirant writes in the exam (Parliament, amendment, judicial review, basic structure,
monsoon, El Nino, repo rate, Governor-General, Doctrine of Lapse …).

Lines, in this order:
- "hook": the exam-relevant puzzle or question (a PYQ-style angle) that makes the topic matter.
- 4 to 6 teaching lines, each one idea, building on the last, each carrying concrete exam facts.
- "ask": a UPSC-style question for the viewer (a statement-based MCQ), ending exactly with "Video pause karke
  sochiye." (the video holds silent for four seconds after it).
- "answer": the answer with the reason, and the classic trap.
- "recap": two or three takeaways to remember for the exam.

Each line: 14-32 spoken words (5-12 seconds). About {words} words in total.
ids: lowercase ascii, 3-12 letters, NEVER a word the narration says (an id is a name, not a cue).
For each line also give:
- "on_screen": the payload shown, never the narration itself — a title of at most 4 words, and the key facts
  (years, names, places, articles, numbers), short; English.
- "picture": exactly what is drawn (which map and places, which timeline events, which flow steps, which card…) and
  how it changes, with the TRIGGER for every change written as the exact word from this line's narration in double
  quotes.
- the "ask" line also has "question" in PLAIN TEXT: {{"prompt": "short question (max 14 words)", "choices": ["..",
  "..", ".."], "answer": <index of the right choice>, "reply": "why, in at most 8 words", "statements": ["..", ".."]}}
  — three or four choices, one right, the wrong ones are the classic traps. For a statement-based question, give the
  statements (2-3, max 12 words each) in "statements": they are SHOWN on screen above the question.

Return JSON: {{"title": "short English title", "lines": [{{"id": "...", "narration": "...", "on_screen": ["..."],
"picture": "..."}}]}}"""

MEDIUM = {
    "maths": "Manim (the 3Blue1Brown engine): equations that morph term by term, geometry built and moved, number "
             "lines, graphs, tiles and areas",
    "physics": "an animated chalk-on-slate diagram board: SVG diagrams (rays, forces, objects moving along paths, "
               "graphs that draw themselves), formulas typeset with KaTeX, labelled steps and counters",
    "chemistry": "an animated diagram board: SVG molecules and particles (atoms as coloured circles with symbols), "
                 "reactions where atoms regroup, beakers and particle motion, formulas and equations typeset with "
                 "KaTeX, labelled steps and counters",
}


UPSC = {"history", "polity", "geography", "economy", "environment", "science_tech", "international_relations",
        "art_culture", "society", "governance", "ethics", "current_affairs", "security", "disaster_management"}
UPSC_PAPER = {"history": "GS Paper 1", "art_culture": "GS Paper 1", "society": "GS Paper 1", "geography": "GS Paper 1",
              "polity": "GS Paper 2", "governance": "GS Paper 2", "international_relations": "GS Paper 2",
              "economy": "GS Paper 3", "environment": "GS Paper 3", "science_tech": "GS Paper 3",
              "security": "GS Paper 3", "disaster_management": "GS Paper 3", "ethics": "GS Paper 4",
              "current_affairs": "GS Papers 1-3"}


def is_upsc(subject: str) -> bool:
    return subject in UPSC


def _audience(grade: int | None, subject: str = "") -> str:
    if is_upsc(subject):
        return f"UPSC Civil Services aspirants ({UPSC_PAPER.get(subject, 'General Studies')}, Prelims and Mains)"
    return f"CBSE Class {grade} students" if grade else "Indian high-school students"


def _clean(plan) -> dict:
    if isinstance(plan, list):                 # a bare list of lines, not wrapped in {"lines": …}
        plan = {"title": "", "lines": plan}
    seen = set()
    for ln in plan.get("lines", []):
        ln["id"] = re.sub(r"[^a-z]", "", str(ln.get("id", "")).lower())[:12] or f"line{len(seen) + 1}"
        while ln["id"] in seen:
            ln["id"] += "x"
        seen.add(ln["id"])
        ln["narration"] = re.sub(r"[*_#]+", "", ln.get("narration", "")).strip()
        ln["on_screen"] = [str(x) for x in ln.get("on_screen", [])][:8]
    return plan


SUB = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
SUP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")


def plain(s: str) -> str:
    """LaTeX-ish quiz text → readable Unicode (the question card is plain text): H_2O → H₂O, x^2 → x², \\to → →."""
    s = re.sub(r"\\(rightarrow|to|longrightarrow)", "→", str(s))
    s = re.sub(r"\\(times|cdot)", "×", s)
    s = s.replace("\\pi", "π").replace("\\theta", "θ").replace("\\circ", "°").replace("\\div", "÷")
    s = re.sub(r"_\{([0-9+-]+)\}|_([0-9])", lambda m: (m.group(1) or m.group(2)).translate(SUB), s)
    s = re.sub(r"\^\{([0-9+-]+)\}|\^([0-9])", lambda m: (m.group(1) or m.group(2)).translate(SUP), s)
    s = re.sub(r"\\[a-zA-Z]+|[{}$]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def roles(plan: dict) -> dict:
    """The pipeline keys on four roles — the think pause, the quiz, the sound cues — so they are assigned here by
    position and content, whatever ids the model chose: first = hook, the question line = ask, the next = answer,
    last = recap."""
    lines = plan.get("lines", [])
    if len(lines) < 4:
        return plan
    ask = next((i for i, l in enumerate(lines) if l.get("question")), None)
    if ask is None:
        ask = next((i for i, l in enumerate(lines) if "pause karke" in l.get("narration", "").lower()), len(lines) - 3)
    want = {0: "hook", ask: "ask", min(ask + 1, len(lines) - 2): "answer", len(lines) - 1: "recap"}
    taken = set(want.values())
    for i, l in enumerate(lines):
        if i in want:
            l["id"] = want[i]
        elif l["id"] in taken:
            l["id"] = l["id"] + "x"
    q = lines[ask].get("question")
    if isinstance(q, dict) and not q.get("statements") and "statement" in str(q.get("prompt", "")).lower():
        # a statement-based question must SHOW its statements: recover them from the line's on-screen list
        q["statements"] = [re.sub(r"^\s*\d+\s*[.)]\s*", "", t) for t in lines[ask].get("on_screen", [])
                           if re.match(r"^\s*\d+\s*[.)]", str(t))][:3]
    if isinstance(q, dict):
        q["statements"] = [plain(t) for t in (q.get("statements") or [])][:3]
        q["prompt"] = plain(q.get("prompt", ""))
        q["choices"] = [plain(c) for c in q.get("choices", [])]
        q["reply"] = plain(q.get("reply", ""))
        words = q["reply"].split()
        if len(words) > 9:                                   # the card shows it at the reveal: keep it one short line
            q["reply"] = " ".join(words[:9]).rstrip(",;:") + "."
    return plan


def make(client, model: str, topic: str, subject: str, grade: int | None, seconds: int = 120) -> tuple[dict, list]:
    aud = _audience(grade, subject)
    prompt = UPSC_PLAN_PROMPT if is_upsc(subject) else PLAN_PROMPT
    raw = _clean(_json(client, model, prompt.format(
        subject=subject, audience=aud, topic=topic, seconds=seconds, words=int(seconds * 2.4),
        medium=UPSC_MEDIUM if is_upsc(subject) else MEDIUM[subject], language=HINGLISH), temperature=0.6))
    r = _json(client, model, REVIEW_PROMPT.format(subject=subject, audience=aud, language=HINGLISH,
                                                  plan=json.dumps(raw, indent=1, ensure_ascii=False)), temperature=0.2)
    fixed = (r.get("plan") if isinstance(r, dict) else None) or raw
    fixed = _clean(fixed) if isinstance(fixed, list) else fixed
    if not fixed.get("lines") or {l.get("id") for l in fixed["lines"]} - {"x"} == set():
        return raw, []
    fixed = roles(_clean(fixed))
    ids = [l["id"] for l in fixed["lines"]]
    for need in ("hook", "ask", "answer", "recap"):
        if need not in ids:
            log.warning("  [plan] the reviewed plan lost line %r", need)
    return fixed, (r.get("changes", []) if isinstance(r, dict) else [])
