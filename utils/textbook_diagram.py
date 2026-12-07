"""
Textbook-diagram engine — a clean, LABELLED, animated NCERT-style diagram for ANY lesson concept.

Lessons mix two kinds of visual: real footage ("see it") and a textbook diagram ("understand it").
The deterministic renderers (Lenz, line graphs, area, periodic table…) draw a few diagrams exactly;
this engine covers everything else, in three steps:

  1. DRAW   — the image model makes a flat textbook illustration with NO text at all (image models
              garble letters), framed with empty margins left and right for the labels.
  2. POINT  — a vision model returns, for every label, one point lying ON that part
              (gemini-3.x points onto lines and vertices reliably; 2.5-flash missed a ray by 20%).
  3. ANIMATE — we draw the labels ourselves (crisp, always spelled right), each with a leader line
              to its point, appearing one by one like a teacher pointing, over a slow push-in.

The output is a static-style asset (Phase 4 holds it steady and skips formula overlays — the scene's
overlay text is drawn here as the diagram's heading instead).
"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

W, H, FPS = 1920, 1080, 25
BG = (251, 252, 254)
INK = (28, 36, 52)
ACCENT = (214, 69, 54)
LINE = (70, 84, 110)

DRAW_PROMPT = (
    "A clean educational diagram in the style of an NCERT science textbook illustration: flat 2D vector, "
    "pure white background, crisp dark-grey outlines, soft flat colours, generous empty space around every "
    "part. Subject — {concept}. The diagram clearly shows: {parts}. Draw it as a teacher would on the board: "
    "schematic, accurate, uncluttered. The drawing fills the centre 70% of the frame; leave EMPTY white margins "
    "on the left and right for labels. ABSOLUTELY NO text, letters, labels, numbers, symbols or arrows with words "
    "anywhere — labels are added later.")

POINT_PROMPT = (
    "Locate each listed part in this diagram. For each, give ONE point that lies exactly ON that drawn element — "
    "on the line itself for a ray, wire or normal; inside the filled region for a layer, solution or organ; on the "
    "vertex for a point. Return JSON: [{{\"label\": <label exactly as given>, \"point\": [y, x]}}] with y, x "
    "normalized 0-1000, one entry per label. Parts: {labels}")


def locate(client, model: str, png: bytes, labels: list[str]) -> dict[str, tuple[float, float]]:
    """label → (x, y) in 0-1 image coordinates."""
    from google.genai import types
    resp = client.models.generate_content(
        model=model,
        contents=[types.Part.from_bytes(data=png, mime_type="image/png"),
                  POINT_PROMPT.format(labels=json.dumps(labels))],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    out = {}
    for item in json.loads(resp.text):
        lab, pt = item.get("label"), item.get("point")
        if lab in labels and lab not in out and isinstance(pt, list) and len(pt) == 2:
            y, x = (float(v) / 1000.0 for v in pt)
            if 0 <= x <= 1 and 0 <= y <= 1:
                out[lab] = (x, y)
    return out


def _font(size, bold=True, text=""):
    """Montserrat for plain labels; a Unicode face when the text has Greek / maths symbols
    (Montserrat has no Φ — a Faraday heading "Φ = B·A" rendered its flux symbol as a box)."""
    from utils.fonts import font
    return font(size, bold, unicode=any(ord(c) > 0x24F for c in text))


LABEL_PROMPT = (
    "A textbook diagram for this lesson shows these parts: {parts}. Concept: {concept}. Give the 2-4 labels a "
    "CBSE/NCERT textbook would print on it: the standard term for each part, 1-3 words, no styling or colour words "
    "(not 'glowing field lines' but 'magnetic field lines'). Return a JSON array of strings.")

_STYLE_WORDS = {"glowing", "neon", "cyan", "magenta", "bright", "shiny", "luminous", "vivid", "cinematic",
                "realistic", "photorealistic", "detailed", "beautiful", "close-up", "macro", "3d", "stylised",
                "stylized", "animated", "dramatic", "soft", "dark", "light-blue", "red", "blue", "green", "orange"}


def derive_labels(client, model: str, concept: str, must_show: list[str]) -> list[str]:
    """Short textbook labels for a scene whose script carries none (scripts older than the `labels` field)."""
    try:
        from google.genai import types
        resp = client.models.generate_content(
            model=model, contents=LABEL_PROMPT.format(parts=json.dumps(must_show), concept=concept),
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
        labs = [str(l).strip() for l in json.loads(resp.text) if str(l).strip()]
    except Exception as exc:
        log.warning("  [textbook] label derivation failed (%s) — trimming must_show", exc)
        labs = []
    if not labs:
        labs = [" ".join(w for w in m.split() if w.lower() not in _STYLE_WORDS)[:40] for m in must_show]
    out = []
    for l in labs:
        l = " ".join(w for w in l.split() if w.lower() not in _STYLE_WORDS) or l
        if l and len(l.split()) <= 4 and l.lower() not in (o.lower() for o in out):
            out.append(l)
    return out[:4]


def _layout(points, box, gap=120):
    """Place each label in the left or right margin column, nearest its point, without overlaps.
    → list of (label, (px, py) point on canvas, (lx, ly) label anchor, side)."""
    x0, y0, x1, y1 = box
    sides = {"L": [], "R": []}
    for lab, (u, v) in points.items():
        px, py = x0 + u * (x1 - x0), y0 + v * (y1 - y0)
        sides["L" if px < (x0 + x1) / 2 else "R"].append([lab, px, py])
    placed = []
    for side, items in sides.items():
        items.sort(key=lambda t: t[2])
        top, bot = 150, H - 170        # keep clear of the heading and the subtitle band
        ys = [min(max(t[2], top), bot) for t in items]
        for i in range(1, len(ys)):               # push down to remove overlaps …
            ys[i] = max(ys[i], ys[i - 1] + gap)
        if ys and ys[-1] > bot:                   # … then up if we ran off the bottom
            ys[-1] = bot
            for i in range(len(ys) - 2, -1, -1):
                ys[i] = min(ys[i], ys[i + 1] - gap)
        lx = x0 - 40 if side == "L" else x1 + 40
        for (lab, px, py), ly in zip(items, ys):
            placed.append((lab, (px, py), (lx, ly), side))
    return placed


def render(image_png: Path, points: dict[str, tuple[float, float]], dest: Path, seconds: float,
           heading: str = "", label_scale: float = 1.0) -> Path | None:
    """label_scale > 1 for a frame shown smaller (a 9:16 cut shows this 16:9 render at ~54 %)."""
    """The diagram fades in, then each label (with a leader line and a dot on its part) arrives in turn."""
    from PIL import Image, ImageDraw
    src = Image.open(image_png).convert("RGB")
    bg = src.getpixel((4, 4))                       # the canvas takes the drawing's own white — no seam
    # fit the drawing into the middle ~58% so both label columns have room for phone-sized labels
    max_w, max_h = int(W * (0.58 if label_scale <= 1 else 0.50)), int(H * (0.78 if heading else 0.86))
    s = min(max_w / src.width, max_h / src.height)
    dw, dh = int(src.width * s), int(src.height * s)
    dx, dy = (W - dw) // 2, (H - dh) // 2 + (30 if heading else 0)
    diagram = src.resize((dw, dh), Image.LANCZOS)
    box = (dx, dy, dx + dw, dy + dh)
    labels = _layout(points, box, gap=int(120 * label_scale))
    hf = _font(46, text=heading)
    col_w = dx - 40 - 24                            # room in each margin column

    def fit(text):
        """(lines, font): shrink, then wrap to two lines, so a label never leaves the frame."""
        for size in (int(44 * label_scale), int(40 * label_scale), int(36 * label_scale)):
            f = _font(size, text=text)
            if f.getlength(text) <= col_w - 28:
                return [text], f
        words = text.split()
        for size in (int(40 * label_scale), int(36 * label_scale), int(32 * label_scale), int(28 * label_scale)):
            f = _font(size, text=text)
            for cut in range(len(words) - 1, 0, -1):
                a, b = " ".join(words[:cut]), " ".join(words[cut:])
                if max(f.getlength(a), f.getlength(b)) <= col_w - 28:
                    return [a, b], f
        return [text], _font(int(28 * label_scale), text=text)

    fitted = {lab: fit(lab) for lab, *_ in labels}
    n_frames = max(int(seconds * FPS), FPS * 3)
    t_in = int(0.6 * FPS)
    span = max(1, int(n_frames * 0.72) - t_in)
    starts = [t_in + int(k * span / max(1, len(labels))) for k in range(len(labels))]
    dur = int(0.45 * FPS)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", str(dest)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(n_frames):
            canvas = Image.new("RGB", (W, H), bg)
            a_in = min(1.0, f / max(1, t_in))
            zoom = 1.0 + 0.035 * f / n_frames                       # slow push-in keeps it alive
            zw, zh = int(dw * zoom), int(dh * zoom)
            frame_d = diagram.resize((zw, zh), Image.BILINEAR)
            if a_in < 1:
                frame_d = Image.blend(Image.new("RGB", frame_d.size, bg), frame_d, a_in)
            ox, oy = dx - (zw - dw) // 2, dy - (zh - dh) // 2
            canvas.paste(frame_d, (ox, oy))
            d = ImageDraw.Draw(canvas)
            if heading:
                hb = d.textbbox((0, 0), heading, font=hf)
                d.text(((W - (hb[2] - hb[0])) // 2, 34), heading, font=hf, fill=INK)

            for (lab, pt, (lx, ly), side), st in zip(labels, starts):
                k = (f - st) / dur
                if k <= 0:
                    continue
                k = min(1.0, k)
                px = ox + (pt[0] - dx) * zoom
                py = oy + (pt[1] - dy) * zoom
                lines, lf = fitted[lab]
                lh = lf.size + 6
                tw = max(lf.getlength(t) for t in lines)
                th = lh * len(lines) - 6
                bx0 = lx - tw - 28 if side == "L" else lx
                bx1 = bx0 + tw + 28
                by0, by1 = ly - th / 2 - 14, ly + th / 2 + 14
                anchor = (bx1, ly) if side == "L" else (bx0, ly)
                ex = anchor[0] + (px - anchor[0]) * k                # leader line draws toward the part
                ey = anchor[1] + (py - anchor[1]) * k
                d.line([anchor, (ex, ey)], fill=LINE, width=int(4 * label_scale))
                if k >= 1:
                    r = (9 + 3 * abs(((f - st) % FPS) / FPS - 0.5)) * label_scale
                    d.ellipse([px - r, py - r, px + r, py + r], fill=ACCENT, outline="white", width=3)
                d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(12 * label_scale), fill="white", outline=LINE,
                                    width=int(3 * label_scale))
                for li, t in enumerate(lines):
                    d.text((bx0 + 14, ly - th / 2 + li * lh - 4), t, font=lf, fill=INK)
            proc.stdin.write(canvas.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    return dest if dest.exists() and dest.stat().st_size > 1024 else None
