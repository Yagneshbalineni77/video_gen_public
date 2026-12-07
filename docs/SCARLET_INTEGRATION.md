# Class Recording Studio: editing Dextora Meet recordings with Scarlet

**Status:** proposal, not built. Evaluated 2026-11-15 against `github.com/Forward-Future/scarlet` at commit `f1fd6ea`
(14 Nov 2026).
**Recommendation:** run a 3-day proof of concept on real class recordings before committing to it.

---

## 1. Summary

Dextora Meet already records live classes and saves them to cloud storage (`docs/CLASS_RECORDING_API.md`). A raw
class recording is long and loose: pauses, false starts, "um", repeated explanations, time spent waiting for
students to join or for slides to load.

**Scarlet** is an open-source (MIT) AI video editor built for exactly this kind of footage: interviews, podcasts
and talking-head recordings. An AI agent reads the transcript, removes dead air, false starts and repeated takes,
and keeps the speaker's meaning and pace. It renders the result to MP4 and can export the timeline for a human
editor.

Put together, they give Dextora a new product line:

> **Every recorded class becomes a clean, tightly edited lesson, plus short highlight clips, automatically.**

Dextora Creator today *generates* video from nothing. Scarlet *edits* video that already exists. They do not
overlap; they complete each other.

---

## 2. What Scarlet is

| | |
|---|---|
| **What it does** | Edits recorded footage on instruction ("remove the false starts, keep the pauses before each answer"). Requested edits go on a working timeline; uncertain cuts are staged for review. |
| **Built for** | Dialogue-heavy footage: interviews, video podcasts, talking-head takes. |
| **Editing workflows included** | **Dialogue pass** (pauses, fillers, abandoned starts, redundant takes), **Frame the screen** (zooms on the part of a screen being read or used), **Add captions** (short, readable lines). |
| **Output** | MP4 (whole video or a range) and an OpenTimelineIO (`.otio`) timeline that DaVinci Resolve opens. |
| **AI** | Works with Claude Code, Codex or **Gemini** (Dextora already uses Gemini). |
| **Transcription** | Runs locally (Whisper large-v3-turbo by default). |
| **Licence** | MIT (the editing workflows are MIT too). Third-party models have their own licences; see Section 7. |
| **Maturity** | Early development (version 0.1.x, updated daily). Expect API changes. |

### Parts that matter to us

| Part | What it is | Use for Dextora |
|---|---|---|
| `apps/server` (**headless engine**) | Projects, media import, transcription, edit queue, render workers, REST API. Ships a Dockerfile. | Runs on a Dextora CPU server as a service, like `motion_service/` does for GPU. |
| `apps/agent` (agent host) | Connects to the engine with a token and runs the AI CLI that makes the edit decisions. | Runs next to the engine with the Gemini CLI. |
| `packages/timeline` | The cut-list format, edit operations and OTIO export. | Hand-off to human editors when needed. |
| `packages/render` | ffmpeg-based renders, proxies, waveforms. | Used by the engine. |
| `skills/` | The editing guides (dialogue pass, framing, captions). | Can be tuned for classrooms (Section 5). |
| `apps/desktop`, `apps/web` | The desktop editor app. | Optional: for staff who want to review or adjust an edit by hand. |

The engine's API covers projects, media, edit tasks, change review, versions with diffs, renders, OTIO export,
loudness, retake detection and on-screen text. Everything a pipeline needs is reachable without the desktop app.

---

## 3. What it would give Dextora

1. **Clean full lessons.** A 60-minute recorded class, with waiting time, dead air, false starts and repeated takes
   removed, published to the Recordings page instead of the raw file.
2. **Highlight Shorts.** The clearest 30–90-second explanations, cut out as vertical clips, branded with our
   existing intro and watermark, for YouTube Shorts and Instagram.
3. **Readable captions.** Captions on every edited lesson, which helps students on phones and in noisy places.
4. **Slides that can be read.** "Frame the screen" zooms on the part of a shared screen the teacher is talking
   about, so small slide text is readable on a phone.
5. **A human hand-off when needed.** Any edit can be exported as a DaVinci Resolve timeline for a person to finish.

How much time each class saves is not known yet. The proof of concept (Section 6) measures it.

---

## 4. How it fits with the current system

**Do not copy Scarlet into this repository.** It is a TypeScript monorepo of about 900 files with its own build,
release and update cycle. Run it as a **separate service**, the same way the GPU motion service runs beside the
main app.

```
 Dextora Meet                      Class Recording Studio (new, CPU server)                  Dextora platform
 ────────────                      ────────────────────────────────────────                  ────────────────
 teacher stops recording
   → recording-ready event
   → playlist (index.m3u8) in GCS ─► 1. fetch + join the 6-s pieces into one MP4 (ffmpeg)
                                     2. Scarlet engine: create project, import, transcribe
                                     3. agent host (Gemini): run "dialogue pass"
                                        (+ "frame the screen", + captions)
                                     4. Scarlet: render the edited lesson (MP4)
                                     5. Dextora: intro, watermark, highlight Shorts ─────────► Recordings page
                                        (existing utils/ffmpeg_helpers.py)                     + Shorts feed
                                     6. keep the raw recording and the .otio timeline ─────► staff review (optional)
```

**New code on our side (small):** a worker that listens for `recording-ready`, joins the HLS pieces, calls the
Scarlet engine API, waits for the render, applies Dextora branding and posts the result back. It reuses the job
queue (`tools/job_queue.py`), the ffmpeg helpers and the branding we already have.

**Deployment:** Scarlet's own Dockerfile builds the engine (`node:22`, `ffmpeg`, port 4000, data volume `/data`).
A CPU server is enough; the engine can use an NVIDIA GPU for faster encoding, but it is not required.

---

## 5. Tuning it for classrooms

The dialogue workflow is written for interviews and podcasts. A class is different, and the guide is a plain text
file we can edit (`skills/dialogue-pass/SKILL.md`). Suggested classroom rules:

- **Keep** teacher questions to the class and the wait for an answer (that pause teaches).
- **Keep** repetition used for emphasis ("again: the key word is…").
- **Cut** setup time: waiting for students to join, audio checks, "can you see my screen?".
- **Cut** off-topic chat and student-side noise when nothing the audience needs is said over it.
- **Keep** board or slide moments long enough for the viewer to read what just appeared.
- **Stage for review** (not auto-cut) anything that may change the meaning of an explanation.

---

## 6. Plan

| Phase | What | Output | Estimated effort |
|---|---|---|---|
| **0. Proof of concept** | Run the Scarlet engine in Docker on one CPU server. Edit 3 real class recordings (one Hindi, one English, one Hinglish) with the dialogue pass using Gemini. A teacher watches raw vs edited. | Minutes saved per class, quality verdict, render time, AI cost per class | ~3 days |
| **1. Service** | The recording worker (Section 4), the classroom version of the dialogue guide, Dextora branding, posting to the Recordings page. | Every new recording is edited automatically | ~1–2 weeks |
| **2. Highlights and captions** | Pick the best explanations as Shorts; captions; "frame the screen" for slide-heavy classes. | Daily Shorts from real classes | ~1–2 weeks |

These efforts are estimates. Phase 0 exists to replace them with measured numbers.

---

## 7. Licences, privacy and risks

**Licences**
- Scarlet and its editing workflows: **MIT**, fine for commercial use. Keep the copyright notices.
- **Filler detection ("Uhm" by Desert Ant Labs)** is under a *source-available* licence, not MIT. Check its terms
  for commercial server use before relying on it, or run without it.
- **CrisperWhisper** transcription weights are licensed separately and must be obtained under terms that cover our
  use. Until then Scarlet uses **Whisper large-v3-turbo**, which is suitable.

**Privacy (important)**
- Class recordings contain students' voices and possibly faces. The AI provider receives transcript excerpts and
  video frames from the class. Get the platform's privacy approval first, use our existing Google (Gemini) terms,
  and keep storage in India.
- Scarlet's usage reporting is off in builds from source unless a PostHog token is set; also set
  `SCARLET_TELEMETRY_ENABLED=false` on the server.

**Risks**
- **Early software.** Version 0.1.x, changing daily. Pin a tested commit and upgrade deliberately.
- **Built for a desktop editor.** The agent host expects an AI CLI on the machine. Running it unattended on a
  server with the Gemini CLI must be proven in Phase 0.
- **Classroom audio.** Room noise, Hinglish and several voices may reduce transcription and cut quality. Phase 0
  tests this with real recordings.
- **Long recordings.** Most Scarlet footage is short. Speed on 60–90-minute classes is unmeasured.

---

## 8. Decisions needed

1. Access to **3 real class recordings** (Hindi, English, Hinglish) for the proof of concept.
2. **Privacy approval** to send class transcripts and frames to Gemini.
3. **One CPU server** (or this box) to run the engine for Phase 0.
