"""Sound layer — synthesized UI sounds on the edit's events, plus a music bed ducked under the voice.

The compositor records events (layout change → whoosh, card / chip / checklist entrance → pop). The sounds
are generated here from noise and sine sweeps — no sample library — and mixed well below the voice."""
from __future__ import annotations

import json
import logging
import subprocess
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
RATE = 48000

MUSIC_BRIEF = ("Light, curious, modern educational background music for a science lesson: soft felt piano, "
               "gentle plucked synth, warm sub bass and a relaxed lo-fi beat around 95 BPM; optimistic and calm, "
               "never dramatic. Instrumental only, no vocals.")


def _whoosh(dur: float = 0.34) -> np.ndarray:
    n = int(dur * RATE)
    noise = np.random.default_rng(7).standard_normal(n)
    spec = np.fft.rfft(noise)
    f = np.fft.rfftfreq(n, 1 / RATE)
    spec *= np.exp(-((np.log(f + 1) - np.log(1800)) ** 2) / 0.9)           # airy band around 1.8 kHz
    x = np.fft.irfft(spec, n)
    t = np.linspace(0, 1, n)
    env = np.sin(np.pi * t ** 0.7) ** 2                                     # swell then fall
    x = x * env
    return x / (np.abs(x).max() + 1e-9)


def _pop(dur: float = 0.09) -> np.ndarray:
    t = np.arange(int(dur * RATE)) / RATE
    freq = 1100 * np.exp(-t * 22) + 520                                     # quick downward chirp
    x = np.sin(2 * np.pi * np.cumsum(freq) / RATE) * np.exp(-t * 38)
    return x / (np.abs(x).max() + 1e-9)


SOUNDS = {"whoosh": (_whoosh(), 0.16), "pop": (_pop(), 0.11)}              # (samples, gain)


def sfx_track(events: list[tuple[float, str]], seconds: float, dest: Path) -> Path:
    buf = np.zeros(int((seconds + 1) * RATE))
    for t, kind in events:
        snd, gain = SOUNDS.get(kind, (None, 0))
        if snd is None:
            continue
        i = int(t * RATE)
        seg = snd[: max(0, len(buf) - i)]
        buf[i:i + len(seg)] += seg * gain
    pcm = (np.clip(buf, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm.tobytes())
    return dest


def music(client, model: str, seconds: float, dest: Path, brief: str = MUSIC_BRIEF) -> Path | None:
    if dest.exists():
        return dest
    try:
        from google.genai import types
        resp = client.models.generate_content(
            model=model, contents=f"{brief} About {int(seconds) + 5} seconds long, with a clean ending.",
            config=types.GenerateContentConfig(response_modalities=["AUDIO"]))
        for cand in resp.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    dest.write_bytes(part.inline_data.data)
                    return dest
    except Exception as exc:
        log.warning("  [sound] music failed (%s) — voice and effects only", exc)
    return None


def finish(video: Path, narration: Path, events_json: Path, seconds: float, music_file: Path | None,
           dest: Path) -> Path:
    """Remux: voice (mastered) + effects + music ducked under the voice (sidechain)."""
    events = [tuple(e) for e in json.loads(events_json.read_text())]
    fx = sfx_track(events, seconds, dest.with_suffix(".sfx.wav"))
    inputs = ["-i", str(video), "-i", str(narration), "-i", str(fx)]
    if music_file:
        inputs += ["-stream_loop", "-1", "-i", str(music_file)]
        graph = ("[1:a]aresample=48000,asplit=2[v][key];"
                 "[3:a]aresample=48000,volume=0.22,afade=t=out:st=%.2f:d=1.5[m];"
                 "[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=350[md];"
                 "[v][2:a][md]amix=inputs=3:normalize=0:duration=first,"
                 "loudnorm=I=-15:TP=-1.5:LRA=11[a]" % max(0.0, seconds - 1.5))
    else:
        graph = "[1:a]aresample=48000[v];[v][2:a]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-15:TP=-1.5[a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{seconds:.3f}", str(dest)], check=True)
    return dest
