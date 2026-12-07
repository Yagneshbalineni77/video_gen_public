"""
Avatar image prep + sourcing.

Three ways a user gets an avatar, all resolving to a single clean square portrait
that the animation engine can lipsync:
  1. upload a photo            → prepare_portrait()
  2. pick a preset from a lib  → list_presets() / resolve_avatar()
  3. describe one (AI-made)    → generate_avatar()  (Imagen)
"""
from __future__ import annotations

import io
import logging
from pathlib import Path

log = logging.getLogger(__name__)

_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def prepare_portrait(src: Path, dest: Path, size: int = 720) -> Path:
    """Load any image and produce a clean, front-facing square portrait.

    Talking-head models want the face centered in a square frame. We centre-crop
    to a square biased slightly toward the top (faces sit above centre) and resize.
    No hard face-detection dependency — the model handles fine framing; this just
    removes letterboxing and extreme aspect ratios.
    """
    from PIL import Image, ImageOps

    im = Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")  # honour phone-photo rotation
    W, H = im.size
    side = min(W, H)
    if H >= W:
        # portrait/tall: crop a square from the upper portion (keep the face)
        x = (W - side) // 2
        y = int((H - side) * 0.30)
    else:
        # landscape: centre crop
        x = (W - side) // 2
        y = (H - side) // 2
    im = im.crop((x, y, x + side, y + side)).resize((size, size), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, format="PNG")
    log.info("  [avatar] portrait prepped → %s (%dx%d)", dest.name, size, size)
    return dest


def list_presets(settings=None) -> list[dict]:
    """Preset avatar library: every image in AVATAR_DIR becomes a selectable avatar.
    Returns [{id, name, path}]. Drop face PNGs/JPGs into assets/avatars/ to add more."""
    if settings is None:
        from config import settings as settings  # noqa: PLW0127
    d: Path = settings.AVATAR_DIR
    if not d.exists():
        return []
    out: list[dict] = []
    for p in sorted(d.iterdir()):
        if p.suffix.lower() in _EXTS and not p.stem.startswith("_"):
            out.append({"id": p.stem, "name": p.stem.replace("_", " ").title(), "path": str(p)})
    return out


def resolve_avatar(spec: str, settings=None) -> Path:
    """Turn an avatar spec into an image path. `spec` may be a preset id (matched in
    AVATAR_DIR) or a direct filesystem path to an uploaded image."""
    if settings is None:
        from config import settings as settings  # noqa: PLW0127
    p = Path(spec)
    if p.exists() and p.is_file():
        return p
    # try as a preset id
    for ext in _EXTS:
        cand = settings.AVATAR_DIR / f"{spec}{ext}"
        if cand.exists():
            return cand
    # uploaded-avatar dir: a folder holding one image
    if p.exists() and p.is_dir():
        imgs = [f for f in sorted(p.iterdir()) if f.suffix.lower() in _EXTS]
        if imgs:
            return imgs[0]
    raise FileNotFoundError(f"avatar not found: {spec!r} (not a preset id or a file)")


def generate_avatar(description: str, dest: Path, settings=None) -> Path:
    """AI-generate a front-facing portrait avatar from a text description (Imagen).
    Produces a neutral, well-lit, forward-looking face — the framing lipsync likes."""
    if settings is None:
        from config import settings as settings  # noqa: PLW0127
    from google import genai

    from utils.image_gen import generate_image_png

    prompt = (
        f"A photorealistic head-and-shoulders portrait of {description}. "
        "Facing the camera directly, neutral friendly expression, mouth relaxed and closed, "
        "even soft studio lighting, plain uncluttered background, sharp focus on the face, "
        "centered composition. Natural skin texture. No text, no watermark, no hands."
    )
    client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    data = generate_image_png(client, settings.GEMINI_IMAGE_MODEL, prompt, aspect_ratio="1:1")
    from PIL import Image
    Image.open(io.BytesIO(data)).convert("RGB").save(dest, format="PNG")
    log.info("  [avatar] generated avatar → %s", dest.name)
    return dest
