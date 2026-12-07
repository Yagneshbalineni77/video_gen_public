"""
LTX-2.5 animator — the actual GPU model wrapper for the motion service (runs on the GPU box).

LTX-2.5 (Lightricks, open weights, github.com/Lightricks/LTX-2) is the model we locked for the
single A100 40GB: 22B DiT, closest blind-vote score to Veo 3.1 Fast of anything that fits the
card, native 24fps and clips up to 20s — so we keep the pipeline's 8s clips unchanged.

Like avatar_service/musetalk.py it SHELLS OUT to the official `ltx_pipelines` CLI instead of
importing internals, so upgrading the model is just repointing paths. Two modes:

    quality  ltx_pipelines.ti2vid_two_stages   dev transformer + distilled LoRA, CFG on →
                                               the negative prompt WORKS (our no-text list needs it)
    fast     ltx_pipelines.distilled           fixed 8+4 steps, CFG=1 → negatives are IGNORED

On 40GB the bf16 transformer (~44GB) + Gemma-4 12B text encoder (~24GB) do not fit together, so
the defaults are `--quantization fp8-cast` (weights stored FP8, computed in bf16 — works on
Ampere, saves memory not time) and `--offload cpu` (stream weights from RAM). The INT8 files on
the HF repo are ComfyUI-only; the official CLI does not load them.

Every location is env-configurable:
    LTX_DIR            clone of Lightricks/LTX-2                    (default /opt/LTX-2)
    LTX_PYTHON         python of its uv venv                        (default $LTX_DIR/.venv/bin/python)
    LTX_WEIGHTS_DIR    where setup.sh downloaded Lightricks/LTX-2.5 (default /opt/dextora-motion/weights/ltx-2.5)
    LTX_QUANTIZATION   fp8-cast | fp8-scaled-mm | none              (default fp8-cast; scaled-mm needs Hopper)
    LTX_OFFLOAD        none | cpu | disk                            (default cpu — needed on 40GB)
    LTX_EXTRA_ARGS     appended verbatim, e.g. "--compile"          (default empty)
"""
from __future__ import annotations

import logging
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("motion_service.ltx")

MODULES = {"quality": "ltx_pipelines.ti2vid_two_stages", "fast": "ltx_pipelines.distilled"}

# weight files by role, as named on huggingface.co/Lightricks/LTX-2.5
WEIGHT_FILES = {
    "dev": "ltx-2.5-22b-dev-transformer-bf16.safetensors",
    "distilled": "ltx-2.5-22b-distilled-transformer-bf16.safetensors",
    "distilled_lora": "ltx-2.5-22b-distilled-lora-450-bf16.safetensors",
    "text_encoder": "gemma4-12b-with-proj-ltx-2.5-bf16.safetensors",
    "video_vae": "ltx-2.5-video-vae-bf16.safetensors",
    "audio_vae": "ltx-2.5-audio-vae-bf16.safetensors",
    "upsampler": "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
}


def snap_frames(seconds: float, fps: float) -> int:
    """LTX needs num_frames % 8 == 1. 8s @ 24fps → 193 (8.04s); Phase 4 trims to the narration."""
    n = max(9, round(seconds * fps))
    return ((n - 1 + 7) // 8) * 8 + 1


def snap_dim(px: int) -> int:
    """Width/height must be divisible by 64 per the CLI's --help (720 → 704, 1080 → 1024)."""
    return max(256, (int(px) // 64) * 64)


class LTXAnimator:
    name = "ltx-2.5"

    def __init__(self) -> None:
        self.repo = Path(os.environ.get("LTX_DIR", "/opt/LTX-2"))
        self.python = os.environ.get("LTX_PYTHON", str(self.repo / ".venv" / "bin" / "python"))
        self.weights = Path(os.environ.get("LTX_WEIGHTS_DIR", "/opt/dextora-motion/weights/ltx-2.5"))
        self.quant = os.environ.get("LTX_QUANTIZATION", "fp8-cast")
        self.offload = os.environ.get("LTX_OFFLOAD", "cpu")
        self.extra = shlex.split(os.environ.get("LTX_EXTRA_ARGS", ""))

    def weight(self, role: str) -> Path:
        """Find a weight file by name anywhere under LTX_WEIGHTS_DIR, so the HF repo's folder
        layout (flat or diffusion_models/ vae/ …) doesn't matter."""
        fname = WEIGHT_FILES[role]
        direct = self.weights / fname
        if direct.exists():
            return direct
        hits = list(self.weights.rglob(fname))
        if not hits:
            raise FileNotFoundError(f"{fname} not found under {self.weights} — run setup.sh")
        return hits[0]

    def missing_weights(self, mode: str) -> list[str]:
        roles = ["text_encoder", "video_vae", "audio_vae", "upsampler"]
        roles += ["dev", "distilled_lora"] if mode == "quality" else ["distilled"]
        out = []
        for r in roles:
            try:
                self.weight(r)
            except FileNotFoundError:
                out.append(WEIGHT_FILES[r])
        return out

    def build_cmd(self, *, mode: str, image: Path | None, prompt: str, negative: str,
                  width: int, height: int, num_frames: int, fps: float, seed: int,
                  out: Path) -> list[str]:
        if mode not in MODULES:
            raise ValueError(f"mode must be one of {sorted(MODULES)}, got {mode!r}")
        cmd = [self.python, "-m", MODULES[mode]]
        if mode == "quality":
            cmd += ["--transformer-path", str(self.weight("dev")),
                    "--distilled-lora", str(self.weight("distilled_lora"))]
        else:
            cmd += ["--transformer-path", str(self.weight("distilled"))]
        cmd += [
            "--text-encoder-path", str(self.weight("text_encoder")),
            "--video-vae-path", str(self.weight("video_vae")),
            "--audio-vae-path", str(self.weight("audio_vae")),
            "--spatial-upsampler-path", str(self.weight("upsampler")),
            "--prompt", prompt,
            "--width", str(width), "--height", str(height),
            "--num-frames", str(num_frames), "--frame-rate", f"{fps:g}",
            "--seed", str(seed),
            "--output-path", str(out),
        ]
        if image is not None:
            cmd += ["--image", str(image), "0", "1.0"]      # PATH FRAME_IDX STRENGTH → first frame
        if mode == "quality" and negative:
            cmd += ["--negative-prompt", negative]
        if self.quant and self.quant != "none":
            cmd += ["--quantization", self.quant]
        if self.offload and self.offload != "none":
            cmd += ["--offload", self.offload]
        return cmd + self.extra

    def animate(self, *, image: Path | None, prompt: str, negative: str, dest: Path,
                seconds: float = 8.0, width: int = 1280, height: int = 704, fps: float = 24.0,
                seed: int = 42, mode: str = "quality", audio: Path | None = None) -> Path:
        # `audio` (lip-sync guide) is an H3 feature; LTX's i2v pipelines don't take it.
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "clip.mp4"
            cmd = self.build_cmd(mode=mode, image=image, prompt=prompt, negative=negative,
                                 width=snap_dim(width), height=snap_dim(height),
                                 num_frames=snap_frames(seconds, fps), fps=fps, seed=seed, out=out)
            if mode == "fast" and negative:
                log.info("fast mode: distilled pipeline runs CFG=1 — negative prompt ignored")
            log.info("LTX: %s", " ".join(shlex.quote(c) for c in cmd[:3]) + " …")
            env = {**os.environ, "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
            proc = subprocess.run(cmd, cwd=str(self.repo), capture_output=True, text=True, env=env)
            if proc.returncode != 0:
                tail = proc.stderr[-2500:] or proc.stdout[-2500:]
                raise RuntimeError(f"LTX {mode} failed (exit {proc.returncode}):\n{tail}")
            if not out.exists() or out.stat().st_size < 1024:
                raise RuntimeError("LTX produced no video")
            dest.parent.mkdir(parents=True, exist_ok=True)
            out.replace(dest)
        return dest

    def selfcheck(self) -> dict:
        """Run each pipeline's --help and confirm every flag we pass exists. The CLI is newer than
        this code was written against — run GET /selfcheck once after setup before benchmarking."""
        want = {"--transformer-path", "--text-encoder-path", "--video-vae-path", "--audio-vae-path",
                "--spatial-upsampler-path", "--prompt", "--width", "--height", "--num-frames",
                "--frame-rate", "--seed", "--output-path", "--image", "--quantization", "--offload"}
        report = {}
        for mode, module in MODULES.items():
            need = want | ({"--negative-prompt", "--distilled-lora"} if mode == "quality" else set())
            try:
                h = subprocess.run([self.python, "-m", module, "--help"], cwd=str(self.repo),
                                   capture_output=True, text=True, timeout=300)
                text = h.stdout + h.stderr
                report[mode] = {"module": module, "exit": h.returncode,
                                "missing_flags": sorted(f for f in need if f not in text),
                                "missing_weights": self.missing_weights(mode)}
            except Exception as exc:
                report[mode] = {"module": module, "error": f"{type(exc).__name__}: {exc}"}
        return report
