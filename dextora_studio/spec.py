"""Lessons as DATA on the canvas film engine: Gemini writes a lesson spec (one scene per narration line, each a
recipe from kit/recipes.js with its words, numbers and cue words); the spec is validated here (unknown recipes,
molecules, cue words that are not spoken, missing numbers) before anything renders; repairs edit one scene's spec
while LOOKING at that scene's frames. Layout, camera and the science itself are computed by the recipes."""
from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path

from dextora_board.author import _json
from dextora_studio import st

log = logging.getLogger(__name__)
KIT = Path(__file__).resolve().parent / "kit"
MOLECULES = {"H2", "O2", "N2", "Cl2", "H2O", "CO2", "CH4", "NH3", "HCl", "NaCl", "O", "H", "C"}
VISUALS = {"pencil", "refraction", "molecules", "balance", "formula", "beaker"}
UPSC_RECIPES = {"india_map", "world_map", "timeline", "flow", "cause_effect", "cycle", "hierarchy", "table", "chart",
                "article_card", "case_card"}
GENERIC_RECIPES = {"hook", "statement", "compare", "steps", "quiz", "summary"}


def _geo() -> dict:
    """The gazetteer and map index the canvas uses (kit/geo.js), read once."""
    global _GEO
    try:
        return _GEO
    except NameError:
        txt = (KIT / "geo.js").read_text()
        _GEO = json.loads(txt[txt.index("window.GEO = ") + 13: txt.rindex(";")])
        return _GEO


def _k(n) -> str:
    return re.sub(r"[^a-z]", "", str(n or "").lower().replace("&", "and"))


def _resolve_place(n) -> bool:
    if isinstance(n, list) and len(n) == 2 and all(isinstance(v, (int, float)) for v in n):
        return True
    g, k = _geo(), _k(n)
    pools = [g["places"], g["features"], g["worldPlaces"]]
    if any(k in {_k(x) for x in pool} for pool in pools):
        return True
    return k in {_k(a) for a in g["aliases"]}


def _resolve_state(n) -> bool:
    k = _k(n)
    alias = {"orissa": "odisha", "uttaranchal": "uttarakhand", "pondicherry": "puducherry", "jk": "jammuandkashmir",
             "andamanandnicobarislands": "andamanandnicobar", "nctofdelhi": "delhi"}
    names = {_k(x) for x in _geo()["states"]}
    return k in names or alias.get(k) in names


def _resolve_river(n) -> bool:
    k = _k(n)
    return k in {_k(x) for x in _geo()["rivers"]} or k in ("ganges", "cauvery")


def _year(y):
    m = re.search(r"(\d{3,4})", str(y))
    if not m:
        return None
    v = int(m.group(1))
    return -v if re.search(r"BC", str(y), re.I) else v


def catalog_for(subject: str) -> str:
    from dextora_studio.plan import is_upsc
    if not is_upsc(subject):
        return CATALOG
    g = _geo()
    out = UPSC_CATALOG          # the recipe signatures hold literal braces: fill the five lists by plain replace
    for k, v in (("{india_places}", sorted(g["places"]) + sorted(g["aliases"])), ("{features}", sorted(g["features"])),
                 ("{states}", sorted(g["states"])), ("{rivers}", sorted(g["rivers"])),
                 ("{world_places}", sorted(g["worldPlaces"]))):
        out = out.replace(k, ", ".join(v))
    return out

CATALOG = """RECIPES (pick one per scene; every scene also has "kicker" (1-3 words) and "title" (max 6 words), English):
Cues: any "...At"/"at" field is a cue — a word spoken in THAT scene's line (exactly as in its word list, "word#2" for
its 2nd occurrence), or seconds from the scene start (e.g. 1.5), or a fraction "40%". Things appear on their cue.
Formulas use plain notation: x^2, a^2 + 2ab + b^2, H2O (digits after letters become subscripts), 2H2 + O2 -> 2H2O.

GENERIC
- hook      {question, at, sub?, subAt?, visual?}           the opening puzzle: big question left, visual right
- statement {text, at, sub?, subAt?, visual?}              one key idea, big
- compare   {left: {label, value, note?, at}, right: {...}, verdict?, verdictAt?}   two boxes side by side
- steps     {lines: [{text, at}], visual?, highlightLast?}  worked example, one line per cue (last one highlighted)
- quiz      {visual?}                                       THE "ask" SCENE ONLY: the question card is automatic
- summary   {items: ["...", "..."], at?, visual?, head?}    2-4 numbered takeaways
  visual = {kind: "pencil"|"refraction"|"molecules"|"balance"|"formula"|"beaker", at, ...}:
     pencil {real?: true} · refraction {top, bottom, n1, n2, i, down?} · molecules {list: ["H2O", …]} ·
     balance {left: [..], right: [..]} · formula {text, size?} · beaker {level?}
PHYSICS (all angles/positions computed — give only the inputs)
- refraction {top: {name, n}, bottom: {name, n}, i (degrees, from the normal), down (true: light goes from top to
              bottom), showN?, mediaAt?, rayAt, anglesAt, speeds?: {top, bottom}, speedsAt?, rule?, ruleAt?}
- pencil     {pencilAt, realAt, note?, noteAt?, realLabel?, seenLabel?}   bent-pencil illusion (apparent depth)
CHEMISTRY (atom counts and the balance tilt are computed from the molecule lists — never give counts)
- balance  {states: [{at, left: [molecules], right: [molecules]}], countsAt?, counts?, equation?, equationAt?}
- count    {states: [{at, left: [..], right: [..]}], countsAt?, leftLabel?, rightLabel?}  reactants | products
- regroup  {from: [..], to: [..], at, arrowAt?, equation, equationAt?}   atoms fly from reactants into products
- equation {stages: [{at, text, note?, done?}]}                one big equation that changes stage by stage
  molecules: H2 O2 N2 Cl2 H2O CO2 CH4 NH3 HCl NaCl (single atoms: O H C)
MATHS (all geometry computed)
- area_model {a?, b?, stages: [{at, show: "square"|"split"|"parts"|"numbers"}], numeric?: {a, b}, formula? (string
              or false), formulaAt?, numbersAt?}    the (a+b)^2 square → a², ab, ab, b² (numbers: needs numeric)
- triangle   {a, b (numbers), at, squares?: true, squaresAt?, labelsAt?, cAt?, formula?, formulaAt?}   c is computed
- number_line {from, to, step?, at, marks?: [{v, label?, at}], jumps?: [{from, to, label?, at}]}
- graph      {fn: "x^2 - 3", xmin, xmax, ymin, ymax, at, plotAt, label?, labelAt?, points?: [{x, at}]}
"""

UPSC_CATALOG = """RECIPES (pick one per scene; every scene also has "kicker" (1-3 words) and "title" (max 6 words), English):
Cues: any "...At"/"at" field is a cue — a word spoken in THAT scene's line (exactly as in its word list, "word#2" for
its 2nd occurrence), or seconds from the scene start (e.g. 1.5), or a fraction "40%". Things appear on their cue.
Places are NAMES from the gazetteer below — never coordinates. Every year, number and name must be exact.

GENERIC
- hook      {question, at, sub?, subAt?}              the opening puzzle, big
- statement {text, at, sub?, subAt?}                  one key idea, big
- compare   {left: {label, value, note?, at}, right: {...}, verdict?, verdictAt?}   two boxes side by side
- steps     {lines: [{text, at}], highlightLast?}     a worked argument, one line per cue
- quiz      {}                                         THE "ask" SCENE ONLY: the question card is automatic
- summary   {items: ["...", "..."], at?, head?}       2-4 numbered takeaways
UPSC
- india_map {region?: "all"|"north"|"south"|"east"|"west"|"northeast"|"central"|"northwest", mapAt?,
             states?: [{name, at, color?}], rivers?: [{name, at, label?}], places?: [{name, at, label?, color?}],
             features?: [{name, at, label?}], arrows?: [{from, to, at, label?, color?, curve?}],
             points?: [{text, at}]}     official Survey of India map; points (max 4) make a side panel
- world_map {view: "world"|"indian_ocean"|"pacific"|"asia"|"south_asia", equator?: true, mapAt?,
             places?: [..], arrows?: [..], zones?: [{center: place, radius: degrees, label, color?, at}],
             points?: [..]}            land only (no country borders); arrows for winds, currents, routes, trade
- timeline  {events: [{year, label (max 5 words), at, color?}] (2-7, in time order), at?, highlight?: index,
             spans?: [{from, to, label, at}]}      years placed by value; "321 BCE" works; spans = eras
- flow      {steps: [{text, at}] (2-6), highlight?: index}           a process: how a bill becomes law …
- cause_effect {causes: [{text, at}] (2-5), effect: {text, at, sub?}}  causes converging on one result
- cycle     {stages: [{text, at}] (3-6), center?, centerAt?, closeAt?}   water cycle, nitrogen cycle, policy cycle …
- hierarchy {root: {text, at}, children: [{text, at, children?: [{text, at}] (max 3)}] (max 5)}  institutions
- table     {headers: [..] (2-4), rows: [{cells: [..], at}] (max 5), at?}   compare 2-3 things on several features
- chart     {kind: "bar"|"line", items: [{label, value (number), at}] (2-10), unit?, highlight?: index, at?}
             only with real, sourced figures
- article_card {number: "Article 368", part?: "Part XX", heading, points: [{text, at}] (max 4), at?}
- case_card {name, year, bench?, points: [{text, at}] (max 3), verdict?, verdictAt?, at?}
Colours: amber teal pink blue green violet.
GAZETTEER — India places: {india_places}
India regions/seas (features): {features}
States/UTs: {states}
Rivers: {rivers}
World places: {world_places}
"""

AUTHOR = """You are directing a premium animated {subject} lesson for {audience}, narrated in Hinglish (already voiced).
Write the LESSON SPEC: one scene per narration line, in order, each built from a recipe below. The recipes draw
beautifully and compute the science; you choose what to show, the on-screen words and numbers, and WHEN things
appear (cue words). Show the payload — labels, numbers, formulas, short statements — never the narration itself.

RULES
- One scene per line, "id" = the line id, same order. The line with id "ask" uses recipe "quiz". The first scene is
  a "hook" (or a strong visual recipe), the last a "summary" or a recipe that shows the final result.
- Prefer the subject recipes (science: refraction, pencil, balance, count, regroup, area_model, triangle, graph…;
  UPSC: india_map, world_map, timeline, flow, cause_effect, cycle, hierarchy, table, chart, article_card,
  case_card) — use the generic ones only where no subject recipe fits. Vary them: don't repeat one recipe in 3 scenes in a row unless
  it is one continuous build (like area_model stages).
- Every number, formula, molecule and claim must be correct and match the narration exactly.
- Cue words must come from that scene's own word list below.
- On-screen text: English, short (title <= 6 words, labels <= 4 words, statements <= 9 words).

{catalog}

THE LESSON (line id, narration, its spoken words for cues, what the plan wanted on screen):
{lines}

Return JSON: {{"scenes": [{{"id": "...", "recipe": "...", "kicker": "...", "title": "...", …recipe fields…}}]}}"""

FIX = """You are fixing ONE scene of an animated {subject} lesson spec. The attached image shows this scene's frames
(left to right, top to bottom, each labelled with its time). Automatic checks found these problems:
{problems}

The scene's narration: "{narration}"
Its spoken words (for cues): {words}

Current scene spec:
{scene}

Fix every problem by changing the spec (recipe, fields, words, numbers, cues). Keep "id". Return JSON: the corrected
scene object only.

{catalog}"""


def _words(timeline: dict) -> dict[str, list[str]]:
    out = {}
    for ln in timeline["lines"]:
        out[ln["id"]] = [re.sub(r"[^\w']", "", w["text"]) for w in ln["words"] if re.sub(r"[^\w']", "", w["text"])]
    return out


def author(client, model: str, subject: str, audience: str, plan: dict, timeline: dict) -> dict:
    words = _words(timeline)
    lines = [{"id": ln["id"], "narration": ln["narration"], "words": words.get(ln["id"], []),
              "plan_on_screen": ln.get("on_screen", []), "plan_picture": ln.get("picture", ""),
              **({"question": ln["question"]} if ln.get("question") else {})} for ln in plan["lines"]]
    out = _json(client, model, AUTHOR.format(subject=subject, audience=audience, catalog=catalog_for(subject),
                                             lines=json.dumps(lines, indent=1, ensure_ascii=False)), temperature=0.4)
    return {"scenes": out} if isinstance(out, list) else out      # a bare list of scenes


def _cue_ok(c, words: list[str]) -> bool:
    if c is None or isinstance(c, (int, float)):
        return True
    s = str(c).strip()
    if re.fullmatch(r"\d+(\.\d+)?%|\d+(\.\d+)?s?", s):
        return True
    w = re.sub(r"[^\w']", "", s.split("#")[0]).lower()
    return any(x.lower() == w or x.lower().startswith(w) for x in words)


def validate(lesson: dict, plan: dict, timeline: dict) -> tuple[dict, dict[str, list[str]]]:
    """Repairs what can be repaired safely (unknown cue → fraction; missing scene → statement) and returns the
    problems that need the author."""
    words = _words(timeline)
    by_id = {s.get("id"): s for s in (lesson.get("scenes") or []) if isinstance(s, dict)}
    probs: dict[str, list[str]] = {}
    scenes = []
    for i, ln in enumerate(plan["lines"]):
        sid = ln["id"]
        s = by_id.get(sid)
        if not s:
            s = {"id": sid, "recipe": "statement", "kicker": "", "title": "", "text": (ln.get("on_screen") or [""])[0]}
            probs.setdefault(sid, []).append("[spec] this line had no scene; a placeholder statement was used")
        if sid == "ask" and s.get("recipe") != "quiz":
            s["recipe"] = "quiz"
        if s.get("recipe") == "quiz" and sid != "ask":
            probs.setdefault(sid, []).append("[spec] recipe quiz is only for the ask line")
            s["recipe"] = "statement"

        def walk(o, path=""):
            if isinstance(o, dict):
                for k, v in list(o.items()):
                    if (k == "at" or k.endswith("At")) and not _cue_ok(v, words.get(sid, [])):
                        probs.setdefault(sid, []).append(f"[spec] cue {path}{k}={v!r} is not a word of this line; "
                                                         f"it was replaced by a time — use a spoken word")
                        o[k] = "30%"
                    elif k in ("left", "right", "from", "to", "list") and isinstance(v, list) \
                            and s.get("recipe") not in UPSC_RECIPES:
                        bad = [m for m in v if m not in MOLECULES]
                        if bad:
                            probs.setdefault(sid, []).append(f"[spec] unknown molecule(s) {bad} in {path}{k}")
                            o[k] = [m for m in v if m in MOLECULES]
                    elif k == "kind" and path.endswith("visual.") and v not in VISUALS:
                        probs.setdefault(sid, []).append(f"[spec] unknown visual kind {v!r}")
                    else:
                        walk(v, f"{path}{k}.")
            elif isinstance(o, list):
                for j, v in enumerate(o):
                    walk(v, f"{path}{j}.")
        walk(s)
        for msg in _check_upsc(s):
            probs.setdefault(sid, []).append(msg)
        if s.get("recipe") in ("triangle",) and not all(isinstance(s.get(k), (int, float)) for k in ("a", "b")):
            probs.setdefault(sid, []).append("[spec] triangle needs numeric a and b")
        scenes.append(s)
    return {"scenes": scenes}, probs


def _check_upsc(s: dict) -> list[str]:
    """UPSC scenes: every place, state and river must be in the official data (unknown ones are removed — they
    cannot be drawn — and reported), years must parse, chart values must be numbers, list sizes within limits."""
    r, out = s.get("recipe"), []
    def keep(key, ok, what):
        items = s.get(key) or []
        bad = [it for it in items if not ok(it.get("name") if isinstance(it, dict) else it)]
        if bad:
            out.append(f"[spec] unknown {what} {[(b.get('name') if isinstance(b, dict) else b) for b in bad]} — use names "
                       f"from the gazetteer (removed)")
            s[key] = [it for it in items if it not in bad]
    if r in ("india_map", "world_map"):
        keep("places", _resolve_place, "place(s)")
        keep("features", _resolve_place, "feature(s)")
        if r == "india_map":
            keep("states", _resolve_state, "state(s)")
            keep("rivers", _resolve_river, "river(s)")
            if s.get("region") and s["region"] not in ("all", "north", "south", "east", "west", "northeast", "central", "northwest"):
                out.append(f"[spec] unknown region {s['region']!r}"); s["region"] = "all"
        else:
            if s.get("view") not in _geo()["views"]:
                out.append(f"[spec] unknown view {s.get('view')!r} (use {sorted(_geo()['views'])})"); s["view"] = "world"
            zs = [z for z in (s.get("zones") or []) if _resolve_place(z.get("center") or z.get("place") or z.get("name"))]
            if len(zs) != len(s.get("zones") or []):
                out.append("[spec] a zone's center is not in the gazetteer (removed)"); s["zones"] = zs
        ars = [a for a in (s.get("arrows") or []) if _resolve_place(a.get("from")) and _resolve_place(a.get("to"))]
        if len(ars) != len(s.get("arrows") or []):
            out.append("[spec] an arrow's from/to is not in the gazetteer (removed)"); s["arrows"] = ars
        if len(s.get("points") or []) > 4:
            out.append("[spec] at most 4 side points on a map"); s["points"] = s["points"][:4]
    elif r == "timeline":
        ev = s.get("events") or []
        if len(ev) < 2 or any(_year(e.get("year")) is None for e in ev):
            out.append("[spec] a timeline needs 2-7 events, each with a year (e.g. 1857, \"321 BCE\")")
        ys = [_year(e.get("year")) for e in ev if _year(e.get("year")) is not None]
        if ys != sorted(ys):
            out.append("[spec] timeline events must be in time order")
    elif r == "chart":
        it = s.get("items") or []
        if len(it) < 2 or not all(isinstance(d.get("value"), (int, float)) for d in it):
            out.append("[spec] a chart needs 2-10 items, each with a numeric value")
    elif r == "table":
        n = len(s.get("headers") or [])
        if not 2 <= n <= 4 or any(len((row.get("cells") if isinstance(row, dict) else row) or []) != n for row in (s.get("rows") or [])):
            out.append("[spec] a table needs 2-4 headers and every row the same number of cells")
    elif r in ("flow", "cycle"):
        k = "steps" if r == "flow" else "stages"
        n = len(s.get(k) or [])
        if not (2 if r == "flow" else 3) <= n <= 6:
            out.append(f"[spec] {r} needs {'2' if r == 'flow' else '3'}-6 {k}")
    elif r == "case_card" and not (s.get("name") and s.get("year")):
        out.append("[spec] case_card needs name and year")
    elif r == "article_card" and not (s.get("number") and s.get("heading")):
        out.append("[spec] article_card needs number and heading")
    return out


def write(project: Path, plan: dict, timeline: dict, lesson: dict) -> Path:
    from dextora_studio import film
    shutil.copy(KIT / "dextora_kit.js", project / "kit.js")
    shutil.copy(KIT / "recipes.js", project / "recipes.js")
    shutil.copy(KIT / "geo.js", project / "geo.js")                 # official map data + gazetteer (UPSC maps)
    shutil.copy(KIT / "upsc_recipes.js", project / "upsc_recipes.js")
    voice_dir = project / "voice"
    if not (voice_dir / "cues.js").exists():
        st.run("voice", "cues", str(voice_dir / "timeline.json"), "-o", str(voice_dir / "cues.js"), check=True)
    q0 = next((ln.get("question") for ln in plan["lines"] if ln["id"] == "ask" and ln.get("question")), None)
    if isinstance(q0, dict) and q0.get("statements"):          # shown above the question card (R.quiz)
        lesson = {**lesson, "scenes": [({**sc, "statements": q0["statements"]} if sc.get("id") == "ask" else sc)
                                       for sc in lesson.get("scenes", [])]}
    (project / "lesson.js").write_text("window.LESSON = " + json.dumps(lesson, indent=1, ensure_ascii=False) + ";\n")
    page = film.PAGE.format(title=plan["title"], acts="[]").replace(
        '<script src="scenes.js"></script>', '<script src="lesson.js"></script>\n<script src="recipes.js"></script>\n'
        '<script src="geo.js"></script>\n<script src="upsc_recipes.js"></script>')
    (project / "index.html").write_text(page)
    (project / "scenes.js").unlink(missing_ok=True)
    q = next((ln.get("question") for ln in plan["lines"] if ln["id"] == "ask" and ln.get("question")), None)
    cfg = {"width": 1920, "height": 1080, "fps": 30, "duration": timeline["duration"], "background": "#0b1420",
           "title": plan["title"], "poster": round(min(2.0, timeline["duration"] / 4), 2), "audio": "audio/mix.json",
           "master": {"lufs": -14, "true_peak": -1}}
    if q and isinstance(q.get("choices"), list) and isinstance(q.get("answer"), int):
        cfg["questions"] = [{"id": "q1", "at": "ask", "prompt": q.get("prompt", ""), "choices": q["choices"][:4],
                             "answer": q["answer"], "reply": "", "think": 3.0}]
        # no reply sentence on the card: it could only appear in the pause's last second (unreadable); the right
        # choice is marked, and the answer line explains it right after
    (project / "showtime.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False))
    return project / "index.html"


def fix_scene(client, model: str, subject: str, scene: dict, problems: list[str], narration: str,
              words: list[str], sheet: Path | None) -> dict:
    from google.genai import types
    prompt = FIX.format(subject=subject, problems="\n".join(f"- {p}" for p in problems), narration=narration,
                        words=json.dumps(words, ensure_ascii=False), scene=json.dumps(scene, indent=1, ensure_ascii=False),
                        catalog=catalog_for(subject))
    contents = ([types.Part.from_bytes(data=sheet.read_bytes(), mime_type="image/jpeg")] if sheet and sheet.exists()
                else []) + [prompt]
    for _ in range(3):
        try:
            resp = client.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(
                response_mime_type="application/json", temperature=0.3, max_output_tokens=20000))
            from dextora_board.author import record
            record(resp, model)
            out = json.loads(resp.text, strict=False)
            if isinstance(out, dict) and out.get("recipe"):
                out["id"] = scene["id"]
                return out
        except Exception as exc:
            log.warning("  [spec] fix of %s failed (%s)", scene.get("id"), str(exc)[:120])
    return scene


def _atoms(names: list[str]) -> dict[str, int]:
    import collections
    out = collections.Counter()
    for nm in names or []:
        for el, k in re.findall(r"([A-Z][a-z]?)(\d*)", str(nm)):
            out[el] += int(k or 1)
    return dict(out)


def facts(lesson: dict) -> dict[str, str]:
    """What the engine COMPUTED for each scene (Snell's law, atom counts, the area model's numbers), told to the
    frame reviewer: it misread a correct 45°→32° bend as "bends away", and a scene it calls wrong is repaired
    forever. The reviewer still judges the drawing; it just cannot overrule the computed science."""
    import math
    out: dict[str, str] = {}
    for sc in lesson.get("scenes", []):
        bits = []
        v = sc.get("visual") or {}
        ref = sc if sc.get("recipe") == "refraction" else (v if v.get("kind") == "refraction" and sc.get("recipe") != "quiz" else None)
        if ref:
            top, bot = ref.get("top") or {"name": "Air", "n": 1.0}, ref.get("bottom") or {"name": "Water", "n": 1.33}
            top = top if isinstance(top, dict) else {"name": top, "n": ref.get("n1", 1.0)}
            bot = bot if isinstance(bot, dict) else {"name": bot, "n": ref.get("n2", 1.33)}
            down = ref.get("down", True) is not False
            a, b = (top, bot) if down else (bot, top)
            i = float(ref.get("i") or (45 if sc.get("recipe") == "refraction" else 40))
            sr = float(a.get("n") or 1) / float(b.get("n") or 1) * math.sin(math.radians(i))
            if abs(sr) > 1:
                bits.append(f"light from {a['name']} to {b['name']} at i = {i:.0f}°: total internal reflection")
            else:
                r = math.degrees(math.asin(sr))
                way = "TOWARDS" if r < i else "AWAY FROM"
                bits.append(f"light goes from {a['name']} (n = {a.get('n')}) into {b['name']} (n = {b.get('n')}) at "
                            f"i = {i:.0f}°; Snell's law gives r = {r:.0f}° — it bends {way} the normal, and that is correct")
        mass = {"H": 1, "C": 12, "N": 14, "O": 16, "Na": 23, "Mg": 24, "S": 32, "Cl": 35.5, "Ca": 40, "Fe": 56, "Cu": 63.5}
        for st in sc.get("states", []) or []:
            l, r_ = _atoms(st.get("left")), _atoms(st.get("right"))
            line = f"at '{st.get('at')}': left {st.get('left')} = {l}, right {st.get('right')} = {r_}"
            if sc.get("recipe") == "balance":
                ml = sum(mass.get(e, 10) * k for e, k in l.items()); mr = sum(mass.get(e, 10) * k for e, k in r_.items())
                side = ("both pans level (equal mass)" if abs(ml - mr) < 1e-6 else
                        f"the {'LEFT' if ml > mr else 'RIGHT'} pan is heavier and hangs LOWER (correct)")
                line += f"; masses left {ml:g} u, right {mr:g} u — {side}"
            bits.append(line)
        if sc.get("recipe") == "area_model" and isinstance(sc.get("numeric"), dict):
            na, nb = sc["numeric"].get("a"), sc["numeric"].get("b")
            if isinstance(na, (int, float)) and isinstance(nb, (int, float)):
                bits.append(f"({na} + {nb})^2 = {na*na} + {2*na*nb} + {nb*nb} = {(na+nb)**2}")
        r = sc.get("recipe")
        if r == "timeline":
            bits.append("timeline (years placed by value, in order): " + "; ".join(
                f"{e.get('year')} {e.get('label')}" for e in sc.get("events") or []))
        if r == "chart":
            bits.append(f"{sc.get('kind', 'bar')} chart of real figures: " + "; ".join(
                f"{d.get('label')} = {d.get('value')}{(' ' + sc['unit']) if sc.get('unit') else ''}" for d in sc.get("items") or []))
        if r in ("india_map", "world_map"):
            names = [(p.get("name") if isinstance(p, dict) else p) for p in sc.get("places") or []]
            bits.append(f"map drawn from official data (Survey of India outline / Natural Earth land); places at their "
                        f"real positions: {', '.join(map(str, names)) or 'none'}"
                        + (f"; states shaded: {', '.join(st.get('name') for st in sc.get('states') or [])}" if sc.get("states") else "")
                        + (f"; rivers: {', '.join(rv.get('name') for rv in sc.get('rivers') or [])}" if sc.get("rivers") else "")
                        + "; a small map-credit line at the bottom right is required by the licence")
        if bits:
            out[sc["id"]] = "; ".join(bits)
    return out


def fallback(scene: dict, plan_line: dict) -> dict:
    """A scene that kept failing after its repairs becomes one that cannot fail: its title and the line's key
    on-screen text, big and centred (the quiz keeps its question card, without the small visual). Simpler, never
    broken — and recorded in fallbacks.json so the recipe that failed can be improved."""
    base = {"id": scene["id"], "kicker": scene.get("kicker", ""), "title": scene.get("title", "")}
    if scene.get("recipe") == "quiz":
        return {**base, "recipe": "quiz"}
    on = [t for t in (plan_line.get("on_screen") or []) if isinstance(t, str) and t.strip()]
    text = on[0] if on else (scene.get("title") or "")
    out = {**base, "recipe": "statement", "text": " ".join(text.split()[:9]), "at": "5%"}
    if len(on) > 1:
        out.update(sub=" ".join(on[1].split()[:9]), subAt="45%")
    return out
