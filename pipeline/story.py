"""
Story mode — narrative formats the education pipeline was never shaped for:

  drama   Indian (Hinglish) micro-drama in the ReelShort / Chinese short-drama mould: 9:16, a cast
          of named characters with their OWN voices, one line-driven beat per shot, hook in the
          first seconds, cliffhanger at the end. Faces lip-sync to our dialogue (MiniMax H3 anchors
          each shot's dialogue audio as a guide).
  sleep   Calm bedtime story: 16:9, one soft narrator, slow drifting camera, long pauses, soft BGM.

Pipeline (Veo is not used at all — motion comes from the self-hosted open model, motion_service/):
  1. script      Gemini (GEMINI_REASONING_MODEL) → cast + shots + per-line dialogue, JSON-schema'd
  2. cast        one reference portrait per character (Gemini image model)
  3. keyframes   one frame per shot, generated WITH the portraits of whoever is in it → same faces
  4. voices      every line is its own TTS call in that character's voice + emotion; lines are
                 stitched with the format's pauses, and each line's start/end is kept for captions
  5. motion      keyframe + timeline prompt (+ the shot's dialogue for lip-sync) → clip on the GPU box;
                 any failure falls back to a slow Ken-Burns move so the episode always completes
  6. assemble    clips trimmed to their shot's audio → concat → mastered voice + BGM → captions + mark

    python main.py --story drama --prompt "..." --lang hinglish --minutes 2.5 --output-dir output/drama1
"""
from __future__ import annotations

import io
import json
import logging
import re
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import types
from tenacity import retry, stop_after_attempt, wait_random_exponential

from config import settings
from utils.ffmpeg_helpers import master_narration, mix_bgm, probe_duration, run_ffmpeg
from utils.image_gen import _as_png

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
RATE = 24000  # Gemini TTS: 24 kHz mono 16-bit PCM

# Gemini TTS voices, grouped so the writer can cast by role (hero / heroine / elder / villain …).
VOICES = {
    "male": {"Charon": "deep, grounded", "Fenrir": "intense, heated", "Orus": "firm, decisive",
             "Puck": "upbeat, young", "Iapetus": "clear, sincere", "Algenib": "gravelly, menacing / elder",
             "Alnilam": "authoritative", "Achird": "friendly, warm", "Enceladus": "breathy, soft"},
    "female": {"Kore": "firm, confident", "Aoede": "breezy, warm", "Leda": "youthful, sweet",
               "Zephyr": "bright, lively", "Despina": "smooth, elegant", "Gacrux": "mature, mother / elder",
               "Pulcherrima": "forward, sharp", "Sulafat": "warm, tender", "Vindemiatrix": "gentle, soothing",
               "Achernar": "soft, calm"},
}
ALL_VOICES = {v for g in VOICES.values() for v in g}


@dataclass(frozen=True)
class Format:
    aspect: str
    W: int
    H: int
    motion_w: int          # H3 native canvas: 768 px short edge
    motion_h: int
    words_per_min: int
    shot_sec: tuple[int, int]
    line_gap: float        # silence between lines inside a shot
    shot_tail: float       # silence after a shot's last line
    bgm_db: float
    caption: str
    lipsync: bool = False          # anchor a shot's dialogue to the on-screen speaker's face (H3 audio guide)
    narrated: bool = False         # a NARRATOR voice carries the story (always cast one)
    delivery: str = "like a gripping drama actor, fully in character"   # TTS performance direction
    narrator_voice: str = "Charon"
    lufs: float = -16.0            # final loudness; -16 is the social-media norm


# 9:16 formats are Instagram-reel shaped (60-90 s); sleep stays 16:9 for YouTube / TV.
_V = ("9:16", 1080, 1920, 768, 1344)
FORMATS = {
    "drama": Format(*_V, 150, (4, 9), 0.18, 0.30, -27.0, "punchy", lipsync=True),
    "sleep": Format("16:9", 1920, 1080, 1344, 768, 100, (9, 14), 0.9, 1.6, -21.0, "soft", narrated=True,
                    delivery="very slowly and softly, a soothing bedtime-story voice with long gentle pauses",
                    narrator_voice="Vindemiatrix", lufs=-21.0),
    "horror": Format(*_V, 140, (5, 9), 0.35, 0.5, -20.0, "punchy", lipsync=True, narrated=True,
                     delivery="like a chilling horror storyteller, hushed and suspenseful, with tense pauses",
                     narrator_voice="Algenib"),
    "mythology": Format(*_V, 135, (5, 9), 0.3, 0.45, -18.0, "punchy", lipsync=True, narrated=True,
                        delivery="like an epic mythological narrator, deep, powerful and reverent",
                        narrator_voice="Charon"),
    "whatif": Format(*_V, 155, (4, 7), 0.15, 0.3, -18.0, "punchy", narrated=True,
                     delivery="like a curious, awe-struck documentary narrator, energetic and vivid",
                     narrator_voice="Puck"),
    "romance": Format(*_V, 140, (4, 9), 0.25, 0.35, -22.0, "punchy", lipsync=True,
                      delivery="like a heartfelt romantic-drama actor, tender and emotional, fully in character"),
}

NO_TEXT = (" Absolutely no on-screen text, captions, subtitles, signage, logos, letters or numbers "
           "anywhere in the frame.")
# the image model sometimes bakes cinematic letterbox bars into a "film still" — the motion model then animates them
FULL_BLEED = " Full-bleed image edge to edge: no black bars, no letterbox, no borders or frames."
_QA_FIX = {
    "rotated": "The whole scene must be UPRIGHT in the frame — people standing vertically, horizon horizontal. "
               "Do NOT rotate the composition 90 degrees to fill the canvas; compose natively for this shape.",
    "text": "There must be NO readable text, letters, numbers or logos anywhere.",
    "bars": "Fill the entire canvas — no black bars or borders.",
    "studio": "The background must be the real scripted location — NOT a plain studio wall like the reference portraits.",
    "place": "The setting must be the scripted LOCATION — do not move the scene to a different place.",
    # the motion model animates exactly what it is given: both hand artifacts in the first sleep story were in the keyframe
    "hands": "Hands must be anatomically perfect with five distinct fingers — or kept out of frame / tucked into fabric.",
}

# ── 1. script ────────────────────────────────────────────────────────────────

_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "logline": {"type": "string"},
        "visual_style": {"type": "string"},
        "music": {"type": "string"},
        "characters": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "gender": {"type": "string", "enum": ["male", "female"]},
            "age": {"type": "integer"}, "role": {"type": "string"},
            "look": {"type": "string"}, "voice": {"type": "string"}},
            "required": ["name", "gender", "age", "role", "look", "voice"]}},
        "shots": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "integer"}, "location": {"type": "string"},
            "on_screen": {"type": "array", "items": {"type": "string"}},
            "speaker_on_screen": {"type": "string"},
            "keyframe": {"type": "string"}, "motion": {"type": "string"},
            "lines": {"type": "array", "items": {"type": "object", "properties": {
                "speaker": {"type": "string"}, "text": {"type": "string"}, "emotion": {"type": "string"}},
                "required": ["speaker", "text", "emotion"]}}},
            "required": ["id", "location", "on_screen", "speaker_on_screen", "keyframe", "motion", "lines"]}},
    },
    "required": ["title", "logline", "visual_style", "music", "characters", "shots"],
}


# Instagram-India reel formats (60-90 s, 9:16). Each is a writers'-room brief; `common` adds the shared rules.
_REEL_BRIEFS = {
    "horror": """You write viral Hinglish HORROR STORYTIME reels for Instagram India ("Yeh sach ghatna hai…").
A NARRATOR tells a first-person, true-feeling haunting; one or two short on-screen character lines cut in (a ghost's
whisper, a terrified friend) — those shots put that character's face on screen and the line is theirs alone.
RULES OF THE FORMAT:
- The first line is a HOOK inside 3 seconds ("Mere saath jo hua, woh aaj tak koi explain nahi kar paaya").
- Slow-building dread, specific sensory details, ONE big scare beat near the end, then an unresolved chilling last line.
- 10-14 shots. Old haveli, hostel corridor, empty highway, village well, hospital night shift — real Indian places.
- visual_style: dark, desaturated, cinematic horror; practical light only (torch beam, diya, flickering tubelight),
  deep shadows, fog, 35mm grain. Scary through atmosphere and implication — never gore.
- characters: NARRATOR plus 1-3 on-screen people with precise looks (a ghost may be a pale woman in a white saree).
""",
    "mythology": """You retell Indian mythology (Mahabharata, Ramayana, the Puranas) as epic 9:16 cinematic reels.
A NARRATOR tells the story with reverence; key figures get one or two powerful on-screen lines (those shots show that
figure's face, and the line is theirs alone).
RULES OF THE FORMAT:
- Faithful to the traditional telling — no invented events, respectful to every tradition.
- HOOK inside 3 seconds with a question or a striking truth ("Karna ko sab jaante hain… par yeh sach bahut kam log jaante hain").
- 10-14 shots. Battlefields at golden hour, divine light, palaces, forests, ashrams, celestial skies.
- visual_style: epic, painterly-photoreal, like a big-budget Indian mythological film — golden and saffron light,
  volumetric rays, ornate armour and jewellery, sweeping scale.
- The last line gives goosebumps and makes people want to share.
""",
    "whatif": """You make viral "WHAT IF…" AI-visual reels (future cities, alternate history) for Instagram India.
A NARRATOR only — speaker_on_screen is ALWAYS "". Fast, awe-struck, vivid.
RULES OF THE FORMAT:
- HOOK inside 3 seconds: "Socho agar…".
- 12-16 quick shots. Every shot is a jaw-dropping, SPECIFIC visual of the premise grounded in real Indian places,
  landmarks and culture (reimagined), never generic sci-fi.
- MOTION uses bold camera moves: FPV drone dives, orbits, crane reveals, hyperlapse.
- visual_style: hyper-detailed cinematic concept art made photoreal, volumetric light, epic scale.
- End on a thought-provoking question that drives comments.
- characters: exactly one entry, NARRATOR. Crowds and passers-by are unnamed and never listed.
""",
    "romance": """You write Hinglish mini ROMANCE drama reels for Instagram India — two leads, one emotional beat
(meet-cute, misunderstanding, confession or reunion).
RULES OF THE FORMAT:
- Real dialogue between 2 (at most 3) characters, lip-synced: short, natural lines, never speeches.
- HOOK inside 3 seconds, an emotional peak, and an ending that makes viewers tag their partner.
- 10-14 shots, mostly close-ups on eyes, hands and reactions. Mumbai local train, rain-soaked café, rooftop at dusk,
  college corridor.
- visual_style: warm cinematic romance — soft golden or rain-blue light, shallow depth of field, gentle film grain.
- 2-3 characters with precise, recognisable looks (face, hair, one signature outfit, one accessory).
""",
}


def _brief(kind: str, minutes: float, lang: dict) -> str:
    f = FORMATS[kind]
    words = int(minutes * f.words_per_min)
    voices = "\n".join(f"  {g}: " + ", ".join(f"{v} ({d})" for v, d in vs.items()) for g, vs in VOICES.items())
    common = f"""
LANGUAGE: every spoken line is in {lang['script_lang']}.
LENGTH: about {words} spoken words in total (~{minutes:g} minutes). Each shot carries {f.shot_sec[0]}-{f.shot_sec[1]} seconds of speech.
KEYFRAME (per shot): one self-contained image prompt for the FIRST frame of the shot, {f.aspect} framing. Name every
  on-screen character by their exact cast name (the image model is given their reference portraits), state framing
  (extreme close-up / close-up / medium / wide), lens, lighting, set dressing, wardrobe. Never describe text or signs.
MOTION (per shot): a timeline prompt for the image-to-video model describing what MOVES, in this exact form:
  "<one-line look and mood>. Timeline: [0s-2s] ... [2s-5s] ... [5s-8s] ..." covering the shot's length — camera move,
  body language, facial expression, environment motion. If a character speaks in the shot, say they speak the line
  with natural lip movement.
SPEAKER_ON_SCREEN: the one character whose face is visible while they speak (enables lip-sync), or "" if the voice
  is off-screen / narrator.
VOICES: pick each character's voice from this list, matching gender and role (NARRATOR too, if used):
{voices}
MUSIC: one prompt (in English) for an instrumental background score matching the mood and arc of the whole piece —
  genre, instruments (Indian instruments where they fit), tempo, and how it builds. Instrumental only, no vocals.
All characters are adults. No real public figures. No brand names.
"""
    if kind in _REEL_BRIEFS:
        return _REEL_BRIEFS[kind] + common
    if kind == "drama":
        return f"""You are the head writer of a hit Indian micro-drama app (ReelShort / Kuku TV style — the Indian take
on Chinese short dramas). Write EPISODE 1 of a vertical 9:16 drama from the user's premise.
RULES OF THE FORMAT:
- The first line must be a HOOK that lands inside 3 seconds (a slap, a betrayal, a shocking reveal, a vow).
- Big emotions, sharp reversals, a hidden identity or power imbalance, dramatic irony. Punchy lines, never speeches.
- 10-16 shots. Mostly close-ups and medium close-ups; faces and reactions carry the story.
- One line per shot is ideal; two at most, and then from the SAME on-screen speaker.
- End on a CLIFFHANGER that makes the viewer need episode 2.
- Dialogue is how young urban Indians really talk; English words mid-sentence are natural.
- 3-5 characters with distinct looks. `look` must be precise enough to redraw the same face every time: face shape,
  skin tone, hair, eyes, build, one signature outfit, one signature accessory.
- visual_style: premium Indian OTT web-series look — photoreal, cinematic lighting, shallow depth of field, rich
  colour grade, 35mm film texture.
{common}"""
    return f"""You write soothing SLEEP STORIES for adults who want to drift off (Calm / Headspace style).
Write one continuous, gentle story from the user's premise, told by a single NARRATOR.
RULES OF THE FORMAT:
- Second person or softly observed third person, present tense. Nothing sudden, no conflict, no cliffhanger.
- Slow sensory detail: warm light, soft sounds, textures, breathing. Sentences get slower and softer towards the end.
- 8-12 shots, each a calm, beautiful place in the journey. Wide and medium shots, lingering.
- Every line's speaker is "NARRATOR"; emotion is always calm and soft (vary only its colour: warm, hushed, dreamy).
- characters: include exactly one entry named NARRATOR (role narrator, a gentle voice). If a person appears on screen,
  add them as a character too, seen from behind or at a distance, never speaking. speaker_on_screen is always "".
- visual_style: dreamy, painterly-cinematic, soft golden/blue hour light, gentle haze, slow and serene.
- MOTION prompts are very slow: drifting clouds, swaying grass, flickering lantern light, slow push-in or pan.
{common}"""


class StoryMaker:
    def __init__(self, kind: str, minutes: float) -> None:
        if kind not in FORMATS:
            raise ValueError(f"story format must be one of {sorted(FORMATS)}")
        self.kind, self.f, self.minutes = kind, FORMATS[kind], minutes
        self.lang = settings.narration_profile()
        self.out = settings.OUTPUT_DIR
        for d in ("cast", "keyframes", "audio", "clips", "work"):
            (self.out / d).mkdir(parents=True, exist_ok=True)
        keys = settings.GEMINI_API_KEYS or [settings.GEMINI_API_KEY]
        self._clients = [genai.Client(api_key=k) for k in keys if k]
        self._ci, self._lock = 0, threading.Lock()

    def _client(self):
        with self._lock:
            c = self._clients[self._ci % len(self._clients)]
            self._ci += 1
            return c

    # ── 1. script ───────────────────────────────────────────────────────────
    @retry(stop=stop_after_attempt(4), wait=wait_random_exponential(multiplier=2, min=4, max=40))
    def write(self, premise: str) -> dict:
        path = self.out / "story.json"
        if path.exists():
            log.info("  [story] script cached")
            return json.loads(path.read_text(encoding="utf-8"))
        log.info("  [story] writing %s script (%s, %s, ~%.1f min)…", self.kind, settings.GEMINI_REASONING_MODEL,
                 self.lang.get("label"), self.minutes)
        resp = self._client().models.generate_content(
            model=settings.GEMINI_REASONING_MODEL,
            contents=f"PREMISE: {premise}",
            config=types.GenerateContentConfig(
                system_instruction=_brief(self.kind, self.minutes, self.lang),
                response_mime_type="application/json", response_schema=_SCHEMA, temperature=0.9),
        )
        story = json.loads(resp.text)
        cast = {c["name"] for c in story["characters"]}
        for c in story["characters"]:          # a voice outside the catalogue would fail at TTS time
            if c["voice"] not in ALL_VOICES:
                c["voice"] = next(iter(VOICES[c.get("gender", "male")]))
        if self.f.narrated and "NARRATOR" not in cast:
            story["characters"].append({"name": "NARRATOR", "gender": "female", "age": 35, "role": "narrator",
                                        "look": "", "voice": self.f.narrator_voice})
        for c in story["characters"]:         # the narrator is a voice, never a face to draw
            if c["name"] == "NARRATOR":
                c["look"] = ""
        path.write_text(json.dumps(story, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("  [story] '%s' — %d characters, %d shots", story["title"], len(story["characters"]), len(story["shots"]))
        return story

    # ── 2-3. images ─────────────────────────────────────────────────────────
    @retry(stop=stop_after_attempt(4), wait=wait_random_exponential(multiplier=2, min=4, max=60))
    def _image(self, prompt: str, aspect: str, refs: list[Path], dest: Path) -> Path:
        contents: list = [types.Part.from_bytes(data=r.read_bytes(), mime_type="image/png") for r in refs]
        contents.append(prompt)
        resp = self._client().models.generate_content(
            model=settings.GEMINI_IMAGE_MODEL, contents=contents,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"],
                                               image_config=types.ImageConfig(aspect_ratio=aspect)))
        for cand in resp.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    dest.write_bytes(_as_png(part.inline_data.data))
                    return dest
        raise RuntimeError(f"image model returned no image for {dest.name}")

    def cast(self, story: dict) -> dict[str, Path]:
        style = story["visual_style"]
        todo = [c for c in story["characters"] if c["name"] != "NARRATOR" and c.get("look")]

        def one(c: dict) -> tuple[str, Path]:
            dest = self.out / "cast" / f"{_slug(c['name'])}.png"
            if not dest.exists():
                self._image(f"Character reference portrait for a {style} production. {c['name']}, "
                            f"{c['age']}-year-old {c['gender']}, {c['role']}. {c['look']}. Waist-up, facing camera, "
                            f"neutral soft-grey studio backdrop, even soft light, sharp focus on the face, photoreal."
                            + NO_TEXT, "3:4", [], dest)
                log.info("  [cast] %s", c["name"])
            return c["name"], dest

        with ThreadPoolExecutor(4) as ex:
            return dict(ex.map(one, todo))

    def keyframes(self, story: dict, portraits: dict[str, Path]) -> dict[int, Path]:
        style = story["visual_style"]
        looks = {c["name"]: c["look"] for c in story["characters"]}

        def one(shot: dict) -> tuple[int, Path]:
            dest = self.out / "keyframes" / f"shot_{shot['id']:02d}.png"
            if dest.exists():
                return shot["id"], dest
            names = [n for n in shot.get("on_screen", []) if n in portraits]
            ref_note = " ".join(f"Reference image {i + 1} is {n}: keep exactly this face, hair and outfit "
                                f"({looks.get(n, '')})." for i, n in enumerate(names))
            if names:   # shot 14 of the first drama copied the portrait's grey studio wall along with the face
                ref_note += (" Use the reference images ONLY for identity (face, hair, outfit). Never copy their "
                             "plain studio backdrop, framing or pose — place the people inside this shot's location.")
            frame = "Vertical 9:16" if self.f.aspect == "9:16" else "Widescreen 16:9"
            # LOCATION FIRST: with only the shot text, portraits' studio walls and "delivery girl" cues pulled
            # 7 of 16 shots of the first drama out of the mansion (grey walls, street alleys)
            loc = shot.get("location", "")
            prompt = (f"{style}. {frame} cinematic film still. LOCATION: {loc} — the background must show this "
                      f"place (its architecture, décor and lighting), even when shallow depth of field blurs it. "
                      f"{shot['keyframe']} {ref_note}" + NO_TEXT + FULL_BLEED)
            for attempt in range(3):
                self._image(prompt, self.f.aspect, [portraits[n] for n in names], dest)
                problems = self._qa(dest, loc)
                if not problems:
                    break
                log.warning("  [keyframe] shot %d rejected (%s) — regenerating", shot["id"], ", ".join(problems))
                # say exactly what went wrong: drama shot 3 came back as a landscape scene turned 90° in the canvas
                prompt += " IMPORTANT: " + " ".join(_QA_FIX[p] for p in problems)
            log.info("  [keyframe] shot %d", shot["id"])
            return shot["id"], dest

        with ThreadPoolExecutor(4) as ex:
            return dict(ex.map(one, story["shots"]))

    def _qa(self, img: Path, location: str = "") -> list[str]:
        """Vision check on a keyframe before the GPU spends minutes animating it. Returns the failed
        checks (keys of _QA_FIX); an unavailable checker passes the frame rather than blocking."""
        try:
            resp = self._client().models.generate_content(
                model=settings.GEMINI_SCRIPT_MODEL,
                contents=[types.Part.from_bytes(data=img.read_bytes(), mime_type="image/png"),
                          "Inspect this film frame. Answer strictly: is the scene upright (people and horizon the "
                          "right way up, not rotated 90 degrees or sideways)? Is any readable text, lettering, "
                          "logo or number visible? Are there black letterbox bars or borders? Is the background a "
                          "plain seamless studio backdrop (a flat grey/green/beige wall with nothing on it)? "
                          f"The scripted location is '{location or 'unspecified'}': is the background CLEARLY a "
                          "different kind of place (e.g. an outdoor street when it should be an indoor hall)? A "
                          "dark or blurred background that could plausibly be the location is NOT different. Is any "
                          "visible hand malformed (fused or missing fingers, melted into an object)?"],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", temperature=0,
                    thinking_config=types.ThinkingConfig(thinking_budget=0),
                    response_schema={"type": "object", "properties": {
                        "upright": {"type": "boolean"}, "text_visible": {"type": "boolean"},
                        "black_bars": {"type": "boolean"}, "studio_backdrop": {"type": "boolean"},
                        "wrong_place": {"type": "boolean"}, "bad_hands": {"type": "boolean"}},
                        "required": ["upright", "text_visible", "black_bars", "studio_backdrop", "wrong_place",
                                     "bad_hands"]}))
            r = json.loads(resp.text)
        except Exception as exc:
            log.debug("keyframe QA unavailable (%s) — passing %s", exc, img.name)
            return []
        return [k for k, bad in (("rotated", not r["upright"]), ("text", r["text_visible"]),
                                 ("bars", r["black_bars"]), ("studio", r["studio_backdrop"]),
                                 ("place", bool(location) and r["wrong_place"]), ("hands", r["bad_hands"])) if bad]

    # ── 4. voices ───────────────────────────────────────────────────────────
    def _tts(self, text: str, voice: str, emotion: str) -> bytes:
        """Primary TTS model, then the fallback. The 2.5 TTS models silently return nothing (finish OTHER) for
        some lines — "Towers covered in lush greenery." (no verb) failed 5/5 on both 2.5 models while the 3.x
        TTS models read it fine. Same prebuilt voice name on both, so the narrator stays recognisable."""
        last: Exception | None = None
        for model in dict.fromkeys((settings.GEMINI_TTS_MODEL, settings.TTS_FALLBACK_MODEL)):
            try:
                pcm = self._tts_once(model, text, voice, emotion)
                # a model that reads the direction aloud ("Say this like a …") comes back 2-3x too long
                secs, words = len(pcm) / 2 / RATE, len(text.split())
                if secs > 2.0 + words / 1.1:
                    raise RuntimeError(f"{secs:.1f}s of audio for {words} words — direction was probably spoken")
                return pcm
            except Exception as exc:
                last = exc
                log.warning("  [voice] %s gave no audio for %r — %s", model, text[:50],
                            "trying fallback" if model != settings.TTS_FALLBACK_MODEL else "giving up")
        raise last

    @retry(stop=stop_after_attempt(3), wait=wait_random_exponential(multiplier=2, min=4, max=30))
    def _tts_once(self, model: str, text: str, voice: str, emotion: str) -> bytes:
        style = f"{self.f.delivery}, feeling {emotion}, {self.lang.get('tts_directive', '')}".rstrip(", ")
        # 2.5 TTS models treat a leading "Say this …:" as direction; the 3.x ones SPEAK it — they take a [tag]
        contents = f"Say this {style}:\n\n{text}" if "2.5" in model else f"[{style}] {text}"
        resp = self._client().models.generate_content(
            model=model, contents=contents,
            config=types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))))
        for cand in resp.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    return part.inline_data.data
        raise RuntimeError(f"TTS returned no audio for: {text[:60]}")

    def voices(self, story: dict) -> dict[int, dict]:
        """→ {shot_id: {"wav": Path, "dur": sec, "cues": [(start, end, text)]}}"""
        voice_of = {c["name"]: c["voice"] for c in story["characters"]}
        narrator = voice_of.get("NARRATOR", self.f.narrator_voice)
        jobs = [(s["id"], i, ln) for s in story["shots"] for i, ln in enumerate(s["lines"])]

        def one(job):
            sid, i, ln = job
            p = self.out / "audio" / f"shot_{sid:02d}_line{i}.pcm"
            if not p.exists():
                p.write_bytes(self._tts(ln["text"], voice_of.get(ln["speaker"], narrator), ln.get("emotion", "")))
            return job, p

        with ThreadPoolExecutor(3) as ex:          # TTS quota is per-minute; stay gentle
            pcm = {(sid, i): p for (sid, i, _), p in ex.map(one, jobs)}
        lo, hi = self.f.shot_sec
        out = {}
        for s in story["shots"]:
            buf, cues, t = bytearray(), [], 0.0
            for i, ln in enumerate(s["lines"]):
                data = pcm[(s["id"], i)].read_bytes()
                dur = len(data) / 2 / RATE
                cues.append((t, t + dur, ln["text"]))
                buf += data
                t += dur
                gap = self.f.line_gap if i < len(s["lines"]) - 1 else self.f.shot_tail
                buf += b"\x00\x00" * int(gap * RATE)
                t += gap
            if t < 5.0:            # H3's shortest trained clip is ~5 s; pad quiet air, never stretch speech
                buf += b"\x00\x00" * int((5.0 - t) * RATE)
                t = 5.0
            wav = self.out / "audio" / f"shot_{s['id']:02d}.wav"
            with wave.open(str(wav), "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(RATE); wf.writeframes(bytes(buf))
            if t > hi + 4:
                log.warning("  [voice] shot %d runs %.1fs (target ≤%ds) — clip will hold its last frame", s["id"], t, hi)
            out[s["id"]] = {"wav": wav, "dur": t, "cues": cues}
        log.info("  [voice] %d lines → %.0fs of dialogue", len(jobs), sum(v["dur"] for v in out.values()))
        return out

    # ── 5. motion ───────────────────────────────────────────────────────────
    def motion(self, story: dict, frames: dict[int, Path], audio: dict[int, dict]) -> dict[int, Path]:
        from utils.motion_client import MotionServiceError, render_clip
        clips, stats = {}, []
        for s in story["shots"]:                           # one GPU → one clip at a time
            sid, dur = s["id"], audio[s["id"]]["dur"]
            dest = self.out / "clips" / f"shot_{sid:02d}.mp4"
            if dest.exists():
                clips[sid] = dest
                continue
            # lip-sync only when EVERY line in the shot is the on-screen speaker's: anchoring a narrator's voice to
            # a character's face would make them mouth someone else's words
            who = s.get("speaker_on_screen") or ""
            lip = (self.f.lipsync and who not in ("", "NARRATOR")
                   and all(ln["speaker"] == who for ln in s["lines"]))
            prompt = f"{story['visual_style']}. {s['motion']}" + NO_TEXT
            try:
                meta = render_clip(settings.MOTION_SERVICE_URL, prompt=prompt, image=frames[sid], dest=dest,
                                   seconds=min(dur, 15.0), mode=settings.MOTION_MODE,
                                   width=self.f.motion_w, height=self.f.motion_h, seed=1000 + sid,
                                   audio=audio[sid]["wav"] if lip else None, timeout=settings.MOTION_TIMEOUT_SEC)
                stats.append(meta["render_sec"])
                log.info("  [motion] shot %d/%d: %.1fs clip in %.0fs GPU%s", sid, len(story["shots"]), dur,
                         meta["render_sec"], " (lip-sync)" if lip else "")
            except MotionServiceError as exc:
                log.warning("  [motion] shot %d failed (%s) — slow Ken-Burns instead", sid, exc)
                self._ken_burns(frames[sid], dur, dest)
            clips[sid] = dest
        if stats:
            log.info("  [motion] %d clips, median %.0fs GPU each", len(stats), sorted(stats)[len(stats) // 2])
        return clips

    def _ken_burns(self, img: Path, secs: float, dest: Path) -> None:
        W, H, n = self.f.W, self.f.H, int(secs * 25) + 1
        run_ffmpeg(["-loop", "1", "-i", str(img), "-vf",
                    f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
                    f"zoompan=z='1+0.0008*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=25",
                    "-t", f"{secs:.3f}", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-an", str(dest)],
                   desc=f"ken-burns {dest.name}")

    # ── 6. assemble ─────────────────────────────────────────────────────────
    def assemble(self, story: dict, clips: dict[int, Path], audio: dict[int, dict]) -> Path:
        W, H, work = self.f.W, self.f.H, self.out / "work"
        parts = []
        for s in story["shots"]:
            sid, dur = s["id"], audio[s["id"]]["dur"]
            p = work / f"n_{sid:02d}.mp4"
            # fit to the frame, hold the last frame if the clip is shorter than its audio, cut to exactly dur
            run_ffmpeg(["-i", str(clips[sid]), "-vf",
                        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=25,"
                        f"tpad=stop_mode=clone:stop_duration=20", "-t", f"{dur:.3f}", "-an",
                        "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(p)],
                       desc=f"fit shot {sid}")
            parts.append(p)
        lst = work / "concat.txt"
        lst.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in parts), encoding="utf-8")
        video = work / "video.mp4"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)], desc="concat shots")

        # voice track: shot wavs back to back (their durations ARE the cut points), then mastered
        raw = work / "voice_raw.wav"
        with wave.open(str(raw), "wb") as out:
            out.setnchannels(1); out.setsampwidth(2); out.setframerate(RATE)
            for s in story["shots"]:
                with wave.open(str(audio[s["id"]]["wav"]), "rb") as w:
                    out.writeframes(w.readframes(w.getnframes()))
        voice = work / "voice.wav"
        master_narration(raw, voice)
        muxed = work / "muxed.mp4"
        run_ffmpeg(["-i", str(video), "-i", str(voice), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(muxed)], desc="mux voice")
        bgm = self._score(story, sum(a["dur"] for a in audio.values())) or next(settings.BGM_DIR.glob("*.mp3"), None)
        scored = work / "scored.mp4"
        if bgm:
            mix_bgm(muxed, bgm, scored, bgm_db=self.f.bgm_db)
        else:
            scored = muxed

        ass = work / "captions.ass"
        ass.write_text(self._captions(story, audio), encoding="utf-8")
        final = self.out / f"{self.kind}_final.mp4"
        fonts = ROOT / "assets" / "fonts"
        vf = f"ass={ass.name}:fontsdir={fonts}"
        if settings.WATERMARK_TEXT:
            vf += (f",drawtext=fontfile={fonts / 'Montserrat-SemiBold.ttf'}:text='{settings.WATERMARK_TEXT}':"
                   f"fontsize={int(H * 0.022)}:fontcolor=white@0.5:x=w-tw-{int(W * 0.05)}:y={int(H * 0.035)}")
        # sleep content sits far below social loudness: -16 LUFS (master_narration's target) is jarring at bedtime
        audio_args = ([ "-af", f"loudnorm=I={self.f.lufs:g}:TP=-3:LRA=7", "-c:a", "aac", "-b:a", "192k"]
                      if self.f.lufs != -16.0 else ["-c:a", "copy"])
        run_ffmpeg(["-i", str(scored.resolve()), "-vf", vf, "-c:v", "libx264", "-crf", "17", "-preset", "medium",
                    *audio_args, "-movflags", "+faststart", str(final.resolve())], desc="captions", cwd=str(work))
        log.info("  [story] final → %s (%.1fs)", final, probe_duration(final))
        return final

    @retry(stop=stop_after_attempt(3), wait=wait_random_exponential(multiplier=2, min=4, max=30))
    def _lyria(self, prompt: str) -> bytes:
        resp = self._client().models.generate_content(
            model=settings.MUSIC_MODEL, contents=prompt,
            config=types.GenerateContentConfig(response_modalities=["AUDIO"]))
        for cand in resp.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    return part.inline_data.data
        raise RuntimeError("music model returned no audio")

    def _score(self, story: dict, seconds: float) -> Path | None:
        """A custom instrumental score for this piece (Lyria), written to the script's `music` brief. The stock
        BGM is one soft track — wrong under horror or an epic. Any failure falls back to that stock track."""
        dest = self.out / "work" / "score.mp3"
        if dest.exists():
            return dest
        brief = story.get("music")
        if not brief:
            return None
        try:
            dest.write_bytes(self._lyria(f"{brief}. Instrumental only, no vocals, no singing. "
                                         f"About {int(seconds) + 5} seconds long, with a clear ending."))
            log.info("  [music] custom score → %s (%.0fs)", dest.name, probe_duration(dest))
            return dest
        except Exception as exc:
            log.warning("  [music] score failed (%s) — using the stock BGM", exc)
            return None

    def _captions(self, story: dict, audio: dict[int, dict]) -> str:
        W, H = self.f.W, self.f.H
        if self.f.caption == "punchy":   # big, bold, 3-5 words at a time, lower third (drama apps)
            style = (f"Style: D,Montserrat ExtraBold,{int(H * 0.036)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,"
                     f"-1,0,0,0,100,100,0,0,1,{max(3, H // 380)},1,2,60,60,{int(H * 0.21)},1")
            chunk = 4
        else:                            # small, soft, whole sentence, fades
            # the first sleep story used 20%-transparent text with a thin outline: lost on water and white sheets
            style = (f"Style: D,Montserrat Medium,{int(H * 0.036)},&H00F2F5F8,&H00F2F5F8,&H50000000,&H78000000,"
                     f"0,0,0,0,100,100,0,0,1,2.4,1.6,2,120,120,{int(H * 0.07)},1")
            chunk = 99
        ev, t0 = [], 0.0
        for s in story["shots"]:
            a = audio[s["id"]]
            for start, end, text in a["cues"]:
                words = text.split()
                groups = [words[i:i + chunk] for i in range(0, len(words), chunk)] or [[]]
                span = (end - start) / len(groups)
                for gi, g in enumerate(groups):
                    b, e = t0 + start + gi * span, t0 + start + (gi + 1) * span
                    fade = r"{\fad(120,120)}" if self.f.caption == "punchy" else r"{\fad(500,500)}"
                    ev.append(f"Dialogue: 0,{_ts(b)},{_ts(e)},D,,0,0,0,,{fade}{_ass_escape(' '.join(g))}")
            t0 += a["dur"]
        return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
                "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                f"{style}\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                + "\n".join(ev) + "\n")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "x"


def _ts(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass_escape(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def run_story(premise: str, kind: str, minutes: float) -> Path:
    t = time.time()
    m = StoryMaker(kind, minutes)
    story = m.write(premise)
    portraits = m.cast(story)
    frames = m.keyframes(story, portraits)
    audio = m.voices(story)
    clips = m.motion(story, frames, audio)
    final = m.assemble(story, clips, audio)
    log.info("  [story] done in %.1f min", (time.time() - t) / 60)
    print(f"VIDEO_READY={final}")
    return final
