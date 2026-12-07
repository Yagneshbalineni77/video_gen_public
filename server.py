"""
Product API server — backend for the web UI.

Exposes the single-video pipeline (prompt + style → downloadable mp4) over HTTP
with live progress, and serves the React frontend.

Run:
  uvicorn server:app --reload --port 8000
  # then open http://localhost:8000

Endpoints:
  GET  /                      → React frontend
  GET  /api/styles            → available visual styles
  POST /api/generate          → {prompt, style} → {job_id}
  GET  /api/jobs/{id}         → live status/progress
  GET  /api/jobs/{id}/video   → the finished mp4 (inline/stream)
  GET  /api/jobs/{id}/download→ the finished mp4 (attachment)
  POST /api/whiteboard/animate→ upload images (+ optional audio) → whiteboard mp4
"""
from __future__ import annotations
from datetime import datetime, UTC
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
import logging
from pathlib import Path
import socket
import time

log = logging.getLogger("dextora")


import jobs                                   # the Postgres registry

from fastapi import BackgroundTasks, Body, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
load_dotenv()
import auth
from config import settings
import pika
ROOT = Path(__file__).parent
RUNS = ROOT / "output" / "runs"


Scene = None
render_video = None
_whiteboard_err = None
try:
    from whiteboard_animator import Scene, render_video
except Exception as _w_err:
    _whiteboard_err = str(_w_err)
    logging.getLogger("dextora").warning("whiteboard_animator import: %s", _w_err)


FRONTEND = ROOT / "frontend"
PYTHON = sys.executable
# credentials = pika.PlainCredentials(
#     "dextora",
#     "shivam@321"
# )
RABBIT_HOST = os.getenv("RABBIT_HOST", "localhost")
RABBIT_PORT = int(os.getenv("RABBIT_PORT", "5672"))
RABBIT_USER = os.getenv("RABBIT_USER", "guest")
RABBIT_PASS = os.getenv("RABBIT_PASS", "guest")
QUEUE_NAME  = os.getenv("RABBIT_QUEUE", "dextora")

def _rabbit_connection(max_retries: int = 20, delay: float = 2.0) -> pika.BlockingConnection:
    for attempt in range(1, max_retries + 1):
        try:
            return pika.BlockingConnection(pika.ConnectionParameters(
                host=RABBIT_HOST, port=RABBIT_PORT,
                credentials=pika.PlainCredentials(RABBIT_USER, RABBIT_PASS),
                heartbeat=600, blocked_connection_timeout=300,
                connection_attempts=3, retry_delay=2,
            ))
        except (pika.exceptions.AMQPConnectionError, Exception) as exc:
            if attempt == max_retries:
                raise
            logging.getLogger("dextora").warning(
                "RabbitMQ connection attempt %d/%d failed (%s). Retrying in %.1fs...",
                attempt, max_retries, exc, delay
            )
            time.sleep(delay)

connection = _rabbit_connection()
channel = connection.channel()
channel.queue_declare(queue = QUEUE_NAME , durable = True)

# Friendly styles surfaced to the UI (key must match main.py STYLE_MAP)
STYLES = [
    {"key": "educational",    "label": "Educational",    "desc": "Clean 3D textbook diagrams", "emoji": "🔬"},
    {"key": "ghibli",         "label": "Ghibli",         "desc": "Hand-painted Studio-Ghibli anime", "emoji": "🌸"},
    {"key": "realistic",      "label": "Realistic",      "desc": "Photoreal, shallow depth of field", "emoji": "🎬"},
    {"key": "documentary",    "label": "Documentary",    "desc": "Warm 35mm film look", "emoji": "📽️"},
    {"key": "dark_cinematic", "label": "Dark Cinematic", "desc": "Moody teal-orange film", "emoji": "🌑"},
    {"key": "thriller",       "label": "Thriller",       "desc": "Cold, clinical, tense", "emoji": "🕵️"},
    {"key": "motion_graphics","label": "Motion Graphics","desc": "Paper-collage editorial stop-motion", "emoji": "✂️"},
    {"key": "neon_cyber",     "label": "Neon Cyber",     "desc": "Futuristic neon glow, HUD, dark", "emoji": "🌐"},
    {"key": "vintage_print",  "label": "Vintage Print",  "desc": "Retro risograph halftone poster", "emoji": "🗞️"},
    {"key": "bold_minimal",   "label": "Bold Minimal",   "desc": "Clean flat-design corporate", "emoji": "◻️"},
    # SUBJECTS — the panel could only pick the 10 generic looks above, so the whole subject system
    # (domain gate + deterministic renderers: molecules, maps, curves, timelines) was unreachable
    # from the UI. These route through main.py --subject, which sets the right style AND fires the
    # renderers. key must match a subjects/ module name/alias.
    {"key": "physics",    "label": "Physics",    "desc": "3Blue1Brown motion, real diagrams (fbd, graphs, projectiles)", "emoji": "🧲"},
    {"key": "chemistry",  "label": "Chemistry",  "desc": "Cinematic reactions + real molecules & equations (RDKit)", "emoji": "⚗️"},
    {"key": "maths",      "label": "Maths",      "desc": "Graphs, geometry, worked solutions — exact, never garbled", "emoji": "📐"},
    {"key": "biology",    "label": "Biology",    "desc": "Organic cellular animation, real depth", "emoji": "🧬"},
    {"key": "geography",  "label": "Geography",  "desc": "Real India map, monsoon, rivers, Earth layers", "emoji": "🗺️"},
    {"key": "history",    "label": "History",    "desc": "Time-proportional timelines + cinematic footage", "emoji": "📜"},
    {"key": "economics",  "label": "Economics",  "desc": "Supply/demand, elasticity curves", "emoji": "📈"},
    {"key": "ethics",     "label": "UPSC Ethics","desc": "Mature editorial illustration (GS4)", "emoji": "⚖️"},
]
VALID_STYLE_KEYS = {s["key"] for s in STYLES}
# Which of the panel styles are actually SUBJECTS (route via --subject, not --style).
try:
    import subjects as _subjmod
    _SUBJECT_KEYS = set(_subjmod.names())
except Exception:
    _SUBJECT_KEYS = {"physics", "chemistry", "maths", "mathematics", "biology",
                     "geography", "history", "economics", "ethics"}

# Narration language/accent options surfaced to the UI (keys match main.py --lang)
LANGUAGES = [
    {"key": "indian_english",   "label": "Indian English",   "emoji": "🇮🇳"},
    {"key": "hinglish",         "label": "Hinglish",         "emoji": "🗣️"},
    {"key": "hindi",            "label": "Hindi",            "emoji": "🪔"},
    {"key": "british_english",  "label": "British English",  "emoji": "🇬🇧"},
    {"key": "american_english", "label": "American English", "emoji": "🇺🇸"},
]
VALID_LANG_KEYS = {l["key"] for l in LANGUAGES}

app = FastAPI(title="Dextora Creator")
auth.init_db()

# Log the build marker on boot so `docker logs` confirms which build is running.
try:
    _build = (Path(__file__).parent / "VERSION").read_text(encoding="utf-8").splitlines()[0]
    logging.getLogger("dextora").warning("BUILD ▶ %s", _build)
except Exception:
    pass

# ── authentication ───────────────────────────────────────────────────────────
_bearer = HTTPBearer(auto_error=True)


def current_user(creds: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    """Resolve the logged-in user from the Bearer JWT, or 401."""
    payload = auth.decode_token(creds.credentials)
    if not payload:
        raise HTTPException(401, "invalid or expired token")
    user = auth.get_user_by_id(payload.get("sub"))
    if not user:
        raise HTTPException(401, "user no longer exists")
    return user


class RegisterReq(BaseModel):
    email: str
    password: str
    invite_code: str


class LoginReq(BaseModel):
    email: str
    password: str


@app.post("/api/auth/register")
def register(req: RegisterReq) -> JSONResponse:
    if req.invite_code.strip() != auth.INVITE_CODE:
        raise HTTPException(403, "invalid invite code")
    try:
        user = auth.create_user(req.email, req.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return JSONResponse({"token": auth.make_token(user), "user": {"email": user["email"], "role": user["role"]}})


@app.post("/api/auth/login")
def login(req: LoginReq) -> JSONResponse:
    user = auth.authenticate(req.email, req.password)
    if not user:
        raise HTTPException(401, "wrong email or password")
    return JSONResponse({"token": auth.make_token(user), "user": {"email": user["email"], "role": user["role"]}})


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)) -> JSONResponse:
    return JSONResponse({"email": user["email"], "role": user["role"]})

# ── concurrency tuning ───────────────────────────────────────────────────────
# MAX_CONCURRENT caps how many pipelines run at once. Default 10 — the validated
# clean ceiling on an AI-Studio key (the box has ample headroom; the API quota is
# the limit). The queue holds any overflow.
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT_JOBS", "10"))
SMOKE_TEST = os.getenv("SMOKE_TEST", "").lower() in ("1", "true", "yes")

# Total concurrent Veo/Imagen calls across ALL jobs ≈ MAX_CONCURRENT × per-job
# VEO_CONCURRENCY. We keep that total near a known-clean target (~20 was 0-rate-limit
# in testing) by auto-deriving per-job concurrency from the job cap. Smaller job-cap
# → more workers each; larger cap → fewer, so the API is never flooded.
TARGET_TOTAL_VEO = int(os.getenv("TARGET_TOTAL_VEO", "20"))
PER_JOB_VEO = max(1, min(4, TARGET_TOTAL_VEO // max(1, MAX_CONCURRENT)))


_lock = threading.Lock()          # still guards non-job shared state

jobs.init_db()
try:
    interrupted = jobs.sweep_stale()
    if interrupted:
        log.info(
            "Marked %d stale running jobs as interrupted",
            interrupted,
        )
except Exception:
    log.exception("Failed to sweep stale jobs")

# veo = Google Veo · minimax = MiniMax H3 on our own GPU (motion_service/; same pipeline, only the image→video
# step changes) · hyperframe · whiteboard
VALID_RENDERERS = {"veo", "minimax", "hyperframe", "whiteboard"}
# compute="cpu": the canvas lesson engine (python -m dextora_studio) — Hinglish narration, drawn on the CPU
CPU_SUBJECTS = {
    "maths": "Maths", "physics": "Physics", "chemistry": "Chemistry",
    "history": "UPSC · History", "art_culture": "UPSC · Art & Culture", "society": "UPSC · Society",
    "geography": "UPSC · Geography", "polity": "UPSC · Polity", "governance": "UPSC · Governance",
    "international_relations": "UPSC · International Relations", "economy": "UPSC · Economy",
    "environment": "UPSC · Environment", "science_tech": "UPSC · Science & Tech", "security": "UPSC · Security",
    "disaster_management": "UPSC · Disaster Management", "ethics": "UPSC · Ethics",
    "current_affairs": "UPSC · Current Affairs",
}
class GenerateReq(BaseModel):
    prompt: str
    style: str = "educational"
    lang: str = "indian_english"
    bilingual: bool = False
    renderer: str = "veo"
    face_id: str = ""    # presenter-collage: id from POST /api/upload-face
    voice: str = ""      # optional TTS voice override (e.g. Aoede for a woman)
    avatar_id: str = ""      # talking-avatar: id from POST /api/upload-avatar
    avatar_preset: str = ""  # talking-avatar: preset id from GET /api/avatars
    avatar_position: str = ""  # bottom-right|bottom-left|top-right|top-left
    avatar_shape: str = ""  # circle|rounded
    avatar_mode: str = ""   # "teacher" = AI-teacher vertical reel (Dextora Cut); "" / "bubble" = corner bubble
    consent: bool = False   # teacher mode with an UPLOADED photo: the person agreed to be animated
    compute: str = "gpu"    # "gpu" = the motion pipeline (renderer: veo / minimax / hyperframe / whiteboard);
                            # "cpu" = the canvas lesson engine (dextora_studio): no GPU, ~₹25-50 per minute
    subject: str = ""       # compute="cpu": the lesson subject (see GET /api/cpu-subjects)




FACES = ROOT / "output" / "uploaded_faces"
AVATARS = ROOT / "output" / "uploaded_avatars"


@app.post("/api/upload-avatar")
async def upload_avatar(files: list[UploadFile] = File(...), user: dict = Depends(current_user)) -> JSONResponse:
    """Store one avatar photo → returns avatar_id to pass to /api/generate for
    'talking avatar' mode (a lipsynced presenter bubble driven by the narration)."""
    avatar_id = uuid.uuid4().hex[:12]
    dest = AVATARS / avatar_id
    dest.mkdir(parents=True, exist_ok=True)
    saved = 0
    for f in files[:1]:
        ext = (os.path.splitext(f.filename or "")[1] or ".jpg").lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        data = await f.read()
        if not data:
            continue
        (dest / f"avatar{ext}").write_bytes(data)
        saved += 1
    if not saved:
        raise HTTPException(400, "no valid image uploaded")
    return JSONResponse({"avatar_id": avatar_id})


TEACHERS = ROOT / "assets" / "presenters"


def _teacher_presets() -> dict:
    try:
        return json.loads((TEACHERS / "presets.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


@app.get("/api/avatars")
def list_avatars(user: dict = Depends(current_user)) -> JSONResponse:
    """Preset avatar library the user can pick from (drop faces into assets/avatars/), plus the
    AI-teacher presenters for Dextora Cut (assets/presenters/presets.json — each with its voices)."""
    from avatar.prep import list_presets
    return JSONResponse({
        "presets": [{"id": p["id"], "name": p["name"], "thumb": f"/assets/avatars/{Path(p['path']).name}"}
                    for p in list_presets()],
        "teachers": [{"id": k, "name": v["name"], "gender": v["gender"], "voices": v["voices"],
                      "thumb": f"/assets/presenters/{v['file']}"} for k, v in _teacher_presets().items()],
    })


@app.post("/api/upload-face")
async def upload_face(files: list[UploadFile] = File(...), user: dict = Depends(current_user)) -> JSONResponse:
    """Store up to 3 presenter face photos and return a face_id to pass to /api/generate.
    Enables 'presenter collage' mode (Veo 3.1 keeps this person across the video)."""
    face_id = uuid.uuid4().hex[:12]
    dest = FACES / face_id
    dest.mkdir(parents=True, exist_ok=True)
    saved = 0
    for i, f in enumerate(files[:3]):
        ext = (os.path.splitext(f.filename or "")[1] or ".jpg").lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        data = await f.read()
        if not data:
            continue
        (dest / f"{i+1}_face{ext}").write_bytes(data)
        saved += 1
    if not saved:
        raise HTTPException(400, "no valid image uploaded")
    return JSONResponse({"face_id": face_id, "count": saved})


PHOTOS = ROOT / "output" / "listing_photos"


@app.post("/api/upload-photos")
async def upload_photos(files: list[UploadFile] = File(...), user: dict = Depends(current_user)) -> JSONResponse:
    """Store real-estate listing photos (up to 30) → returns photos_id for /api/walkthrough."""
    photos_id = uuid.uuid4().hex[:12]
    dest = PHOTOS / photos_id
    dest.mkdir(parents=True, exist_ok=True)
    saved = 0
    for i, f in enumerate(files[:30]):
        ext = (os.path.splitext(f.filename or "")[1] or ".jpg").lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        data = await f.read()
        if not data:
            continue
        (dest / f"{i+1:02d}{ext}").write_bytes(data)
        saved += 1
    if not saved:
        raise HTTPException(400, "no valid image uploaded")
    return JSONResponse({"photos_id": photos_id, "count": saved})


class WalkthroughReq(BaseModel):
    photos_id: str
    address: str = ""
    price: str = ""
    specs: str = ""
    agent: str = ""


@app.post("/api/walkthrough")
def gen_walkthrough(req: WalkthroughReq, user: dict = Depends(current_user)) -> JSONResponse:
    """Create a Property Walkthrough job from uploaded listing photos."""
    
    if req.renderer not in VALID_RENDERERS:
       raise HTTPException(
        400,
        f"unknown renderer '{req.renderer}'. "
        f"Expected one of: {sorted(VALID_RENDERERS)}"
    )
    wt = req.model_dump()
    job_id = uuid.uuid4().hex
    label = req.address or "Property walkthrough"
    jobs.create({
        "id": job_id, "status": "queued", "prompt": label, "style": "walkthrough",
        "lang": "", "bilingual": False, "walkthrough": wt,
        "user": user["email"], "renderer": req.renderer
    })
    channel.basic_publish(exchange = "" , routing_key = "dextora" , body = 
       json.dumps({
        "job_id": job_id,
        "prompt": label,
        "style": "walkthrough",
        "lang": "",
        "bilingual": False,
        "walkthrough": wt,
        "renderer": req.renderer,
    }),  
    properties=pika.BasicProperties(
        delivery_mode=pika.DeliveryMode.Persistent
    ))
    return JSONResponse({"job_id": job_id})


# ── Whiteboard Animator API ───────────────────────────────────────────────────
@app.post("/api/whiteboard/animate")
async def animate_whiteboard(
    background_tasks: BackgroundTasks,
    image: list[UploadFile] | None = File(None, description="List of images to animate (max 10)"),
    audio: list[UploadFile] | None = File(None, description="Optional audio clips matching the images"),
    prompt: str | None = Form(None, description="Prompt to generate whiteboard animation using Gemini"),
    duration: float = Form(8.0, description="Duration per scene in seconds if no audio provided"),
    quality: str = Form("medium", description="Render quality: low | medium | high"),
):
    """Render a sequence of images or prompt into a hand-drawn whiteboard animation MP4."""
    global Scene, render_video
    if Scene is None or render_video is None:
        try:
            from whiteboard_animator import Scene as _Scene, render_video as _render_video
            Scene = _Scene
            render_video = _render_video
        except Exception as _import_err:
            raise HTTPException(
                status_code=500,
                detail=f"whiteboard_animator dependencies missing: {_import_err}. Please ensure opencv-python-headless, onnxruntime, scikit-image, and scipy are installed."
            )

    tmp_dir = tempfile.mkdtemp(prefix="whiteboard_")
    tmp_path = Path(tmp_dir)

    try:
        has_real_images = image and any(getattr(img, "filename", None) for img in image)

        if prompt and prompt.strip() and not has_real_images:
            from pipeline.whiteboard_pipeline import generate_whiteboard_video
            output_mp4 = generate_whiteboard_video(
                prompt=prompt.strip(),
                run_dir=tmp_path,
                settings_obj=settings,
                quality=quality,
            )
        else:
            if not image or not has_real_images:
                raise HTTPException(
                    status_code=400,
                    detail="Please provide either a prompt to generate whiteboard animation, or upload images.",
                )
            if len(image) > 10:
                raise HTTPException(
                    status_code=413,
                    detail="Maximum 10 images are allowed",
                )

            # 1. Save uploaded images
            image_paths = []
            for index, img in enumerate(image):
                if not img.filename:
                    continue
                filename = img.filename or f"image_{index}.png"
                image_path = tmp_path / f"image_{index}_{filename}"
                with open(image_path, "wb") as f:
                    shutil.copyfileobj(img.file, f)
                image_paths.append(image_path)

            # 2. Save uploaded audio files (if provided)
            audio_paths = []
            if audio:
                for ind, au in enumerate(audio):
                    if not au or not au.filename:
                        continue
                    audio_path = tmp_path / f"audio_{ind}_{au.filename}"
                    with open(audio_path, "wb") as f:
                        shutil.copyfileobj(au.file, f)
                    audio_paths.append(audio_path)

            # 3. Build scenes
            scenes = []
            for ind, path in enumerate(image_paths):
                audio_path = audio_paths[ind] if ind < len(audio_paths) else None
                scenes.append(Scene(
                    image=str(path),
                    audio=str(audio_path) if audio_path else None,
                    duration=duration,
                ))

            # 4. Render output MP4
            output_mp4 = tmp_path / "output.mp4"
            render_video(
                scenes,
                str(output_mp4),
                quality=quality,
            )

        # 5. Clean up temporary directory after streaming
        background_tasks.add_task(
            shutil.rmtree,
            tmp_dir,
            ignore_errors=True,
        )

        return FileResponse(
            path=str(output_mp4),
            media_type="video/mp4",
            filename="whiteboard_animation.mp4",
            background=background_tasks,
        )

    except HTTPException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=500,
            detail=str(e),
        )


def _slug(prompt: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", prompt.lower()).strip("_")[:40] or "video"
def _teacher_cut(connection, job_id: str, run_dir: Path, log_path: Path, env: dict, lesson: str) -> None:
    """Dextora Cut on the finished lesson: the AI teacher (preset or the user's consented photo), lip-synced
    on the motion GPU, edited into a vertical reel. The 16:9 lesson stays available as the second track."""
    rec = jobs.get(job_id) or {}
    out = run_dir / "cut"
    cmd = [PYTHON, "-m", "dextora_cut", str(run_dir), "--out", str(out)]
    if rec.get("avatar_id"):
        folder = AVATARS / rec["avatar_id"]
        photo = next((p for p in sorted(folder.iterdir())
                      if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")), None) if folder.exists() else None
        cmd += ["--photo", str(photo), "--consent"] if photo and rec.get("consent") else []
    else:
        cmd += ["--presenter", rec.get("avatar_preset", "")]
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write("\n[teacher] Dextora Cut: AI teacher vertical reel\n"); fh.flush()
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=fh, stderr=subprocess.STDOUT)
        jobs.update(job_id, pid=proc.pid)
        while proc.poll() is None:
            connection.process_data_events(time_limit=1)          # keep RabbitMQ alive during the GPU work
            if jobs.heartbeat(job_id) == "cancelled":
                try:
                    proc.terminate()
                except Exception:
                    pass
        if (jobs.get(job_id) or {}).get("status") == "cancelled":
            jobs.update(job_id, pid=None)
            return
        cut = out / "dextora_cut.mp4"
        if proc.returncode == 0 and cut.exists():
            jobs.update(job_id, status="done", video=str(cut), video_hi=lesson, stage="", pid=None, error=None)
        else:   # the lesson itself is fine — deliver it, and say why the teacher is missing
            jobs.update(job_id, status="done", video=lesson, stage="", pid=None,
                        error=f"AI teacher step failed (exit {proc.returncode}); delivered the lesson video")
    except Exception as exc:  # pragma: no cover
        jobs.update(job_id, status="done", video=lesson, stage="", pid=None, error=f"AI teacher step failed: {exc}")


def _execute(connection , job_id: str, prompt: str, style: str, lang: str, bilingual: bool = False,
             face_id: str = "", voice: str = "", walkthrough: dict | None = None,
             avatar_id: str = "", avatar_preset: str = "",
             avatar_position: str = "", avatar_shape: str = "",  renderer: str = "veo",
             compute: str = "gpu", subject: str = "") -> None:
    """Actually run one pipeline (or a cheap fake in SMOKE_TEST mode)."""
    # job = _jobs[job_id]
    
    run_id =  f"job_{job_id}"
    run_dir = settings.run_dir1(run_id)
    
    # with _lock:
    #     job["run_dir"] = str(run_dir)
    #     job["status"] = "running"
    # _save_jobs()
    # run_dir = settings.run_dir1(f"job_{job_id}")
    log_path = run_dir / "run.log"
    jobs.update(job_id, status="running", run_dir=str(run_dir),
                host=socket.gethostname(), error=None)
    teacher = (jobs.get(job_id) or {}).get("avatar_mode") == "teacher"

    log_path = run_dir / "run.log"
    
    env = {**os.environ, "PYTHONUTF8": "1", "VEO_CONCURRENCY": str(PER_JOB_VEO)}

    if SMOKE_TEST:
        # Fake a job: sleep to simulate work, emit a tiny valid mp4. Lets us load-test
        # the queue/cap/status machinery WITHOUT spending Veo quota.
        final = run_dir / "renders" / "final_render.mp4"
        cmd = ["bash", "-c",
               f"echo 'SMOKE: Phase 3 – generating assets for 4 scenes' > '{log_path}'; "
               f"sleep 6; "
               f"ffmpeg -y -loglevel error -f lavfi -i testsrc=duration=2:size=640x360:rate=12 "
               f"-pix_fmt yuv420p '{final}'; echo 'VIDEO_READY' >> '{log_path}'"]
    elif compute == "cpu":
        # the canvas lesson engine: plan → Hinglish voice → recipe scenes → frame-by-frame review → render
        cmd = [PYTHON, "-m", "dextora_studio", "--topic", prompt, "--subject", subject,
               "--out", str(run_dir.relative_to(ROOT))]
        env["STUDIO_ROUNDS"] = os.getenv("STUDIO_ROUNDS", "4")
    elif walkthrough:
        photos_dir = PHOTOS / walkthrough.get("photos_id", "")
        cmd = [PYTHON, str(ROOT / "main.py"),
               "--walkthrough", str(photos_dir),
               "--output-dir", str(run_dir.relative_to(ROOT))]
        for flag, key in (("--address", "address"), ("--price", "price"),
                          ("--specs", "specs"), ("--agent", "agent")):
            if walkthrough.get(key):
                cmd += [flag, walkthrough[key]]
    else:
        # A subject pick (physics/chemistry/geography/…) goes through --subject so main.py sets the
        # right style AND fires the deterministic renderers + domain gate. A generic look
        # (educational/ghibli/…) goes through --style as before.
        if style in _SUBJECT_KEYS:
            cmd = [PYTHON, str(ROOT / "main.py"),
                   "--prompt", prompt, "--subject", style, "--lang", lang, "--renderer", renderer,
                   "--output-dir", str(run_dir.relative_to(ROOT)), "--job-id", job_id]
        else:
            cmd = [PYTHON, str(ROOT / "main.py"),
                   "--prompt", prompt, "--style", style, "--lang", lang, "--renderer", renderer,
                   "--output-dir", str(run_dir.relative_to(ROOT)), "--job-id", job_id]
        if bilingual:
            cmd.append("--bilingual")
        if face_id:
            face_dir = FACES / face_id
            if face_dir.exists():
                cmd += ["--face", str(face_dir)]
        if voice:
            cmd += ["--voice", voice]
        # talking-avatar: uploaded photo (avatar_id) OR a preset id
        avatar_spec = ""
        if teacher:
            pass                           # the AI teacher is made AFTER the lesson (Dextora Cut, below)
        elif avatar_id and (AVATARS / avatar_id).exists():
            avatar_spec = str(AVATARS / avatar_id)
        elif avatar_preset:
            avatar_spec = avatar_preset
        if avatar_spec:
            cmd += ["--avatar", avatar_spec]
            if avatar_position:
                cmd += ["--avatar-position", avatar_position]
            if avatar_shape:
                cmd += ["--avatar-shape", avatar_shape]

 
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                env=env,
                stdout=fh,
                stderr=subprocess.STDOUT,
            )
           # Store subprocess PID in PostgreSQL.
        jobs.update(job_id, pid=proc.pid)
        while proc.poll() is None:
            # Keep RabbitMQ connection alive.
            connection.process_data_events(time_limit=1)

            # Check whether API cancelled the job.
            status = jobs.heartbeat(job_id)

            if status == "cancelled":
                try:
                    proc.terminate()
                except Exception:
                    pass

        # Read the latest state from PostgreSQL.
        job = jobs.get(job_id)

        if not job:
            log.error("Job %s disappeared from PostgreSQL", job_id)
            return

        # User cancelled while process was running.
        if job.get("status") == "cancelled":
            jobs.update(job_id, pid=None)
            return

        # ---------------------------------------------------------
        # Walkthrough
        # ---------------------------------------------------------
        if walkthrough:
            final = run_dir / "renders" / "walkthrough.mp4"
            social = run_dir / "renders" / "walkthrough_9x16.mp4"

            if proc.returncode == 0 and final.exists():
                updates = {
                    "status": "done",
                    "video": str(final),
                    "pid": None,
                    "error": None,
                }

                if social.exists():
                    updates["video_hi"] = str(social)

                jobs.update(job_id, **updates)

            else:
                jobs.update(
                    job_id,
                    status="error",
                    error=f"walkthrough exited {proc.returncode}",
                    pid=None,
                )

        # ---------------------------------------------------------
        # CPU (canvas lesson)
        # ---------------------------------------------------------
        elif compute == "cpu":
            final = run_dir / f"{run_dir.name}.mp4"
            if proc.returncode == 0 and final.exists():
                review = run_dir / "NEEDS_REVIEW.md"
                jobs.update(job_id, status="done", video=str(final), pid=None,
                            error=("The automatic review left open issues — see NEEDS_REVIEW.md in the run folder"
                                   if review.exists() else None))
            else:
                jobs.update(job_id, status="error", error=f"canvas lesson exited {proc.returncode}", pid=None)

        # ---------------------------------------------------------
        # Bilingual
        # ---------------------------------------------------------
        elif bilingual:
            final_en = run_dir / "renders" / "final_render_en.mp4"
            final_hi = run_dir / "renders" / "final_render_hi.mp4"

            if proc.returncode == 0 and final_en.exists():
                updates = {
                    "status": "done",
                    "video": str(final_en),
                    "video_en": str(final_en),
                    "pid": None,
                    "error": None,
                }

                if final_hi.exists():
                    updates["video_hi"] = str(final_hi)

                # Prefer talking-avatar bilingual renders.
                av_en = run_dir / "renders" / "final_render_en_avatar.mp4"
                av_hi = run_dir / "renders" / "final_render_hi_avatar.mp4"

                if av_en.exists():
                    updates["video"] = str(av_en)
                    updates["video_en"] = str(av_en)

                if av_hi.exists():
                    updates["video_hi"] = str(av_hi)

                jobs.update(job_id, **updates)

            else:
                jobs.update(
                    job_id,
                    status="error",
                    error=f"pipeline exited {proc.returncode}",
                    pid=None,
                )

    # ---------------------------------------------------------
        # Normal video
        # ---------------------------------------------------------
        else:
            final = run_dir / "renders" / "final_render.mp4"

            if proc.returncode == 0 and final.exists():
                video = final

                # Prefer talking-avatar render when available.
                av = run_dir / "renders" / "final_render_avatar.mp4"
                if av.exists():
                    video = av

                if teacher:                # the lesson is done; the AI teacher reel is made next
                    jobs.update(job_id, video=str(video), stage="teacher", pid=None, error=None)
                    _teacher_cut(connection, job_id, run_dir, log_path, env, str(video))
                else:
                    jobs.update(
                        job_id,
                        status="done",
                        video=str(video),
                        pid=None,
                        error=None,
                    )

            else:
                jobs.update(
                    job_id,
                    status="error",
                    error=f"pipeline exited {proc.returncode}",
                    pid=None,
                )

    except Exception as exc:
        log.exception("Job %s failed", job_id)

        jobs.update(
            job_id,
            status="error",
        error=str(exc),
        pid=None,
    )
def worker_callback(ch, method, properties, body):
    job = json.loads(body)

    try:
        job_id = job["job_id"]

        # print(f"Processing job: {job_id}")
        print(
        f"PROCESSING job={job_id}, "
        f"delivery_tag={method.delivery_tag}, "
        f"redelivered={method.redelivered}"
    )

        _execute(
            ch.connection,
            job_id,
            job["prompt"],
            job["style"],
            job.get("lang", "indian_english"),
            bilingual=job.get("bilingual", False),
            face_id=job.get("face_id", ""),
            voice=job.get("voice", ""),
            walkthrough=job.get("walkthrough"),
            avatar_id=job.get("avatar_id", ""),
            avatar_preset=job.get("avatar_preset", ""),
            avatar_position=job.get("avatar_position", ""),
            avatar_shape=job.get("avatar_shape", ""),
            renderer=job.get("renderer", "veo"),
            compute=job.get("compute", "gpu"),
            subject=job.get("subject", ""),
        )
        print(f"EXECUTE FINISHED job={job_id}, "
            f"returning to RabbitMQ, "
            f"channel_open={ch.is_open}"
        )
        


        ch.basic_ack(delivery_tag=method.delivery_tag)

    except Exception as exc:
        print(f"Worker failed for job {job.get('job_id', 'unknown')}: {exc}")

        ch.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=False
        )    
def start_worker():
 

    connection = _rabbit_connection()

    channel = connection.channel()

    # Create queue if it doesn't exist
    channel.queue_declare(
        queue=QUEUE_NAME,
        durable=True
    )

    # Give only one heavy video job to this worker
    channel.basic_qos(
        prefetch_count=1
    )

    # Start consuming
    channel.basic_consume(
        queue=QUEUE_NAME,
        on_message_callback=worker_callback,
        auto_ack=False
    )

    print("Worker started...")
    print(f"Waiting for jobs from '{QUEUE_NAME}'")

    channel.start_consuming()


if __name__ == "__main__":
    start_worker()

def _queue_position(job_id: str) -> int:
    """1-based position among jobs still waiting (0 if not queued)."""
    return jobs.queue_position(job_id)

def _studio_progress(run_dir: str) -> dict:
    """Progress of a canvas lesson (compute=cpu), read from the files it has written so far."""
    d = Path(run_dir) if run_dir else None
    if not d or not d.exists():
        return {"phase": "Starting", "percent": 2, "scenes_done": 0, "scenes_total": 0, "tail": ""}
    rounds = len(list(d.glob("qa_v*.json")))
    steps = [((d / f"{d.name}.mp4").exists(), "Final render", 96),
             (rounds > 0, f"Frame-by-frame review · round {rounds}", min(88, 55 + 12 * rounds)),
             ((d / "spec_v0.json").exists(), "Drawing the scenes", 45),
             ((d / "project" / "voice" / "timeline.json").exists(), "Voice ready", 30),
             ((d / "plan.json").exists(), "Script written and fact-checked · voicing", 15)]
    for ok, phase, pct in steps:
        if ok:
            return {"phase": phase, "percent": pct, "scenes_done": 0, "scenes_total": 0, "tail": ""}
    return {"phase": "Writing the script", "percent": 5, "scenes_done": 0, "scenes_total": 0, "tail": ""}


def _progress_from_log(run_dir: str) -> dict:
    """Derive phase + scene progress + percent from the subprocess log."""
    log = Path(run_dir) / "run.log"
    if not log.exists():
        return {"phase": "starting", "percent": 2, "scenes_done": 0, "scenes_total": 0, "tail": ""}
    text = log.read_text(encoding="utf-8", errors="replace")

    phase, percent = "starting", 3
    scenes_total = scenes_done = 0

    m = re.search(r"generating assets for (\d+) scenes", text)
    if m:
        scenes_total = int(m.group(1))
    keyframes_done = len(re.findall(r"\[visual/dextora\] scene \d+ ->", text))
    veo_done = len(re.findall(r"\[dextora\] scene \d+ clip 0 done", text))
    anim_done = len(re.findall(r"\[animator\] scene \d+ ->", text))
    wb_done = len(re.findall(r"\[whiteboard\] scene \d+ -> image generated", text))
    scenes_done = max(keyframes_done, veo_done) + anim_done + wb_done
    fast_mode = "FAST MODE (SKIP_VEO)" in text

    if "Phase 2 – generating script" in text:
        phase, percent = "Writing script", 8
    if re.search(r"Phase 2 done", text):
        phase, percent = "Script ready", 12
    if "Phase 3 – generating assets" in text:
        phase = "Generating visuals"
        if not scenes_total:
            percent = 15
        elif wb_done:
            done = min(wb_done, scenes_total)
            percent = 15 + int(65 * done / scenes_total)
        elif fast_mode:
            # keyframes ARE the whole visual stage → advance 15→80 as they complete
            done = min(keyframes_done + anim_done, scenes_total)
            percent = 15 + int(65 * done / scenes_total)
        else:
            # full Veo: Pass-1 keyframes → 15..45, Pass-2 clips → 45..80 (so it never
            # sits frozen at 15 through the keyframe pass)
            kf = min(keyframes_done, scenes_total)
            vd = min(veo_done + anim_done, scenes_total)
            percent = 15 + int(30 * kf / scenes_total) + int(35 * vd / scenes_total)
    if "Phase 4 – assembling" in text:
        # Finer Phase 4 granularity so the bar keeps moving through the (CPU-heavy)
        # assembly instead of sitting at one number.
        prepared = len(re.findall(r"\[edit\] scene \d+ prepared", text))
        phase, percent = "Assembling clips", 80
        if scenes_total and prepared:
            percent = 80 + int(8 * min(prepared, scenes_total) / max(scenes_total, 1))  # 80→88
        if "xfade concat done" in text:
            phase, percent = "Stitching scenes", 90
        if "narration merged" in text:
            phase, percent = "Mixing audio", 92
        if "transcribing" in text or "built from script" in text:
            phase, percent = "Building subtitles", 94
        if "subtitles burned" in text:
            phase, percent = "Burning subtitles", 97
    if "Phase 4 done" in text or "VIDEO_READY" in text:
        phase, percent = "Finalizing", 99
    if "✅ Done" in text or "VIDEO_READY_EN" in text or re.search(r"Done — downloadable video", text):
        # The subprocess actually finished (bilingual needs EN; HI is optional if it failed) —
        # never leave the bar stuck at 99 forever once the render is truly complete.
        phase, percent = "Done", 100

    tail = "\n".join(
        ln for ln in text.splitlines()[-12:]
        if "AFC is enabled" not in ln
    )
    return {"phase": phase, "percent": percent, "scenes_done": scenes_done,
            "scenes_total": scenes_total, "tail": tail}


# ── API ──────────────────────────────────────────────────────────────────────

@app.get("/api/styles")
def styles() -> JSONResponse:
    return JSONResponse(STYLES)


@app.get("/api/cpu-subjects")
def cpu_subjects() -> JSONResponse:
    """Subjects of the canvas lesson engine (compute="cpu")."""
    return JSONResponse([{"key": k, "label": v} for k, v in CPU_SUBJECTS.items()])


@app.get("/api/languages")
def languages() -> JSONResponse:
    return JSONResponse(LANGUAGES)


def _code_sha() -> str:
    """Fingerprint of the running source. The image does not ship .git (see .dockerignore), so the
    container cannot report its own commit — hashing the files that actually define behaviour gives
    the same guarantee: compare this against a local checkout and an exact match proves which code
    is live, instead of reading a build log and hoping.

    Globbed, not listed. The first version enumerated ten files by hand and silently stopped
    tracking everything added since — a chemistry fix changed no sha at all, so /api/version would
    have reported a deploy that had not landed. A stale fingerprint is worse than none.
    """
    import hashlib
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    files = []
    for pat in ("*.py", "config/*.py", "pipeline/*.py", "utils/*.py", "subjects/*.py"):
        files.extend(root.glob(pat))
    for p in sorted(files, key=lambda q: str(q.relative_to(root))):
        if "__pycache__" in str(p):
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    # data files change what is drawn, so they change the fingerprint too
    for p in sorted((root / "data").glob("*.geojson")):
        h.update(p.name.encode()); h.update(str(p.stat().st_size).encode())
    return h.hexdigest()[:12]


@app.get("/api/version")
def version() -> JSONResponse:
    """What is ACTUALLY running right now — no build-log archaeology.
    `code_sha` matches `python tools/code_sha.py` on a checkout of the deployed commit."""
    from config import settings as _st          # server.py reads config via os.getenv elsewhere,
                                                # so the module is imported here, not at top level
    root = Path(__file__).resolve().parent
    vf = root / "VERSION"
    return JSONResponse({
        "code_sha": _code_sha(),
        "version_file": (vf.read_text(encoding="utf-8").strip().splitlines() or [""])[0] if vf.exists() else None,
        # the knobs and gates recent changes turn on — a quick eyeball that a deploy really landed
        "portal_gen_workers": _portal_gen_pool._max_workers,
        "veo_concurrency": _st.VEO_CONCURRENCY,
        "domain_gate": hasattr(_st, "allows_truth_markers"),
        "non_stem_styles": sorted(getattr(_st, "NON_STEM_STYLES", []) or []),
    })


@app.get("/api/stats")
def stats() -> JSONResponse:
    counts = jobs.status_counts()

    return JSONResponse({
        "max_concurrent": MAX_CONCURRENT,
        "per_job_veo": PER_JOB_VEO,
        "smoke_test": SMOKE_TEST,
        "running": counts.get("running", 0),
        "queued": counts.get("queued", 0),
        "done": counts.get("done", 0),
        "error": counts.get("error", 0),
        "interrupted": counts.get("interrupted", 0),
        "cancelled": counts.get("cancelled", 0),
        "total": sum(counts.values()),
    })


def _can_see(job: dict, user: dict) -> bool:
    return user["role"] == "admin" or job.get("user") == user["email"]


_PORTAL_STATUS = {"generating": "running", "queued": "queued", "done": "done",
                  "error": "error", "cancelled": "error"}


@app.get("/api/jobs")
def jobs_list(limit: int = 30, user: dict = Depends(current_user)) -> JSONResponse:
    """The caller's own recent jobs (admins see everyone's) so the UI repopulates.
    ALSO surfaces curriculum/portal generations (a separate store) — otherwise a
    colleague's API-triggered videos never appear in the panel."""
    # with _lock:
    #     recent = [_jobs[jid] for jid in reversed(_order)
    #               if jid in _jobs and _can_see(_jobs[jid], user)][:limit]
    recent = jobs.recent(
        limit=limit,
        user_email=user["email"],
        is_admin=user["role"] == "admin",
    )
    out = [{"id": j["id"], "prompt": j["prompt"], "style": j["style"],
            "lang": j.get("lang"), "status": j["status"],
            "has_video": bool(j.get("video"))} for j in recent]
    try:
        pv = sorted(portal_bridge.get_videos(), key=lambda r: r.get("updated") or "", reverse=True)
        for r in pv[:limit]:
            out.append({"id": f"cur-{r['script_id']}",
                        "prompt": r.get("title") or f"script {r['script_id']}",
                        "style": "curriculum", "lang": r.get("language"),
                        "status": _PORTAL_STATUS.get(r.get("status"), r.get("status") or "queued"),
                        "has_video": bool(r.get("video_path")), "source": "portal"})
    except Exception as exc:
        log.warning("[jobs] portal merge skipped (%s)", exc)
    return JSONResponse(out)


@app.post("/api/generate")
def generate(req: GenerateReq, user: dict = Depends(current_user)) -> JSONResponse:
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(400, "prompt is required")
    if req.style not in VALID_STYLE_KEYS:
        raise HTTPException(400, f"unknown style '{req.style}'")
    if req.lang not in VALID_LANG_KEYS:
        raise HTTPException(400, f"unknown language '{req.lang}'")
    
    if req.renderer not in VALID_RENDERERS:
        raise HTTPException(
        400,
        f"unknown renderer '{req.renderer}'. "
        f"Expected one of: {sorted(VALID_RENDERERS)}"
    )    

    # Bilingual by default for every education video (EN + Hinglish), unless a caller
    # explicitly opted in already. The app/API used to default this to False, so API
    # calls that didn't set bilingual=true came out mono — AUTO_BILINGUAL now applies here too.
    # (Read the env directly, matching config.settings, so server.py stays import-light.)
    _auto_bilingual = os.getenv("AUTO_BILINGUAL", "true").lower() == "true"
    bilingual = bool(req.bilingual) or _auto_bilingual

    if req.compute not in ("gpu", "cpu"):
        raise HTTPException(400, "compute must be 'gpu' or 'cpu'")
    if req.compute == "cpu":
        if req.subject not in CPU_SUBJECTS:
            raise HTTPException(400, f"compute=cpu needs a subject: one of {sorted(CPU_SUBJECTS)}")
        if req.avatar_id or req.avatar_preset or req.face_id:
            raise HTTPException(400, "presenters and avatars need compute=gpu")
        bilingual = False                      # the canvas lessons are narrated in Hinglish

    voice = req.voice
    if req.avatar_mode == "teacher":
        # The AI teacher lip-syncs ONE narration, so the lesson renders in one language. A preset's face
        # must match the voice; an uploaded face is a real person and needs their consent.
        bilingual = False
        if req.avatar_id:
            if not (AVATARS / req.avatar_id).exists():
                raise HTTPException(400, "unknown avatar_id — upload the photo first")
            if not req.consent:
                raise HTTPException(400, "confirm this is you, or that the person agreed to be animated")
        else:
            t = _teacher_presets().get(req.avatar_preset)
            if not t:
                raise HTTPException(400, "pick an AI-teacher preset or upload a photo")
            if not voice:
                voice = t["voices"][0]
            elif voice not in t["voices"]:
                raise HTTPException(400, f"{t['name']} needs a {t['gender']} voice ({', '.join(t['voices'])})")

    job_id = uuid.uuid4().hex
     
    jobs.create({
        "id": job_id, "status": "queued", "prompt": prompt, "style": req.style,
        "lang": req.lang, "bilingual": bilingual,
        "face_id": req.face_id, "voice": voice,
        "avatar_id": req.avatar_id, "avatar_preset": req.avatar_preset,
        "avatar_position": req.avatar_position, "avatar_shape": req.avatar_shape,
        "user": user["email"], "renderer": req.renderer,
        "avatar_mode": req.avatar_mode, "consent": bool(req.consent),
        "compute": req.compute, "subject": req.subject,
    })
    channel.basic_publish(exchange = '' , routing_key = "dextora" , body = json.dumps({
        "job_id": job_id,
        "prompt": prompt,
        "style": req.style,
        "lang": req.lang,
        "bilingual": bilingual,
        "face_id": req.face_id,
        "voice": voice,
        "avatar_id": req.avatar_id,
        "avatar_preset": req.avatar_preset,
        "avatar_position": req.avatar_position,
        "avatar_shape": req.avatar_shape,
        "renderer": req.renderer,
        "compute": req.compute,
        "subject": req.subject,
    }),
    properties=pika.BasicProperties(
        delivery_mode=pika.DeliveryMode.Persistent
    ))   # picked up by the bounded worker pool
    return JSONResponse({"job_id": job_id})


def _portal_row(script_id: str) -> dict | None:
    try:
        rows = portal_bridge.get_videos(ids=[script_id])
        return rows[0] if rows else None
    except Exception:
        return None


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, user: dict = Depends(current_user)) -> JSONResponse:
    if job_id.startswith("cur-"):                 # a curriculum/portal generation
        r = _portal_row(job_id[4:])
        if not r:
            raise HTTPException(404, "job not found")
        raw = r.get("status") or "queued"
        st = _PORTAL_STATUS.get(raw, raw)
        return JSONResponse({
            "id": job_id, "status": st, "prompt": r.get("title"), "style": "curriculum",
            "error": r.get("error"), "has_video": bool(r.get("video_path")),
            "bilingual": bool(r.get("video_hi_path")), "has_hi": bool(r.get("video_hi_path")),
            "phase": "Rendering…" if st == "running" else st.title(),
            "percent": 100 if st == "done" else _progress_from_log(
                str(portal_bridge.RUNS_DIR / f"script_{job_id[4:]}")).get("percent", 0)})
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    if not _can_see(job, user):
        raise HTTPException(403, "not your job")
    out = {k: job[k] for k in ("id", "status", "prompt", "style", "error")}
    out["has_video"] = bool(job.get("video"))
    out["bilingual"] = job.get("bilingual", False)
    out["has_hi"] = bool(job.get("video_hi"))
    out["kind"] = "teacher" if job.get("avatar_mode") == "teacher" else ""
    if job["status"] == "queued":
        pos = _queue_position(job_id)
        out.update({"phase": f"Queued (#{pos} in line)", "percent": 0,
                    "scenes_done": 0, "scenes_total": 0,
                    "tail": f"Waiting for a free slot ({MAX_CONCURRENT} run at a time)…",
                    "queue_position": pos})
        return JSONResponse(out)
    if job["status"] == "running" and job.get("stage") == "teacher":
        out.update(_teacher_progress(job.get("run_dir", "")))
        return JSONResponse(out)
    out["compute"] = job.get("compute", "gpu")
    running = _studio_progress if job.get("compute") == "cpu" else _progress_from_log
    out.update(running(job.get("run_dir", "")) if job["status"] == "running"
               else {"phase": job["status"], "percent": 100 if job["status"] == "done" else 0})
    if job["status"] == "running" and job.get("avatar_mode") == "teacher":
        out["percent"] = int(out.get("percent", 0) * 0.7)      # the lesson is the first 70 %
    return JSONResponse(out)


def _user_from_query_token(token: str) -> dict:
    """Auth for media URLs: <video src> / download links can't send an Authorization
    header, so the token rides as a ?token= query param instead."""
    payload = auth.decode_token(token or "")
    u = auth.get_user_by_id(payload.get("sub")) if payload else None
    if not u:
        raise HTTPException(401, "invalid or expired token")
    return u


@app.get("/api/jobs/{job_id}/video")
def job_video(job_id: str, token: str = "", lang: str = "") -> FileResponse:
    user = _user_from_query_token(token)          # any authed user may view (validates token)
    if job_id.startswith("cur-"):                 # curriculum/portal video
        r = _portal_row(job_id[4:])
        if not r or not r.get("video_path"):
            raise HTTPException(404, "video not ready")
        path = r["video_hi_path"] if (lang == "hi" and r.get("video_hi_path")) else r["video_path"]
        return FileResponse(path, media_type="video/mp4")
    job = jobs.get(job_id)
    if not job or not job.get("video"):
        raise HTTPException(404, "video not ready")
    if not _can_see(job, user):
        raise HTTPException(403, "not your job")
    if lang == "hi" and job.get("video_hi"):
        video_path = job["video_hi"]
    elif lang == "en" and job.get("video_en"):
        video_path = job["video_en"]
    else:
        video_path = job["video"]
    return FileResponse(video_path, media_type="video/mp4")


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str, token: str = "") -> FileResponse:
    user = _user_from_query_token(token)
    job = jobs.get(job_id)
    if not job or not job.get("video"):
        raise HTTPException(404, "video not ready")
    if not _can_see(job, user):
        raise HTTPException(403, "not your job")
    name = f"{_slug(job['prompt'])}_{job['style']}.mp4"
    return FileResponse(job["video"], media_type="video/mp4", filename=name)

@app.delete("/api/jobs/{job_id}")
def cancel_job(
    job_id: str,
    user: dict = Depends(current_user),
) -> JSONResponse:

    """Stop a queued/running job (app OR curriculum/portal)."""

    # Portal/curriculum job
    if job_id.startswith("cur-"):
        try:
            return JSONResponse(
                portal_bridge.cancel(int(job_id[4:]))
            )
        except (ValueError, TypeError):
            raise HTTPException(404, "job not found")

    # Panel job — read from PostgreSQL
    job = jobs.get(job_id)

    if not job:
        raise HTTPException(404, "job not found")

    if not _can_see(job, user):
        raise HTTPException(403, "not your job")

    st = job.get("status")

    # Already finished
    if st in ("done", "error", "cancelled", "interrupted"):
        return JSONResponse({
            "id": job_id,
            "status": st,
            "note": "already finished",
        })

    # Get PID before updating the database
    pid = job.get("pid")

    # IMPORTANT:
    # Persist cancellation in PostgreSQL.
    jobs.update(
        job_id,
        status="cancelled",
        error="cancelled by user",
    )

    
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            # Process already exited
            pass
        except Exception:
            # Don't fail the API request just because
            # the process could not be killed.
            pass

    return JSONResponse({
        "id": job_id,
        "status": "cancelled",
    })
import portal_bridge  # noqa: E402


def _media_qs(lang: str = "") -> str:
    """Query string for media URLs: `?key=...` (when PORTAL_API_KEY is set, so the
    portal can embed them in <video>/<img> tags — browsers can't send the X-API-Key
    header there) plus an optional `&lang=hi` to select the Hinglish track."""
    parts = []
    k = os.getenv("PORTAL_API_KEY", "")
    if k:
        parts.append(f"key={k}")
    if lang:
        parts.append(f"lang={lang}")
    return ("?" + "&".join(parts)) if parts else ""


def _portal_video_url(request: Request, script_id: int, lang: str = "") -> str:
    return f"{str(request.base_url).rstrip('/')}/api/v1/videos/{script_id}/file{_media_qs(lang)}"


def _portal_audio_url(request: Request, script_id: int, lang: str = "") -> str:
    return f"{str(request.base_url).rstrip('/')}/api/v1/videos/{script_id}/audio{_media_qs(lang)}"


def _portal_thumb_url(request: Request, script_id: int) -> str:
    return f"{str(request.base_url).rstrip('/')}/api/v1/videos/{script_id}/thumbnail{_media_qs()}"


def _portal_key_ok(request: Request) -> bool:
    """Optional auth: if PORTAL_API_KEY is set, require it — either in the X-API-Key
    header (for API calls) OR a ?key= query param (so embedded media URLs work)."""
    want = os.getenv("PORTAL_API_KEY", "")
    if not want:
        return True
    return request.headers.get("X-API-Key") == want or request.query_params.get("key") == want


@app.get("/api/v1/videos")
def portal_videos(request: Request, ids: str = "", class_id: int | None = None,
                  subject_id: int | None = None, chapter_id: int | None = None) -> JSONResponse:
    """Portal-facing: finished video URLs keyed by the portal's own script id.
    Query by ?ids=881,882  OR  ?class_id=11&subject_id=49&chapter_id=509."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()] or None
    rows = portal_bridge.get_videos(ids=id_list, class_id=class_id,
                                    subject_id=subject_id, chapter_id=chapter_id)
    videos = []
    for r in rows:
        sid = r["script_id"]
        ready = r["status"] == "done" and r.get("video_path")
        has_hi = bool(ready and r.get("video_hi_path"))
        videos.append({
            "id": sid, "atom_id": r["atom_id"], "chapter_id": r["chapter_id"],
            "subject_id": r["subject_id"], "language": r["language"], "title": r["title"],
            "status": r["status"], "duration": r["duration"],
            "updated": r.get("updated"),   # ISO timestamp — admin sorts/labels newest-first
            "bilingual": has_hi,
            # English track (also the default when not bilingual)
            "video_url": _portal_video_url(request, sid) if ready else None,
            "audio_url": _portal_audio_url(request, sid) if ready else None,
            # Hinglish track — only present when the script was generated bilingual
            "video_hinglish_url": _portal_video_url(request, sid, "hi") if has_hi else None,
            "audio_hinglish_url": _portal_audio_url(request, sid, "hi") if has_hi else None,
            "thumbnail_url": _portal_thumb_url(request, sid) if ready else None,
        })
    return JSONResponse({"count": len(videos), "videos": videos})


def _portal_track_path(row: dict, lang: str) -> str | None:
    """Pick the English (default) or Hinglish video file for a portal row.
    lang='hi' → the Hinglish track (only present for bilingual scripts)."""
    p = row.get("video_hi_path") if lang == "hi" else row.get("video_path")
    if not p:
        return None
    if os.path.exists(p):
        return p
    # Handle host/docker path mapping difference if path was created on host or in container
    if "portal_runs" in str(p):
        rel = str(p)[str(p).index("portal_runs"):]
        cand = settings.OUTPUT_DIR / rel
        if cand.exists():
            return str(cand)
    cand2 = ROOT / str(p)
    if cand2.exists():
        return str(cand2)
    return p


@app.get("/api/v1/videos/{script_id}/file")
def portal_video_file(script_id: int, request: Request, lang: str = "") -> FileResponse:
    """The MP4. `?lang=hi` returns the Hinglish track (bilingual scripts only)."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    rows = portal_bridge.get_videos(ids=[script_id])
    if not rows or rows[0]["status"] != "done":
        raise HTTPException(404, "video not ready")
    path = _portal_track_path(rows[0], lang)
    if not path:
        raise HTTPException(404, "hinglish track not available" if lang == "hi" else "video not ready")
    if not os.path.exists(path):
        raise HTTPException(404, "video file missing")
    suffix = "_hinglish" if lang == "hi" else ""
    return FileResponse(path, media_type="video/mp4", filename=f"script_{script_id}{suffix}.mp4")


@app.get("/api/v1/videos/{script_id}/scenes")
def portal_video_scenes(script_id: int, request: Request) -> JSONResponse:
    """List a finished video's individual SCENE clips + narration — the foundation for the editor.

    Every scene is rendered as its own Veo clip before the final stitch; this exposes them so a
    client can preview/reorder/trim/delete/regenerate per scene, then call reassemble. Read-only.
    `editable` is False if the per-scene clips were already cleaned off disk."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    rows = portal_bridge.get_videos(ids=[script_id])
    if not rows:
        raise HTTPException(404, "unknown script id")
    import json as _json
    run_dir = portal_bridge.RUNS_DIR / f"script_{script_id}"
    sjson = run_dir / "script.json"
    scenes_meta = []
    if sjson.exists():
        try:
            data = _json.loads(sjson.read_text(encoding="utf-8"))
            scenes_meta = data.get("scenes", []) if isinstance(data, dict) else []
        except Exception:
            scenes_meta = []
    base = str(request.base_url).rstrip("/")
    out = _scenes_payload(run_dir, lambda sid: f"{base}/api/v1/videos/{script_id}/scenes/{sid}/clip{_media_qs()}")
    return JSONResponse({"script_id": script_id, "count": len(out),
                         "editable": any(s["has_clip"] for s in out), "scenes": out})


@app.get("/api/v1/videos/{script_id}/scenes/{scene_id}/thumb")
def portal_scene_thumb(script_id: int, scene_id: int, request: Request) -> FileResponse:
    """A fast JPG poster for one scene (so the editor doesn't load every clip as a video)."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    th = _scene_thumb(portal_bridge.RUNS_DIR / f"script_{script_id}", scene_id)
    if not th:
        raise HTTPException(404, "no thumbnail")
    return FileResponse(str(th), media_type="image/jpeg")


@app.get("/api/v1/videos/{script_id}/scenes/{scene_id}/clip")
def portal_scene_clip(script_id: int, scene_id: int, request: Request) -> FileResponse:
    """Serve one scene's raw Veo clip (for the editor's per-scene preview)."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    media, kind = _scene_media(portal_bridge.RUNS_DIR / f"script_{script_id}", scene_id)
    if not media:
        raise HTTPException(404, "scene clip not found (it may have been cleaned to save disk)")
    return FileResponse(str(media), media_type=("image/png" if kind == "image" else "video/mp4"))


def _reassemble_to_file(run_dir: Path, order: list):
    """Re-stitch the chosen scene clips (in order) + their narration into a new cut at
    renders/final_render_edited.mp4. Shared by the portal and panel-job editors. Returns the
    Path on success, else None. Originals are never touched."""
    log = logging.getLogger("dextora")
    vdir, adir, rdir = run_dir / "video", run_dir / "audio", run_dir / "renders"
    tmp = run_dir / "_reasm"
    try:
        tmp.mkdir(parents=True, exist_ok=True)
        rdir.mkdir(parents=True, exist_ok=True)
        parts = []
        for sid in order:
            media, kind = _scene_media(run_dir, sid)
            if not media:
                continue
            a = next((c for c in (adir / f"scene_{sid}.wav", adir / f"scene_{sid}_en.wav") if c.exists()), None)
            outp = tmp / f"p_{sid}.mp4"
            even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
            if kind == "image":                       # still keyframe → a static clip (audio length, or 5s)
                base = ["ffmpeg", "-y", "-loop", "1", "-i", str(media)]
                if a:
                    cmd = base + ["-i", str(a), "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                                  "-c:v", "libx264", "-r", "25", "-vf", even, "-c:a", "aac", "-ar", "44100",
                                  "-pix_fmt", "yuv420p", str(outp)]
                else:
                    cmd = base + ["-t", "5", "-c:v", "libx264", "-r", "25", "-vf", even,
                                  "-an", "-pix_fmt", "yuv420p", str(outp)]
            elif a:
                cmd = ["ffmpeg", "-y", "-i", str(media), "-i", str(a), "-map", "0:v:0", "-map", "1:a:0",
                       "-c:v", "libx264", "-r", "25", "-vf", even, "-c:a", "aac", "-ar", "44100", "-shortest",
                       "-pix_fmt", "yuv420p", str(outp)]
            else:
                cmd = ["ffmpeg", "-y", "-i", str(media), "-c:v", "libx264", "-r", "25", "-vf", even, "-an",
                       "-pix_fmt", "yuv420p", str(outp)]
            if subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0 and outp.exists():
                parts.append(outp)
        if not parts:
            log.warning("[reassemble] %s: no usable scene clips", run_dir.name); return None
        listf = tmp / "list.txt"
        listf.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        final = rdir / "final_render_edited.mp4"
        # re-encode (not -c copy) so differing SAR/params can't fail the join
        r = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listf),
                            "-c:v", "libx264", "-c:a", "aac", "-pix_fmt", "yuv420p", str(final)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0 and final.exists() and final.stat().st_size > 0:
            return final
        log.warning("[reassemble] %s: concat failed", run_dir.name)
    except Exception as exc:
        log.warning("[reassemble] %s crashed: %s", run_dir.name, exc)
    return None


def _reassemble_worker(script_id: int, order: list) -> None:
    """Portal: re-stitch chosen scenes and point the DB row at the new cut."""
    log = logging.getLogger("dextora")
    final = _reassemble_to_file(portal_bridge.RUNS_DIR / f"script_{script_id}", order)
    if final:
        portal_bridge.upsert(script_id, status="done", video_path=str(final))
        log.info("[reassemble] script %s -> %s", script_id, final)


@app.post("/api/v1/videos/{script_id}/reassemble")
def portal_reassemble(script_id: int, request: Request, body: dict = Body(...)) -> JSONResponse:
    """Re-render a finished video from an EDITED scene list (reorder + delete). Body: {"order":[ids]}.
    Runs in the background; poll GET /videos to get the new cut. Original files are preserved."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    order = [int(x) for x in (body.get("order") or []) if str(x).strip().lstrip("-").isdigit()]
    if not order:
        raise HTTPException(400, "body.order must be a non-empty list of scene_ids to keep, in order")
    rows = portal_bridge.get_videos(ids=[script_id])
    if not rows:
        raise HTTPException(404, "unknown script id")
    _portal_gen_pool.submit(_reassemble_worker, script_id, order)
    return JSONResponse({"script_id": script_id, "status": "reassembling", "scenes": len(order)})


@app.get("/editor")
def editor_page() -> FileResponse:
    """The standalone scene editor UI. Panel: /editor?job=<id>&token=<jwt>.
    Portal: /editor?id=<script_id>&key=<PORTAL_API_KEY>."""
    p = FRONTEND / "editor.html"
    if not p.exists():
        raise HTTPException(404, "editor.html missing")
    return FileResponse(str(p), media_type="text/html")


# ── Editor for PANEL jobs (the videos users make in the web app) ─────────────────────────────────
def _scenes_payload(run_dir: Path, clip_url_fn) -> list:
    """Shared: read a run dir's script.json + per-scene clips into the editor's scene list."""
    import json as _json
    sjson = run_dir / "script.json"
    meta = []
    if sjson.exists():
        try:
            data = _json.loads(sjson.read_text(encoding="utf-8"))
            meta = data.get("scenes", []) if isinstance(data, dict) else []
        except Exception:
            meta = []
    out = []
    for i, sc in enumerate(meta):
        sid = sc.get("scene_id", i + 1)
        media, kind = _scene_media(run_dir, sid)
        curl = clip_url_fn(sid) if media else None
        out.append({"index": i, "scene_id": sid, "narration": sc.get("narration", ""),
                    "duration_ms": sc.get("duration_ms"), "has_clip": bool(media), "kind": kind,
                    "clip_url": curl,
                    "thumb_url": (curl.replace("/clip", "/thumb", 1) if curl else None)})
    return out


def _scene_media(run_dir: Path, scene_id: int):
    """Return (path, kind) for a scene's best media. A scene can render as many file types
    (scene_N_veo/mg/truth/presenter.mp4, or a still scene_N_truth.png / scene_N_keyframe.png),
    so glob for whatever THIS scene produced rather than guessing names — prefer a video, else an
    image. The trailing '_' after the id keeps scene_1 from matching scene_12."""
    v = run_dir / "video"
    if not v.exists():
        return None, None
    def ok(p):
        return p.is_file() and p.stat().st_size > 0 and "_thumb" not in p.name
    vids = sorted(p for p in v.glob(f"scene_{scene_id}_*.mp4") if ok(p))
    if vids:
        # prefer a real motion clip over a fallback if several exist
        pref = [k for k in ("veo", "mg", "truth", "presenter") if any(f"_{k}." in p.name for p in vids)]
        if pref:
            return next(p for p in vids if f"_{pref[0]}." in p.name), "video"
        return vids[0], "video"
    imgs = sorted(p for p in list(v.glob(f"scene_{scene_id}_*.png")) + list(v.glob(f"scene_{scene_id}_*.jpg")) if ok(p))
    if imgs:
        pref = [p for p in imgs if "_truth" in p.name] or [p for p in imgs if "_keyframe" in p.name] or imgs
        return pref[0], "image"
    return None, None


def _scene_thumb(run_dir: Path, scene_id: int):
    """Cache one poster (JPG) for a scene. A still-keyframe scene uses its own image."""
    media, kind = _scene_media(run_dir, scene_id)
    if not media:
        return None
    if kind == "image":
        return media
    th = run_dir / "video" / f"scene_{scene_id}_thumb.jpg"
    if th.exists() and th.stat().st_size > 0:
        return th
    subprocess.run(["ffmpeg", "-y", "-ss", "0.4", "-i", str(media), "-frames:v", "1",
                    "-vf", "scale=360:-2", "-q:v", "4", str(th)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return th if th.exists() and th.stat().st_size > 0 else None


def _job_run_dir(job_id: str, user: dict) -> tuple:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    if not _can_see(job, user):
        raise HTTPException(403, "not your job")
    rd = job.get("run_dir")
    if not rd:
        raise HTTPException(404, "no run directory for this job")
    return Path(rd), job


@app.get("/api/jobs/{job_id}/scenes")
def job_scenes(job_id: str, request: Request, token: str = "") -> JSONResponse:
    """List a panel job's per-scene clips for the editor."""
    user = _user_from_query_token(token)
    run_dir, _ = _job_run_dir(job_id, user)
    base = str(request.base_url).rstrip("/")
    scenes = _scenes_payload(run_dir, lambda sid: f"{base}/api/jobs/{job_id}/scenes/{sid}/clip?token={token}")
    return JSONResponse({"job_id": job_id, "count": len(scenes),
                         "editable": any(s["has_clip"] for s in scenes), "scenes": scenes})


@app.get("/api/jobs/{job_id}/scenes/{scene_id}/clip")
def job_scene_clip(job_id: str, scene_id: int, token: str = "") -> FileResponse:
    user = _user_from_query_token(token)
    run_dir, _ = _job_run_dir(job_id, user)
    media, kind = _scene_media(run_dir, scene_id)
    if not media:
        raise HTTPException(404, "scene clip not found (it may have been cleaned)")
    return FileResponse(str(media), media_type=("image/png" if kind == "image" else "video/mp4"))


@app.get("/api/jobs/{job_id}/scenes/{scene_id}/thumb")
def job_scene_thumb(job_id: str, scene_id: int, token: str = "") -> FileResponse:
    user = _user_from_query_token(token)
    run_dir, _ = _job_run_dir(job_id, user)
    th = _scene_thumb(run_dir, scene_id)
    if not th:
        raise HTTPException(404, "no thumbnail")
    return FileResponse(str(th), media_type="image/jpeg")


def _reassemble_job_worker(job_id: str, run_dir_str: str, order: list) -> None:
    """Re-stitch a panel job's chosen scenes into a new cut and point the job at it."""
    log = logging.getLogger("dextora")
    run_dir = Path(run_dir_str)

    final = _reassemble_to_file(run_dir, order)

    if not final:
        log.warning(
            "[reassemble] job %s: nothing produced",
            job_id,
        )
        return

    job = jobs.get(job_id)

    if not job:
        log.warning(
            "[reassemble] job %s disappeared from database",
            job_id,
        )
        return

    updates = {
        "video": str(final),
    }

    if not job.get("video_en"):
        updates["video_en"] = str(final)

    jobs.update(job_id, **updates)

    log.info(
        "[reassemble] job %s -> %s",
        job_id,
        final,
    )


@app.post("/api/jobs/{job_id}/reassemble")
def job_reassemble(job_id: str, request: Request, body: dict = Body(...), token: str = "") -> JSONResponse:
    """Re-render a panel job from an edited scene list. Body: {"order":[scene_ids]}."""
    user = _user_from_query_token(token)
    run_dir, _ = _job_run_dir(job_id, user)
    order = [int(x) for x in (body.get("order") or []) if str(x).strip().lstrip("-").isdigit()]
    if not order:
        raise HTTPException(400, "body.order must be a non-empty list of scene_ids")
    _portal_gen_pool.submit(_reassemble_job_worker, job_id, str(run_dir), order)
    return JSONResponse({"job_id": job_id, "status": "reassembling", "scenes": len(order)})


@app.get("/api/v1/videos/{script_id}/audio")
def portal_video_audio(script_id: int, request: Request, lang: str = "") -> FileResponse:
    """Narration audio (MP3) for one script — extracted from the final video on first
    request and cached. `?lang=hi` returns the Hinglish narration (bilingual only)."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    rows = portal_bridge.get_videos(ids=[script_id])
    if not rows or rows[0]["status"] != "done":
        raise HTTPException(404, "audio not ready")
    track = _portal_track_path(rows[0], lang)
    if not track:
        raise HTTPException(404, "hinglish track not available" if lang == "hi" else "audio not ready")
    video_path = Path(track)
    if not video_path.exists():
        raise HTTPException(404, "video file missing")
    audio_path = video_path.parent / f"{video_path.stem}.mp3"
    if not audio_path.exists():
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video_path),
                 "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(audio_path)],
                check=True, timeout=180,
            )
        except Exception as exc:
            raise HTTPException(500, f"audio extraction failed: {exc}")
    suffix = "_hinglish" if lang == "hi" else ""
    return FileResponse(str(audio_path), media_type="audio/mpeg", filename=f"script_{script_id}{suffix}.mp3")


@app.get("/api/v1/videos/{script_id}/thumbnail")
def portal_video_thumbnail(script_id: int, request: Request) -> FileResponse:
    """Thumbnail (JPG) for one script — the clean scene-1 keyframe if available, else a
    frame grabbed a few seconds into the video. Generated on first request and cached."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    rows = portal_bridge.get_videos(ids=[script_id])
    if not rows or rows[0]["status"] != "done" or not rows[0].get("video_path"):
        raise HTTPException(404, "thumbnail not ready")
    video_path = Path(rows[0]["video_path"])
    if not video_path.exists():
        raise HTTPException(404, "video file missing")
    thumb_path = video_path.parent / f"{video_path.stem}_thumb.jpg"
    if not thumb_path.exists():
        keyframe = video_path.parent.parent / "video" / "scene_1_keyframe.png"
        try:
            if keyframe.exists():
                src = ["-i", str(keyframe)]
            else:
                src = ["-ss", "3", "-i", str(video_path)]  # grab a frame ~3s in
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", *src, "-vframes", "1",
                 "-vf", "scale=1280:-2", "-q:v", "3", str(thumb_path)],
                check=True, timeout=60,
            )
        except Exception as exc:
            raise HTTPException(500, f"thumbnail generation failed: {exc}")
    return FileResponse(str(thumb_path), media_type="image/jpeg", filename=f"script_{script_id}.jpg")


@app.get("/api/v1/videos/{script_id}/log")
def portal_video_log(script_id: int, request: Request, lines: int = 80) -> JSONResponse:
    """Live backend log + progress for one script's render — per-run visibility
    without host shell access. Returns phase, percent, scene counts, and the log tail."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    run_dir = portal_bridge.RUNS_DIR / f"script_{script_id}"
    log_path = run_dir / "run.log"
    if not log_path.exists():
        raise HTTPException(404, "no log for this script yet")
    prog = _progress_from_log(str(run_dir))
    n = max(1, min(lines, 1000))
    tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    return JSONResponse({
        "script_id": script_id,
        "phase": prog.get("phase"),
        "percent": prog.get("percent"),
        "scenes_done": prog.get("scenes_done"),
        "scenes_total": prog.get("scenes_total"),
        "log_tail": tail,
    })


@app.get("/api/logs/tail")
def logs_tail(request: Request, id: int | None = None, lines: int = 200) -> JSONResponse:
    """Live backend log for the live-viewer page. Auth via header OR ?key=. If no `id`,
    tails the most-recently-active render so the viewer always shows what's happening now."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing key")
    runs = portal_bridge.RUNS_DIR
    run_dir = None
    if id is not None:
        run_dir = runs / f"script_{id}"
    else:                                                    # newest run.log = the active job
        logs = sorted(runs.glob("script_*/run.log"), key=lambda p: p.stat().st_mtime, reverse=True) \
            if runs.exists() else []
        if logs:
            run_dir = logs[0].parent
            try:
                id = int(run_dir.name.split("_", 1)[1])
            except Exception:
                id = None
    tail, prog = "", {}
    if run_dir and (run_dir / "run.log").exists():
        prog = _progress_from_log(str(run_dir))
        n = max(1, min(lines, 2000))
        tail = "\n".join((run_dir / "run.log").read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    # a compact list of recent renders (id + status) for the sidebar
    try:
        recent = [{"id": r["id"], "status": r.get("status"), "title": r.get("title")}
                  for r in portal_bridge.get_videos()][:25]
    except Exception:
        recent = []
    return JSONResponse({"id": id, "phase": prog.get("phase"), "percent": prog.get("percent"),
                         "scenes_done": prog.get("scenes_done"), "scenes_total": prog.get("scenes_total"),
                         "log_tail": tail, "recent": recent})


@app.get("/logs", response_class=HTMLResponse)
def logs_viewer() -> HTMLResponse:
    """A browser page that live-tails the backend log. Open /logs?key=YOUR_PORTAL_API_KEY."""
    return HTMLResponse("""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Dextora — live logs</title>
<style>
 :root{--bg:#0a0e1c;--pan:#111726;--line:#1e2740;--ink:#e6edf7;--mut:#8a97b2;--lime:#d8f24e;--teal:#5ec8f7}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font:14px ui-monospace,Menlo,Consolas,monospace}
 header{display:flex;align-items:center;gap:14px;padding:12px 16px;border-bottom:1px solid var(--line);
   background:linear-gradient(180deg,#0d1524,var(--bg));position:sticky;top:0}
 header b{font-family:ui-sans-serif,system-ui;font-size:15px}
 .pill{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);border-radius:999px;
   padding:5px 11px;color:var(--mut);font-size:12px}
 .dot{width:8px;height:8px;border-radius:50%;background:var(--lime);box-shadow:0 0 0 4px #d8f24e33}
 .wrap{display:grid;grid-template-columns:230px 1fr;gap:0;height:calc(100vh - 52px)}
 aside{border-right:1px solid var(--line);overflow:auto;padding:10px}
 aside h4{color:var(--mut);font-size:11px;letter-spacing:.12em;text-transform:uppercase;margin:6px 8px}
 .job{padding:8px 10px;border-radius:8px;cursor:pointer;display:flex;justify-content:space-between;gap:8px}
 .job:hover{background:var(--pan)} .job.on{background:var(--pan);outline:1px solid var(--line)}
 .st{font-size:11px;padding:1px 7px;border-radius:6px}
 .st.generating{color:#0a0e1c;background:var(--lime)} .st.done{color:var(--teal);border:1px solid var(--line)}
 .st.error{color:#ff6b6b;border:1px solid #ff6b6b55}
 main{display:flex;flex-direction:column;min-width:0}
 .bar{padding:8px 14px;border-bottom:1px solid var(--line);color:var(--mut);display:flex;gap:16px;align-items:center}
 .prog{flex:1;height:6px;background:#0d1320;border-radius:99px;overflow:hidden}
 .prog>i{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--teal),var(--lime));transition:width .4s}
 pre{margin:0;padding:14px 16px;overflow:auto;flex:1;white-space:pre-wrap;word-break:break-word;color:#cfe0f5}
 .err{color:#ff8b8b} .warn{color:#f2c14e} .ok{color:#7bd88f} .veo{color:#5ec8f7}
 @media(max-width:640px){.wrap{grid-template-columns:1fr}aside{display:none}}
</style></head><body>
<header><b>Dextora — live backend logs</b><span class="pill"><span class="dot" id="live"></span><span id="lbl">connecting…</span></span></header>
<div class="wrap">
 <aside><h4>Recent renders</h4><div id="jobs"></div></aside>
 <main>
  <div class="bar"><span id="meta">—</span><div class="prog"><i id="pi"></i></div><span id="pct">0%</span></div>
  <pre id="log">Loading… (open this page as /logs?key=YOUR_PORTAL_API_KEY)</pre>
 </main>
</div>
<script>
 const key=new URLSearchParams(location.search).get('key')||'';
 let cur=null, atBottom=true;
 const logEl=document.getElementById('log');
 logEl.parentElement.addEventListener('scroll',e=>{const p=logEl.parentElement;atBottom=p.scrollTop+p.clientHeight>=p.scrollHeight-40});
 function color(t){return t
   .replace(/(.*\\b(ERROR|Traceback|FAILED|failed)\\b.*)/g,'<span class="err">$1</span>')
   .replace(/(.*\\b(WARN|warning|slideshow)\\b.*)/gi,'<span class="warn">$1</span>')
   .replace(/(.*\\b(done|DONE|✓|ready)\\b.*)/g,'<span class="ok">$1</span>')
   .replace(/(.*\\b(Veo|dextora|director|truth)\\b.*)/g,'<span class="veo">$1</span>');}
 async function tick(){
  try{
   const u=new URL('/api/logs/tail',location.origin); u.searchParams.set('key',key);
   if(cur!=null)u.searchParams.set('id',cur);
   const r=await fetch(u); if(!r.ok){document.getElementById('lbl').textContent='auth failed ('+r.status+')';return;}
   const d=await r.json();
   document.getElementById('lbl').textContent='live · id '+(d.id??'—');
   document.getElementById('meta').textContent=(d.phase||'—')+'  ·  scenes '+(d.scenes_done||0)+'/'+(d.scenes_total||0);
   document.getElementById('pct').textContent=(d.percent||0)+'%'; document.getElementById('pi').style.width=(d.percent||0)+'%';
   logEl.innerHTML=color((d.log_tail||'(no log yet)').replace(/[<>&]/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;'}[c])));
   if(atBottom)logEl.parentElement.scrollTop=logEl.parentElement.scrollHeight;
   const jb=document.getElementById('jobs'); jb.innerHTML='';
   (d.recent||[]).forEach(j=>{const el=document.createElement('div');el.className='job'+(j.id==d.id?' on':'');
     el.innerHTML='<span>#'+j.id+' '+((j.title||'').slice(0,14))+'</span><span class="st '+(j.status||'')+'">'+(j.status||'')+'</span>';
     el.onclick=()=>{cur=j.id;tick()};jb.appendChild(el);});
  }catch(e){document.getElementById('lbl').textContent='offline';}
 }
 tick(); setInterval(tick,2500);
</script></body></html>""")


# ── push-generate: the portal sends us a script, we render + store by its id ──
from concurrent.futures import ThreadPoolExecutor as _ThreadPool  # noqa: E402
_portal_gen_pool = _ThreadPool(max_workers=int(os.getenv("PORTAL_GEN_WORKERS", "4")))


class GenerateScriptReq(BaseModel):
    id: int                              # the portal's script id — results keyed by this
    audio_script: str                    # narration text (required)
    title: str = ""
    visual_directions: str = ""
    language: str = "English"            # English | Hindi
    subject: str = ""                    # subject name → visual style
    duration_seconds: int | None = None
    class_id: int | None = None
    subject_id: int | None = None
    chapter_id: int | None = None
    script_type: str = "VIDEO"
    bilingual: bool = False              # also render a Hinglish track (two MP4s, shared visuals)
    renderer: str = "veo"                # veo | hyperframe | whiteboard


@app.post("/api/v1/generate")
def portal_generate(req: GenerateScriptReq, request: Request) -> JSONResponse:
    """Push-generate: the portal sends a full script (narration + visual directions),
    we render the video and store it keyed by the portal's own `id`. Then poll
    GET /api/v1/videos?ids=<id> for status + video/audio/thumbnail URLs."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    if not (req.audio_script or "").strip():
        raise HTTPException(400, "audio_script is required")
    if req.renderer not in VALID_RENDERERS:
        raise HTTPException(
            400,
            f"unknown renderer '{req.renderer}'. Expected one of: {sorted(VALID_RENDERERS)}"
        )
    item = {
        "id": req.id, "atom_id": None, "chapter_id": req.chapter_id,
        "script_type": req.script_type, "language": req.language,
        "title": req.title or f"script {req.id}",
        "audio_script": req.audio_script, "visual_directions": req.visual_directions,
        "duration_seconds": req.duration_seconds, "metadata": {},
        "subject": req.subject or "", "renderer": req.renderer,
    }
   
    existing = (portal_bridge.get_videos(ids=[req.id]) or [None])[0]
    if existing and existing.get("status") == "done" and existing.get("video_path"):
        return JSONResponse({"id": req.id, "status": "done", "already": True,
                             "note": "already generated — use POST /regenerate to force a re-render"})
    if existing and existing.get("status") in ("queued", "generating"):
        return JSONResponse({"id": req.id, "status": existing["status"], "already": True,
                             "note": "already in progress — not restarted"})
    # New / failed / cancelled id → clear any stale 'cancelled' flag and queue a fresh render.
    portal_bridge.clear_cancel(req.id)
    portal_bridge.upsert(req.id, atom_id=None, chapter_id=req.chapter_id,
                         subject_id=req.subject_id, class_id=req.class_id,
                         script_type=req.script_type, language=req.language,
                         title=item["title"], status="queued", video_path=None,
                         duration=req.duration_seconds, error=None)
    portal_bridge.mark_enqueued(req.id)
    _portal_gen_pool.submit(portal_bridge.generate_one, item, req.subject, req.class_id,
                            req.subject_id, req.bilingual)
    return JSONResponse({"id": req.id, "status": "queued", "bilingual": req.bilingual, "renderer": req.renderer})


@app.delete("/api/v1/generate/{script_id}")
@app.delete("/api/v1/videos/{script_id}")
def portal_cancel(script_id: int, request: Request, purge: bool = False) -> JSONResponse:
    """Portal-facing: STOP an in-flight generation for this script id (kills its render
    subprocess and marks it cancelled). Idempotent. Auth via the portal key.
    `?purge=true` HARD-DELETES instead — removes the DB row AND the files from storage,
    freeing the id completely."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    if purge:
        return JSONResponse(portal_bridge.purge(script_id))
    return JSONResponse(portal_bridge.cancel(script_id))


@app.post("/api/v1/videos/{script_id}/regenerate")
@app.post("/api/v1/generate/{script_id}/regenerate")
def portal_regenerate(script_id: int, request: Request, bilingual: bool = True) -> JSONResponse:
    """Force a fresh render of an EXISTING id from its stored script — no need to re-send the
    script body. Clears any stale cancel and re-queues regardless of the row's current status
    (cancelled/done/error). `?bilingual=false` for a single English track."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    item = portal_bridge.load_item(script_id)
    if item is None:
        raise HTTPException(404, "no stored script for this id — re-send it via POST /api/v1/generate")
    portal_bridge.clear_cancel(script_id)
    portal_bridge.upsert(script_id, status="queued", video_path=None, video_hi_path=None, error=None)
    # Re-render with the SAME subject the script was authored under — passing "" here silently
    # re-styled the video (Ethics → academic_science) and re-opened the science-visual gate.
    _portal_gen_pool.submit(portal_bridge.generate_one, item, item.get("subject") or "",
                            None, None, bilingual)
    return JSONResponse({"id": script_id, "status": "queued", "regenerated": True,
                         "bilingual": bilingual, "subject": item.get("subject") or ""})


@app.post("/api/v1/videos/{script_id}/recover")
@app.post("/api/v1/generate/{script_id}/recover")
def portal_recover(script_id: int, request: Request) -> JSONResponse:
    """Re-point an id to its already-finished MP4 still on disk — NO re-render. Use when a row's
    done status got wiped (e.g. a stray re-push) but the render files survive. Marks it done so
    the file URL serves again. 404 if no finished render is found on disk."""
    if not _portal_key_ok(request):
        raise HTTPException(401, "invalid or missing X-API-Key")
    result = portal_bridge.recover(script_id)
    if not result.get("recovered"):
        raise HTTPException(404, result.get("reason", "no finished render on disk"))
    return JSONResponse({"id": script_id, "status": "done", **result})


class BridgeRunReq(BaseModel):
    class_id: int
    subject_id: int
    chapter_id: int
    subject: str = ""
    languages: list[str] = ["English"]
    types: list[str] = ["VIDEO"]
    limit: int | None = None
    workers: int = 2
    bilingual: bool = False              # render a Hinglish track alongside each video


@app.post("/api/v1/bridge/run")
def bridge_run(req: BridgeRunReq, user: dict = Depends(current_user)) -> JSONResponse:
    """Admin-triggered mass generation for one chapter (runs in the background)."""
    if user["role"] != "admin":
        raise HTTPException(403, "admin only")
    threading.Thread(
        target=portal_bridge.run_chapter,
        args=(req.class_id, req.subject_id, req.chapter_id, req.subject,
              tuple(req.languages), tuple(req.types), req.limit, req.workers, req.bilingual),
        daemon=True,
    ).start()
    return JSONResponse({"started": True, **req.model_dump()})


# ── frontend (mounted last so /api/* wins) ───────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    idx = FRONTEND / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>frontend/index.html missing</h1>", status_code=500)
    return HTMLResponse(idx.read_text(encoding="utf-8"))


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")
_AVATAR_PRESETS_DIR = ROOT / "assets" / "avatars"
if _AVATAR_PRESETS_DIR.exists():
    app.mount("/assets/avatars", StaticFiles(directory=str(_AVATAR_PRESETS_DIR)), name="avatar-presets")
if TEACHERS.exists():
    app.mount("/assets/presenters", StaticFiles(directory=str(TEACHERS)), name="teacher-presets")




