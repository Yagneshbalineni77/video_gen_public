"""
One font resolver for every deterministic renderer.

The periodic table, molecule cards and labelled cards each looked only for SYSTEM Montserrat/DejaVu,
which neither this GPU box nor the production Docker image (Noto + Liberation only) has. They fell
through to PIL's bitmap default font — which ignores the requested size — so every element symbol,
name and atomic number came out ~10 px tall on a 1080p frame. These fonts always exist: Montserrat
ships in assets/fonts, and matplotlib (a hard dependency) bundles DejaVu with full Unicode.
"""
from __future__ import annotations

import os
from functools import lru_cache

_REPO_FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")


def _mpl(name: str) -> str:
    try:
        import matplotlib
        return os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name)
    except Exception:
        return ""


@lru_cache(maxsize=256)
def font(size: int, bold: bool = True, unicode: bool = False):
    """`unicode=True` prefers DejaVu (subscripts ₂, arrows →, Greek) over the brand Montserrat."""
    from PIL import ImageFont
    mont = os.path.join(_REPO_FONTS, "Montserrat-Bold.ttf" if bold else "Montserrat-SemiBold.ttf")
    dejavu = _mpl("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    cands = [dejavu, mont] if unicode else [mont, dejavu]
    cands += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
    for p in cands:
        if p and os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)     # Pillow ≥10.1: still honours the size
