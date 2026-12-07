"""Pictures for every beat.

Real people, places and projects → real photos from Wikimedia Commons under a licence that allows reuse
(CC0 / public domain / CC BY / CC BY-SA / GODL-India — PIB and state-government photos are GODL). Each pick is
checked by a vision model against the beat; the author and licence go to credits.json.
Generic mood shots (mountains, a file on a desk, a crowd from behind) may be AI-generated — never a real,
identifiable person, never text — and are disclosed as AI imagery in the description.
A beat about a named person with no usable real photo falls back to a text card; we never fake a likeness."""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import threading
from pathlib import Path

import requests

from . import config, llm

log = logging.getLogger("chronicle")
API = "https://commons.wikimedia.org/w/api.php"
_lock = threading.Lock()
_session = requests.Session()
_session.headers.update(llm.UA)
_gate = threading.Lock()
_last = [0.0]
GAP = 0.5                         # Wikimedia's bot policy: be gentle — one request at a time, ~2 per second


def _get(url: str, **kw) -> requests.Response:
    """Every Commons request goes through here: serialised, spaced, and backed off on 429/5xx."""
    import time
    for attempt in range(6):
        with _gate:
            wait = _last[0] + GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            r = _session.get(url, timeout=60, **kw)
            _last[0] = time.time()
        if r.status_code not in (429, 500, 502, 503, 504):
            return r
        pause = float(r.headers.get("Retry-After") or 0) or min(60, 5 * 2 ** attempt)
        log.info("  [commons] %s — waiting %.0fs", r.status_code, pause)
        time.sleep(pause)
    return r


def _licence_ok(name: str) -> bool:
    n = (name or "").lower()
    return any(n.startswith(p) for p in config.OK_LICENCES) and "nc" not in n.split() and "-nc" not in n


def _clean(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def commons_search(query: str, limit: int = 12) -> list[dict]:
    try:
        r = _get(API, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": 6, "gsrlimit": limit, "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 960})
        pages = r.json().get("query", {}).get("pages", {})
    except Exception as exc:
        log.warning("  [commons] %r failed: %s", query, exc)
        return []
    out = []
    for p in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        ii = (p.get("imageinfo") or [{}])[0]
        m = ii.get("extmetadata", {})
        lic = _clean(m.get("LicenseShortName", {}).get("value", ""))
        if not _licence_ok(lic) or ii.get("mime") not in ("image/jpeg", "image/png", "image/webp", "image/tiff"):
            continue
        if min(ii.get("width", 0), ii.get("height", 0)) < 360 or ii.get("width", 0) < 700:
            continue
        out.append({
            "title": p["title"].replace("File:", ""), "page": ii.get("descriptionurl", ""),
            "url": ii.get("thumburl") or ii.get("url"), "w": ii.get("width"), "h": ii.get("height"),
            "big": (ii.get("url") if ii.get("width", 0) <= 1920 and ii.get("mime") != "image/tiff"
                    else ii.get("thumburl", "").replace("/960px-", "/1920px-")),
            "licence": lic, "licence_url": _clean(m.get("LicenseUrl", {}).get("value", "")),
            "author": _clean(m.get("Artist", {}).get("value", ""))[:120] or "Unknown",
            "desc": _clean(m.get("ImageDescription", {}).get("value", ""))[:300],
            "date": _clean(m.get("DateTimeOriginal", {}).get("value", ""))[:40],
        })
    return out


def commons_count(query: str) -> int:
    return len(commons_search(query, limit=40))


def _download(url: str, dest: Path) -> Path | None:
    if dest.exists():
        return dest
    try:
        r = _get(url)
        r.raise_for_status()
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        im.save(dest, "JPEG", quality=92)
        return dest
    except Exception as exc:
        log.warning("  [commons] download failed %s: %s", url[:80], exc)
        return None


PICK = """You are the picture editor of a serious Hindi news documentary. Choose the best REAL photo for this beat.
Narration (Hindi): {hi}
What the picture must show: {need}
{person_rule}
Candidates are numbered 0..{n} in the order of the images; their Commons titles/descriptions:
{meta}

Reject a candidate if: it does not show what is needed; it is a document scan, map, logo, poster, collage or
screenshot (unless that is what is needed); it carries large text or a watermark; it is blurry or tiny; it is
undignified or mocking towards any person; it is graphic (dead bodies, animal carcasses, blood, injuries); it is a
phone/app/computer screenshot; it is garishly over-saturated or badly processed. Prefer dignified, well-lit,
editorial photos.
Return {{"pick": index or -1, "why": "...", "focus": [x, y]}} where focus is the subject's centre as fractions
(0..1) of the picked image's width and height."""


def pick_real(beat: dict, need: str, queries: list[str], person: str, dest_dir: Path, used: dict[str, int]) -> dict | None:
    """Search Commons with each query until a vision-approved photo is found. Returns a media record."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    seen, cands = set(), []
    for q in queries:
        for c in commons_search(q):
            if c["title"] not in seen:
                seen.add(c["title"])
                cands.append(c)
        if len(cands) >= 8:
            break
    # a fresh photo first; a photo already in the film only if nothing else fits, and never more than twice
    fresh = [c for c in cands if not used.get(c["title"])] or [c for c in cands if used.get(c["title"], 0) < 2]
    fresh = fresh[:6]
    files, keep = [], []
    for c in fresh:
        f = _download(c["url"], dest_dir / (hashlib.md5(c["url"].encode()).hexdigest()[:12] + ".jpg"))
        if f:
            files.append(f)
            keep.append(c)
    if not files:
        return None
    meta = "\n".join(f"{i}: {c['title']} — {c['desc'][:160]}" for i, c in enumerate(keep))
    rule = (f"The photo must show {person} as its clear MAIN subject — trust the Commons title/description for who is "
            f"in it. Reject group photos where {person} is not the obvious focus, and any photo centred on another "
            f"well-known person (e.g. a foreign leader meeting {person}): viewers would take that person for "
            f"{person}." if person else "")
    try:
        ans = llm.ask_json(PICK.format(hi=beat.get("hi", ""), need=need, person_rule=rule, n=len(keep) - 1,
                                       meta=meta), model=config.FLASH, temperature=0.1,
                           images=[llm.jpeg(f, 640) for f in files], what="photo-pick")
    except Exception as exc:
        log.warning("  [photo] pick failed: %s", exc)
        return None
    i = ans.get("pick", -1)
    if not isinstance(i, int) or not 0 <= i < len(keep):
        return None
    c = keep[i]
    with _lock:
        used[c["title"]] = used.get(c["title"], 0) + 1
    big = _download(c["big"], dest_dir / (hashlib.md5(c["big"].encode()).hexdigest()[:12] + "_big.jpg"))
    if big:                                     # the 960 px preview was for choosing; the film gets ≤1920 px
        files[i] = big
    fx, fy = (ans.get("focus") or [0.5, 0.4])[:2]
    return {"kind": "real", "file": str(files[i]), "title": c["title"], "page": c["page"], "author": c["author"],
            "licence": c["licence"], "licence_url": c["licence_url"],
            "focus": [min(max(float(fx), 0.1), 0.9), min(max(float(fy), 0.1), 0.9)]}


AI_STYLE = ("Photorealistic documentary photograph, natural light, shot on a full-frame camera, 35mm lens, muted "
            "cinematic colour, shallow depth of field, Uttarakhand / north India setting. No text, no letters, no "
            "signs, no logos, no watermark. No identifiable real person, no politicians, no celebrities; any people "
            "are small, from behind, or out of focus. No political rally, no flags, banners, placards or party colours and "
            "symbols, no protest, no uniforms of a real organisation.")

AI_CHECK = """This AI-generated image will be used as generic b-roll in a news documentary. Shot asked for: {shot}
Answer JSON {{"ok": true/false, "problem": "..."}}. Not ok if: it contains readable text, letters, signs or logos;
a face that is large and identifiable; ANY person who resembles a well-known Indian public figure (e.g. an elderly
man with a white beard and glasses in a kurta, like the Prime Minister; a chief minister; a film star); flags,
banners, placards, party colours or symbols, a political rally or protest; obvious
AI defects (bad hands, melted objects); it is a collage, grid, split-screen, multi-panel or "time-lapse" montage,
or shows borders, frames or repeated copies of the scene (one single photograph only); it does not match the shot;
it is not photographic."""


GENERIC = """A documentary needs a picture for: "{shot}"
We may only use an AI-generated image if the picture is GENERIC: weather, landscapes, mountains, rivers, roads,
generic construction, generic crowds from behind, objects on a desk, a generic village or town street.
It is NOT generic (answer false) if it must show: a specific named or real person (a politician, an official, an
activist), an organisation or party or its members, a specific real monument, memorial, temple, building or
institution (e.g. Kedarnath temple, Rampur Tiraha memorial, the Supreme Court, a state assembly), or a specific
real event (a named rally, protest, ceremony, inauguration, meeting) — and ANY political rally, protest,
demonstration, march with flags or banners, or election scene, named or not (in a political film an invented
rally reads as a real one).
Return {{"generic": true/false, "shot": "the same shot rewritten as a generic description with NO names of people,
parties, organisations or specific buildings"}}"""


def generic_shot(shot: str) -> str | None:
    """The shot rewritten without names if an AI picture is acceptable for it; None if it must be a real photo."""
    try:
        r = llm.ask_json(GENERIC.format(shot=shot), model=config.FLASH, temperature=0.0, what="generic-check")
    except Exception:
        return None
    return (r.get("shot") or None) if r.get("generic") else None


def ai_image(shot: str, dest: Path, tries: int = 3) -> dict | None:
    if dest.exists():
        return {"kind": "ai", "file": str(dest), "prompt": shot, "focus": [0.5, 0.5]}
    generic = generic_shot(shot)
    if not generic:
        log.info("  [ai] refused (specific real subject): %s", shot[:80])
        return None
    shot = generic
    from utils.image_gen import generate_image_png
    problem = ""
    for _ in range(tries):
        try:
            prompt = f"{shot}. {AI_STYLE}" + (f" Avoid: {problem}." if problem else "")
            png = generate_image_png(llm.client(), config.IMAGE_MODEL, prompt, "16:9")
            chk = llm.ask_json(AI_CHECK.format(shot=shot), model=config.FLASH, temperature=0.0,
                               images=[png], what="ai-check")
            if chk.get("ok"):
                dest.parent.mkdir(parents=True, exist_ok=True)
                from PIL import Image
                import io
                Image.open(io.BytesIO(png)).convert("RGB").save(dest, "JPEG", quality=93)
                return {"kind": "ai", "file": str(dest), "prompt": shot, "focus": [0.5, 0.5]}
            problem = chk.get("problem", "")
            log.info("  [ai] rejected (%s) — retry", problem[:80])
        except Exception as exc:
            log.warning("  [ai] generation failed: %s", str(exc)[:120])
    return None


def _person(beat: dict, side: dict, key: str, mdir: Path, used: dict[str, int]) -> dict | None:
    name = side.get("name") or side.get("person") or ""
    if not name:
        return None
    if side.get("person") is False:                    # a pair of THINGS: a generic photo search, no likeness rule
        return pick_real(beat, f"{name} — {side.get('role', '')}", side.get("queries") or [name], "",
                         mdir / "cand" / key, used)
    queries = list(dict.fromkeys([*(side.get("queries") or []), name, f"{name} portrait"]))[:4]
    return pick_real(beat, f"a dignified photo of {name}" + (f" ({side.get('role')})" if side.get("role") else ""),
                     queries, name, mdir / "cand" / key, used)


def resolve(beats: list[dict], project: Path, cache: Path) -> dict[str, dict]:
    """Give every picture beat a photo (visual.img keys → project/media/<key>.jpg). Mutates the beats: a photo
    beat about a person with no licensed photo becomes a name card; a generic shot with no photo becomes AI b-roll.
    Returns {key: media record} (also cached in `cache`, so a rerun re-uses every pick)."""
    import shutil
    from concurrent.futures import ThreadPoolExecutor
    mdir = project / "media"
    mdir.mkdir(parents=True, exist_ok=True)
    known: dict[str, dict] = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    used: dict[str, int] = {}
    for m in known.values():
        if m and m.get("kind") == "real":
            used[m["title"]] = used.get(m["title"], 0) + 1

    def place(key: str, rec: dict | None) -> dict | None:
        if rec:
            shutil.copy(rec["file"], mdir / f"{key}.jpg")      # always: the beat at this id may have changed
        return rec

    def ck(spec: dict) -> str:
        """Cache key = what the shot asks for (so a rewritten script re-uses only the picks that still fit)."""
        keep = {k: spec.get(k) for k in ("type", "need", "queries", "person", "shot", "name", "role")}
        return hashlib.md5(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

    def one(b: dict):
        v, key = b["visual"], b["id"]
        t = v.get("type")
        out = {}                                                # image key → (cache key, record)
        if t in ("photo", "fullbleed"):
            c = ck(v)
            rec = known.get(c)
            if c not in known:
                if v.get("person"):
                    rec = _person(b, {"name": v["person"], "queries": v.get("queries")}, key, mdir, used)
                else:
                    rec = pick_real(b, v.get("need", ""), v.get("queries") or [v.get("need", "")], "",
                                    mdir / "cand" / key, used)
                    if rec is None and v.get("need"):
                        rec = ai_image(v["need"], mdir / "ai" / f"{c}.jpg")
            out[key] = (c, rec)
        elif t == "broll":
            c = ck(v)
            out[key] = (c, known.get(c) or ai_image(v.get("shot", ""), mdir / "ai" / f"{c}.jpg"))
        elif t == "person":
            c = ck(v)
            out[key] = (c, known[c] if c in known else _person(b, v, key, mdir, used))
        elif t == "pair":
            for side, sk in (("left", f"{key}_l"), ("right", f"{key}_r")):
                sv = dict(v.get(side) or {}, type="pair-side")
                c = ck(sv)
                out[sk] = (c, known[c] if c in known else _person(b, v.get(side) or {}, sk, mdir, used))
        return b, {k: rec for k, (c, rec) in out.items()}, {c: rec for c, rec in out.values()}

    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(one, beats))
    for b, out, fresh in results:
        v, key = b["visual"], b["id"]
        known.update(fresh)
        for k, rec in out.items():
            place(k, rec)
        t = v.get("type")
        if t in ("photo", "fullbleed", "broll"):
            rec = out.get(key)
            if rec:
                v["img"], v["focus"], v["ai"] = key, rec.get("focus", [0.5, 0.45]), rec["kind"] == "ai"
                if v["ai"] and t == "photo":
                    v["type"] = "fullbleed"                 # AI shots are always the dark, labelled full-bleed
            elif v.get("person"):
                b["visual"] = {"type": "person", "name": v["person"], "role": v.get("role", "")}
            else:
                b["fallback"] = "no picture found"          # becomes a headline card below
        elif t == "person" and out.get(key):
            v["img"], v["focus"] = key, out[key].get("focus", [0.5, 0.35])
        elif t == "pair":
            for side, sk in (("left", f"{key}_l"), ("right", f"{key}_r")):
                if out.get(sk) and isinstance(v.get(side), dict):
                    v[side]["img"], v[side]["focus"] = sk, out[sk].get("focus", [0.5, 0.35])
    for b in beats:
        if b.get("fallback") and b["visual"].get("type") in ("photo", "fullbleed", "broll") and not b["visual"].get("img"):
            b["visual"] = headline_card(b)
    cache.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    return known


HEADLINE = """A beat of a Hindi documentary has no usable picture, so it will show a typographic card instead.
Narration (Hindi): {hi}
Intended picture: {need}
Write the card in ENGLISH: {{"kicker": "2-4 word caps label (a place, year or topic), may be empty",
"title": "3-6 word headline that states what the narration says — no new facts"}}"""


def headline_card(b: dict) -> dict:
    """The stand-in for a picture we could not (or must not) find: a designed card, never an unrelated photo."""
    v = b["visual"]
    try:
        r = llm.ask_json(HEADLINE.format(hi=b.get("hi", ""), need=v.get("need") or v.get("shot") or ""),
                         model=config.FLASH, temperature=0.2, what="headline-card")
        kicker, title = str(r.get("kicker", ""))[:40], str(r.get("title", ""))[:70]
    except Exception:
        kicker, title = "", v.get("chip") or ""
    return {"type": "chapter", "kicker": kicker, "title": title or v.get("chip") or "", "card": True}


def credits(media: dict[str, dict], beats: list[dict], project: Path) -> list[dict]:
    """Credits for the photos actually ON SCREEN: each beat's image file is matched by content to the pick that
    produced it (the cache also holds candidates that were later replaced — those are not credited)."""
    def digest(f) -> str:
        return hashlib.md5(Path(f).read_bytes()).hexdigest()
    by_file = {}
    for r in media.values():
        if isinstance(r, dict) and r.get("kind") == "real" and Path(r.get("file", "")).exists():
            by_file.setdefault(digest(r["file"]), r)
    seen, out = set(), []
    for b in beats:
        v = b["visual"]
        for it in (v, v.get("left") or {}, v.get("right") or {}):
            f = project / "media" / f"{it.get('img')}.jpg"
            if not it.get("img") or not f.exists():
                continue
            r = by_file.get(digest(f))
            if r and r["title"] not in seen:
                seen.add(r["title"])
                out.append({k: r[k] for k in ("title", "author", "licence", "licence_url", "page")})
    return out


def save(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
