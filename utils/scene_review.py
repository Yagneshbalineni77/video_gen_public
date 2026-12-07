"""
Final scene review — the last gate before a reel is assembled: every scene's finished visual (the motion clip,
the labelled diagram, or the still) is looked at about once a second beside its narration, and each finding is
re-checked by the stronger model on the full frame. Phase 3 repairs what is confirmed and falls back when a
repair cannot fix it, so a wrong visual never reaches the edit.

Why it exists: every defect that reached a finished UPSC reel was caught only by a person looking at frames —
a map of Russia labelled "Delhi / Lucknow", empty placeholder boxes, lab flasks the motion model drew over a
climate map. The earlier gates judge the keyframe; nothing judged what was actually going to be shown.
"""
from __future__ import annotations

import json
import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

REVIEW = """You are the final reviewer of one scene of an educational video for {audience}.
The image is a sheet of frames from this scene's visual, one per second, each labelled with its time.
(Captions and titles are added later — they are not in these frames. Labels in clean white pill boxes and
headings on white diagram panels are ours and correct.)

Narration over this scene: "{narration}"
What it should show: {concept}

Report ONLY clear defects a teacher would reject, each with the frame time:
- a MAP of the wrong place (the scene is about India but the land shown is not India, or an invented landmass),
  or a map label pointing at the wrong place;
- an object, person, creature or apparatus that has nothing to do with this narration (e.g. lab glassware on a
  climate map, a modern object in a historical scene);
- a building, landmark, flag, uniform or symbol of the WRONG COUNTRY or era for this narration (e.g. a domed
  US-Capitol-style building standing for India's Parliament, which is a circular colonnaded building);
- garbled or misspelled lettering painted into the picture;
- empty placeholder boxes, blank panels, broken or half-drawn shapes;
- the picture contradicts the narration (shows the opposite of what is said).
Not defects: style choices, symbolic or metaphorical objects that fit the narration, camera motion.
JSON {{"issues": [{{"t": <seconds>, "issue": "...", "severity": "high|low"}}]}} — an empty list when it is fine."""

VERIFY = """You are double-checking ONE defect another reviewer reported in a scene of an educational video for
{audience}. The image is the full frame at {t:.1f}s. Narration: "{narration}". Should show: {concept}
Reported defect: "{issue}"
Is it clearly REAL in this frame and bad enough that a teacher would reject the video? It is NOT real if the
frame does not show it, if the object fits the narration (a symbol or metaphor), or if it is a matter of taste.
JSON {{"real": true|false, "why": "..."}}"""


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def frame_at(src: Path, t: float, width: int = 1280) -> bytes:
    """A JPEG of the visual at time t (a still image is its own frame)."""
    if src.suffix.lower() in (".png", ".jpg", ".jpeg"):
        from io import BytesIO
        from PIL import Image
        im = Image.open(src).convert("RGB")
        im.thumbnail((width, width))
        buf = BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src), "-frames:v", "1",
                           "-vf", f"scale={width}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                          capture_output=True).stdout


def sheet(src: Path, every: float = 1.0, cap: int = 12) -> tuple[bytes, list[float]]:
    """One labelled contact sheet (4 columns) of the visual → (jpeg, times)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    dur = _duration(src) if src.suffix.lower() not in (".png", ".jpg", ".jpeg") else 0.0
    n = 1 if dur <= 0 else max(2, min(cap, int(dur / every) + 1))
    times = [0.0] if n == 1 else [round(0.2 + k * (dur - 0.4) / (n - 1), 2) for k in range(n)]
    cols, w, h = min(4, n), 480, 270
    rows = (n + cols - 1) // cols
    out = Image.new("RGB", (cols * w, rows * h))
    d = ImageDraw.Draw(out)
    for i, t in enumerate(times):
        im = Image.open(BytesIO(frame_at(src, t, 640))).convert("RGB").resize((w, h))
        x, y = (i % cols) * w, (i // cols) * h
        out.paste(im, (x, y))
        d.rectangle([x + w - 70, y, x + w, y + 24], fill=(0, 0, 0))
        d.text((x + w - 64, y + 5), f"{t:.1f}s", fill=(255, 220, 120))
    buf = BytesIO()
    out.save(buf, "JPEG", quality=86)
    return buf.getvalue(), times


def _ask(client, model: str, contents: list) -> dict:
    from google.genai import types
    for k in range(4):
        try:
            r = json.loads(client.models.generate_content(
                model=model, contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0)).text)
            return (r[0] if isinstance(r, list) and r else r) if isinstance(r, (list, dict)) else {}
        except Exception as exc:
            if k == 3:
                raise
            log.warning("  [scene-review] retry (%s)", str(exc)[:90])
            time.sleep(4 * 2 ** k)
    return {}


def review(client, model: str, verify_model: str, src: Path, narration: str, concept: str,
           audience: str) -> tuple[list[str], list[str]]:
    """→ (confirmed defects, findings dropped as unconfirmed). A review that cannot run raises: the caller
    decides (it keeps the scene and says so loudly — never silently "clean")."""
    from google.genai import types
    jpg, _ = sheet(src)
    r = _ask(client, model, [types.Part.from_bytes(data=jpg, mime_type="image/jpeg"),
                             REVIEW.format(audience=audience, narration=narration, concept=concept or narration)])
    found = [i for i in (r.get("issues") or []) if isinstance(i, dict) and i.get("severity") == "high"]
    kept, dropped = [], []
    # one confirmed defect is enough to repair the scene: verify in order, stop at the first confirmed (max 3)
    for it in found[:3]:
        if kept:
            break
        try:
            t = float(str(it.get("t", 0)).rstrip("s") or 0)
        except ValueError:
            t = 0.0
        v = _ask(client, verify_model, [types.Part.from_bytes(data=frame_at(src, t), mime_type="image/jpeg"),
                                        VERIFY.format(audience=audience, t=t, narration=narration,
                                                      concept=concept or narration, issue=it.get("issue", ""))])
        (kept if v.get("real", True) else dropped).append(f"[{t:.1f}s] {it.get('issue', '')}")
    return kept, dropped
