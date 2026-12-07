"""Dextora Board — a narrated chalkboard-animation lesson (maths / physics) from a topic, fully automatic.

    python -m dextora_board --topic "Pythagoras theorem" --subject maths --grade 8 --out output/board/pythagoras

topic → plan → fact-check → voice (+ word timings) → lesson page → QA gates ⇄ automatic repair → frame-exact MP4.
Every step is cached in --out, so an interrupted run (e.g. a Spot preemption) resumes where it stopped. If the gates
still find problems after the repair rounds, the video is rendered but NEEDS_REVIEW.md lists them (not ready)."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
log = logging.getLogger("dextora_board")
REPAIR_ROUNDS = 4        # normal repair rounds
MAX_ROUNDS = 7           # while every version still crashes, keep repairing up to this many


def build(topic: str, subject: str, grade: int | None, out: Path, seconds: int = 120, voice_name: str = "Aoede",
          vision: bool = True) -> Path:
    from google import genai
    from config import settings
    from dextora_board import author, qa, render, voice
    out.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    # The lesson is code: it needs the strongest reasoning model, not the fast script model (2.5-flash wrote pages
    # that broke on every gate). BOARD_MODEL overrides.
    import os
    model = os.getenv("BOARD_MODEL") or settings.GEMINI_REASONING_MODEL
    audience = author._audience(subject, grade)

    # 1. plan + fact-check (gate 0: nothing wrong is ever voiced)
    pf = out / "plan.json"
    if not pf.exists():
        raw = author.plan(client, model, topic, subject, grade, seconds)
        (out / "plan_draft.json").write_text(json.dumps(raw, indent=1, ensure_ascii=False))
        fixed, changes = author.review(client, model, raw, subject, grade)
        (out / "review.json").write_text(json.dumps({"changes": changes}, indent=1, ensure_ascii=False))
        pf.write_text(json.dumps(fixed, indent=1, ensure_ascii=False))
        log.info("[board] plan: %d beats, %d fact-check fixes", len(fixed["beats"]), len(changes))
    plan = json.loads(pf.read_text())

    # 2. voice + word timings
    lesson = out / "lesson"
    timings = voice.voice(plan["beats"], lesson / "audio" / "en", client, voice_name=voice_name)
    log.info("[board] narration: %.0fs", sum(t["dur"] for t in timings.values()))

    # 3. lesson page ⇄ gates
    best = None
    for rnd in range(MAX_ROUNDS + 1):
        vf = out / f"page_v{rnd}.js"
        if not vf.exists():
            if rnd == 0:
                js = author.code(client, model, plan, timings, subject)
            else:                                      # repair the best version so far, not a worse last try
                base = best[0] if best else rnd - 1
                prev = json.loads((out / f"qa_v{base}.json").read_text())
                js = author.fix(client, model, (out / f"page_v{base}.js").read_text(), prev["problems"], subject)
            vf.write_text(js)
        page = author.write_page(lesson, plan["title"], vf.read_text())
        qf = out / f"qa_v{rnd}.json"
        if qf.exists():
            res = json.loads(qf.read_text())
        else:
            try:
                problems, notes = qa.check(page, plan, timings, client if vision else None,
                                           settings.TEXTBOOK_POINT_MODEL, audience, shots=out / f"shots_v{rnd}")
            except Exception as exc:                  # a broken page must go back for repair, never stop the build
                problems, notes = [f"the page breaks the checker: {str(exc).splitlines()[0][:300]}"], []
            res = {"problems": problems, "notes": notes}
            qf.write_text(json.dumps(res, indent=1, ensure_ascii=False))
        log.info("[board] page v%d: %d problems, %d notes", rnd, len(res["problems"]), len(res["notes"]))
        for p in res["problems"][:8]:
            log.info("    - %s", p[:200])
        loads = not any(k in p for p in res["problems"] for k in ("fails to load", "does not start", "breaks the checker"))
        # a beat that throws cannot be rendered at all: any running version beats any crashing one
        crashes = sum(any(k in p for k in ("throws", "error at", "error near", "script error", "length comes out"))
                      for p in res["problems"])
        score = len(res["problems"]) + 100 * crashes
        if loads and (best is None or score < best[1]):
            best = (rnd, score)
        if not res["problems"]:
            break
        if rnd >= REPAIR_ROUNDS and best is not None and best[1] < 100:
            break                                      # out of normal rounds and the best version runs
    if best is None or best[1] >= 100:
        (out / "NEEDS_REVIEW.md").write_text("# Needs review\n\nNo version of the lesson page ran without errors after "
                                             f"{MAX_ROUNDS + 1} tries, so no video was made. See qa_v*.json.\n")
        raise RuntimeError("no version of the lesson page runs cleanly — see qa_v*.json")
    rnd = best[0]
    page = author.write_page(lesson, plan["title"], (out / f"page_v{rnd}.js").read_text())
    final_qa = json.loads((out / f"qa_v{rnd}.json").read_text())
    log.info("[board] rendering page v%d (%d open problems)", rnd, len(final_qa["problems"]))

    # 4. frame-exact render
    slug = out.name
    dest = out / f"{slug}.mp4"
    meta = render.render(page, lesson / "audio" / "en", dest)
    review = out / "NEEDS_REVIEW.md"
    if final_qa["problems"]:
        review.write_text("# Needs review — " + dest.name + "\n\nThe automatic repair rounds left these open; the video "
                          "is NOT marked ready.\n\n" + "\n".join(f"- {p}" for p in final_qa["problems"]) + "\n")
    elif review.exists():
        review.unlink()
    # Real cost of this run's authoring calls (USD per 1M tokens; thinking is billed as output). Override with
    # BOARD_PRICE_IN / BOARD_PRICE_OUT when the price list changes. TTS and the vision checks add ~₹5 a video.
    p_in, p_out = float(os.getenv("BOARD_PRICE_IN", "2")), float(os.getenv("BOARD_PRICE_OUT", "12"))
    tin = sum(u["in"] for u in author.USAGE)
    tout = sum(u["out"] + u["thinking"] for u in author.USAGE)
    usd = (tin * p_in + tout * p_out) / 1e6
    (out / "usage.json").write_text(json.dumps({"calls": author.USAGE, "tokens_in": tin, "tokens_out_incl_thinking": tout,
                                                 "usd": round(usd, 3), "inr": round(usd * 85, 1)}, indent=1))
    log.info("[board] authoring cost this run: %d in / %d out tokens = $%.2f (₹%.0f)", tin, tout, usd, usd * 85)
    log.info("[board] VIDEO_READY %s (%.0fs)%s", dest, meta["secs"], "  — NEEDS_REVIEW" if final_qa["problems"] else "")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--subject", choices=["maths", "physics"], required=True)
    ap.add_argument("--grade", type=int, default=None, help="CBSE class (sets scope and level)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--voice", default="Aoede")
    ap.add_argument("--no-vision", action="store_true", help="skip the vision gate (layout gates still run)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "google_genai", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    build(a.topic, a.subject, a.grade, a.out, a.seconds, a.voice, vision=not a.no_vision)


if __name__ == "__main__":
    main()
