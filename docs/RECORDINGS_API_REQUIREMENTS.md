# Dextora Meet: Recordings API Requirements

**For:** the DB server team
**From:** the Dextora Meet team

---

## 1. What we are building

Today, when a teacher records a class in Dextora Meet, the video downloads to the teacher's own laptop.

We want this instead:

1. **Save:** when the recording stops, Dextora Meet uploads the video to the DB server. The DB server stores it and returns a **recording ID**.
2. **Show:** Dextora Meet gets a **Recordings** page. Anyone who opens it sees the list of past classes and can click one to watch it in the app.

```
Teacher stops recording ──► POST  /recordings        (save video, get ID)
Recordings page opens   ──► GET   /recordings        (list all)
Student clicks a class  ──► GET   /recordings/{id}   (get video link, play it)
```

- **No auth:** this is an internal service.
- **No access rules:** every recording is visible to everyone using the app.
- **No size limit for now:** one class recording is a single WebM file (`video/webm`).

---

## 2. Required APIs

### 2.1 Upload a recording: `POST /recordings`

**Request:** `multipart/form-data`

| Field | Type | Example | Meaning |
|---|---|---|---|
| `file` | file | `meeting-2026-10-04T10-00-00.webm` | The video |
| `roomName` | string | `physics-class-12a` | Meeting room |
| `title` | string | `physics-class-12a – 4 Oct 2026` | Display name |
| `recordedBy` | string | `Ravi Kumar` | Who recorded it |
| `startedAt` | ISO 8601 | `2026-10-04T10:00:00.000Z` | Recording start |
| `durationSec` | number | `3733` | Length in seconds |

**Response:** `201 Created`

```json
{
  "id": "rec_8f3a21",
  "videoUrl": "https://.../recordings/rec_8f3a21.webm"
}
```

---

### 2.2 List recordings: `GET /recordings`

Newest first.

**Response:** `200 OK`

```json
[
  {
    "id": "rec_8f3a21",
    "title": "physics-class-12a – 4 Oct 2026",
    "roomName": "physics-class-12a",
    "recordedBy": "Ravi Kumar",
    "startedAt": "2026-10-04T10:00:00.000Z",
    "durationSec": 3733
  }
]
```

---

### 2.3 Get one recording: `GET /recordings/{id}`

**Response:** `200 OK`

```json
{
  "id": "rec_8f3a21",
  "title": "physics-class-12a – 4 Oct 2026",
  "roomName": "physics-class-12a",
  "recordedBy": "Ravi Kumar",
  "startedAt": "2026-10-04T10:00:00.000Z",
  "durationSec": 3733,
  "videoUrl": "https://.../recordings/rec_8f3a21.webm"
}
```

`404` if the ID doesn't exist.

---

## 3. One thing the video link must do

The app plays `videoUrl` in a normal HTML `<video>` player. For that to work:

- Serve the file with `Content-Type: video/webm`.
- Support **HTTP Range requests** (`206 Partial Content`). Without this, students can't skip forward in the video.
- Allow our app's origin (CORS), or just make the link public.

> **Optional tip:** browser-recorded WebM files often have no seek index. Running
> `ffmpeg -i in.webm -c copy out.webm` once after upload fixes that. It's fast and doesn't re-encode.

---

## 4. What we need back from you

- [ ] Base URL of the DB server
- [ ] Final field names, if different from above
- [ ] A curl example (or Postman request) for each of the 3 APIs
