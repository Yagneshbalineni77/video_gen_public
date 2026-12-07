# Dextora Creator — Project Guide (read me first)

This is the AI video-generation product for **Dextora** (CEO: dextoraedu@gmail.com). This file is
the A-to-Z handoff: what the product is, how it runs, what's done, what's next, and the gotchas.
When in doubt, prefer this + the `docs/` folder over guessing.

> **Source of truth = branch `video_gen_V2` on the `company` remote**
> (`github.com/dextoraai-dev/dextora_micro_services`). Always push there:
> `git push company HEAD:video_gen_V2`. (`origin` = an older personal fork; don't rely on it.)

---

## What it does
Turns a prompt (or a portal script, or property photos, or a face) into a finished vertical/wide
video: script → narration (TTS) → visuals (Imagen keyframes + Veo motion) → assembled, subtitled,
watermarked MP4. There's a FastAPI web app (`server.py` + `frontend/index.html`, no build step) and
a CLI (`main.py`). Multi-user with auth; jobs run in a worker queue.

## Modes (all via `main.py` / `/api/generate`)
- **Styled reel** — `--prompt "..." --style <educational|ghibli|realistic|documentary|dark_cinematic|thriller|motion_graphics|neon_cyber|vintage_print|bold_minimal>`. Style changes the *prompt*, not the cost.
- **Fast mode** — `SKIP_VEO=true`: Imagen stills + Ken Burns, **no Veo** → ~20× cheaper (see costs).
- **Bilingual** — `--bilingual`: one English script → EN + Hinglish audio tracks, shared visuals.
- **Presenter collage** — `--face <img>`: Veo 3.1 keeps an uploaded person's likeness across scenes (stylized, NOT photoreal deepfake — Veo blocks photoreal real-person likeness by policy; we do NOT bypass it).
- **Property Walkthrough** — `--walkthrough <photos_dir>`: real-estate photos → cinematic room-by-room tour (`pipeline/walkthrough.py`). Classifies rooms, matched camera moves, numbered labels, hero intro/outro, looped BGM. Outputs 16:9 + 9:16.
- **Talking Avatar** (NEWEST, see below) — `--avatar <img|preset>`: lipsynced presenter bubble composited on the reel.

## How to run
```bash
# activate the project venv (create if missing: python -m venv venv && pip install -r requirements.txt)
source venv/bin/activate            # on this repo's parent on the old box it was ../venv
python main.py --prompt "How mRNA vaccines work" --style educational
python main.py --walkthrough output/photos --address "..." --price "..."
python main.py --prompt "..." --avatar output/myface.jpg     # talking avatar
uvicorn server:app --host 0.0.0.0 --port 8000                 # web app
```
**`.env` is NOT committed** (gitignored). On a fresh box: `cp .env.example .env` and fill in
`GEMINI_API_KEYS` (comma-separated pool), plus `credentials/` (Veo service account, YouTube) if used.

## Pipeline / key files
- `pipeline/phase2_writer.py` — script (Gemini 2.5 Flash)
- `pipeline/phase3_assets.py` — the big one: TTS, Imagen keyframes, Veo clips, presenter, bilingual. Has a multi-key pool with **spend-cap quarantine** + TTS rate-limiting + silent-scene self-heal.
- `pipeline/phase4_editor.py` — assemble, xfade, subtitles, watermark → `renders/final_render.mp4`
- `pipeline/walkthrough.py` — real-estate mode
- `utils/ffmpeg_helpers.py` — all ffmpeg (concat/xfade, image→video Ken Burns, overlay, bgm, subtitles)
- `utils/image_gen.py` — **image backend abstraction** (Imagen 4 *and* Gemini 2.5 Flash Image); one env var swaps them
- `config/settings.py` — all config + `VISUAL_STYLE_PRESETS`, `TTS_STYLE_PRESETS`, `NARRATION_PROFILES`, `AVATAR_*`
- `server.py` — FastAPI: auth, jobs, `/api/generate`, `/api/walkthrough`, `/api/upload-face`, `/api/upload-avatar`, `/api/avatars`

## Talking Avatar feature (flagship, in progress)
An AI presenter (user photo / preset / AI-generated) is lipsynced to the narration and composited as
a **corner bubble** on the reel. Full design in **`docs/AVATAR_ARCHITECTURE.md`**.
- **Key idea:** the avatar is animated FROM the reel's own narration audio, and that same audio is the
  final soundtrack → lipsync can never drift.
- **It's a post-process** on any finished reel — the existing pipeline is untouched.
- `avatar/` package (CPU): `engine.py` (interface + remote + placeholder), `prep.py`, `compositor.py`, `reel.py`.
- `avatar_service/` (runs on the **GPU box**): a FastAPI microservice `POST /talk` (image+audio → mp4)
  wrapping **InfiniteTalk** (Wan-based, open-source). `setup.sh` installs it + downloads weights.
- **The one GPU step is isolated behind `AvatarEngine`.** Right now it defaults to a CPU *placeholder*
  (fake head-bob) so the whole pipeline runs without a GPU. Flip to real lipsync with **two env vars**:
  `AVATAR_ENGINE=remote` and `AVATAR_SERVICE_URL=http://<gpu-box>:8600`.
- **Model weights** download from **Hugging Face** (not GitHub — too big): `Wan-AI/Wan2.1-I2V-14B-480P`,
  `TencentGameMate/chinese-wav2vec2-base`, `MeiGen-AI/InfiniteTalk`. Code from GitHub, weights from HF.

## AI Teacher — Dextora Cut (NEWEST, working end to end)
A presenter-led **vertical reel** made from any finished lesson. Our own design + code (inspired by the
"talk TO you → show the teacher; SHOW you → the visual leads" editing idea; no third-party code).
- `dextora_cut/`: `planner.py` (Gemini plans each sentence: role, presenter state full|card|circle|off, info
  layer, headline, keywords) · `avatar.py` (preset or consented photo **lip-synced by self-hosted MiniMax H3**,
  one clip per sentence from the SAME photo, + an automatic **QA gate** that rejects clips with an internal cut
  or a costume change and re-renders) · `compose.py` (1080×1920 compositor: sprung layout changes, Dextora
  tokens, captions, cards) · `sound.py` (synth whoosh/pop + Lyria bed ducked under the voice).
- CLI: `python -m dextora_cut <lesson_dir> --presenter teacher_f --out <dir>` (or `--photo me.jpg --consent`).
- Web: Single tab → **AI Presenter → 🎓 AI Teacher**. `/api/generate` with `avatar_mode="teacher"`; the job
  renders the lesson (one language), then the cut; result = 9:16 reel + 16:9 lesson as the second track.
- Presets in `assets/presenters/presets.json` (fictional AI faces) carry their voices — the API refuses a
  face/voice gender mismatch, and an uploaded photo is refused without `consent`.
- ~4.5 GPU-min per presenter sentence on the A100 (a 72 s reel ≈ 55–65 GPU-min incl. QA retakes).


- **Stills (no Veo):** ~₹55/min · **Veo 3.1 Fast motion (default):** ~₹1,075/min · **Veo Standard:** ~₹2,775/min.
- **Veo is ~95% of a motion reel's cost** ($0.15/sec). Biggest lever = Veo on/off (~20× swing).
- **Avatar per min:** self-host Wan ~₹10–17 · HeyGen Avatar III ₹85 · fal.ai ~₹1,020 (fal is *expensive*, skip).
- Open idea (not yet built): **run the reel MOTION on self-hosted Wan too** (same GPU box) → ~₹150/min at
  ~90% of Veo quality. Would make Veo the premium upsell tier. Needs a side-by-side quality test first.

## Unattended quality + resilience (persona videos: `python -m dextora_cut.show`)
Nothing needs a human watching. Every check that used to be manual is a gate that fixes or falls back by itself:
- **Script gate** (`persona.review_plan`): editor/fact-checker pass before any voice or GPU — fixes facts,
  safety, topic drift, language (Hinglish/Bhojpuri), first person, on-screen text. Audit: `episode/review.json`.
- **B-roll gate**: every keyframe checked (fits the sentence, real-looking, no text/logos/brands, screens off,
  no bad hands) before animating; every clip checked for invented text (`has_text`); 3 tries, else the beat is
  presenter-led.
- **Presenter gate** (`avatar.qa` + text check): rejects cuts, dissolves, costume changes, invented text.
- **Final gate** (`final_qa.review_frames`): per beat, 3 frames vs the presenter's reference photo — identity,
  outfit, set, invented text, relevance, overlaps. Two re-render rounds, then the failing layer is dropped
  (`fallbacks.json`); only unfixable issues produce `NEEDS_REVIEW.md` (the video is then NOT ready).
- **Spot preemption:** systemd units `dextora-comfy`, `dextora-motion` (GPU services) and `dextora-queue`
  (`tools/job_queue.py`: jobs are files in `output/queue/`; interrupted jobs resume from cache after a reboot).
  Enqueue: `python tools/job_queue.py add --name X -- venv/bin/python -m dextora_cut.show ...`.

## Dextora Studio: canvas lessons on the CPU, including UPSC (`python -m dextora_studio`)
The canvas film engine (showtime) draws a lesson from DATA. It needs no GPU, and its Gemini spend is about ₹25–50 per finished minute.
- **Lesson as data.** Gemini 3.1 Pro writes a lesson spec: one scene per narration line, each built from a
  recipe. The recipes (`dextora_studio/kit/recipes.js`, `upsc_recipes.js`) compute the layout and the facts:
  Snell angles, atom counts, years placed by value, chart scales, places from the gazetteer.
- **Checks.** Every second of every scene is reviewed and each finding is verified by Pro. A failing scene is
  repaired, then repaired with "simplify", then replaced by a clean fallback card. NEEDS_REVIEW is written only
  if even the card fails.
- **UPSC subjects.** history, polity, geography, economy, environment, science_tech, international_relations,
  art_culture, society, governance, ethics, current_affairs, security, disaster_management. The UPSC recipes
  are india_map, world_map, timeline, flow, cause_effect, cycle, hierarchy, table, chart, article_card and
  case_card.
- **Maps.** Maps are DATA, built into `kit/geo.js` by `tools/build_geo_js.py`. The India outline is Survey of
  India via DataMeet (CC BY 4.0; the credit line is drawn on every map scene). World maps are Natural Earth
  land only, with no country borders, so no disputed boundary is ever drawn. A scene names a place from the
  gazetteer; it never gives coordinates.
- **Run one lesson.** `python tools/job_queue.py add --lane cpu --name X -- venv/bin/python -m dextora_studio
  --topic "..." --subject history --out output/upsc_studio/X`
- **Gate tests.** `tests/test_gates.py` holds every defect ever caught in production. Run
  `RUN_LIVE_GATES=1 pytest tests/test_gates.py` after changing any check.

## Dextora Chronicle: researched Hindi explainer documentaries (`python -m dextora_chronicle`)
16:9 research/political explainers in the format of the reference video (India's Richest, analysed in
`docs/chronicle_reference/`). CPU only. Design and decisions: `docs/CHRONICLE_PLAN.md`.
- **Pipeline.** `preflight` (every model, tool, disk, RAM — stops before spending) → `radar` (live trends via
  Gemini + Google Search grounding; Google News RSS is blocked on our network) → `research` (12 grounded questions;
  only sentences Google backed with a URL become claims; tiers A gov/court, B press, C wiki, D blogs) → `story`
  (writer's draft + standards gate) → **`director`** (the shooting script: rewrites for engagement and directs
  every scene — picture, voice tone/pace/stress/pause, cut, sfx, music cue — then the standards gate runs again;
  `director_script.md` is the human-readable version; edit `director.json` and rerun to change the film) →
  `spec` (every card's data parsed/validated; invalid → headline card) → `media` (real photos from Wikimedia
  Commons under CC/PD/GODL-India, vision-picked; AI only for generic b-roll, labelled on screen; a person without
  a licensed photo gets an initials card, never a fake face) → `voice` + `voiceqa` (directed Gemini TTS,
  peak-safe; every line measured and LISTENED to, failures re-voiced) → `film` → `qa` (snapshots + vision review;
  a second failure becomes a safe layout, so QA converges) → render (watchdog) → mix (Director's music/sfx cues)
  → **`verify`** (the MP4 itself: streams, length, loudness/peak, black/frozen frames, silence, and one frame per
  scene matched to what QA approved) → `publish`. `report.json` records every gate; READY only if all pass.
- **Voice:** `python -m dextora_chronicle cast --episode <dir>` auditions voices × TTS models on the episode's
  script; a model listens and ranks them (samples kept in `<dir>/casting/`).
- **Tests:** `pytest tests/test_chronicle.py` (offline; every case is a failure from a real run).
- **Reuses Dextora Studio**: `dextora_studio.voice` (Gemini TTS, delivery swapped to a Hindi documentary narrator),
  `audio.pick` (licensed music catalogue), `kit/geo.js` (Survey of India map), `qa.scene_sheets`/`dom_check`, `st`.
  New: `dextora_chronicle/kit/chronicle.js`, the light editorial recipes (framed photo, person, pair, year,
  chapter, quote, number, compare, flow, chart, map, full-bleed, end card).
- **Stances** live in `config.STANCES` (editorial brief + red lines). Advocacy is by selection and emphasis of
  sourced facts; allegations are attributed; no invented quotes or numbers; no AI likeness of real people.
- **Run.** `python -m dextora_chronicle radar` then `python -m dextora_chronicle run --pick 1 --minutes 8`
  (or `--topic/--summary/--angle`). Everything is cached in `output/chronicle/<slug>/`; rerun to resume.
- **Wikimedia rate limit:** all Commons requests go through one throttle (`media._get`, ~2/s, backs off on 429).
- **Windows gotchas (learned the hard way):** `subprocess.run(timeout=)` cannot kill showtime's node/chrome
  grandchildren, so a stalled headless browser hangs forever — Chronicle uses `qa.st_run` (taskkill /T) and snaps in
  chunks of 40. showtime's audio mixer runs out of memory metering a 10-min film on this 14 GB box, so showtime
  renders picture only and `film.finish` mixes voice/music/effects with ffmpeg (`dextora_cut.sound.finish` + a
  true-peak limiter). The CPU Whisper aligner is skipped for Hindi (English-only, ~2.5 min/line).
  showtime NEVER overwrites: with picture.mp4 present it writes picture-2.mp4 / picture-2.work — `render()` clears
  old outputs first and takes the file the render actually wrote (an old picture was once mixed silently; the
  fidelity check in `verify` caught it). The render watchdog watches every `*.work` folder + showtime's progress log.
- **Judges (vision/listen) are not perfectly consistent:** a defect needs two votes; a review that could not run
  is reported as unreviewed, never passed (fail closed); network outages are waited out (~10 min).
- **TTS direction ladder:** the full per-line direction sometimes makes Gemini TTS return no audio or improvise
  words; `voice.ladder` falls back to a tone-only, then a plain direction for that line.
- **AI-image rule:** `media.generic_shot` refuses any AI picture of a named person, party, memorial, specific
  building or event, and any rally/protest/flags; such beats get a real photo or a headline card.
- **First episode:** `output/chronicle/uttarakhand_at_26/` (10:16, 120 beats). A fresh run takes ~50 min.

## Model deprecations (IMPORTANT — dated)
- ✅ **Veo 3.0 shut down 2026-06-30** — already migrated to **Veo 3.1 Fast** (`veo-3.1-fast-generate-preview`) in code + `.env`.
- 🟡 **Imagen 4 shuts down 2026-08-17** — code is migration-ready via `utils/image_gen.py`. Before that date set
  `GEMINI_IMAGE_MODEL=gemini-2.5-flash-image` ("Nano Banana") and verify with one live render.

## Gotchas / hard-won lessons
- **API keys:** use a POOL (`GEMINI_API_KEYS=k1,k2,...`) from SEPARATE Google projects; one project's keys share quota. Spend-capped keys cause silent audio → the pool auto-quarantines them.
- **Veo policy:** blocks photoreal likeness of real named people. Presenter mode is stylized/collage only. Do not attempt to bypass.
- **Walkthrough BGM:** must loop (`-stream_loop -1`) or `-shortest` truncates the video to the music length.
- **ffmpeg:** avatar bubble sizing is off the frame's short edge so 9:16 and 16:9 both work.
- **Never commit `.env` or `token.txt`** (both gitignored). GitHub push protection will block secrets.

## What's NEXT (roadmap)
0. **Cheaper motion GPU (Dec 2026, in progress):** test **HyperFlow H3 Flash** (MiniMax H3 compressed to 14B / INT8 ~16 GB,
   6 steps) on a 24 GB **L4** against today's H3 on the A100 80GB. **Read `docs/HYPERFLOW_HANDOFF.md` first.**
   The research is in `docs/MOTION_MODEL_RND_2026-12.md`, the server request in `docs/HYPERFLOW_TEST_SERVER.md`, and the blind A/B
   tool is `tools/motion_bench.py` with test set `bench/motion_ab/`.
1. **AI Teacher** — done in CLI + web (see above). Next: more presets, Hinglish narration, H100 for speed.
2. **GPU box** — provision the L4 (`docs/GPU_SERVER_SPEC.md`), run `avatar_service/setup.sh`, flip `AVATAR_ENGINE=remote`. That turns the placeholder into real lipsync.
3. **(Optional) Wan-for-motion** — self-host the reel motion to hit ~₹150/min; test quality vs Veo first.

## Docs index
- `docs/AVATAR_ARCHITECTURE.md` — talking-avatar design
- `docs/GPU_SERVER_SPEC.md` — GPU box spec to request
- `docs/COSTING.md` — full cost model + avatar comparison (₹)
- `avatar_service/README.md` — deploy the GPU microservice
