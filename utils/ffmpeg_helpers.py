"""
FFmpeg helpers – all subprocess wrappers.
Key upgrade over v1: concat_video_xfade uses xfade dissolve transitions
so there are ZERO hard cuts between scenes (matches reference channel style).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

# x264 speed/quality tradeoff. "veryfast" roughly halves CPU time vs "fast" with a
# negligible quality difference — important when many videos assemble in parallel
# (Phase 4 is CPU-bound). Override with FFMPEG_PRESET if you want max quality.
PRESET = os.getenv("FFMPEG_PRESET", "veryfast")


_NVENC: bool | None = None


def _has_nvenc() -> bool:
    """h264_nvenc needs a GPU with a hardware encoder (L4, T4, RTX). Datacenter GPUs like the A100/H100
    have none, so one tiny test encode decides once per process (FFMPEG_VIDEO_ENCODER=libx264|h264_nvenc
    overrides it)."""
    global _NVENC
    if _NVENC is None:
        forced = os.getenv("FFMPEG_VIDEO_ENCODER", "").strip().lower()
        if forced:
            _NVENC = forced == "h264_nvenc"
        else:
            probe = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                    "color=c=black:s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                                   capture_output=True)
            _NVENC = probe.returncode == 0
        log.info("[ffmpeg] video encoder: %s", "h264_nvenc (GPU)" if _NVENC else "libx264 (CPU)")
    return _NVENC


def venc(cq: int = 19) -> list[str]:
    """Video encoder args: NVENC where the GPU has one, otherwise x264 at the matching quality."""
    if _has_nvenc():
        return ["-c:v", "h264_nvenc", "-cq", str(cq), "-preset", "p4"]
    return ["-c:v", "libx264", "-crf", str(cq), "-preset", PRESET]

# ── core runner ───────────────────────────────────────────────────────────────

def run_ffmpeg(args: list[str], desc: str = "", cwd: str | None = None) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + args
    log.debug("[ffmpeg] %s", " ".join(str(a) for a in args[:6]))
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({desc}):\n{result.stderr.strip()}")


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_entries", "format=duration", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    return float(json.loads(result.stdout)["format"]["duration"])


def extract_last_frame(src: Path, dest: Path) -> Path | None:
    """The final frame of a clip, as a PNG — or None if it can't be read.

    Used to CONTINUE a shot across clips. Veo caps a clip at ~8s, so a longer scene needs
    several; starting each one from the scene's original keyframe made every clip open on the
    identical picture, so the footage visibly snapped back to the beginning every 8 seconds and
    read as a loop. Handing clip N+1 the last frame of clip N makes one continuous shot instead.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        # -sseof seeks from the END; -update lets a single image overwrite as frames arrive, so
        # the file left behind is the last decoded frame.
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-sseof", "-0.5", "-i", str(src),
             "-update", "1", "-q:v", "2", str(dest)],
            capture_output=True, check=True, timeout=60,
        )
        return dest if dest.exists() and dest.stat().st_size > 0 else None
    except Exception:
        return None                     # caller falls back to the scene keyframe


# ── per-clip preparation ──────────────────────────────────────────────────────

def normalize_clip(src: Path, dest: Path, width: int = 1920, height: int = 1080, fps: int = 25) -> None:
    """Force every clip to the same resolution/fps before concatenation."""
    run_ffmpeg(
        [
            "-i", str(src),
            "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps}",
            *venc(19),
            "-pix_fmt", "yuv420p",
            "-an",          # no audio – we keep narration separate
            str(dest),
        ],
        desc=f"normalize {src.name}",
    )


def trim_video_to_duration(src: Path, duration_ms: int, dest: Path) -> None:
    """Trim or loop a clip to an exact duration.

    Uses re-encode on loop so timestamps are monotonic (avoids the visible
    hard-cut every 8s that -c:v copy produces with stream_loop).
    """
    secs = duration_ms / 1000.0
    src_dur = probe_duration(src)
    if src_dur >= secs:
        # Simple trim – copy is fine, no looping involved
        run_ffmpeg(
            ["-i", str(src), "-t", f"{secs:.3f}", "-c:v", "copy", "-an", str(dest)],
            desc=f"trim {src.name}",
        )
    else:
        # Loop with re-encode so each cycle gets correct monotonic timestamps
        run_ffmpeg(
            [
                "-stream_loop", "-1",
                "-i", str(src),
                "-t", f"{secs:.3f}",
                "-vf", "fps=25",
                *venc(19),
                "-pix_fmt", "yuv420p",
                "-an",
                str(dest),
            ],
            desc=f"loop {src.name}",
        )


def still_image_to_video(image_path: Path, duration_ms: int, dest: Path,
                         pad: str = "0x0a0e1c") -> None:
    """Hold a deterministic diagram/molecule/table 100% STATIC — no zoom, no pan, all-intra
    (identical frames), so fine lines/text can never shimmer. Fit-and-pad to 1920x1080."""
    secs = duration_ms / 1000.0
    vf = (
        "scale=1920:1080:force_original_aspect_ratio=decrease,"
        f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color={pad},setsar=1,fps=25"
    )
    run_ffmpeg(
        [
            "-loop", "1",
            "-i", str(image_path),
            "-vf", vf,
            "-t", f"{secs:.3f}",
            "-r", "25",
            *venc(19), "-g", "1",
            "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-an",
            str(dest),
        ],
        desc=f"still→video {dest.name}",
    )


def image_to_video(image_path: Path, duration_ms: int, dest: Path) -> None:
    """Animate a static image with a slow Ken Burns zoom-in."""
    secs = duration_ms / 1000.0
    frames = int(secs * 25)
    vf = (
        f"zoompan=z='min(zoom+0.0006,1.15)':d={frames}:s=1920x1080,"
        "fps=25,scale=1920:1080"
    )
    run_ffmpeg(
        [
            "-loop", "1",
            "-i", str(image_path),
            "-vf", vf,
            "-t", f"{secs:.3f}",
            *venc(19),
            "-pix_fmt", "yuv420p",
            "-an",
            str(dest),
        ],
        desc=f"image→video {dest.name}",
    )


# ── composite ────────────────────────────────────────────────────────────────

def overlay_image_on_video(video: Path, image: Path, dest: Path) -> None:
    """Composite a full-frame RGBA PNG (e.g. a guaranteed-accurate formula graphic)
    over a video clip. The PNG carries its own transparency + positioning."""
    run_ffmpeg(
        [
            "-i", str(video),
            "-i", str(image),
            "-filter_complex", "[0:v][1:v]overlay=0:0",
            *venc(19),
            "-pix_fmt", "yuv420p", "-an",
            str(dest),
        ],
        desc=f"overlay {image.name}",
    )


def composite_chromakey(bg: Path, fg: Path, dest: Path) -> None:
    """Composite a green-screen foreground video over a background video."""
    run_ffmpeg(
        [
            "-i", str(bg),
            "-i", str(fg),
            "-filter_complex", "[1:v]colorkey=0x00FF00:0.2:0.1[ckout];[0:v][ckout]overlay=shortest=1[outv]",
            "-map", "[outv]",
            *venc(19),
            "-pix_fmt", "yuv420p",
            "-an",
            str(dest),
        ],
        desc=f"chromakey {fg.name} over {bg.name}",
    )

# ── seamless concatenation with xfade ────────────────────────────────────────

def concat_video_xfade(clips: list[Path], dest: Path, fade_dur: float = 0.7, grade: bool = True,
                       grade_mask: list[bool] | None = None) -> None:
    """
    Concatenate silent video clips with smooth dissolve crossfades (no hard cuts).
    Each clip must already be normalised to the same resolution/fps.
    fade_dur: overlap duration in seconds (0.5–1.0 works well).
    grade: apply the cinematic colour grade (contrast/desaturate/vignette). Set
    False for real-estate/product footage that must stay bright and true-to-life —
    the vignette otherwise reads as a dark frame on bright exteriors.
    grade_mask: per clip, whether to grade it. An exact diagram (graph, periodic table, textbook
    diagram) is left ungraded — the vignette and desaturation dimmed its labels and greyed its
    white page. None grades the whole composite as before.
    """
    if len(clips) == 1:
        shutil.copy(clips[0], dest)
        return

    durations = [probe_duration(p) for p in clips]

    inputs: list[str] = []
    for p in clips:
        inputs += ["-i", str(p)]

    # Cinematic color grade: slight contrast boost, mild desaturate, warm shadows (teal-orange look)
    grade_filter = (
        "eq=contrast=1.12:brightness=-0.03:saturation=0.88,"
        "curves=r='0/0 0.5/0.48 1/1':g='0/0 0.5/0.50 1/0.97':b='0/0 0.5/0.54 1/1',"
        "vignette=PI/5"
    )
    per_clip = grade and grade_mask is not None and len(grade_mask) == len(clips)

    # Build chained xfade filter
    filters: list[str] = []
    src = [f"[{i}:v]" for i in range(len(clips))]
    if per_clip:
        for i, g in enumerate(grade_mask):
            if g:
                filters.append(f"[{i}:v]{grade_filter}[g{i}]")
                src[i] = f"[g{i}]"
    offset = 0.0
    current = src[0]

    for i in range(1, len(clips)):
        offset += durations[i - 1] - fade_dur
        out = f"[xf{i}]" if i < len(clips) - 1 else "[vout]"
        filters.append(
            f"{current}{src[i]}xfade=transition=fade:duration={fade_dur:.2f}:offset={offset:.3f}{out}"
        )
        current = out

    if grade and not per_clip:
        filters.append(f"[vout]{grade_filter}[vfinal]")
        out_label = "[vfinal]"
    else:
        # Real-estate/product: keep it bright, clean and true-to-life (no vignette).
        out_label = "[vout]"

    run_ffmpeg(
        inputs + [
            "-filter_complex", ";".join(filters),
            "-map", out_label,
            *venc(19),
            "-pix_fmt", "yuv420p",
            str(dest),
        ],
        desc="xfade concat",
    )


# ── audio helpers ─────────────────────────────────────────────────────────────

def concat_audio(audio_paths: list[Path], dest: Path) -> None:
    """Concatenate audio files into one continuous track (no fades – clean narration)."""
    list_file = dest.parent / "_audio_list.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in audio_paths),
        encoding="utf-8",
    )
    run_ffmpeg(
        ["-f", "concat", "-safe", "0", "-i", str(list_file),
         "-ar", "24000", "-ac", "1", str(dest)],
        desc="concat narration",
    )
    list_file.unlink(missing_ok=True)


def master_narration(src: Path, dest: Path) -> None:
    """Broadcast-grade narration polish using only ffmpeg:
      highpass     – remove sub-80Hz rumble/plosive thump
      acompressor  – even out level so quiet/loud syllables sit together
      loudnorm     – normalize to -16 LUFS (the standard for online video voice)
      alimiter     – catch stray peaks so nothing clips
    Makes narration clear, consistent scene-to-scene, and properly loud.
    """
    run_ffmpeg(
        [
            "-i", str(src),
            "-af",
            "highpass=f=80,"
            "acompressor=threshold=-18dB:ratio=3:attack=8:release=180:makeup=2,"
            "loudnorm=I=-16:TP=-1.5:LRA=11,"
            "alimiter=limit=0.95",
            "-ar", "24000", "-ac", "1",
            str(dest),
        ],
        desc="master narration",
    )


def merge_video_audio(video_path: Path, audio_path: Path, dest: Path) -> None:
    """Mux silent video with narration audio track, trim to shortest."""
    run_ffmpeg(
        [
            "-i", str(video_path),
            "-i", str(audio_path),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(dest),
        ],
        desc="merge video+audio",
    )


def mix_bgm(video_path: Path, bgm_path: Path, dest: Path, bgm_db: float = -18.0) -> None:
    """
    Mix background music at bgm_db volume under the narration.
    Uses sidechain compression so BGM ducks automatically when voice is loud.
    """
    run_ffmpeg(
        [
            "-i", str(video_path),
            "-stream_loop", "-1",
            "-i", str(bgm_path),
            "-filter_complex",
            (
                f"[1:a]volume={bgm_db}dB[bgm];"
                "[0:a][bgm]sidechaincompress=threshold=0.02:ratio=6:attack=10:release=300[aout]"
            ),
            "-map", "0:v",
            "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(dest),
        ],
        desc="mix BGM",
    )


def pad_audio_to_duration(src: Path, target_ms: int, dest: Path) -> None:
    """Pad audio with silence if shorter than target_ms. Trim if longer. No-op within 50ms."""
    import shutil as _sh
    src_ms = int(probe_duration(src) * 1000)
    if src_ms >= target_ms - 50:
        if str(src) != str(dest):
            _sh.copy2(src, dest)
        return
    run_ffmpeg(
        ["-i", str(src),
         "-af", f"apad=pad_dur={(target_ms - src_ms)/1000.0:.3f}",
         "-t", f"{target_ms/1000.0:.3f}",
         str(dest)],
        desc=f"pad audio {src.name} to {target_ms}ms",
    )


# ── subtitles ─────────────────────────────────────────────────────────────────

def _font_file() -> str | None:
    """First available bold sans font file (works on Debian Docker + dev hosts)."""
    for p in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",  # Docker image
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",          # most dev hosts
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if os.path.exists(p):
            return p
    return None


def burn_subtitles(video_path: Path, subtitle_path: Path | None, dest: Path, watermark: str | None = None) -> None:
    """Burn ASS/SRT subtitles into the video, and optionally a brand watermark
    in the top-right corner.

    ``subtitle_path`` may be ``None`` (watermark-only / plain re-encode) so that an
    upstream subtitle failure never loses the finished, branded video.

    Uses a relative sub path + cwd to avoid Windows drive-letter colon being
    misread as an FFmpeg filter option separator (e.g. ass='C:/...' → error).
    """
    filters: list[str] = []
    sub_cwd: str | None = None

    if subtitle_path is not None:
        sub_name = subtitle_path.name
        sub_cwd  = str(subtitle_path.parent.resolve())
        if subtitle_path.suffix.lower() == ".ass":
            filters.append(f"ass={sub_name}")
        else:
            filters.append(
                f"subtitles={sub_name}"
                ":force_style='FontName=Arial,FontSize=22,Bold=1,"
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                "Outline=3,Shadow=1,Alignment=2'"
            )

    if watermark and watermark.strip():
        ff = _font_file()
        wm_text = watermark.strip().replace("\\", "").replace(":", r"\:").replace("'", "")
        font_opt = f"fontfile='{ff}':" if ff else ""
        # subtle, semi-transparent, top-right — clear of the bottom subtitles
        filters.append(
            f"drawtext={font_opt}text='{wm_text}':fontsize=40:fontcolor=white@0.55:"
            "shadowcolor=black@0.5:shadowx=2:shadowy=2:x=w-tw-48:y=46"
        )

    args = ["-i", str(video_path.resolve())]
    if filters:
        args += ["-vf", ",".join(filters)]
    args += [*venc(17), "-c:a", "copy", str(dest.resolve())]
    run_ffmpeg(args, desc="burn subtitles", cwd=sub_cwd)


# ── thumbnail ─────────────────────────────────────────────────────────────────

def generate_thumbnail(concept: str, title: str, dest: Path) -> Path:
    """Generate a cinematic dark thumbnail with bold title text."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    img = Image.new("RGB", (1280, 720), color=(12, 12, 18))

    # Dark gradient from bottom
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)
    for y in range(720):
        alpha = int(180 * (y / 720) ** 1.5)
        draw_ov.line([(0, y), (1280, y)], fill=(0, 0, 0, alpha))
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"))

    draw = ImageDraw.Draw(img)

    # Word-wrap title at 24 chars per line
    words = title.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if len(cur) + len(w) + 1 <= 24:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    try:
        font_lg = ImageFont.truetype("arialbd.ttf", 80)
        font_sm = ImageFont.truetype("arial.ttf", 36)
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = font_lg

    total_h = len(lines) * 95
    y = (720 - total_h) // 2 + 60

    for line in lines:
        bb = draw.textbbox((0, 0), line, font=font_lg)
        w = bb[2] - bb[0]
        x = (1280 - w) // 2
        # Shadow
        draw.text((x + 4, y + 4), line, font=font_lg, fill=(0, 0, 0, 180))
        # Yellow title
        draw.text((x, y), line, font=font_lg, fill=(255, 215, 0))
        y += 95

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest), quality=95)
    log.info("Thumbnail → %s", dest.name)
    return dest
