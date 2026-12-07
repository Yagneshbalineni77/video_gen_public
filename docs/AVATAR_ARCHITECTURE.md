# Talking-Avatar Reels — Architecture

An AI presenter (from a user photo, a preset, or an AI-generated face) is lipsynced
to the narration and composited as a **corner bubble** on top of the normal reel.

## The one idea that makes it robust
> The avatar is animated **from the reel's own narration audio**, and that same audio
> stays as the reel's soundtrack. So the mouth is generated *from* the exact voice the
> viewer hears — **lipsync and voice can never drift.** No alignment step, no guesswork.

## Data flow
```
             existing pipeline (unchanged, CPU)
prompt ──► script ──► TTS ──► reel.mp4 (video + narration)
                                   │
              ┌────────────────────┴──────────── avatar post-process (new) ───────────┐
              │  1. extract narration.wav  ◄── from the finished reel                  │
              │  2. prep portrait          ◄── user photo / preset / AI-generated      │
              │  3. animate ──────────────────► [ GPU BOX: Wan/InfiniteTalk ] ──► head │
              │  4. bubble-composite head onto reel (keeps reel audio)                 │
              └───────────────────────────────────────────────────────────────────────┘
                                   │
                            <reel>_avatar.mp4
```
Only **step 3** needs a GPU. Everything else is CPU + ffmpeg.

## Code map
| Path | Role | Runs on |
|---|---|---|
| `avatar/engine.py` | `AvatarEngine` interface + `RemoteWanAvatarEngine` (calls GPU) + `PlaceholderAvatarEngine` (CPU fake) | main server |
| `avatar/prep.py` | photo → clean square portrait; preset library; AI-generate (Imagen) | main server |
| `avatar/compositor.py` | corner-bubble overlay (circle/rounded, accent ring, shadow) | main server |
| `avatar/reel.py` | `AvatarReelFactory` — orchestrates steps 1–4 | main server |
| `avatar_service/` | the Wan/InfiniteTalk HTTP microservice (`POST /talk`) | **GPU box** |
| `config/settings.py` | `AVATAR_*` settings | main server |
| `main.py` | `--avatar` CLI (post-processes the finished reel) | main server |
| `server.py` | `/api/upload-avatar`, `/api/avatars`, `avatar_*` fields on `/api/generate` | main server |

## The engine swap (the whole point of the abstraction)
```
# before the GPU box exists — full pipeline runs, fake talking head:
AVATAR_ENGINE=placeholder          # default

# once the GPU box is live — real lipsync, nothing else changes:
AVATAR_ENGINE=remote
AVATAR_SERVICE_URL=http://<gpu-box>:8600
```

## Usage
**CLI**
```bash
# preset avatar
python main.py --prompt "How mRNA vaccines work" --style educational --avatar maya_host
# uploaded photo, top-left rounded bubble
python main.py --prompt "..." --avatar /path/to/face.jpg --avatar-position top-left --avatar-shape rounded
# works with --from-script and --bilingual too (avatar applied to EN + HI)
```
**API**
```
POST /api/upload-avatar   (multipart image)      → {avatar_id}
GET  /api/avatars                                → {presets:[{id,name}]}
POST /api/generate  { prompt, style, avatar_id | avatar_preset,
                      avatar_position?, avatar_shape? }
```
Output: `renders/<reel>_avatar.mp4` (the job's `video` points at it automatically).

## Compositing knobs (`config/settings.py` / env)
`AVATAR_POSITION` bottom-right·bottom-left·top-right·top-left · `AVATAR_SIZE` 0.30 (÷ short edge) ·
`AVATAR_SHAPE` circle·rounded · `AVATAR_ACCENT` #d8f24e · `AVATAR_MARGIN` 0.04 ·
`AVATAR_RESOLUTION` 480 (fits 24 GB).

## GPU deployment
See `avatar_service/README.md` and `docs/GPU_SERVER_SPEC.md`. Start tier: 1× NVIDIA L4
24 GB (GCP `g2-standard-8`). Pull this repo on the GPU box, `cd avatar_service && bash setup.sh`,
start uvicorn, point the main app at it.

## Swapping the model later
Only `avatar_service/infinitetalk.py` changes (e.g. to Wan2.2-S2V or SadTalker). The
HTTP contract (`POST /talk`) and the entire main app stay identical.
