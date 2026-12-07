"""India, drawn from the real Survey of India boundary — never from a model's imagination.

An image model asked for "an accurate map of India" produces something ~85% right: Sri Lanka
missing, invented state shapes, a distorted Kutch, borders that cannot be verified. That is the
worst kind of wrong — it survives a casual look and fails the one viewer who has stared at this
map for two years. Caching such an image does not fix it either; it just makes it consistently
wrong on every video.

So the outline is DATA, not generation: data/india_soi.geojson, the Survey of India depiction
published by the DataMeet India community under CC BY 4.0 (commercial use permitted with
attribution — rendered onto every frame by _credit below, which is the licence condition, not
decoration).

Why SOI and not Natural Earth: NE is public domain and excellent for world maps, but it follows
international convention on J&K/Aksai Chin, which does not match India's official depiction. For
an Indian education product the official one is the only correct one.

Simplified to 0.005° (~0.33 px at 1080p) — invisible at video resolution, ~20x lighter to draw.

    {{indiamap}}                    the outline
    {{indiamap: Kerala | Tamil Nadu}}   … with regions marked (needs the states file)
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

_DARK = (0.03, 0.05, 0.09)
INK = "#eef2f8"
MUT = "#8a97b2"
LAND = "#2c4a3b"
EDGE = "#7bd88f"
ACCENT = "#ff8a78"

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_DATA = _DATA_DIR / "india_soi.geojson"
_STATES = _DATA_DIR / "india_states.geojson"
_RIVERS = _DATA_DIR / "india_rivers.geojson"
# CC BY 4.0 requires attribution wherever the data is shown. It is small and unobtrusive, but it
# is not optional — removing it makes the render a licence breach, not a cleaner frame.
_CREDIT = "Boundary: Survey of India via DataMeet (CC BY 4.0)"


@lru_cache(maxsize=1)
def _polygons() -> list:
    """India's landmass rings, outer ring first per polygon. Cached — parsed once per process."""
    if not _DATA.exists():
        log.warning("[india-map] %s missing — cannot draw India", _DATA)
        return []
    g = json.loads(_DATA.read_text())["features"][0]["geometry"]
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]


@lru_cache(maxsize=1)
def _states() -> list:
    """[(name, polygons)] for all 36 states/UTs — Survey of India via DataMeet."""
    if not _STATES.exists():
        return []
    out = []
    for f in json.loads(_STATES.read_text())["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        out.append((f["properties"]["name"], polys))
    return out


@lru_cache(maxsize=1)
def _rivers() -> list:
    """[(name, line)] for rivers INSIDE India — Natural Earth (public domain), clipped to the SOI
    boundary. Clipping matters: a bbox around India also contains the Huang He and the Amu Darya,
    and a 'rivers of India' map showing the Yellow River is exactly the kind of error we are here
    to stop."""
    if not _RIVERS.exists():
        return []
    return [(f["properties"].get("name", ""), f["geometry"]["coordinates"])
            for f in json.loads(_RIVERS.read_text())["features"]]


# Natural Earth transliterates with diacritics ("Godävari", "Ghäghara", "Mahäna Nadï"). Those are
# simply wrong to an Indian student, who knows them as Godavari, Ghaghara, Mahanadi.
_RIVER_NAME = {
    "Godävari": "Godavari", "Ghäghara": "Ghaghara", "Mahäna Nadï": "Mahanadi",
    "Ganges": "Ganga", "Cauvery": "Kaveri", "Tapi": "Tapti", "Sapt": "Sapta Kosi",
}
# rivers worth naming on a whole-India map without the label soup
_MAJOR = ("Ganga", "Brahmaputra", "Godavari", "Krishna", "Narmada", "Indus", "Yamuna",
          "Kaveri", "Mahanadi", "Sutlej", "Tapti")


def _clean(name: str) -> str:
    return _RIVER_NAME.get((name or "").strip(), (name or "").strip())


def _match(name: str, wanted: tuple) -> bool:
    n = (name or "").strip().lower()
    return any(w and (w == n or w in n or n in w) for w in wanted)


def available() -> bool:
    """False if the boundary data is absent — callers must fall back rather than draw a guess."""
    return bool(_polygons())


def _fig(W=1920, H=1080):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
    ax.axis("off")
    return plt, fig, ax


def _draw_india(ax, reveal: float = 1.0, land=LAND, edge=EDGE, lw=0.8):
    """Fill + outline every landmass. reveal<1 draws only part of each ring, so the coastline
    can be traced on rather than popping in."""
    for poly in _polygons():
        for i, ring in enumerate(poly):
            n = max(3, int(len(ring) * max(0.02, min(1.0, reveal))))
            xs = [p[0] for p in ring[:n]]; ys = [p[1] for p in ring[:n]]
            if i == 0:
                if reveal >= 0.999:
                    ax.fill(xs, ys, color=land, zorder=1)
                ax.plot(xs, ys, color=edge, lw=lw, zorder=2)
            elif reveal >= 0.999:                      # holes (inland water)
                ax.fill(xs, ys, color=_DARK, zorder=3)
    # latitude correction — degrees of longitude shorten toward the poles; without this India
    # renders visibly squashed. cos(22°N) ≈ 0.927 across the country's mid-latitude.
    ax.set_aspect(1.0 / 0.927)
    ax.set_xlim(66.5, 99.0); ax.set_ylim(5.5, 38.5)


def _credit(fig):
    fig.text(0.99, 0.015, _CREDIT, color=MUT, fontsize=8.5, ha="right", va="bottom", alpha=0.75)


def india_still(dest, title: str = "India", highlight=(), rivers: bool = False):
    """A single PNG of the real map. Phase 4 gives it a Ken Burns move, so this is a STILL by
    design: an animated reveal meant redrawing 618 landmass rings on every frame and took 83s for
    a 4s clip — three minutes for one scene, to add motion the pipeline already provides free in
    under 2s.

    highlight : state names to light up ("Kerala", "Tamil Nadu"), matched loosely.
    rivers    : draw India's rivers, and name the highlighted/major ones.

    The title sits top-LEFT: India reaches 37°N, so a centred title lands on Kashmir.
    """
    if not available():
        return None
    wanted = tuple(w.strip().lower() for w in (highlight or ()) if w and w.strip())
    plt, fig, ax = _fig()

    if wanted and _states():
        # dim every state, then light the wanted ones — the same "spotlight, don't isolate" idea
        # as the periodic table: context is what makes a location mean anything.
        for name, polys in _states():
            hit = _match(name, wanted)
            for poly in polys:
                for i, ring in enumerate(poly):
                    xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
                    if i == 0:
                        ax.fill(xs, ys, color=(ACCENT if hit else "#223a30"), zorder=1,
                                alpha=1.0 if hit else 0.9)
                        ax.plot(xs, ys, color=(INK if hit else "#3f5a4c"),
                                lw=1.4 if hit else 0.5, zorder=2)
        # the national outline still frames it
        for poly in _polygons():
            ring = poly[0]
            ax.plot([p[0] for p in ring], [p[1] for p in ring], color=EDGE, lw=0.9, zorder=4)
        ax.set_aspect(1.0 / 0.927); ax.set_xlim(66.5, 99.0); ax.set_ylim(5.5, 38.5)
    else:
        _draw_india(ax)

    if rivers and _rivers():
        best: dict = {}
        for name, line in _rivers():
            hit = bool(wanted) and _match(name, wanted)
            ax.plot([p[0] for p in line], [p[1] for p in line],
                    color=("#4ec3f7" if not hit else INK), lw=2.2 if hit else 1.1,
                    alpha=0.95 if hit else 0.6, zorder=5)
            # ONE label per river, on its longest segment. Natural Earth splits a river into many
            # segments; labelling each printed "Ganges" eight times across the Gangetic plain.
            if name and (hit or _clean(name) in _MAJOR):
                if len(line) > len(best.get(name, ((), ))[0] if name in best else ()):
                    best[name] = (line, hit)
        for name, (line, hit) in best.items():
            mx, my = line[len(line) // 2]
            ax.text(mx, my, _clean(name), color=(INK if hit else "#a8dcf5"),
                    fontsize=12.5 if hit else 11, ha="center", va="bottom",
                    zorder=6, fontweight="bold")

    # Title goes in the LEFT dead space: India is tall and narrow, so a 16:9 frame leaves a wide
    # empty margin — and anything at the top lands on Kashmir.
    # fig.text, NOT ax.text: set_aspect shrinks the AXES BOX to hold the ratio, so transAxes 0.02
    # is the box's edge (a third of the way across the frame, i.e. on the map), not the frame's.
    if title:
        fig.text(0.03, 0.56, title, color=INK, fontsize=34, fontweight="bold",
                 ha="left", va="bottom")
    if wanted:
        fig.text(0.03, 0.505, " · ".join(h.title() for h in wanted), color=ACCENT,
                 fontsize=22, ha="left", va="bottom")
    _credit(fig)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(dest), facecolor=fig.get_facecolor())
    plt.close(fig)
    return Path(dest) if Path(dest).exists() else None
