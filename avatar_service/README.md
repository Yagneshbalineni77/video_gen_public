# Dextora Avatar Service (GPU box)

The **only** GPU component. Turns *avatar photo + narration wav* into a lipsynced
talking-head mp4 with **InfiniteTalk** (Wan-based, open-source, free — you pay only
for GPU hours). The main app calls it over HTTP and composites the result as a
corner bubble on the reel.

```
main app (CPU)  ──POST /talk (image+audio)──►  this service (GPU)  ──mp4──►  main app
```

## Hardware
See `../output/GPU_SERVER_SPEC.md`. Start tier: **1× NVIDIA L4 24 GB** (GCP
`g2-standard-8`, 200 GB SSD, Ubuntu 22.04, CUDA 12.x).

## Deploy
```bash
cd avatar_service
bash setup.sh          # clones InfiniteTalk, installs torch cu121, pulls ~60 GB weights
# then (setup.sh prints the exact exports):
source /opt/dextora-avatar/venv/bin/activate
export INFINITETALK_DIR=/opt/InfiniteTalk
export WAN_CKPT_DIR=/opt/dextora-avatar/weights/Wan2.1-I2V-14B-480P
export WAV2VEC_DIR=/opt/dextora-avatar/weights/chinese-wav2vec2-base
export INFT_WEIGHTS_DIR=/opt/dextora-avatar/weights/InfiniteTalk/single/infinitetalk.safetensors
export INFT_PYTHON=/opt/dextora-avatar/venv/bin/python
uvicorn server:app --host 0.0.0.0 --port 8600
```

## Point the main app at it
On the main (CPU) server's `.env`:
```
AVATAR_ENGINE=remote
AVATAR_SERVICE_URL=http://<gpu-box-ip>:8600     # or an SSH tunnel
```
That single switch swaps the CPU placeholder for the real GPU lipsync — the rest of
the pipeline is identical.

## Contract
| | |
|---|---|
| `POST /talk` | multipart `image` (png/jpg) + `audio` (wav), form `resolution` (480/720) → `200` mp4 |
| `GET /health` | `{"ok": true, "model": "infinitetalk", "ready": bool}` |

## Notes
- **480p is intentional** — the avatar is a small bubble, so 480p is plenty and fits
  24 GB comfortably (~200 s/clip on an L4/4090). Bump `resolution=720` only if you
  ever go full-frame; that wants ~40 GB+.
- Model is a lazy singleton (loads on first `/talk`, stays warm).
- To swap models later (e.g. Wan2.2-S2V, SadTalker), only `infinitetalk.py` changes —
  the HTTP contract and the whole main app stay the same.
- Keep the box **private** (SSH / internal IP). Spin it up per-batch and stop it when
  idle to keep GPU cost near zero.
