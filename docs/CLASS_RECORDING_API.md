# Class Recording: API Reference 

**For:** the study-platform team (backend, teacher panel, student app)
**Server:** `https://meet.service.dextora.org`
**Verified:** every call and response below was run live against production on 9 Oct 2026.

---

## 1. The whole cycle on one page

```
 YOUR BACKEND              MEET SERVER                 MEDIA SERVER + RECORDER        GCS            YOUR BACKEND
 ────────────              ───────────                 ───────────────────────        ───            ────────────
 ① POST /api/connection-details (teacher, service key) ─► room is now CLASS X
 ② POST /api/connection-details (student, service key)
 ③ panel/app connects with participantToken ─────────────────────► in the room
                           ─── session-start ───────────────────────────────────────────────────────► attendance row
 ④ teacher presses Record: POST /api/recording {start}
                           ─ StartRoomCompositeEgress ─► recorder starts
                                                        records the room ── 6-s pieces ─► recorded_class/…
                           ─── recording-start (first frame time) ──────────────────────────────────► video 00:00:00
 ⑤ teacher presses Stop:   POST /api/recording {stop}
                           ─ StopEgress ──────────────► last pieces + playlist ─────────► index.m3u8
                           (polls ListEgress until COMPLETE)
                           ─── recording-ready (playlist_key, duration, size) ──────────────────────► recording row
 ⑥ people leave            ─── session-end ─────────────────────────────────────────────────────────► attendance row
```

**The one rule that matters most:** the room must be started through **①, the identified
join with the service key and a `meeting_id`**. A room joined any other way (a plain link,
`GET /api/connection-details`) has no class behind it, and Record is refused with
`not-a-class` (§6).

---

## 2. Who authenticates how

| Call | Direction | Auth |
|---|---|---|
| `POST /api/connection-details` | your backend → Meet | `Authorization: Bearer <MEET_SERVICE_KEY>` + `app_id` |
| `POST /api/recording`, `GET /api/recording` | panel/app → Meet | `Authorization: Bearer <participantToken>` (the **teacher's** token, from ①). The GET needs none |
| All callbacks (`session-start`, `recording-ready`, …) | Meet → your backend | `Authorization: Bearer <MEET_SERVICE_KEY>`: check it equals your `MEET_SERVICE_KEY` (or `MEET_WEBHOOK_SECRET` if both sides set one) |

The **service key never goes to a browser or the app.** Only your backend holds it.

Your backend `.env`:
```env
MEET_BASE_URL=https://meet.service.dextora.org
MEET_APP_ID=UPSCSTUDY001
MEET_APP_NAME=UPSC_STUDY_APP
MEET_SERVICE_KEY=<the key registered on the Meet server for UPSCSTUDY001>
MEET_WEBHOOK_SECRET=            # leave empty: callbacks are signed with MEET_SERVICE_KEY
LIVEKIT_WS_URL=wss://meet.service.dextora.org/lk
```

---

## 3. Starting a class

### ① Teacher: `POST /api/connection-details`

Call this **from your backend** when the teacher starts or joins a class.

```http
POST https://meet.service.dextora.org/api/connection-details
Authorization: Bearer <MEET_SERVICE_KEY>
Content-Type: application/json

{
  "roomName": "ghey-4pjj",
  "participantName": "Ravi Kumar",
  "meeting_id": "mtg_529",
  "app_id": "UPSCSTUDY001",
  "role": "initiator",
  "initiator_id": "T-9"
}
```

| Field | Required | Meaning |
|---|---|---|
| `roomName` | yes | The Meet room. Any string; keep one per class |
| `participantName` | yes | Shown on the video tile |
| `meeting_id` | yes | **Your** class id. Every recording and attendance callback is filed under it |
| `app_id` | yes | `UPSCSTUDY001` |
| `role` | yes | `"initiator"` = teacher (host). `"participant"` = student |
| `initiator_id` / `participant_id` | yes (by role) | Your user id for that person |

**Response `200`:**
```json
{
  "serverUrl": "wss://meet.service.dextora.org/lk",
  "roomName": "ghey-4pjj",
  "participantToken": "eyJhbGciOiJIUzI1NiJ9.eyJ…",
  "participantName": "Ravi Kumar",
  "role": "host",
  "admitted": true,
  "meeting_id": "mtg_529",
  "session_id": "S-2cd51f12",
  "joinUrl": "https://meet.service.dextora.org/j/eyJ…"
}
```

| Field | Use |
|---|---|
| `serverUrl` + `participantToken` | Connect your panel/app to the room with these (LiveKit client SDK). |
| `participantToken` | **Also the auth for Record/Stop (§4).** Keep it in the panel. Valid 12 h |
| `role` | `host` for the teacher, so they can record, mute, admit and remove |
| `session_id` | This person's attendance session; comes back in `session-start` / `session-end` |
| `joinUrl` | Optional: opens the class in **Meet's own** web page as this person. Single-use, valid 5 min |

**How to check it worked:** decode the token's middle part (e.g. jwt.io). Its `metadata`
must contain `meetingId` and `appId`:
```json
{"role":"host","admitted":true,"owner":true,"captureAllowed":true,
 "appId":"UPSCSTUDY001","meetingId":"mtg_529","personId":"T-9"}
```
If it only has `{"role":"host","admitted":true,"owner":true,"captureAllowed":true}`, it came
from the **guest** join, and recording will say `not-a-class`.

**Errors:**

| Status | Body | Cause |
|---|---|---|
| `401` | `Invalid service key` | Wrong `MEET_SERVICE_KEY`, or the `app_id` is unknown (same message on purpose) |
| `400` | `Missing meeting_id` / `Missing initiator_id` / `Missing participant_id` / `Missing roomName` / `Missing participantName` | Field missing |
| `400` | `role must be "initiator" or "participant"` | Bad role |
| `503` | `Meeting tracking is not configured on this server` | `MEET_APPS` not set on Meet |

### ② Student: same call, `role: "participant"`

```json
{ "roomName": "ghey-4pjj", "participantName": "Arjun", "meeting_id": "mtg_529",
  "app_id": "UPSCSTUDY001", "role": "participant", "participant_id": "S-101" }
```
Response: same shape, `"role": "participant"`. A student's token **cannot** record (§4).

### ③ Connecting

Connect with `serverUrl` + `participantToken`. Meet notices the person in the room within
about 5 seconds and sends **session-start** (§5.1).

> **Do not** mint tokens yourself with `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET`, and do not
> use `GET /api/connection-details?roomName=…&participantName=…`. Either way, the person can
> join, and is even host if first in, but Meet has no `meeting_id` for the room, so
> **recording and attendance do not work**.

---

## 4. Recording

### `GET /api/recording?roomName=…`: status

No auth. Use it to show a red "REC" dot, or to restore the button state after a reload.

```http
GET https://meet.service.dextora.org/api/recording?roomName=ghey-4pjj
```
```json
200 { "configured": true, "recording": false }
```

| Field | Meaning |
|---|---|
| `configured` | The server has a bucket and key. `false` → every start returns `not-configured` |
| `recording` | A recording of this room is running right now |

### ④ `POST /api/recording` `{action: "start"}`: the Record button

```http
POST https://meet.service.dextora.org/api/recording
Authorization: Bearer <TEACHER participantToken>
Content-Type: application/json

{ "roomName": "ghey-4pjj", "action": "start" }
```

Meet checks, in this order: valid token → token is for this room → **the caller is
connected to the room right now** → caller is host → bucket configured → **room is a
class**. Then it starts the recorder.

**Responses:**

| Status | Body | Meaning | What the panel should show |
|---|---|---|---|
| `200` | `{"ok":true,"recording":true,"startedAt":1791498748974}` | Recording on the server (`startedAt` = ms when accepted) | "Recording" |
| `200` | `{"ok":false,"reason":"already-recording"}` | Already running (double click, second tab) | "Recording" |
| `200` | `{"ok":false,"reason":"not-a-class"}` | Room not started via ① (§6) | "This room isn't linked to a class; recording is unavailable" |
| `200` | `{"ok":false,"reason":"not-configured"}` | No bucket/key on the server | "Recording isn't available on this server" |
| `200` | `{"ok":false,"reason":"failed","detail":"…"}` | Recorder didn't start (e.g. recorder services down; gives up after 8 s) | "Couldn't start recording, try again" |
| `401` | `Missing authorization token` | No `Authorization` header | (bug) |
| `401` | `Invalid or expired token` | Token wrong, or older than 12 h | Re-fetch a token via ① |
| `403` | `Token is not scoped to this room` | Token is for a different room | (bug) |
| `403` | `Caller is not in this room` | The teacher holds the token but isn't **connected** | Connect first |
| `403` | `Only the host can perform this action` | Student token | Hide the button for students |
| `400` | `action must be "start" or "stop"` / `Missing roomName` / `Invalid JSON body` | Bad request | (bug) |

The `ok:false` cases are `200` on purpose. They aren't server errors; they tell the client
which situation it is in.

### What happens behind the scenes

Meet asks the media server to start a **room-composite recorder** (LiveKit Egress):

```
POST http://livekit:7880/twirp/livekit.Egress/StartRoomCompositeEgress      (inside the deployment)
  layout: speaker · H.264 720p 30 fps
  output: HLS, 6-second segments
    playlist  recorded_class/YYYY/MM/DD/{room}-{epoch}/index.m3u8
    segments  recorded_class/YYYY/MM/DD/{room}-{epoch}/index_00000.ts …
    gcp:      bucket = MEET_RECORDING_BUCKET, credentials = MEET_RECORDING_CREDENTIALS
```

- The **recorder uploads straight to GCS** as it records, one 6-second piece at a time.
  Meet's code never touches the video.
- It records the **whole room** (everyone's video in one layout, all audio mixed), on the
  server, so it keeps going if the teacher closes the tab.
- It appears in the room as a hidden participant named `EG_…`. That's normal.

### ⑤ `POST /api/recording` `{action: "stop"}`: the Stop button

```http
POST https://meet.service.dextora.org/api/recording
Authorization: Bearer <TEACHER participantToken>
Content-Type: application/json

{ "roomName": "ghey-4pjj", "action": "stop" }
```
```json
200 { "ok": true, "recording": false }
```
Always `ok:true`, even if nothing was running. The recorder uploads the last pieces and the
final playlist (a few seconds). If everyone leaves without pressing Stop, the recording ends
by itself and is filed the same way.

---

## 5. Callbacks: Meet → your backend

All are `POST`/`PUT` with JSON and `Authorization: Bearer <MEET_SERVICE_KEY>`.

**Retries:** your `2xx` means done. `4xx` is final (Meet logs it and stops). `5xx` or a
timeout is retried after 1, 3, 8 and 20 seconds. **Make every handler idempotent.**

Base URLs on the Meet server:
- attendance: `MEET_TRACKING_CALLBACK_BASE` = `https://newupscapi.service.dextora.org/api/v1/meet`
- recording: `CLASS_API_BASE` = `https://newupscapi.service.dextora.org/api/v1`

### 5.1 `POST /api/v1/meet/session-start`: someone connected

```json
{ "meeting_id": "mtg_529", "session_id": "S-2cd51f12", "joined_at": "2026-10-09T05:10:07.446Z" }
```
Sent when the person actually connects, not when ① is called. A token that's never used
sends nothing.

### 5.2 `PUT /api/v1/meet/rooms/{roomName}/transcript/recording-start`: first frame

```json
{ "at": "2026-10-09T05:11:02.478Z" }
```
Sent about 2 to 20 s after Start, when the recorder captures its **first frame**. This
instant is video position **00:00:00**. Store it to line transcript timestamps up with the
video. It equals `started_at` in recording-ready.

### 5.3 `POST /api/v1/meet/rooms/{roomName}/recording-ready`: the recording is in GCS

```json
{
  "meeting_id": "mtg_529",
  "room_name": "ghey-4pjj",
  "app_id": "UPSCSTUDY001",
  "playlist_key": "recorded_class/2026/10/09/ghey-4pjj-1791500000/index.m3u8",
  "prefix": "recorded_class/2026/10/09/ghey-4pjj-1791500000/",
  "format": "hls",
  "duration_ms": 187000,
  "size_bytes": 7500000,
  "started_at": "2026-10-09T05:11:02.478Z",
  "ended_at": "2026-10-09T05:14:09.500Z"
}
```

| Field | Meaning |
|---|---|
| `playlist_key` | Object key of the playlist in the bucket: what a player opens |
| `prefix` | Folder holding the playlist and all `.ts` pieces |
| `duration_ms`, `size_bytes` | From the recorder's own report |
| `started_at` / `ended_at` | First and last frame (UTC) |

- Sent **only after** the recorder reports COMPLETE, so every file is already readable.
- **Not sent for recordings under 3 seconds** (an accidental tap). The files stay in the bucket.
- One class can produce **several recordings** (stop, then start again). Each gets its own
  folder and its own recording-ready. `recording-start` is sent once per `meeting_id`.
- Save this as a recording row under `meeting_id`. **The video stays in GCS; your DB stores
  the pointer.**

### 5.4 `POST /api/v1/meet/session-end`: someone left

```json
{ "meeting_id": "mtg_529", "session_id": "S-2cd51f12", "left_at": "2026-10-09T05:40:12.000Z", "reason": "disconnected" }
```
`reason`: `left` · `disconnected` · `removed` (kicked by the host). Sent after a 30-second
grace period, so a short Wi-Fi drop that reconnects stays one session.

---

## 6. Why a recording saves to the laptop instead of GCS

Meet's **own web page** (the one `joinUrl` opens) has a Record button that tries the server
first and falls back to recording **in the browser** (a `.webm` download) when the server
refuses:

| Server answer | Why | Fix |
|---|---|---|
| `not-a-class` | Room wasn't started via ①: plain Meet link, guest `GET`, self-minted token, or Meet restarted mid-class and lost its memory of the room | Start every class through `POST /api/connection-details` |
| `not-configured` | No bucket/key on the Meet server | Set `MEET_RECORDING_BUCKET` + `MEET_RECORDING_CREDENTIALS` |
| `failed` | Recorder services (`redis`, `egress`) not running | `COMPOSE_PROFILES=full,recording` and `MEET_REDIS_ADDRESS=redis:6379` on the Meet server |

Your panel has no browser fallback. It just receives the `reason` (§4).

> **Known label bug in Meet's page:** the banner says *"…is recording this meeting, saved to
> their own device"* even when it's recording to GCS. The text is out of date; the behaviour
> is correct. A fix is pending.

---

## 7. Storage layout and playback

```
gs://dextora-shishu/recorded_class/2026/10/09/ghey-4pjj-1791500000/
    index.m3u8            playlist (HLS)
    index_00000.ts        6-second video pieces, named relative to the playlist
    index_00001.ts …
    EG_xxxxxxxx.json      the recorder's own job report
```

- **The date folder is UTC.** A class at 4 AM IST on 9 Oct lands in `…/2026/10/08/`.
- The bucket is **private.** To play a recording, your backend must give the player signed
  access to the playlist **and** every piece (the playlist names pieces relatively, so
  signing only `index.m3u8` is not enough). The usual way: an endpoint that reads
  `index.m3u8`, replaces each `index_0000N.ts` line with a signed URL, and returns it.
- HLS plays natively on iOS/Safari and Android; on desktop Chrome, use `hls.js`. Players
  start immediately and seek anywhere without downloading the whole class.

---

## 8. What the teacher panel needs

1. On class start: your backend calls ① and returns `serverUrl` + `participantToken` to the panel.
2. **Record** button (host only): `POST /api/recording {action:"start"}` with that token.
3. **Stop** button: `POST /api/recording {action:"stop"}`.
4. On load/reload: `GET /api/recording?roomName=…` to set the button state.
5. Show the `reason` messages from the table in §4 instead of "Action failed".

Students: call ① with `role: "participant"` and show no Record button.

---

## 9. Troubleshooting

| Symptom | Cause |
|---|---|
| Record → `not-a-class` | Token came from the guest join. Decode it: no `meetingId` in metadata (§3) |
| ① → `401 Invalid service key` | `MEET_SERVICE_KEY` doesn't match the Meet server's `MEET_APPS` key |
| Record → `403 Caller is not in this room` | Panel hasn't connected yet, or connected with a different token |
| Record → `403 Only the host…` | A student token was used |
| `configured: false` | Bucket/key missing on the Meet server |
| Recording works, but no `recording-ready` arrives | `CLASS_API_BASE` wrong on Meet, your endpoint returned `4xx` (e.g. rejecting the key), or the recording was under 3 s |
| No `session-start` | Person never actually connected, or joined via the guest path |
| Recording folder has yesterday's date | Folder dates are UTC |

---

## 10. Try it from a terminal

```bash
BASE=https://meet.service.dextora.org
KEY=<MEET_SERVICE_KEY>
ROOM=class-demo-$(date +%H%M%S)

# ① teacher
curl -s -X POST $BASE/api/connection-details \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"roomName":"'$ROOM'","participantName":"Demo Teacher","meeting_id":"demo_mtg_1","app_id":"UPSCSTUDY001","role":"initiator","initiator_id":"T-DEMO"}' \
  > /tmp/teacher.json
TEACHER=$(jq -r .participantToken /tmp/teacher.json)
jq -r .joinUrl /tmp/teacher.json        # open in a browser within 5 min → the teacher is in the room

# ④ start
curl -s -X POST $BASE/api/recording -H "Authorization: Bearer $TEACHER" \
  -H "Content-Type: application/json" -d '{"roomName":"'$ROOM'","action":"start"}'

# status
curl -s "$BASE/api/recording?roomName=$ROOM"

# ⑤ stop (after 30 s+)
curl -s -X POST $BASE/api/recording -H "Authorization: Bearer $TEACHER" \
  -H "Content-Type: application/json" -d '{"roomName":"'$ROOM'","action":"stop"}'
```

**Verified live on 9 Oct 2026, room `class-demo-222326`:** five recordings (1 started by
curl, 4 by Meet's Record button) all completed with no errors and landed in
`gs://dextora-shishu/recorded_class/2026/10/08/class-demo-222326-…/`. Example: 3 min 24 s,
35 pieces, 9.9 MB.
