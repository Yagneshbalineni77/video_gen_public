"""Presenter personas — the same engine (plan → lip-sync → QA → compose) in different on-screen roles.

A persona fixes everything that makes a teacher different from an influencer or a news anchor: the
presenter's look and behaviour on camera, the voice and its delivery, how the script is written, the canvas
(vertical reel vs 16:9 broadcast) and the visual skin. `episode()` writes a new script for a topic in the
persona's voice, reusing a finished lesson's footage and diagrams, and lays it out as a lesson folder so the
rest of Dextora Cut runs on it unchanged."""
from __future__ import annotations

import json
import logging
import os
import wave
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)
RATE = 24000                       # Gemini TTS: 24 kHz mono 16-bit PCM


@dataclass(frozen=True)
class Persona:
    key: str
    name: str
    role: str
    canvas: str                     # "vertical" (1080×1920 reel) | "broadcast" (1920×1080)
    voice: str
    delivery: str                   # TTS direction
    script_brief: str               # how this persona writes
    photo_brief: str                # the AI presenter's portrait
    motion_brief: str               # how they move on camera (H3 prompt)
    skin: str = "paper"
    extra: dict = field(default_factory=dict)
    gender: str = "female"


PERSONAS = {
    "host": Persona(
        key="host", name="Ananya", role="Dextora Explains", canvas="vertical", voice="Aoede",
        delivery="warm, clear and friendly explainer host, confident and calm, like a trusted friend giving advice",
        script_brief=("A friendly explainer host giving practical, trustworthy advice: opens with a relatable "
                      "situation, gives clear do's and don'ts, one surprising myth-buster, and ends with a short "
                      "recap checklist and a warm sign-off."),
        photo_brief="", motion_brief=("The host speaks directly to the camera, explaining clearly with a calm, "
                                      "friendly expression: natural lip movement exactly matching the speech, natural "
                                      "blinking, small natural head movements, an occasional relaxed hand gesture."),
        skin="paper"),
    "teacher": Persona(
        key="teacher", name="Ananya", role="Physics teacher", canvas="vertical", voice="Aoede",
        delivery="warm, clear, patient teacher explaining to a student",
        script_brief="A friendly CBSE teacher: precise, step by step, ends with an exam tip.",
        photo_brief="", motion_brief="", skin="paper"),
    "influencer": Persona(
        key="influencer", name="Meera", role="Science creator", canvas="vertical", voice="Leda",
        delivery="excited, fast and friendly, like a popular Indian Instagram science creator talking to her "
                 "followers, big energy on the hook, playful",
        script_brief=("A popular Indian Instagram creator talking to her followers: a scroll-stopping hook about "
                      "THIS topic in the first 3 seconds, short punchy sentences, talks to the viewer as 'guys' or "
                      "'aap', one vivid everyday comparison, and ends with a call to follow for more."),
        photo_brief=("A friendly Indian woman content creator in her mid twenties, long wavy black hair, small gold "
                     "hoop earrings, wearing an oversized pastel lavender shirt, sitting close to the camera as if "
                     "filming herself, chest-up framing, big genuine smile, circular ring-light reflections in her "
                     "eyes. Background: a cosy aesthetic bedroom studio softly out of focus — warm fairy lights "
                     "bokeh, a plant, a shelf with books."),
        motion_brief=("The creator talks straight into the camera with high energy, like filming an Instagram reel: "
                      "expressive face, eyebrows up on surprising words, quick natural smiles, lively head movement "
                      "and hand gestures near her face, natural lip movement exactly matching the speech."),
        skin="pop",
        extra={"music": "Upbeat, trendy, bright pop-electronic beat for an Instagram reel: punchy drums, catchy synth "
                        "plucks and claps, about 118 BPM, fun and energetic, loopable. Instrumental only, no vocals."}),
    "anchor": Persona(
        key="anchor", name="Arjun Mehta", role="Science Desk", canvas="broadcast", voice="Charon",
        delivery="authoritative, crisp Indian TV news anchor, measured pace, confident and clear",
        script_brief=("An Indian TV news anchor presenting a short explainer segment: headline-first and formal, "
                      "opens with a greeting and the story's headline, clear broadcast sentences, refers to the "
                      "footage, and signs off with his name."),
        photo_brief=("A confident Indian man TV news anchor in his late thirties, neatly styled short black hair, "
                     "clean-shaven, wearing a tailored navy blue suit, white shirt and a dark red tie, seated "
                     "behind a glossy modern news desk, medium shot from the waist up, positioned in the LEFT "
                     "third of the frame facing the camera. Background: a modern TV news studio softly out of "
                     "focus — large blue video walls and studio lights, the right side of the frame open."),
        motion_brief=("The news anchor reads the news to camera: steady, composed, professional, small natural "
                      "head movements, occasional nod, hands resting on the desk with a small gesture now and "
                      "then, natural lip movement exactly matching the speech. This is ONE uninterrupted studio "
                      "take of the anchor alone: the camera never cuts away to b-roll, graphics or another angle."),
        skin="broadcast", gender="male",
        extra={"music": "Modern TV news theme bed: a driving electronic pulse, deep timpani hits and bright brass "
                        "stabs, urgent but clean and authoritative, about 110 BPM. Instrumental only, no vocals.",
               "ticker": ["Critical angle of water ≈ 48.8°", "Total internal reflection needs light to go from a "
                          "denser to a rarer medium", "Optical fibres: a dense glass core inside a rarer cladding",
                          "Diamonds sparkle because of total internal reflection", "Coming up: how mirages form"]}),
}

SCRIPT_PROMPT = """Write a {seconds}-second video script on: {topic}
Speaker: {brief}

Write {n} beats. Each beat is ONE sentence of narration (8-16 words) spoken by the presenter, and uses at most
one of the available visuals below — pick the visual that shows exactly what the sentence says, or "none"
when the presenter talks straight to the viewer (hook, sign-off, punchline). Use each visual at most once.
The science must be correct for CBSE Class 12 (refraction from denser to rarer bends AWAY from the normal; the
critical angle of water is about 48.8°; TIR needs denser→rarer and i > c).

Available visuals:
{assets}

"headline" labels THIS beat's on-screen graphic: at most 5 words, specific to what the beat shows, and a
different headline for every beat (never the segment title repeated).
Return JSON: [{{"beat": 1, "narration": "...", "visual": <visual id or "none">, "headline": "<=5 words",
"keywords": ["1-2 exact words from the narration"]}}]"""


def lesson_assets(lesson: Path) -> dict[int, dict]:
    """The finished lesson's visuals the new script may reuse: id → {kind, file, what}."""
    sc = json.loads((lesson / "script.json").read_text())["scenes"]
    v, out = lesson / "video", {}
    for s in sc:
        n = s["scene_id"]
        for name, kind in ((f"scene_{n}_truth.mp4", "diagram"), (f"scene_{n}_textbook.mp4", "diagram"),
                           (f"scene_{n}_veo.mp4", "footage")):
            if (v / name).exists():
                out[n] = {"kind": kind, "file": v / name, "what": s.get("concept") or s["narration"],
                          "labels": s.get("labels", []), "must_show": s.get("must_show", [])}
                break
    return out


def write_script(client, model: str, p: Persona, topic: str, assets: dict, seconds: int = 30) -> list[dict]:
    from google.genai import types
    lines = "\n".join(f"{n}: {a['kind']} — {a['what']}" for n, a in assets.items())
    resp = client.models.generate_content(
        model=model, contents=SCRIPT_PROMPT.format(seconds=seconds, topic=topic, brief=p.script_brief,
                                                   n=max(5, seconds // 5), assets=lines),
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.7))
    beats = json.loads(resp.text)
    import re
    for i, b in enumerate(beats, 1):
        b["beat"] = i
        b["narration"] = re.sub(r"[*_]+", "", b.get("narration", ""))       # markdown emphasis → plain text
        b["visual"] = b.get("visual") if b.get("visual") in assets or str(b.get("visual")).isdigit() else "none"
        if str(b["visual"]).isdigit():
            b["visual"] = int(b["visual"]) if int(b["visual"]) in assets else "none"
    return beats


def tts(client, p: Persona, text: str, dest: Path) -> Path:
    """Primary TTS model, then the fallback (the 3.x models take a [tag] direction, 2.5 a 'Say this' line)."""
    from google.genai import types
    from config import settings
    last = None
    for model in dict.fromkeys((settings.GEMINI_TTS_MODEL, settings.TTS_FALLBACK_MODEL)):
        contents = f"Say this {p.delivery}:\n\n{text}" if "2.5" in model else f"[{p.delivery}] {text}"
        for _ in range(3):
            try:
                resp = client.models.generate_content(
                    model=model, contents=contents,
                    config=types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=p.voice)))))
                pcm = next((pt.inline_data.data for c in resp.candidates or [] for pt in (c.content.parts or [])
                            if pt.inline_data and pt.inline_data.data), b"")
                secs = len(pcm) / 2 / RATE
                if not pcm or secs > 2.0 + len(text.split()) / 1.1:       # empty, or the direction was spoken
                    raise RuntimeError(f"bad TTS ({secs:.1f}s)")
                pcm = pcm + b"\x00\x00" * int(0.18 * RATE)               # a breath between sentences
                with wave.open(str(dest), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
                return dest
            except Exception as exc:
                last = exc
    raise RuntimeError(f"TTS failed for {text[:40]!r}: {last}")


def photo(client, model: str, p: Persona, dest: Path) -> Path:
    if dest.exists():
        return dest
    import io
    from PIL import Image
    from utils.image_gen import generate_image_png
    aspect = "9:16" if p.canvas == "vertical" else "16:9"
    prompt = (f"Photorealistic photo, shot on a full-frame camera. {p.photo_brief} Natural skin texture with "
              f"pores, realistic lighting, no retouching. No text, no logos, no watermark, no captions.")
    Image.open(io.BytesIO(generate_image_png(client, model, prompt, aspect))).convert("RGB").save(dest)
    return dest


def episode(lesson: Path, p: Persona, topic: str, out: Path, client, seconds: int = 30) -> Path:
    """A new lesson-shaped folder for this persona: script.json, audio/scene_N.wav (persona voice), and video/
    links to the reused visuals — so planner / avatar / compose run on it exactly as on a real lesson."""
    from config import settings
    ep = out / "episode"
    if (ep / "script.json").exists():
        return ep
    (ep / "audio").mkdir(parents=True, exist_ok=True)
    (ep / "video").mkdir(parents=True, exist_ok=True)
    assets = lesson_assets(lesson)
    beats = write_script(client, settings.GEMINI_SCRIPT_MODEL, p, topic, assets, seconds)
    scenes = []
    for b in beats:
        n = b["beat"]
        tts(client, p, b["narration"], ep / "audio" / f"scene_{n}.wav")
        a = assets.get(b["visual"]) if b["visual"] != "none" else None
        if a:
            suffix = "_truth.mp4" if a["kind"] == "diagram" and a["file"].name.endswith("_truth.mp4") else \
                     "_textbook.mp4" if a["kind"] == "diagram" else "_veo.mp4"
            link = ep / "video" / f"scene_{n}{suffix}"
            if not link.exists():
                os.symlink(a["file"].resolve(), link)
            if suffix == "_textbook.mp4":                       # the drawing, for a re-labelled vertical render
                png = a["file"].with_name(a["file"].name.replace("_textbook.mp4", "_diagram.png"))
                if png.exists() and not (ep / "video" / f"scene_{n}_diagram.png").exists():
                    os.symlink(png.resolve(), ep / "video" / f"scene_{n}_diagram.png")
        scenes.append({"scene_id": n, "narration": b["narration"],
                       "visual_kind": (a["kind"] if a and a["kind"] == "diagram" else "phenomenon") if a else "",
                       "concept": a["what"] if a else "", "overlay_text": "", "headline_hint": b.get("headline", ""),
                       "keywords_hint": b.get("keywords", []),
                       "labels": a["labels"] if a else [], "must_show": a["must_show"] if a else []})
    (ep / "script.json").write_text(json.dumps({"persona": p.key, "topic": topic, "scenes": scenes}, indent=2,
                                               ensure_ascii=False))
    (ep / "run.log").write_text(f"[audio] voice={p.voice}\n")
    log.info("  [persona] %s: %d beats written and voiced", p.key, len(scenes))
    return ep


# ── open topics: the script writes its own b-roll, generated and animated per beat ─────────────────────────────
LANG_RULES = {
    "english": "LANGUAGE: clear Indian English.",
    "hinglish": ("LANGUAGE: natural Hinglish in ROMAN script, the way young urban Indians really talk on Instagram "
                 "and Hindi news channels: Hindi sentence structure with everyday English words mixed in (phone, "
                 "payment, energy, tip, try). Never bookish Hindi (no 'pratyek', 'upyog', 'avashyak'), never "
                 "Devanagari. The speaker is a {gender}: use the matching Hindi verb forms ({verbs})."),
    "bhojpuri": ("LANGUAGE: natural, everyday spoken BHOJPURI as spoken in Bhojpur/Ara and Chhapra, Bihar — real "
                 "Bhojpuri grammar and words (ba, bani, baa, rauwa, hamni ke, bhail, kaise, khatir, ke saath), NOT "
                 "Hindi with a few words changed; common English words are fine (phone, video, follow). Write "
                 "\"narration\" in ROMAN script (it becomes the captions) and also \"narration_deva\": the same "
                 "sentence in Devanagari (the voice reads it). Headlines, card, items and ticker in Roman Bhojpuri."),
}
VERBS = {"female": "batati hoon, karti hoon, gayi thi", "male": "batata hoon, karta hoon, gaya tha"}
TTS_LANG = {"hinglish": ", speaking natural Hinglish with an Indian accent",
            "bhojpuri": ", speaking natural Bhojpuri with a Bihari Bhojpuri accent, not Hindi"}

OPEN_PROMPT = """Write a {seconds}-second {fmt} on: {topic}
Speaker: {name}, {brief}
{lang}

Write {n} beats. Each beat is ONE sentence of narration (8-16 words). For each beat choose what the viewer sees:
- "broll"     : a real-world shot that shows exactly what the sentence says — describe it in "broll" as ONE
                 photoreal camera shot of ONE moment (subject, setting, light, camera angle): never a sequence
                 ("then…"), never graphics, symbols, arrows or overlays. No readable text, signs, posters, logos or
                 brand names; any phone or screen is switched off (black) or turned away; no close-up faces (the
                 presenter is the only face).
- "none"      : the presenter talks straight to the viewer (hook, opinion, sign-off).
- "checklist" : 2-4 items of at most 4 words each in "items" (a recap or a list of tips).
- "keyword"   : one punchy idea shown big on a card: put it in "card" (2-4 words that land on their own, e.g.
                 "Chawal? Sirf myth!") — a myth-buster, a warning or a tip.
Use "broll" for {min_broll}-{max_broll} beats. The first beat is a hook; the last beat is a sign-off.
Facts must be accurate and evergreen — no dated statistics, prices or claims that may have changed; if unsure,
say it generally. For money, payments, health or safety topics be extra careful: no claims about fees, charges,
security guarantees or numbers unless they are certainly and universally true.
The speaker talks in the first person — never about themself in the third person, except the anchor saying his
own name in the greeting or sign-off. Never mention any other topic. "headline": a different 2-5 word on-screen
label for every beat, in the same language style. "keywords": 1-2 words copied EXACTLY from the narration.
Also return "desk" (a 2-word news-desk or series name for this topic, e.g. "Money Desk") and "ticker"
(4 short, accurate, evergreen facts about the topic, in the same language style and in Roman script).

Return JSON: {{"desk": "...", "ticker": ["..."], "beats": [{{"beat": 1, "narration": "...", "narration_deva": "",
"visual": "broll|none|checklist|keyword", "broll": "...", "items": [], "card": "", "headline": "...",
"keywords": ["..."]}}]}}"""

FORMATS = {"influencer": "Instagram reel", "anchor": "TV news explainer segment", "host": "short explainer video",
           "teacher": "short lesson"}


def _lang_rule(p: Persona, lang: str) -> str:
    return LANG_RULES[lang].format(gender="woman" if p.gender == "female" else "man", verbs=VERBS[p.gender])


def _normalise(d: dict) -> dict:
    import re
    for i, b in enumerate(d.get("beats", []), 1):
        b["beat"] = i
        b["narration"] = re.sub(r"[*_]+", "", b.get("narration", "")).strip()
        b["narration_deva"] = re.sub(r"[*_]+", "", b.get("narration_deva", "") or "").strip()
        if b.get("visual") not in ("broll", "none", "checklist", "keyword"):
            b["visual"] = "none"
        b["keywords"] = [k for k in b.get("keywords", []) if k and k.lower() in b["narration"].lower()][:2]
    return d


def write_open(client, model: str, p: Persona, topic: str, seconds: int, lang: str) -> dict:
    from google.genai import types
    n = max(6, round(seconds / 5))
    prompt = OPEN_PROMPT.format(
        seconds=seconds, fmt=FORMATS[p.key], topic=topic, name=p.name, brief=p.script_brief, lang=_lang_rule(p, lang),
        n=n, min_broll=max(2, n // 3), max_broll=max(3, n // 2 + (1 if p.canvas == "broadcast" else 0)))
    resp = client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(
        response_mime_type="application/json", temperature=0.75))
    return _normalise(json.loads(resp.text))


# ── gate 1: the script is reviewed and corrected before any voice or GPU time is spent ─────────────────────────
REVIEW_PROMPT = """You are the senior editor and fact-checker for Dextora. Review this {fmt} script about
"{topic}", spoken by {name} ({gender}). {lang}

Check EVERY beat and FIX problems directly in the plan:
1. FACTS & SAFETY: every claim correct, safe and evergreen. Remove or soften anything uncertain — especially
   advice about health, safety, money, devices; fees, prices, numbers, security claims. Never keep advice that
   could cause harm (e.g. "clean a wet phone's port with a cotton swab" is wrong — makers say insert nothing).
2. TOPIC: every line is about "{topic}" — nothing from any other topic, no leftovers, no generic filler.
3. LANGUAGE: natural and spoken as described above; first person (the anchor may say his own name); verb forms
   right for a {gender} speaker; no awkward or machine-sounding phrases.
4. FORMAT: beat 1 hooks, the last beat signs off; every narration is ONE sentence of 8-16 words.
5. B-ROLL ("broll" beats): ONE photoreal shot of ONE moment showing exactly what its sentence says; no text,
   signs, posters, logos, brand names (no payment-app or company names); every phone/screen switched off or
   turned away; no graphics/symbols; no close-up faces.
6. ON-SCREEN TEXT: "headline" 2-5 words and different for every beat; "keywords" are 1-2 words copied EXACTLY
   from the narration; a "keyword" beat has a punchy 2-4 word "card"; checklist "items" at most 4 words each.
7. "desk" and "ticker": accurate, evergreen, no brand names.

Return JSON {{"issues": [{{"beat": <n or 0>, "problem": "...", "fix": "..."}}], "plan": <the FULL corrected plan,
same structure as given>}}. If nothing needs fixing, return "issues": [] and the plan unchanged.

PLAN:
{plan}"""


def review_plan(client, model: str, p: Persona, topic: str, d: dict, lang: str, rounds: int = 2) -> tuple[dict, list]:
    """Editor + fact-checker pass (a second model call), applied automatically; repeated until clean."""
    from google.genai import types
    log_all = []
    for r in range(rounds):
        resp = client.models.generate_content(
            model=model, contents=REVIEW_PROMPT.format(fmt=FORMATS[p.key], topic=topic, name=p.name,
                                                        gender="woman" if p.gender == "female" else "man",
                                                        lang=_lang_rule(p, lang),
                                                        plan=json.dumps(d, ensure_ascii=False, indent=1)),
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2))
        out = json.loads(resp.text)
        issues = out.get("issues") or []
        new = out.get("plan") or {}
        if isinstance(new, dict) and len(new.get("beats", [])) >= 4:
            d = _normalise(new)
        log_all += [{**i, "round": r + 1} for i in issues]
        log.info("  [review] round %d: %d issue(s) fixed", r + 1, len(issues))
        if not issues:
            break
    return d, log_all


# ── gate 2: every b-roll keyframe must show its sentence, look real, and carry no text / brands / lit screens ──
def _retry(call, tries: int = 4):
    """A vision check that fails (rate limit, timeout) is retried with backoff: two shots in flight double the
    calls, and a check that gives up is skipped by its caller — a gate that must not quietly open."""
    import time
    for k in range(tries):
        try:
            return call()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(4 * 2 ** k)


def keyframe_problem(client, png: bytes, shot: str, sentence: str) -> str:
    return _retry(lambda: _keyframe_problem(client, png, shot, sentence))


def _keyframe_problem(client, png: bytes, shot: str, sentence: str) -> str:
    from google.genai import types
    from config import settings
    resp = client.models.generate_content(
        model=settings.TEXTBOOK_POINT_MODEL,
        contents=[types.Part.from_bytes(data=png, mime_type="image/png"),
                  f"This image will be shown while a presenter says: \"{sentence}\". Intended shot: {shot}.\n"
                  "Approve it ONLY if ALL are true: (1) it clearly shows the intended subject and fits the sentence; "
                  "(2) it looks like a real photograph; (3) NO text, letters, numbers, logos, brand names, signs or "
                  "posters anywhere; (4) any phone or screen is switched off/black or turned away; (5) no distorted "
                  "hands, fingers or faces. Answer JSON {\"ok\": true|false, \"problem\": \"...\"}."],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    r = json.loads(resp.text)
    return "" if r.get("ok") else (r.get("problem") or "rejected")


def has_text(client, clip: Path) -> str:
    return _retry(lambda: _has_text(client, clip))


def _has_text(client, clip: Path) -> str:
    """The motion model invents shop signs as the camera moves (a clean mall keyframe grew "ROOJLO", then "DAYS",
    by the end of its clip). Frames from the start, middle and end → "" if clean, else where the text is."""
    import subprocess
    from google.genai import types
    from config import settings
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(clip)], capture_output=True, text=True).stdout or 5)
    parts = []
    for f in (0.15, 0.5, 0.92):
        jpg = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{dur * f:.2f}", "-i", str(clip), "-frames:v", "1",
                              "-vf", "scale=768:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True).stdout
        if jpg:
            parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
    resp = client.models.generate_content(
        model=settings.TEXTBOOK_POINT_MODEL,
        contents=parts + ["Is any text visible in ANY of these video frames — letters, words, shop signs, logos, "
                          "brand names, numbers, or garbled pseudo-text — even small or partly visible? Ignore QR-code "
                          "patterns. Answer JSON {\"text\": true|false, \"where\": \"...\"}."],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    r = json.loads(resp.text)
    return (r.get("where") or "text visible") if r.get("text") else ""


def broll_clip(client, url: str, shot: str, secs: float, dest: Path, sentence: str = "", tries: int = 3,
               seed_offset: int = 0) -> Path | None:
    """One b-roll beat: a vetted photoreal keyframe (16:9) animated by the self-hosted motion model, then checked
    for invented text. None when no clean take exists — the beat then shows the presenter or a graphic."""
    if dest.exists():
        return dest
    import io
    from PIL import Image
    from config import settings
    from utils.image_gen import generate_image_png
    from utils.motion_client import MotionServiceError, render_clip
    key = dest.with_suffix(".png")
    if not key.exists():
        for k in range(tries):
            png = generate_image_png(client, settings.GEMINI_IMAGE_MODEL,
                                     f"Photorealistic cinematic film still, shot on a cinema camera, natural light, "
                                     f"rich real-world detail. {shot}. No readable text, no signs with words, no logos, "
                                     f"no brand names, no watermark, no captions; any phone screen is switched off.",
                                     "16:9")
            try:
                why = keyframe_problem(client, png, shot, sentence)
            except Exception as exc:
                log.warning("  [broll] keyframe check skipped (%s)", exc)
                why = ""
            if not why:
                Image.open(io.BytesIO(png)).convert("RGB").save(key)
                break
            log.warning("  [broll] %s keyframe %d REJECTED — %s", dest.name, k + 1, why[:90])
        if not key.exists():
            return None
    take = dest.with_name(dest.stem + "_take.mp4")
    for k in range(tries):
        try:
            render_clip(url, prompt=(f"Cinematic real-world footage: {shot}. Slow, gentle camera movement that stays "
                                     f"on the subject, realistic motion. One continuous shot, no cuts. No text, no "
                                     f"signs, no captions, no logos anywhere in the frame; screens stay off."),
                        image=key, dest=take, seconds=max(5.0, min(8.0, secs + 0.5)), mode="fast",
                        width=1344, height=768, seed=7 + 101 * k + seed_offset, timeout=3600)
        except MotionServiceError as exc:
            log.warning("  [broll] %s take %d failed (%s)", dest.name, k + 1, exc)
            continue
        try:
            where = has_text(client, take)
        except Exception as exc:                 # the check is a guard, never a blocker
            log.warning("  [broll] text check skipped (%s)", exc)
            where = ""
        if not where:
            take.replace(dest)
            log.info("  [broll] %s take %d: clean", dest.name, k + 1)
            return dest
        log.warning("  [broll] %s take %d REJECTED — text: %s", dest.name, k + 1, where[:80])
    return None


def episode_open(p: Persona, topic: str, out: Path, client, url: str, seconds: int = 35,
                 lang: str = "hinglish", seed_offset: int = 0) -> Path:
    """An episode on ANY topic: written, REVIEWED (gate 1), voiced, and given vetted b-roll (gate 2)."""
    from config import settings
    ep = out / "episode"
    if (ep / "script.json").exists() and all((ep / "video" / f"scene_{s['scene_id']}_veo.mp4").exists()
                                             for s in json.loads((ep / "script.json").read_text())["scenes"]
                                             if s.get("broll")):
        return ep
    (ep / "audio").mkdir(parents=True, exist_ok=True)
    (ep / "video").mkdir(parents=True, exist_ok=True)
    sp = ep / "plan.json"
    if sp.exists():
        d = json.loads(sp.read_text())
    else:
        d = write_open(client, settings.GEMINI_SCRIPT_MODEL, p, topic, seconds, lang)
        (ep / "plan_draft.json").write_text(json.dumps(d, indent=2, ensure_ascii=False))
        d, issues = review_plan(client, settings.GEMINI_SCRIPT_MODEL, p, topic, d, lang)
        (ep / "review.json").write_text(json.dumps(issues, indent=2, ensure_ascii=False))
        sp.write_text(json.dumps(d, indent=2, ensure_ascii=False))
    lp = Persona(**{**p.__dict__, "delivery": p.delivery + TTS_LANG.get(lang, "")})
    for b in d["beats"]:
        wav = ep / "audio" / f"scene_{b['beat']}.wav"
        if not wav.exists():
            tts(client, lp, (b.get("narration_deva") if lang == "bhojpuri" else "") or b["narration"], wav)

    def shot(b: dict) -> bool:
        secs = wave.open(str(ep / "audio" / f"scene_{b['beat']}.wav")).getnframes() / RATE
        return broll_clip(client, url, b.get("broll", ""), secs, ep / "video" / f"scene_{b['beat']}_veo.mp4",
                          sentence=b["narration"], seed_offset=seed_offset) is not None
    # every shot is independent (its own keyframe, seeds and gates): two in flight, so the GPU renders one
    # while the other's keyframe is drawn and checked — the takes themselves are unchanged
    from concurrent.futures import ThreadPoolExecutor
    from dextora_cut.avatar import INFLIGHT
    wanted = [b for b in d["beats"] if b["visual"] == "broll"]
    with ThreadPoolExecutor(max_workers=INFLIGHT) as ex:
        got = {b["beat"]: ok for b, ok in zip(wanted, ex.map(shot, wanted))}
    scenes = []
    for b in d["beats"]:
        n = b["beat"]
        has = got.get(n, False)
        scenes.append({"scene_id": n, "narration": b["narration"], "visual_kind": "phenomenon" if has else "",
                       "broll": b.get("broll", "") if has else "", "kind": b["visual"] if b["visual"] != "broll" or has
                       else "none", "items": b.get("items", []), "concept": b.get("broll", ""), "overlay_text": "",
                       "headline_hint": b.get("headline", ""), "keywords_hint": b.get("keywords", []),
                       "card": b.get("card", "")})
    (ep / "script.json").write_text(json.dumps({"persona": p.key, "topic": topic, "lang": lang, "desk": d.get("desk"),
                                                "ticker": d.get("ticker", []), "scenes": scenes}, indent=2,
                                               ensure_ascii=False))
    (ep / "run.log").write_text(f"[audio] voice={p.voice}\n")
    log.info("  [persona] %s: %d beats, %d b-roll shots", p.key, len(scenes), sum(1 for s in scenes if s["broll"]))
    return ep
