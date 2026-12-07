"""The Director: one pass that turns the writer's draft into the film's shooting script — and every later stage
executes it.

Input: the gated draft (story.write) and the dossier. The Director (Gemini Pro, as a documentary director) rewrites
for ENGAGEMENT — a hook that grips in 10 seconds, open loops paid off later, rhythm (short/short/long), no two
neighbouring shots alike, a reveal before every number — and directs every scene:

  scene = {id, chapter, hi (narration), claims, visual (one component),
           voice: {tone, pace, stress[], pause}, cut: cut|fade|dip, sfx: none|whoosh|pop|hit,
           music: none|drop|swell|silence, note}

Because the Director may rewrite lines, the standards gate (facts, attribution, red lines) runs AGAIN on its script,
then the spec gate. Output: director.json (what the pipeline executes) and director_script.md (for a human to read
or edit — edit director.json and rerun: media, voice and render redo only what changed)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import config, llm, research, spec, story
from .voice import PACE, TONES

log = logging.getLogger("chronicle")
CUTS = ("cut", "fade", "dip")
SFX = ("none", "whoosh", "pop", "hit")
MUSIC = ("none", "drop", "swell", "silence")

DIRECT = """You are the director of a hit Hindi YouTube documentary channel (the reference: "India's Richest" — calm
authority, gripping structure, a new picture every 3-4 seconds). Below is the writer's draft for one chapter of
"{title}". Turn it into your SHOOTING SCRIPT.

Editorial line: {brief}
RED LINES: {red}

YOUR JOB
1. Engagement. Tighten lines for rhythm (short, short, longer); make every chapter open with a hook or a question;
   set up open loops and pay them off; put a beat of silence before reveals; end chapters on a pull forward. You may
   rewrite, merge, split, reorder or drop lines — but every factual sentence must stay supported by the claims it
   cites (same numbers, dates, names, attribution). Do not add facts. Keep Devanagari Hindi with natural English
   loanwords. Keep the channel lines and the honesty beat if present.
2. Pictures. Each scene gets ONE visual from the component list (same JSON shapes as the draft). Vary them: never
   the same component three times in a row; alternate light cards and dark full-bleed shots.
3. Voice. tone ∈ {tones}; pace ∈ slow|normal|brisk; stress = 1-3 words copied exactly from the line;
   pause = seconds of silence after the line (0.25 flow, 0.5 end of thought, 0.8-1.2 before a reveal / after a
   grave line / after a chapter heading). Neighbouring lines should not all share a tone.
4. Sound. cut (into this scene) ∈ cut|fade|dip — mostly cut, fade for a soft shift, dip only at a chapter start.
   sfx ∈ none|whoosh|pop|hit — whoosh on chapter/year cards, pop when a number or chip lands, hit on a shocking
   reveal, otherwise none (restraint). music ∈ none|drop|swell|silence — silence under the gravest moment,
   drop for intimate lines, swell for uplifting payoffs, otherwise none.
5. note = one short line for the editor about why the scene works (English).

COMPONENTS (visual shapes): {visuals}

DOSSIER (cite ids in "claims"):
{claims}
{tiers}

THE FILM SO FAR (previous chapters, final narration):
{sofar}

THE DRAFT OF CHAPTER {n} ("{chapter}"):
{draft}

LENGTH: this chapter's narration must total {budget} spoken words (±10%) — the film has a fixed runtime. Tighten
rather than add.

Return {{"scenes": [{{"hi": "...", "claims": ["C1"], "visual": {{...}}, "voice": {{"tone": "...", "pace": "...",
"stress": ["..."], "pause": 0.3}}, "cut": "cut", "sfx": "none", "music": "none", "note": "..."}}]}}"""


def _clean_scene(s: dict, n: int) -> dict | None:
    if not isinstance(s, dict) or not str(s.get("hi", "")).strip() or not isinstance(s.get("visual"), dict):
        return None
    v = s.get("voice") if isinstance(s.get("voice"), dict) else {}
    try:
        pause = min(1.4, max(0.2, float(v.get("pause") or 0.3)))
    except (TypeError, ValueError):
        pause = 0.3
    return {"chapter": n, "hi": s["hi"].strip(), "claims": [c for c in s.get("claims") or [] if isinstance(c, str)],
            "visual": s["visual"],
            "voice": {"tone": v.get("tone") if v.get("tone") in TONES else "story",
                      "pace": v.get("pace") if v.get("pace") in PACE else "normal",
                      "stress": [w for w in (v.get("stress") or []) if isinstance(w, str) and w in s["hi"]][:3],
                      "pause": pause},
            "cut": s.get("cut") if s.get("cut") in CUTS else "cut",
            "sfx": s.get("sfx") if s.get("sfx") in SFX else "none",
            "music": s.get("music") if s.get("music") in MUSIC else "none",
            "note": str(s.get("note", ""))[:200]}


def direct(script: dict, dossier: dict, stance_key: str, out: Path) -> dict:
    """The shooting script (director.json). Chapters are directed one by one (cached), then re-gated."""
    dest = out / "director.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    stance = config.STANCES[stance_key]
    claims = research.claims_block(dossier)
    visuals = story.VISUALS.replace("{places}", ", ".join(sorted(story.PLACES)))
    by_ch: dict[int, list[dict]] = {}
    for b in script["beats"]:
        by_ch.setdefault(b["chapter"], []).append(b)
    titles = {c["n"]: c["title"] for c in script.get("chapters", [])}
    scenes, sofar = [], []
    for n in sorted(by_ch):
        cf = out / "directed" / f"ch{n}.json"
        if cf.exists():
            got = json.loads(cf.read_text(encoding="utf-8"))
        else:
            log.info("[director] chapter %d — %s", n, titles.get(n, ""))
            draft = "\n".join(json.dumps({k: b.get(k) for k in ("hi", "claims", "visual")}, ensure_ascii=False)
                              for b in by_ch[n])
            budget = sum(len(b["hi"].split()) for b in by_ch[n])
            prompt = DIRECT.format(
                title=script.get("title_en", ""), brief=stance["brief"], red=stance["red_lines"],
                tones=", ".join(TONES), visuals=visuals, claims=claims, tiers=research.TIER_RULE,
                sofar="\n".join(sofar[-40:]) or "(this is the first chapter)", n=n, chapter=titles.get(n, ""),
                draft=draft, budget=budget)
            got = []
            for attempt in range(3):                              # a chapter >15% over its budget is sent back
                res = llm.ask_json(prompt, model=config.PRO, temperature=0.6, what=f"director-{n}", expect="scenes")
                got = [s for s in (_clean_scene(s, n) for s in res["scenes"]) if s]
                words = sum(len(s["hi"].split()) for s in got)
                if words <= budget * 1.15:
                    break
                log.info("[director] chapter %d is %d words for a %d-word budget — tightening", n, words, budget)
                prompt += (f"\n\nYour last version ran {words} words. Cut it to about {budget} words: merge or drop "
                           f"the weakest lines, keep every fact the chapter needs.")
            if len(got) < max(2, len(by_ch[n]) // 2):              # a director that lost the chapter: keep the draft
                log.warning("[director] chapter %d came back thin (%d scenes) — keeping the draft", n, len(got))
                got = [s for s in (_clean_scene({**b, "voice": {}}, n) for b in by_ch[n]) if s]
            cf.parent.mkdir(parents=True, exist_ok=True)
            cf.write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
        scenes += got
        sofar += [s["hi"] for s in got]
    film = {"title_en": script.get("title_en", ""), "title_hi": script.get("title_hi", ""),
            "chapters": script.get("chapters", []), "comment_question": script.get("comment_question", ""),
            "beats": scenes}
    # The director may have rewritten lines: facts, attribution and red lines are checked again on ITS script.
    film = story.gate(film, dossier, stance)
    for i, s in enumerate(film["beats"]):
        s["id"] = f"s{i + 1:03d}"
        s.setdefault("voice", {"tone": "story", "pace": "normal", "stress": [], "pause": 0.3})
        for k, dflt in (("cut", "cut"), ("sfx", "none"), ("music", "none")):
            s.setdefault(k, dflt)
    film["beats"][-1]["visual"] = {"type": "endcard"}          # the sign-off line plays over the end card
    film["spec_notes"] = spec.gate(film["beats"], {c["id"]: c for c in dossier["claims"]})
    dest.write_text(json.dumps(film, ensure_ascii=False, indent=1), encoding="utf-8")
    write_md(film, out / "director_script.md")
    log.info("[director] %d scenes (draft had %d); %d spec notes", len(film["beats"]), len(script["beats"]),
             len(film["spec_notes"]))
    return film


def write_md(film: dict, dest: Path) -> None:
    """The shooting script for humans: one row per scene."""
    titles = {c["n"]: c["title"] for c in film.get("chapters", [])}
    rows = [f"# {film.get('title_en', '')}\n\n{film.get('title_hi', '')}\n"]
    ch = None
    for s in film["beats"]:
        if s["chapter"] != ch:
            ch = s["chapter"]
            rows.append(f"\n## Chapter {ch} — {titles.get(ch, '')}\n\n| # | Narration | Picture | Voice | Cut / SFX / Music |"
                        "\n|---|---|---|---|---|")
        v, vo = s["visual"], s["voice"]
        pic = v.get("type", "") + ": " + str(v.get("title") or v.get("need") or v.get("shot") or v.get("name")
                                                  or v.get("text") or v.get("label") or "")[:60]
        stress = (" · stress " + ", ".join(vo.get("stress") or [])) if vo.get("stress") else ""
        rows.append(f"| {s['id']} | {s['hi']} | {pic} | {vo['tone']}, {vo['pace']}, pause {vo['pause']}s{stress} | "
                    f"{s['cut']} / {s['sfx']} / {s['music']} |")
    dest.write_text("\n".join(rows) + "\n", encoding="utf-8")
