# Dextora Video Engine — API Reference

Base URL (prod): `https://videogen.dextora.org`

There are **two API surfaces**:

1. **Portal Integration API** (`/api/v1/*`) — the pull-based system your platform integrates with.
   Auth: an **API key** (`X-API-Key` header, or `?key=` on media URLs). This is the one to review.
2. **Web App API** (`/api/*`) — powers the browser panel. Auth: a **Bearer JWT** (login first).

The model is **pull, not push**: you POST a script, the engine renders in the background, and you
**poll** for status + the finished video URL. The engine never calls you back.

---

## 1. Portal Integration API (`/api/v1/*`)  ← your colleague's system

Auth on every call: header `X-API-Key: <PORTAL_API_KEY>` (media file URLs also accept `?key=<KEY>`
so `<video>`/`<img>` tags work in a browser).

### POST `/api/v1/generate` — submit a script to render
The main call. Send a narration script; the engine renders a video keyed by **your** `id`.

Body:
| field | type | notes |
|---|---|---|
| `id` | int **(required)** | your script id — results are keyed by this |
| `audio_script` | string **(required)** | the narration text |
| `title` | string | video title |
| `visual_directions` | string | optional hints for the visuals |
| `subject` | string | e.g. `"chemistry"`, `"geography"`, `"ethics"` — picks the visual style + the deterministic renderers. **Recommended.** If omitted, the engine infers it. |
| `language` | string | `"English"` or `"Hindi"` |
| `bilingual` | bool | also render a Hinglish track (two MP4s, shared visuals) |
| `duration_seconds` | int | optional target length |
| `class_id`, `subject_id`, `chapter_id` | int | optional metadata for querying later |
| `script_type` | string | default `"VIDEO"` |

Behaviour: **idempotent.** Re-sending an `id` that is already `done` or in-progress returns the
current state instead of restarting it (so polling/refresh can't wipe a finished video).

Returns: `{ "id": <id>, "status": "queued", "bilingual": <bool> }`

### GET `/api/v1/videos` — poll status + get the URLs
Query one or many. `?ids=9001,9002` **or** `?class_id=11&subject_id=49&chapter_id=509`.

Returns per video: `status` (`queued`→`generating`→`done`, or `error`/`cancelled`), and when
`done`: `video_url`, `audio_url`, `thumbnail_url`, plus `video_hinglish_url` / `audio_hinglish_url`
if bilingual. **Truth = `status == "done"` AND `video_url` set.** (A percent/progress bar, if any,
is unreliable — poll these fields.)

### GET `/api/v1/videos/{id}/file` — download the MP4
`?lang=hi` for the Hinglish track. Add `?key=<KEY>` so it works in a browser tag.

### GET `/api/v1/videos/{id}/audio` — narration MP3   ·   `?lang=hi` for Hinglish
### GET `/api/v1/videos/{id}/thumbnail` — cover JPG
### GET `/api/v1/videos/{id}/log` — the render log + **stage timing**
The full render log for this id. It opens with a preamble (queue-wait, chosen subject/style) and
then prints a **stage timeline** so you can see exactly where the minutes go. Grep for `⏱` (or the
ASCII `[STAGE]`) to get just the skeleton:
```
queue wait (POST → render start): 3.2s
subject=chemistry  style=chemistry  lang=indian_english  bilingual=True
⏱ [STAGE] ingest              ✓ done in 0.4s   (elapsed 0.4s)
⏱ [STAGE] assets:tts (EN+HI)  ✓ done in 12.8s  (elapsed 13.2s)
⏱ [STAGE] assets:visuals      ✓ done in 208.5s (elapsed 221.7s)   ← Veo clips = ~95% of the time
⏱ [STAGE] editor (EN+HI …)    ✓ done in 27.9s  (elapsed 249.6s)
⏱ [STAGE] TOTAL render        249.6s
```
So if a job feels slow, this tells you whether it's queue wait, TTS, the Veo motion, or the final
assemble — the Veo `assets:visuals` stage is almost always the dominant cost (see COSTING.md).

### DELETE `/api/v1/videos/{id}` — stop / delete
- plain: **cancels** an in-flight render (marks it cancelled; keeps the row).
- `?purge=true`: **hard-delete** — removes the DB row AND the files, freeing the id completely.

### POST `/api/v1/videos/{id}/regenerate` — re-render from the STORED script
Force a fresh render of an existing id without re-sending the script body. `?bilingual=false` for a
single English track. 404 if no script was ever stored for that id.

### POST `/api/v1/videos/{id}/recover` — restore a finished video without re-rendering
If a row's `done` status was lost but its MP4 is still on disk, this re-points the row to the file
(no re-render). 404 if no finished file is found.

### POST `/api/v1/bridge/run` — batch-pull a whole chapter
Pulls authored scripts for `{class_id, subject_id, chapter_id}` from the portal and renders them.

> Aliases: `/api/v1/generate/{id}/regenerate`, `/api/v1/generate/{id}/recover`, and
> `DELETE /api/v1/generate/{id}` all behave identically to their `/videos/` counterparts.

**Typical flow:** `POST /api/v1/generate` → poll `GET /api/v1/videos?ids=...` until `status=done` →
download `GET /api/v1/videos/{id}/file?key=...` (and `&lang=hi`).

---

## 1b. Delivery webhook (push) — finished videos → your DB

By default the engine is **pull** (you poll). If you'd rather have videos land in **your** DB the
moment they finish — and NOT be kept on our box — turn on the **webhook**. This is the recommended
integration for high volume.

**Flow:**
1. You give us a **callback URL** + a **shared secret**.
2. When a `/api/v1/generate` render finishes, we **POST** that URL:
   ```json
   {
     "event": "video.done",
     "id": 9001,
     "status": "done",
     "bilingual": true,
     "video_url": "https://videogen.dextora.org/api/v1/videos/9001/file?key=...",
     "video_hinglish_url": "https://videogen.dextora.org/api/v1/videos/9001/file?lang=hi&key=...",
     "audio_url": "https://videogen.dextora.org/api/v1/videos/9001/audio?key=...",
     "audio_hinglish_url": "https://videogen.dextora.org/api/v1/videos/9001/audio?lang=hi&key=...",
     "thumbnail_url": "https://videogen.dextora.org/api/v1/videos/9001/thumbnail?key=...",
     "error": null,
     "sent_at": "2026-07-17T10:30:00+00:00"
   }
   ```
   (On failure: `"event": "video.error"`, `"status": "error"`, `"error": "<reason>"`, URLs null.)
3. Your endpoint **verifies the signature**, **downloads** the file from `video_url` into your own
   storage, and writes your DB row.
4. You **ack + free our disk** by calling `DELETE /api/v1/videos/9001?purge=true`.
   **We delete our copy only after your purge** — never before you have it.

**Verifying the call is from us:** every POST carries header
`X-Dextora-Signature: sha256=<hex>` = HMAC-SHA256 of the **raw request body** using the shared
secret. Recompute it and constant-time compare before trusting the payload.
```python
import hmac, hashlib
expected = "sha256=" + hmac.new(SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
assert hmac.compare_digest(expected, request.headers["X-Dextora-Signature"])
```

**Reliability:** we retry the POST 3× (2s, 5s back-off). If your endpoint is down we give up but the
file is still safe on disk — you can always fall back to polling `GET /api/v1/videos?ids=...`.
Respond `2xx` fast (queue the download; don't block the response on it).

> **Panel videos are never pushed or purged** — only `/api/v1/generate` (portal) videos go through
> this. Browser-panel renders stay on our box as before.

---

## 2. Web App API (`/api/*`) — the browser panel

Auth: `Authorization: Bearer <JWT>` from login. (Media endpoints also accept a token query param.)

### Auth
- `POST /api/auth/register` — `{email, password, invite_code}` → `{token, user}`
- `POST /api/auth/login` — `{email, password}` → `{token, user}`
- `GET  /api/auth/me` — current user

### Generate + jobs
- `POST /api/generate` — `{prompt, style, lang, bilingual, ...}` → `{job_id}`. `style` is a look
  (`educational`, `ghibli`, …) **or a subject** (`chemistry`, `physics`, `geography`, `history`,
  `economics`, `ethics`, `maths`, `biology`) — a subject routes through the deterministic renderers.
- `GET  /api/jobs` — list jobs (status, queue position)
- `GET  /api/jobs/{id}` — live status/progress for one job
- `GET  /api/jobs/{id}/video` — stream the finished MP4 (`?lang=` for a track)
- `GET  /api/jobs/{id}/download` — download the MP4 as an attachment
- `DELETE /api/jobs/{id}` — cancel a running job

### Special modes (uploads → then reference in generate)
- `POST /api/upload-face` — a face for presenter-collage mode
- `POST /api/upload-avatar` · `GET /api/avatars` — talking-avatar photo / presets
- `POST /api/upload-photos` · `POST /api/walkthrough` — property-walkthrough (real-estate) mode

### Info / ops
- `GET /api/styles` — the selectable styles + subjects (the panel loads this)
- `GET /api/languages` — narration languages/accents
- `GET /api/stats` — running/queued/done counts
- `GET /api/version` — **which code is live** (`code_sha` + key settings). Compare `code_sha`
  against `python tools/code_sha.py` on a checkout to confirm a deploy landed.
- `GET /api/logs/tail` · `GET /logs` — recent render logs (JSON / HTML viewer)
- `GET /` — the React panel

---

## Notes for the reviewer
- **Rendering is async.** Submit → then either **poll** (`GET /api/v1/videos`) or receive a
  **push** (§1b webhook — recommended for volume; videos land in your DB and are then purged here).
- **Results are keyed by your `id`.** Re-submitting the same id is safe (idempotent); use
  `/regenerate` to force a fresh render.
- **Bilingual = two MP4s** (EN + Hinglish) sharing the same visuals; fetch each with `?lang=`.
- **`subject` drives quality.** It selects the visual style and unlocks the deterministic
  renderers (real molecules, maps, curves, timelines) instead of leaving everything to the AI.
