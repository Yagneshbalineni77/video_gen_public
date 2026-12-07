"""
Dextora Cut — presenter-led vertical short from a finished lesson render.

    python -m dextora_cut output/edu3_tir --photo output/avatar_test/teacher_f.png --out output/cut_tir

Reuses the lesson's narration (audio/scene_N.wav), footage (video/scene_N_veo.mp4) and diagrams
(video/scene_N_truth.mp4 / scene_N_textbook.mp4); plans the beats, renders the lip-synced presenter
clips on the motion service, then composes the 1080×1920 video. Every step is cached in --out.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def lesson_inputs(lesson: Path):
    sc = json.loads((lesson / "script.json").read_text())["scenes"]
    scenes = [{"beat": s["scene_id"], "narration": s["narration"], "visual_kind": s.get("visual_kind"),
               "concept": s.get("concept", ""), "overlay": s.get("overlay_text") or ""} for s in sc]
    v = lesson / "video"
    audio = {s["beat"]: lesson / "audio" / f"scene_{s['beat']}.wav" for s in scenes}
    footage = {s["beat"]: v / f"scene_{s['beat']}_veo.mp4" for s in scenes if (v / f"scene_{s['beat']}_veo.mp4").exists()}
    diagram = {}
    for s in scenes:
        for name in (f"scene_{s['beat']}_truth.mp4", f"scene_{s['beat']}_textbook.mp4"):
            if (v / name).exists():
                diagram[s["beat"]] = v / name
                break
    return scenes, audio, footage, diagram


def vertical_textbook(lesson: Path, out: Path, scenes: list[dict], audio: dict, diagram: dict, client) -> None:
    """Textbook diagrams were labelled for a 16:9 screen; a 9:16 cut shows them at ~half size. Re-render
    each from its own (already checked) drawing with phone-sized labels — same picture, re-located labels."""
    import wave
    from config import settings
    from utils import textbook_diagram as TD
    sc = {s["scene_id"]: s for s in json.loads((lesson / "script.json").read_text())["scenes"]}
    for n, src in list(diagram.items()):
        png = lesson / "video" / f"scene_{n}_diagram.png"
        if not src.name.endswith("_textbook.mp4") or not png.exists():
            continue
        dest = out / f"diagram_{n:02d}.mp4"
        if not dest.exists():
            s = sc[n]
            labels = s.get("labels") or TD.derive_labels(client, settings.TEXTBOOK_POINT_MODEL,
                                                         s.get("concept", ""), s.get("must_show", []))
            pts = TD.locate(client, settings.TEXTBOOK_POINT_MODEL, png.read_bytes(), labels)
            w = wave.open(str(audio[n]))
            if not pts or not TD.render(png, pts, dest, w.getnframes() / w.getframerate() + 1, label_scale=1.6):
                continue
        diagram[n] = dest


PRESETS = Path(__file__).resolve().parent.parent / "assets" / "presenters"


def lesson_voice(lesson: Path) -> str:
    import re
    log = lesson / "run.log"
    m = re.search(r"\[audio\] voice=(\w+)", log.read_text(errors="ignore")) if log.exists() else None
    return m.group(1) if m else ""


def resolve_presenter(a, ap) -> Path:
    """A preset must match the narration voice's gender; a user's own photo needs explicit consent —
    animating a real person's face without permission is not something Dextora does."""
    if a.photo:
        if not a.consent:
            ap.error("--photo animates a real person: pass --consent to confirm they are the uploader or have "
                     "agreed to be animated")
        return a.photo
    presets = json.loads((PRESETS / "presets.json").read_text())
    if a.presenter not in presets:
        ap.error(f"unknown presenter {a.presenter!r}; presets: {', '.join(presets)}")
    p = presets[a.presenter]
    voice = lesson_voice(a.lesson)
    if voice and voice not in p["voices"]:
        match = [k for k, v in presets.items() if voice in v["voices"]]
        ap.error(f"the lesson is narrated by {voice}, which does not suit {p['name']} ({p['gender']}); "
                 f"use {' or '.join(match) or 'a matching preset'}")
    return PRESETS / p["file"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lesson", type=Path)
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--presenter", help="a preset from assets/presenters/presets.json (e.g. teacher_f)")
    who.add_argument("--photo", type=Path, help="a user's own half-body photo (needs --consent)")
    ap.add_argument("--consent", action="store_true",
                    help="confirms the person in --photo is the uploader, or has given permission to be animated")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--motion-url", default="http://127.0.0.1:8700")
    ap.add_argument("--stand-in", type=Path, help="layout test: use this one clip as every presenter clip")
    a = ap.parse_args()
    a.photo = resolve_presenter(a, ap)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for n in ("httpx", "google_genai"):
        logging.getLogger(n).setLevel(logging.WARNING)

    from google import genai
    from config import settings
    from dextora_cut import avatar, compose, planner

    a.out.mkdir(parents=True, exist_ok=True)
    scenes, audio, footage, diagram = lesson_inputs(a.lesson)
    beats = planner.plan(scenes, a.out / "beats.json", genai.Client(api_key=settings.GEMINI_API_KEYS[0]),
                         settings.GEMINI_SCRIPT_MODEL)
    for b, s in zip(beats, scenes):
        b["narration"] = s["narration"]
    vertical_textbook(a.lesson, a.out, scenes, audio, diagram, genai.Client(api_key=settings.GEMINI_API_KEYS[0]))
    if a.stand_in:
        clips = {b["beat"]: a.stand_in for b in beats if b["presenter"] != "off"}
        dest = a.out / "layout_test.mp4"
    else:
        clips = avatar.render(beats, audio, a.photo, a.out / "presenter", a.motion_url)
        dest = a.out / "dextora_cut.mp4"
    from dextora_cut import sound
    silent = dest.with_name(dest.stem + "_mix.mp4")
    compose.render(beats, audio, clips, footage, diagram, silent)
    import wave
    secs = sum(wave.open(str(audio[b["beat"]])).getnframes() / wave.open(str(audio[b["beat"]])).getframerate()
               for b in beats)
    bed = sound.music(genai.Client(api_key=settings.GEMINI_API_KEYS[0]), settings.MUSIC_MODEL, secs,
                      a.out / "music.mp3")
    sound.finish(silent, silent.with_suffix(".narration.wav"), silent.with_suffix(".events.json"), secs, bed, dest)
    print(f"VIDEO_READY={dest}")


if __name__ == "__main__":
    main()
