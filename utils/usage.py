"""
Per-video spend: every Gemini call's real token counts (text, images, voice, checks) and every GPU second of the
motion service, priced into OUTPUT_DIR/cost.json at the end of a render.

    from utils import usage; usage.install()        # once, at start-up (main.py / tools/resume_render.py)
    ... render ...
    usage.write(out_dir)                             # → cost.json

Prices are US$ per 1M tokens (input, output). They are list prices on 2026-10-14 and approximate; override one
with an env var, e.g. PRICE_GEMINI_3_PRO_IMAGE="2,120". GPU: GPU_HOURLY_USD (default: A100 80GB Spot, Singapore).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

USAGE: list[dict] = []
GPU_SECONDS: list[float] = []
_lock = threading.Lock()

PRICES = {                                   # (input, output) US$ per 1M tokens
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3.5-flash": (0.50, 3.00),
    "gemini-3.1-pro-preview": (2.00, 12.00),
    "gemini-3-pro-image": (2.00, 120.00),    # image output tokens (~1,120 per image ≈ $0.134)
    "gemini-2.5-pro-preview-tts": (1.00, 20.00),
    "gemini-2.5-flash-preview-tts": (0.50, 10.00),
}
FX = float(os.getenv("USD_INR", "85"))


def _price(model: str) -> tuple[float, float]:
    env = os.getenv("PRICE_" + model.upper().replace("-", "_").replace(".", "_"))
    if env:
        a, b = (float(x) for x in env.split(","))
        return a, b
    for k, v in PRICES.items():
        if model.startswith(k):
            return v
    return (2.00, 12.00)                     # unknown model: priced like Pro, never as free


def install() -> None:
    """Wrap google-genai's generate_content once so every call in this process is counted."""
    from google.genai import models
    if getattr(models.Models.generate_content, "_dextora_usage", False):
        return
    orig = models.Models.generate_content

    def counted(self, *a, **kw):
        resp = orig(self, *a, **kw)
        try:
            u = resp.usage_metadata
            model = str(kw.get("model") or (a[0] if a else "?")).split("/")[-1]
            with _lock:
                USAGE.append({"model": model, "in": u.prompt_token_count or 0,
                              "out": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)})
        except Exception:
            pass
        return resp
    counted._dextora_usage = True
    models.Models.generate_content = counted


def add_gpu(seconds: float) -> None:
    with _lock:
        GPU_SECONDS.append(float(seconds or 0))


def summary() -> dict:
    by: dict[str, dict] = {}
    for u in USAGE:
        b = by.setdefault(u["model"], {"calls": 0, "in": 0, "out": 0})
        b["calls"] += 1; b["in"] += u["in"]; b["out"] += u["out"]
    api = 0.0
    for m, b in by.items():
        pi, po = _price(m)
        b["usd"] = round((b["in"] * pi + b["out"] * po) / 1e6, 4)
        api += b["usd"]
    gpu_h = sum(GPU_SECONDS) / 3600
    rate = float(os.getenv("GPU_HOURLY_USD", "3.62"))
    gpu = gpu_h * rate
    return {"api_by_model": by, "api_usd": round(api, 3), "gpu_hours": round(gpu_h, 3), "gpu_hourly_usd": rate,
            "gpu_usd": round(gpu, 3), "total_usd": round(api + gpu, 3), "total_inr": round((api + gpu) * FX, 1),
            "fx_inr_per_usd": FX, "note": "list prices, approximate; GPU = motion-service render seconds"}


def write(out_dir: Path) -> dict:
    s = summary()
    Path(out_dir, "cost.json").write_text(json.dumps(s, indent=1))
    return s
