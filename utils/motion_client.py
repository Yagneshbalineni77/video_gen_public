"""
Client for the self-hosted motion service (motion_service/ on the GPU box) — the Veo replacement
under test. Contract: POST {url}/i2v  multipart image + form fields → mp4 body.

Used by pipeline/phase3_assets.py when MOTION_ENGINE=selfhost, and by tools/motion_benchmark.py.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)


class MotionServiceError(RuntimeError):
    """The GPU service failed or is unreachable."""


def pick(urls: str) -> str:
    """MOTION_SERVICE_URL may list several GPU servers ("http://a:8700,http://b:8700"): a clip goes to one that is
    idle (its /health says busy=false), else to the first that answers. One server: unchanged."""
    import random
    import requests
    cands = [u.strip() for u in str(urls).split(",") if u.strip()]
    if len(cands) <= 1:
        return cands[0] if cands else urls
    random.shuffle(cands)                          # spread equal choices across servers
    alive = []
    for u in cands:
        try:
            h = requests.get(f"{u.rstrip('/')}/health", timeout=5).json()
            if h.get("ok") and not h.get("busy"):
                return u
            if h.get("ok"):
                alive.append(u)
        except Exception:
            continue
    return alive[0] if alive else cands[0]


def render_clip(url: str, *, prompt: str, dest: Path, image: Path | None = None,
                negative: str = "", seconds: float = 8.0, mode: str = "quality",
                width: int = 1280, height: int = 704, seed: int = 42,
                timeout: int = 1800, audio: Path | None = None) -> dict:
    """Render one clip → dest. Returns {"render_sec", "wall_sec", "model", "mode"}.
    `audio` (H3 only): dialogue wav anchored at frame 0 so the faces lip-sync to it."""
    import requests  # lazy, as in avatar/engine.py

    url = pick(url)

    data = {"prompt": prompt, "negative_prompt": negative, "seconds": str(seconds),
            "mode": mode, "width": str(width), "height": str(height), "seed": str(seed)}
    t0 = time.time()
    files = {}
    try:
        if image is not None:
            files["image"] = (image.name, image.read_bytes(), "image/png")
        if audio is not None:
            files["audio"] = (audio.name, audio.read_bytes(), "audio/wav")
        resp = requests.post(f"{url.rstrip('/')}/i2v", data=data, timeout=timeout, files=files or None)
    except requests.RequestException as exc:
        raise MotionServiceError(f"motion service {url} unreachable: {exc}") from exc
    if resp.status_code != 200:
        raise MotionServiceError(f"motion service returned {resp.status_code}: {resp.text[:400]}")
    if len(resp.content) < 1024:
        raise MotionServiceError("motion service returned an empty/invalid video")
    dest.write_bytes(resp.content)
    try:                                           # per-video spend (utils/usage → cost.json)
        from utils import usage
        usage.add_gpu(float(resp.headers.get("X-Render-Seconds", "0") or 0))
    except Exception:
        pass
    return {"render_sec": float(resp.headers.get("X-Render-Seconds", "nan")),
            "wall_sec": round(time.time() - t0, 1),
            "model": resp.headers.get("X-Motion-Model", "?"), "mode": resp.headers.get("X-Motion-Mode", mode)}
