"""
Motion microservice — runs ON THE GPU BOX only. The self-hosted replacement for Veo.

One job: keyframe image + prompt → an mp4, exactly the step Veo does in
pipeline/phase3_assets.py::_fetch_veo_clip. Imagen, TTS, assembly all stay on the main app.

Model: MOTION_MODEL=h3 (default — MiniMax H3 via local ComfyUI, the open model that beats Veo)
       MOTION_MODEL=ltx (LTX-2.5 via the ltx_pipelines CLI)

    POST /i2v   multipart: image=<png/jpg> (omit → text-to-video), audio=<wav> (optional, H3 only:
                the dialogue is anchored so faces lip-sync to it), form: prompt, negative_prompt,
                seconds=8, width=1280, height=704, fps=24, seed=42, mode=quality|fast
                → 200 mp4 body, headers X-Render-Seconds / X-Motion-Model / X-Motion-Mode
    GET  /health    → {"ok", "model", "busy", "gpu"}
    GET  /selfcheck → confirms the installed ltx_pipelines CLI accepts every flag we pass
                      and that all weights are present. Run once after setup.sh.

One GPU renders one clip at a time: requests queue on a lock rather than fighting for VRAM
(two concurrent 22B renders on 40GB would OOM both).

Run:  uvicorn server:app --host 0.0.0.0 --port 8700   (see setup.sh / README.md)
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from starlette.background import BackgroundTask
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

MOTION_MODEL = os.getenv("MOTION_MODEL", "h3").lower()
if MOTION_MODEL == "ltx":
    from ltx import LTXAnimator as Animator
elif MOTION_MODEL == "flash":                     # HyperFlow H3 Flash (cheap-GPU test, docs/HYPERFLOW_HANDOFF.md)
    from flash import FlashAnimator as Animator
elif MOTION_MODEL == "pih3":                      # pi-H3 1.5, 2-step adapter (same test)
    from flash import PiH3Animator as Animator
else:
    from h3 import H3Animator as Animator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("motion_service")

WORK = Path(os.getenv("MOTION_WORK_DIR", "/tmp/motion_jobs"))
WORK.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Dextora Motion Service")
animator = Animator()
_gpu_lock = threading.Lock()


def _gpu_name() -> str:
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return "unknown"


def _warmup() -> None:
    """After a boot (a Spot preemption) the first clip paid ~5 extra minutes loading ~90 GB of H3 weights from
    disk (564 s vs 261 s measured). One tiny render as soon as the service starts loads them before any job
    arrives; it holds the GPU lock, so a job that is already waiting simply starts right after it, warm."""
    if os.getenv("MOTION_WARMUP", "true").lower() != "true" or not animator.name.startswith("minimax-h3"):
        return
    import tempfile
    from PIL import Image
    for _ in range(90):                               # ComfyUI may still be starting after the boot
        if "error" not in animator.selfcheck():
            break
        time.sleep(10)
    with _gpu_lock:
        t0 = time.time()
        d = Path(tempfile.mkdtemp(dir=WORK))
        try:
            Image.new("RGB", (512, 288), (60, 60, 60)).save(d / "warm.png")
            animator.animate(image=d / "warm.png", prompt="A plain grey wall. Static shot.", negative="",
                             dest=d / "warm.mp4", seconds=5.0, width=512, height=288, mode="fast")
            log.info("warm-up done in %.0fs (weights loaded)", time.time() - t0)
        except Exception as exc:
            log.warning("warm-up failed (%s) — the first clip will load the weights itself", exc)
        finally:
            shutil.rmtree(d, ignore_errors=True)


@app.on_event("startup")
def _start_warmup() -> None:
    threading.Thread(target=_warmup, daemon=True, name="warmup").start()


@app.get("/health")
def health() -> JSONResponse:
    return JSONResponse({"ok": True, "model": animator.name, "busy": _gpu_lock.locked(), "gpu": _gpu_name()})


@app.get("/selfcheck")
def selfcheck() -> JSONResponse:
    return JSONResponse(animator.selfcheck())


def _render(**kw) -> float:
    with _gpu_lock:                      # queue here; never two renders on the GPU at once
        t0 = time.time()
        animator.animate(**kw)
        return time.time() - t0


@app.post("/i2v")
async def i2v(
    prompt: str = Form(...),
    negative_prompt: str = Form(""),
    seconds: float = Form(8.0),
    width: int = Form(1280),
    height: int = Form(704),
    fps: float = Form(24.0),
    seed: int = Form(42),
    mode: str = Form("quality"),
    image: UploadFile | None = File(None),
    audio: UploadFile | None = File(None),
) -> FileResponse:
    if mode not in ("quality", "fast"):
        raise HTTPException(400, "mode must be quality or fast")
    job = WORK / uuid.uuid4().hex[:12]
    job.mkdir(parents=True, exist_ok=True)
    img_p = None
    if image is not None:
        img_p = job / ("start" + (Path(image.filename or "").suffix or ".png"))
        img_p.write_bytes(await image.read())
        if img_p.stat().st_size < 512:
            raise HTTPException(400, "image is empty")
    aud_p = None
    if audio is not None:
        aud_p = job / ("guide" + (Path(audio.filename or "").suffix or ".wav"))
        aud_p.write_bytes(await audio.read())
    out = job / "clip.mp4"
    try:
        secs = await run_in_threadpool(
            _render, image=img_p, prompt=prompt, negative=negative_prompt, dest=out,
            seconds=seconds, width=width, height=height, fps=fps, seed=seed, mode=mode, audio=aud_p)
    except Exception as exc:
        log.exception("render failed")
        shutil.rmtree(job, ignore_errors=True)
        raise HTTPException(500, f"motion render failed: {exc}")
    log.info("clip done: %s mode=%s %.0fs", job.name, mode, secs)
    return FileResponse(str(out), media_type="video/mp4", filename="clip.mp4", headers={
        "X-Render-Seconds": f"{secs:.1f}", "X-Motion-Model": animator.name, "X-Motion-Mode": mode},
        background=BackgroundTask(shutil.rmtree, job, ignore_errors=True))   # after the body is sent
