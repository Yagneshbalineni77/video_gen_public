"""The upload pack next to the video: description.md (chapters, sources actually cited, photo credits with
licences, music and map credits, AI disclosure), sources.md (every claim used, with its links), thumbnail.jpg.
Uploading itself stays a human step (pipeline/phase5_publisher.py can do it once someone signs off)."""
from __future__ import annotations

import logging
from pathlib import Path

from . import config, llm, media

log = logging.getLogger("chronicle")

BLURB = """Write the YouTube description opening for this Hindi documentary: 2 short paragraphs in Hindi
(Devanagari, natural), then 1 short paragraph in English. Factual, no claims beyond the narration, no hashtags spam
(max 3 hashtags at the end). Title: {title}
Narration: {narration}
Return {{"text": "..."}}"""


def _ts(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def chapters(beats: list[dict], timeline: dict, script: dict) -> list[tuple[float, str]]:
    lines = {l["id"]: l for l in timeline["lines"]}
    titles = {c["n"]: c["title"] for c in script.get("chapters", [])}
    out, seen = [(0.0, titles.get(1, "Intro"))], {1}
    for b in beats:
        ch = b.get("chapter")
        if ch in seen or b["id"] not in lines:
            continue
        seen.add(ch)
        out.append((lines[b["id"]]["slot"]["start"], titles.get(ch, f"Chapter {ch}")))
    return out


def write(out: Path, script: dict, beats: list[dict], dossier: dict, timeline: dict, mediamap: dict,
          project: Path) -> None:
    claims = {c["id"]: c for c in dossier["claims"]}
    srcs = {s["id"]: s for s in dossier["sources"]}
    used_claims = [cid for b in beats for cid in (b.get("claims") or []) if cid in claims]
    used_claims = list(dict.fromkeys(used_claims))
    # The public list leads with government and major-press links; a weak link (blog, forum, social post) is kept
    # only for a claim that has nothing better — a viewer judges the film by its weakest citation.
    from .research import tier
    def best(cid):
        ss = [s for s in claims[cid]["sources"] if s in srcs]
        strong = [s for s in ss if tier(srcs[s]["domain"]) in "AB"]
        return strong or ss
    used_src = sorted(dict.fromkeys(s for cid in used_claims for s in best(cid)),
                      key=lambda s: tier(srcs[s]["domain"]))

    rows = ["# Sources — every factual claim in the film\n"]
    for cid in used_claims:
        c = claims[cid]
        links = ", ".join(f"[{srcs[s]['domain'] or s}]({srcs[s]['url']})" for s in c["sources"] if s in srcs)
        rows.append(f"- **{cid}** ({c['kind']}{', ' + c['said_by'] if c.get('said_by') else ''}) {c['text']} — {links}")
    (out / "sources.md").write_text("\n".join(rows) + "\n", encoding="utf-8")

    narration = " ".join(b["hi"] for b in beats)
    try:
        blurb = llm.ask_json(BLURB.format(title=script.get("title_en"), narration=narration[:6000]),
                             model=config.FLASH, temperature=0.4, what="blurb").get("text", "")
    except Exception:
        blurb = ""
    cr = media.credits(mediamap, beats, project)
    music = ""
    for f in [*out.glob("*credits*.txt"), *out.glob("*.work/**/*credits*"), *project.glob("**/*credits*.txt"),
              *project.glob("**/CREDITS*")]:
        music = f.read_text(encoding="utf-8", errors="ignore").strip()
        break
    d = [f"# {script.get('title_en', '')}", f"{script.get('title_hi', '')}", "", blurb, "",
         "## Chapters", *[f"{_ts(t)} {name}" for t, name in chapters(beats, timeline, script)], "",
         "## Sources", *[f"- {srcs[s]['title'] or srcs[s]['domain']}: {srcs[s]['url']}" for s in used_src if s in srcs], "",
         "## Photo credits (Wikimedia Commons)",
         *[f"- \"{c['title']}\" by {c['author']}, {c['licence']} — {c['page']}" for c in cr], "",
         "## Other credits",
         "- Map outline: Survey of India via DataMeet (CC BY 4.0).",
         *( [f"- Music: {music}"] if music else []),
         "", "## Disclosure",
         "Some generic background visuals are AI-generated; they carry an \"AI-GENERATED VISUAL\" label on screen. "
         "No real person is depicted with AI. Facts are drawn from the public sources listed above.",
         f"\nResearched and produced with {config.CHANNEL}'s research pipeline on {dossier['date']}."]
    (out / "description.md").write_text("\n".join(d) + "\n", encoding="utf-8")
    thumbnail(out, script, beats, project)
    log.info("[publish] description.md, sources.md (%d claims, %d sources), %d photo credits",
             len(used_claims), len(used_src), len(cr))


def thumbnail(out: Path, script: dict, beats: list[dict], project: Path) -> Path:
    """1280×720: the strongest real photo on the left, the headline on a navy panel on the right."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1280, 720
    key = next((b["visual"]["img"] for b in beats if b["visual"].get("type") == "person" and b["visual"].get("img")),
               None) or next((b["visual"]["img"] for b in beats if b["visual"].get("img") and not b["visual"].get("ai")), None)
    im = Image.new("RGB", (W, H), (26, 54, 93))
    if key and (project / "media" / f"{key}.jpg").exists():
        ph = Image.open(project / "media" / f"{key}.jpg").convert("RGB")
        fx, fy = next((b["visual"].get("focus") for b in beats if b["visual"].get("img") == key), None) or [0.5, 0.4]
        tw, th = 700, H
        s = max(tw / ph.width, th / ph.height)
        ph = ph.resize((int(ph.width * s) + 1, int(ph.height * s) + 1))
        x = int(min(max(fx * ph.width - tw / 2, 0), ph.width - tw))
        y = int(min(max(fy * ph.height - th / 2, 0), ph.height - th))
        im.paste(ph.crop((x, y, x + tw, y + th)), (0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((640, 0, W, H), fill=(26, 54, 93))
    d.rectangle((640, 0, 652, H), fill=(196, 150, 64))
    title = script.get("title_en", "")
    f = ImageFont.truetype(str(config.FONTS / "PT_Serif-Web-Bold.ttf"), 70)
    words, lines, cur = title.split(), [], ""
    for w in words:
        if d.textlength(f"{cur} {w}".strip(), font=f) <= 560:
            cur = f"{cur} {w}".strip()
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    y = (H - len(lines[:5]) * 84) // 2
    for ln in lines[:5]:
        d.text((690, y), ln, font=f, fill=(255, 255, 255)); y += 84
    small = ImageFont.truetype(str(config.ROOT / "assets" / "fonts" / "Montserrat-Bold.ttf"), 22)
    d.text((690, H - 60), config.CHANNEL.upper(), font=small, fill=(196, 150, 64))
    p = out / "thumbnail.jpg"
    im.save(p, quality=92)
    return p
