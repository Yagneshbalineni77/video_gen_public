"""
Corner-bubble compositor — lay the talking head onto the reel as a premium PIP
bubble (the dominant creator-reel look).

We don't need perfect background matting for a bubble: we crop the talking head to
a shape (circle / rounded-rect), give it an accent ring + soft drop shadow, and
overlay it at a chosen corner. The reel keeps its own audio (the narration), so the
avatar's lipsync stays locked to the voice.
"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from utils.ffmpeg_helpers import run_ffmpeg

log = logging.getLogger(__name__)

_POSITIONS = {"bottom-right", "bottom-left", "top-right", "top-left"}


def _probe_wh(path: Path) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-select_streams", "v:0", "-show_entries", "stream=width,height", str(path)],
        capture_output=True, text=True,
    )
    st = json.loads(out.stdout)["streams"][0]
    return int(st["width"]), int(st["height"])


def _hex_rgb(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _make_bubble_assets(size: int, shape: str, accent: str, pad: int, work: Path) -> tuple[Path, Path]:
    """Build two PNGs: an alpha MASK (SxS, white shape on black) that cuts the head
    into the bubble, and a FRAME ((S+2P)²) with a soft drop shadow + accent ring to
    sit on top. Drawn at 4x then downsampled for clean anti-aliased edges."""
    from PIL import Image, ImageDraw, ImageFilter

    ss = 4  # supersample
    S4 = size * ss
    radius = int(size * 0.22) * ss  # rounded-rect corner radius

    def _shape(draw, box, fill):
        if shape == "rounded":
            draw.rounded_rectangle(box, radius=radius, fill=fill)
        else:
            draw.ellipse(box, fill=fill)

    # ── alpha mask ──
    m = Image.new("L", (S4, S4), 0)
    _shape(ImageDraw.Draw(m), [0, 0, S4 - 1, S4 - 1], 255)
    mask = m.resize((size, size), Image.LANCZOS)
    mask_path = work / "_bubble_mask.png"
    mask.save(mask_path)

    # ── frame: shadow + ring ──
    P4 = pad * ss
    F4 = S4 + 2 * P4
    frame = Image.new("RGBA", (F4, F4), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame)
    # soft drop shadow (slightly offset, blurred)
    sh = Image.new("RGBA", (F4, F4), (0, 0, 0, 0))
    _shape(ImageDraw.Draw(sh), [P4, P4 + int(P4 * 0.25), P4 + S4, P4 + int(P4 * 0.25) + S4], (0, 0, 0, 150))
    sh = sh.filter(ImageFilter.GaussianBlur(P4 * 0.45))
    frame.alpha_composite(sh)
    # accent ring hugging the bubble edge
    ring_w = max(3, int(size * 0.018)) * ss
    r, g, b = _hex_rgb(accent)
    _outline_shape = (fd.rounded_rectangle if shape == "rounded" else fd.ellipse)
    kw = {"radius": radius} if shape == "rounded" else {}
    _outline_shape([P4, P4, P4 + S4 - 1, P4 + S4 - 1], outline=(r, g, b, 255), width=ring_w, **kw)
    frame = frame.resize((size + 2 * pad, size + 2 * pad), Image.LANCZOS)
    frame_path = work / "_bubble_frame.png"
    frame.save(frame_path)
    return mask_path, frame_path


def bubble_overlay(
    background: Path,
    talking_head: Path,
    dest: Path,
    position: str = "bottom-right",
    size_frac: float = 0.30,
    shape: str = "circle",
    accent: str = "#d8f24e",
    margin_frac: float = 0.04,
) -> Path:
    """Overlay `talking_head` as a corner bubble on `background`, keeping the
    background's audio track. Returns `dest`."""
    if position not in _POSITIONS:
        position = "bottom-right"
    W, H = _probe_wh(background)
    S = max(160, int(min(W, H) * size_frac))
    margin = int(min(W, H) * margin_frac)
    pad = max(8, int(S * 0.07))  # room for shadow + ring

    right = W - S - margin
    left = margin
    bottom = H - S - margin
    top = margin
    X, Y = {
        "bottom-right": (right, bottom),
        "bottom-left": (left, bottom),
        "top-right": (right, top),
        "top-left": (left, top),
    }[position]

    work = dest.parent
    mask_path, frame_path = _make_bubble_assets(S, shape, accent, pad, work)

    # inputs: 0 bg, 1 head, 2 mask, 3 frame
    filt = (
        f"[1:v]scale={S}:{S}:force_original_aspect_ratio=increase,crop={S}:{S},setsar=1[hd];"
        f"[hd][2:v]alphamerge[cut];"
        f"[0:v][cut]overlay={X}:{Y}[b];"
        f"[b][3:v]overlay={X - pad}:{Y - pad}[outv]"
    )
    run_ffmpeg(
        [
            "-i", str(background),
            "-i", str(talking_head),
            "-i", str(mask_path),
            "-i", str(frame_path),
            "-filter_complex", filt,
            "-map", "[outv]", "-map", "0:a?",
            "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            str(dest),
        ],
        desc="avatar bubble overlay",
    )
    mask_path.unlink(missing_ok=True)
    frame_path.unlink(missing_ok=True)
    log.info("  [avatar] composited %s bubble (%dpx, %s) → %s", shape, S, position, dest.name)
    return dest
