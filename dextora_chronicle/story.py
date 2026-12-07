"""Storyline + Hindi script, in the reference's form (docs/chronicle_reference/04_script_craft.md), built only on
dossier claims. Outline first, then each chapter beat by beat (sequentially, so the voice stays continuous), then
the script gate: every beat is checked against the claims it cites and fixed or cut."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm, research
from .places import PLACES

log = logging.getLogger("chronicle")

CRAFT = """HOW THIS CHANNEL WRITES (copy the craft, not the words):
- Narration in natural spoken Hindi (Devanagari), the way a calm, serious Hindi documentary narrator speaks, with the
  English words people actually use (CBI, project, tunnel, report) left in English inside the Devanagari text.
- Short sentences: 5-9 words. Fragments are fine. Rhythm: short, short, longer. Rule of three. Numbers land at the
  END of a sentence as the punchline ("...कुल लागत, 12,000 करोड़ रुपये।").
- Attribution everywhere: "सरकार के मुताबिक", "PIB की रिलीज़ के मुताबिक", "रिपोर्टों के मुताबिक", "विपक्ष का आरोप था कि".
  Allegations are never stated as fact.
- One honesty beat: say plainly what the sources could not settle ("यह आंकड़ा मुझे किसी सरकारी दस्तावेज़ में नहीं मिला,
  इसलिए मैं इसे नहीं जोड़ूंगा।").
- Bridges between chapters are short and verbless: "अब वो रात।" / "फिर आया फैसला।" / "अब बात पैसों की।"
- Explain mechanisms with a plain analogy and a 3-step flow.
- Open loops in the hook; pay them off later. The outro calls back to the hook's first line.
- Write years and numbers in digits (2013, 4,000) — the voice reads them correctly.
- Channel lines: intro tag right after the hook: "यह {channel} है। यहां हम वो कहानियां सुनाते हैं, जो एक headline में नहीं समातीं।"
  Outro: a comment question to the viewer, then "अगर कहानी पसंद आई, तो like और subscribe ज़रूर कीजिए। मिलते हैं अगली कहानी में। तब तक, सच जानिए, सवाल पूछिए। नमस्कार।"
"""

BEATSHEET = """STRUCTURE (share of runtime): hook 6% (cold open on the most vivid moment, then the stakes, then the
channel tag) → origin/background 12% → build-up 15% → the turn / the decisive event 20% → how it worked (mechanism,
numbers) 17% → outcomes and evidence 15% → the other side and the answer to it 7% → what it means now + honesty beat
5% → outro 3% (callback, comment question, sign-off)."""

VISUALS = """VISUAL COMPONENTS — every beat names exactly one. ALL on-screen text is ENGLISH, short, Title Case or CAPS.
 chapter  {"type":"chapter","kicker":"CHAPTER 2","title":"The Night Of 16 June"}           — start of each chapter
 year     {"type":"year","year":"2013","label":"KEDARNATH","title":"The Flood"}            — a jump in time
 photo    {"type":"photo","need":"what the photo must show","queries":["commons query",...],"person":"Full Name or empty","chip":"<=5 words or empty"}
                                                                                           — framed real photo on the light canvas
 fullbleed{"type":"fullbleed","need":"...","queries":[...],"person":"","chip":"..."}      — full-screen real photo, dark cinematic
 person   {"type":"person","name":"Pushkar Singh Dhami","role":"CHIEF MINISTER, UTTARAKHAND","queries":[...]}
                                                                                           — first time a person matters
 pair     {"type":"pair","left":{"name":..,"role":..,"queries":[..],"person":true},"right":{...}}
                                                                                           — two PEOPLE (person:true) or two
                                                                                             photographed THINGS (person:false) side by side
 compare  {"type":"compare","title":"Two Counts","left":{"value":"6,054","label":"OFFICIAL","source":"PER STATE GOVT"},"right":{"value":"4,000+","label":"REPORTED","source":"PER TOI"},"badge":"vs"}
                                                                                           — two NUMBERS side by side (before/after, official/reported)
 quote    {"type":"quote","text":"faithful English rendering of a quoted claim, <=22 words","speaker":"Name","role":"ROLE, YEAR"}
 number   {"type":"number","value":4000,"decimals":0,"prefix":"₹","suffix":" Cr","label":"PROJECT COST","source":"PER PIB, 2021"}
 flow     {"type":"flow","title":"How It Works","steps":["Step one","Step two","Step three"]} — 3-4 steps, <=4 words each
 chart    {"type":"chart","kind":"bar","title":"Pilgrims Per Year","unit":"lakh","items":[{"label":"2013","value":3.1},...],"highlight":4,"source":"PER BKTC DATA"}
 map      {"type":"map","title":"Where It Happened","places":["Kedarnath","Rishikesh"],"route":false}
                                                                                           — places only from this list: {places}
 broll    {"type":"broll","shot":"English description of a generic, people-free or faceless scene","chip":""}
                                                                                           — AI-generated mood shot; NEVER a real named person, event or building that must look exact
RULES: numbers/charts/quotes must match dossier claims exactly (same value, same year); quote only claims with a
"said_by"; source lines say where a number comes from; a beat about a named person uses person/photo with that
"person" (we search real licensed photos; if none exist the engine shows a text card — never request AI for a real
person). Alternate light-canvas components and dark fullbleed/broll; about 40% photos (photo/fullbleed/person/
pair), 25% broll, 35% cards. Never the same component three times in a row. Commons queries are short and
concrete ("Kedarnath Temple", "Pushkar Singh Dhami", "Char Dham highway", "Uttarakhand flood 2013")."""

OUTLINE = """Today is {today}. You are the head writer of "{channel}", a Hindi YouTube documentary channel.
{brief}
RED LINES: {red}

TOPIC: {title}
ANGLE: {angle}
TARGET: {minutes} minutes ≈ {words} spoken words.
{beatsheet}

DOSSIER — the ONLY facts you may use (cite ids):
{claims}
{tiers}

Things the sources could not settle: {open}

Plan the film. Return {{"title_en": "YouTube title in English, <=70 chars, curiosity without clickbait lies",
"title_hi": "Hindi title", "hook_idea": "...", "chapters": [{{"n": 1, "kicker": "CHAPTER 1", "title": "English chapter title <=5 words",
"purpose": "what this chapter does in the story", "claims": ["C1", ...], "words": approx words}}],
"honesty_beat": "which open question the narrator will admit", "comment_question": "Hindi question for viewers"}}
Use 7-9 chapters (the hook is chapter 1, the outro the last). Words across chapters must add up to about {words}."""

CHAPTER = """You are writing chapter {n} of the film below for "{channel}". {brief}
RED LINES: {red}
{craft}
{visuals}

FILM PLAN: {plan}

DOSSIER (the only facts allowed; cite ids in "claims"):
{claims}
{tiers}

NARRATION SO FAR (continue it seamlessly, do not repeat it):
{sofar}

Write chapter {n} ("{title}": {purpose}) as beats, about {words} spoken words in total. A beat = ONE short Hindi
sentence, or two very short ones, of 5-14 words (3-6 seconds) that sit on ONE visual — the reference cuts to a new
picture every 3-4 seconds, so a long thought becomes several beats with different visuals (e.g. a person card,
then a photo of the place, then the number card). The chapter's first beat is a "chapter" card (except chapter 1,
which opens cold on a vivid photo/broll beat). Every factual statement cites the claim ids it rests on; pure
transitions/rhetoric may cite none.
Return {{"beats": [{{"hi": "...", "claims": ["C3"], "visual": {{...}}}}]}}"""

GATE = """You are the standards editor (fact-checker + lawyer + Hindi copy editor) of a news documentary channel.
Editorial line: {brief}
RED LINES: {red}

DOSSIER CLAIMS:
{claims}
{tiers}

Check each beat below. A beat FAILS if: a fact, number, date, name or quote in the narration or on-screen text is
not supported by the claims it cites (or by any dossier claim); an allegation/opinion is stated as fact or is not
attributed; it crosses a red line; on-screen text is not English, is too long, or a number/quote card does not
match its claim exactly; a "broll" asks for a real named person or a specific real event; Hindi is unnatural or
hard to read aloud.
ALLOWED and must be kept (never "fix" these away): the honesty beat where the narrator says plainly what the
sources could not settle or disagree on (e.g. "यह आंकड़ा मुझे किसी एक सरकारी दस्तावेज़ में नहीं मिला"); the channel
lines (intro tag, outro); short bridges and rhetorical framing sentences that add no new fact.
Fix failing beats with the smallest change (rewrite narration, change cited claims, change or replace the visual).
If a beat cannot be supported, set "drop": true.

BEATS (chapter {n}):
{beats}

Return {{"beats": [{{"i": index, "ok": true/false, "problem": "...", "drop": false, "hi": "...", "claims": [...], "visual": {{...}}}}]}}
Return EVERY beat in order with its final version."""


def _plan(dossier: dict, stance: dict, minutes: float, out: Path) -> dict:
    dest = out / "plan.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    t = dossier["topic"]
    plan = llm.ask_json(OUTLINE.format(
        today=dossier["date"], channel=config.CHANNEL, brief=stance["brief"], red=stance["red_lines"],
        title=t["title"], angle=t.get("angle", ""), minutes=minutes, words=int(minutes * config.WPM),
        beatsheet=BEATSHEET, claims=research.claims_block(dossier), tiers=research.TIER_RULE,
        open="; ".join(dossier.get("open_questions", [])[:8]) or "none"), temperature=0.6, what="outline", expect="chapters")
    dest.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def write(dossier: dict, stance_key: str, minutes: float, out: Path) -> dict:
    dest = out / "script.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    stance = config.STANCES[stance_key]
    plan = _plan(dossier, stance, minutes, out)
    claims = research.claims_block(dossier)
    visuals = VISUALS.replace("{places}", ", ".join(sorted(PLACES)))
    craft = CRAFT.replace("{channel}", config.CHANNEL)
    plan_txt = json.dumps({k: plan[k] for k in ("title_en", "hook_idea", "chapters", "honesty_beat",
                                                "comment_question") if k in plan}, ensure_ascii=False)
    beats, sofar = [], []
    for ch in plan["chapters"]:
        cf = out / "chapters" / f"ch{ch['n']}.json"
        if cf.exists():
            res = json.loads(cf.read_text(encoding="utf-8"))
            for b in res.get("beats", []):
                b["chapter"] = ch["n"]
                beats.append(b)
                sofar.append(b["hi"])
            continue
        log.info("[script] chapter %s — %s", ch["n"], ch["title"])
        res = llm.ask_json(CHAPTER.format(
            n=ch["n"], channel=config.CHANNEL, brief=stance["brief"], red=stance["red_lines"], craft=craft,
            visuals=visuals, plan=plan_txt, claims=claims, tiers=research.TIER_RULE, sofar="\n".join(sofar[-40:]) or "(start of film)",
            title=ch["title"], purpose=ch.get("purpose", ""), words=ch.get("words", 120)),
            temperature=0.7, what=f"chapter-{ch['n']}", expect="beats")
        res["beats"] = [b for b in res.get("beats", []) if isinstance(b, dict) and b.get("hi")
                        and isinstance(b.get("visual"), dict)]
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        for b in res.get("beats", []):
            if b.get("hi") and isinstance(b.get("visual"), dict):
                b["chapter"] = ch["n"]
                beats.append(b)
                sofar.append(b["hi"])
    script = {"title_en": plan.get("title_en", ""), "title_hi": plan.get("title_hi", ""),
              "chapters": plan["chapters"], "comment_question": plan.get("comment_question", ""), "beats": beats}
    script = gate(script, dossier, stance)
    dest.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    return script


def gate(script: dict, dossier: dict, stance: dict, rounds: int = 2) -> dict:
    """Standards gate per chapter (parallel). Failing beats are fixed; unfixable ones dropped. Logged to review."""
    claims = research.claims_block(dossier)
    report = []
    for rnd in range(rounds):
        by_ch: dict[int, list[dict]] = {}
        for b in script["beats"]:
            by_ch.setdefault(b["chapter"], []).append(b)

        def check(item):
            n, bs = item
            listing = "\n".join(f"{i}: {json.dumps({k: b.get(k) for k in ('hi', 'claims', 'visual')}, ensure_ascii=False)}"
                                for i, b in enumerate(bs))
            res = llm.ask_json(GATE.format(brief=stance["brief"], red=stance["red_lines"], claims=claims, n=n, tiers=research.TIER_RULE,
                                           beats=listing), temperature=0.1, what=f"gate-{n}", expect="beats")
            fixed = {r.get("i"): r for r in res.get("beats", []) if isinstance(r, dict)}
            outb, problems = [], []
            for i, b in enumerate(bs):
                r = fixed.get(i)
                if r is None or r.get("ok", True) and not r.get("drop"):
                    outb.append(b)
                    continue
                problems.append({"chapter": n, "i": i, "problem": r.get("problem", ""), "drop": bool(r.get("drop")),
                                 "before": b.get("hi")})
                if r.get("drop"):
                    continue
                nb = dict(b)
                for k in ("hi", "claims", "visual"):
                    if r.get(k):
                        nb[k] = r[k]
                outb.append(nb)
            return n, outb, problems
        with ThreadPoolExecutor(4) as ex:
            results = list(ex.map(check, sorted(by_ch.items())))
        script["beats"] = [b for _, bs, _ in sorted(results, key=lambda r: r[0]) for b in bs]
        found = [p for _, _, ps in results for p in ps]
        report.append({"round": rnd + 1, "problems": found})
        log.info("[gate] round %d: %d beats fixed/dropped", rnd + 1, len(found))
        if not found:
            break
    script["review"] = report
    return script
