"""Deterministic economics animations — the curves economics actually teaches.

Economics had NO renderer at all. Every beat went to Veo, which cannot draw a demand curve:
asked for one it produces a plausible-looking chart with invented axes, meaningless numbers and
garbled labels. A supply-demand diagram is not a picture of a thing, it is an ARGUMENT — two
lines and where they cross — and that is exactly what draws deterministically and never
hallucinates.

Same idiom as physics_anim/geo_anim: matplotlib FuncAnimation → MP4, dark, brand accents, each
returns the dest path or None.

Wired as truth markers: {{supplydemand}} {{demandshift}} {{elasticity}} {{lorenz}} {{bartrend}}
"""
from __future__ import annotations

from pathlib import Path

_DARK = (0.03, 0.05, 0.09)
INK = "#eef2f8"
MUT = "#8a97b2"
TEAL = "#4ec3f7"
LIME = "#d8f24e"
GREEN = "#7bd88f"
RED = "#ff6b6b"
VIOLET = "#b892ff"
CORAL = "#ff8a78"


def _fig(W=1920, H=1080):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
    ax.axis("off")
    return plt, fig, ax


def _save(ani, fig, dest, fps=30):
    from matplotlib.animation import FFMpegWriter
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    ani.save(str(dest), writer=FFMpegWriter(fps=fps, codec="libx264",
             extra_args=["-pix_fmt", "yuv420p"]), dpi=100)
    import matplotlib.pyplot as plt
    plt.close(fig)
    return Path(dest) if Path(dest).exists() else None


def _ease(t):
    return 1 - (1 - min(1.0, max(0.0, t))) ** 3


def _axes(ax, xlabel="Quantity", ylabel="Price"):
    """A clean first-quadrant frame — the only axes economics ever needs."""
    ax.set_xlim(-0.6, 10.4); ax.set_ylim(-1.5, 10.4)
    ax.annotate("", xy=(10.2, 0), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", lw=2, color=MUT))
    ax.annotate("", xy=(0, 10.2), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", lw=2, color=MUT))
    ax.text(10.2, -0.42, xlabel, color=MUT, fontsize=16, ha="right")
    ax.text(-0.35, 10.2, ylabel, color=MUT, fontsize=16, ha="left", va="top", rotation=90)


# ─────────────────────────────────────────────────────────────────────────────

def supply_demand(dest, seconds=9.0, fps=30):
    """Supply and demand meeting at equilibrium — the founding diagram of the subject.

    Draws the two lines, then marks WHERE THEY CROSS and why that price is the only stable one:
    above it there is surplus, below it shortage. Veo can draw two lines; it cannot make them
    cross at the right place or mean anything.
    """
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    import numpy as np
    N = int(seconds * fps)
    x = np.linspace(0.6, 9.6, 200)
    dem = 9.6 - 0.85 * x                      # downward: buyers want more when it's cheap
    sup = 1.0 + 0.85 * x                      # upward: sellers offer more when it's dear
    xe = (9.6 - 1.0) / 1.70                   # where they cross
    ye = 1.0 + 0.85 * xe

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        _axes(ax)
        t = i / max(1, N - 1); p = _ease(min(1.0, t / 0.55))
        ax.text(5, 10.0, "Supply and Demand", color=INK, fontsize=30, fontweight="bold", ha="center")
        n = max(2, int(len(x) * p))
        ax.plot(x[:n], dem[:n], color=TEAL, lw=4)
        ax.plot(x[:n], sup[:n], color=CORAL, lw=4)
        if p > 0.55:
            ax.text(x[n - 1] + 0.15, dem[n - 1], "Demand", color=TEAL, fontsize=17, va="center", fontweight="bold")
            ax.text(x[n - 1] + 0.15, sup[n - 1], "Supply", color=CORAL, fontsize=17, va="center", fontweight="bold")
        if t > 0.6:
            q = _ease((t - 0.6) / 0.25)
            ax.plot([xe], [ye], "o", color=LIME, ms=16 * q, zorder=6)
            ax.plot([xe, xe], [0, ye], "--", color=LIME, lw=1.6, alpha=0.8 * q)
            ax.plot([0, xe], [ye, ye], "--", color=LIME, lw=1.6, alpha=0.8 * q)
            ax.text(xe, -0.45, "Q*", color=LIME, fontsize=17, ha="center", fontweight="bold")
            ax.text(-0.3, ye, "P*", color=LIME, fontsize=17, va="center", ha="right", fontweight="bold")
            ax.text(xe + 0.3, ye + 0.45, "EQUILIBRIUM", color=LIME, fontsize=16, fontweight="bold")
        if t > 0.85:
            ax.text(5.6, 8.6, "above P*  →  surplus (unsold stock)", color=MUT, fontsize=14)
            ax.text(5.6, 8.1, "below P*  →  shortage (queues)", color=MUT, fontsize=14)
        ax.text(5, -1.15, "the only price where what buyers want equals what sellers offer",
                color=MUT, fontsize=14, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def demand_shift(dest, seconds=9.0, fps=30, direction: str = "right"):
    """A demand SHIFT and what it does to price — the difference students always lose marks on.

    A movement ALONG the curve is a change in quantity demanded; a SHIFT of the curve is a change
    in demand. Showing the old and new curve together, with equilibrium moving, is the only way
    that distinction lands.
    """
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    import numpy as np
    N = int(seconds * fps)
    right = str(direction).strip().lower() != "left"
    x = np.linspace(0.6, 9.6, 200)
    sup = 1.0 + 0.85 * x

    def eq(shift):
        xe = (9.6 + shift - 1.0) / 1.70
        return xe, 1.0 + 0.85 * xe

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        _axes(ax)
        t = i / max(1, N - 1); p = _ease(t)
        s = (1.9 if right else -1.9) * min(1.0, p / 0.7)
        ax.text(5, 10.0, "A shift in demand", color=INK, fontsize=30, fontweight="bold", ha="center")
        ax.text(5, 9.5, "the whole curve moves — that is a change in DEMAND, "
                        "not a move along it", color=MUT, fontsize=15, ha="center")
        ax.plot(x, sup, color=CORAL, lw=4)
        ax.text(9.7, sup[-1], "Supply", color=CORAL, fontsize=16, va="center", fontweight="bold")
        ax.plot(x, 9.6 - 0.85 * x, color=TEAL, lw=2.4, alpha=0.45, ls="--")   # original
        ax.plot(x, 9.6 + s - 0.85 * x, color=TEAL, lw=4)                       # shifted
        ax.text(9.7, (9.6 + s - 0.85 * 9.6), "D₂" if abs(s) > 0.2 else "D", color=TEAL,
                fontsize=16, va="center", fontweight="bold")
        x0, y0 = eq(0); x1, y1 = eq(s)
        ax.plot([x0], [y0], "o", color=MUT, ms=10, alpha=0.6)
        ax.plot([x1], [y1], "o", color=LIME, ms=15, zorder=6)
        if abs(s) > 0.3:
            ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                        arrowprops=dict(arrowstyle="-|>", lw=2.5, color=LIME, alpha=0.9))
            word = "rises" if right else "falls"
            ax.text(5.4, 1.4, f"demand {'increases' if right else 'decreases'}  →  "
                              f"price {word}, quantity {word}", color=LIME, fontsize=16,
                    ha="center", fontweight="bold")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def elasticity(dest, seconds=8.0, fps=30):
    """Elastic vs inelastic demand, side by side — same price change, very different response."""
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    import numpy as np
    N = int(seconds * fps)

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 22); ax.set_ylim(-1.2, 11)
        p = _ease(i / max(1, N - 1))
        ax.text(11, 10.4, "Elasticity of Demand", color=INK, fontsize=30, fontweight="bold", ha="center")
        for k, (name, slope, col, note) in enumerate([
                ("ELASTIC", 0.22, TEAL, "a small price cut → a big jump in quantity\n(luxuries, brands with rivals)"),
                ("INELASTIC", 3.2, CORAL, "even a big price rise → quantity barely moves\n(salt, medicine, fuel)")]):
            ox = 1.0 + k * 11.0
            ax.annotate("", xy=(ox + 8.6, 0), xytext=(ox, 0), arrowprops=dict(arrowstyle="-|>", lw=2, color=MUT))
            ax.annotate("", xy=(ox, 9.2), xytext=(ox, 0), arrowprops=dict(arrowstyle="-|>", lw=2, color=MUT))
            ax.text(ox + 8.6, -0.55, "Q", color=MUT, fontsize=14, ha="right")
            ax.text(ox - 0.3, 9.2, "P", color=MUT, fontsize=14, va="top")
            xs = np.linspace(0.4, 8.2, 60)
            ys = 8.6 - slope * (xs - 0.4)
            m = (ys > 0.3)
            ax.plot(ox + xs[m], ys[m], color=col, lw=4)
            ax.text(ox + 4.3, 9.7, name, color=col, fontsize=20, fontweight="bold", ha="center")
            # same price drop on both, very different Δquantity
            if p > 0.45:
                p1, p2 = 7.0, 5.0
                q1 = 0.4 + (8.6 - p1) / slope; q2 = 0.4 + (8.6 - p2) / slope
                for py, qx in ((p1, q1), (p2, q2)):
                    ax.plot([ox, ox + qx], [py, py], "--", color=MUT, lw=1.2, alpha=0.7)
                    ax.plot([ox + qx, ox + qx], [0, py], "--", color=MUT, lw=1.2, alpha=0.7)
                ax.annotate("", xy=(ox + q2, 0.35), xytext=(ox + q1, 0.35),
                            arrowprops=dict(arrowstyle="<|-|>", lw=2.5, color=LIME))
                ax.text(ox + (q1 + q2) / 2, 0.75, "ΔQ", color=LIME, fontsize=15,
                        ha="center", fontweight="bold")
            ax.text(ox + 4.3, -1.05, note, color=MUT, fontsize=13, ha="center", va="top")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)
