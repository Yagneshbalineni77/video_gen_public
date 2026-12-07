"""The soundtrack: Dadi's lines at their times, the score under her (ducked while she speaks, up in the pauses),
-14 LUFS with a true-peak limiter, muxed onto the picture."""
from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import numpy as np

from .voice import SR, _read

log = logging.getLogger("dadi")


def _decode(src: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def _lufs(p: Path) -> float:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    return float(m[-1]) if m else -20.0


def _smooth(x: np.ndarray, att: float, rel: float) -> np.ndarray:
    a, r = np.exp(-1 / (att * SR / 64)), np.exp(-1 / (rel * SR / 64))
    xs = x[::64]
    y, acc = np.empty_like(xs), 0.0
    for i, v in enumerate(xs):
        acc = v + (acc - v) * (a if v > acc else r)
        y[i] = acc
    return np.repeat(y, 64)[:len(x)]


def mix(track: dict, voice_dir: Path, music: Path | None, video: Path, out: Path) -> Path:
    n = int(track["dur"] * SR) + SR
    vo = np.zeros(n, np.float32)
    for L in track["lines"]:
        a = _read(voice_dir / L["file"])
        i = int(L["start"] * SR)
        vo[i:i + len(a)] += a[:max(0, n - i)]
    voiced = np.abs(vo) > 0.01
    if voiced.any():
        vo *= 0.11 / (np.sqrt(np.mean(vo[voiced] ** 2)) + 1e-9)          # voice RMS (while speaking) ~ -19 dBFS
    st = np.stack([vo, vo], 1)
    if music and music.exists():
        m = _decode(music)
        if len(m) < n:                                                     # loop with a 2 s crossfade
            xf = 2 * SR
            while len(m) < n:
                k = np.linspace(0, 1, xf)[:, None]
                m = np.concatenate([m[:-xf], m[-xf:] * (1 - k) + m[:xf] * k, m[xf:]])
        m = m[:n]
        fade = int(2.4 * SR)
        end = int(track["dur"] * SR)
        m[end - fade:end] *= np.linspace(1, 0, fade)[:, None]
        m[end:] = 0
        m *= 0.05 / (np.sqrt(np.mean(m[:end] ** 2)) + 1e-9)              # bed RMS ~ -26 dBFS
        c = np.concatenate([[0], np.cumsum(voiced, dtype=np.float64)])
        idx = np.arange(n)
        ma = (c[np.minimum(idx + 1200, n)] - c[np.maximum(idx - 1200, 0)]) / 2400      # 50 ms moving average
        act = _smooth((ma > 0.05).astype(np.float32), 0.12, 0.7)
        gain = 1.0 - 0.6 * act                                             # -8 dB under her voice
        st += m * gain[:, None]
    wav = out.with_suffix(".mix.wav")
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(st[:int(track["dur"] * SR)], -1, 1) * 32767).astype(np.int16).tobytes())
    g = -14.0 - _lufs(wav)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={g:.2f}dB,alimiter=limit=0.85:level=false", "-c:a", "aac", "-b:a", "192k",
                    "-ar", str(SR), "-shortest", "-movflags", "+faststart", str(out)], check=True)
    wav.unlink(missing_ok=True)
    log.info("  [mix] %.1f LUFS after a %+.1f dB gain", _lufs(out), g)
    return out
