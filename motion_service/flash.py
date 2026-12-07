"""
Two cheaper MiniMax H3 variants behind the same /i2v contract as H3Animator (test box: 1x L4 24 GB, 16 GB RAM).

MOTION_MODEL=flash  HyperFlow H3 Flash (Video Rebirth): H3 pruned to 13.7B + W8A8 INT8, 4/6/8 steps, no CFG.
                    Graph = ComfyUI-HyperFlow-Flash example_workflows/api/hyperflow_i2v_int8_api.json:
                    HyperFlowLoader → HyperFlowSigmas(steps) + KSamplerSelect(euler) + BasicGuider → VAEDecode(fp16).
MOTION_MODEL=pih3   pi-H3 1.5 (Lakonik): 2/4-step DWD adapter on the pruned INT8 FL2VA base; DWD predicts the
                    frames directly, so the video skips the VAE decoder.
                    Graph = ComfyUI-piFlow workflows/pi-H3-1_5-DWD.json: UNETLoader → Load LakonLab Adapter →
                    MiniMaxH3SigmaShift(12, 3) → pi-Flow Scheduler(steps, 0, 1.0, 0.5) + euler → DWD Decode.
                    Attention is DENSE here: the workflow's built-in Sol-Attn node "visibly degrades pi-H3" (its
                    README) and the recommended Spark-Attn kernel is not installed on this box.

Both share H3's text encoder (Qwen3-VL-32B nvfp4 AWQ, 15.7 GB) and audio VAE, and keep H3's limits: 768 px short
edge, 24 fps, frames on the 17k+5 grid. Licence: MiniMax H3 Community License (Singapore box: allowed).

Env: FLASH_UNET, FLASH_STEPS (6), PIH3_UNET, PIH3_ADAPTER, PIH3_STEPS (2), H3_TEXT_ENCODER, H3_AUDIO_VAE,
     FLASH_VIDEO_VAE (fp16, decode), PIH3_VIDEO_VAE (int8, first-frame encode only).
"""
from __future__ import annotations

import os

from h3 import FPS, H3Animator


def _common(self, g: dict, prompt: str, image_name: str | None, width: int, height: int, length: int,
            seed: int, video_vae: str) -> None:
    g["clip"] = {"class_type": "CLIPLoader", "inputs": {"clip_name": self.text_encoder, "type": "minimax",
                                                        "device": "default"}}
    g["vae"] = {"class_type": "VAELoader", "inputs": {"vae_name": video_vae}}
    g["avae"] = {"class_type": "VAELoader", "inputs": {"vae_name": self.audio_vae}}
    g["i2v"] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": {
        "clip": ["clip", 0], "vae": ["vae", 0], "prompt": prompt, "width": width, "height": height, "length": length}}
    if image_name:
        g["img"] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
        g["i2v"]["inputs"]["first_frame"] = ["img", 0]
    g["noise"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    g["sampler"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
    g["adecode"] = {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["sca", 0], "vae": ["avae", 0]}}


def _tail(g: dict, model: list, sigmas: list, images: list, prefix: str) -> dict:
    g["guider"] = {"class_type": "BasicGuider", "inputs": {"model": model, "conditioning": ["i2v", 0]}}
    g["sca"] = {"class_type": "SamplerCustomAdvanced", "inputs": {
        "noise": ["noise", 0], "guider": ["guider", 0], "sampler": ["sampler", 0], "sigmas": sigmas,
        "latent_image": ["i2v", 1]}}
    g["video"] = {"class_type": "CreateVideo", "inputs": {"images": images, "audio": ["adecode", 0], "fps": FPS}}
    g["save"] = {"class_type": "SaveVideo", "inputs": {"video": ["video", 0], "filename_prefix": prefix,
                                                       "format": "mp4"}}
    return g


class FlashAnimator(H3Animator):
    name = "minimax-h3-hyperflow-flash"

    def __init__(self) -> None:
        super().__init__()
        self.text_encoder = os.environ.get("H3_TEXT_ENCODER", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")
        self.unet = os.environ.get("FLASH_UNET", "minimax_h3_fl2va_hyperflow_flash_14b-int8_convrot.safetensors")
        self.video_vae = os.environ.get("FLASH_VIDEO_VAE", "minimax_h3_video_vae_fp16.safetensors")
        self.steps = int(os.environ.get("FLASH_STEPS", "6"))

    def build_graph(self, *, prompt, image_name, audio_name, width, height, length, seed, turbo, prefix) -> dict:
        if audio_name:
            raise ValueError("audio guide is not wired for the Flash test")
        g: dict[str, dict] = {"unet": {"class_type": "HyperFlowLoader", "inputs": {"unet_name": self.unet}}}
        _common(self, g, prompt, image_name, width, height, length, seed, self.video_vae)
        g["sched"] = {"class_type": "HyperFlowSigmas", "inputs": {"model": ["unet", 0],
                                                                  "steps": 4 if turbo else self.steps}}
        g["decode"] = {"class_type": "VAEDecode", "inputs": {"samples": ["sca", 0], "vae": ["vae", 0]}}
        return _tail(g, ["unet", 0], ["sched", 0], ["decode", 0], prefix)

    def selfcheck(self) -> dict:
        return _check(self, "HyperFlowLoader", {"diffusion_models": self.unet})


class PiH3Animator(H3Animator):
    name = "minimax-h3-pi-h3-1.5"

    def __init__(self) -> None:
        super().__init__()
        self.text_encoder = os.environ.get("H3_TEXT_ENCODER", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")
        self.unet = os.environ.get("PIH3_UNET", "minimax_h3_fl2va_pruned_int8_convrot.safetensors")
        self.video_vae = os.environ.get("PIH3_VIDEO_VAE", "minimax_h3_video_vae_int8_convrot.safetensors")
        self.adapter = os.environ.get("PIH3_ADAPTER", "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors")
        self.steps = int(os.environ.get("PIH3_STEPS", "2"))

    def build_graph(self, *, prompt, image_name, audio_name, width, height, length, seed, turbo, prefix) -> dict:
        if audio_name:
            raise ValueError("audio guide is not wired for the pi-H3 test")
        g: dict[str, dict] = {"unet": {"class_type": "UNETLoader", "inputs": {"unet_name": self.unet,
                                                                              "weight_dtype": "default"}}}
        _common(self, g, prompt, image_name, width, height, length, seed, self.video_vae)
        g["adapter"] = {"class_type": "Load LakonLab Adapter", "inputs": {
            "model": ["unet", 0], "adapter_name": self.adapter, "adapter_strength": 1.0}}
        g["shift"] = {"class_type": "MiniMaxH3SigmaShift", "inputs": {
            "model": ["adapter", 0], "shift_video": 12.0, "shift_audio": 3.0}}
        g["sched"] = {"class_type": "pi-Flow Scheduler", "inputs": {
            "model": ["shift", 0], "steps": self.steps, "min_raw_t": 0.0, "max_raw_t": 1.0,
            "final_step_size_scale": 0.5}}
        g["decode"] = {"class_type": "DWD Decode", "inputs": {"samples": ["sca", 0]}}
        return _tail(g, ["shift", 0], ["sched", 0], ["decode", 0], prefix)

    def selfcheck(self) -> dict:
        return _check(self, "Load LakonLab Adapter", {"diffusion_models": self.unet, "loras": self.adapter})


def _check(self, node: str, need: dict) -> dict:
    import json
    try:
        info = json.loads(self._req(f"/object_info/{urllib_quote(node)}"))
        models = {k: json.loads(self._req(f"/models/{k}")) for k in ("diffusion_models", "text_encoders", "vae", "loras")}
        need = dict(need, text_encoders=self.text_encoder)
        missing = [f"{k}/{v}" for k, v in need.items() if v not in models[k]]
        missing += [f"vae/{v}" for v in (self.video_vae, self.audio_vae) if v not in models["vae"]]
        return {"comfy": self.url, "model": self.name, "node_ok": node in info, "missing_weights": missing}
    except Exception as exc:
        return {"comfy": self.url, "error": f"{type(exc).__name__}: {exc}"}


def urllib_quote(s: str) -> str:
    from urllib.parse import quote
    return quote(s)
