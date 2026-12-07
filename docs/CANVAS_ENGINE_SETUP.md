# Running the canvas lesson engine on your own machine (CPU, no GPU)

The canvas engine (`dextora_studio`) makes animated lessons: maths, physics, chemistry and every UPSC GS subject.
It draws them in a headless browser on the CPU. You need no GPU. The paid parts are Gemini calls, about
₹25–50 per finished minute.

In the web app or API this is **`compute: "cpu"`**. `compute: "gpu"` keeps the motion pipeline
(veo / minimax / hyperframe / whiteboard).

## 1. Prerequisites (one time)

| Tool | Version | Check |
|---|---|---|
| Python | 3.11 or 3.12 | `python3 --version` |
| Node.js | 22 or 24 LTS | `node --version` |
| uv | any recent | `uv --version` (install: `curl -LsSf https://astral.sh/uv/install.sh \| sh`) |
| ffmpeg | 6 or newer | `ffmpeg -version` |
| git | any | `git --version` |

You also need about 3 GB of free disk space (showtime's runtime and browser, the speech-alignment model, and the
Python packages).

## 2. Get the code

```bash
git clone git@github.com:dextoraai-dev/video_generator.git
cd video_generator
git checkout videogenv3
python3 -m venv venv
source venv/bin/activate              # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Install showtime (the animation runtime, one time)

```bash
git clone https://github.com/FavioVazquez/showtime ~/showtime
~/showtime/skills/showtime/bin/showtime setup        # downloads ~0.6 GB into ~/.showtime (2-6 min)
mkdir -p ~/.local/bin && ln -sf ~/.showtime/bin/showtime ~/.local/bin/showtime
showtime doctor                                        # should report everything OK
```

The engine finds showtime through `~/.showtime/skill-path`, which setup writes. If you keep showtime somewhere
else, set `SHOWTIME_SKILL=/path/to/showtime/skills/showtime`.

## 4. Keys

Copy `.env.example` to `.env` and set:

```
GEMINI_API_KEY=your-key
GEMINI_API_KEYS=your-key            # comma-separated pool if you have keys from several projects
GEMINI_REASONING_MODEL=gemini-3.1-pro-preview
```

Never commit `.env`.

## 5. Make a lesson

```bash
source venv/bin/activate
python -m dextora_studio --subject history \
  --topic "The Revolt of 1857 — causes, spread, leaders, why it failed, Government of India Act 1858" \
  --out output/upsc_studio/test_1857
```

The finished video is `output/upsc_studio/test_1857/test_1857.mp4`. It takes about 15–25 minutes on a recent
laptop, depending on how many cores it has.

Subjects:

- **School:** maths, physics, chemistry.
- **UPSC:** history, polity, geography, economy, environment, science_tech, international_relations,
  art_culture, society, governance, ethics, current_affairs, security, disaster_management.

## 6. What happens, and what you get

1. **Plan:** Gemini 3.1 Pro writes the lesson and fact-checks it.
2. **Voice:** the Hinglish narration is generated.
3. **Scenes:** each line becomes a scene: an India map (Survey of India outline), a world map, a timeline,
   a flow, a cycle, a hierarchy, a table, a chart, or an article or case card. Places come from a gazetteer,
   years are placed by value, and chart values are real numbers.
4. **Review:** every second of every scene is checked and each finding is verified. A failing scene is
   repaired, then simplified, then replaced by a clean title card.
5. **Render:** a 1080p MP4 with captions and music.

The run folder keeps the plan, the voice, every version of the lesson, the review results (`qa_v*.json`),
`fallbacks.json` and `usage.json` (the Gemini spend). `NEEDS_REVIEW.md` appears only if even a fallback card
failed.

## Map licence

The India outline and states come from the Survey of India depiction published by DataMeet under CC BY 4.0.
Every map scene draws the credit line, which is the licence condition. World maps use Natural Earth (public
domain) land only, and never draw country borders.
