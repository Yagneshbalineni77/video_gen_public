"""Gates on a lesson page before it is rendered — every problem comes back as a sentence the author can act on.

1. load:   the page runs (no script error, every [[mark]] exists, no interactive beat).
2. layout: measured in the live DOM at the start of each beat, after each mark and at its end — text outside the
           frame, in the caption band or under the brand mark, text overlapping text, an empty picture.
3. look:   a vision model sees the settled frame of every beat beside its narration and picture description and
           reports wrong maths/physics, a picture that does not show what is said, and anything broken or unreadable.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

PROBE = """
window.__probe = () => {
  const eff = e => {                       // effective opacity, 0 when hidden
    let o = 1;
    for (let n = e; n && n.id !== 'frame' && n.nodeType === 1; n = n.parentNode) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      const a = n.getAttribute('opacity'); if (a !== null && a !== '') o *= +a;
      o *= +cs.opacity;
    }
    return o;
  };
  const grp = e => { let n = e.parentNode; while (n && n.tagName !== 'g') n = n.parentNode; return n; };
  const texts = [], shapes = [];
  let ux0 = 1600, uy0 = 900, ux1 = 0, uy1 = 0;          // union of everything visible: how much board is used
  for (const e of document.querySelectorAll('#scene text')) {
    const o = eff(e); if (o < .5 || !e.textContent.trim()) continue;
    const r = e.getBoundingClientRect(); if (!r.width) continue;
    texts.push({ e, s: e.textContent.trim().slice(0, 40), x: r.left, y: r.top, w: r.width, h: r.height });
  }
  for (const e of document.querySelectorAll('#scene path, #scene line, #scene circle, #scene rect, #scene image, #scene polygon, #scene ellipse, #scene text')) {
    if (eff(e) < .3) continue;
    const r = e.getBoundingClientRect();
    if (r.width + r.height > 2 && r.right > 0 && r.left < 1600 && r.bottom > 0 && r.top < 900) {
      shapes.push(1);
      ux0 = Math.min(ux0, Math.max(0, r.left)); uy0 = Math.min(uy0, Math.max(0, r.top));
      ux1 = Math.max(ux1, Math.min(1600, r.right)); uy1 = Math.max(uy1, Math.min(900, r.bottom));
    }
  }
  const issues = [];
  for (const t of texts) {
    if (['^', '**', String.fromCharCode(92)].some(k => t.s.includes(k))) issues.push(`text "${t.s}" shows raw notation — write exponents with E('2'), roots with R(), fractions with F(n, d) and × ÷ π as characters inside M()`);
    const r = [Math.round(t.x), Math.round(t.y), Math.round(t.x + t.w), Math.round(t.y + t.h)];
    if (r[0] < 30 || r[2] > 1570 || r[1] < 30) issues.push(`text "${t.s}" is cut by the frame edge (box ${r})`);
    else if (r[3] > 778) issues.push(`text "${t.s}" sits in the caption band (bottom at y=${r[3]}; keep y <= 770)`);
    else if (r[2] > 1330 && r[1] < 85) issues.push(`text "${t.s}" is under the brand mark (top-right corner)`);
  }
  for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
    const a = texts[i], b = texts[j];
    const ga = grp(a.e), gb = grp(b.e);
    if (ga === gb || (ga && gb && (ga.contains(gb) || gb.contains(ga)))) continue;   // parts of one formula
    const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (w > 0 && h > 0 && w * h > .25 * Math.min(a.w * a.h, b.w * b.h))
      issues.push(`text "${a.s}" overlaps text "${b.s}" near (${Math.round(Math.max(a.x, b.x))}, ${Math.round(Math.max(a.y, b.y))})`);
  }
  const used = ux1 > ux0 ? (ux1 - ux0) * (uy1 - uy0) / (1480 * 710) : 0;
  return { issues, n: shapes.length, used, box: [ux0, uy0, ux1, uy1].map(Math.round) };
};
"""

LOOK = """You are the final reviewer of a narrated chalkboard animation lesson for {audience}. The image is the frame
at the END of one beat (everything this beat draws is on screen). The top-right "Dextora" mark and a caption bar at
the bottom are expected.

Beat title: {title}
Narration of this beat: "{narration}"
What the picture is meant to show: {picture}

Report ONLY clear defects a teacher would reject:
- maths/physics shown on screen is wrong (a wrong number, formula, label, unit, angle, direction, scale);
- the picture does not show what the narration explains;
- things piled on top of each other, text crossing lines or other text, cut off, too small to read on a phone;
- stray shapes or labels in odd places, an empty or nearly empty board.
JSON {{"issues": [{{"issue": "...", "severity": "high|low"}}]}} — an empty list when the frame is right."""


def _where(exc, page: Path) -> str:
    """First line of an error, plus the lesson-page line that raised it — 'TypeError … null' alone sent the same bug
    back unfixed four times; the line itself lets the author find it."""
    msg = str(exc)
    head = msg.splitlines()[0][:220] if msg else repr(exc)
    import re
    m = re.search(r"index\.html:(\d+):\d+", msg)
    if m:
        try:
            line = page.read_text().splitlines()[int(m.group(1)) - 1].strip()
            return f"{head} — at this line of your code: `{line[:220]}`"
        except Exception:
            pass
    return head


MIN_USED = 0.30        # a beat's finished picture must span at least this share of the usable board


def _sample_times(timing: dict, end: float) -> list[float]:
    ts = {0.9, max(0.95, end - 0.05)}
    for v in timing["marks"].values():
        ts.add(min(end - 0.05, v + 0.9))
    return sorted(t for t in ts if t <= end)


def check(page: Path, plan: dict, timings: dict, client=None, vision_model: str = "",
          audience: str = "students", shots: Path | None = None) -> tuple[list[str], list[str]]:
    """→ (problems to fix, minor notes). Each problem names its beat."""
    from playwright.sync_api import sync_playwright
    from dextora_board.render import CAPTURE_CSS, DRIVER
    problems, notes, frames = [], [], []
    by_id = {b["id"]: b for b in plan["beats"]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--mute-audio"])
        pg = browser.new_page(viewport={"width": 1600, "height": 900})
        errs: list[str] = []
        pg.on("pageerror", lambda e: errs.append(_where(e, page) + "\n" + (getattr(e, "stack", "") or "")))
        pg.goto(page.resolve().as_uri(), wait_until="load")
        pg.add_style_tag(content=CAPTURE_CSS)
        if errs:
            browser.close()
            return [f"the page script fails to load: {e}" for e in errs[:3]], []
        try:
            pg.evaluate(DRIVER + PROBE)
            beats = pg.evaluate("__board.beats()")
        except Exception as exc:
            browser.close()
            return [f"the page does not start: {_where(exc, page)}"], []
        ids = [b["id"] for b in beats]
        want = [b["id"] for b in plan["beats"]]
        if ids != want:
            problems.append(f"BEATS ids are {ids} but must be exactly {want}, in that order")
        for i, b in enumerate(beats):
            if b["ask"]:
                problems.append(f"beat {b['id']}: uses ask (interaction) — a video beat must not wait for input")
                continue
            try:
                end = float(pg.evaluate(f"__board.begin({i})"))
                if not end == end or end <= 0 or end > 600:          # NaN, or an absurd length
                    problems.append(f"beat {b['id']}: its length comes out as {end} — a tween gets an invalid time "
                                    f"(NaN/undefined start or duration: check every m(), offset and computed time)")
                    continue
            except Exception as exc:
                problems.append(f"beat {b['id']}: run() throws: {_where(exc, page)}")
                continue
            seen = set()
            empty_at_start = False
            last = None
            for t in _sample_times(timings.get(b["id"], {"marks": {}}), end):
                try:
                    pg.evaluate(f"__board.at({t})")
                    r = pg.evaluate("__probe()")
                except Exception as exc:
                    problems.append(f"beat {b['id']}: error at {t:.1f}s: {_where(exc, page)}")
                    break
                last = r
                if t < 1 and r["n"] == 0:
                    empty_at_start = True
                for msg in r["issues"]:
                    if msg not in seen:
                        seen.add(msg)
                        problems.append(f"beat {b['id']} at {t:.1f}s: {msg}")
            if b["id"] not in ("intro", "wrap") and last is not None and last["used"] < MIN_USED:
                problems.append(f"beat {b['id']}: the picture is too small for a phone — at its end it uses only "
                                f"{last['used']:.0%} of the board (box {last['box']}); scale the figure and text up "
                                f"to fill most of x 60..1540, y 60..770")
            if empty_at_start and b["id"] != "intro":
                problems.append(f"beat {b['id']}: the board is empty at 0.9s — show the beat's subject at once")
            if shots is not None:
                shots.mkdir(parents=True, exist_ok=True)
                try:
                    pg.evaluate(f"__board.at({max(0.1, end - 0.3)})")
                    f = shots / f"{i:02d}_{b['id']}.jpg"
                    pg.screenshot(path=str(f), type="jpeg", quality=88)
                    frames.append((b["id"], f))
                except Exception as exc:
                    msg = f"beat {b['id']}: error near its end: {_where(exc, page)}"
                    if msg not in problems:
                        problems.append(msg)
        errs_after = [e for e in errs if "audio" not in e.lower()]
        problems += [f"script error while playing: {e[:240]}" for e in errs_after[:3]]
        browser.close()
    if client is not None and vision_model and frames and not any("fails to load" in p for p in problems):
        from google.genai import types
        for bid, f in frames:
            b = by_id.get(bid)
            if not b:
                continue
            try:
                resp = client.models.generate_content(
                    model=vision_model,
                    contents=[types.Part.from_bytes(data=f.read_bytes(), mime_type="image/jpeg"),
                              LOOK.format(audience=audience, title=b["title"], narration=b["narration"],
                                          picture=b["picture"])],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
                for it in json.loads(resp.text).get("issues", []) or []:
                    (problems if it.get("severity") == "high" else notes).append(f"beat {bid} (seen in its last frame): {it.get('issue')}")
            except Exception as exc:
                log.warning("  [qa] look check skipped for %s (%s)", bid, str(exc)[:120])
    return problems, notes
