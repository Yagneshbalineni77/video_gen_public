"""A Chronicle film as a showtime project — the same shape Dextora Studio renders (voice/timeline.json + cues.js,
showtime.json, index.html), executing the Director's scenes: each scene's picture (kit/chronicle.js), its cut,
its sound effect and its music cue.

Reused: dextora_studio/kit/geo.js (Survey of India outline), dextora_studio.audio.pick (licensed music catalogue),
dextora_studio.st (the showtime CLI), dextora_cut.sound (synth whoosh/pop). New: the editorial recipes, the beat
data (film_data.js), and the soundtrack mix — ffmpeg, because showtime's own mixer runs out of memory metering a
10-minute film on a 14 GB box."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from dextora_studio import audio as studio_audio
from dextora_studio import st

from . import config, llm
from .places import PLACES

log = logging.getLogger("chronicle")
KIT = config.PKG / "kit"
GEO = config.ROOT / "dextora_studio" / "kit" / "geo.js"
SR = 48000
BED = 0.24                                    # music level under the (ducked) voice
MUSIC_LEVEL = {"none": BED, "drop": 0.11, "silence": 0.0, "swell": 0.36}

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
@font-face {{ font-family: 'PT Serif'; src: url('fonts/PT_Serif-Web-Bold.ttf'); font-weight: 700; }}
@font-face {{ font-family: 'PT Serif'; src: url('fonts/PT_Serif-Web-Regular.ttf'); font-weight: 400; }}
@font-face {{ font-family: 'Montserrat'; src: url('fonts/Montserrat-Medium.ttf'); font-weight: 500; }}
@font-face {{ font-family: 'Montserrat'; src: url('fonts/Montserrat-SemiBold.ttf'); font-weight: 600; }}
@font-face {{ font-family: 'Montserrat'; src: url('fonts/Montserrat-Bold.ttf'); font-weight: 700; }}
@font-face {{ font-family: 'Montserrat'; src: url('fonts/Montserrat-ExtraBold.ttf'); font-weight: 800; }}
body {{ background: #E8EDF2; margin: 0; }}
</style>
<script src="/_st/stage.js"></script>
<script src="/_st/film.js"></script>
</head><body>
<script src="voice/cues.js"></script>
<script src="geo.js"></script>
<script src="film_data.js"></script>
<script src="chronicle.js"></script>
<script>
  Film.start({{
    look: {{ base: 'clean', grain: 0.025, vignette: 0.0, dust: 0, leak: 0 }},
    design: [1920, 1080],
    palette: {{ bg: '#E8EDF2', ink: '#1A365D', muted: '#4A5568', accent: '#2B6CB0', accent2: '#C49640',
                line: '#B9C5D3', panel: '#FFFFFF' }},
    fontFamilies: {{ sans: '"Montserrat"', serif: '"PT Serif"' }},
    fonts: [
      {{ family: 'PT Serif', src: 'fonts/PT_Serif-Web-Bold.ttf', weight: '700' }},
      {{ family: 'PT Serif', src: 'fonts/PT_Serif-Web-Regular.ttf', weight: '400' }},
      {{ family: 'Montserrat', src: 'fonts/Montserrat-Medium.ttf', weight: '500' }},
      {{ family: 'Montserrat', src: 'fonts/Montserrat-SemiBold.ttf', weight: '600' }},
      {{ family: 'Montserrat', src: 'fonts/Montserrat-Bold.ttf', weight: '700' }},
      {{ family: 'Montserrat', src: 'fonts/Montserrat-ExtraBold.ttf', weight: '800' }}
    ],
    images: {images},
    acts: {acts},
    scenes: drawFilm,
  }});
</script>
</body></html>
"""


def fetch_music(project: Path, seconds: float) -> Path | None:
    """A licensed documentary bed from the studio's music catalogue (fetched once; its credit → audio/credits.txt)."""
    adir = project / "audio"
    adir.mkdir(parents=True, exist_ok=True)
    music = adir / "music.mp3"
    if not music.exists():
        tid = studio_audio.pick(seconds)
        cat = json.loads((st.SKILL / "lib" / "st" / "audio" / "music_catalog.json").read_text(encoding="utf-8"))
        tracks = cat if isinstance(cat, list) else cat.get("tracks", list(cat.values()))
        tr = next((t for t in tracks if isinstance(t, dict) and t.get("id") == tid), None)
        if tr and tr.get("file_url"):
            r = llm.requests.get(tr["file_url"], headers=llm.UA, timeout=120)
            if r.ok:
                music.write_bytes(r.content)
                (adir / "credits.txt").write_text(tr.get("attribution") or f"{tr.get('title')} by {tr.get('artist')} "
                                                  f"({tr.get('license')})", encoding="utf-8")
        log.info("  [audio] music bed: %s", tid if music.exists() else "none (voice and effects only)")
    return music if music.exists() else None


def _hit(dur: float = 0.9) -> np.ndarray:
    """A low cinematic hit for a shocking reveal: a falling sub tone with a soft noise transient."""
    t = np.arange(int(dur * SR)) / SR
    x = np.sin(2 * np.pi * np.cumsum(80 * np.exp(-t * 3) + 38) / SR) * np.exp(-t * 4.5)
    x[: int(0.02 * SR)] += np.random.default_rng(5).standard_normal(int(0.02 * SR)) * 0.4
    return x / (np.abs(x).max() + 1e-9)


def _wav(p: Path, a: np.ndarray) -> None:
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def finish(project: Path, silent: Path, timeline: dict, beats: list[dict], dest: Path) -> Path:
    """Picture + voice + the Director's effects + the music bed following the Director's cues (drop / swell /
    silence per scene, 0.6 s ramps), ducked under the voice, mastered to -15 LUFS with a -1 dBTP limiter."""
    from dextora_cut import sound
    dur = timeline["duration"]
    adir = project / "audio"
    adir.mkdir(parents=True, exist_ok=True)
    slots = {l["id"]: l["slot"] for l in timeline["lines"]}
    # effects, on the Director's cues
    sound.SOUNDS.setdefault("hit", (_hit(), 0.22))
    events = []
    for b in beats:
        t0 = slots.get(b["id"], {}).get("start")
        if t0 is None or b.get("sfx", "none") == "none":
            continue
        at = t0 - 0.12 if b["sfx"] == "whoosh" else t0 + (1.5 if b["visual"].get("type") in ("number", "compare") else 0.35)
        events.append([round(max(0.05, at), 3), b["sfx"]])
    (adir / "events.json").write_text(json.dumps(events), encoding="utf-8")
    fx = sound.sfx_track([tuple(e) for e in events], dur, adir / "sfx.wav")
    # music: loop the bed to length, then apply the Director's level envelope in 1-second chunks (memory-light)
    inputs, graph = ["-i", str(silent), "-i", str(project / "voice" / "vo.wav"), "-i", str(fx)], ""
    music = fetch_music(project, dur)
    if music:
        bed = adir / "music_bed.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(music), "-t", f"{dur:.3f}",
                        "-ac", "1", "-ar", str(SR), str(bed)], check=True)
        keys = [(0.0, 0.0), (1.5, BED)]
        for b in beats:
            sl = slots.get(b["id"])
            if not sl:
                continue
            lvl = MUSIC_LEVEL.get(b.get("music", "none"), BED)
            keys += [(sl["start"] + 0.3, lvl), (max(sl["start"] + 0.31, sl["end"] - 0.3), lvl)]
            if b.get("music") == "swell":                         # a swell lifts, then settles back
                keys[-1] = (min(sl["end"] - 0.3, sl["start"] + 4.0), BED)
        keys += [(dur - 2.5, BED), (dur, 0.0)]
        keys.sort()
        kt, kv = np.array([k[0] for k in keys]), np.array([k[1] for k in keys])
        enveloped = adir / "music_env.wav"
        with wave.open(str(bed)) as r, wave.open(str(enveloped), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            done = 0
            while True:
                chunk = r.readframes(SR)
                if not chunk:
                    break
                a = np.frombuffer(chunk, np.int16).astype(np.float32) / 32768
                g = np.interp((done + np.arange(len(a))) / SR, kt, kv)
                w.writeframes((np.clip(a * g, -1, 1) * 32767).astype(np.int16).tobytes())
                done += len(a)
        inputs += ["-i", str(enveloped)]
        graph = ("[1:a]aresample=48000,asplit=2[v][key];[3:a]aresample=48000[m];"
                 "[m][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[md];"
                 "[v][2:a][md]amix=inputs=3:normalize=0:duration=first,")
    else:
        graph = "[1:a]aresample=48000[v];[v][2:a]amix=inputs=2:normalize=0:duration=first,"
    graph += "loudnorm=I=-15:TP=-1.5:LRA=11,alimiter=limit=0.84:attack=5:release=50:level=disabled[a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{dur:.3f}", str(dest)], check=True)
    return dest


def write(project: Path, script: dict, beats: list[dict], timeline: dict) -> Path:
    """beats carry resolved media: visual.img / visual.left.img / visual.right.img are keys into media/."""
    (project / "fonts").mkdir(parents=True, exist_ok=True)
    for f in config.FONTS.glob("*.ttf"):
        shutil.copy(f, project / "fonts" / f.name)
    for f in (config.ROOT / "assets" / "fonts").glob("Montserrat-*.ttf"):
        shutil.copy(f, project / "fonts" / f.name)
    shutil.copy(KIT / "chronicle.js", project / "chronicle.js")
    shutil.copy(GEO, project / "geo.js")
    images = {}
    for b in beats:
        v = b["visual"]
        for it in (v, v.get("left") or {}, v.get("right") or {}):
            if it.get("img"):
                images[it["img"]] = f"media/{it['img']}.jpg"
    data = {"channel": config.CHANNEL, "places": {k: list(v) for k, v in PLACES.items()},
            "beats": [{"id": b["id"], "chapter": b.get("chapter"), "visual": b["visual"], "cut": b.get("cut", "cut")}
                      for b in beats]}
    (project / "film_data.js").write_text("window.FILM = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n",
                                          encoding="utf-8")
    voice_dir = project / "voice"
    st.run("voice", "cues", str(voice_dir / "timeline.json"), "-o", str(voice_dir / "cues.js"), check=True)
    lines = {l["id"]: l for l in timeline["lines"]}
    acts = [[round(lines[b["id"]]["slot"]["start"], 3), b["visual"].get("title", "")[:40]]
            for b in beats if b["visual"].get("type") == "chapter" and b["id"] in lines]
    (project / "index.html").write_text(PAGE.format(title=script.get("title_en", "Chronicle"),
                                                    images=json.dumps(images), acts=json.dumps(acts, ensure_ascii=False)),
                                        encoding="utf-8")
    cfg = {"width": 1920, "height": 1080, "fps": 30, "duration": timeline["duration"], "background": "#E8EDF2",
           "title": script.get("title_en", "Chronicle"), "poster": 2.0, "render": {"crf": 20}}
    (project / "showtime.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    return project / "index.html"
