"""
Whiteboard hand-writing renderer — the VideoScribe / RSA-Animate look, done deterministically.

A real hand + marker (assets/hand_marker.png) rides the leading edge of a left-to-right
"write-on" reveal, so text and formulas appear as if a hand is drawing them on a white board.
No Veo (so numbers/equations never hallucinate) and glyph-safe fonts (so ½ ² √ π render true,
no tofu). This is a whole visual MODE a scene can use instead of the dark 3B1B animation style.

Public: whiteboard_write(dest, lines, title=None, seconds=None, fps=30) -> Path | None
    lines  — list of strings (formulas / statements) written one after another
    title  — optional heading written first, in marker-blue

The illusion is the standard one every whiteboard tool uses: a horizontal wipe reveals each line
while the marker nib sits exactly at the wipe edge. Convincing, and needs no per-letter stroke
data. Diagrams can be layered on the same board later via draw-on reveal.
"""
from __future__ import annotations

import math
import functools
import os
import subprocess
from utils.ffmpeg_helpers import venc   # NVENC where the GPU has one, else libx264
import tempfile
from pathlib import Path

_HAND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "hand_marker.png")
_NIB = (0.4101, 0.0)          # marker-tip position inside the hand PNG (fraction of w, h)


def _ease(t):
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3

_BOARD = (252, 252, 250)      # near-white board
_INK = (24, 32, 44)           # marker black
_BLUE = (31, 111, 235)        # marker blue (title / accents)
_RED = (214, 66, 66)          # marker red (emphasis)

# Chalkboard palette — the classic UPSC-coaching board.
_CHALKBOARD = (28, 43, 37)    # deep slate-green
_CHALK = (236, 240, 230)      # soft chalk white (never pure white — chalk isn't)
_CHALK_YELLOW = (240, 224, 128)  # the pale-yellow chalk every teacher uses for headings


@functools.lru_cache(maxsize=4)
def _chalk_board(w, h):
    """A dark-green board with a faint chalk-dust vignette + micro-noise, so it reads as a real
    slate surface, not a flat fill. Cached — the texture is identical every frame."""
    from PIL import Image
    import numpy as np
    rng = np.random.default_rng(7)                          # fixed seed → deterministic
    base = np.array(_CHALKBOARD, dtype=np.float32)
    noise = rng.normal(0, 5.0, (h, w, 1)).astype(np.float32)   # subtle slate grain
    arr = np.clip(base[None, None, :] + noise, 0, 255)
    # soft radial lightening toward the centre — a used, wiped-down board
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    arr += (np.clip(1 - r, 0, 1)[..., None] * 10.0)
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def _dejavu(size, bold=True):
    """Glyph-safe font — matplotlib's bundled DejaVu covers Greek/math (½ ² √ π ·), present on
    every box incl. prod Docker. Single font per element keeps write-on measurement exact."""
    from PIL import ImageFont
    import matplotlib
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name), size)


def _line_tile(text, font, color):
    """Render one line to its own tight RGBA tile (ink on transparent) for width-cropped reveal."""
    from PIL import Image, ImageDraw
    tmp = Image.new("RGBA", (10, 10)); d = ImageDraw.Draw(tmp)
    l, t, r, b = d.textbbox((0, 0), text, font=font)
    w, h = max(1, r - l), max(1, b - t)
    tile = Image.new("RGBA", (w + 6, h + 6), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((3 - l, 3 - t), text, font=font, fill=color)
    return tile


def blackboard_write(dest, lines, title=None, image=None, seconds=None, fps=30,
                     W=1920, H=1080, font_size=76):
    """Chalk-write `lines` (+ optional `title`) onto a real green blackboard, a hand riding the
    nib — the classic UPSC-coaching look, done deterministically so the text never garbles.

    image: optional path to a photo/diagram to PIN to the right of the board (a taped-up visual),
    with the text written on the left. This is the "not just text — images too" the reel needs:
    a real picture on the board while the teacher writes beside it. None → text uses the full width.
    """
    from PIL import Image
    lines = [str(x) for x in (lines or []) if str(x).strip()]
    if not lines and not title:
        return None

    tf = _dejavu(int(font_size * 1.14), bold=True)
    lf = _dejavu(font_size, bold=True)

    # if an image is pinned, the writing column is the LEFT ~56% of the board
    pin = None
    text_left, text_right = 150, W - 150
    if image:
        try:
            im = Image.open(image).convert("RGB")
            panel_w = int(W * 0.40)
            panel_h = int(panel_w * im.height / im.width)
            if panel_h > H - 260:
                panel_h = H - 260; panel_w = int(panel_h * im.width / im.height)
            im = im.resize((panel_w, panel_h), Image.LANCZOS)
            px = W - panel_w - 110
            py = (H - panel_h) // 2
            pin = (im, px, py)
            text_right = px - 70                       # keep text clear of the picture
        except Exception:
            pin = None

    items = []
    margin = text_left
    col_w = text_right - text_left
    # Shrink the body font until the widest line fits the writing column, so text never runs into
    # the pinned image (or off the board). Uniform size keeps the handwriting consistent.
    from PIL import ImageDraw as _ID
    _md = _ID.Draw(Image.new("RGB", (8, 8)))
    fs = font_size
    while fs > 40 and max(_md.textlength(ln, font=_dejavu(fs, True)) for ln in lines) > col_w:
        fs -= 4
    lf = _dejavu(fs, bold=True)
    tf = _dejavu(int(fs * 1.14), bold=True)
    y = 200
    if title:
        tile = _line_tile(title, tf, _CHALK_YELLOW)
        items.append((tile, margin, y)); y += tile.height + 66
    for ln in lines:
        tile = _line_tile(ln, lf, _CHALK)
        items.append((tile, margin, y)); y += tile.height + 54
    block_h = (items[-1][1 + 1] + items[-1][0].height) - items[0][2]
    shift = max(0, (H - block_h) // 2 - items[0][2])
    items = [(t, x, yy + shift) for (t, x, yy) in items]

    total_ink = sum(t.width for (t, _, _) in items)
    if seconds is None:
        seconds = max(2.6, min(11.0, total_ink / 330.0 + 1.0))   # faster write-on (was a crawl)
    N = int(seconds * fps)
    write_frames = int(N * 0.74); hold = N - write_frames

    hand = Image.open(_HAND).convert("RGBA")
    hand_h = int(font_size * 4.6)
    hand = hand.resize((int(hand.width * hand_h / hand.height), hand_h), Image.LANCZOS)
    nib_x, nib_y = int(_NIB[0] * hand.width), int(_NIB[1] * hand.height)

    board_bg = _chalk_board(W, H)
    tmpdir = Path(tempfile.mkdtemp(prefix="bb_"))
    try:
        for i in range(N):
            board = board_bg.convert("RGBA").copy()
            if pin:                                    # the taped-up picture, with a chalk frame
                im, px, py = pin
                from PIL import ImageDraw
                ImageDraw.Draw(board).rectangle(
                    [px - 8, py - 8, px + im.width + 8, py + im.height + 8], outline=_CHALK, width=3)
                board.paste(im, (px, py))
            revealed = min(total_ink, total_ink * (i / max(1, write_frames)))
            cum = 0.0; pen = None
            for (tile, x, ytop) in items:
                w = tile.width
                if revealed >= cum + w:
                    board.alpha_composite(tile, (x, ytop))
                elif revealed > cum:
                    cw = int(revealed - cum)
                    if cw > 0:
                        board.alpha_composite(tile.crop((0, 0, cw, tile.height)), (x, ytop))
                    pen = (x + cw, ytop + int(tile.height * 0.42))
                cum += w
            if pen is None and revealed >= total_ink:
                lift = min(1.0, (i - write_frames) / max(1, hold))
                board.alpha_composite(hand, (W - hand.width + int(160 * lift), H - hand.height + int(120 * lift)))
            elif pen is not None:
                board.alpha_composite(hand, (pen[0] - nib_x, pen[1] - nib_y))
            board.convert("RGB").save(tmpdir / f"f{i:05d}.png")

        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-framerate", str(fps), "-i", str(tmpdir / "f%05d.png"),
                        *venc(19), "-pix_fmt", "yuv420p", "-r", str(fps), str(dest)],
                       capture_output=True, check=True)
        return Path(dest) if Path(dest).exists() else None
    finally:
        for p in tmpdir.glob("*.png"):
            p.unlink(missing_ok=True)
        tmpdir.rmdir()


def whiteboard_write(dest, lines, title=None, seconds=None, fps=30,
                     W=1920, H=1080, font_size=78):
    """Write `lines` (and optional `title`) onto a white board with a hand+marker drawing them."""
    from PIL import Image
    lines = [str(x) for x in (lines or []) if str(x).strip()]
    if not lines and not title:
        return None

    # ── lay the board out: title (marker-blue, larger) then the lines ──
    tf = _dejavu(int(font_size * 1.15), bold=True)
    lf = _dejavu(font_size, bold=True)
    items = []                      # (tile, x, y_top, color)
    margin = 200
    y = 210
    if title:
        tile = _line_tile(title, tf, _BLUE)
        items.append((tile, margin, y)); y += tile.height + 70
        y += 20
    for ln in lines:
        tile = _line_tile(ln, lf, _INK)
        items.append((tile, margin, y)); y += tile.height + 60
    # vertically centre the block if it's short
    block_h = (items[-1][2] + items[-1][0].height) - items[0][2]
    shift = max(0, (H - block_h) // 2 - items[0][2])
    items = [(t, x, yy + shift) for (t, x, yy) in items]

    total_ink = sum(t.width for (t, _, _) in items)
    if seconds is None:
        seconds = max(2.6, min(11.0, total_ink / 330.0 + 0.9))   # faster write-on (was a crawl)   # ~write speed + tail
    N = int(seconds * fps)
    write_frames = int(N * 0.74)
    hold = N - write_frames

    # ── hand, scaled so it reads like a real hand against the text ──
    hand = Image.open(_HAND).convert("RGBA")
    hand_h = int(font_size * 4.6)
    hand = hand.resize((int(hand.width * hand_h / hand.height), hand_h), Image.LANCZOS)
    nib_x, nib_y = int(_NIB[0] * hand.width), int(_NIB[1] * hand.height)

    tmpdir = Path(tempfile.mkdtemp(prefix="wb_"))
    try:
        for i in range(N):
            board = Image.new("RGBA", (W, H), _BOARD + (255,))
            revealed = min(total_ink, total_ink * (i / max(1, write_frames)))
            cum = 0.0
            pen = None                      # (x, y) writing point of the active line
            for (tile, x, ytop) in items:
                w = tile.width
                if revealed >= cum + w:                      # fully written
                    board.alpha_composite(tile, (x, ytop))
                elif revealed > cum:                         # currently being written
                    cw = int(revealed - cum)
                    if cw > 0:
                        board.alpha_composite(tile.crop((0, 0, cw, tile.height)), (x, ytop))
                    pen = (x + cw, ytop + int(tile.height * 0.42))
                cum += w
            if pen is None and revealed >= total_ink:        # done → park hand bottom-right, lifting away
                lift = min(1.0, (i - write_frames) / max(1, hold))
                hx = W - hand.width + int(160 * lift)
                hy = H - hand.height + int(120 * lift)
                board.alpha_composite(hand, (hx, hy))
            elif pen is not None:
                board.alpha_composite(hand, (pen[0] - nib_x, pen[1] - nib_y))
            board.convert("RGB").save(tmpdir / f"f{i:05d}.png")

        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-y", "-framerate", str(fps), "-i", str(tmpdir / "f%05d.png"),
               *venc(19), "-pix_fmt", "yuv420p", "-r", str(fps), str(dest)]
        subprocess.run(cmd, capture_output=True, check=True)
        return Path(dest) if Path(dest).exists() else None
    finally:
        for p in tmpdir.glob("*.png"):
            p.unlink(missing_ok=True)
        tmpdir.rmdir()


def _probe(path):
    """(width, height, fps, nframes) of a video via ffprobe."""
    import json
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames,duration", str(path)],
        capture_output=True, text=True).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    fps = float(num) / float(den or 1)
    nframes = int(s.get("nb_frames") or round(float(s.get("duration", 0)) * fps)) or 1
    return int(s["width"]), int(s["height"]), fps, nframes


def _region_stats(gray, x0, y0, x1, y1):
    """(busyness, brightness) of a region — gradient energy for 'how much content is here', and
    mean luminance (0–1) because light ink needs a dark backing to stay legible on bright areas."""
    import numpy as np
    reg = gray[max(0, y0):y1, max(0, x0):x1]
    if reg.size < 4:
        return 1e9, 1.0
    gy, gx = np.gradient(reg.astype(np.float32))
    return float(np.hypot(gx, gy).mean()), float(reg.mean() / 255.0)


def _place_block(gray, bw, bh, margin=70, bottom_reserve=0):
    """Find the best region for a bw×bh block — emptiest AND darkest (best for light ink).
    `bottom_reserve` px at the bottom are never used: Phase 4 burns the subtitles there AFTER this
    runs, so the "emptiest" spot was often exactly the subtitle band and the two collided.
    Returns (x, y, busyness, brightness)."""
    import numpy as np
    H, W = gray.shape
    bw, bh = min(bw, W - 2 * margin), min(bh, H - 2 * margin - bottom_reserve)
    best = None
    for fy in np.linspace(margin, max(margin, H - bh - margin - bottom_reserve), 6):
        for fx in np.linspace(margin, max(margin, W - bw - margin), 7):
            x, y = int(fx), int(fy)
            # the brand watermark lives in the top-right corner (burned in later, like subtitles)
            if bottom_reserve and x + bw > W - int(W * 0.18) and y < int(H * 0.11):
                continue
            busy, bright = _region_stats(gray, x, y, x + bw, y + bh)
            score = busy + 9.0 * bright        # prefer empty + dark
            if best is None or score < best[0]:
                best = (score, x, y, busy, bright)
    return best[1], best[2], best[3], best[4]


# def handwrite_overlay(base, dest, lines, title=None, ink=(240, 244, 250),
#                       at=None, start=0.18, hold_tail=0.12, font_size=64, show_hand=False):
#     """Write `lines` onto an existing clip with a left-to-right WRITE-ON reveal — the formula
#     appears as if drawn, deterministically, so the maths on screen is never Veo-hallucinated.
#     `show_hand=False` (default) keeps just the clean write-on text; set True to also composite the
#     hand+marker riding the pen tip (the RSA-Animate look — reads more artificial, off by default).

#     Placement is ADAPTIVE: it scans the scene for the emptiest region and writes there. The panel
#     behind the text scales with how busy that spot is — a faint wash when there's open space, a
#     solid slid-in board when the scene is full (so it reads either way). Pass `at`=(fx,fy) to force
#     a spot; leave it None for auto."""
#     from PIL import Image, ImageDraw, ImageFilter
#     import numpy as np
#     lines = [str(x) for x in (lines or []) if str(x).strip()]
#     if not lines and not title:
#         return None
#     W, H, fps, N = _probe(base)

#     def _shadow_tile(text, font, color):
#         base_t = _line_tile(text, font, color)
#         pad = 8
#         canvas = Image.new("RGBA", (base_t.width + pad * 2, base_t.height + pad * 2), (0, 0, 0, 0))
#         sh = _line_tile(text, font, (0, 0, 0, 255)).filter(ImageFilter.GaussianBlur(4))
#         canvas.alpha_composite(sh, (pad, pad + 3))
#         canvas.alpha_composite(base_t, (pad, pad))
#         return canvas

#     tf = _dejavu(int(font_size * 1.12), bold=True)
#     lf = _dejavu(font_size, bold=True)
#     # build tiles laid out relative to (0,0); we choose the anchor after we know the block size
#     tiles, ry = [], 0
#     if title:
#         t = _shadow_tile(title, tf, (255, 255, 255)); tiles.append((t, 0, ry)); ry += t.height + 34
#     for ln in lines:
#         t = _shadow_tile(ln, lf, ink); tiles.append((t, 0, ry)); ry += t.height + 30
#     blk_w = max(t.width for (t, _, _) in tiles)
#     blk_h = tiles[-1][2] + tiles[-1][0].height
#     total_ink = sum(t.width for (t, _, _) in tiles)

#     hand = nib_x = nib_y = None
#     if show_hand:
#         hand = Image.open(_HAND).convert("RGBA")
#         hh = int(font_size * 4.6)
#         hand = hand.resize((int(hand.width * hh / hand.height), hh), Image.LANCZOS)
#         # pad with a transparent margin so per-frame rotation ABOUT THE NIB never clips the wrist
#         PAD = 110
#         padded = Image.new("RGBA", (hand.width + 2 * PAD, hand.height + 2 * PAD), (0, 0, 0, 0))
#         padded.alpha_composite(hand, (PAD, PAD))
#         nib_x = int(_NIB[0] * hand.width) + PAD
#         nib_y = int(_NIB[1] * hand.height) + PAD
#         hand = padded

#     w_start = int(N * start)
#     w_frames = max(1, int(N * (1 - start - hold_tail)))
#     slide_f = max(1, int(fps * 0.4))          # hand slides into / out of frame over ~0.4s

#     fdir = Path(tempfile.mkdtemp(prefix="ov_")); odir = Path(tempfile.mkdtemp(prefix="ob_"))
#     try:
#         subprocess.run(["ffmpeg", "-hwaccel", "cuda", "-y", "-i", str(base), str(fdir / "f%05d.png")],
#                        capture_output=True, check=True)
#         frames = sorted(fdir.glob("f*.png"))

#         # decide placement from the frame where writing begins (reserve room for text + the hand)
#         probe_fr = Image.open(frames[min(w_start, len(frames) - 1)]).convert("L")
#         gray = np.array(probe_fr)
#         if at is not None:
#             x0, y0 = int(at[0] * W), int(at[1] * H)
#             busy, bright = _region_stats(gray, x0, y0, x0 + blk_w, y0 + blk_h)
#         else:
#             hw = hand.width if hand else 0                 # reserve extra room for the hand only if shown
#             hgt = hand.height if hand else int(font_size * 1.2)
#             rw = min(W - 140, blk_w + int(hw * 0.45))
#             rh = min(H - 140, blk_h + int(hgt * 0.55))
#             x0, y0, busy, bright = _place_block(gray, rw, rh)
#         items = [(t, x0 + dx, y0 + dy) for (t, dx, dy) in tiles]
#         # panel opacity scales with BOTH content and brightness: faint wash on a dark empty spot →
#         # solid slid-in board when the scene is busy or bright (so light ink always reads)
#         need = max((busy - 3.0) / 9.0, (bright - 0.32) / 0.45)
#         panel_a = int(np.clip(need, 0, 1) * 205) + 40
#         board = panel_a > 150

#         last_pen = (x0 + blk_w, y0 + blk_h)
#         for i, fp in enumerate(frames):
#             fr = Image.open(fp).convert("RGBA")
#             wf = i - w_start
#             if wf > 0:
#                 prog = wf / w_frames
#                 revealed = min(total_ink, total_ink * _ease(min(1.0, prog)))
#                 revealed = (int(revealed) // 9) * 9          # stroke-step: ink lands in little jumps
#                 ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
#                 d = ImageDraw.Draw(ov)
#                 rect = [x0 - 40, y0 - 34, x0 + blk_w + 40, y0 + blk_h + 34]
#                 d.rounded_rectangle(rect, 28, fill=(9, 13, 22, panel_a))
#                 if board:                                   # reads as a real slid-in board
#                     d.rounded_rectangle(rect, 28, outline=(80, 96, 120, 230), width=3)
#                 fr.alpha_composite(ov if board else ov.filter(ImageFilter.GaussianBlur(2)))
#                 cum = 0.0; pen = None
#                 for (t, tx, ty) in items:
#                     w = t.width
#                     if revealed >= cum + w:
#                         fr.alpha_composite(t, (tx, ty))
#                     elif revealed > cum:
#                         cw = int(revealed - cum)
#                         if cw > 0:
#                             fr.alpha_composite(t.crop((0, 0, cw, t.height)), (tx, ty))
#                         pen = (tx + cw + 5, ty + int(t.height * 0.42)); break   # nib leads the ink
#                     cum += w
#                 if show_hand and pen is not None:
#                     last_pen = pen
#                     # write-rock: rotate the hand ABOUT THE NIB so the tip stays planted while the
#                     # wrist rocks — the thing that reads as "writing" not "sliding". + tiny x-jitter.
#                     ph = revealed / 22.0
#                     ang = math.sin(ph * 1.15) * 3.2 + math.sin(ph * 2.4) * 1.3
#                     jit = math.sin(ph * 1.7) * 2.2
#                     slide = 1.0 - _ease(wf / slide_f)        # slide in from off bottom-right
#                     ox, oy = slide * 300, slide * 210
#                     hnd = hand.rotate(ang, resample=Image.BICUBIC, center=(nib_x, nib_y), expand=False)
#                     fr.alpha_composite(hnd, (int(pen[0] - nib_x + jit + ox), int(pen[1] - nib_y + oy)))
#                 elif show_hand:                              # all written → hand slides back out
#                     out_p = _ease((wf - w_frames) / slide_f)
#                     if out_p < 1.0:
#                         fr.alpha_composite(hand, (int(last_pen[0] - nib_x + out_p * 340),
#                                                   int(last_pen[1] - nib_y + out_p * 240)))
#             fr.convert("RGB").save(odir / f"o{i:05d}.png")
#         Path(dest).parent.mkdir(parents=True, exist_ok=True)
#         subprocess.run(["ffmpeg", "-y", "-framerate", str(fps), "-i", str(odir / "o%05d.png"),
#                         "-c:v", "h264_nvenc", "-preset", "p4","-cq", "19", "-pix_fmt", "yuv420p", str(dest)],
#                        capture_output=True, check=True)
#         return Path(dest) if Path(dest).exists() else None
#     finally:
#         for d in (fdir, odir):
#             for p in d.glob("*.png"):
#                 p.unlink(missing_ok=True)
#             d.rmdir()
def handwrite_overlay(base, dest, lines, title=None, ink=(240, 244, 250),
                      at=None, start=0.18, hold_tail=0.12, font_size=64, show_hand=False):
    """Write `lines` onto an existing clip with a left-to-right WRITE-ON reveal — the formula
    appears as if drawn, deterministically, so the maths on screen is never Veo-hallucinated.
    `show_hand=False` (default) keeps just the clean write-on text; set True to also composite the
    hand+marker riding the pen tip (the RSA-Animate look — reads more artificial, off by default).

    Placement is ADAPTIVE: it scans the scene for the emptiest region and writes there. The panel
    behind the text scales with how busy that spot is — a faint wash when there's open space, a
    solid slid-in board when the scene is full (so it reads either way). Pass `at`=(fx,fy) to force
    a spot; leave it None for auto."""
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np
    lines = [str(x) for x in (lines or []) if str(x).strip()]
    if not lines and not title:
        return None
    W, H, fps, N = _probe(base)

    def _shadow_tile(text, font, color):
        base_t = _line_tile(text, font, color)
        pad = 8
        canvas = Image.new("RGBA", (base_t.width + pad * 2, base_t.height + pad * 2), (0, 0, 0, 0))
        sh = _line_tile(text, font, (0, 0, 0, 255)).filter(ImageFilter.GaussianBlur(4))
        canvas.alpha_composite(sh, (pad, pad + 3))
        canvas.alpha_composite(base_t, (pad, pad))
        return canvas

    # build tiles laid out relative to (0,0); we choose the anchor after we know the block size.
    # Shrink the font until the block fits inside the frame margins + panel padding — a fixed 64 px
    # pushed long labels ("Potassium Chloride (KCl)") off the right edge.
    max_w = W - 2 * 70 - 2 * 40
    while True:
        tf = _dejavu(int(font_size * 1.12), bold=True)
        lf = _dejavu(font_size, bold=True)
        tiles, ry = [], 0
        if title:
            t = _shadow_tile(title, tf, (255, 255, 255)); tiles.append((t, 0, ry)); ry += t.height + 34
        for ln in lines:
            t = _shadow_tile(ln, lf, ink); tiles.append((t, 0, ry)); ry += t.height + 30
        if max(t.width for (t, _, _) in tiles) <= max_w or font_size <= 30:
            break
        font_size -= 6
    blk_w = max(t.width for (t, _, _) in tiles)
    blk_h = tiles[-1][2] + tiles[-1][0].height
    total_ink = sum(t.width for (t, _, _) in tiles)

    hand = nib_x = nib_y = None
    if show_hand:
        hand = Image.open(_HAND).convert("RGBA")
        hh = int(font_size * 4.6)
        hand = hand.resize((int(hand.width * hh / hand.height), hh), Image.LANCZOS)
        # pad with a transparent margin so per-frame rotation ABOUT THE NIB never clips the wrist
        PAD = 110
        padded = Image.new("RGBA", (hand.width + 2 * PAD, hand.height + 2 * PAD), (0, 0, 0, 0))
        padded.alpha_composite(hand, (PAD, PAD))
        nib_x = int(_NIB[0] * hand.width) + PAD
        nib_y = int(_NIB[1] * hand.height) + PAD
        hand = padded

    w_start = int(N * start)
    w_frames = max(1, int(N * (1 - start - hold_tail)))
    slide_f = max(1, int(fps * 0.4))          # hand slides into / out of frame over ~0.4s

    fdir = Path(tempfile.mkdtemp(prefix="ov_")); odir = Path(tempfile.mkdtemp(prefix="ob_"))
    enc = None
    try:
        # frames come out as uncompressed BMP: lossless like the PNGs before (the same pixels), without compressing
        # ~200 full-HD frames
        subprocess.run(["ffmpeg", "-y", "-i", str(base), str(fdir / "f%05d.bmp")],
                       capture_output=True, check=True)
        frames = sorted(fdir.glob("f*.bmp"))

        # decide placement from the frame where writing begins (reserve room for text + the hand)
        probe_fr = Image.open(frames[min(w_start, len(frames) - 1)]).convert("L")
        gray = np.array(probe_fr)
        if at is not None:
            x0, y0 = int(at[0] * W), int(at[1] * H)
            busy, bright = _region_stats(gray, x0, y0, x0 + blk_w, y0 + blk_h)
        else:
            hw = hand.width if hand else 0                 # reserve extra room for the hand only if shown
            hgt = hand.height if hand else int(font_size * 1.2)
            rw = min(W - 140, blk_w + int(hw * 0.45))
            rh = min(H - 140, blk_h + int(hgt * 0.55))
            x0, y0, busy, bright = _place_block(gray, rw, rh, bottom_reserve=int(H * 0.24))
        items = [(t, x0 + dx, y0 + dy) for (t, dx, dy) in tiles]
        # panel opacity scales with BOTH content and brightness: faint wash on a dark empty spot →
        # solid slid-in board when the scene is busy or bright (so light ink always reads)
        need = max((busy - 3.0) / 9.0, (bright - 0.32) / 0.45)
        panel_a = int(np.clip(need, 0, 1) * 205) + 40
        board = panel_a > 150

        last_pen = (x0 + blk_w, y0 + blk_h)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        # frames go straight to the encoder as raw RGB — the same input it got from the PNG files it used to
        # read (verified byte-identical output), without writing and compressing ~200 full-HD frames to disk
        enc = subprocess.Popen(["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                                "-framerate", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)],
                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        panel = None                                        # the same on every frame: drawn (and blurred) once
        for i, fp in enumerate(frames):
            fr = Image.open(fp).convert("RGBA")
            wf = i - w_start
            if wf > 0:
                prog = wf / w_frames
                revealed = min(total_ink, total_ink * _ease(min(1.0, prog)))
                revealed = (int(revealed) // 9) * 9          # stroke-step: ink lands in little jumps
                if panel is None:
                    ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
                    d = ImageDraw.Draw(ov)
                    rect = [x0 - 40, y0 - 34, x0 + blk_w + 40, y0 + blk_h + 34]
                    d.rounded_rectangle(rect, 28, fill=(9, 13, 22, panel_a))
                    if board:                               # reads as a real slid-in board
                        d.rounded_rectangle(rect, 28, outline=(80, 96, 120, 230), width=3)
                    panel = ov if board else ov.filter(ImageFilter.GaussianBlur(2))
                fr.alpha_composite(panel)
                cum = 0.0; pen = None
                for (t, tx, ty) in items:
                    w = t.width
                    if revealed >= cum + w:
                        fr.alpha_composite(t, (tx, ty))
                    elif revealed > cum:
                        cw = int(revealed - cum)
                        if cw > 0:
                            fr.alpha_composite(t.crop((0, 0, cw, t.height)), (tx, ty))
                        pen = (tx + cw + 5, ty + int(t.height * 0.42)); break   # nib leads the ink
                    cum += w
                if show_hand and pen is not None:
                    last_pen = pen
                    # write-rock: rotate the hand ABOUT THE NIB so the tip stays planted while the
                    # wrist rocks — the thing that reads as "writing" not "sliding". + tiny x-jitter.
                    ph = revealed / 22.0
                    ang = math.sin(ph * 1.15) * 3.2 + math.sin(ph * 2.4) * 1.3
                    jit = math.sin(ph * 1.7) * 2.2
                    slide = 1.0 - _ease(wf / slide_f)        # slide in from off bottom-right
                    ox, oy = slide * 300, slide * 210
                    hnd = hand.rotate(ang, resample=Image.BICUBIC, center=(nib_x, nib_y), expand=False)
                    fr.alpha_composite(hnd, (int(pen[0] - nib_x + jit + ox), int(pen[1] - nib_y + oy)))
                elif show_hand:                              # all written → hand slides back out
                    out_p = _ease((wf - w_frames) / slide_f)
                    if out_p < 1.0:
                        fr.alpha_composite(hand, (int(last_pen[0] - nib_x + out_p * 340),
                                                  int(last_pen[1] - nib_y + out_p * 240)))
            enc.stdin.write(fr.convert("RGB").tobytes())
        enc.stdin.close()
        if enc.wait() != 0:
            raise subprocess.CalledProcessError(enc.returncode, "ffmpeg (overlay encode)")
        return Path(dest) if Path(dest).exists() else None
    finally:
        if enc is not None and enc.poll() is None:          # an error mid-loop: never leave the encoder running
            enc.kill()
            enc.wait()
        for d in (fdir, odir):
            for p in [*d.glob("*.bmp"), *d.glob("*.png")]:
                p.unlink(missing_ok=True)
            d.rmdir()
