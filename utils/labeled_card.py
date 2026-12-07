"""
Labeled specimen / classification card renderer.

Produces the "show each thing separately with a pixel-perfect label" scene type
(e.g. NCERT classification cards: three protists, each labelled) that the CEO
content guide calls the "Labelled-diagram builder / Classification made visual".

Why a dedicated renderer (not just an AI image): AI image models garble text and
can't be trusted to label a diagram. So we generate each specimen ISOLATED (no
text), background-matte it clean, then composite the header + labels as
guaranteed-accurate graphics. The labels are always spelled and placed perfectly.

Trigger syntax (portal `visual_directions` or a scene's image prompt):
    {{card: <Header> | <specimen description> :: <Label> | <description> :: <Label> ...}}
e.g.
    {{card: White Blood Cells | a single neutrophil, multi-lobed purple nucleus :: Neutrophil
            | a macrophage with pseudopods, amber body :: Macrophage
            | a round lymphocyte, large dark nucleus :: Lymphocyte }}

`render_labeled_card()` takes a `gen_png(prompt, aspect) -> bytes` callable so the
caller supplies its own image backend (Imagen / Gemini) — this module stays
backend-agnostic and needs only PIL + rembg.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# {{card: ... }} — inner captured
_CARD_RE = re.compile(r"\{\{\s*card\s*:\s*(.+?)\s*\}\}", re.IGNORECASE | re.DOTALL)


def parse_card_spec(text: str) -> dict | None:
    """Return {'header': str, 'items': [(desc, label), ...]} if `text` holds a
    {{card: ...}} spec, else None."""
    if not text:
        return None
    m = _CARD_RE.search(text)
    if not m:
        return None
    parts = [p.strip() for p in m.group(1).split("|") if p.strip()]
    if not parts:
        return None
    header = parts[0]
    items: list[tuple[str, str]] = []
    for seg in parts[1:]:
        if "::" in seg:
            desc, label = seg.split("::", 1)
            items.append((desc.strip(), label.strip()))
        else:
            items.append((seg.strip(), seg.strip()))
    if not items:
        return None
    return {"header": header, "items": items[:4]}  # up to 4 across a 16:9 card


def strip_card_spec(text: str) -> str:
    return _CARD_RE.sub("", text or "").strip()


# ── rendering ─────────────────────────────────────────────────────────────────

def _font(size: int, bold: bool = True):
    from utils.fonts import font
    return font(size, bold, unicode=True)


def _matte(png_bytes: bytes):
    """Remove a specimen's background → clean RGBA cutout (rembg / u2net). Falls
    back to the original RGBA if rembg is unavailable."""
    from PIL import Image
    import io
    try:
        from rembg import remove
        out = remove(png_bytes)  # returns PNG bytes with alpha
        return Image.open(io.BytesIO(out)).convert("RGBA")
    except Exception:
        return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


def _specimen_prompt(desc: str, style: dict | None) -> str:
    medium = (style or {}).get("medium", "flat 2D vector illustration, clean and vibrant")
    neg = (style or {}).get("negative_extra", "photorealistic photograph, 3D render")
    return (
        f"RENDER STYLE: {medium}. ONE single isolated subject, centered, on a completely PLAIN "
        f"solid white background, generous empty margins, NO other elements, NO text, NO letters, NO labels.\n\n"
        f"SUBJECT: {desc}.\n\nAbsolutely NOT: {neg}, NOT any text/letters/numbers, NOT a background scene."
    )


def _fit_contain(im, box_w, box_h):
    from PIL import Image
    w, h = im.size
    scale = min(box_w / w, box_h / h)
    return im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)


def render_labeled_card(header: str, items: list[tuple[str, str]], gen_png,
                        dest: Path, style: dict | None = None,
                        header_rgb=(28, 74, 140), label_rgb=(244, 132, 74),
                        W: int = 1920, H: int = 1080) -> Path:
    """Generate isolated + matted specimens and composite a labelled card PNG.

    gen_png(prompt:str, aspect:str) -> png bytes  (caller's image backend)
    """
    from PIL import Image, ImageDraw

    card = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(card)
    # soft warm vertical gradient (clean, premium, matches NCERT-card look)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(255, int(248 - 34 * t), int(220 - 62 * t), 255))

    n = max(1, len(items))
    # header pill (centered top)
    hf = _font(60)
    hb = d.textbbox((0, 0), header, font=hf)
    hw, hh = hb[2] - hb[0], hb[3] - hb[1]
    hpx, hpy = 46, 28
    hx = (W - (hw + 2 * hpx)) // 2
    hy = 64
    d.rounded_rectangle([hx, hy, hx + hw + 2 * hpx, hy + hh + 2 * hpy], radius=18, fill=header_rgb + (255,))
    d.text((hx + hpx - hb[0], hy + hpy - hb[1]), header, font=hf, fill=(255, 255, 255, 255))

    # layout the specimens in a row
    margin = 90
    gap = 60
    slot_w = (W - 2 * margin - (n - 1) * gap) // n
    slot_h = int(H * 0.5)
    top = 300
    lf = _font(46)
    for i, (desc, label) in enumerate(items):
        try:
            png = gen_png(_specimen_prompt(desc, style), "1:1")
            sp = _matte(png)
        except Exception:
            sp = Image.new("RGBA", (slot_w, slot_h), (0, 0, 0, 0))
        sp = _fit_contain(sp, slot_w, slot_h)
        sx = margin + i * (slot_w + gap) + (slot_w - sp.size[0]) // 2
        sy = top + (slot_h - sp.size[1]) // 2
        card.alpha_composite(sp, (sx, sy))
        # label pill centered under the slot
        lb = d.textbbox((0, 0), label, font=lf)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lpx, lpy = 34, 18
        lx = margin + i * (slot_w + gap) + (slot_w - (lw + 2 * lpx)) // 2
        ly = top + slot_h + 40
        d.rounded_rectangle([lx, ly, lx + lw + 2 * lpx, ly + lh + 2 * lpy], radius=14, fill=label_rgb + (255,))
        d.text((lx + lpx - lb[0], ly + lpy - lb[1]), label, font=lf, fill=(255, 255, 255, 255))

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    card.convert("RGB").save(str(dest))
    return dest
