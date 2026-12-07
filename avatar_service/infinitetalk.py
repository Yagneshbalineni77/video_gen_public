"""
InfiniteTalk animator — the actual GPU model wrapper (runs on the GPU box).

InfiniteTalk (github.com/MeiGen-AI/InfiniteTalk) is a Wan-based, audio-driven
talking-avatar model built for LONG videos from a single image — exactly our reel
use case, and it runs on a 24 GB card at 480p. This wraps its inference script so
the microservice can call one method.

It shells out to InfiniteTalk's `generate_infinitetalk.py` (rather than importing
its internals) so upgrading the model is just repointing paths. All locations are
env-configurable — set them in setup.sh / the service's environment:

    INFINITETALK_DIR   clone of the InfiniteTalk repo (has generate_infinitetalk.py)
    WAN_CKPT_DIR       Wan2.1-I2V-14B-480P base weights
    WAV2VEC_DIR        chinese-wav2vec2-base (audio encoder)
    INFT_WEIGHTS_DIR   InfiniteTalk single/multi weights
    INFT_STEPS         sampling steps (default 40; lower = faster/rougher)
    INFT_NUM_PERSISTENT_PARAMS  DiT params kept resident in VRAM (0 = stream all, slowest)
    INFT_QUANT         'fp8' or 'int8' — quantized model, much lighter to load/run
    INFT_QUANT_DIR     path to the matching quant_models/*.safetensors
    INFT_LORA_DIR      step-distilled LoRA (FusioniX/lightx2v) — cuts 40 steps to 4-8.
                       Mutually exclusive with INFT_QUANT (upstream ignores the LoRA
                       if quant is set) — leave INFT_QUANT unset when using this.
    INFT_LORA_SCALE    LoRA strength (default 1.0)
    INFT_PYTHON        python interpreter of the model venv (default: python)
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("avatar_service.infinitetalk")

_DEFAULT_PROMPT = (
    "A person looks directly at the camera and speaks naturally to the viewer, "
    "clear facial expressions, subtle natural head movement, steady framing."
)


class InfiniteTalkAnimator:
    def __init__(self) -> None:
        self.repo = Path(os.environ.get("INFINITETALK_DIR", "/opt/InfiniteTalk"))
        self.wan_ckpt = os.environ.get("WAN_CKPT_DIR", "weights/Wan2.1-I2V-14B-480P")
        self.wav2vec = os.environ.get("WAV2VEC_DIR", "weights/chinese-wav2vec2-base")
        self.inft_weights = os.environ.get("INFT_WEIGHTS_DIR", "weights/InfiniteTalk/single/infinitetalk.safetensors")
        self.steps = os.environ.get("INFT_STEPS", "40")
        # 0 = stream DiT params from CPU instead of holding them all resident — needed to
        # fit the 14B model in a 24GB L4's VRAM + our system RAM without OOM-killing.
        self.persistent_params = os.environ.get("INFT_NUM_PERSISTENT_PARAMS", "0")
        # fp8/int8 quant skips loading the ~62GB fp32 base checkpoint entirely (loads
        # the DiT on the 'meta' device and requantizes straight from quant_dir) — the
        # documented fix when full-precision loading OOMs a 24GB-class GPU box.
        self.quant = os.environ.get("INFT_QUANT") or None
        self.quant_dir = os.environ.get("INFT_QUANT_DIR") or None
        self.python = os.environ.get("INFT_PYTHON", "python")
        self.script = self.repo / "generate_infinitetalk.py"
        if not self.script.exists():
            log.warning("generate_infinitetalk.py not found at %s — set INFINITETALK_DIR", self.script)

    def animate(self, image: Path, audio: Path, dest: Path, resolution: int = 480) -> Path:
        """Render `image` speaking `audio` → `dest` mp4."""
        size = "infinitetalk-480" if int(resolution) <= 480 else "infinitetalk-720"
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            # InfiniteTalk takes a small input json describing the conditioning
            input_json = td / "input.json"
            input_json.write_text(json.dumps({
                "prompt": _DEFAULT_PROMPT,
                "cond_video": str(image.resolve()),
                "cond_audio": {"person1": str(audio.resolve())},
            }), encoding="utf-8")
            save_base = td / "out"  # the script appends .mp4

            cmd = [
                self.python, str(self.script),
                "--ckpt_dir", self.wan_ckpt,
                "--wav2vec_dir", self.wav2vec,
                "--infinitetalk_dir", self.inft_weights,
                "--input_json", str(input_json),
                "--size", size,
                "--sample_steps", str(self.steps),
                "--mode", "streaming",           # long-form audio → variable length
                "--motion_frame", "9",
                "--num_persistent_param_in_dit", str(self.persistent_params),
                "--save_file", str(save_base),
            ]
            if self.quant and self.quant_dir:
                cmd += ["--quant", self.quant, "--quant_dir", self.quant_dir]
            log.info("InfiniteTalk: %s", " ".join(cmd))
            proc = subprocess.run(cmd, cwd=str(self.repo), capture_output=True, text=True)
            if proc.returncode != 0:
                tail = proc.stderr[-2000:] or proc.stdout[-2000:]
                raise RuntimeError(f"generate_infinitetalk.py failed (exit {proc.returncode}):\n{tail}")

            produced = Path(f"{save_base}.mp4")
            if not produced.exists():
                # some versions save into the cwd; find the newest mp4 as a fallback
                cands = sorted(td.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
                if not cands:
                    raise RuntimeError("InfiniteTalk produced no mp4")
                produced = cands[-1]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(produced), str(dest))
        log.info("talking head → %s", dest)
        return dest
