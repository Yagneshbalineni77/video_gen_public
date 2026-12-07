"""Editorial paper-collage INTRO — a premium branded opener for education videos.

Replicates the reference "editorial mixed-media motion graphic" output (SOP-VIS-030): torn kraft /
newsprint paper, taped Polaroid frames, RANSOM-NOTE title chips (every word a different paper
scrap), yellow washi tape, a rubber-stamp brand, hand-drawn doodles, a film strip, halftone — the
dense tactile handmade-collage look. But WE render every letter, so the text is picture-perfect and
never garbled the way Veo text is. No face, no Veo, near-zero cost, deterministic per chapter.

    from utils.intro_collage import render_intro
    render_intro("Laws of Motion", "out/intro.mp4", subject="PHYSICS", cls="CLASS 11")
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import subprocess
from pathlib import Path

from .motion_graphics import _ease, _font

# ── palette (guide-exact) ─────────────────────────────────────────────────────
KRAFT = (206, 190, 158)      # warm kraft paper base
CREAM = (238, 232, 216)      # torn cream scrap
PAPER_W = (248, 245, 238)    # near-white chip / Polaroid
CHARCOAL = (30, 29, 31)      # ink
YELLOW = (247, 214, 38)      # electric washi-tape yellow — main accent
RED = (198, 58, 44)          # stamp / doodle red
INK_ON_DARK = (243, 240, 232)


def _seed(*parts) -> random.Random:
    h = hashlib.md5("|".join(str(p) for p in parts).encode()).hexdigest()
    return random.Random(int(h[:8], 16))


def _jit(i: int, s: float, amp: float = 1.6):
    return (int(amp * math.sin(i * 1.7 + s)), int(amp * math.cos(i * 2.3 + s * 1.3)))


# ── background: kraft paper + fake newsprint + stain, built once per size ──────
_BG_CACHE: dict = {}


def _kraft_bg(W: int, H: int):
    key = (W, H)
    if key in _BG_CACHE:
        return _BG_CACHE[key].copy()
    import numpy as np
    from PIL import Image, ImageDraw

    yy, xx = np.mgrid[0:H, 0:W]
    base = np.zeros((H, W, 3), "float32") + np.array(KRAFT, "float32")
    # fibrous paper grain
    n = (np.abs(np.sin(yy * 12.9898 + xx * 78.233)) * 43758.5453) % 1.0
    base += (n[..., None] - 0.5) * 12
    # soft vignette
    d2 = ((xx - W / 2) ** 2 + (yy - H / 2) ** 2) / (0.75 * (W ** 2 + H ** 2))
    base -= (d2[..., None] * 26)
    img = Image.fromarray(np.clip(base, 0, 255).astype("uint8"), "RGB")
    d = ImageDraw.Draw(img, "RGBA")

    # faint "newsprint": columns of tiny justified text lines
    rnd = _seed(W, H, "news")
    col_w = W // 3
    for cx in range(20, W, col_w):
        y = int(H * 0.55)
        while y < H - 40:
            lw = rnd.randint(int(col_w * 0.5), col_w - 40)
            d.line([(cx, y), (cx + lw, y)], fill=(60, 55, 48, 26), width=2)
            y += 12
    # a couple of coffee-ring stains
    for _ in range(2):
        cx, cy = rnd.randint(0, W), rnd.randint(int(H * 0.4), H)
        r = rnd.randint(70, 140)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(90, 60, 30, 22), width=6)
    _BG_CACHE[key] = img
    return img.copy()


# ── layer makers (return RGBA sprites, transformed per frame) ──────────────────
def _torn_rect(w, h, color, seed=0):
    """A torn-paper rectangle sprite with ragged edges + drop shadow."""
    from PIL import Image, ImageDraw
    pad = 24
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rnd = _seed(seed, w, h)

    def edge(pts, horizontal):
        out = []
        steps = 22
        for s in range(steps + 1):
            t = s / steps
            if horizontal:
                out.append((pad + t * w, pad + rnd.uniform(-7, 7)))
            else:
                out.append((pad + rnd.uniform(-7, 7), pad + t * h))
        return out
    top = edge(None, True)
    right = [(pad + w + rnd.uniform(-7, 7), pad + t / 22 * h) for t in range(23)]
    bot = [(pad + w - t / 22 * w, pad + h + rnd.uniform(-7, 7)) for t in range(23)]
    left = [(pad + rnd.uniform(-7, 7), pad + h - t / 22 * h) for t in range(23)]
    poly = top + right + bot + left
    d.polygon([(x + 8, y + 12) for x, y in poly], fill=(0, 0, 0, 55))    # shadow
    d.polygon(poly, fill=color)
    return im


def _tape(length, color=YELLOW, thick=54):
    """Semi-transparent washi tape strip with torn (zig) ends."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (length, thick + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([6, 4, length - 6, thick + 4], fill=color + (205,))
    # torn zig ends
    for x0, direction in ((6, 1), (length - 6, -1)):
        pts = [(x0, 4)]
        for k in range(6):
            pts.append((x0 + direction * (4 if k % 2 else -3), 4 + k * (thick / 6)))
        pts.append((x0, thick + 4))
        d.polygon(pts, fill=(0, 0, 0, 0))
    # subtle horizontal streaks
    for yy in range(10, thick, 10):
        d.line([(8, yy), (length - 8, yy)], fill=(255, 255, 255, 22), width=1)
    return im


def _chip(text, font, fg, bg, pad=18, tape=False):
    """A paper chip (rectangle) with text; optional tape nub in a corner."""
    from PIL import Image, ImageDraw
    md = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    tw = int(md.textlength(text, font=font)); th = font.size
    W = tw + pad * 2 + 20; H = th + pad * 2 + 20
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([16, 16, W - 4, H - 4], fill=(0, 0, 0, 55))               # shadow
    d.rectangle([10, 10, W - 10, H - 10], fill=bg + (255,))
    d.text((10 + pad, 10 + pad - 4), text, font=font, fill=fg + (255,))
    if tape:
        t = _tape(int(W * 0.42), thick=26).rotate(-18, expand=True)
        im.alpha_composite(t, (-6, -8))
    return im


def _stamp(text, font, color=RED):
    """A distressed rubber-stamp: double-outline text in a rounded box, speckled out."""
    from PIL import Image, ImageDraw
    md = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    tw = int(md.textlength(text, font=font)); th = font.size
    pad = 22
    W = tw + pad * 2 + 20; H = th + pad * 2
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([6, 6, W - 6, H - 6], radius=10, outline=color + (255,), width=7)
    d.text((pad + 4, pad - 6), text, font=font, fill=color + (255,))
    # distress: random transparent speckles
    rnd = _seed(text, "stamp")
    for _ in range(int(W * H * 0.02)):
        x, y = rnd.randint(0, W - 1), rnd.randint(0, H - 1)
        d.point((x, y), fill=(0, 0, 0, 0))
    return im


def _polaroid(w, h, inner, caption, capfont):
    """A white Polaroid frame with a colored inner block + handwritten-ish caption."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, w - 2, h - 2], fill=(0, 0, 0, 60))               # shadow
    d.rectangle([0, 0, w - 12, h - 12], fill=PAPER_W + (255,))
    b = 16
    d.rectangle([b, b, w - 12 - b, h - 12 - int(b * 3.2)], fill=inner + (255,))
    tw = int(d.textlength(caption, font=capfont))
    d.text(((w - 12 - tw) // 2, h - 12 - int(b * 2.6)), caption, font=capfont, fill=CHARCOAL + (255,))
    return im


def _filmstrip(w, h):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, h], fill=(24, 23, 25, 255))
    for y in range(8, h - 8, 34):
        d.rounded_rectangle([7, y, w - 7, y + 20], radius=4, fill=(235, 232, 224, 255))
    return im


def _paste(base, layer, cx, cy, angle=0.0, scale=1.0, alpha=1.0):
    """Rotate+scale a layer and alpha-composite it centered at (cx, cy)."""
    from PIL import Image
    if scale <= 0 or alpha <= 0:
        return
    lw, lh = layer.size
    if scale != 1.0:
        layer = layer.resize((max(1, int(lw * scale)), max(1, int(lh * scale))), Image.BILINEAR)
    if angle:
        layer = layer.rotate(angle, expand=True, resample=Image.BILINEAR)
    if alpha < 1.0:
        a = layer.split()[3].point(lambda v: int(v * alpha))
        layer.putalpha(a)
    base.alpha_composite(layer, (int(cx - layer.size[0] / 2), int(cy - layer.size[1] / 2)))


def render_intro(topic: str, dest, subject: str = "", cls: str = "", brand: str = "DEXTORA",
                 seconds: float = 5.5, portrait: bool = True):
    """Render the branded editorial paper-collage intro. All text is ours → picture-perfect."""
    from PIL import Image, ImageDraw

    W, H = (1080, 1920) if portrait else (1920, 1080)
    fps = 12
    topic_u = (topic or "").strip().upper()
    subject_u = (subject or "").strip().upper()
    cls_u = (cls or "").strip().upper()
    words = topic_u.split() or ["LESSON"]
    rnd = _seed(topic, subject, cls)

    # ── pre-build every collage element as a sprite + its placement/animation ──
    # element = dict(layer, cx, cy, angle, appear, kind). Sizes scale off S=min(W,H) so they look
    # the same in 9:16 and 16:9; positions differ per orientation so nothing collides.
    S = min(W, H)
    els: list[dict] = []
    if portrait:
        title_cx, title_max_w, title_cy = W * 0.50, W * 0.90, H * 0.55
        stamp_c, tag_c = (W * 0.34, H * 0.14), (W * 0.30, H * 0.235)
        pol_c, pol_s, kick_c, film_c = (W * 0.80, H * 0.80), S * 0.28, (W * 0.32, H * 0.90), (W * 0.075, H * 0.50)
    else:  # 16:9 — title shifts left, Polaroid parks on the right, clear of the words
        title_cx, title_max_w, title_cy = W * 0.44, W * 0.62, H * 0.60
        stamp_c, tag_c = (W * 0.20, H * 0.15), (W * 0.165, H * 0.31)
        pol_c, pol_s, kick_c, film_c = (W * 0.86, H * 0.58), S * 0.34, (W * 0.20, H * 0.90), (W * 0.045, H * 0.50)

    # background torn scraps (appear first, big)
    els.append(dict(layer=_torn_rect(int(W * 0.86), int(H * 0.5), CREAM, seed=1),
                    cx=W * 0.52, cy=H * 0.52, angle=rnd.uniform(-4, 2), appear=0.02, pop=0.10))
    els.append(dict(layer=_torn_rect(int(W * 0.5), int(H * 0.24), (196, 178, 142), seed=2),
                    cx=W * 0.32, cy=H * 0.28, angle=rnd.uniform(-6, -2), appear=0.06, pop=0.10))

    # film strip down the left edge
    els.append(dict(layer=_filmstrip(int(S * 0.065), int(H * 0.7)).rotate(3, expand=True),
                    cx=film_c[0], cy=film_c[1], angle=0, appear=0.10, pop=0.12))

    # rubber-stamp brand + subject·class taped label chip
    els.append(dict(layer=_stamp(brand, _font(int(S * 0.10)), RED),
                    cx=stamp_c[0], cy=stamp_c[1], angle=rnd.uniform(-6, -2), appear=0.05, pop=0.10))
    if subject_u or cls_u:
        lbl = "  ".join(s for s in (subject_u, cls_u) if s)
        els.append(dict(layer=_chip(lbl, _font(int(S * 0.052)), CHARCOAL, YELLOW, tape=True),
                        cx=tag_c[0], cy=tag_c[1], angle=rnd.uniform(-3, 4), appear=0.18, pop=0.10))

    # ── RANSOM-NOTE title: each word its own paper scrap, packed into rows that fit title_max_w ──
    variants = [(CHARCOAL, INK_ON_DARK[:3]), (PAPER_W, CHARCOAL), (YELLOW, CHARCOAL), (PAPER_W, CHARCOAL)]
    base_sz = int(S * (0.155 if len(words) <= 3 else 0.120))
    chips = []
    for k, w in enumerate(words):
        bg, fg = variants[k % len(variants)]
        sz = int(base_sz * (1.10 if k == len(words) - 1 else rnd.uniform(0.9, 1.05)))
        chip = _chip(w, _font(sz), fg, bg, pad=int(sz * 0.16), tape=(k % 2 == 1))
        if chip.size[0] > title_max_w:                    # shrink an over-wide single word to fit
            s = title_max_w / chip.size[0]
            chip = chip.resize((int(chip.size[0] * s), int(chip.size[1] * s)))
        chips.append(chip)
    ADV = 0.92                                            # within-row horizontal step (avoid overlap)
    rows, cur, cur_w = [], [], 0.0                        # greedy row-pack
    for chip in chips:
        adv = chip.size[0] * ADV
        if cur and cur_w + adv > title_max_w:
            rows.append(cur); cur, cur_w = [], 0.0
        cur.append(chip); cur_w += adv
    if cur:
        rows.append(cur)
    row_hs = [max(c.size[1] for c in r) * 0.80 for r in rows]
    y = title_cy - sum(row_hs) / 2
    last_center = None
    ci = 0
    for r, rh in zip(rows, row_hs):
        row_w = sum(c.size[0] * ADV for c in r)
        x = title_cx - row_w / 2
        for chip in r:
            cx = x + chip.size[0] * (ADV / 2) + rnd.uniform(-S * 0.010, S * 0.010)
            cy = y + rh / 2
            els.append(dict(layer=chip, cx=cx, cy=cy, angle=rnd.uniform(-5, 5),
                            appear=0.30 + ci * 0.09, pop=0.12, kind="word"))
            last_center = (cx, cy, chip.size[0], chip.size[1])
            x += chip.size[0] * ADV
            ci += 1
        y += rh

    # a taped Polaroid parked clear of the title (subject initial as the "photo")
    glyph = (subject_u[:1] or "?")
    pw, ph = int(pol_s), int(pol_s * 1.16)
    pol = _polaroid(pw, ph, inner=rnd.choice([(40, 40, 44), RED, (46, 92, 120)]),
                    caption="FIG. 01", capfont=_font(int(S * 0.026), bold=False))
    pd = ImageDraw.Draw(pol)
    gf = _font(int(pol_s * 0.42))
    gw = int(pd.textlength(glyph, font=gf))
    pd.text(((pw - 12 - gw) // 2, int(ph * 0.13)), glyph, font=gf, fill=(240, 236, 228, 255))
    els.append(dict(layer=pol, cx=pol_c[0], cy=pol_c[1], angle=rnd.uniform(4, 10), appear=0.62, pop=0.12))
    els.append(dict(layer=_tape(int(S * 0.16)), cx=pol_c[0], cy=pol_c[1] - ph * 0.55,
                    angle=rnd.uniform(-40, -20), appear=0.66, pop=0.10))
    els.append(dict(layer=_tape(int(S * 0.22)), cx=W * 0.2, cy=H * 0.45,
                    angle=rnd.uniform(30, 55), appear=0.5, pop=0.10))

    # brand kicker on a paper chip at the bottom
    els.append(dict(layer=_chip("DEXTORA · LEARN VISUALLY", _font(int(S * 0.044)), CHARCOAL, PAPER_W),
                    cx=kick_c[0], cy=kick_c[1], angle=rnd.uniform(-3, 1), appear=0.74, pop=0.10))

    # ── doodle overlay: a hand-drawn red circle around the last title word ──
    def doodles(d, t01, i):
        if t01 > 0.78 and last_center:
            p = _ease(min(1.0, (t01 - 0.78) / 0.18))
            cx, cy, cw, ch = last_center
            rw, rh = cw * 0.62, ch * 0.5
            steps = int(46 * p)
            pts = []
            for s in range(steps):
                a = -1.6 + s / 46 * 2 * math.pi * 1.05
                jx, jy = _jit(i, s, 2.2)
                pts.append((cx + math.cos(a) * rw + jx, cy + math.sin(a) * rh + jy))
            if len(pts) > 1:
                d.line(pts, fill=RED + (255,), width=max(5, int(S * 0.007)), joint="curve")

    # ── encode ──
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, int(seconds * fps))
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
         "-i", "-", "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", str(dest)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def frame(t01, i):
        img = _kraft_bg(W, H).convert("RGBA")
        for e in els:
            if t01 < e["appear"]:
                continue
            prog = _ease(min(1.0, (t01 - e["appear"]) / e["pop"]))
            over = 1.0 + 0.06 * math.sin(prog * math.pi)          # slap-down overshoot
            jx, jy = _jit(i, e["cx"] * 0.01 + e["cy"] * 0.013, 1.6)
            _paste(img, e["layer"], e["cx"] + jx, e["cy"] + jy,
                   angle=e["angle"] * (0.6 + 0.4 * prog),
                   scale=(0.7 + 0.3 * prog) * over, alpha=prog)
        doodles(ImageDraw.Draw(img), t01, i)
        return img.convert("RGB")

    try:
        for i in range(n):
            p.stdin.write(frame(i / max(1, n - 1), i).tobytes())
        p.stdin.close(); p.wait()
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        return None
    return dest if dest.exists() and dest.stat().st_size > 0 else None


# ── store + mix onto the front of a finished reel ─────────────────────────────────────────────────
def _probe_dims(path) -> tuple[int, int]:
    """(width, height) of a video via ffprobe; falls back to portrait 1080x1920."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
            capture_output=True, text=True, timeout=30).stdout.strip()
        w, h = out.split("x")[:2]
        return int(w), int(h)
    except Exception:
        return 1080, 1920


def _slug(*parts) -> str:
    s = "_".join(p for p in parts if p)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:80] or "intro"


def get_intro(topic: str, subject: str = "", cls: str = "", *, portrait: bool = True,
              cache_dir="output/intros", seconds: float = 5.5):
    """Render the intro for this chapter ONCE and cache it (a growing library keyed by
    subject+class+topic). Returns the cached path, reusing it on every later call."""
    cache = Path(cache_dir); cache.mkdir(parents=True, exist_ok=True)
    key = _slug(subject, cls, topic) + ("_p" if portrait else "_w")
    dest = cache / f"{key}.mp4"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    return render_intro(topic, dest, subject=subject, cls=cls, seconds=seconds, portrait=portrait)


def prepend_intro(reel_path, out_path, topic: str, subject: str = "", cls: str = "",
                  cache_dir="output/intros") -> Path | None:
    """Mix a stored chapter intro onto the FRONT of a finished reel → out_path.

    The intro is matched to the reel's own orientation, then concatenated (video + a silent audio
    lead so the narration lines up after the intro). Re-encoded once so the 12fps intro and the
    25fps reel share a timebase. Returns out_path, or None on failure (caller keeps the raw reel)."""
    reel_path, out_path = Path(reel_path), Path(out_path)
    W, H = _probe_dims(reel_path)
    portrait = H >= W
    intro = get_intro(topic, subject, cls, portrait=portrait, cache_dir=cache_dir)
    if not intro:
        return None
    try:
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
             "csv=p=0", str(intro)], capture_output=True, text=True, timeout=30).stdout.strip())
    except Exception:
        dur = 5.5
    fc = (
        f"[0:v]scale={W}:{H},fps=25,setsar=1[v0];"
        f"[1:v]scale={W}:{H},fps=25,setsar=1[v1];"
        f"[v0][v1]concat=n=2:v=1:a=0[v];"
        f"[2:a][1:a]concat=n=2:v=0:a=1[a]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-i", str(intro), "-i", str(reel_path),
        "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        str(out_path),
    ]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if r.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        return None
    return out_path
