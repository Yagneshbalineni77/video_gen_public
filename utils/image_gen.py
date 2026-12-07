"""
Image generation — one helper that works with BOTH Imagen 4 (`generate_images`) and
Gemini image models like `gemini-2.5-flash-image` ("Nano Banana", `generate_content`),
selected by the model id.

Why: Imagen 4 (imagen-4.0-*) is deprecated and shuts down 2026-08-17. Routing every
keyframe/reference call through this helper makes the migration a one-env-var switch
(GEMINI_IMAGE_MODEL=gemini-2.5-flash-image) with no changes to the pipeline call sites.

Both backends return raw PNG bytes and raise ImageGenBlocked when the model returns no
image (safety filter) — a deterministic outcome the callers must NOT retry.
"""
from __future__ import annotations

import logging

from google.genai import types

log = logging.getLogger(__name__)


class ImageGenBlocked(Exception):
    """Model returned no image (safety filter / empty result). Deterministic — do not retry."""


def _as_png(data: bytes) -> bytes:
    """The Gemini 3.x image models return JPEG, but every caller writes scene_N_keyframe.png and
    hands it to Veo as mime_type="image/png". Re-encode so the bytes match the name and the label."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    import io
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()


def generate_image_png(client, model: str, prompt: str, aspect_ratio: str = "16:9") -> bytes:
    """Generate one image and return its PNG bytes. Raises ImageGenBlocked if the model
    produced nothing; lets real API errors (rate limit, spend cap, …) propagate."""
    if model.startswith("imagen"):
        # Imagen 4 path (current default) — unchanged behaviour.
        resp = client.models.generate_images(
            model=model,
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio=aspect_ratio,
                output_mime_type="image/png",
            ),
        )
        if not getattr(resp, "generated_images", None):
            raise ImageGenBlocked(f"no image (safety) — {prompt[:120]}")
        return resp.generated_images[0].image.image_bytes

    # Gemini image path ("Nano Banana" family): image comes back as inline_data on a content part.
    cfg_kwargs = {"response_modalities": ["IMAGE"]}
    try:  # aspect ratio control exists on newer SDKs; degrade gracefully if not
        cfg_kwargs["image_config"] = types.ImageConfig(aspect_ratio=aspect_ratio)
    except Exception:
        pass
    resp = client.models.generate_content(
        model=model, contents=prompt,
        config=types.GenerateContentConfig(**cfg_kwargs),
    )
    for cand in (getattr(resp, "candidates", None) or []):
        content = getattr(cand, "content", None)
        for part in (getattr(content, "parts", None) or []):
            data = getattr(getattr(part, "inline_data", None), "data", None)
            if data:
                return _as_png(data)
    raise ImageGenBlocked(f"no image (safety) — {prompt[:120]}")
