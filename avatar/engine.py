"""
Avatar animation engine — avatar photo + narration audio → lipsynced talking head.

This is the ONLY GPU-dependent step in the whole talking-avatar pipeline. It is
isolated behind the `AvatarEngine` interface so the rest of the product (avatar
prep, compositing, the reel) is pure CPU + ffmpeg and can be built/tested today.

Implementations
---------------
RemoteWanAvatarEngine   Production. Calls the Wan / InfiniteTalk microservice
                        running on the GPU box:  POST {url}/talk  (multipart:
                        image + audio) → mp4. See avatar_service/ for that server.

PlaceholderAvatarEngine No GPU required. Fakes a gentle "talking" head-bob from
                        the still portrait, muxed with the narration, so the FULL
                        reel pipeline (prep → animate → composite) runs and can be
                        reviewed before the GPU server exists. Swapping to the real
                        engine is a single env var:  AVATAR_ENGINE=remote.

Both return a silent-safe mp4 whose visuals are driven by the SAME narration wav
that becomes the final reel's audio track — which is exactly why the lipsync and
the voice can never drift apart.
"""
from __future__ import annotations

import abc
import logging
from pathlib import Path

from utils.ffmpeg_helpers import probe_duration, run_ffmpeg

log = logging.getLogger(__name__)


class AvatarEngine(abc.ABC):
    """photo + audio → talking-head mp4."""

    name = "base"

    @abc.abstractmethod
    def animate(self, portrait: Path, audio: Path, dest: Path, resolution: int = 480) -> Path:
        """Render a lipsynced talking head of `portrait` speaking `audio` to `dest`.

        `portrait` is a clean square RGB image; `audio` is a mono wav. The result
        should be roughly the same duration as `audio`. Returns `dest`.
        """
        raise NotImplementedError


class RemoteWanAvatarEngine(AvatarEngine):
    """Calls the Wan/InfiniteTalk microservice on the GPU box.

    The service contract (see avatar_service/server.py):
        POST {url}/talk
          multipart: image=<png/jpg>, audio=<wav>, data: resolution=<int>
          → 200 with an mp4 body (the talking head), or non-200 with an error.
    """

    name = "remote-wan"

    def __init__(self, url: str, timeout_sec: int = 900) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout_sec

    def animate(self, portrait: Path, audio: Path, dest: Path, resolution: int = 480) -> Path:
        import requests  # lazy: only needed for the remote path

        log.info("  [avatar] remote render → %s/talk (res=%d)", self.url, resolution)
        with portrait.open("rb") as im, audio.open("rb") as au:
            files = {
                "image": (portrait.name, im, "image/png"),
                "audio": (audio.name, au, "audio/wav"),
            }
            resp = requests.post(
                f"{self.url}/talk", files=files,
                data={"resolution": str(resolution)}, timeout=self.timeout,
            )
        if resp.status_code != 200:
            raise RuntimeError(
                f"avatar service {self.url}/talk returned {resp.status_code}: "
                f"{resp.text[:300]}"
            )
        dest.write_bytes(resp.content)
        if not dest.exists() or dest.stat().st_size < 1024:
            raise RuntimeError("avatar service returned an empty/invalid video")
        log.info("  [avatar] remote clip received (%.1f MB)", dest.stat().st_size / 1e6)
        return dest


class PlaceholderAvatarEngine(AvatarEngine):
    """CPU stand-in: animates the still portrait with a subtle talking head-bob and
    muxes the narration. Not real lipsync — it exists so the reel layout, bubble
    compositing and timing can be built and reviewed before the GPU box is live."""

    name = "placeholder"

    def animate(self, portrait: Path, audio: Path, dest: Path, resolution: int = 480) -> Path:
        dur = probe_duration(audio)
        S = max(256, resolution)
        # square the portrait, then a gentle 1.6 Hz vertical bob so it reads as a
        # person speaking; loop the still, end exactly with the narration (-shortest).
        vf = (
            f"scale={S}:{S}:force_original_aspect_ratio=increase,crop={S}:{S},setsar=1,"
            f"crop=w=iw:h=ih-16:x=0:y='8+8*sin(2*PI*t*1.6)',"
            f"scale={S}:{S},fps=25,format=yuv420p"
        )
        run_ffmpeg(
            [
                "-loop", "1", "-i", str(portrait),
                "-i", str(audio),
                "-vf", vf,
                "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                "-t", f"{dur:.3f}", "-shortest",
                str(dest),
            ],
            desc="placeholder avatar",
        )
        log.info("  [avatar] placeholder talking head (%.1fs) — swap AVATAR_ENGINE=remote for real lipsync", dur)
        return dest


def build_engine(settings=None) -> AvatarEngine:
    """Pick the engine from settings. AVATAR_ENGINE=remote uses the GPU service;
    anything else (default) uses the CPU placeholder."""
    if settings is None:
        from config import settings as settings  # noqa: PLW0127
    if getattr(settings, "AVATAR_ENGINE", "placeholder").lower() == "remote":
        return RemoteWanAvatarEngine(settings.AVATAR_SERVICE_URL, settings.AVATAR_TIMEOUT_SEC)
    return PlaceholderAvatarEngine()
