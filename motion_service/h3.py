"""
MiniMax H3 animator — drives a local ComfyUI server running the official H3 image-to-video graph.

Why H3: the only open-weights image-to-video model that beats Veo 3.1 in blind votes (Artificial
Analysis I2V arena: H3 1181 vs Veo 3.1 1082 vs LTX-2.5 Fast 1036, with-audio board). On the A100
80GB it runs at FULL precision: the pruned bf16 transformer (40 GB) and the bf16 Qwen3-VL-32B text
encoder (51.5 GB) never need the GPU at the same time, and ComfyUI swaps them through the 167 GB RAM.

The graph mirrors Comfy-Org/workflow_templates video_minimax_h3_i2v.json (subgraph
"Image to Video (MiniMax H3)"): UNETLoader → [turbo LoRA] → BasicScheduler(simple) +
KSamplerSelect(res_multistep) + BasicGuider → SamplerCustomAdvanced → VAEDecode → CreateVideo.
H3 uses NO negative prompt (BasicGuider, no CFG): the no-text rule must live in the prompt.

Lip-sync: pass `audio` and the dialogue wav is anchored at frame 0 with MiniMaxH3AddGuide — H3
generates video+audio jointly, so the faces are animated TO our own voice track. The returned mp4
is silent-safe (Phase 4 / story assembly always lays our narration over it).

Open-source limits: 768 px short edge (1344x768 / 768x1344), 24 fps, frames on the 17k+5 grid,
trained range ~124-362 frames (5-15 s). Licence: MiniMax Community Licence — self-hosting is
excluded in the US/EU/UK/South Korea without authorisation; this box runs in Singapore.

Env:
    COMFY_URL          ComfyUI server                  (default http://127.0.0.1:8188)
    H3_UNET            diffusion model file            (default minimax_h3_fl2va_pruned_bf16.safetensors)
    H3_TEXT_ENCODER    Qwen3-VL encoder file           (default qwen3vl_32b_minimax_h3_bf16.safetensors)
    H3_VIDEO_VAE / H3_AUDIO_VAE                        (defaults: the fp16 / fp32 files)
    H3_TURBO_LORA      8-step LoRA used when mode=fast
    H3_STEPS           steps in quality mode           (default 20, as the template)
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

log = logging.getLogger("motion_service.h3")

FPS = 24


def snap_length(seconds: float) -> int:
    """Frame count on H3's 17k+5 grid (same formula as the template's ComfyMathExpression)."""
    n = max(5, round(seconds * FPS))
    return n + (5 - n % 17) % 17


def snap32(px: int) -> int:
    return max(32, (int(px) // 32) * 32)


class H3Animator:
    name = "minimax-h3"

    def __init__(self) -> None:
        self.url = os.environ.get("COMFY_URL", "http://127.0.0.1:8188").rstrip("/")
        self.unet = os.environ.get("H3_UNET", "minimax_h3_fl2va_pruned_bf16.safetensors")
        self.text_encoder = os.environ.get("H3_TEXT_ENCODER", "qwen3vl_32b_minimax_h3_bf16.safetensors")
        self.video_vae = os.environ.get("H3_VIDEO_VAE", "minimax_h3_video_vae_fp16.safetensors")
        self.audio_vae = os.environ.get("H3_AUDIO_VAE", "minimax_h3_audio_vae_fp32.safetensors")
        self.turbo_lora = os.environ.get("H3_TURBO_LORA", "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors")
        self.steps = int(os.environ.get("H3_STEPS", "20"))

    # ── ComfyUI HTTP ──────────────────────────────────────────────────────────
    def _req(self, path: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 60):
        req = urllib.request.Request(f"{self.url}{path}", data=data, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def _upload(self, path: Path) -> str:
        """POST /upload/image works for any input file (LoadAudio reads the same input dir)."""
        boundary = uuid.uuid4().hex
        name = f"dx_{uuid.uuid4().hex[:10]}{path.suffix}"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + \
               (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue"
                f"\r\n--{boundary}--\r\n").encode()
        out = json.loads(self._req("/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}))
        return out["name"]

    def build_graph(self, *, prompt: str, image_name: str | None, audio_name: str | None,
                    width: int, height: int, length: int, seed: int, turbo: bool, prefix: str) -> dict:
        g: dict[str, dict] = {
            "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": self.unet, "weight_dtype": "default"}},
            "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": self.text_encoder, "type": "minimax", "device": "default"}},
            "vae": {"class_type": "VAELoader", "inputs": {"vae_name": self.video_vae}},
            "avae": {"class_type": "VAELoader", "inputs": {"vae_name": self.audio_vae}},
            "i2v": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {
                "clip": ["clip", 0], "vae": ["vae", 0], "prompt": prompt,
                "width": width, "height": height, "length": length}},
            "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
            "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
            "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sca", 0], "vae": ["vae", 0]}},
            "adecode": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["sca", 0], "vae": ["avae", 0]}},
            "video": {"class_type": "CreateVideo", "inputs": {"images": ["decode", 0], "audio": ["adecode", 0], "fps": FPS}},
            # format as a plain string → SaveVideo picks codec "auto" (H.264) itself; passing codec as a
            # string would crash it (it expects the DynamicCombo dict)
            "save": {"class_type": "SaveVideo", "inputs": {"video": ["video", 0], "filename_prefix": prefix,
                                                           "format": "mp4"}},
        }
        model = ["unet", 0]
        if turbo:
            g["lora"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
                "model": model, "lora_name": self.turbo_lora, "strength_model": 1.0}}
            model = ["lora", 0]
        g["sched"] = {"class_type": "BasicScheduler", "inputs": {
            "model": model, "scheduler": "simple", "steps": 8 if turbo else self.steps, "denoise": 1.0}}
        if image_name:
            g["img"] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
            g["i2v"]["inputs"]["first_frame"] = ["img", 0]
        cond = ["i2v", 0]
        if audio_name:   # lip-sync: anchor OUR dialogue at frame 0
            g["aud"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_name}}
            g["guide"] = {"class_type": "MiniMaxH3AddGuide", "inputs": {
                "positive": cond, "latent": ["i2v", 1], "audio_vae": ["avae", 0],
                "audio": ["aud", 0], "frame_idx": 0}}
            cond = ["guide", 0]
        g["guider"] = {"class_type": "BasicGuider", "inputs": {"model": model, "conditioning": cond}}
        g["sca"] = {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["noise", 0], "guider": ["guider", 0], "sampler": ["sampler", 0],
            "sigmas": ["sched", 0], "latent_image": ["i2v", 1]}}
        return g

    def animate(self, *, image: Path | None, prompt: str, negative: str, dest: Path,
                seconds: float = 8.0, width: int = 1344, height: int = 768, fps: float = 24.0,
                seed: int = 42, mode: str = "quality", audio: Path | None = None) -> Path:
        if negative:
            log.info("H3 has no negative prompt (BasicGuider) — negatives ignored; keep rules in the prompt")
        image_name = self._upload(image) if image is not None else None
        audio_name = self._upload(audio) if audio is not None else None
        prefix = f"dextora/{uuid.uuid4().hex[:12]}"
        graph = self.build_graph(prompt=prompt, image_name=image_name, audio_name=audio_name,
                                 width=snap32(width), height=snap32(height), length=snap_length(seconds),
                                 seed=seed, turbo=(mode == "fast"), prefix=prefix)
        try:
            resp = json.loads(self._req("/prompt", json.dumps({"prompt": graph, "client_id": "dextora"}).encode(),
                                        {"Content-Type": "application/json"}))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ComfyUI rejected the graph: {e.read()[:1500]!r}") from e
        pid = resp["prompt_id"]
        t0 = time.time()
        while True:
            hist = json.loads(self._req(f"/history/{pid}"))
            if pid in hist:
                entry = hist[pid]
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    msgs = [m for m in status.get("messages", []) if m[0] == "execution_error"]
                    raise RuntimeError(f"H3 render failed: {json.dumps(msgs)[:1500]}")
                if status.get("completed"):
                    break
            if time.time() - t0 > 3600:
                raise TimeoutError("H3 render exceeded 60 min")
            time.sleep(3)
        for node_out in entry["outputs"].values():
            for key in ("videos", "images", "gifs"):
                for f in node_out.get(key, []):
                    if str(f.get("filename", "")).endswith((".mp4", ".webm", ".mov")):
                        q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""),
                                                    "type": f.get("type", "output")})
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(self._req(f"/view?{q}", timeout=300))
                        return dest
        raise RuntimeError(f"H3 finished but produced no video: {json.dumps(entry['outputs'])[:800]}")

    def selfcheck(self) -> dict:
        try:
            info = json.loads(self._req("/object_info/MiniMaxH3ImageToVideo"))
            models = {k: json.loads(self._req(f"/models/{k}")) for k in ("diffusion_models", "text_encoders", "vae", "loras")}
            need = {"diffusion_models": self.unet, "text_encoders": self.text_encoder,
                    "vae": self.video_vae, "loras": self.turbo_lora}
            missing = [f"{k}/{v}" for k, v in need.items() if v not in models[k]]
            if self.audio_vae not in models["vae"]:
                missing.append(f"vae/{self.audio_vae}")
            return {"comfy": self.url, "node_ok": "MiniMaxH3ImageToVideo" in info, "missing_weights": missing}
        except Exception as exc:
            return {"comfy": self.url, "error": f"{type(exc).__name__}: {exc}"}
