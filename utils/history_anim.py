"""Deterministic history visuals — a timeline, drawn from the script's own dates.

History had nothing of its own. A timeline is the one visual that carries most history videos,
and it is exactly what an image model cannot do: asked for "a timeline of the freedom struggle"
Veo returns a decorative ribbon with garbled dates and invented events. The dates are the entire
point, and they come from the SCRIPT — so they are as correct as the script is, and never
invented by a model.

    {{timeline: The Freedom Struggle :: 1857 | First War of Independence :: 1885 | INC founded
                :: 1919 | Jallianwala Bagh :: 1930 | Dandi March :: 1947 | Independence}}

Events are '::'-separated, each "label | text". Order does not matter — they are sorted by date
and SPACED BY TIME, not evenly, so a 90-year gap looks like a 90-year gap. That is the thing a
decorative timeline always gets wrong and the thing a student needs to see.
"""
from __future__ import annotations

import re
from pathlib import Path

_DARK = (0.03, 0.05, 0.09)
INK = "#eef2f8"
MUT = "#8a97b2"
TEAL = "#4ec3f7"
LIME = "#d8f24e"
CORAL = "#ff8a78"
VIOLET = "#b892ff"
_ACCENTS = (TEAL, CORAL, LIME, VIOLET, "#7bd88f")


def _fig(W=1920, H=1080):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
    ax.axis("off")
    return plt, fig, ax


def _ease(t):
    return 1 - (1 - min(1.0, max(0.0, t))) ** 3


def _year(tok: str):
    """First 3-4 digit year in a label; BCE/BC negated. None if there is no date."""
    t = (tok or "").strip()
    m = re.search(r"(\d{3,4})", t)
    if not m:
        return None
    y = int(m.group(1))
    return -y if re.search(r"\b(bce|bc)\b", t, re.I) else y


def parse_timeline(body: str):
    """'Title :: 1857 | event :: 1947 | event' → (title, [(year, label, text)]) sorted by year."""
    head, _, rest = body.partition("::")
    title = head.strip()
    events = []
    for seg in rest.split("::"):
        seg = seg.strip()
        if not seg:
            continue
        lab, _, txt = seg.partition("|")
        y = _year(lab)
        if y is None:
            continue
        events.append((y, lab.strip(), txt.strip()))
    events.sort(key=lambda e: e[0])
    return title, events


def timeline(dest, body: str, seconds=9.0, fps=30):
    """A timeline whose spacing is PROPORTIONAL TO TIME. Returns None if the script gave no dates
    — better to fall back than to draw an empty axis pretending to be a timeline."""
    from matplotlib.animation import FuncAnimation
    title, events = parse_timeline(body or "")
    if len(events) < 2:
        return None
    plt, fig, ax = _fig()
    N = int(seconds * fps)
    y0, y1 = events[0][0], events[-1][0]
    span = max(1, y1 - y0)

    def xpos(y):
        return 1.0 + 10.0 * (y - y0) / span            # spaced by TIME, not evenly

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 12.4); ax.set_ylim(0, 6.2)
        p = _ease(i / max(1, N - 1))
        if title:
            ax.text(6.2, 5.85, title, color=INK, fontsize=32, fontweight="bold",
                    ha="center", va="top")
        # the spine grows left→right
        ax.plot([1.0, 1.0 + 10.0 * p], [2.9, 2.9], color=MUT, lw=3, zorder=1, solid_capstyle="round")
        for k, (yr, lab, txt) in enumerate(events):
            x = xpos(yr)
            if 1.0 + 10.0 * p < x - 0.02:
                continue                               # not reached yet
            col = _ACCENTS[k % len(_ACCENTS)]
            up = (k % 2 == 0)                          # alternate above/below — twice the room
            ax.plot([x], [2.9], "o", color=col, ms=15, zorder=4)
            ty = 3.35 if up else 2.45
            ax.plot([x, x], [2.9, ty + (0.30 if up else -0.30)], color=col, lw=1.6, alpha=0.8)
            ax.text(x, ty + (0.40 if up else -0.40), lab, color=col, fontsize=19,
                    fontweight="bold", ha="center", va="bottom" if up else "top")
            if txt:
                ax.text(x, ty + (0.95 if up else -0.95), _wrap(txt, 22), color=INK, fontsize=13.5,
                        ha="center", va="bottom" if up else "top")
        ax.text(6.2, 0.35, f"{_lbl(y0)} → {_lbl(y1)}   ·   spacing is proportional to time",
                color=MUT, fontsize=13, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    from matplotlib.animation import FFMpegWriter
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    ani.save(str(dest), writer=FFMpegWriter(fps=fps, codec="libx264",
             extra_args=["-pix_fmt", "yuv420p"]), dpi=100)
    plt.close(fig)
    return Path(dest) if Path(dest).exists() else None


def _lbl(y: int) -> str:
    return f"{abs(y)} BCE" if y < 0 else str(y)


def _wrap(s: str, n: int) -> str:
    out, line = [], ""
    for w in s.split():
        if len(line) + len(w) + 1 > n:
            out.append(line); line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        out.append(line)
    return "\n".join(out[:3])
