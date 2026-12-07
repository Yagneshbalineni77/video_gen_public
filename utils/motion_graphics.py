"""
Deterministic motion-graphics engine — fast, clean, never janky.

The `code_animator` (LLM writes HTML → headless-browser recording) looks fine but takes
~3 min/scene. These templates render the SAME kind of clean 2D motion (kinetic titles,
definition cards, comparisons, bullet reveals, big stat) in ~1-3 SECONDS by drawing PIL
frames and piping them straight to ffmpeg — no browser, no LLM, perfect text every time.

All render dark 3B1B/physics-style with brand accents; entrances use ease-out cubic; a
quiet hold fills the rest of the scene. Return an MP4 path (or None on failure).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

W, H = 1920, 1080
BG = (10, 14, 28)
INK = (233, 239, 247)
ICE = (214, 238, 244)          # pale title colour (matches the reference deck)
MUT = (140, 154, 182)
TEAL = (94, 200, 247)
LIME = (216, 242, 78)
CARD = (26, 33, 52)            # translucent-slate card, lifted off the bg like the reference
LINE = (44, 54, 82)
_ACCENTS = [TEAL, LIME, (123, 216, 143), (255, 138, 120), (184, 146, 255)]


_REPO_FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")


def _mpl_dejavu(name):
    """matplotlib bundles DejaVu — GUARANTEED present wherever matplotlib is installed (incl.
    the prod Docker image, which has no system Montserrat/DejaVu)."""
    try:
        import matplotlib
        return os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name)
    except Exception:
        return ""


def _font(size, bold=True):
    """Load a REAL TrueType font at the requested size. Repo-bundled Montserrat first (identical
    brand look on every box), then system fonts, then matplotlib's bundled DejaVu as a guaranteed
    fallback — NEVER PIL's bitmap default, which ignores `size` and renders ~10px tiny text."""
    from PIL import ImageFont
    if bold:
        cands = [os.path.join(_REPO_FONTS, "Montserrat-Bold.ttf"),
                 "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 _mpl_dejavu("DejaVuSans-Bold.ttf")]
    else:
        cands = [os.path.join(_REPO_FONTS, "Montserrat-SemiBold.ttf"),
                 os.path.join(_REPO_FONTS, "Montserrat-Medium.ttf"),
                 "/usr/share/fonts/truetype/montserrat/Montserrat-SemiBold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 _mpl_dejavu("DejaVuSans.ttf")]
    for p in cands:
        if p and os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()   # should be unreachable (matplotlib DejaVu always exists)


def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _encode(draw_fn, seconds, dest, fps=25):
    """draw_fn(t01, i, n) -> PIL RGB image (WxH). Frames piped raw to ffmpeg → mp4."""
    from PIL import Image
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, int(seconds * fps))
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
         "-i", "-", "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", str(dest)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for i in range(n):
            img = draw_fn(i / max(1, n - 1), i, n)
            if not isinstance(img, Image.Image):
                img = img
            p.stdin.write(img.convert("RGB").tobytes())
        p.stdin.close(); p.wait()
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        return None
    return dest if dest.exists() and dest.stat().st_size > 0 else None


_BG_CACHE = None


def _bg_base():
    """Premium dark gradient with soft off-centre glows (blue left / violet right / top
    light) — matches the reference deck. Built once, then copied per frame."""
    global _BG_CACHE
    if _BG_CACHE is not None:
        return _BG_CACHE.copy()
    import numpy as np
    from PIL import Image
    yy, xx = np.mgrid[0:H, 0:W].astype("float32")
    canvas = np.zeros((H, W, 3), "float32") + np.array(BG, "float32")

    def glow(cx, cy, rad, color, strength):
        d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (rad * rad)
        g = np.exp(-d2) * strength
        for c in range(3):
            canvas[..., c] += g * (color[c] - BG[c])

    glow(W * 0.14, H * 0.30, 720, (36, 60, 96), 0.9)     # cool blue, upper-left
    glow(W * 0.88, H * 0.72, 780, (58, 40, 92), 0.8)     # violet, lower-right
    glow(W * 0.50, -80, 900, (30, 44, 74), 0.7)          # soft top light
    _BG_CACHE = Image.fromarray(np.clip(canvas, 0, 255).astype("uint8"), "RGB")
    return _BG_CACHE.copy()


def _bg():
    from PIL import ImageDraw
    img = _bg_base()
    return img, ImageDraw.Draw(img)


def render_title(text, dest, seconds=4.0, subtitle=""):
    """A kinetic centred title that scales+fades in, with an accent underline sweep."""
    from PIL import ImageDraw
    tf = _font(96); sf = _font(40, bold=False)

    def draw(t01, i, n):
        img, d = _bg()
        appear = _ease(t01 / 0.4) if t01 < 0.4 else 1.0
        scale = 0.92 + 0.08 * appear
        f = _font(int(96 * scale))
        lines = _wrap(d, text.upper(), f, int(W * 0.8))
        th = sum(f.size + 14 for _ in lines)
        y = H // 2 - th // 2 - 30
        for ln in lines:
            w = d.textlength(ln, font=f)
            _text_a(d, ((W - w) // 2, y), ln, f, ICE, int(255 * appear))
            y += f.size + 14
        # accent underline sweeps in
        uw = int(min(560, W * 0.4) * _ease(min(1, t01 / 0.6)))
        d.rounded_rectangle([W // 2 - uw // 2, y + 6, W // 2 + uw // 2, y + 14], radius=4, fill=LIME)
        if subtitle:
            sa = _ease(max(0, (t01 - 0.35) / 0.4))
            w = d.textlength(subtitle, font=sf)
            _text_a(d, ((W - w) // 2, y + 40), subtitle, sf, MUT, int(230 * sa))
        return img
    return _encode(draw, seconds, dest)


def render_definition(term, definition, dest, seconds=5.0):
    """A term (big, accent) + its definition on a clean card that slides+fades up.

    The card sizes ITSELF to the content instead of the content overflowing a fixed box. The old
    version drew the term at a hard 76px with no wrapping, so a long title ran clean off the right
    edge ("Winter: Wint…") — the cheap, broken look. Now the term shrinks-to-fit and wraps, the
    definition wraps under it, and the card height follows.
    """
    from PIL import ImageDraw
    deff = _font(40, bold=False)
    pad_x, pad_y, rail = 88, 62, 14
    cx0, cx1 = 240, W - 240
    inner = cx1 - cx0 - pad_x - rail - 40
    _md = ImageDraw.Draw(__import__("PIL.Image", fromlist=["new"]).new("RGB", (10, 10)))

    # fit the term: drop the size until it wraps to at most 2 lines within the card
    term_size = 76
    for sz in (76, 68, 60, 54, 48, 44):
        term_size = sz
        if len(_wrap(_md, term, _font(sz), inner)) <= 2:
            break
    termf = _font(term_size)
    term_lines = _wrap(_md, term, termf, inner)[:2]
    def_lines = _wrap(_md, definition, deff, inner)[:4]

    # measured card height — no fixed box to overflow
    th = len(term_lines) * (termf.size + 12)
    dh = (len(def_lines) * (deff.size + 14)) if def_lines else 0
    card_h = pad_y + th + (34 + dh if def_lines else 0) + pad_y
    cy0 = (H - card_h) // 2

    def draw(t01, i, n):
        img, d = _bg()
        a = _ease(min(1, t01 / 0.45)); dy = int(56 * (1 - a))
        y0, y1 = cy0 + dy, cy0 + card_h + dy
        # soft shadow, then the card, then a rounded accent rail — lifts it off the bg
        _round_a(d, [cx0 + 6, y0 + 12, cx1 + 6, y1 + 12], 30, (0, 0, 0), int(90 * a))
        _round_a(d, [cx0, y0, cx1, y1], 30, CARD, int(255 * a), outline=LINE)
        d.rounded_rectangle([cx0 + 26, y0 + 30, cx0 + 26 + rail, y1 - 30], radius=rail // 2, fill=LIME)
        tx = cx0 + pad_x + rail
        y = y0 + pad_y
        for ln in term_lines:                                 # title: accent, with a faint glow
            _text_a(d, (tx + 2, y + 2), ln, termf, (30, 70, 90), int(120 * a))
            _text_a(d, (tx, y), ln, termf, TEAL, int(255 * a))
            y += termf.size + 12
        if def_lines:
            da = _ease(max(0, (t01 - 0.22) / 0.5))
            y += 34
            for ln in def_lines:
                _text_a(d, (tx, y), ln, deff, INK, int(238 * da)); y += deff.size + 14
        return img
    return _encode(draw, seconds, dest)


def render_compare(pairs, dest, seconds=6.0, header=""):
    """2–3 columns (label + short text), each sliding in one after another."""
    from PIL import ImageDraw
    pairs = pairs[:3]; nC = max(1, len(pairs))
    lf = _font(52); tf = _font(34, bold=False); hf = _font(56)

    def draw(t01, i, n):
        img, d = _bg()
        top = 250
        if header:
            ha = _ease(min(1, t01 / 0.3)); w = d.textlength(header, font=hf)
            _text_a(d, ((W - w) // 2, 110), header, hf, INK, int(255 * ha))
        margin, gap = 150, 60
        cw = (W - 2 * margin - (nC - 1) * gap) // nC
        for k, (label, text) in enumerate(pairs):
            start = 0.15 + k * 0.22
            a = _ease(max(0, (t01 - start) / 0.4)); dy = int(50 * (1 - a))
            x0 = margin + k * (cw + gap); y0 = top + dy; y1 = top + 560 + dy
            _round_a(d, [x0, y0, x0 + cw, y1], 28, CARD, int(255 * a), outline=LINE)
            acc = _ACCENTS[k % len(_ACCENTS)]
            pad = 44
            d.ellipse([x0 + pad, y0 + 44, x0 + pad + 26, y0 + 70], fill=_blend(acc, int(255 * a)))
            _text_a(d, (x0 + pad + 46, y0 + 36), label, lf, acc, int(255 * a))
            d.rounded_rectangle([x0 + pad, y0 + 108, x0 + pad + int(120 * a), y0 + 114],
                                radius=3, fill=_blend(acc, int(255 * a)))
            for j, ln in enumerate(_wrap(d, text, tf, cw - 2 * pad)[:7]):
                _text_a(d, (x0 + pad, y0 + 150 + j * (tf.size + 14)), ln, tf, INK, int(235 * a))
        return img
    return _encode(draw, seconds, dest)


def render_bullets(title, bullets, dest, seconds=6.0):
    """A title + bullet points that reveal one at a time with an accent marker."""
    from PIL import ImageDraw
    bullets = bullets[:5]
    tf = _font(60); bf = _font(42, bold=False)

    def draw(t01, i, n):
        img, d = _bg()
        ta = _ease(min(1, t01 / 0.3))
        _text_a(d, (170, 150), title, tf, INK, int(255 * ta))
        d.rounded_rectangle([170, 230, 170 + int(360 * ta), 238], radius=4, fill=LIME)
        y = 330
        for k, b in enumerate(bullets):
            start = 0.2 + k * (0.6 / max(1, len(bullets)))
            a = _ease(max(0, (t01 - start) / 0.3)); dx = int(40 * (1 - a))
            acc = _ACCENTS[k % len(_ACCENTS)]
            d.ellipse([170 - dx, y + 12, 194 - dx, y + 36], fill=acc if a > 0.5 else CARD)
            for j, ln in enumerate(_wrap(d, b, bf, W - 500)[:2]):
                _text_a(d, (230 - dx, y + j * (bf.size + 8)), ln, bf, INK, int(235 * a))
            y += 130
        return img
    return _encode(draw, seconds, dest)


def _sigfig_map(mant):
    """Per-digit significance for a number string (standard rules):
    leading zeros never count; zeros between significant digits count; trailing zeros
    count only if a decimal point is present. Returns [(char, sig|None)], count."""
    has_dot = "." in mant
    chars = list(mant)
    first_sig = next((i for i, c in enumerate(chars) if c in "123456789"), None)
    if has_dot:
        last_sig = next((i for i in range(len(chars) - 1, -1, -1) if chars[i].isdigit()), None)
    else:
        last_sig = next((i for i in range(len(chars) - 1, -1, -1) if chars[i] in "123456789"), None)
    flags, count = [], 0
    for i, c in enumerate(chars):
        if not c.isdigit():
            flags.append((c, None)); continue
        sig = first_sig is not None and last_sig is not None and first_sig <= i <= last_sig
        flags.append((c, sig)); count += 1 if sig else 0
    return flags, count


def render_sigfigs(number, dest, seconds=6.0):
    """SHOW significant figures: the number big, each significant digit lit + underlined,
    non-significant (leading/ambiguous-trailing) zeros dimmed, and the count called out.
    Teaches the concept instead of just printing the number."""
    from PIL import ImageDraw
    mant = str(number).strip().split("e")[0].split("E")[0]
    flags, count = _sigfig_map(mant)
    bf = _font(210); cap = _font(48, bold=False); tag = _font(56)

    def draw(t01, i, n):
        img, d = _bg()
        total_w = sum(d.textlength(c, font=bf) for c, _ in flags)
        x = (W - total_w) / 2; y = H / 2 - 190
        appear = _ease(min(1, t01 / 0.3))
        reveal = _ease(max(0, (t01 - 0.3) / 0.4))     # significance lights up after the number lands
        for c, sig in flags:
            cw = d.textlength(c, font=bf)
            if sig is None:                            # a decimal point / separator
                _text_a(d, (x, y), c, bf, MUT, int(255 * appear))
            elif sig:
                col = (LIME[0], LIME[1], LIME[2])
                a = int(255 * appear) if reveal < 0.1 else 255
                _text_a(d, (x, y), c, bf, col if reveal > 0.1 else INK, a)
                if reveal > 0.1:                       # underline the significant digits
                    uw = cw * 0.7
                    d.rounded_rectangle([x + (cw - uw) / 2, y + 220, x + (cw + uw) / 2, y + 230],
                                        radius=4, fill=_blend(LIME, int(255 * reveal)))
            else:
                dim = 255 - int(150 * reveal)          # fade the non-significant digits back
                _text_a(d, (x, y), c, bf, INK if reveal < 0.1 else MUT, min(int(255 * appear), dim))
            x += cw
        # the count
        ca = _ease(max(0, (t01 - 0.6) / 0.35))
        if ca > 0.02:
            txt = f"{count} significant figure" + ("s" if count != 1 else "")
            tw = d.textlength(txt, font=tag)
            _text_a(d, ((W - tw) / 2, y + 320), txt, tag, LIME, int(255 * ca))
        return img
    return _encode(draw, seconds, dest)


def render_stat(value, label, dest, seconds=4.0):
    """One big number/term that pops, with a caption — for a key fact/stat."""
    from PIL import ImageDraw
    lf = _font(44, bold=False)

    def draw(t01, i, n):
        img, d = _bg()
        a = _ease(min(1, t01 / 0.4)); scale = 0.7 + 0.3 * a
        vf = _font(int(180 * scale))
        vw = d.textlength(value, font=vf)
        _text_a(d, ((W - vw) // 2, H // 2 - 150), value, vf, LIME, int(255 * a))
        la = _ease(max(0, (t01 - 0.25) / 0.4)); lw = d.textlength(label, font=lf)
        _text_a(d, ((W - lw) // 2, H // 2 + 70), label, lf, INK, int(235 * la))
        return img
    return _encode(draw, seconds, dest)


# ── alpha-aware text/shape helpers (blend toward BG so 'fade' works on opaque frames) ──
def _blend(c, alpha):
    a = max(0, min(255, alpha)) / 255.0
    return tuple(int(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


# Greek + math glyph fallback — matplotlib's bundled DejaVu (guaranteed on prod), else system.
_DEJAVU = (_mpl_dejavu("DejaVuSans-Bold.ttf")
           if os.path.exists(_mpl_dejavu("DejaVuSans-Bold.ttf") or "")
           else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
_CMAP_CACHE: dict = {}


def _covers(font, text):
    """True if `font` has a glyph for every non-space char in `text`. Montserrat lacks
    Greek (θ σ ε Δ) and math (∝ √ ≈ superscripts), which otherwise render as tofu boxes."""
    path = getattr(font, "path", None)
    if not path:
        return True
    cmap = _CMAP_CACHE.get(path)
    if cmap is None:
        try:
            from fontTools.ttLib import TTFont
            cmap = set(TTFont(path).getBestCmap().keys())
        except Exception:
            cmap = set()                     # can't introspect → assume covered
        _CMAP_CACHE[path] = cmap
    if not cmap:
        return True
    return all(c.isspace() or ord(c) in cmap for c in text)


def _text_a(d, xy, text, font, color, alpha):
    """Draw text; if the chosen face can't cover a char (e.g. a Greek/math symbol),
    fall back to DejaVu at the same size so nothing ever renders as a tofu box."""
    if text and not _covers(font, text) and os.path.exists(_DEJAVU):
        try:
            from PIL import ImageFont
            font = ImageFont.truetype(_DEJAVU, getattr(font, "size", 40))
        except Exception:
            pass
    d.text(xy, text, font=font, fill=_blend(color, alpha))


def _round_a(d, box, radius, fill, alpha, outline=None):
    d.rounded_rectangle(box, radius=radius, fill=_blend(fill, alpha),
                        outline=(_blend(outline, alpha) if outline else None), width=2 if outline else 1)
