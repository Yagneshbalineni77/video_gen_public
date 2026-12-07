"""Kinetic typography — premium animated text, drawn deterministically.

The point of this style is that WE own the text. Every other animation-text approach depends on a
model rendering letters, and this whole codebase now exists partly because model-drawn text
garbles ("Cp", "soun", "00"). Kinetic typography renders the exact words ourselves, letter-crisp,
so it is picture-perfect by construction and impossible to make cheap the Veo way. That is why it
is the best-fit premium style for UPSC quotes, definitions and key statements.

    {{kinetic: The Constitution is the *supreme* law of the land}}
    {{kinetic: Article 21 :: Right to Life *and* Personal Liberty}}

Words wrapped in *asterisks* are emphasised — larger, in the accent colour, landing a beat later
for punch. Lines are '::'-separated. Words reveal in a staggered rhythmic pop (scale + fade + a
small rise), never all at once, so it reads like spoken emphasis rather than a static slide.
"""
from __future__ import annotations

import re

from .motion_graphics import W, H, INK, TEAL, LIME, MUT, _font, _ease, _encode, _bg

_EMPH = re.compile(r"\*(.+?)\*")


def _tokens(line: str):
    """[(word, emphasised)] preserving order."""
    out, i = [], 0
    for m in _EMPH.finditer(line):
        for w in line[i:m.start()].split():
            out.append((w, False))
        for w in m.group(1).split():
            out.append((w, True))
        i = m.end()
    for w in line[i:].split():
        out.append((w, False))
    return out


def render_kinetic(text, dest, seconds=5.0):
    """Animated typography: words pop in on a rhythm, emphasis words larger + accent + delayed."""
    from PIL import ImageDraw, Image

    raw_lines = [seg.strip() for seg in (text or "").split("::") if seg.strip()] or [""]
    base, emph = 88, 112
    md = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    fb, fe = _font(base), _font(emph)

    # lay out every word: (x, y, word, is_emph, order-index) — wrap to the frame width
    words, order = [], 0
    max_w = W - 320
    line_h = int(emph * 1.28)
    laid: list[list] = []
    for ln in raw_lines:
        toks = _tokens(ln)
        # greedy wrap this logical line into rows
        rows, row, rw = [], [], 0
        space = md.textlength(" ", font=fb)
        for w, e in toks:
            f = fe if e else fb
            ww = md.textlength(w, font=f)
            if row and rw + space + ww > max_w:
                rows.append(row); row, rw = [], 0
            row.append((w, e, ww)); rw += (space if len(row) > 1 else 0) + ww
        if row:
            rows.append(row)
        laid.extend(rows)

    total_h = len(laid) * line_h
    y = (H - total_h) // 2 + int(emph * 0.5)
    for row in laid:
        rw = sum(ww for _, _, ww in row) + md.textlength(" ", font=fb) * (len(row) - 1)
        x = (W - rw) // 2
        for w, e, ww in row:
            words.append((x, y, w, e, order)); order += 1
            x += ww + md.textlength(" ", font=fb)
        y += line_h
    nwords = max(1, len(words))

    def draw(t01, i, n):
        img, d = _bg()
        # rhythm: each word gets its own reveal window, staggered; whole thing done by ~78%
        span = 0.78
        per = span / nwords
        for (x, y0, w, e, k) in words:
            start = k * per + (0.10 if e else 0.0)         # emphasis lands a beat later
            a = _ease(max(0.0, min(1.0, (t01 - start) / max(1e-3, per * 3.2))))
            if a <= 0.01:
                continue
            f = _font(int((emph if e else base)))
            col = LIME if e else INK
            rise = int(26 * (1 - a))                        # small upward settle
            alpha = int(255 * a)
            # subtle scale pop via drawing at the settled position; PIL text has no transform,
            # so the "pop" is carried by the fade + rise, which reads clean at 25fps.
            if e:                                           # faint glow behind emphasis words
                d.text((x + 2, y0 - f.size + rise + 2), w, font=f, fill=(40, 70, 30))
            _tint = tuple(int(c * a + 10 * (1 - a)) for c in col)
            d.text((x, y0 - f.size + rise), w, font=f, fill=_tint)
        # a thin accent underline sweeps in under the block once words are mostly up
        if t01 > 0.5:
            uw = int((W - 320) * _ease((t01 - 0.5) / 0.35))
            uy = (H + total_h) // 2 + 36
            d.rounded_rectangle([160, uy, 160 + uw, uy + 7], radius=3, fill=TEAL)
        return img

    return _encode(draw, seconds, dest)
