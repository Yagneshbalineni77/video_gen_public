"""Broadcast compositor (1920×1080) — the news-anchor persona.

Layouts per beat:
  anchor   the anchor at the desk, full frame (slow push-in); name strap on the first and last beat
  ots      anchor full frame + an over-the-shoulder graphic box (footage / diagram) top-right
  double   branded backdrop, two boxes: the anchor (left) and the footage (right)
  visual   the footage / diagram full screen, headline strap in the lower third — the anchor's voice carries on
Always on: the DEXTORA NEWS · SCIENCE DESK bug, a caption bar and a scrolling ticker.
"""
from __future__ import annotations

import logging
import math
import re
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from dextora_cut.compose import Reader, chunks, content_box, ease, font, fnt_for, hand_circle, lerp, paste_card, spring

log = logging.getLogger(__name__)
W, H, FPS = 1920, 1080, 30

NAVY = (9, 22, 52)
NAVY2 = (20, 44, 96)
RED = (215, 38, 61)
WHITE = (255, 255, 255)
INK = (16, 16, 20)
GOLD = (255, 196, 61)
VIOLET = (123, 97, 255)

OTS_BOX = (1130, 110, 1130 + 700, 110 + 394)
LEFT_BOX = (90, 170, 90 + 820, 170 + 640)
RIGHT_BOX = (950, 170, 950 + 880, 170 + 495)
TICKER_H = 64
CAP_Y = H - TICKER_H - 74


@lru_cache(maxsize=1)
def backdrop() -> Image.Image:
    """Branded studio backdrop for the double box: deep navy gradient with fine diagonal lines."""
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(NAVY2, NAVY)))
    for x in range(-H, W, 48):
        d.line([(x, H), (x + H, 0)], fill=(28, 52, 104), width=1)
    return im


DESK = {"name": "SCIENCE DESK"}


def bug(canvas: Image.Image) -> None:
    d = ImageDraw.Draw(canvas)
    f1, f2 = font(30, "ExtraBold"), font(26, "SemiBold")
    t1, t2 = "DEXTORA NEWS", DESK["name"]
    w1, w2 = f1.getlength(t1) + 36, f2.getlength(t2) + 36
    d.rectangle([60, 50, 60 + w1, 100], fill=RED)
    d.text((78, 57), t1, font=f1, fill=WHITE)
    d.rectangle([60 + w1, 50, 60 + w1 + w2, 100], fill=NAVY)
    d.text((60 + w1 + 18, 60), t2, font=f2, fill=WHITE)
    # a small live dot
    fe = font(24, "Bold")
    ex = W - 60 - fe.getlength("EXPLAINER")
    d.rectangle([ex - 44, 50, W - 44, 100], fill=NAVY)
    d.ellipse([ex - 30, 66, ex - 12, 84], fill=RED)
    d.text((ex, 61), "EXPLAINER", font=fe, fill=WHITE)


def ticker(canvas: Image.Image, g: float, items: list[str]) -> None:
    d = ImageDraw.Draw(canvas)
    y0 = H - TICKER_H
    d.rectangle([0, y0, W, H], fill=NAVY)
    label = "LATEST"
    fl = font(28, "ExtraBold")
    lw = int(fl.getlength(label)) + 48
    f = font(28, "SemiBold")
    text = "   •   ".join(items) + "   •   "
    tw = f.getlength(text)
    x = lw + 20 - (g * 140) % tw
    while x < W:
        d.text((x, y0 + 16), text, font=f, fill=WHITE)
        x += tw
    d.rectangle([0, y0, lw, H], fill=RED)
    d.text((24, y0 + 16), label, font=fl, fill=WHITE)


def strap(canvas: Image.Image, title: str, sub: str, k: float, y: int = 760) -> None:
    """Lower-third: a red tab grows, then the white title bar slides out of it."""
    if k <= 0:
        return
    d = ImageDraw.Draw(canvas)
    ft, fs = fnt_for(title, 50, "ExtraBold"), fnt_for(sub, 32, "SemiBold")
    tw = max(ft.getlength(title), fs.getlength(sub)) + 80
    grow = ease(min(1.0, k / 0.45))
    x0 = 90
    d.rectangle([x0, y, x0 + 16, y + 130], fill=RED)
    w = int(tw * grow)
    if w > 10:
        bar = Image.new("RGB", (int(tw), 130), WHITE)
        bd = ImageDraw.Draw(bar)
        bd.rectangle([0, 82, tw, 130], fill=NAVY)
        bd.text((28, 14), title, font=ft, fill=INK)
        bd.text((28, 88), sub, font=fs, fill=WHITE)
        canvas.paste(bar.crop((0, 0, w, 130)), (x0 + 16, y))


def caption_bar(canvas: Image.Image, text: str, keywords: list[str]) -> None:
    f = font(40, "Bold")
    kw = {w.lower().strip(".,;:?!") for kk in keywords for w in kk.split()}
    words = text.split()
    gap = f.getlength(" ")
    total = sum(f.getlength(w) for w in words) + gap * (len(words) - 1)
    layer = Image.new("RGBA", (int(total) + 48, 64), (9, 22, 52, 200))
    d = ImageDraw.Draw(layer)
    x = 24
    for w in words:
        hot = w.lower().strip(".,;:?!") in kw
        d.text((x, 8), w, font=f, fill=GOLD if hot else WHITE)
        x += f.getlength(w) + gap
    canvas.paste(layer, ((W - layer.width) // 2, CAP_Y - 32), layer)


def render(beats: list[dict], audio: dict[int, Path], presenter: dict[int, Path], footage: dict[int, Path],
           diagram: dict[int, Path], dest: Path, name: str, role: str, ticker_items: list[str]) -> Path:
    DESK["name"] = role.upper()
    durs = {b["beat"]: (lambda w: w.getnframes() / w.getframerate())(wave.open(str(audio[b["beat"]])))
            for b in beats}
    starts, t = {}, 0.0
    for b in beats:
        starts[b["beat"]] = t; t += durs[b["beat"]]
    n_frames = int(math.ceil(t * FPS))
    narr = dest.with_suffix(".narration.wav")
    with wave.open(str(narr), "wb") as out:
        for i, b in enumerate(beats):
            w = wave.open(str(audio[b["beat"]]))
            if i == 0:
                out.setparams(w.getparams())
            out.writeframes(w.readframes(w.getnframes()))
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", str(narr), "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
                            "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                            "-shortest", str(dest)], stdin=subprocess.PIPE)
    events: list[tuple[float, str]] = []
    try:
        for bi, b in enumerate(beats):
            n, dur, st = b["beat"], durs[b["beat"]], starts[b["beat"]]
            lay = b["layout"]
            src = footage.get(n) if b["info"] == "footage" else diagram.get(n) if b["info"] == "diagram" else None
            if lay in ("ots", "double", "visual") and src is None:
                lay = "anchor"
            if lay not in ("visual", "graphic") and n not in presenter:
                # no clean take of the anchor for this beat: show the visual, or a branded slate — never a glitch
                lay = "visual" if src else "slate"
            pres = Reader(presenter[n], (W, H), fit="cover") if n in presenter and lay not in ("visual", "graphic") else None
            if lay == "ots":
                vbox = OTS_BOX
            elif lay == "double":
                vbox = RIGHT_BOX
            else:
                vbox = (0, 0, W, H)
            vis = None
            if src is not None and lay != "anchor":
                crop = None
                if b["info"] == "diagram":
                    x0, y0, cw, ch, _, _ = content_box(src)
                    crop = (x0, y0, cw, ch)
                vis = Reader(src, (vbox[2] - vbox[0], vbox[3] - vbox[1]),
                             fit="cover" if b["info"] == "footage" else "fit", crop=crop)
            caps = chunks(re.sub(r"\s+", " ", b["narration"]), dur, 0.0)
            if bi > 0:
                events.append((st, "whoosh"))
            if lay in ("ots", "double"):
                events.append((st + 0.1, "pop"))
            if lay == "graphic":
                pts_n = len((b.get("items") or ([b["card"]] if b.get("card") else b.get("keywords") or []))[:4])
                events += [(st + 0.5 + i * max(0.4, (dur - 1.2) / max(1, pts_n)), "pop") for i in range(pts_n)]
            for f in range(int(round(st * FPS)), min(int(round((st + dur) * FPS)), n_frames)):
                lt, g = f / FPS - st, f / FPS
                if lay == "graphic":
                    # full-screen news graphic: red title bar slides in, then the points arrive one by one
                    canvas = backdrop().copy()
                    d = ImageDraw.Draw(canvas)
                    title = (b.get("headline") or "").upper()
                    ft = fnt_for(title, 64, "ExtraBold")
                    tw = ft.getlength(title) + 80
                    k = ease(min(1.0, lt / 0.4))
                    d.rectangle([140 - (1 - k) * tw, 190, 140 - (1 - k) * tw + tw, 290], fill=RED)
                    d.text((180 - (1 - k) * tw, 205), title, font=ft, fill=WHITE)
                    pts = b.get("items") or ([b["card"]] if b.get("card") else b.get("keywords") or [])
                    gap = max(0.4, (dur - 1.2) / max(1, len(pts)))
                    for i, it in enumerate(pts[:4]):
                        ki = lt - 0.5 - i * gap
                        if ki <= 0:
                            continue
                        sk = spring(ki)
                        y = 360 + i * 140
                        x = 140 + int((1 - sk) * 120)
                        fi = fnt_for(it, 54, "Bold")
                        w = int(fi.getlength(it)) + 160
                        row = Image.new("RGBA", (w, 104), (0, 0, 0, 0))
                        rd = ImageDraw.Draw(row)
                        rd.rounded_rectangle([0, 0, w - 1, 103], radius=14, fill=(255, 255, 255, 235))
                        rd.ellipse([22, 22, 82, 82], fill=RED)
                        rd.text((52 - font(36, "ExtraBold").getlength(str(i + 1)) / 2, 30), str(i + 1),
                                font=font(36, "ExtraBold"), fill=WHITE)
                        rd.text((104, 20), it, font=fi, fill=NAVY)
                        canvas.paste(row, (x, y), row)
                elif lay == "slate":
                    canvas = backdrop().copy()
                    d = ImageDraw.Draw(canvas)
                    k = spring(lt)
                    hl = (b.get("headline") or "Science Desk").upper()
                    fh = fnt_for(hl, 84, "ExtraBold")
                    y = int(380 + (1 - k) * 40)
                    d.rectangle([(W - fh.getlength(hl)) / 2 - 40, y - 20, (W + fh.getlength(hl)) / 2 + 40, y + 110],
                                fill=RED)
                    d.text(((W - fh.getlength(hl)) / 2, y), hl, font=fh, fill=WHITE)
                    sub = f"{name.upper()}  ·  {role.upper()}"
                    fs = font(40, "SemiBold")
                    d.text(((W - fs.getlength(sub)) / 2, y + 150), sub, font=fs, fill=WHITE)
                elif lay == "double":
                    canvas = backdrop().copy()
                    fr = pres.next()
                    # the anchor's box: a 820×640 window around him, sliding in from the left
                    k = spring(lt)
                    sx = int(W * 0.5 - 410)
                    part = fr.crop((sx, 60, sx + 820, 60 + 640))
                    dx = (1 - k) * -120
                    paste_card(canvas, part, lerp(LEFT_BOX, (LEFT_BOX[0] + dx, LEFT_BOX[1], LEFT_BOX[2] + dx,
                                                             LEFT_BOX[3]), 1), radius=10)
                    content = vis.next()
                    if b["info"] == "diagram":
                        bgc = Image.new("RGB", content.size, WHITE); bgc.paste(content); content = bgc
                    kx = (1 - k) * 160
                    paste_card(canvas, content, (RIGHT_BOX[0] + kx, RIGHT_BOX[1], RIGHT_BOX[2] + kx, RIGHT_BOX[3]),
                               radius=10, alpha=min(1.0, lt / 0.2))
                    d = ImageDraw.Draw(canvas)
                    hl = (b.get("headline") or "").upper()
                    if hl:
                        fh = fnt_for(hl, 40, "ExtraBold")
                        d.rectangle([RIGHT_BOX[0], RIGHT_BOX[3] + 18, RIGHT_BOX[0] + fh.getlength(hl) + 40,
                                     RIGHT_BOX[3] + 78], fill=RED)
                        d.text((RIGHT_BOX[0] + 20, RIGHT_BOX[3] + 24), hl, font=fh, fill=WHITE)
                    d.rectangle([LEFT_BOX[0], LEFT_BOX[3] + 18, LEFT_BOX[0] + 360, LEFT_BOX[3] + 72], fill=NAVY)
                    d.text((LEFT_BOX[0] + 18, LEFT_BOX[3] + 26), name.upper(), font=font(30, "ExtraBold"), fill=WHITE)
                elif lay == "visual":
                    content = vis.next()
                    if b["info"] == "diagram":
                        canvas = Image.new("RGB", (W, H), WHITE); canvas.paste(content, ((W - content.width) // 2,
                                                                                        (H - content.height) // 2))
                    else:
                        canvas = content.copy()
                    if b["info"] == "footage":                 # a diagram carries its own labels — no strap on it
                        strap(canvas, (b.get("headline") or "").upper(), "AS SEEN HERE", lt - 0.3, y=700)
                else:
                    fr = pres.next()
                    z = 1 + 0.04 * lt / max(dur, 1)
                    if z > 1.001:
                        cw, ch = W / z, H / z
                        fr = fr.crop((int((W - cw) * 0.4), int((H - ch) * 0.3), int((W - cw) * 0.4 + cw),
                                      int((H - ch) * 0.3 + ch))).resize((W, H), Image.BILINEAR)
                    canvas = fr
                    if lay == "ots":
                        k = spring(lt)
                        cx, cy = (OTS_BOX[0] + OTS_BOX[2]) / 2, (OTS_BOX[1] + OTS_BOX[3]) / 2
                        s = 0.85 + 0.15 * k
                        bw, bh = (OTS_BOX[2] - OTS_BOX[0]) * s, (OTS_BOX[3] - OTS_BOX[1]) * s
                        content = vis.next()
                        if b["info"] == "diagram":
                            bgc = Image.new("RGB", content.size, WHITE); bgc.paste(content); content = bgc
                        paste_card(canvas, content, (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), radius=8,
                                   alpha=min(1.0, lt / 0.2), border=(WHITE, 5))
                        hl = (b.get("headline") or "").upper()
                        if hl and lt > 0.3:
                            d = ImageDraw.Draw(canvas)
                            fh = fnt_for(hl, 34, "ExtraBold")
                            d.rectangle([OTS_BOX[0], OTS_BOX[3] + 14, OTS_BOX[0] + fh.getlength(hl) + 36,
                                         OTS_BOX[3] + 66], fill=RED)
                            d.text((OTS_BOX[0] + 18, OTS_BOX[3] + 20), hl, font=fh, fill=WHITE)
                    if bi == 0 or bi == len(beats) - 1:
                        strap(canvas, name.upper(), role.upper(), lt - 0.5)
                bug(canvas)
                for c0, c1, txt in caps:
                    if c0 <= lt < c1:
                        caption_bar(canvas, txt, b.get("keywords") or [])
                        break
                ticker(canvas, g, ticker_items)
                enc.stdin.write(canvas.tobytes())
            for r in (vis, pres):
                if r is not None:
                    r.close()
            log.info("  [tv] beat %d (%s/%s) %.1fs", n, lay, b["info"], dur)
    finally:
        enc.stdin.close()
        enc.wait()
    import json
    dest.with_suffix(".events.json").write_text(json.dumps(events))
    return dest
