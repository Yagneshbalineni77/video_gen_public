"""Draw every frame of the reel in headless Chrome (the kit page + the timed STORY), in parallel workers, each
writing one H.264 segment; then join them losslessly. Deterministic in t, so the split is exact.
Worker: python -m dadi_kahani.render <track.json> <first> <last> <out.mp4>"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("dadi")
KIT = Path(__file__).resolve().parent / "kit"


def _worker(track: Path, a: int, b: int, out: Path) -> None:
    from playwright.sync_api import sync_playwright
    story = json.loads(track.read_text(encoding="utf-8"))
    fps = story["fps"]
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", args=["--allow-file-access-from-files", "--force-color-profile=srgb"])
        pg = br.new_page(viewport={"width": 1080, "height": 1920})
        errs: list[str] = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("window.STORY=" + json.dumps(story, ensure_ascii=False) + ";")
        pg.goto((KIT / "kahani.html").as_uri())
        pg.evaluate("window.READY")
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
                               "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                               "-r", str(fps), str(out)], stdin=subprocess.PIPE)
        for i in range(a, b):
            pg.evaluate(f"frame({i / fps:.5f})")
            ff.stdin.write(pg.screenshot(type="jpeg", quality=93))
            if errs:
                raise RuntimeError(f"page error at frame {i}: {errs[0]}")
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("ffmpeg failed")
        br.close()


def render(track: Path, out: Path, workers: int | None = None) -> Path:
    track, out = track.resolve(), out.resolve()
    story = json.loads(track.read_text(encoding="utf-8"))
    n = int(round(story["dur"] * story["fps"]))
    workers = workers or max(1, min(4, (os.cpu_count() or 4) // 2))
    work = out.parent / "segments"
    work.mkdir(exist_ok=True)
    for f in work.glob("*"):
        f.unlink()
    cuts = [round(n * i / workers) for i in range(workers + 1)]
    t0 = time.time()
    procs = [subprocess.Popen([sys.executable, "-m", "dadi_kahani.render", str(track), str(cuts[i]), str(cuts[i + 1]),
                               str(work / f"seg{i:02d}.mp4")], cwd=str(KIT.parent.parent))
             for i in range(workers)]
    bad = [i for i, p in enumerate(procs) if p.wait()]
    if bad:
        raise RuntimeError(f"render workers failed: {bad}")
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{(work / f'seg{i:02d}.mp4').as_posix()}'\n" for i in range(workers)), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
    log.info("  [render] %d frames with %d workers in %.0fs", n, workers, time.time() - t0)
    return out


if __name__ == "__main__":
    _worker(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4]))
