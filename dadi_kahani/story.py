"""The writer: a prompt (or a classic tale's name) -> story.json, the whole reel as data.

Gemini 3.1 Pro writes a short Hindi bedtime story told by Dadi to Chintu, cast only from the kit and staged only on
the kit's sets, with every action timed to a line. `check()` validates every field; the errors go back to the
writer to fix (twice), and a story that still fails is refused, never rendered half-broken."""
from __future__ import annotations

import json
import logging
import re

from dextora_chronicle import llm

from . import catalog as C

log = logging.getLogger("dadi")
PRO = "gemini-3.1-pro-preview"

BRIEF = """You write one episode of "दादी की कहानी" (Dadi ki Kahani), an Instagram reel of an animated Indian bedtime
story. A loving grandmother (dadi) tells her 7-year-old grandson (chintu) a story on a charpai on a winter night; the
lantern glow carries us into the story world; at the end we come back, she says the moral, and Chintu has fallen asleep.

THE REQUEST: {prompt}

WRITE
- Simple, warm, spoken Hindi in Devanagari, the way a dadi really talks to a child (तुम/तू, "पता है?", "फिर क्या हुआ?").
  Short sentences. Common words only; no Urdu-heavy or Sanskrit-heavy words a 6-year-old would not know.
- A complete story with a hook in the first line, a clear problem, a clever or kind turn, and a moral. If it is a
  classic (Panchatantra, Jataka, Hitopadesha, folk tale), keep its real plot. Never use real people, gods, religious
  figures, brands or politics. Nothing scary beyond a gentle storybook danger; no blood, no death on screen.
- 11 to 15 lines in total, {words_lo} to {words_hi} Hindi words in total (about {secs} seconds spoken). Every line at
  most 55 characters (it is shown as a caption) — split longer sentences into two lines.
- "who" of a line is "dadi" (she narrates) or the id of a character in that scene: Dadi performs that character's
  voice, and that character's mouth moves. Give about a third of the lines to characters (dialogue makes it alive).
- "tone": a short direction for how Dadi says the line (e.g. "sly, greedy whisper", "deep friendly crocodile voice",
  "excited, quick", "tender and slow").

STAGE (only what exists)
- Scenes: the FIRST scene and the LAST scene are bg "courtyard" (time "night", no cast list: dadi and chintu are
  built in). Between them 1 to 3 story scenes on these sets: {sets}
  time: "day" | "evening" | "night".
- Cast (type must be one of these): {cast}
  Each story scene lists its cast: {{"id": "monkey1", "type": "monkey", "x": 120..960, "on": "ground"|"perch"|"water",
  "face": 1 (looks right) | -1 (looks left), "mood": optional, "prop": optional}}. "perch" = sitting on the tree branch
  (sets with a perch only, and only {perchers}). "water" = in the water (river/pond only, only {swimmers}).
  Keep actors at least 220 apart on the ground. A character who arrives later starts with an "enter"/"fly_in" beat.
  Reuse the same id for the same character in every scene.
- Each line may carry "beats": actions that start at "at" (0..1 = fraction of the way through that line):
  {{"who": id, "do": action, "at": 0.0, ...params}}. Actions: {actions}
  Use beats generously — something should move on almost every line (an enter, a look, a nod, a leap, an emote).
- Each line may carry "cam": {{"mode": "wide"|"mid"|"close", "focus": [ids]}} — change the camera on a new idea:
  wide to establish a place, mid for two talking, close for a big feeling or a reveal. Do not change it every line.
- In the courtyard scenes only these beats exist: chintu "nod", chintu "wow" (gasps), chintu "sleep",
  dadi "look" (looks down at Chintu). The last courtyard scene: one line with "kind": "moral" (the moral, said with
  love, at most 50 characters), and a final soft line after Chintu falls asleep (chintu "sleep" beat on it).

ALSO
- "title_hi": the story's title in Hindi (≤ 22 characters), "title_en": a short English title.
- "moral_hi": the moral, at most 50 characters (same as the moral line, or a tighter version).
- "music": one sentence describing the mood of the score (instruments: santoor, bansuri, soft tabla, strings).
- "hook_hinglish": one short Hinglish line for the Instagram caption (Roman script), "tags": 6 extra hashtags.

Return JSON only:
{{"title_hi": "", "title_en": "", "source": "", "moral_hi": "", "music": "", "hook_hinglish": "", "tags": [],
  "scenes": [{{"bg": "courtyard", "time": "night", "cast": [], "lines": [{{"who": "dadi", "text": "", "tone": "",
  "kind": "line", "cam": {{}}, "beats": []}}]}}, ...]}}"""


def _num(v, lo, hi) -> bool:
    return isinstance(v, (int, float)) and lo <= v <= hi


def check(s: dict) -> list[str]:
    """Every rule the player and the voice rely on. Returns the problems (empty = good)."""
    E: list[str] = []
    cast_types, sets = C.cast(), C.sets()
    sc = s.get("scenes") or []
    if len(sc) < 3 or len(sc) > 5:
        E.append(f"need 3-5 scenes (courtyard, 1-3 story scenes, courtyard); got {len(sc)}")
    if sc and sc[0].get("bg") != "courtyard":
        E.append("the first scene must be bg courtyard")
    if sc and sc[-1].get("bg") != "courtyard":
        E.append("the last scene must be bg courtyard")
    for k in ("title_hi", "moral_hi"):
        if not (s.get(k) or "").strip():
            E.append(f"missing {k}")
    if len(s.get("title_hi") or "") > 26:
        E.append("title_hi is longer than 22 characters")
    n_lines, words, morals = 0, 0, 0
    for i, S in enumerate(sc):
        where = f"scene {i + 1}"
        bg = S.get("bg")
        if bg != "courtyard" and bg not in sets:
            E.append(f"{where}: unknown bg {bg!r}")
        if bg == "courtyard" and 0 < i < len(sc) - 1:
            E.append(f"{where}: courtyard is only the first and last scene")
        if S.get("time", "day") not in ("day", "evening", "night"):
            E.append(f"{where}: time must be day|evening|night")
        ids: dict[str, dict] = {}
        if bg == "courtyard":
            if S.get("cast"):
                E.append(f"{where}: the courtyard has no cast list (dadi and chintu are built in)")
        else:
            if not S.get("cast"):
                E.append(f"{where}: a story scene needs a cast")
            for c in S.get("cast") or []:
                cid, ty, on = c.get("id"), c.get("type"), c.get("on", "ground")
                if not cid or not re.fullmatch(r"[a-z][a-z0-9_]{0,20}", str(cid)) or cid in ("dadi", "chintu"):
                    E.append(f"{where}: bad cast id {cid!r} (lowercase, not dadi/chintu)")
                    continue
                if cid in ids:
                    E.append(f"{where}: duplicate cast id {cid}")
                ids[cid] = c
                if ty not in cast_types:
                    E.append(f"{where}: {cid} has unknown type {ty!r}")
                if on not in ("ground", "perch", "water"):
                    E.append(f"{where}: {cid} on must be ground|perch|water")
                if on == "water" and (bg not in C.WATER_SETS or ty not in C.SWIMMERS):
                    E.append(f"{where}: {cid} ({ty}) cannot be in water on {bg} (water: {sorted(C.SWIMMERS)} on river/pond)")
                if on == "perch" and (bg not in C.PERCH_SETS or ty not in C.PERCHERS):
                    E.append(f"{where}: {cid} ({ty}) cannot perch on {bg}")
                if ty in C.SWIMMERS and on != "water":
                    E.append(f"{where}: {cid} ({ty}) must be on water")
                if on != "perch" and not _num(c.get("x"), 100, 980):
                    E.append(f"{where}: {cid} needs x in 120..960")
                if c.get("face", 1) not in (1, -1):
                    E.append(f"{where}: {cid} face must be 1 or -1")
                if c.get("mood") and c["mood"] not in C.MOODS:
                    E.append(f"{where}: {cid} mood {c['mood']!r} unknown")
                if c.get("prop") and c["prop"] not in C.PROPS:
                    E.append(f"{where}: {cid} prop {c['prop']!r} unknown")
        lines = S.get("lines") or []
        if not lines:
            E.append(f"{where}: no lines")
        for j, L in enumerate(lines):
            lw = f"{where} line {j + 1}"
            n_lines += 1
            text, who = (L.get("text") or "").strip(), L.get("who")
            words += len(text.split())
            if not text:
                E.append(f"{lw}: empty text")
            if len(text) > 62:
                E.append(f"{lw}: {len(text)} characters (max 55) — split it: {text}")
            if re.search(r"[A-Za-z]", text):
                E.append(f"{lw}: write the line in Devanagari only: {text}")
            if who != "dadi" and who not in ids:
                E.append(f"{lw}: who {who!r} is not dadi or a cast id of this scene")
            if L.get("kind") == "moral":
                morals += 1
                if bg != "courtyard" or i != len(sc) - 1:
                    E.append(f"{lw}: the moral line belongs in the last courtyard scene")
            cam = L.get("cam") or {}
            if bg == "courtyard":
                L.pop("cam", None)                     # the courtyard has its own slow push-in
                cam = {}
            if cam:
                if cam.get("mode") not in ("wide", "mid", "close"):
                    E.append(f"{lw}: cam mode must be wide|mid|close")
                for f in cam.get("focus") or []:
                    if f not in ids:
                        E.append(f"{lw}: cam focus {f!r} not in this scene's cast")
            for b in L.get("beats") or []:
                d, bw = b.get("do"), b.get("who")
                if bg == "courtyard":
                    if d not in C.COURTYARD_ACTIONS.get(bw, set()):
                        E.append(f"{lw}: in the courtyard only chintu nod|wow|sleep and dadi look exist (got {bw} {d})")
                    continue
                if bw not in ids:
                    E.append(f"{lw}: beat who {bw!r} not in this scene's cast")
                    continue
                if d not in C.ACTIONS:
                    E.append(f"{lw}: unknown action {d!r}")
                    continue
                if not _num(b.get("at", 0), 0, 1):
                    E.append(f"{lw}: beat at must be 0..1")
                ty = ids[bw].get("type")
                if d in ("fly", "fly_in") and C.cast().get(ty) != "bird":
                    E.append(f"{lw}: only birds fly ({bw} is a {ty})")
                if d == "dive" and bg not in C.WATER_SETS:
                    E.append(f"{lw}: dive needs water (river/pond)")
                if d == "swim" and ty not in C.SWIMMERS:
                    E.append(f"{lw}: only water animals swim")
                if d in ("enter", "fly_in") and b.get("from", "left") not in ("left", "right"):
                    E.append(f"{lw}: enter from must be left|right")
                if d == "exit" and b.get("to") not in ("left", "right"):
                    E.append(f"{lw}: exit to must be left|right")
                if d in ("walk", "run", "swim", "leap", "fly") and b.get("on") != "perch" and not _num(b.get("to"), 60, 1020):
                    E.append(f"{lw}: {d} needs to (x 120..960)")
                if d in ("enter", "fly_in") and not _num(b.get("to", ids[bw].get("x", 540)), 60, 1020):
                    E.append(f"{lw}: {d} needs to (x 120..960)")
                if b.get("on") == "perch" and (bg not in C.PERCH_SETS or ty not in C.PERCHERS):
                    E.append(f"{lw}: {bw} cannot go on a perch here")
                if b.get("on") == "water" and ty not in C.SWIMMERS:
                    E.append(f"{lw}: {bw} cannot go into water")
                if d == "mood" and b.get("mood") not in C.MOODS:
                    E.append(f"{lw}: mood must be one of {sorted(C.MOODS)}")
                if d == "emote" and b.get("emote") not in C.EMOTES:
                    E.append(f"{lw}: emote must be one of {sorted(C.EMOTES)}")
                if d == "hold" and b.get("prop") not in C.PROPS:
                    E.append(f"{lw}: prop must be one of {sorted(C.PROPS)}")
                if d == "look" and b.get("at") not in ids:
                    E.append(f"{lw}: look at must be a cast id")
                if d == "ride" and b.get("on_who") not in ids:
                    E.append(f"{lw}: ride needs on_who (a cast id)")
    if not 10 <= n_lines <= 18:
        E.append(f"{n_lines} lines in total; write 11-15")
    if not 90 <= words <= 230:
        E.append(f"{words} words in total; write 120-190")
    if morals != 1:
        E.append(f"exactly one line must have kind 'moral' (found {morals})")
    return E


def write(prompt: str, secs: int = 65) -> dict:
    words = int(secs * 1.9)            # Dadi's measured pace is ~1.9 Hindi words a second
    p = BRIEF.format(prompt=prompt, words_lo=words - 25, words_hi=words + 20, secs=secs,
                     sets=json.dumps(C.sets(), ensure_ascii=False), cast=", ".join(C.cast()),
                     perchers=", ".join(sorted(C.PERCHERS)), swimmers=", ".join(sorted(C.SWIMMERS)),
                     actions=json.dumps(C.ACTIONS, ensure_ascii=False))
    s = llm.ask_json(p, model=PRO, temperature=0.8, what="story")
    for rnd in range(3):
        errs = check(s)
        if not errs:
            return s
        log.info("  [story] round %d: %d problems — %s", rnd + 1, len(errs), "; ".join(errs[:4]))
        try:
            s = llm.ask_json(p + "\n\nYOUR DRAFT:\n" + json.dumps(s, ensure_ascii=False) +
                             "\n\nIT BREAKS THESE RULES — return the whole story JSON again with every one fixed and "
                             "nothing else changed. Valid JSON only: escape any double quote inside a text.\n- " +
                             "\n- ".join(errs), model=PRO, temperature=0.3 + 0.2 * rnd, what="story-fix")
        except RuntimeError as exc:                      # an unreadable answer: keep the last good draft, try again
            log.warning("  [story] fix round %d unreadable (%s) — keeping the draft", rnd + 1, str(exc)[:80])
    prune(s)
    errs = check(s)
    if errs:
        raise RuntimeError("story still breaks the rules: " + "; ".join(errs[:6]))
    return s


def prune(s: dict) -> None:
    """Last resort after the repair rounds: drop single beats / cameras that still break a rule (one wrong glance
    must not sink a whole story). Lines, cast and scenes are never dropped."""
    for i, S in enumerate(s.get("scenes") or []):
        for L in S.get("lines") or []:
            for key in ("beats", "cam"):
                if key == "beats":
                    keep = []
                    for b in L.get("beats") or []:
                        L2 = {**L, "beats": [b], "cam": {}}
                        probe = {**s, "scenes": [{**x} for x in s["scenes"]]}
                        probe["scenes"][i] = {**S, "lines": [L2]}
                        if not [e for e in check(probe) if "line 1:" in e and f"scene {i + 1} " in e]:
                            keep.append(b)
                    L["beats"] = keep
                elif L.get("cam"):
                    probe = {**s, "scenes": [{**x} for x in s["scenes"]]}
                    probe["scenes"][i] = {**S, "lines": [{**L, "beats": []}]}
                    if [e for e in check(probe) if "line 1:" in e and f"scene {i + 1} " in e]:
                        L.pop("cam")


IDEAS = """Suggest {n} different Hindi bedtime stories for "दादी की कहानी" reels (about 60 seconds each). Mix classic
Panchatantra / Jataka / Hitopadesha / Indian folk tales with a few new original ones. Each must be tellable with only
these characters: {cast}; and these places: {sets}. No real people, gods, religious figures or politics.
Do NOT repeat any of these (already made): {done}.
Return JSON: {{"ideas": [{{"prompt": "one paragraph: the tale, its characters (from the list), places, the moral"}}]}}"""


def ideas(n: int, done: list[str]) -> list[str]:
    r = llm.ask_json(IDEAS.format(n=n, cast=", ".join(C.cast()), sets=", ".join(C.sets()),
                                  done="; ".join(done) or "none"), model=PRO, temperature=1.0, what="ideas", expect="ideas")
    return [i["prompt"] if isinstance(i, dict) else str(i) for i in r["ideas"]][:n]
