"""Frame compositor — draws every frame of the vertical video from the beat plan.

Layouts per presenter state (1080×1920):
  full    presenter fills the frame (slow push-in; consecutive full beats alternate a 1.12× punch-in)
  card    visual card on top, presenter card below
  circle  visual card centred, presenter in a ringed circle bottom-left
  off     visual card centred over a blurred, darkened copy of the footage (or the paper background)
The presenter's rectangle, corner radius and crop are SPRUNG between states at every beat change, so a
change of layout reads as one continuous move — and it hides the seam between two avatar clips.
"""
from __future__ import annotations

import logging
import math
import re
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

log = logging.getLogger(__name__)

W, H, FPS = 1080, 1920, 30

# ── Dextora design tokens ─────────────────────────────────────────────────────
PAPER = (244, 243, 239)
DOT = (226, 224, 216)
INK = (16, 16, 20)
VIOLET = (123, 97, 255)
LIME = (216, 242, 78)
AMBER = (255, 178, 76)
CORAL = (255, 107, 129)
LAVENDER = (236, 233, 245)
WHITE = (255, 255, 255)
MARGIN = 48
CARD_R = 36                     # corner radius of every card
TRANS = 0.42                    # seconds a layout change takes

INFO_CARD = (MARGIN, 170, W - MARGIN, 170 + 553)             # card layout: the visual (16:9 at 984 wide)
PRES_CARD = (MARGIN, 760, W - MARGIN, 1660)                  # card layout: the presenter
CENTER_CARD = (MARGIN, 520, W - MARGIN, 520 + 553)           # circle / off layouts: the visual
CIRCLE = (MARGIN + 6, 1150, MARGIN + 6 + 400, 1550)          # circle layout: the presenter
CAPTION_Y = 1720


# ── motion ───────────────────────────────────────────────────────────────────
def spring(t: float, zeta: float = 0.62, omega: float = 15.0) -> float:
    """Damped spring 0→1 with a small overshoot (~8 %), settled by ~0.45 s."""
    if t <= 0:
        return 0.0
    wd = omega * math.sqrt(1 - zeta * zeta)
    return 1 - math.exp(-zeta * omega * t) * (math.cos(wd * t) + zeta * omega / wd * math.sin(wd * t))


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


# ── fonts / cached drawing ───────────────────────────────────────────────────
@lru_cache(maxsize=None)
def font(size: int, weight: str = "ExtraBold", uni: bool = False):
    from PIL import ImageFont
    from utils.fonts import font as base
    if uni:
        return base(size, True, unicode=True)
    p = Path(__file__).resolve().parent.parent / "assets" / "fonts" / f"Montserrat-{weight}.ttf"
    return ImageFont.truetype(str(p), size) if p.exists() else base(size, True)


def fnt_for(text: str, size: int, weight: str = "ExtraBold"):
    return font(size, weight, uni=any(ord(c) > 0x24F for c in text))


@lru_cache(maxsize=64)
def rmask(w: int, h: int, r: int) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=max(0, min(r, w // 2, h // 2)), fill=255)
    return m


@lru_cache(maxsize=64)
def shadow(w: int, h: int, r: int, blur: int = 26, alpha: int = 70) -> Image.Image:
    pad = blur * 2
    s = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(s).rounded_rectangle([pad, pad + 14, pad + w, pad + h + 14],
                                        radius=max(0, min(r, w // 2, h // 2)), fill=(20, 16, 40, alpha))
    return s.filter(ImageFilter.GaussianBlur(blur))


SKIN = {"name": "paper"}       # set by render(): "paper" (teacher) | "pop" (influencer)


@lru_cache(maxsize=1)
def pop_bg() -> Image.Image:
    """Influencer backdrop: a vivid violet → coral diagonal gradient with soft light dots."""
    g = np.linspace(0, 1, W)[None, :] * 0.55 + np.linspace(0, 1, H)[:, None] * 0.45
    a, b = np.array(VIOLET, float), np.array(CORAL, float)
    im = Image.fromarray((a + (b - a) * g[..., None]).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    for y in range(30, H, 60):
        for x in range(30 + (y // 60 % 2) * 30, W, 60):
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255))
    return Image.blend(Image.fromarray((a + (b - a) * g[..., None]).astype(np.uint8), "RGB"), im, 0.18)


def background() -> Image.Image:
    return (pop_bg() if SKIN["name"] == "pop" else paper()).copy()


def hand_circle(canvas: Image.Image, box, k: float, color=CORAL, width: int = 7, seed: int = 3) -> None:
    """A marker circle drawn by hand around box: a slightly wobbly ellipse that overshoots its start, revealed
    stroke by stroke as k goes 0 → 1."""
    if k <= 0:
        return
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 + 26, (y1 - y0) / 2 + 18
    n = 90
    th = np.linspace(-0.6, 2 * np.pi * 1.08 - 0.6, n)
    wob = 1 + 0.04 * np.sin(th * 3 + rng.uniform(0, 6)) + 0.025 * np.sin(th * 7 + rng.uniform(0, 6))
    pts = [(cx + rx * wob[i] * math.cos(t), cy + ry * wob[i] * math.sin(t) * (1 + 0.06 * i / n)) for i, t in enumerate(th)]
    m = max(2, int(n * min(1.0, k)))
    ImageDraw.Draw(canvas).line(pts[:m], fill=color, width=width, joint="curve")


@lru_cache(maxsize=1)
def paper() -> Image.Image:
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    for y in range(18, H, 40):
        for x in range(18, W, 40):
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=DOT)
    return im


def paste_card(canvas: Image.Image, content: Image.Image, box, radius: int = CARD_R, alpha: float = 1.0,
               border: tuple | None = None, shadow_on: bool = True) -> None:
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    if content.size != (w, h):
        content = content.resize((w, h), Image.BILINEAR)
    if shadow_on and alpha > 0.05:
        sh = shadow(w, h, radius)
        if alpha < 1:
            sh = sh.copy(); sh.putalpha(sh.getchannel("A").point(lambda v: int(v * alpha)))
        pad = (sh.width - w) // 2
        canvas.paste(sh, (x0 - pad, y0 - pad), sh)
    m = rmask(w, h, radius)
    if alpha < 1:
        m = m.point(lambda v: int(v * alpha))
    if border:
        bw = border[1]
        ring = rmask(w + 2 * bw, h + 2 * bw, radius + bw)
        if alpha < 1:
            ring = ring.point(lambda v: int(v * alpha))
        canvas.paste(Image.new("RGB", ring.size, border[0]), (x0 - bw, y0 - bw), ring)
    canvas.paste(content.convert("RGB"), (x0, y0), m)


# ── video sources ────────────────────────────────────────────────────────────
def content_box(path: Path) -> tuple[int, int, int, int, int, int]:
    """(x, y, w, h, src_w, src_h): the diagram's drawn content in its final frame, with a small margin —
    16:9 diagrams carry wide empty margins that would shrink them further in a 9:16 frame."""
    sw, sh = (int(v) for v in subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0",
         str(path)], capture_output=True, text=True).stdout.strip().split(",")[:2])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-sseof", "-0.2", "-i", str(path), "-frames:v", "1", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if len(raw) < sw * sh * 3:
        return 0, 0, sw, sh, sw, sh
    a = np.frombuffer(raw[:sw * sh * 3], np.uint8).reshape(sh, sw, 3).astype(np.int16)
    diff = np.abs(a - a[4, 4]).sum(axis=2) > 30
    ys, xs = np.where(diff)
    if len(xs) == 0:
        return 0, 0, sw, sh, sw, sh
    pad = int(0.03 * sw)
    x0, x1 = max(0, xs.min() - pad), min(sw, xs.max() + pad)
    y0, y1 = max(0, ys.min() - pad), min(sh, ys.max() + pad)
    return x0, y0, (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2, sw, sh


class Reader:
    """Sequential frame reader at 30 fps; holds the last frame once the clip ends."""

    def __init__(self, path: Path, size: tuple[int, int], fit: str = "cover", blur: int = 0,
                 crop: tuple[int, int, int, int] | None = None):
        w, h = size
        pre = f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}," if crop else ""
        vf = (f"fps={FPS},{pre}scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}" if fit == "cover"
              else f"fps={FPS},{pre}scale={w}:{h}")
        if blur:
            vf += f",gblur=sigma={blur},eq=brightness=-0.18:saturation=0.8"
        self.size = size
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.last = Image.new("RGB", size, PAPER)

    def next(self) -> Image.Image:
        n = self.size[0] * self.size[1] * 3
        buf = self.p.stdout.read(n) if self.p.stdout else b""
        if len(buf) == n:
            self.last = Image.frombuffer("RGB", self.size, buf)
        return self.last

    def close(self):
        if self.p.stdout:
            self.p.stdout.close()
        self.p.kill()


# ── info-layer components (drawn once per beat, animated by the frame loop) ──
def text_card(lines: list[tuple[str, int, tuple]], size, bg=WHITE) -> Image.Image:
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    total = sum(s + 18 for _, s, _ in lines) - 18
    y = (size[1] - total) // 2
    for txt, s, col in lines:
        f = fnt_for(txt, s)
        while f.getlength(txt) > size[0] - 80 and s > 28:
            s -= 4; f = fnt_for(txt, s)
        d.text(((size[0] - f.getlength(txt)) / 2, y), txt, font=f, fill=col)
        y += s + 18
    return im


def formula_card(b: dict, size) -> Image.Image:
    return text_card([(b.get("headline") or "Formula", 44, VIOLET), (b.get("formula") or "", 104, INK)], size)


def number_card(b: dict, size) -> Image.Image:
    im = text_card([(b.get("number") or "", 190, INK), (b.get("number_label") or "", 44, VIOLET)], size)
    return im


def keyword_card(b: dict, size) -> Image.Image:
    words = [b["card"]] if b.get("card") else b.get("keywords") or [b.get("headline") or ""]
    return text_card([(w, 92, INK) for w in words[:2]], size, bg=LAVENDER)


# ── captions ─────────────────────────────────────────────────────────────────
def chunks(text: str, dur: float, offset: float, short: bool = False) -> list[tuple[float, float, str]]:
    """2–4 word caption groups (1–3 for creator captions), timed by character share of the line."""
    words = text.split()
    groups, cur = [], []
    lim_c, lim_w = (11, 3) if short else (16, 4)
    for w in words:
        cur.append(w)
        if len(" ".join(cur)) >= lim_c or len(cur) >= lim_w or re.search(r"[.,;:?!]$", w):
            groups.append(" ".join(cur)); cur = []
    if cur:
        groups.append(" ".join(cur))
    total = sum(len(g) + 3 for g in groups) or 1
    out, t = [], offset
    for g in groups:
        d = dur * (len(g) + 3) / total
        out.append((t, t + d, g)); t += d
    return out


def draw_caption(canvas: Image.Image, text: str, keywords: list[str], k: float, on_paper: bool = False) -> None:
    """Centred caption, k = 0..1 entrance (spring pop). Over video: white with an ink outline, keywords in
    lime. On the paper background an outline looks heavy — ink text, keywords on a lime highlighter."""
    f = font(76 if SKIN["name"] == "pop" else 64)
    words = text.split()
    kw = {w.lower().strip(".,;:?!") for kk in keywords for w in kk.split()}
    gap = f.getlength(" ")
    widths = [f.getlength(w) for w in words]
    total = sum(widths) + gap * (len(words) - 1)
    s = 0.86 + 0.14 * spring(k * 0.5)
    layer = Image.new("RGBA", (int(total) + 60, 130), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x = 30
    for w, wd in zip(words, widths):
        hot = w.lower().strip(".,;:?!") in kw
        if SKIN["name"] == "pop":                      # creator captions: white, ink outline, keyword on a block
            if hot:
                d.rounded_rectangle([x - 12, 18, x + wd + 12, 106], radius=16, fill=LIME)
                d.text((x, 20), w, font=f, fill=INK)
            else:
                d.text((x, 20), w, font=f, fill=WHITE, stroke_width=8, stroke_fill=INK)
        elif on_paper:
            if hot:                                    # a highlighter sweeps in behind the keyword
                sweep = ease(min(1.0, k * 2.2))
                d.rounded_rectangle([x - 10, 26, x - 10 + (wd + 20) * sweep, 98], radius=14, fill=LIME)
            d.text((x, 20), w, font=f, fill=INK)
        else:
            d.text((x, 20), w, font=f, fill=LIME if hot else WHITE, stroke_width=7, stroke_fill=INK)
        x += wd + gap
    if s != 1:
        layer = layer.resize((max(1, int(layer.width * s)), max(1, int(layer.height * s))), Image.BILINEAR)
    canvas.paste(layer, ((W - layer.width) // 2, CAPTION_Y - layer.height // 2), layer)


def pill(canvas: Image.Image, text: str, cx: int, cy: int, k: float, bg=VIOLET, fg=WHITE, size=46,
         max_w: int = W - 2 * MARGIN) -> None:
    if not text or k <= 0:
        return
    f = fnt_for(text, size)
    while f.getlength(text) + 64 > max_w and size > 26:      # a chip never leaves its column
        size -= 2; f = fnt_for(text, size)
    tw = f.getlength(text)
    w, h = int(tw + 64), size + 40
    sk = spring(k)
    y = cy - h // 2 + int((1 - sk) * -30)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=CORAL if SKIN["name"] == "pop" and bg == VIOLET else bg)
    d.text((32, (h - size) // 2 - 4), text, font=f, fill=fg)
    if SKIN["name"] == "pop" and bg == VIOLET:          # creator headline: a tilted sticker with a white rim
        rim = Image.new("RGBA", (w + 16, h + 16), (0, 0, 0, 0))
        ImageDraw.Draw(rim).rounded_rectangle([0, 0, w + 15, h + 15], radius=(h + 16) // 2, fill=WHITE)
        rim.paste(layer, (8, 8), layer)
        layer = rim.rotate(3, resample=Image.BICUBIC, expand=True)
        w = layer.width
    a = min(1.0, k * 4)
    if a < 1:
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
    canvas.paste(layer, (cx - w // 2, y), layer)


# ── presenter geometry ───────────────────────────────────────────────────────
SRC_W, SRC_H = 768, 1344


def presenter_geom(state: str, punch: bool = False, circle_box=None):
    """(dest box, source crop box, radius) for a presenter state."""
    if state == "full":
        z = 1.12 if punch else 1.0
        cw = SRC_H * W / H / z                                  # crop keeping 9:16
        ch = SRC_H / z
        cx, cy = SRC_W / 2, ch / 2 + (SRC_H - ch) * 0.25
        return (0, 0, W, H), (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2), 0
    if state == "card":
        x0, y0, x1, y1 = PRES_CARD
        ar = (x1 - x0) / (y1 - y0)
        ch = SRC_W / ar
        return PRES_CARD, (0, 40, SRC_W, 40 + ch), CARD_R
    if state == "circle":
        box = circle_box or CIRCLE
        return box, (SRC_W * 0.18, 60, SRC_W * 0.82, 60 + SRC_W * 0.64), (box[2] - box[0]) // 2
    return None


# ── main render ──────────────────────────────────────────────────────────────
def render(beats: list[dict], audio: dict[int, Path], presenter: dict[int, Path], footage: dict[int, Path],
           diagram: dict[int, Path], dest: Path, watermark: str = "Dextora", skin: str = "paper") -> Path:
    SKIN["name"] = skin
    durs = {}
    for b in beats:
        w = wave.open(str(audio[b["beat"]]))
        durs[b["beat"]] = w.getnframes() / w.getframerate()
    starts, t = {}, 0.0
    for b in beats:
        starts[b["beat"]] = t; t += durs[b["beat"]]
    total = t
    n_frames = int(math.ceil(total * FPS))

    # narration track = the beats' own audio, back to back (the presenter clips were lip-synced to it)
    narr = dest.with_suffix(".narration.wav")
    with wave.open(str(narr), "wb") as out:
        for i, b in enumerate(beats):
            w = wave.open(str(audio[b["beat"]]))
            if i == 0:
                out.setparams(w.getparams())
            out.writeframes(w.readframes(w.getnframes()))

    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", str(narr), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", str(dest)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    wm_font = font(30, "SemiBold")
    events: list[tuple[float, str]] = []           # for the sound layer: (seconds, whoosh | pop)
    prev_geom = None
    full_run = 0
    try:
        for bi, b in enumerate(beats):
            n, dur, st = b["beat"], durs[b["beat"]], starts[b["beat"]]
            state = b["presenter"] if n in presenter else "off"
            full_run = full_run + 1 if state == "full" else 0
            info = b["info"]
            has_vis = (info == "footage" and n in footage) or (info == "diagram" and n in diagram)
            if info == "diagram" and n not in diagram:
                info = "keyword"
            if info == "footage" and n not in footage:
                info = "keyword"
            # where the visual sits
            vis_box = INFO_CARD if state == "card" else CENTER_CARD
            crop = None
            if state != "full" and info == "diagram" and has_vis:
                cx0, cy0, cw, ch, _, _ = content_box(diagram[n])
                crop = (cx0, cy0, cw, ch)
                bw = W - 2 * 24
                bh = min(int(bw * ch / cw), 900)
                bw = int(bh * cw / ch) // 2 * 2
                top = (H - bh) // 2 - 80
                vis_box = ((W - bw) // 2, top, (W + bw) // 2, top + bh)
            circle_box = None
            if state == "circle":
                # the visual and the presenter circle as one group, centred in the band above the captions;
                # the circle grows into whatever height the (width-limited) visual leaves free
                bh = vis_box[3] - vis_box[1]
                d = int(max(380, min(560, 1500 - 140 - bh - 120)))
                top = 170 + (1640 - 170 - (bh + 120 + d)) // 2
                vis_box = (vis_box[0], top, vis_box[2], top + bh)
                cy0 = top + bh + 120
                circle_box = (MARGIN + 6, cy0, MARGIN + 6 + d, cy0 + d)
            geom = (presenter_geom(state, punch=(full_run % 2 == 0), circle_box=circle_box)
                    if state != "off" else None)
            vw, vh = vis_box[2] - vis_box[0], vis_box[3] - vis_box[1]
            vis = None
            if state != "full" and has_vis:
                src = footage[n] if info == "footage" else diagram[n]
                vis = Reader(src, (vw, vh), fit="cover" if info == "footage" else "fit", crop=crop)
            bgr = None
            if state in ("off", "circle") and info == "footage" and n in footage:
                bgr = Reader(footage[n], (W // 4, H // 4), blur=6)
            static = None
            if state != "full" or info in ("formula", "number", "checklist"):
                if info == "formula":
                    static = formula_card(b, (vw, vh))
                elif info == "number":
                    static = number_card(b, (vw, vh))
                elif info == "keyword":
                    static = keyword_card(b, (vw, vh))
            pres = Reader(presenter[n], (SRC_W, SRC_H), fit="scale") if state != "off" else None
            caps = chunks(re.sub(r"\s+", " ", b.get("narration", "")), dur, 0.0, short=skin == "pop")
            if bi > 0 and geom != prev_geom:
                events.append((st, "whoosh"))
            if state != "full":
                events.append((st + 0.04, "pop"))
                if state in ("circle", "off") and info in ("footage", "diagram"):
                    events += [(st + 0.25 + 0.12 * i, "pop") for i in range(len((b.get("keywords") or [])[:2]))]
            elif info == "checklist" and b.get("items"):
                its = b["items"][:4]
                events += [(st + 0.4 + i * (max(0.6, dur - 1.5) / len(its)), "pop") for i in range(len(its))]
            f0 = int(round(st * FPS)); f1 = int(round((st + dur) * FPS))
            for f in range(f0, min(f1, n_frames)):
                lt = f / FPS - st
                k_in = min(1.0, lt / TRANS)
                if bgr is not None:
                    canvas = bgr.next().resize((W, H), Image.BILINEAR)
                else:
                    canvas = background()
                # visual / component card
                if state != "full":
                    sk = spring(lt)
                    box = vis_box
                    dy = (1 - sk) * 60
                    scale = 0.94 + 0.06 * sk
                    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + dy
                    bw, bh = (box[2] - box[0]) * scale, (box[3] - box[1]) * scale
                    content = vis.next() if vis is not None else static
                    if content is not None:
                        if info == "diagram" and vis is not None:
                            bgc = Image.new("RGB", (vw, vh), WHITE); bgc.paste(content, (0, 0)); content = bgc
                        paste_card(canvas, content, (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2),
                                   alpha=min(1.0, lt / 0.18))
                    # headline above the visual
                    hy = box[1] - 70 if state == "card" else box[1] - 110
                    pill(canvas, b.get("headline", ""), W // 2, hy, max(0.0, lt - 0.08))
                    # keyword chips under a centred visual (circle / off)
                    if state in ("circle", "off") and info in ("footage", "diagram"):
                        kws = (b.get("keywords") or [])[:2]
                        if circle_box:
                            kx = (circle_box[2] + W) // 2
                            ky = (circle_box[1] + circle_box[3]) // 2 - 55 * (len(kws) - 1)
                        else:
                            kx, ky = W // 2, box[3] + 90
                        for i, kwd in enumerate(kws):
                            pill(canvas, kwd, kx, ky + i * 110, max(0.0, lt - 0.25 - 0.12 * i),
                                 bg=LIME, fg=INK, size=42,
                                 max_w=(W - circle_box[2] - 40) if circle_box else W - 2 * MARGIN)
                        if kws:                                     # the key chip gets circled by hand
                            fk = fnt_for(kws[0], 42)
                            cw = min(fk.getlength(kws[0]) + 64, (W - circle_box[2] - 40) if circle_box else W)
                            hand_circle(canvas, (kx - cw / 2, ky - 41, kx + cw / 2, ky + 41),
                                        (lt - 0.7) / 0.55, color=CORAL if skin == "paper" else WHITE)
                elif info == "checklist":
                    pass
                # presenter
                if pres is not None:
                    frame = pres.next()
                    if prev_geom is not None and lt < TRANS and prev_geom != geom:
                        k = spring(lt * 0.9)
                        dbox = lerp(prev_geom[0], geom[0], k); crop = lerp(prev_geom[1], geom[1], min(1, k))
                        rad = prev_geom[2] + (geom[2] - prev_geom[2]) * min(1, k)
                    elif prev_geom is None and bi > 0:                         # popping back in
                        k = spring(lt)
                        x0, y0, x1, y1 = geom[0]; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                        s = 0.7 + 0.3 * k
                        dbox = (cx - (x1 - x0) * s / 2, cy - (y1 - y0) * s / 2, cx + (x1 - x0) * s / 2,
                                cy + (y1 - y0) * s / 2)
                        crop, rad = geom[1], geom[2]
                    else:
                        dbox, crop, rad = geom
                        if state == "full":                                    # slow push-in
                            z = 1 + 0.035 * lt / max(dur, 1)
                            if skin == "pop":                                  # creator jump cuts: punch in
                                ci = next((i for i, (c0, c1, _) in enumerate(caps) if c0 <= lt < c1), 0)
                                z *= 1.1 if ci % 2 else 1.0
                            cx, cy = (crop[0] + crop[2]) / 2, (crop[1] + crop[3]) / 2
                            hw, hh = (crop[2] - crop[0]) / 2 / z, (crop[3] - crop[1]) / 2 / z
                            crop = (cx - hw, cy - hh, cx + hw, cy + hh)
                    crop = tuple(int(round(v)) for v in (max(0, crop[0]), max(0, crop[1]),
                                                         min(SRC_W, crop[2]), min(SRC_H, crop[3])))
                    part = frame.crop(crop)
                    is_circle = state == "circle" and lt >= TRANS
                    paste_card(canvas, part, dbox, radius=int(rad),
                               border=(WHITE, 8) if is_circle else None, shadow_on=state != "full")
                # checklist / formula / number over a full presenter: a card in the lower half
                if state == "full" and info == "checklist" and b.get("items"):
                    items = b["items"][:4]
                    for i, it in enumerate(items):
                        ki = lt - 0.4 - i * (max(0.6, dur - 1.5) / len(items))
                        if ki <= 0:
                            continue
                        sk = spring(ki)
                        y = 1000 + i * 140
                        x = MARGIN + int((1 - sk) * -80)
                        f = fnt_for(it, 54)
                        w = int(f.getlength(it)) + 150
                        layer = Image.new("RGBA", (w, 112), (0, 0, 0, 0))
                        d = ImageDraw.Draw(layer)
                        d.rounded_rectangle([0, 0, w - 1, 111], radius=30, fill=WHITE)
                        d.ellipse([22, 28, 80, 86], fill=VIOLET)
                        d.line([(36, 57), (47, 69), (66, 44)], fill=WHITE, width=8)
                        d.text((100, 24), it, font=f, fill=INK)
                        canvas.paste(layer, (x, y), layer)
                if state == "full" and b.get("headline") and b.get("role") in ("rule", "recap"):
                    pill(canvas, b["headline"], W // 2, 150, max(0.0, lt - 0.1))
                # caption
                for c0, c1, txt in caps:
                    if c0 <= lt < c1:
                        draw_caption(canvas, txt, b.get("keywords") or [], (lt - c0) / 0.3,
                                     on_paper=state != "full" and bgr is None)
                        break
                # brand
                d = ImageDraw.Draw(canvas)
                d.text((W - MARGIN - wm_font.getlength(watermark), 40), watermark, font=wm_font,
                       fill=(255, 255, 255) if state == "full" or bgr is not None else (150, 148, 160))
                enc.stdin.write(canvas.tobytes())
            for r in (vis, bgr, pres):
                if r is not None:
                    r.close()
            prev_geom = geom
            log.info("  [cut] beat %d (%s/%s) %.1fs", n, state, info, dur)
    finally:
        enc.stdin.close()
        enc.wait()
    import json as _json
    dest.with_suffix(".events.json").write_text(_json.dumps(events))
    return dest
