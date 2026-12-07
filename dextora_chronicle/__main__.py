"""Dextora Chronicle — a researched Hindi explainer documentary, end to end.

  python -m dextora_chronicle radar                         # what is trending (topics.json, scored table)
  python -m dextora_chronicle run --pick 1 --minutes 8      # radar topic #1 → finished video
  python -m dextora_chronicle run --topic "..." --summary "..." --angle "..." --minutes 8

  python -m dextora_chronicle cast --episode output/chronicle/<slug>   # audition voices on its script

Stages (each cached in output/chronicle/<slug>/, each recorded in report.json; a rerun resumes):
preflight → research (dossier.json) → writer's draft (script.json) → the Director's shooting script
(director.json + director_script.md — edit director.json and rerun to change the film) → pictures (beats.json)
→ directed voice + listen check (voice_qa.json) → frame QA (qa_round*.json) → render → mix → final verification
→ description.md, sources.md, thumbnail.jpg. Status READY only if every gate passes; otherwise NEEDS_REVIEW.md
says exactly what is open."""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def _setup_log(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(out / "run.log", encoding="utf-8")):
        h.setFormatter(fmt)
        root.addHandler(h)
    for noisy in ("httpx", "google_genai", "google_genai.models", "urllib3", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60] or "episode"


class Report:
    """report.json: every gate's outcome, saved as the run goes, so a crash still leaves the story of the run."""

    def __init__(self, out: Path, topic: dict):
        self.path = out / "report.json"
        self.data = {"topic": topic.get("title"), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "gates": {}}

    def gate(self, name: str, status: str, **detail) -> None:
        self.data["gates"][name] = {"status": status, **detail}
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def finish(self, status: str) -> None:
        self.data.update(status=status, finished=time.strftime("%Y-%m-%d %H:%M:%S"))
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def _sha(*files: Path) -> str:
    import hashlib
    h = hashlib.sha1()
    for f in files:
        h.update(f.read_bytes() if f.exists() else b"-")
    return h.hexdigest()


def run(args) -> Path:
    import shutil
    from . import (config, director, film, llm, media, preflight, publish, qa, radar, research, spec, story,
                   verify, voiceqa)

    if args.topic:
        topic = {"title": args.topic, "summary": args.summary or "", "angle": args.angle or ""}
    else:
        res = radar.scan(args.stance, config.OUTPUT / "_radar")
        topic = res["topics"][args.pick - 1]
    out = Path(args.out) if args.out else config.OUTPUT / _slug(topic["title"])
    _setup_log(out)
    log = logging.getLogger("chronicle")
    t0 = time.time()
    rep = Report(out, topic)
    (out / "topic.json").write_text(json.dumps(topic, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("[chronicle] %s → %s", topic["title"], out)

    # 1 · preflight: every model, tool and resource checked before anything is spent
    warnings = preflight.check(images=True)
    rep.gate("preflight", "warn" if warnings else "pass", warnings=warnings)

    # 2 · research → 3 · writer's draft (+ standards gate) → 4 · the Director's shooting script (+ gates again)
    dossier = research.build(topic, args.stance, out)
    rep.gate("research", "pass" if len(dossier["claims"]) >= 40 else "warn",
             claims=len(dossier["claims"]), sources=len(dossier["sources"]))
    draft = story.write(dossier, args.stance, args.minutes, out)
    rep.gate("draft", "pass", beats=len(draft["beats"]),
             standards_fixes=sum(len(r["problems"]) for r in draft.get("review", [])))
    shoot = director.direct(draft, dossier, args.stance, out)
    words = sum(len(b["hi"].split()) for b in shoot["beats"])
    rep.gate("director", "pass", scenes=len(shoot["beats"]), words=words,
             standards_fixes=sum(len(r["problems"]) for r in shoot.get("review", [])),
             spec_notes=shoot.get("spec_notes", []))
    log.info("[chronicle] shooting script: %d scenes, %d words (~%.1f min)", len(shoot["beats"]), words,
             words / config.WPM)

    # 5 · pictures for the Director's scenes (re-resolved whenever director.json changes; picks are cached)
    project = out / "project"
    bfile, mcache = out / "beats.json", out / "media.json"
    dsha = _sha(out / "director.json")
    saved = json.loads(bfile.read_text(encoding="utf-8")) if bfile.exists() else {}
    if isinstance(saved, dict) and saved.get("director_sha") == dsha:
        beats = saved["beats"]
    else:
        beats = [json.loads(json.dumps(s)) for s in shoot["beats"]]
        media.resolve(beats, project, mcache)
        notes = spec.gate(beats)                                   # the media step may have changed visuals
        bfile.write_text(json.dumps({"director_sha": dsha, "beats": beats}, ensure_ascii=False, indent=1),
                         encoding="utf-8")
        rep.gate("spec", "pass", notes=notes)

    def save() -> None:
        bfile.write_text(json.dumps({"director_sha": dsha, "beats": beats}, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    kinds: dict[str, int] = {}
    for b in beats:
        k = b["visual"].get("type", "?") + ("(ai)" if b["visual"].get("ai") else "")
        kinds[k] = kinds.get(k, 0) + 1
    rep.gate("media", "pass", visuals=kinds)
    log.info("[chronicle] visuals: %s", ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())))

    # 6 · the directed voice, listened to line by line
    directions = {b["id"]: b["voice"] for b in beats}
    timeline, vleft = voiceqa.gate(project, beats, directions, out)
    save()                                     # keeps any calmer direction a line needed (_level)
    rep.gate("voice", "pass" if not vleft else "fail", seconds=timeline["duration"], open=vleft)

    # 7 · frame QA (converges: a second failure becomes a safe layout) → 8 · render → 9 · mix → 10 · verify
    film.write(project, shoot, beats, timeline)
    video, silent = out / f"{out.name}.mp4", out / "picture.mp4"
    stamp = out / "rendered.sha"

    def current() -> str:
        return _sha(project / "film_data.js", project / "voice" / "timeline.json")
    qa_dirs = sorted(out.glob("qa_sheets_*"))
    left: dict = {}
    if silent.exists() and stamp.exists() and stamp.read_text() == current() and qa_dirs:
        log.info("[render] picture already matches the film — QA and render skipped")
        if (out / "qa_left.json").exists():
            left = json.loads((out / "qa_left.json").read_text(encoding="utf-8"))
    else:
        for d in qa_dirs:                                         # stale snapshots must never be judged again
            shutil.rmtree(d, ignore_errors=True)
        for rnd in range(1, args.qa_rounds + 1):
            left = qa.review(project, timeline, beats, out / f"qa_sheets_{rnd}")
            (out / f"qa_round{rnd}.json").write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
            log.info("[qa] round %d: %d scenes with problems", rnd, len(left))
            if not left or rnd == args.qa_rounds:
                break
            n = qa.repair(left, beats, project, mcache)
            spec.gate(beats)
            save()
            film.write(project, shoot, beats, timeline)
            log.info("[qa] repaired %d scenes", n)
        broken = {k: v for k, v in left.items() if any(p.get("kind") != "unreviewed" for p in v)}
        if broken:                                # convergence: what the last round still flags gets its safe
            for b in beats:                       # layout now, and one final review confirms it
                if b["id"] in broken:
                    b["_strikes"] = max(1, b.get("_strikes", 0))
            qa.repair(broken, beats, project, mcache)
            spec.gate(beats)
            save()
            film.write(project, shoot, beats, timeline)
            final = args.qa_rounds + 1
            left = qa.review(project, timeline, beats, out / f"qa_sheets_{final}")
            (out / f"qa_round{final}.json").write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
            log.info("[qa] final check after safe layouts: %d scenes with problems", len(left))
        (out / "qa_left.json").write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
        render(project, silent, log)
        stamp.write_text(current())
    rep.gate("frame_qa", "pass" if not left else "fail", open=left)

    qa_raw = max(out.glob("qa_sheets_*"), default=None)
    raw = qa_raw / "raw" if qa_raw else None
    film.finish(project, silent, timeline, beats, video)
    check = verify.check(video, timeline, raw)
    if not check["ok"] and check["fix"] == "remix":
        film.finish(project, silent, timeline, beats, video)
        check = verify.check(video, timeline, raw)
    if not check["ok"] and check["fix"] == "motion":
        frozen = set(check["checks"]["picture"]["frozen_scenes"])
        log.warning("[verify] adding motion to frozen scenes %s and re-rendering", sorted(frozen))
        for b in beats:
            if b["id"] in frozen:
                b["visual"]["motion"] = 1
        save()
        film.write(project, shoot, beats, timeline)
        check["fix"] = "rerender"
    if not check["ok"] and check["fix"] == "rerender":
        log.warning("[verify] re-rendering once: %s", "; ".join(check["problems"]))
        render(project, silent, log)
        stamp.write_text(current())
        film.finish(project, silent, timeline, beats, video)
        check = verify.check(video, timeline, raw)
    rep.gate("verify", "pass" if check["ok"] else "fail", **check)

    # 11 · the upload pack
    mediamap = json.loads(mcache.read_text(encoding="utf-8")) if mcache.exists() else {}
    publish.write(out, shoot, beats, dossier, timeline, mediamap, project)
    rep.gate("publish", "pass")
    llm.save_usage(out / "usage.json")

    review = out / "NEEDS_REVIEW.md"
    open_items = ([f"{bid}: voice — {'; '.join(p)}" for bid, p in vleft.items()] +
                  [f"{bid}: {p.get('kind')} — {p.get('detail')}" for bid, ps in left.items() for p in ps] +
                  [f"final file: {p}" for p in check["problems"]])
    if open_items:
        review.write_text("# Needs review\n\nThe automatic gates could not fix these; the video is NOT ready:\n\n" +
                          "\n".join(f"- {x}" for x in open_items) + "\n", encoding="utf-8")
    elif review.exists():
        review.unlink()
    status = "NEEDS_REVIEW" if open_items else "READY"
    rep.finish(status)
    log.info("[chronicle] %s %s (%.1f min wall)", status, video, (time.time() - t0) / 60)
    return video


def render(project: Path, silent: Path, log) -> None:
    """Picture only (showtime). A frozen render (no new file for 10 min) is killed and retried."""
    import shutil
    from . import qa
    nxt = silent.with_name(f"{silent.stem}_next.mp4")
    for attempt in (1, 2, 3):
        # showtime never overwrites: with a file present it writes name-2.mp4 (and name-2.work), so an old picture
        # could silently be mixed instead of the new one. Render to a scratch name from a clean slate, take the file
        # this render actually wrote, and only then replace the picture — the last good one survives a failure.
        for stale in silent.parent.glob(f"{nxt.stem}*.work"):
            shutil.rmtree(stale, ignore_errors=True)
        for stale in silent.parent.glob(f"{nxt.stem}*.mp4"):
            stale.unlink()
        started = time.time()
        log.info("[render] %s, attempt %d", silent.name, attempt)
        ok = qa.st_run(["render", str(project), "-o", str(nxt)], timeout=3 * 3600,
                       watch=lambda: qa.render_activity(silent.parent), stall=600)
        fresh = [f for f in silent.parent.glob(f"{nxt.stem}*.mp4") if f.stat().st_mtime >= started]
        if ok and fresh:
            max(fresh, key=lambda f: f.stat().st_mtime).replace(silent)
            for stale in silent.parent.glob(f"{nxt.stem}*.work"):
                shutil.rmtree(stale, ignore_errors=True)
            return
        log.warning("[render] attempt %d failed", attempt)
    raise RuntimeError("render failed three times")


def cast_cmd(args) -> None:
    from . import cast
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ep = Path(args.episode)
    shoot = json.loads((ep / "director.json").read_text(encoding="utf-8"))
    res = cast.cast(shoot["beats"], {b["id"]: b["voice"] for b in shoot["beats"]}, ep / "casting")
    for c in res["candidates"]:
        print(f"{c['total']:>3}  {c['name']:<24} eng {c.get('engagement')} mod {c.get('modulation')} "
              f"hin {c.get('hindi')} clr {c.get('clarity')} def {c.get('defects')}  {c.get('note', '')}")
    print("winner:", res.get("winner"), "—", res.get("why"))


def main() -> None:
    if os.name == "nt" and not sys.flags.utf8_mode:
        sys.exit(subprocess.call([sys.executable, "-X", "utf8", "-m", "dextora_chronicle", *sys.argv[1:]]))
    from . import config
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("radar", help="scan live news and score topics")
    r.add_argument("--stance", default=config.DEFAULT_STANCE, choices=sorted(config.STANCES))
    g = sub.add_parser("run", help="topic → finished video")
    g.add_argument("--stance", default=config.DEFAULT_STANCE, choices=sorted(config.STANCES))
    g.add_argument("--pick", type=int, default=1, help="radar topic number (1 = best scored)")
    g.add_argument("--topic"); g.add_argument("--summary"); g.add_argument("--angle")
    g.add_argument("--minutes", type=float, default=8.0)
    g.add_argument("--qa-rounds", type=int, default=3)
    g.add_argument("--out")
    c = sub.add_parser("cast", help="audition voices on an episode's shooting script")
    c.add_argument("--episode", required=True)
    a = ap.parse_args()
    if a.cmd == "cast":
        cast_cmd(a)
    elif a.cmd == "radar":
        from . import radar
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        res = radar.scan(a.stance, config.OUTPUT / "_radar")
        print(radar.table(res))
    else:
        run(a)


if __name__ == "__main__":
    main()
