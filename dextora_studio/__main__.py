"""Dextora Studio — a premium narrated Hinglish lesson on the showtime studio, fully automatic.

    python -m dextora_studio --topic "Refraction of light" --subject physics --grade 10 --out output/studio/refraction

Every subject → the canvas film engine drawing the lesson as data (recipes: layout + science by construction).
plan → fact-check → Gemini Hinglish voice → assets (icons, public-domain photos, vision-checked) → music + effects →
scenes ⇄ gates (showtime check / manim check + vision) with per-scene repair → render → showtime qa.
Every step is cached in --out; NEEDS_REVIEW.md lists anything the repair rounds could not fix."""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
log = logging.getLogger("dextora_studio")
ROUNDS = int(os.getenv("STUDIO_ROUNDS", "4"))      # repair rounds; one fallback round follows
FONT = Path(__file__).resolve().parent.parent / "dextora_board" / "engine" / "fonts" / "Lexend.ttf"


def _best(out: Path, n: int) -> int:
    scores = {}
    for k in range(n):
        q = out / f"qa_v{k}.json"
        if q.exists():
            p = json.loads(q.read_text())
            # a page that throws is broken, and its check is incomplete (layout is not judged past the error),
            # so its count is a false low: it never wins over a version that runs
            scores[k] = sum(len(v) * (50 if s in ("page", "file") else 1) for s, v in p.items()) \
                + 40 * sum(any(m in x for m in ("console_error", "scene_failed", "threw")) for v in p.values() for x in v)
    return min(scores, key=scores.get) if scores else 0


def build_dom(client, model, vmodel, subject, audience, plan, timeline, assets, project: Path, out: Path):
    from dextora_studio import dom, qa
    the_brief = dom.brief(subject, plan, timeline, assets)
    for rnd in range(ROUNDS + 1):
        pf = out / f"page_v{rnd}.json"
        if not pf.exists():
            if rnd == 0:
                page = dom.author(client, model, subject, plan, timeline, assets)
            else:
                base = _best(out, rnd)
                prev = json.loads((out / f"qa_v{base}.json").read_text())
                page = dom.fix(client, model, json.loads((out / f"page_v{base}.json").read_text()),
                               {k: v for k, v in prev.items()}, the_brief)
            pf.write_text(json.dumps(page, indent=1, ensure_ascii=False))
        page = json.loads(pf.read_text())
        dom.write(project, plan, timeline, page)
        qf = out / f"qa_v{rnd}.json"
        if not qf.exists():
            probs = qa.dom_check(project, timeline)
            if "page" not in probs:
                frames = qa.scene_end_frames(project, timeline, out / f"snaps_v{rnd}")
                probs = qa.merge(probs, qa.vision(client, vmodel, subject, audience, plan, timeline, frames))
            qf.write_text(json.dumps(probs, indent=1, ensure_ascii=False))
        probs = json.loads(qf.read_text())
        log.info("[studio] page v%d: %d problems in %s", rnd, qa.count(probs), sorted(probs))
        for sid, ps in probs.items():
            for p in ps[:3]:
                log.info("    - %s: %s", sid, p[:180])
        if not probs:
            break
    best = _best(out, ROUNDS + 1)
    dom.write(project, plan, timeline, json.loads((out / f"page_v{best}.json").read_text()))
    return best, json.loads((out / f"qa_v{best}.json").read_text())


def build_manim(client, model, vmodel, subject, audience, plan, timeline, project: Path, out: Path):
    from dextora_studio import manimx, qa, st
    the_brief = manimx.brief(plan, timeline)
    for rnd in range(ROUNDS + 1):
        cf = out / f"scenes_v{rnd}.py"
        if not cf.exists():
            if rnd == 0:
                code = manimx.author(client, model, plan, timeline)
            else:
                base = _best(out, rnd)
                prev = json.loads((out / f"qa_v{base}.json").read_text())
                code = manimx.fix(client, model, (out / f"scenes_v{base}.py").read_text(),
                                  [f"{k}: {p}" for k, ps in prev.items() for p in ps], the_brief)
            cf.write_text(code)
        manimx.write(project, plan, cf.read_text())
        qf = out / f"qa_v{rnd}.json"
        if not qf.exists():
            probs = qa.manim_check(project, timeline)
            if "file" not in probs:
                draft = out / f"draft_v{rnd}.mp4"
                r = st.run("manim", "render", str(project), "-o", str(draft), timeout=3600)
                if r.returncode != 0 or not draft.exists():
                    probs = qa.merge(probs, {"file": [f"draft render failed: {(r.stderr or r.stdout)[-1500:]}"]})
                else:
                    frames = qa.scene_end_frames(draft, timeline, out / f"snaps_v{rnd}")
                    probs = qa.merge(probs, qa.vision(client, vmodel, subject, audience, plan, timeline, frames))
            qf.write_text(json.dumps(probs, indent=1, ensure_ascii=False))
        probs = json.loads(qf.read_text())
        log.info("[studio] scenes v%d: %d problems in %s", rnd, qa.count(probs), sorted(probs))
        for sid, ps in probs.items():
            for p in ps[:3]:
                log.info("    - %s: %s", sid, p[:180])
        if not probs:
            break
    best = _best(out, ROUNDS + 1)
    manimx.write(project, plan, (out / f"scenes_v{best}.py").read_text())
    return best, json.loads((out / f"qa_v{best}.json").read_text())


def build_film(client, model, vmodel, subject, audience, plan, timeline, project: Path, out: Path):
    from dextora_studio import film, qa
    the_brief = film.brief(subject, audience, plan, timeline)
    for rnd in range(ROUNDS + 1):
        cf = out / f"film_v{rnd}.js"
        if not cf.exists():
            if rnd == 0:
                code = film.author(client, model, the_brief)
            else:
                base = _best(out, rnd)
                prev = json.loads((out / f"qa_v{base}.json").read_text())
                code = film.fix(client, model, (out / f"film_v{base}.js").read_text(),
                                [f"{k}: {p}" for k, ps in prev.items() for p in ps], the_brief)
            cf.write_text(code)
        film.write(project, plan, timeline, cf.read_text())
        qf = out / f"qa_v{rnd}.json"
        if not qf.exists():
            probs = qa.dom_check(project, timeline)
            if "page" not in probs:
                frames = qa.scene_end_frames(project, timeline, out / f"snaps_v{rnd}")
                probs = qa.merge(probs, qa.vision(client, vmodel, subject, audience, plan, timeline, frames))
            qf.write_text(json.dumps(probs, indent=1, ensure_ascii=False))
        probs = json.loads(qf.read_text())
        log.info("[studio] film v%d: %d problems in %s", rnd, qa.count(probs), sorted(probs))
        for sid, ps in probs.items():
            for p in ps[:3]:
                log.info("    - %s: %s", sid, p[:180])
        if not probs:
            break
    best = _best(out, ROUNDS + 1)
    film.write(project, plan, timeline, (out / f"film_v{best}.js").read_text())
    return best, json.loads((out / f"qa_v{best}.json").read_text())


def build_recipes(client, model, vmodel, subject, audience, plan, timeline, project: Path, out: Path):
    """The lesson as data (window.LESSON) drawn by tested recipes: layout and science are correct by construction.
    Every round looks at every second of every scene; each finding is re-checked by the stronger model on the
    full frame (only confirmed defects count); a failing scene is repaired, then repaired with "simplify", then
    replaced by a scene that cannot fail. So every scene ends clean, without anyone watching."""
    import hashlib
    from concurrent.futures import ThreadPoolExecutor
    from dextora_studio import qa, spec
    words = spec._words(timeline)
    by_line = {l["id"]: l for l in plan["lines"]}
    narr = {l["id"]: l["narration"] for l in plan["lines"]}
    slots = {l["id"]: l["slot"] for l in timeline["lines"]}
    fb_file = out / "fallbacks.json"
    fallbacks = json.loads(fb_file.read_text()) if fb_file.exists() else {}
    last = ROUNDS + 1                                    # repair rounds, then one round that applies the fallbacks
    for rnd in range(last + 1):
        sf = out / f"spec_v{rnd}.json"
        if not sf.exists():
            if rnd == 0:
                lesson, vprobs = spec.validate(spec.author(client, model, subject, audience, plan, timeline),
                                               plan, timeline)
            else:
                base = _best(out, rnd)
                lesson = json.loads((out / f"spec_v{base}.json").read_text())
                prev = json.loads((out / f"qa_v{base}.json").read_text())
                general = prev.get("general", []) + prev.get("page", [])
                # strikes: in how many checked rounds this scene had confirmed problems
                strikes = {sid: sum(1 for k in range(rnd) if (out / f"qa_v{k}.json").exists()
                                    and json.loads((out / f"qa_v{k}.json").read_text()).get(sid))
                           for sid in prev}
                bad = [i for i, sc in enumerate(lesson["scenes"]) if prev.get(sc["id"])]

                def repair(i):
                    sc = lesson["scenes"][i]
                    sid, n = sc["id"], strikes.get(sc["id"], 1)
                    if rnd == last or n >= 3:            # repaired twice and still failing: the scene that cannot fail
                        fallbacks[sid] = {"round": rnd, "was": sc.get("recipe"), "problems": prev[sid][:3]}
                        log.info("[studio] %s → fallback (%d failed checks)", sid, n)
                        return spec.fallback(sc, by_line.get(sid, {}))
                    extra = ([f"This scene has now failed {n} checks. SIMPLIFY it: remove the element that fails, "
                              f"use fewer elements, or switch to a simpler recipe from the catalogue that still shows "
                              f"the narration's point."] if n >= 2 else [])
                    log.info("[studio] repairing %s%s", sid, " (simplify)" if extra else "")
                    return spec.fix_scene(client, model, subject, sc, prev[sid] + general[:3] + extra,
                                          narr.get(sid, ""), words.get(sid, []),
                                          out / f"sheets_v{base}" / f"{sid}.jpg")
                with ThreadPoolExecutor(max_workers=8) as ex:
                    for i, fixed in zip(bad, ex.map(repair, bad)):
                        lesson["scenes"][i] = fixed
                fb_file.write_text(json.dumps(fallbacks, indent=1, ensure_ascii=False))
                lesson, vprobs = spec.validate(lesson, plan, timeline)
            sf.write_text(json.dumps(lesson, indent=1, ensure_ascii=False))
            (out / f"spec_v{rnd}.problems.json").write_text(json.dumps(vprobs, indent=1, ensure_ascii=False))
        lesson = json.loads(sf.read_text())
        spec.write(project, plan, timeline, lesson)
        qf = out / f"qa_v{rnd}.json"
        if not qf.exists():
            vp = out / f"spec_v{rnd}.problems.json"
            probs = qa.merge(json.loads(vp.read_text()) if vp.exists() else {}, qa.dom_check(project, timeline))
            if "page" not in probs:
                sheets = qa.scene_sheets(project, timeline, out / f"sheets_v{rnd}")
                facts = spec.facts(lesson)
                # a scene that did not change (same spec, same slot, same kit) renders the same frames: it keeps
                # its earlier VERIFIED verdict instead of a fresh look — rounds only re-judge what was repaired
                vc_file = out / "vision_cache.json"
                vc = json.loads(vc_file.read_text()) if vc_file.exists() else {}
                kit = (project / "kit.js").read_text() + (project / "recipes.js").read_text()
                key = {sc["id"]: hashlib.sha1((json.dumps(sc, sort_keys=True) + json.dumps(slots.get(sc["id"]))
                                               + kit).encode()).hexdigest() for sc in lesson["scenes"]}
                fresh = {sid: f for sid, f in sheets.items() if key.get(sid) not in vc}
                found = qa.vision_sheets(client, vmodel, subject, audience, plan, fresh, facts)
                found, dropped = qa.verify(client, model, subject, project, plan, found, facts,
                                           out / f"verify_v{rnd}")
                for x in dropped:
                    log.info("    (not confirmed, dropped) %s", x[:160])
                for sid in fresh:
                    if not any("[not reviewed]" in x for x in found.get(sid, [])):
                        vc[key[sid]] = found.get(sid, [])
                vc_file.write_text(json.dumps(vc, indent=1, ensure_ascii=False))
                seen = {sid: vc[key[sid]] for sid in sheets if sid not in fresh and vc.get(key.get(sid))}
                log.info("[studio] frame review: %d scenes looked at, %d unchanged (verdict kept), %d findings "
                         "dropped as unconfirmed", len(fresh), len(sheets) - len(fresh), len(dropped))
                probs = qa.merge(probs, found, seen)
            qf.write_text(json.dumps(probs, indent=1, ensure_ascii=False))
        probs = json.loads(qf.read_text())
        log.info("[studio] recipes v%d: %d problems in %s", rnd, qa.count(probs), sorted(probs))
        for sid, ps in probs.items():
            for p in ps[:3]:
                log.info("    - %s: %s", sid, p[:180])
        if not probs:
            break
    best = _best(out, last + 1)
    spec.write(project, plan, timeline, json.loads((out / f"spec_v{best}.json").read_text()))
    if fallbacks:
        log.info("[studio] scenes that fell back to a simple card: %s (see fallbacks.json)", sorted(fallbacks))
    return best, json.loads((out / f"qa_v{best}.json").read_text())


def burn_captions(project: Path, video: Path, dest: Path) -> None:
    from dextora_studio import st
    ass = project / "captions.ass"
    # clean (outlined) captions, moved to the bottom edge below: a boxed plate is drawn separately and stays put
    st.run("captions", str(project / "voice" / "vo.words.json"), "--style", "clean", "--aspect", "16:9",
           "--font", str(FONT), "-o", str(ass), timeout=300, check=True)
    # lower the caption band to the bottom edge (MarginV, field 22 of the ASS Style line): the figure ends above it
    lines = ass.read_text().splitlines()
    for i, l in enumerate(lines):
        if l.startswith("Style:"):
            f = l.split(",")
            if len(f) >= 23:
                f[21] = "30"
                lines[i] = ",".join(f)
    ass.write_text("\n".join(lines) + "\n")
    brand = (f"drawtext=fontfile={FONT}:text=Dextora:fontsize=30:fontcolor=white@0.62:x=w-tw-96:y=58")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
                    f"subtitles={ass}:fontsdir={FONT.parent},{brand}", "-c:v", "libx264", "-crf", "17",
                    "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(dest)],
                   check=True)


def build(topic: str, subject: str, grade: int | None, out: Path, seconds: int = 120, voice_name: str = "Aoede",
          engine: str = "auto") -> Path:
    from google import genai
    from config import settings
    from dextora_board import author as board_author
    from dextora_studio import assets as assets_mod, audio, plan as plan_mod, st, voice
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    model = os.getenv("BOARD_MODEL") or settings.GEMINI_REASONING_MODEL
    vmodel = settings.TEXTBOOK_POINT_MODEL
    audience = plan_mod._audience(grade, subject)
    project = out / "project"
    project.mkdir(exist_ok=True)

    pf = out / "plan.json"
    if not pf.exists():
        p, changes = plan_mod.make(client, model, topic, subject, grade, seconds)
        pf.write_text(json.dumps(p, indent=1, ensure_ascii=False))
        (out / "review.json").write_text(json.dumps({"changes": changes}, indent=1, ensure_ascii=False))
        log.info("[studio] plan: %d lines, %d fact-check fixes", len(p["lines"]), len(changes))
    plan = plan_mod.roles(json.loads(pf.read_text()))
    pf.write_text(json.dumps(plan, indent=1, ensure_ascii=False))

    timeline = voice.voice(plan["lines"], project / "voice", client, voice_name)
    log.info("[studio] voice: %.0fs (%d lines)", timeline["duration"], len(timeline["lines"]))
    if engine == "auto":
        engine = "recipes"
    audio.write_mix(project, timeline, include_voice=(engine != "manim"))

    if engine == "recipes":
        best, final_probs = build_recipes(client, model, vmodel, subject, audience, plan, timeline, project, out)
    elif engine == "manim":
        best, final_probs = build_manim(client, model, vmodel, subject, audience, plan, timeline, project, out)
    elif engine == "film":
        best, final_probs = build_film(client, model, vmodel, subject, audience, plan, timeline, project, out)
    else:
        got = assets_mod.gather(project, plan, client, vmodel)
        log.info("[studio] assets: %d", sum(len(v) for v in got.values()))
        best, final_probs = build_dom(client, model, vmodel, subject, audience, plan, timeline, got, project, out)
    log.info("[studio] rendering version %d (%d open problems)", best, sum(len(v) for v in final_probs.values()))

    dest = out / f"{out.name}.mp4"
    for old in out.glob(f"{out.name}*.mp4"):
        old.unlink()
    if engine == "manim":
        raw = out / "manim_final.mp4"
        raw.unlink(missing_ok=True)
        st.run("manim", "render", str(project), "--quality", "final", "--mix", str(project / "audio" / "mix.json"),
               "-o", str(raw), timeout=7200, check=True)
        burn_captions(project, raw, dest)
    else:
        st.run("render", str(project), "-o", str(dest), timeout=7200, check=True)
    rc, qa_rep = st.run_json("qa", str(dest), timeout=1800)
    (out / "showtime_qa.json").write_text(json.dumps(qa_rep, indent=1)[:200000])
    for credits in list(project.glob("**/*credits*.txt")) + list(out.glob("*credits*.txt")):
        shutil.copy(credits, out / "CREDITS.txt")
        break

    tin = sum(u["in"] for u in board_author.USAGE)
    tout = sum(u["out"] + u["thinking"] for u in board_author.USAGE)
    usd = 0.0
    for u in board_author.USAGE:          # Pro authors and repairs; Flash looks at the frames (priced per model)
        flash = "flash" in u["model"]
        pin = float(os.getenv("FLASH_PRICE_IN" if flash else "BOARD_PRICE_IN", "0.5" if flash else "2"))
        pout = float(os.getenv("FLASH_PRICE_OUT" if flash else "BOARD_PRICE_OUT", "3" if flash else "12"))
        usd += (u["in"] * pin + (u["out"] + u["thinking"]) * pout) / 1e6
    (out / "usage.json").write_text(json.dumps({"calls": board_author.USAGE, "tokens_in": tin,
                                                 "tokens_out_incl_thinking": tout, "usd": round(usd, 3),
                                                 "inr": round(usd * 85, 1)}, indent=1))
    review = out / "NEEDS_REVIEW.md"
    open_probs = [f"{k}: {p}" for k, v in final_probs.items() for p in v]
    if open_probs:
        review.write_text("# Needs review\n\nThe automatic repair rounds left these open; the video is NOT marked "
                          "ready.\n\n" + "\n".join(f"- {p}" for p in open_probs) + "\n")
    elif review.exists():
        review.unlink()
    log.info("[studio] authoring cost: %d in / %d out tokens = $%.2f (₹%.0f)", tin, tout, usd, usd * 85)
    log.info("[studio] VIDEO_READY %s%s", dest, "  — NEEDS_REVIEW" if open_probs else "")
    return dest


def main() -> None:
    if os.name == "nt" and not sys.flags.utf8_mode:
        # Windows reads and writes text as cp1252 by default; lessons hold Hindi, ₹ and ° → run in UTF-8 mode
        sys.exit(subprocess.call([sys.executable, "-X", "utf8", "-m", "dextora_studio", *sys.argv[1:]]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--topic", required=True)
    from dextora_studio.plan import UPSC
    ap.add_argument("--subject", choices=["maths", "physics", "chemistry", *sorted(UPSC)], required=True,
                    help="a school subject, or a UPSC GS subject (history, polity, geography, economy, …)")
    ap.add_argument("--grade", type=int, default=None)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--voice", default="Aoede")
    ap.add_argument("--engine", choices=["auto", "recipes", "film", "dom", "manim"], default="auto",
                    help="auto = recipes: the canvas film engine drawing a data lesson, for every subject")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "google_genai", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    build(a.topic, a.subject, a.grade, a.out, a.seconds, a.voice, a.engine)


if __name__ == "__main__":
    main()
