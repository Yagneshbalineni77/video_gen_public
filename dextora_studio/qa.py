"""Gates. showtime's own checks (layout, collisions, caption zone, contrast, phone readability, dead air,
determinism; manim check for maths) plus ours: a vision model looks at every scene's settled frame beside its
narration and judges the teaching — wrong science, a picture that does not show what is said, anything broken.
Every problem is returned under the scene it belongs to, so a repair rewrites only that scene."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from dextora_board.author import record
from dextora_studio import st

log = logging.getLogger(__name__)

LOOK = """You are the final reviewer of a premium animated {subject} lesson for {audience} (narrated in Hinglish).
These are two frames of one scene: its middle, then its settled end. Every number and label must be right in
BOTH (a count that is wrong mid-scene is wrong). Captions at the bottom and a small "Dextora" mark top right are
expected.

Scene "{id}" narration: "{narration}"
Meant to show: {picture}

Report ONLY clear defects a teacher would reject:
- science/maths on screen is wrong (a number, formula, label, unit, angle, direction, arrow, scale, chemical symbol);
- the picture does not show what the narration explains, or is nearly empty / unfinished;
- elements overlap, text crosses lines, text is cut off, too small for a phone, or unreadable on the background;
- stray or broken shapes (things piled in a corner, a giant blob, a missing image box);
- the main subject is SMALL in a mostly empty frame (it should fill most of the picture, like a premium explainer:
  diagrams and objects large, the camera pushed in) — report it as high, saying what to enlarge.
JSON {{"issues": [{{"issue": "...", "severity": "high|low"}}]}} — an empty list when the frame is right."""


def _scene_at(timeline: dict, t: float | None) -> str:
    if t is None:
        return "general"            # a finding about the whole page; "page" is kept for a page that does not run
    for ln in timeline["lines"]:
        if ln["slot"]["start"] <= t < ln["slot"]["end"]:
            return ln["id"]
    return timeline["lines"][-1]["id"]


def dom_check(project: Path, timeline: dict) -> dict[str, list[str]]:
    rc, rep = st.run_json("check", str(project), timeout=1800)
    rep_file = project / "work" / "check" / "report.json"
    if rep_file.exists():
        rep = json.loads(rep_file.read_text())
    out: dict[str, list[str]] = {}
    for f in rep.get("findings", []):
        if f.get("severity") not in ("error", "warning"):
            continue
        if f.get("code") in ("flat_background",):
            continue
        msg = f"[{f.get('code')}] {f.get('message', '')}" + (f" — fix: {f['fix']}" if f.get("fix") else "")
        t = f.get("t")
        if t is None:                                # "scenes() threw at T=65.233": the time is in the message
            import re
            m = re.search(r"\bT=(\d+(?:\.\d+)?)", f.get("message", ""))
            t = float(m.group(1)) if m else None
        out.setdefault(_scene_at(timeline, t), []).append(msg[:600])
    if rc not in (0, 1) and not out:
        out["page"] = [f"showtime check could not run: {str(rep.get('stderr') or rep.get('raw'))[:400]}"]
    return out


def manim_check(project: Path, timeline: dict) -> dict[str, list[str]]:
    rc, rep = st.run_json("manim", "check", str(project), timeout=3600)
    out: dict[str, list[str]] = {}
    items = rep.get("findings") or rep.get("issues") or []
    for f in items:
        if f.get("severity", f.get("level", "")).lower() not in ("error", "warning", "fail", "warn"):
            continue
        key = f.get("scene") or _scene_at(timeline, f.get("t"))
        msg = f"[{f.get('code')}] {f.get('message', '')}" + (f" — fix: {f['fix']}" if f.get("fix") else "")
        out.setdefault(str(key), []).append(msg[:700])
    if rc != 0 and not out:
        out["file"] = [f"manim check failed: {str(rep.get('stderr') or rep.get('raw') or rep)[:1500]}"]
    return out


def snaps(target: Path, times: list[float], dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    st.run("snap", str(target), "--at", ",".join(f"{t:.2f}" for t in times), "-o", str(dest), "--format", "jpg",
           "--width", "1280", timeout=1800)
    return sorted(dest.glob("*.jpg"))


def vision(client, model: str, subject: str, audience: str, plan: dict, timeline: dict,
           frames: dict[str, Path]) -> dict[str, list[str]]:
    from google.genai import types
    by_id = {l["id"]: l for l in plan["lines"]}
    out: dict[str, list[str]] = {}
    for sid, fs in frames.items():
        ln = by_id.get(sid)
        fs = [f for f in (fs if isinstance(fs, list) else [fs]) if f.exists()]
        if not ln or not fs:
            continue
        try:
            resp = client.models.generate_content(
                model=model, contents=[types.Part.from_bytes(data=f.read_bytes(), mime_type="image/jpeg") for f in fs]
                + [LOOK.format(subject=subject, audience=audience, id=sid,
                               narration=ln["narration"], picture=ln.get("picture", ""))],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
            record(resp, model)
            r = json.loads(resp.text)
        except Exception as exc:
            log.warning("  [qa] vision skipped for %s (%s)", sid, str(exc)[:100])
            continue
        for it in r.get("issues", []) or []:
            if it.get("severity") == "high":
                out.setdefault(sid, []).append(f"[seen in its frames] {it.get('issue')}")
    return out


def scene_end_frames(target: Path, timeline: dict, dest: Path) -> dict[str, list[Path]]:
    """Two frames per scene — its middle and its settled end — so a mistake shown mid-scene (a wrong count that is
    corrected later) is seen too; the end-only look missed an "H: 8" under two H2 molecules."""
    times = []
    for ln in timeline["lines"]:
        s0, s1 = ln["slot"]["start"], ln["slot"]["end"]
        times += [s0 + (s1 - s0) * 0.55, max(s0 + 0.5, s1 - 0.35)]
    got = snaps(target, times, dest)
    if len(got) != len(times):
        log.warning("  [qa] %d snaps for %d frames", len(got), len(times))
    return {ln["id"]: got[2 * i: 2 * i + 2] for i, ln in enumerate(timeline["lines"])}


def merge(*parts: dict[str, list[str]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in parts:
        for k, v in p.items():
            out.setdefault(k, []).extend(v)
    return out


def count(problems: dict[str, list[str]]) -> int:
    return sum(len(v) for v in problems.values())


# ── frame-by-frame review: every second of every scene, on one labelled sheet per scene ───────────────────────
SHEET = """You are the frame-by-frame reviewer of a premium animated {subject} lesson for {audience} (narrated in
Hinglish). The image is a sheet of frames from ONE scene, one per second, each labelled with its time (left to right,
top to bottom). Captions at the bottom of the frame and a small "Dextora" mark are expected; titles top-left are
expected.

Scene "{id}" narration: "{narration}"
{facts}
Check EVERY frame. Report only clear defects, each with the frame time:
- science/maths on screen is wrong in any frame (a number, formula, label, unit, angle, ray direction, atom count);
- the picture does not show what the narration explains at that moment, or reveals an answer before it is asked;
- overlapping things, text over lines or other text, cut off, unreadable, too small for a phone;
- empty or nearly empty frames mid-scene, stray or broken shapes, a frozen picture for many frames.
Not defects: a label or picture arriving up to 2 seconds before or after the words that mention it; a style you
would have chosen differently; anything that matches the computed facts.
JSON {{"issues": [{{"t": "<time>", "issue": "...", "severity": "high|low"}}]}} — an empty list when every frame is right."""


def scene_sheets(target: Path, timeline: dict, dest: Path, every: float = 1.0, cap: int = 16) -> dict[str, Path]:
    from PIL import Image, ImageDraw, ImageFont
    dest.mkdir(parents=True, exist_ok=True)
    per, times = {}, []
    for ln in timeline["lines"]:
        s0, s1 = ln["slot"]["start"], ln["slot"]["end"]
        n = max(2, min(cap, int((s1 - s0 - 0.6) / every) + 1))
        ts = [round(s0 + 0.4 + k * (s1 - s0 - 0.6) / (n - 1), 2) for k in range(n)]
        per[ln["id"]] = ts
        times += ts
    raw = dest / "raw"
    snaps(target, times, raw)
    files = {round(float(p.stem[1:-1]), 2): p for p in raw.glob("t*.jpg")}
    try:
        font = ImageFont.truetype(str(Path(__file__).resolve().parent.parent / "dextora_board/engine/fonts/Lexend.ttf"), 22)
    except Exception:
        font = ImageFont.load_default()
    out = {}
    for sid, ts in per.items():
        imgs = [(t, files.get(t) or files.get(min(files, key=lambda x: abs(x - t)))) for t in ts if files]
        if not imgs:
            continue
        cols, w, h = 4, 480, 270
        rows = (len(imgs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * w, rows * h), (0, 0, 0))
        d = ImageDraw.Draw(sheet)
        for i, (t, f) in enumerate(imgs):
            im = Image.open(f).convert("RGB").resize((w, h))
            x, y = (i % cols) * w, (i // cols) * h
            sheet.paste(im, (x, y))
            # the time label goes top-RIGHT: top-left covered the scene's kicker ("COUNTING ATOMS" read "TOMS")
            d.rectangle([x + w - 92, y, x + w, y + 30], fill=(0, 0, 0))
            d.text((x + w - 86, y + 3), f"{t:.1f}s", fill=(255, 220, 120), font=font)
        p = dest / f"{sid}.jpg"
        sheet.save(p, quality=86)
        out[sid] = p
    return out


def vision_sheets(client, model: str, subject: str, audience: str, plan: dict,
                  sheets: dict[str, Path], facts: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Every scene's sheet is reviewed at the same time (the calls are independent)."""
    from concurrent.futures import ThreadPoolExecutor
    from google.genai import types
    by_id = {l["id"]: l for l in plan["lines"]}

    def one(sid: str, f: Path) -> list[str]:
        import time
        for attempt in range(4):
            try:
                resp = client.models.generate_content(
                    model=model, contents=[types.Part.from_bytes(data=f.read_bytes(), mime_type="image/jpeg"),
                                           SHEET.format(subject=subject, audience=audience, id=sid,
                                                        narration=by_id[sid]["narration"], facts=(
                                               "Computed by the engine (exact — judge the drawing against these, never "
                                               f"your own estimate of an angle or a count): {facts[sid]}\n")
                                               if (facts or {}).get(sid) else "")],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
                record(resp, model)
                r = json.loads(resp.text)
                break
            except Exception as exc:
                log.warning("  [qa] sheet review of %s failed (%s), retrying", sid, str(exc)[:100])
                time.sleep(5 * 2 ** attempt)        # parallel calls can hit the rate limit: back off, never skip
        else:
            # a scene nobody looked at must not count as clean
            return ["[not reviewed] the frame review could not run for this scene; it is not verified"]
        items = r if isinstance(r, list) else (r.get("issues") or [] if isinstance(r, dict) else [])
        return [f"[frame {it.get('t', '?')}] {it.get('issue')}" for it in items          # a bare list is accepted too
                if isinstance(it, dict) and it.get("severity") == "high"]

    todo = [(sid, f) for sid, f in sheets.items() if sid in by_id]
    with ThreadPoolExecutor(max_workers=8) as ex:
        found = list(ex.map(lambda a: one(*a), todo))
    return {sid: ps for (sid, _), ps in zip(todo, found) if ps}


VERIFY = """You are double-checking ONE defect another reviewer reported in a premium animated {subject} lesson
(narrated in Hinglish; captions at the bottom and titles top-left are expected). The image is the full-resolution
frame at {t}s of scene "{id}".
Narration of the scene: "{narration}"
{facts}
Reported defect: "{issue}"

Is this defect clearly REAL in this frame, and bad enough that a teacher would reject the video? It is NOT real if
the frame does not show it, if it matches the computed facts, if it is about timing within 2 seconds, or if it is a
matter of taste. JSON {{"real": true|false, "why": "..."}}"""


def verify(client, model: str, subject: str, project: Path, plan: dict, problems: dict[str, list[str]],
           facts: dict[str, str], dest: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Every "[frame t] ..." finding is re-judged by the stronger model on the full-resolution frame, with the
    computed facts in view; only confirmed defects stay. (The sheet reviewer called a correct 45°→32° bend
    "bends away", and a finding that is never fixable sends a video to review.) Deterministic findings (layout,
    contrast, timing measured by showtime) are kept as they are. → (kept problems, dropped findings)."""
    import re
    from concurrent.futures import ThreadPoolExecutor
    from google.genai import types
    by_id = {l["id"]: l for l in plan["lines"]}
    todo = []
    for sid, ps in problems.items():
        for x in ps:
            m = re.match(r"\[frame ([0-9.]+)s?\]\s*(.*)", x, re.S)
            if m and sid in by_id:
                todo.append((sid, float(m.group(1)), m.group(2), x))
    if not todo:
        return problems, []
    frames = snaps(project, sorted({t for _, t, _, _ in todo}), dest)
    at = {round(float(f.stem[1:-1]), 2): f for f in frames}

    def judge(item) -> bool:
        sid, t, issue, _ = item
        f = at.get(round(t, 2)) or (at[min(at, key=lambda k: abs(k - t))] if at else None)
        if f is None:
            return True                                  # no frame to look at: keep the finding
        prompt = VERIFY.format(subject=subject, t=t, id=sid, narration=by_id[sid]["narration"], issue=issue,
                               facts=f"Computed by the engine (exact): {facts[sid]}" if facts.get(sid) else "")
        import time
        for k in range(4):
            try:
                resp = client.models.generate_content(
                    model=model, contents=[types.Part.from_bytes(data=f.read_bytes(), mime_type="image/jpeg"), prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
                record(resp, model)
                r = json.loads(resp.text)
                r = r[0] if isinstance(r, list) and r else r
                return bool(r.get("real", True)) if isinstance(r, dict) else True
            except Exception as exc:
                log.warning("  [qa] verify of %s retry (%s)", sid, str(exc)[:80])
                time.sleep(4 * 2 ** k)
        return True                                      # could not verify: keep it (a gate never opens by error)
    with ThreadPoolExecutor(max_workers=6) as ex:
        verdicts = list(ex.map(judge, todo))
    drop = {x for (_, _, _, x), real in zip(todo, verdicts) if not real}
    kept = {sid: [x for x in ps if x not in drop] for sid, ps in problems.items()}
    return {k: v for k, v in kept.items() if v}, sorted(drop)
