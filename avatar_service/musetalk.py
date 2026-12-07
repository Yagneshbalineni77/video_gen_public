"""
MuseTalk animator — the actual GPU model wrapper (runs on the GPU box).

MuseTalk (github.com/TMElyralab/MuseTalk) is a lightweight, purpose-built lipsync
model: it modifies only the mouth/lower-face region in latent space with a single
UNet forward pass (not iterative diffusion), so it renders in ~1-2 minutes on a
24GB L4 instead of the hours InfiniteTalk/Wan needed for the same clip. It also
composites back onto the source photo at full resolution (no downscale to 480p).

It shells out to MuseTalk's `scripts.inference` (rather than importing its
internals) so upgrading the model is just repointing paths. All locations are
env-configurable — set them in the service's environment:

    MUSETALK_DIR          clone of the MuseTalk repo (has scripts/inference.py)
    MUSETALK_PYTHON       python interpreter of the MuseTalk venv (default: python)
    MUSETALK_UNET_PATH    models/musetalkV15/unet.pth (or models/musetalk/pytorch_model.bin for v1.0)
    MUSETALK_UNET_CONFIG  models/musetalkV15/musetalk.json
    MUSETALK_VERSION      'v15' (default, recommended) or 'v1'
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("avatar_service.musetalk")


class MuseTalkAnimator:
    def __init__(self) -> None:
        self.repo = Path(os.environ.get("MUSETALK_DIR", "/opt/MuseTalk"))
        self.python = os.environ.get("MUSETALK_PYTHON", "python")
        self.unet_path = os.environ.get("MUSETALK_UNET_PATH", "models/musetalkV15/unet.pth")
        self.unet_config = os.environ.get("MUSETALK_UNET_CONFIG", "models/musetalkV15/musetalk.json")
        self.version = os.environ.get("MUSETALK_VERSION", "v15")
        self.script = self.repo / "scripts" / "inference.py"
        if not self.script.exists():
            log.warning("scripts/inference.py not found at %s — set MUSETALK_DIR", self.script)

    def animate(self, image: Path, audio: Path, dest: Path, resolution: int = 480) -> Path:
        """Render `image` speaking `audio` → `dest` mp4.

        `resolution` is accepted for interface parity with other engines but is
        unused — MuseTalk composites back onto the source photo at its native
        resolution rather than a fixed preset.
        """
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            result_dir = td / "results"
            config_path = td / "task.yaml"
            config_path.write_text(
                f'task_0:\n  video_path: "{image.resolve()}"\n  audio_path: "{audio.resolve()}"\n',
                encoding="utf-8",
            )
            out_name = "talking_head.mp4"

            cmd = [
                self.python, "-m", "scripts.inference",
                "--inference_config", str(config_path),
                "--result_dir", str(result_dir),
                "--unet_model_path", self.unet_path,
                "--unet_config", self.unet_config,
                "--version", self.version,
                "--output_vid_name", out_name,
            ]
            log.info("MuseTalk: %s", " ".join(cmd))
            proc = subprocess.run(cmd, cwd=str(self.repo), capture_output=True, text=True)
            if proc.returncode != 0:
                tail = proc.stderr[-2000:] or proc.stdout[-2000:]
                raise RuntimeError(f"MuseTalk inference failed (exit {proc.returncode}):\n{tail}")

            produced = result_dir / self.version / out_name
            if not produced.exists():
                cands = sorted(result_dir.rglob("*.mp4"), key=lambda p: p.stat().st_mtime)
                if not cands:
                    raise RuntimeError("MuseTalk produced no mp4")
                produced = cands[-1]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(produced), str(dest))
        log.info("talking head → %s", dest)
        return dest
