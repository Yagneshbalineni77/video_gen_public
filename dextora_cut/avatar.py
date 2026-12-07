"""Presenter clips — the avatar photo lip-synced to each beat's narration by the self-hosted H3 model.

Every beat is rendered from the SAME reference photo (never chained from a previous clip's last frame),
so the face cannot drift across the video; the layout change between beats hides the pose change."""
from __future__ import annotations

import logging
import os
import wave
from pathlib import Path

log = logging.getLogger(__name__)

PROMPT = ("Photorealistic talking-head video, real camera footage. The teacher speaks directly to the camera, "
          "explaining clearly with a calm, attentive, friendly expression: natural lip movement exactly matching "
          "the speech, natural blinking, small natural head movements and nods, subtle eyebrow expression, a "
          "gentle smile only now and then, an occasional relaxed hand gesture at chest height. One single continuous "
          "shot from the first frame to the last: no cuts, no scene changes, no zoom, the same clothes and the same "
          "framing throughout. Locked-off camera on a tripod, soft studio lighting, shallow depth of field. "
          "No text, no captions, no subtitles, no logos.")
INFLIGHT = max(1, int(os.getenv("MOTION_INFLIGHT", "2")))   # clips sent to the GPU service at once
MIN_SECS = 5.0          # H3's shortest trained clip; shorter lines are padded with silence, never stretched


def _padded(wav: Path, dest: Path) -> tuple[Path, float]:
    w = wave.open(str(wav))
    rate, frames = w.getframerate(), w.readframes(w.getnframes())
    dur = w.getnframes() / rate
    if dur >= MIN_SECS:
        return wav, dur
    out = wave.open(str(dest), "wb")
    out.setparams(w.getparams())
    out.writeframes(frames + b"\x00" * (w.getsampwidth() * w.getnchannels() * int((MIN_SECS - dur) * rate)))
    out.close()
    return dest, MIN_SECS


def qa(clip: Path) -> tuple[bool, float, str]:
    """The motion model was trained on edited video and sometimes CUTS inside a clip — to a close-up, or to a
    new shot in different clothes (both happened on the first presenter reel). → (ok, badness, reason).
    Calibrated on 12 clips: clean ones peak at ≤6.8 mean frame difference (≤4.9× their median); the two cuts
    measured 57.6 (29×) and 12.0 (9.7×). Dissolves are caught by the background-drift test below."""
    import subprocess
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", "scale=48:84,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8)
    if f.size < 48 * 84 * 10:
        return False, 99.0, "unreadable clip"
    f = f[: f.size // (48 * 84) * 48 * 84].reshape(-1, 84, 48).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    ratio = float(d.max() / max(float(np.median(d)), 0.3))
    if d.max() > 9 and ratio > 7:
        return False, ratio, f"cut at {int(d.argmax()) + 1} / {len(f)} frames"
    # a DISSOLVE to another shot spreads the change over many frames, so no single frame jumps (the anchor
    # reel's beat 2 crossfaded into a different studio and tie). A locked-off take never moves its background:
    # compare the frame border (top band + sides, where the presenter rarely reaches) with the first frame.
    # Calibrated on 27 clips: clean ≤ 22.7 (an animated creator), dissolves / cuts 44–64.
    sq = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", "scale=48:48,format=gray",
                         "-f", "rawvideo", "-"], capture_output=True).stdout
    g = np.frombuffer(sq[: len(sq) // 2304 * 2304], np.uint8).reshape(-1, 48, 48).astype(np.float32)
    border = np.zeros((48, 48), bool)
    border[:8, :] = True; border[:, :6] = True; border[:, -6:] = True
    bd = np.abs(g - g[0])[:, border].mean(axis=1)
    if bd.max() > 32:
        return False, ratio + float(bd.max()) / 4, f"shot changed (dissolve) at {int(bd.argmax())} / {len(g)} frames"
    rgb = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", "scale=48:84", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    c = np.frombuffer(rgb[: len(rgb) // (48 * 84 * 3) * 48 * 84 * 3], np.uint8).reshape(-1, 84, 48, 3)
    torso = c[:, 50:76, 12:36].reshape(len(c), -1, 3).mean(axis=1)            # the clothes, mid-frame
    drift = float(np.linalg.norm(torso[-1] - torso[0]))
    if drift > 60:
        return False, ratio + drift / 10, f"clothing changed (colour shift {drift:.0f})"
    return True, ratio, ""


def render(beats: list[dict], audio: dict[int, Path], photo: Path, out_dir: Path, url: str,
           mode: str = "fast", tries: int = 3, prompt: str = PROMPT, size: tuple[int, int] = (768, 1344),
           all_beats: bool = False, text_check=None, seed_offset: int = 0) -> dict[int, Path]:
    """One lip-synced clip per beat that shows the presenter. Cached by filename.
    text_check(clip) → "" or where text appeared: a vision check for lettering the model invents (an anchor's
    studio wall grew a red "NEWS" screen mid-clip — a change the motion gates can't see)."""

    def judge(take: Path) -> tuple[bool, float, str]:
        ok, bad, why = qa(take)
        if ok and text_check is not None:
            try:
                where = text_check(take)
            except Exception as exc:                  # a guard, never a blocker
                log.warning("  [presenter] text check skipped (%s)", exc)
                where = ""
            if where:
                return False, bad + 20, f"text: {where[:70]}"
        return ok, bad, why
    from utils.motion_client import MotionServiceError, render_clip
    out_dir.mkdir(parents=True, exist_ok=True)

    def one(b: dict) -> Path | None:
        n = b["beat"]
        dest = out_dir / f"presenter_{n:02d}.mp4"
        if not dest.exists():
            wav, secs = _padded(audio[n], out_dir / f"line_{n:02d}.wav")
            best = None
            for k in range(tries):
                take = out_dir / f"presenter_{n:02d}_take{k}.mp4"
                if take.exists():                  # a resumed run (e.g. after a Spot preemption): judge, don't re-render
                    ok, bad, why = judge(take)
                    log.info("  [presenter] beat %d take %d: on disk — %s", n, k + 1, "OK" if ok else f"REJECTED ({why})")
                    if best is None or bad < best[0] or ok:   # a clean take always wins over a rejected one
                        best = (bad, take, ok)
                    if ok:
                        break
                    continue
                try:
                    meta = render_clip(url, prompt=prompt, image=photo, dest=take, seconds=min(secs + 0.2, 15.0),
                                       mode=mode, width=size[0], height=size[1], seed=100 + n + 1000 * k + seed_offset,
                                       audio=wav,
                                       timeout=3600)
                except MotionServiceError as exc:
                    log.warning("  [presenter] beat %d take %d failed (%s)", n, k + 1, exc)
                    continue
                ok, bad, why = judge(take)
                log.info("  [presenter] beat %d take %d: %.1fs in %.0fs GPU — %s", n, k + 1, secs,
                         meta["render_sec"], "OK" if ok else f"REJECTED ({why})")
                if best is None or bad < best[0] or ok:   # a clean take always wins over a rejected one
                    best = (bad, take, ok)
                if ok:
                    break
            if best is None or not best[2]:              # its verdict from above — not a second, possibly different, look
                # a clip with a cut or a costume change is never shown: the beat plays without the teacher
                log.warning("  [presenter] beat %d: no clean take in %d — it will show the visual alone", n, tries)
                return None
            best[1].replace(dest)
        return dest

    # Beats are independent (each has its own seeds and its own gate), so two are in flight at once: while
    # the GPU renders one, the other's finished take is judged — the GPU never waits for a check. The
    # service renders one clip at a time, so this changes only the waiting, never a take.
    from concurrent.futures import ThreadPoolExecutor
    todo = [b for b in beats if all_beats or b["presenter"] != "off"]
    with ThreadPoolExecutor(max_workers=INFLIGHT) as ex:
        return {b["beat"]: d for b, d in zip(todo, ex.map(one, todo)) if d is not None}
