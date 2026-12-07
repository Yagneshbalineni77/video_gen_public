"""Lesson page → MP4. The board engine is a timeline (every picture is a pure function of beat + time), so the
video is captured frame by frame, never screen-recorded: each frame is drawn at its exact time, so a slow machine
gives the same video as a fast one, and the picture is locked to the narration clip of its beat.

Audio: each beat's clip, then silence until the beat's last animation ends (the same rule the engine's player
uses), concatenated — so sound and picture can never drift."""
from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import wave
from pathlib import Path

log = logging.getLogger(__name__)

W, H = 1600, 900                    # the engine's stage
# Hide the player around the stage; the video is the stage alone (captions are ours, drawn on the stage).
CAPTURE_CSS = """
#frame { left: 0 !important; top: 0 !important; transform: none !important; width: 1600px !important;
         height: 900px !important; border-radius: 0 !important; box-shadow: none !important; }
.paused-mark, #bar, #cover, #help, #soundNote { display: none !important; }
html, body { margin: 0; overflow: hidden; background: var(--board); }
"""
# Runs in the page: drive the engine's own clock instead of the wall clock.
DRIVER = """
window.__board = {
  beats: () => BEATS.map(b => ({ id: b.id, title: b.title, ask: !!b.ask })),
  begin(i) {                       // the picture at the start of beat i, everything before it finished
    if (i === 0) { stopAudio(); clearCards(); reset(); }
    else evalTo(Infinity);
    start(i, false); stopAudio();
    P.started = true; captions = true;
    return P.end;
  },
  at(t) { P.t = t; evalTo(t); ui(); },
  errors: [],
};
window.addEventListener('error', e => window.__board.errors.push(String(e.message)));
"""


def _wav_secs(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def render(page: Path, audio_dir: Path, dest: Path, fps: int = 25, scale: float = 1.2,
           captions: bool = True, skip_ask: bool = False, max_beats: int | None = None) -> dict:
    """page: the lesson's index.html. audio_dir: <beat id>.wav per beat. → {"secs", "beats": [...], "errors"}."""
    page, audio_dir, dest = page.resolve(), audio_dir.resolve(), dest.resolve()
    from playwright.sync_api import sync_playwright
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="board_", dir=str(dest.parent)))
    video = tmp / "video.mp4"
    errors: list[str] = []
    timeline = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"])
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=scale)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error"
              and "audio" not in m.text.lower() and "mp3" not in m.text.lower() else None)
        pg.goto(page.resolve().as_uri(), wait_until="load")
        pg.add_style_tag(content=CAPTURE_CSS + ("" if captions else ".caption{display:none!important}"))
        pg.evaluate(DRIVER)
        pg.evaluate("document.fonts.ready")
        beats = pg.evaluate("__board.beats()")
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(fps),
                                "-i", "-", "-vf", "scale=1920:1080:flags=lanczos,format=yuv420p",
                                "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-r", str(fps), str(video)],
                               stdin=subprocess.PIPE)
        t_video = 0.0
        for i, b in enumerate(beats[:max_beats]):
            if b["ask"] and skip_ask:
                continue
            if b["ask"]:
                raise ValueError(f"beat {b['id']} is interactive (ask) — a video lesson must not wait for input")
            end = float(pg.evaluate(f"__board.begin({i})"))
            n = max(1, round(end * fps))
            for k in range(n):
                pg.evaluate(f"__board.at({k / fps})")
                enc.stdin.write(pg.screenshot(type="jpeg", quality=92, clip={"x": 0, "y": 0, "width": W, "height": H}))
            timeline.append({"id": b["id"], "title": b["title"], "start": t_video, "end": t_video + n / fps})
            t_video += n / fps
        enc.stdin.close()
        enc.wait()
        errors += pg.evaluate("__board.errors")
        browser.close()
    # sound: each beat's clip padded with silence to the beat's length on screen
    parts = []
    for b in timeline:
        clip = audio_dir / f"{b['id']}.wav"
        secs = b["end"] - b["start"]
        out = tmp / f"a_{b['id']}.wav"
        src = ["-i", str(clip)] if clip.exists() else ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
        subprocess.run(["ffmpeg", "-v", "error", "-y", *src, "-af", f"apad,atrim=0:{secs:.3f}", "-ar", "48000",
                        "-ac", "2", str(out)], check=True)
        parts.append(out)
    lst = tmp / "a.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(video),
                    "-map", "1:v", "-map", "0:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    str(dest)], check=True, cwd=str(tmp))
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()
    out = {"secs": t_video, "beats": timeline, "errors": errors}
    (dest.with_suffix(".timeline.json")).write_text(json.dumps(out, indent=2))
    return out
