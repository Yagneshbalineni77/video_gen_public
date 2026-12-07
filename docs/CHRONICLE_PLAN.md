# Dextora Chronicle — plan (political / research explainer videos)

Status: **built (2026-10-24)** as `dextora_chronicle/` — see the CLAUDE.md section "Dextora Chronicle" for how it
runs. Decisions taken while building: renderer = the showtime canvas runtime Dextora Studio already uses (not a new
engine); voice = Devanagari Hindi, male documentary narrator (Charon); first episode "Uttarakhand at 26" (radar's
top topic, the 26th Foundation Day on 9 Nov 2026, widened into a chronicle); on-screen text English as in the
reference. Written 2026-10-23 (plan below kept for the record).
Brief (from the CEO's team): *political research videos on a person or incident. Step 1 find topics that
are trending or can trend. Step 2 build a storyline/narrative that promotes a certain ideology or party.
Step 3 the finished video. First target: pro-BJP, Uttarakhand.*

Reference format: https://youtu.be/M7kM_nPL1LY — "They Were the Richest Family in Kanpur"
(channel *India's Richest*, 22:11, 16:9, Hindi). The full analysis is in `docs/chronicle_reference/`.

---

## 1. Decision: a separate package

`dextora_chronicle/` is **new code**, a sibling of `dextora_cut/`, `dextora_studio/`, `dextora_board/`.
It does not edit them. It *imports* what it needs (list in section 5). Same rule the other packages follow:
own CLI (`python -m dextora_chronicle ...`), own cache dir per episode, resumable, gates that fix themselves.

## 2. What the reference video actually is (measured, not guessed)

Source: Gemini 3.1 Pro watched the video (4 focused passes) + the Hindi transcript + 80 sampled frames + ffmpeg cut detection.

| Fact | Value |
|---|---|
| Narration | Hindi (Devanagari) with English loanwords, mature male human voice, ~140-150 wpm, ~3,400 words |
| **On-screen text** | **100% English.** No burned-in subtitles. (So Devanagari fonts are *not* needed on screen.) |
| Pacing | 366 cuts / 1330 s = 16.5 cuts/min, avg shot 3.6 s, cut on sentence breaks |
| Canvas mix | ~60% "studio canvas" (pale blue-grey radial gradient `#E8EDF2 → #D0D8E0`) / ~40% dark cinematic full-bleed with vignette |
| Palette | Navy `#1A365D`, slate `#4A5568`, chart blue `#2B6CB0`, white. Serif titles (Playfair/PT-Serif feel), sans for data (Montserrat/Roboto feel) |
| Corner logo | top-right ~120 px, 40 px inset, fades out during full-screen archival clips |

### Component catalogue (12) — full specs in `01_components.md`
1. **Framed photo** — white 15 px border, soft shadow, 0.4 s fade+scale 95→100%, then a slow 100→105% push for the whole hold. ~30+ uses.
2. **Person name card** — 4 px navy vertical rule draws in, serif name 48 px + all-caps sans role 18 px wipes in. Only when a portrait is on screen.
3. **Split pair** — two framed photos + navy circle "&" badge (pops with overshoot). For relationships/rivalry.
4. **Year / big number card** — 160 px serif number, 5%-opacity giant ghost of the same number behind, small caps context line.
5. **Chapter card** — 80 px serif title, caps kicker above, drifts up 20 px.
6. **Quote card** — big grey quote mark, 48 px serif, attribution in caps (speaker + role).
7. **Kinetic number** — ₹ counter ticking 0 → value over 1-1.5 s, ease-out; caption like "PER CBI FIR 2018".
8. **Process diagram** — 3 icon nodes, dotted line draws between them sequentially (~1.5 s).
9. **Bar/line chart** — bars grow left→right, line draws on top (~1 s). Used for timelines too (a bar chart *is* the "2¼ year gap").
10. **Caption chip** — navy box, white bold 22 px, over cinematic clips ("Interim bail rejected", "Alleged shell firms").
11. **Map** — satellite background, pin drops, city name. (Only used once in 22 min.)
12. **Full-bleed cinematic clip / Ken-Burns photo** — 110→120% over ~5 s.

**Editorial rule that matters:** facts, names, dates, numbers → canvas components. Mood and context → dark cinematic.
Alternation is what keeps retention up.

### Structure (22:11) and the reusable beat sheet
Hook 0-5% (nostalgic peak vs shocking fall, cold open on a famous line) → Origin 5-15% → Golden era 15-30% →
Pivot/split 30-40% → The scheme explained 40-60% → Fallout 60-75% → Aftermath 75-90% → Outro 90-100% (callback to the
opening line, teaser for next episode, comment-bait question, sign-off).

### Script craft (verbatim templates in `04_script_craft.md`)
- Short sentences, 5-8 words, fragments, rule-of-three, number as the punchline.
- **Attribution on every claim:** "CBI के मुताबिक", "रिपोर्टों के मुताबिक", "आरोप है कि". On-screen too: *PER CBI FIR 2018*, *ALLEGED*, *HIS CLAIM*.
- **Honesty beat:** says out loud what it could not verify ("नीलामी का नतीजा, मुझे नहीं मिला। ये मुझे नहीं मिले, इसलिए मैं इन्हें गढ़ूंगा नहीं।"). This is what makes it credible.
- Shows the other side (defence lawyer name card + full-screen quote).
- Visual treatment tracks legal status: "named in FIR" ≠ "guilty"; lighting gets darker for arrest/custody.
- Fixed branding lines: intro tag, outro CTA, sign-off.

## 3. Can the existing system do it? (code audit, file-level)

| Need | Today | Verdict |
|---|---|---|
| Trend finding | `pipeline/phase1_scraper.py`: YouTube search, US/English only; **invents trends if no key** | Replace |
| Research / facts | **None.** No `google_search`, no retrieval, no citations anywhere. Prompts even *ban* dated stats (`persona.py:256`) | Build |
| Long script | `phase2_writer.py` tuned for 90 s reels, exam-student persona; 600 s → 92-133 scenes in one call; `script_ingest` caps 20 scenes | Build own |
| Hindi voice | Gemini TTS works (`persona.tts`); `hindi` profile = Devanagari; single-language path ignores profile voice | Reuse + wrap |
| Canvas look | `dextora_studio` (1920×1080 canvas, 12+ recipes, QA gates) — right look, but exam-lesson structure (hook→quiz→recap, ~2 min) and **no photo layer** | Reuse renderer, add recipes |
| Photos | `dextora_studio/assets.py` (Openverse/Commons/NASA, CC0/PD, licence check, credits); rejects scans/docs | Extend |
| AI b-roll | `persona.broll_clip`: keyframe → text/quality gate → MiniMax H3 motion → `has_text` gate | Reuse |
| 16:9 news layouts | `dextora_cut/compose_tv.py` (straps, graphics, ticker; "DEXTORA NEWS" hard-coded) | Reuse |
| Maps | Survey of India outline; **Uttarakhand = one polygon, no districts, only Dehradun in gazetteer** | Build data |
| Music / SFX | Lyria bed + synth whoosh/pop with ducking (`sound.py`) | Reuse |
| Final QA | `final_qa.review_frames`, NEEDS_REVIEW + fallbacks loop | Reuse + new gates |
| Upload | `pipeline/phase5_publisher.py` (no chapters, category Education, lang en) | Extend |
| Political-content safeguards | **None** (no neutrality/defamation/election filter) | Build |

Other bugs found while auditing (not Chronicle-specific, worth fixing):
- `dextora_studio/film.py:17` hard-coded Linux path (`--engine film` only).
- `main.py --phase 2` calls `ScriptWriter(settings.OUTPUT_DIR)` but the constructor takes no args.
- `hindi` narration profile voice ("Kore") is ignored in the single-language TTS path.
- `.env` pins `GEMINI_SCRIPT_MODEL=gemini-2.5-flash` — **retired for new Google projects** (see section 7).

## 4. Architecture: `dextora_chronicle/`

```
dextora_chronicle/
  __main__.py     CLI: radar | dossier | script | build | publish | run   (all resumable, cache in --out)
  config.py       stance brief (party, ideology, audience, region), channel brand, paths; reads config.settings for keys/models
  radar.py        trend radar (Google News RSS hi/en, Google Trends, YouTube Data API region=IN, grounded Gemini) → topics.json (scored)
  research.py     grounded-search dossier → dossier.json: claims[{id, text, source_url, outlet, date, kind: official|press|allegation|court, confidence}]
  storyline.py    beat sheet (reference template) + Hindi script; every sentence carries claim_ids + attribution + on-screen text
  gates.py        script gates (claim bound to source, attribution wording, allegation≠fact, tone, unsourced → dropped)
  media.py        photo fetch (Commons, PIB w/ credit, user-supplied archive dir) + AI b-roll (reuses dextora_cut.persona keyframe/motion/gates)
  scenes.py       script → scene spec: picks the component per beat using the editorial rules above
  kit/chronicle.js  the 12 canvas recipes (framed_photo, name_card, split_pair, year_card, chapter_card, quote_card,
                    kinetic_number, process_flow, chart, caption_chip, map_uk, clip) loaded by the studio film runtime
  voice.py        Hindi TTS (Charon-class male), per-sentence, -16 LUFS, Whisper alignment with language="hi"
  render.py       showtime render + compose_tv for narrator-only stretches; music + SFX; final gates
  publish.py      chapters from chapter cards, Hindi title/description, thumbnail, upload (via pipeline.phase5_publisher)
  geo/            Uttarakhand districts + gazetteer (DataMeet/Survey of India, CC BY 4.0) built into the map kit
```

Episode output: `output/chronicle/<slug>/{topics.json, dossier.json, script.json, review.json, scenes.json, media/, vo/, final.mp4, NEEDS_REVIEW.md, sources.md}`.
`sources.md` (auto, every claim with its URL) ships with every video and goes into the YouTube description.

Imports (not copies): `config.settings`, `utils.image_gen`, `utils.motion_client`, `dextora_cut.persona` (tts, keyframe, broll_clip, has_text),
`dextora_cut.sound`, `dextora_cut.compose_tv`, `dextora_cut.final_qa`, `dextora_studio.{film,voice,audio,assets,qa}`, `pipeline.phase5_publisher`, `tools/job_queue.py` (cpu lane).

### Stage detail
1. **Radar.** Pull candidates from news RSS + Trends + YouTube(IN, hi) + grounded Gemini; score = velocity × region/party relevance × evidence availability × freshness. Output a shortlist with a proposed angle and the 3 best sources each. Human (or an auto-pick flag) chooses.
2. **Dossier.** Grounded search collects claims; official sources first (PIB, Uttarakhand govt, data.gov.in, CAG, RBI, Census, court orders). Each claim is tagged official/press/allegation/court. This table is the *only* material the script may use.
3. **Storyline.** The stance brief decides selection and emphasis (what to lead with, which achievements/contrasts to foreground, which framing) — the reference's beat sheet decides pacing. Hindi, ~145 wpm, 8-10 min ≈ 1,300-1,500 words.
4. **Visuals.** Real people → only real, licensed or user-supplied photos. AI imagery → generic b-roll only (landscape, offices, documents, crowds without identifiable faces). Cards/maps/charts → deterministic recipes.
5. **Gates** (auto-fix, same philosophy as dextora_cut): claim↔source binding · attribution phrases · "allegation vs finding" labelling · no AI face of a real person · text overflow/overlap · cut-rate sanity · loudness. Failures repair → simplify → drop the layer; only the unfixable go to NEEDS_REVIEW.md.
6. **Publish.** Chapters, `sources.md`, AI-disclosure line, Hindi metadata.

## 5. Guardrails (design requirements, not afterthoughts)

The brief is advocacy. That is legitimate; these rules keep it from becoming a liability for Dextora:
1. **Every factual claim must trace to a source in the dossier.** Unsourced → removed. No invented quotes, numbers, events, or "reconstructions".
2. **No synthetic likeness of a real, named person presented as a real photo/video.** (The reference itself seems to use AI-reconstructed portraits — we deliberately do not copy that for politics.) Fall back to a name card without a photo.
3. **Allegation ≠ fact.** Wording and on-screen labels follow the reference (*alleged*, *per FIR*, *his claim*).
4. **Label AI-generated imagery** in the video/description (India's synthetic-media labelling direction, platform rules).
5. **Election periods:** political ads need ECI pre-certification and platform political-ad disclosure; the pipeline stays out of publishing/ad-running and a human owns that.
6. **Advocacy by selection and emphasis, not by falsehood.** The stance brief steers framing; gate 1 caps it at what the sources support.

## 6. Build order (each step produces something runnable)

| # | Deliverable | Notes |
|---|---|---|
| 0 | Fix `.env` models/keys (section 7) | 10 min, blocks everything |
| 1 | `research.py` + `radar.py` + CLI `radar`/`dossier` | needs only Gemini; first visible output: topics.json + dossier.json for an Uttarakhand topic |
| 2 | `storyline.py` + `gates.py` → `script.json` (Hindi) | read the script before spending on rendering |
| 3 | `kit/chronicle.js` recipes + `scenes.py` + renderer wiring | silent test video from placeholder photos, 2 min |
| 4 | `voice.py` + `media.py` (photos + b-roll) | full ~8-10 min video |
| 5 | `geo/` Uttarakhand districts + map recipe | |
| 6 | `publish.py`, `sources.md`, web/server mode (`avatar_mode`-style, follow `_teacher_cut`) | optional |
| 7 | Proof episode end-to-end, compared side by side to the reference | |

Estimated render cost: ~₹25-50/min (studio engine) + images/b-roll; far below Veo.

## 7. Environment findings (2026-10-23)

- Old key (project `977703618426`) is blocked: `403 Lightning dunning decision is deny` (billing). It is still what `GEMINI_API_KEYS` (the pool the code reads) contains.
- A newer key is in `GEMINI_API_KEY` and works. **`GEMINI_API_KEYS` must be updated to it.**
- On the new key: ✅ `gemini-3.1-pro-preview`, `gemini-3.5-flash`, `gemini-3-flash-preview`, Google Search grounding, TTS (`gemini-2.5-flash-preview-tts`, `gemini-3.8-flash-tts`, `gemini-2.5-pro-preview-tts`), images (`gemini-3-pro-image`, `gemini-2.5-flash-image`).
  ❌ `gemini-2.5-flash` and `gemini-2.5-pro` ("no longer available to new users") → set `GEMINI_SCRIPT_MODEL=gemini-3.5-flash`. ❌ Imagen 4 (Enterprise-only here).
- Veo/MiniMax b-roll still depend on the service account / GPU box being up.

## 8. Open questions for the CEO
1. Voice/language: Devanagari Hindi, male (as the reference), or Hinglish?
2. First topic, or let the radar pick?
3. Photo rights: any press/party archive Dextora may legally use? (decides how real the visuals look)
4. Channel name/branding and logo for the corner bug and intro/outro lines.
5. Who publishes, and who signs off before upload (election-period compliance)?
