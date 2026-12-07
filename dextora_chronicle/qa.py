"""Frame QA before the final render, on the project itself (cheap snapshots, no video yet).

Snapshots come from showtime (the studio's renderer) in small chunks with a hard, tree-killing timeout — a stalled
headless browser costs one chunk, not the run. A vision pass reviews each beat's 3-frame sheet against its narration. Repairs:
a wrong / poor picture → the next licensed candidate (or AI b-roll for a generic shot, or a name card for a person);
text that does not fit → shortened on-screen text. Two rounds; what is left goes to NEEDS_REVIEW.md."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dextora_studio import st

from . import config, llm, media

log = logging.getLogger("chronicle")

REVIEW = """You review frames of ONE shot of a Hindi news documentary (light editorial canvas, framed real photos,
English on-screen text). The frames are sampled across the shot, left to right, top to bottom.
Narration over this shot (Hindi): {hi}
What the shot is meant to show: {what}
Check ONLY for real defects a viewer would notice:
- "picture": the photo clearly does not fit the narration/intent (wrong place, unrelated subject), is a
  poster/screenshot/document with lots of text, a photo of a phone or computer screen, has a large watermark, is very
  blurry, is graphic (bodies, carcasses, blood), or is an undignified photo of a person; or a shot tagged
  "AI-GENERATED VISUAL" shows anyone resembling a real public figure, or flags, banners or a political rally;
- "text": on-screen text is cut off, overflows its card, overlaps other text or the photo, or is unreadable;
- "layout": broken frame (empty canvas when a picture was expected, element off-screen, error bar).
A name card with an initials circle instead of a photo is intended (no licensed photo exists) — not a defect.
Elements ANIMATE IN: numbers count up from 0, bars grow, text fades and slides in. Early frames therefore show
smaller numbers or half-drawn elements — that is intended. Judge numbers and completeness on the LAST frame only.
Return {{"ok": true/false, "problems": [{{"kind": "picture"|"text"|"layout", "detail": "..."}}]}}"""

SHORTEN = """This on-screen element of a documentary does not fit: {problem}
Rewrite its English text fields shorter (keep meaning, same facts, Title Case for titles, CAPS fine for labels).
Element JSON: {visual}
Return the same JSON object with only text fields shortened."""


def _what(v: dict) -> str:
    t = v.get("type")
    if t in ("photo", "fullbleed", "broll"):
        return f"{t}: {v.get('need') or v.get('shot') or v.get('person') or ''} chip='{v.get('chip', '')}'"
    return json.dumps({k: v[k] for k in v if k not in ("img", "focus", "queries")}, ensure_ascii=False)[:400]


def _newest(d: Path) -> float:
    """mtime of the most recently written file under d (0 if none) — the render's heartbeat."""
    import os
    best = 0.0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                best = max(best, os.path.getmtime(os.path.join(root, f)))
            except OSError:
                pass
    return best


def render_activity(out_dir: Path) -> float:
    """Latest sign of life of a showtime render writing next to out_dir: any *.work folder (showtime picks
    picture.work, picture-2.work, … when one already exists) or showtime's own progress log."""
    best = max((_newest(d) for d in out_dir.glob("*.work")), default=0.0)
    prog = Path.home() / ".showtime" / "logs" / "progress.jsonl"
    return max(best, prog.stat().st_mtime if prog.exists() else 0.0)


def st_run(args: list[str], timeout: int, watch=None, stall: int = 600) -> bool:
    """showtime with a hard timeout that kills the whole tree (cmd → python → node → chrome) — subprocess.run's
    timeout only kills cmd.exe on Windows and then waits forever on the grandchildren's pipes. With `watch`
    (a function returning the time of the latest activity), it is also killed when there has been no activity
    for `stall` seconds (a frozen render)."""
    import os
    import subprocess
    import time
    p = subprocess.Popen([st._bin(), *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "NO_COLOR": "1", "SHOWTIME_AUTO_INSTALL": "1"})
    t0 = last = time.time()
    while True:
        try:
            return p.wait(timeout=30) == 0
        except subprocess.TimeoutExpired:
            pass
        now = time.time()
        if watch is not None:
            last = max(last, watch())
        why = (f"no progress for {stall}s" if watch is not None and now - last > stall
               else f"over {timeout}s" if now - t0 > timeout else "")
        if why:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            log.warning("  [showtime] %s stalled (%s) — killed", args[0], why)
            return False


def sheets(project: Path, timeline: dict, dest: Path, chunk: int = 40) -> dict[str, Path]:
    """3 frames per beat (just after the cut, middle, just before the next cut) → one sheet per beat."""
    from PIL import Image
    raw = dest / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    per: dict[str, list[float]] = {}
    for ln in timeline["lines"]:
        s0, s1 = ln["slot"]["start"], ln["slot"]["end"]
        per[ln["id"]] = [round(s0 + 0.45, 2), round((s0 + s1) / 2, 2), round(max(s0 + 0.5, s1 - 0.35), 2)]
    want = sorted({t for ts in per.values() for t in ts})
    have = lambda: {round(float(p.stem[1:-1]), 2) for p in raw.glob("t*.jpg")}
    todo = [t for t in want if t not in have()]
    for i in range(0, len(todo), chunk):
        part = todo[i:i + chunk]
        for attempt in range(2):
            st_run(["snap", str(project), "--at", ",".join(f"{t:.2f}" for t in part), "-o", str(raw),
                    "--format", "jpg", "--width", "960"], timeout=300)
            part = [t for t in part if t not in have()]
            if not part:
                break
    files = {round(float(p.stem[1:-1]), 2): p for p in raw.glob("t*.jpg")}
    out = {}
    for bid, ts in per.items():
        imgs = [files[t] for t in ts if t in files]
        if not imgs:
            continue
        w, h = 640, 360
        sheet = Image.new("RGB", (w * len(imgs), h))
        for k, f in enumerate(imgs):
            sheet.paste(Image.open(f).convert("RGB").resize((w, h)), (k * w, 0))
        p = dest / f"{bid}.jpg"
        sheet.save(p, quality=85)
        out[bid] = p
    log.info("  [qa] %d/%d frames captured, %d sheets", len(set(want) & set(files)), len(want), len(out))
    return out


def review(project: Path, timeline: dict, beats: list[dict], dest: Path) -> dict[str, list[dict]]:
    sheets_by_beat = sheets(project, timeline, dest)
    by_id = {b["id"]: b for b in beats}

    def one(item):
        bid, sheet = item
        b = by_id.get(bid)
        if not b or b["visual"].get("type") == "endcard":
            return bid, []
        def look():
            r = llm.ask_json(REVIEW.format(hi=b["hi"], what=_what(b["visual"])), model=config.FLASH,
                             temperature=0.0, images=[sheet.read_bytes()], what="frame-qa")
            return [] if r.get("ok") else [p for p in r.get("problems", []) if isinstance(p, dict)]
        try:
            found = look()
            if found and not look():          # the judge is not perfectly consistent: a defect needs two votes
                found = []
        except Exception as exc:
            log.warning("  [qa] %s review failed: %s", bid, exc)
            return bid, None                  # NOT "no problems": unreviewed (retried below)
        return bid, found
    with ThreadPoolExecutor(8) as ex:
        found = dict(ex.map(one, sheets_by_beat.items()))
    for bid in [k for k, v in found.items() if v is None]:   # fail closed: one more try, then report it
        found[bid] = one((bid, sheets_by_beat[bid]))[1]
        if found[bid] is None:
            found[bid] = [{"kind": "unreviewed", "detail": "frame QA could not run for this scene"}]
    missing = [b["id"] for b in beats if b["id"] not in sheets_by_beat and b["visual"].get("type") != "endcard"]
    for bid in missing:                                       # a scene with no snapshot was never seen
        found[bid] = [{"kind": "unreviewed", "detail": "no snapshot of this scene could be taken"}]
    return {k: v for k, v in found.items() if v}


def repair(problems: dict[str, list[dict]], beats: list[dict], project: Path, cache: Path) -> int:
    """Fix what can be fixed in the beat data. Returns the number of beats changed."""
    known = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    used: dict[str, int] = {}
    for m in known.values():
        if m and m.get("kind") == "real":
            used[m["title"]] = used.get(m["title"], 0) + 1
    changed = 0
    for b in beats:
        probs = problems.get(b["id"])
        if not probs:
            continue
        v = b["visual"]
        kinds = {p.get("kind") for p in probs} - {"unreviewed"}   # not seen ≠ broken: reviewed again next round
        if not kinds:
            continue
        if "layout" in kinds and v.get("img") and v.get("type") in ("photo", "fullbleed", "broll"):
            kinds.add("picture")                 # a "glitched" photo scene is the picture itself (e.g. a collage)
        detail = "; ".join(p.get("detail", "") for p in probs)
        b["_strikes"] = b.get("_strikes", 0) + 1
        if b["_strikes"] >= 2:
            # Second strike: a layout that cannot fail — a name card for a person, otherwise a headline card built
            # from the beat's own line (text fitted by the recipe). QA therefore always converges.
            name = v.get("person") or (v.get("name") if v.get("type") == "person" else "")
            b["visual"] = ({"type": "person", "name": name, "role": v.get("role", "")} if name
                           else media.headline_card(b))
            log.info("  [qa] %s → safe %s after a second failure (%s)", b["id"], b["visual"]["type"], detail[:80])
            changed += 1
            continue
        if "picture" in kinds and v.get("img"):
            key = f"{b['id']}r{b.get('_swaps', 0) + 1}"
            rec = None
            if v.get("type") in ("photo", "fullbleed") and not v.get("ai"):
                rec = media.pick_real(b, (v.get("need") or "") + f" (NOT like the rejected one: {detail[:120]})",
                                      v.get("queries") or [v.get("need", "")], v.get("person", ""),
                                      project / "media" / "cand" / key, used)
            if rec is None and not v.get("person") and v.get("type") != "person":
                rec = media.ai_image(v.get("need") or v.get("shot") or "", project / "media" / "ai" / f"{key}.jpg")
            if rec:
                import shutil
                shutil.copy(rec["file"], project / "media" / f"{key}.jpg")
                known[key] = rec
                v.update({"img": key, "focus": rec.get("focus", [0.5, 0.45]), "ai": rec["kind"] == "ai"})
                if v["ai"]:
                    v["type"] = "fullbleed"
            elif v.get("type") == "person":
                v.pop("img", None)                       # → initials card, never a fake face
            elif v.get("person"):
                b["visual"] = {"type": "person", "name": v["person"], "role": v.get("role", "")}
            b["_swaps"] = b.get("_swaps", 0) + 1
            changed += 1
        if kinds & {"text", "layout"}:
            try:
                slim = {k: x for k, x in v.items() if k not in ("img", "focus", "ai", "queries")}
                new = llm.ask_json(SHORTEN.format(problem=detail[:400], visual=json.dumps(slim, ensure_ascii=False)),
                                   model=config.FLASH, temperature=0.2, what="shorten")
                if isinstance(new, dict) and new.get("type", v.get("type")) == v.get("type"):
                    for k, x in new.items():
                        if k in v and isinstance(x, (str, list)) and k not in ("img", "type", "places", "items"):
                            v[k] = x
                    changed += 1
            except Exception as exc:
                log.warning("  [qa] shorten failed for %s: %s", b["id"], exc)
    cache.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    return changed
