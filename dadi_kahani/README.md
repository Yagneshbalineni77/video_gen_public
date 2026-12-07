# Dadi ki Kahani — prompt / bulk → animated Hindi story reels → Instagram

CPU only. A reel costs only Gemini calls (story ~₹5, TTS + listening ~₹5, Lyria score) and ~3 min of rendering.

```bash
python -m dadi_kahani make --prompt "खरगोश और कछुए की दौड़"        # one reel
python -m dadi_kahani make --ep output/dadi_kahani/eps/<dir>        # redo after editing story.json (cached stages reused)
python -m dadi_kahani bulk --n 5 --queue                            # 5 new tales, each queued on the next IG slot
python -m dadi_kahani post output/dadi_kahani/eps/<dir>             # dry run;  --live posts now
python -m social.instagram queue run --live                          # posts what is due (Task Scheduler: --once)
```

## Pipeline (each stage cached in `output/dadi_kahani/eps/<date>_<slug>/`)
1. **story** (`story.py`) — Gemini 3.1 Pro writes `story.json`: Dadi tells Chintu a tale; 3–5 scenes (courtyard →
   story sets → courtyard), 11–15 Devanagari lines, cast and sets only from the kit, timed actions per line, camera.
   `check()` validates every field; errors go back to the writer (3 rounds), then single bad beats are pruned.
2. **voice** (`voice.py`) — Gemini TTS "Gacrux" (warm grandmother; she does the character voices too). Every line
   is transcribed back and re-voiced if words differ. Mouth curves come from the audio itself.
3. **timeline** (`timeline.py`) — absolute times for lines, beats, cameras, scenes → `track.json`.
4. **music** (`music.py`) — one Lyria cue written to the scene timings (lullaby → story moods → lullaby).
5. **render** (`render.py`) — `kit/kahani.html` in headless Chrome, N parallel workers, 30 fps, 1080×1920.
6. **mix** (`mix.py`) — voice + ducked score, −14 LUFS, true-peak limited.
7. **qa** — one frame per line → `qa_sheet.jpg` → vision review in `report.json` (advisory).
8. **caption** — `caption.txt` (title, Hinglish hook, सीख, CTA, hashtags); `registry.json` prevents repeat tales.

## The kit (`kit/`)
- `core.js` helpers + the `Char` rig (blink, look, mouth, walk, arms, ears, wings, tail).
- `chars.js` 44 characters (mammals, birds, crocodile, tortoise, frog, people) → `K.CAST`.
- `bgs.js` sets: river, forest, village, field, pond, palace × day/evening/night, and the courtyard frame story.
- `runtime.js` the player: folds timed beats into each actor's state, camera (wide/mid/close, never half-cuts an
  actor), emotes, props, captions, title, moral card, end card.
Add a character or a set in the JS and the writer can use it at once (`catalog.py` reads the JS).
