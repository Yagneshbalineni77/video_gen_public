"""Dadi ki Kahani — prompt or bulk -> finished reels -> Instagram.

  python -m dadi_kahani make --prompt "बंदर और मगरमच्छ की कहानी"      one reel (story -> voice -> music -> frames -> mix -> QA)
  python -m dadi_kahani make --ep output/dadi_kahani/eps/<dir>          redo the stages after editing story.json
  python -m dadi_kahani bulk --n 5 [--queue]                            new tales nobody has made yet, one after another
  python -m dadi_kahani post <ep_dir> [--live] | --queue                post now (dry run without --live) or queue a slot

Every stage is cached in the episode folder; rerun the same command to resume. report.json lists what was checked."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import re
import sys
from pathlib import Path

from . import mix as M
from . import music as MU
from . import render as R
from . import story as S
from . import timeline as T
from . import voice as V

log = logging.getLogger("dadi")
ROOT = Path(__file__).resolve().parent.parent
EPS = ROOT / "output" / "dadi_kahani" / "eps"
REG = ROOT / "output" / "dadi_kahani" / "registry.json"
FPS = 30
TAGS = ["#dadikikahani", "#hindikahani", "#kidsstories", "#moralstories", "#bachchonkikahani", "#hindistories",
        "#kahani", "#storiesforkids", "#bedtimestories", "#kidsanimation", "#hindikidsvideos", "#reelsindia"]


def _reg() -> list[dict]:
    return json.loads(REG.read_text(encoding="utf-8")) if REG.exists() else []


def _reg_save(r: list[dict]) -> None:
    REG.parent.mkdir(parents=True, exist_ok=True)
    REG.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40] or "kahani"


def caption(st: dict) -> str:
    tags = TAGS + [t if t.startswith("#") else "#" + t for t in (st.get("tags") or [])][:6]
    tags = list(dict.fromkeys(t.replace(" ", "") for t in tags))[:20]
    return (f"{st['title_hi']} | Dadi ki Kahani 👵✨\n\n{st.get('hook_hinglish', '').strip()}\n\n"
            f"🌙 सीख: {st['moral_hi']}\n\n"
            "📲 Roz ki nayi kahani ke liye FOLLOW karein\n"
            "💬 Agli kahani kaunsi chahiye? Comment mein batayein!\n"
            "🔖 Save kar lijiye — sone se pehle bachchon ko dikhane ke liye\n\n" + " ".join(tags))


def qa(ep: Path, track: dict, video: Path) -> dict:
    """A frame at the middle of every line -> a contact sheet -> a vision review (advisory; logged in report.json)."""
    import subprocess
    from PIL import Image
    from dextora_chronicle import llm
    shots = ep / "qa"
    shots.mkdir(exist_ok=True)
    times = [round((L["start"] + L["end"]) / 2, 2) for L in track["lines"]] + [round(track["dur"] - 1.2, 2)]
    ims = []
    for i, t in enumerate(times):
        f = shots / f"q{i:02d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf", "scale=270:480", str(f)], check=True)
        ims.append(Image.open(f))
    cols = 6
    sheet = Image.new("RGB", (270 * cols, 480 * ((len(ims) + cols - 1) // cols)), "white")
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 270, (i // cols) * 480))
    sp = ep / "qa_sheet.jpg"
    sheet.save(sp, quality=85)
    lines = "\n".join(f"{i + 1}. [{L['who']}] {L['text']}" for i, L in enumerate(track["lines"])) + f"\n{len(times)}. (end card)"
    try:
        r = llm.ask_json([llm.types.Part(text=(
            "These are frames (left to right, top to bottom) from an animated Hindi children's story reel, one per "
            "narration line:\n" + lines + "\n\nCheck each frame like a careful editor: is any character cut off by "
            "the frame edge or floating oddly, characters overlapping badly, the caption unreadable or overlapping a "
            "face, an empty or broken frame, a picture that clearly does not fit its line, or Hindi text that is "
            "garbled? Ignore the simple flat cartoon style. Return JSON {\"ok\": true|false, \"issues\": "
            "[{\"frame\": n, \"problem\": \"...\"}]} — only real, visible problems."))],
            images=[sp.read_bytes()], model=S.PRO, temperature=0, what="qa")
    except Exception as exc:  # noqa: BLE001
        r = {"ok": None, "issues": [], "error": str(exc)[:200]}
    return r


def make(prompt: str | None, ep: Path | None, secs: int, workers: int | None) -> Path:
    from dextora_chronicle import llm
    if ep is None:
        st = S.write(prompt, secs)
        ep = EPS / f"{dt.date.today():%Y%m%d}_{_slug(st.get('title_en', 'kahani'))}"
        n = 2
        while ep.exists():
            ep = ep.with_name(f"{ep.name.rsplit('-', 1)[0]}-{n}"); n += 1
        ep.mkdir(parents=True)
        (ep / "prompt.txt").write_text(prompt or "", encoding="utf-8")
        (ep / "story.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        ep = ep.resolve()
        st = json.loads((ep / "story.json").read_text(encoding="utf-8"))
        errs = S.check(st)
        if errs:
            raise SystemExit("story.json breaks the rules:\n- " + "\n- ".join(errs))
    log.info("[dadi] %s — %s (%s)", ep.name, st["title_hi"], st.get("source", ""))
    lines = [{"who": L["who"], "text": L["text"].strip(), "tone": L.get("tone", "")} for sc in st["scenes"] for L in sc["lines"]]
    voiced = V.voice(lines, ep / "voice", FPS)
    track = T.build(st, voiced, FPS)
    (ep / "track.json").write_text(json.dumps(track, ensure_ascii=False), encoding="utf-8")
    log.info("  [timeline] %.1f s, %d lines, %d scenes", track["dur"], len(track["lines"]), len(track["scenes"]))
    score = MU.score(track, st.get("music", ""), ep / "music")
    pic = R.render(ep / "track.json", ep / "picture.mp4", workers)
    final = ep / f"Dadi_ki_Kahani_{_slug(st.get('title_en', 'kahani'))}.mp4"
    M.mix(track, ep / "voice", score, pic, final)
    (ep / "caption.txt").write_text(caption(st), encoding="utf-8")
    review = qa(ep, track, final)
    report = {"title": st["title_hi"], "video": final.name, "duration": track["dur"],
              "voice_unverified": [L["text"] for L in voiced if not L.get("verified")], "music": bool(score), "qa": review}
    (ep / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    llm.save_usage(ep / "usage.json")
    reg = [r for r in _reg() if r["dir"] != ep.name] + [{"dir": ep.name, "title_hi": st["title_hi"], "title_en": st.get("title_en"),
                                                         "made": dt.datetime.now().isoformat(timespec="minutes"), "posted": None}]
    _reg_save(reg)
    log.info("[dadi] DONE %s  qa_ok=%s issues=%d", final, review.get("ok"), len(review.get("issues") or []))
    return ep


def _video(ep: Path) -> Path:
    vids = sorted(ep.glob("Dadi_ki_Kahani_*.mp4"))
    vids = [v for v in vids if not v.name.endswith(".ig.mp4")]
    if not vids:
        raise SystemExit(f"no finished reel in {ep}")
    return vids[0]


def post(ep: Path, live: bool, queue: bool) -> None:
    from social import instagram as IG
    ep = ep.resolve()
    vid, cap = _video(ep), (ep / "caption.txt").read_text(encoding="utf-8")
    if queue:
        item = IG.queue_add(vid, cap)
        log.info("[dadi] queued for %s", item.get("at"))
        return
    res = IG.post(vid, cap, live=live, cover_at=2.0)
    if live and res.get("permalink"):
        reg = _reg()
        for r in reg:
            if r["dir"] == ep.name:
                r["posted"] = res["permalink"]
        _reg_save(reg)
    log.info("[dadi] %s", res)


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for h in logging.getLogger().handlers:
        h.stream.reconfigure(encoding="utf-8") if hasattr(h.stream, "reconfigure") else None
    ap = argparse.ArgumentParser(prog="python -m dadi_kahani")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--prompt")
    m.add_argument("--ep", type=Path)
    m.add_argument("--secs", type=int, default=65)
    m.add_argument("--workers", type=int)
    b = sub.add_parser("bulk")
    b.add_argument("--n", type=int, default=3)
    b.add_argument("--secs", type=int, default=65)
    b.add_argument("--queue", action="store_true", help="queue each finished reel on the next Instagram slot")
    b.add_argument("--workers", type=int)
    p = sub.add_parser("post")
    p.add_argument("ep", type=Path)
    p.add_argument("--live", action="store_true")
    p.add_argument("--queue", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "make":
        if not (a.prompt or a.ep):
            ap.error("give --prompt or --ep")
        make(a.prompt, a.ep, a.secs, a.workers)
    elif a.cmd == "bulk":
        done = [f"{r['title_hi']} ({r.get('title_en')})" for r in _reg()]
        for i, idea in enumerate(S.ideas(a.n, done), 1):
            log.info("[dadi] bulk %d/%d: %s", i, a.n, idea[:120])
            try:
                ep = make(idea, None, a.secs, a.workers)
                if a.queue:
                    post(ep, live=False, queue=True)
            except Exception as exc:  # noqa: BLE001  one failed tale must not stop the batch
                log.error("[dadi] bulk %d failed: %s", i, exc)
    elif a.cmd == "post":
        post(a.ep, a.live, a.queue)
    return 0


if __name__ == "__main__":
    sys.exit(main())
