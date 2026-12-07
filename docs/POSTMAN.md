# Testing the Dextora Video API in Postman

A click-to-test guide for the Portal Integration API (`/api/v1/*`). No curl needed.

The collection file is **`docs/dextora_portal.postman_collection.json`** (in this repo).

---

## 1. Import the collection

1. Open Postman → **Import** (top-left).
2. Drag in `dextora_portal.postman_collection.json` (or **Upload Files** → pick it).
3. You'll get a collection named **"Dextora Video Engine — Portal API (/api/v1)"** with 12 requests.

## 2. Set your 3 variables (do this once)

Click the collection name → **Variables** tab → fill the **Current value** column:

| Variable | Set it to |
|---|---|
| `base_url` | `https://videogen.dextora.org` |
| `api_key` | the **PORTAL_API_KEY** you were given |
| `script_id` | any integer you pick to key this test video, e.g. `9001` |

Click **Save**. Auth is already wired — every request sends `X-API-Key: {{api_key}}` for you.

> The `script_id` is **your** id. Results are keyed by it. Pick a fresh number for each new test
> video (or purge the old one first — see step 7).

---

## 3. The happy path (do these in order)

### ▶ `0. Health / which code is live`
Just **Send**. Confirms the server is up. (Shows `code_sha` = which build is live.)

### ▶ `1. Generate — submit a script`
This is **the first curl** — it submits the script and starts the render.
- The **Body** tab already has a sample biology script. Edit the text if you like.
- **Send.** You get back `{ "id": 9001, "status": "queued", "bilingual": true }`.
- **Idempotent:** if you Send again with the same id while it's rendering, it does **not** restart —
  it returns the current state. (Use `7. Regenerate` to force a fresh render.)

### ▶ `2. Poll — status + URLs`
**Send this every ~15–30 seconds.** Watch the `status` field go
`queued` → `generating` → `done`.
- **Done = `status` is `"done"` AND `video_url` is set.** Ignore any percentage.
- When done, the response also has `audio_url`, `thumbnail_url`, and (bilingual) `video_hinglish_url`.

> A full render takes a few minutes — most of it is the Veo motion clips. See step 5 for exactly
> where the time goes.

### ▶ `3. Download — the MP4`
Once `status = done`: open this request → click the **▾ next to Send → "Send and Download"** to save
the MP4 to disk. (`3b` is the Hinglish track; `4` narration MP3; `5` thumbnail.)

---

## 4. When something is slow — `6. Log`

Open **`6. Log — render timeline`** and Send. Scroll the response: after a short preamble you'll see
the **stage timeline**:

```
queue wait (POST → render start): 3.2s
subject=biology  style=biology  lang=indian_english  bilingual=True
[STAGE] ingest              done in 0.4s   (elapsed 0.4s)
[STAGE] assets:tts (EN+HI)  done in 12.8s  (elapsed 13.2s)
[STAGE] assets:visuals      done in 208.5s (elapsed 221.7s)   <- Veo clips = ~95% of the time
[STAGE] editor (EN+HI ...)  done in 27.9s  (elapsed 249.6s)
[STAGE] TOTAL render        249.6s
```

Search the response for `[STAGE]` to jump to it. This tells you whether a slow job is stuck in the
**queue**, in **TTS**, in the **Veo motion** (almost always the answer), or in the final **assemble**.

---

## 5. Housekeeping requests

| Request | What it does |
|---|---|
| `7. Regenerate` | Re-render an existing id **without** re-sending the script. `?bilingual=false` for EN only. |
| `8. Recover` | If a `done` status was lost but the MP4 is still on disk, re-point to it (no re-render). |
| `9. Cancel` | Stop an in-flight render (keeps the DB row). |
| `10. Purge` | **Hard-delete** — removes the row + files, frees the id. In the webhook flow, this is your "got it" **ack** that lets us delete our copy. |
| `11. Bridge run` | Advanced: batch-render a whole chapter by `{class_id, subject_id, chapter_id}`. |

---

## 6. Common errors

| You see | Meaning / fix |
|---|---|
| `401 invalid or missing X-API-Key` | `api_key` variable is wrong/empty. Fix it in the Variables tab. |
| `400 audio_script is required` | The Body is missing the `audio_script` text. |
| `404` on regenerate/recover | No script/file stored for that `script_id` yet — run `1. Generate` first. |
| Poll shows `error` | Open `6. Log` to see why the render failed. |

---

## 7. Note on the webhook (push) integration

The collection above is the **pull** flow (you poll). If you're doing the **push** integration
instead (we call your server when a video is done), see **`docs/API.md` §1b**. In that model you
still use request **`10. Purge`** here as your ack after you've downloaded and stored the file.
