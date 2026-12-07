"""
Avatar microservice — runs ON THE GPU BOX only.

One job: photo + narration wav → lipsynced talking-head mp4. The main Dextora app
calls this over HTTP; nothing else here depends on a GPU.

    POST /talk   multipart: image=<png/jpg>, audio=<wav>, form: resolution=<int>
                 → 200 mp4 body   (the talking head)
    GET  /health → {"ok": true, "model": "...", "ready": bool}

Model is swappable via AVATAR_MODEL=musetalk (default) | infinitetalk — only this
file's import changes, the HTTP contract and the rest of the app stay the same.
MuseTalk is the default: purpose-built for photo+audio→lipsync, renders in ~1-2 min
on a 24GB L4. InfiniteTalk (Wan-based) is kept available but is a 14B video-diffusion
model that took hours per clip on the same hardware — not practical for production.

Run:  uvicorn server:app --host 0.0.0.0 --port 8600
(see setup.sh for InfiniteTalk's one-time install, README.md for the wiring)
"""
from __future__ import annotations

import logging
import os
import tempfile
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

AVATAR_MODEL = os.getenv("AVATAR_MODEL", "musetalk")
if AVATAR_MODEL == "infinitetalk":
    from infinitetalk import InfiniteTalkAnimator as Animator
else:
    from musetalk import MuseTalkAnimator as Animator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("avatar_service")

WORK = Path(os.getenv("AVATAR_WORK_DIR", "/tmp/avatar_jobs"))
WORK.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Dextora Avatar Service")
_animator: Animator | None = None


def animator() -> Animator:
    """Lazy singleton — load the model once, on first request (keeps startup fast
    and lets /health respond before weights are warm)."""
    global _animator
    if _animator is None:
        log.info("Loading avatar model (%s) …", AVATAR_MODEL)
        _animator = Animator()
        log.info("Model ready.")
    return _animator


@app.get("/health")
def health() -> JSONResponse:
    return JSONResponse({"ok": True, "model": AVATAR_MODEL, "ready": _animator is not None})


@app.post("/talk")
async def talk(
    image: UploadFile = File(...),
    audio: UploadFile = File(...),
    resolution: int = Form(480),
) -> FileResponse:
    job = WORK / uuid.uuid4().hex[:12]
    job.mkdir(parents=True, exist_ok=True)
    img_p = job / ("portrait" + (Path(image.filename or "").suffix or ".png"))
    wav_p = job / "narration.wav"
    img_p.write_bytes(await image.read())
    wav_p.write_bytes(await audio.read())
    if img_p.stat().st_size < 512 or wav_p.stat().st_size < 512:
        raise HTTPException(400, "image or audio missing/empty")

    out = job / "talking_head.mp4"
    try:
        animator().animate(img_p, wav_p, out, resolution=resolution)
    except Exception as exc:  # surface a clean error to the caller
        log.exception("render failed")
        raise HTTPException(500, f"avatar render failed: {exc}")
    if not out.exists() or out.stat().st_size < 1024:
        raise HTTPException(500, "render produced no video")
    return FileResponse(str(out), media_type="video/mp4", filename="talking_head.mp4")
