"""
A persona episode → finished video.

    python -m dextora_cut.show influencer --topic "Total internal reflection" --lesson output/edu3_tir
    python -m dextora_cut.show anchor     --topic "..."                        --lesson output/edu3_tir

Writes the persona's script and voice (persona.episode), lip-syncs the presenter for every beat (QA-gated),
then edits it in the persona's format: the influencer as a vertical creator reel (pop skin), the anchor as a
16:9 news explainer (broadcast package). Every step is cached under output/persona_<key>/.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

COMMON = (" One single continuous shot from the first frame to the last: no cuts, no scene changes, no zoom, the "
          "same clothes and the same framing throughout. Steady locked-off camera. No text, no captions, no logos.")


def plan(p, scenes: list[dict]) -> list[dict]:
    """Deterministic edit for a persona episode: the script already chose each beat's visual."""
    beats, cycle = [], 0
    for i, s in enumerate(scenes):
        kind = s.get("visual_kind")
        info = "diagram" if kind == "diagram" else "footage" if kind else "none"
        if info == "none" and s.get("kind") in ("checklist", "keyword"):
            info = s["kind"]
        b = {"beat": s["scene_id"], "narration": s["narration"], "info": info, "items": s.get("items", []),
             "card": s.get("card", ""),
             "headline": s.get("headline_hint", ""), "keywords": s.get("keywords_hint", [])[:2],
             "role": "rule" if i in (0, len(scenes) - 1) or info == "checklist" else "explain"}
        if p.canvas == "vertical":
            b["presenter"] = {"none": "full", "checklist": "full", "diagram": "circle"}.get(info, "card")
        else:
            if info in ("checklist", "keyword"):
                b["layout"] = "graphic"                       # a full-screen news graphic, voice-over
            elif info == "none":
                b["layout"] = "anchor"
            elif info == "diagram":
                b["layout"] = "visual"
            else:
                b["layout"] = ("ots", "double", "visual")[cycle % 3]; cycle += 1
        beats.append(b)
    return beats


def describe(b: dict, s: dict, has_presenter: bool) -> str:
    """What the beat ACTUALLY shows after fallbacks — the final check judges against this, not the plan."""
    foot = f"footage of {s.get('broll') or s.get('concept')}" if b["info"] == "footage" else ""
    lay = b.get("layout")
    if lay is not None:                                       # broadcast
        if lay == "graphic":
            return "full-screen news graphic (title bar + numbered points), no presenter"
        if lay == "visual":
            return f"full-screen {foot or b['info']} with a lower-third strap, no presenter"
        if not has_presenter:
            return f"full-screen {foot}, no presenter" if foot else "branded title slate (headline + name), no presenter"
        return {"anchor": "the news anchor at the desk",
                "ots": f"the news anchor with a box over his shoulder showing {foot}",
                "double": f"two boxes: the anchor (left) and {foot} (right)"}.get(lay, "the news anchor")
    if not has_presenter:                                     # vertical, the presenter's clip was rejected
        return f"{foot or b['info']} only, no presenter"
    pres = {"full": "the presenter full screen", "card": "the presenter in a card", "circle": "the presenter in a circle"}
    extra = {"footage": f" below {foot}", "diagram": " beside a diagram", "checklist": " with a checklist",
             "keyword": f" below a card reading '{b.get('card') or ' '.join(b.get('keywords', []))}'"}.get(b["info"], "")
    return pres.get(b.get("presenter"), "the presenter") + extra


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("persona", choices=["influencer", "anchor", "host"])
    ap.add_argument("--topic", required=True)
    ap.add_argument("--lesson", type=Path, help="reuse a finished lesson's visuals; omit to generate b-roll")
    ap.add_argument("--lang", choices=["english", "hinglish", "bhojpuri"], default="english")
    ap.add_argument("--slug", default="", help="output folder suffix: output/persona_<key>_<slug>")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--motion-url", default="http://127.0.0.1:8700")
    ap.add_argument("--no-final-qa", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for n in ("httpx", "google_genai"):
        logging.getLogger(n).setLevel(logging.WARNING)
    log = logging.getLogger("show")

    import shutil
    from google import genai
    from config import settings
    from dextora_cut import avatar, compose, compose_tv, final_qa, sound
    from dextora_cut import persona as P
    from dextora_cut.__main__ import PRESETS, lesson_inputs, vertical_textbook

    p = P.PERSONAS[a.persona]
    out = Path(f"output/persona_{p.key}" + (f"_{a.slug}" if a.slug else ""))
    out.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    # the same face across every video of a persona: reuse its portrait when it already exists
    photo = out / "presenter.png"
    known = PRESETS / "teacher_f.png" if p.key == "host" else Path(f"output/persona_{p.key}/presenter.png")
    if not photo.exists() and known.exists():
        shutil.copy(known, photo)
    photo = P.photo(client, settings.GEMINI_IMAGE_MODEL, p, photo)
    dest = out / f"{p.key}.mp4"
    rejected = out / "rejected"

    fb_file = out / "fallbacks.json"                          # layers dropped after repeated failures
    fallbacks = {int(k): v for k, v in json.loads(fb_file.read_text()).items()} if fb_file.exists() else {}

    def build(rnd: int):
        seed_offset = 7919 * rnd                              # a repair round never re-draws the same take
        if a.lesson:
            ep = P.episode(a.lesson, p, a.topic, out, client, a.seconds)
        else:
            ep = P.episode_open(p, a.topic, out, client, a.motion_url, a.seconds, a.lang, seed_offset=seed_offset)
        meta = json.loads((ep / "script.json").read_text())
        scenes = meta["scenes"]
        for sc in scenes:                                     # a b-roll that kept failing: the beat is presenter-led
            if fallbacks.get(sc["scene_id"]) == "no_visual" and sc.get("broll"):
                sc["visual_kind"], sc["kind"], sc["broll"] = "", "none", ""
        _, audio, footage, diagram = lesson_inputs(ep)
        for n, v in fallbacks.items():
            if v == "no_visual":
                footage.pop(n, None)
        beats = plan(p, scenes)
        for b in beats:                                       # a presenter that kept failing: a branded card instead
            if fallbacks.get(b["beat"]) == "no_presenter":
                b["card"] = b.get("card") or b.get("headline") or ""
                if p.canvas == "vertical":
                    b["presenter"], b["info"] = "off", "keyword"
                else:
                    b["layout"], b["info"] = "graphic", "keyword"
        size = (768, 1344) if p.canvas == "vertical" else (1344, 768)
        on_screen = [b for b in beats if b.get("layout") not in ("visual", "graphic")]   # never render an unseen presenter
        on_screen = [b for b in on_screen if fallbacks.get(b["beat"]) != "no_presenter"
                     and not (p.canvas == "vertical" and b.get("presenter") == "off")]
        clips = avatar.render([{"beat": b["beat"], "presenter": "full"} for b in on_screen], audio, photo,
                              out / "presenter", a.motion_url, size=size, all_beats=True, seed_offset=seed_offset,
                              prompt=f"Photorealistic video, real camera footage. {p.motion_brief}{COMMON}",
                              text_check=lambda clip: P.has_text(client, clip))
        silent = out / f"{p.key}_mix.mp4"
        if p.canvas == "vertical":
            vertical_textbook(ep, out, [{"beat": s["scene_id"]} for s in scenes], audio, diagram, client)
            compose.render(beats, audio, clips, footage, diagram, silent, skin=p.skin)
        else:
            compose_tv.render(beats, audio, clips, footage, diagram, silent, name=p.name,
                              role=meta.get("desk") or p.role,
                              ticker_items=meta.get("ticker") or p.extra.get("ticker", []))
        secs = sum(wave.open(str(audio[b["beat"]])).getnframes() / 24000 for b in beats)
        bed = sound.music(client, settings.MUSIC_MODEL, secs, out / "music.mp3",
                          brief=p.extra.get("music", sound.MUSIC_BRIEF))
        sound.finish(silent, silent.with_suffix(".narration.wav"), silent.with_suffix(".events.json"), secs, bed, dest)
        # the timeline the final check watches against
        t, timeline = 0.0, []
        for b, s in zip(beats, scenes):
            d = wave.open(str(audio[b["beat"]])).getnframes() / 24000
            shows = describe(b, s, b["beat"] in clips)
            ours = [b["narration"], b.get("headline", ""), *b.get("keywords", []), *b.get("items", []), b.get("card", ""),
                    *meta.get("ticker", []), meta.get("desk", ""), p.name, p.role, "Dextora", "DEXTORA NEWS", "EXPLAINER",
                    "LATEST", "AS SEEN HERE"]
            timeline.append({"beat": b["beat"], "start": t, "end": t + d, "shows": shows, "narration": b["narration"],
                             "ours": [o for o in ours if o]})
            t += d
        return ep, beats, clips, timeline

    repaired: list[str] = []
    result = {"issues": []}
    strikes: dict[tuple[int, str], int] = {}
    for rnd in range(4):                  # build → watch → re-render (×2) → drop the layer → confirm
        ep, beats, clips, timeline = build(rnd)
        if a.no_final_qa:
            break
        try:
            result = final_qa.review_frames(client, settings.TEXTBOOK_POINT_MODEL, dest, timeline, photo)
        except Exception as exc:
            log.warning("  [final-qa] skipped (%s)", exc)
            result = {"issues": [], "skipped": str(exc)}
            break
        (out / f"final_qa_round{rnd + 1}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
        high = [i for i in result.get("issues", []) if i.get("severity") == "high"]
        log.info("  [final-qa] round %d: %d issue(s), %d high", rnd + 1, len(result["issues"]), len(high))
        fix = [i for i in high if i.get("layer") in ("presenter", "visual")]
        if not fix or rnd == 3:
            break
        rejected.mkdir(exist_ok=True)
        for i in fix:
            n, layer = int(i.get("beat", 0)), i["layer"]
            strikes[(n, layer)] = strikes.get((n, layer), 0) + 1
            if strikes[(n, layer)] >= 3:                      # failed twice after re-rendering: drop that layer
                fallbacks[n] = "no_presenter" if layer == "presenter" else "no_visual"
                fb_file.write_text(json.dumps(fallbacks, indent=2))
                if layer == "visual":                         # never regenerate a dropped shot on the next build
                    sj = ep / "script.json"
                    m = json.loads(sj.read_text())
                    for sc in m["scenes"]:
                        if sc["scene_id"] == n:
                            sc["visual_kind"], sc["kind"], sc["broll"] = "", "none", ""
                    sj.write_text(json.dumps(m, indent=2, ensure_ascii=False))
                repaired.append(f"beat {n} {layer} → dropped")
                log.info("  [final-qa] beat %d %s still failing → %s", n, layer, fallbacks[n])
                continue
            moved = []
            if layer == "presenter":
                for f in [out / "presenter" / f"presenter_{n:02d}.mp4", *(out / "presenter").glob(f"presenter_{n:02d}_take*.mp4")]:
                    if f.exists():
                        f.replace(rejected / f"r{rnd + 1}_{f.name}"); moved.append(f.name)
            else:
                for f in (ep / "video").glob(f"scene_{n}_veo*"):
                    f.replace(rejected / f"r{rnd + 1}_{f.name}"); moved.append(f.name)
            if moved:
                repaired.append(f"beat {n} {layer} re-rendered")
                log.info("  [final-qa] beat %d %s → re-render (%s)", n, layer, i.get("issue", "")[:80])
    remaining = [i for i in result.get("issues", []) if i.get("severity") == "high"]
    if remaining:
        final_qa.write_report(out / "NEEDS_REVIEW.md", dest, {"issues": remaining}, repaired)
        print(f"NEEDS_REVIEW={out / 'NEEDS_REVIEW.md'}")
    else:
        (out / "NEEDS_REVIEW.md").unlink(missing_ok=True)
    print(f"VIDEO_READY={dest}")


if __name__ == "__main__":
    main()
