"""Deterministic geography animations — the mechanisms geography actually teaches.

Geography had NO renderer of its own. Every beat went to Veo, which invents its geography: an
imagined cross-section of the Earth, an imagined monsoon. Chemistry has rdkit and the periodic
table; physics has 27 concept animations; geography had a text card and a prayer. This is that
layer for it.

Deliberately NO MAPS. India's borders (J&K, Aksai Chin, Arunachal) are legally sensitive, and a
hand-embedded outline gets them subtly wrong — for an Indian education product a wrong border is
not a cosmetic bug. What geography teaches is mechanism, and mechanism draws exactly: the monsoon
reversing with the seasons, the Earth's interior to real depths, the atmosphere to real
altitudes, the water cycle, plate boundaries. Every number here is the real one.

Same idiom as physics_anim: matplotlib FuncAnimation → MP4, dark, brand accents, each returns
the dest path or None.

Wired as truth markers: {{monsoon}} {{earthlayers}} {{atmosphere}} {{watercycle}} {{plates}}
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
SAND = "#e8c07d"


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


# ─────────────────────────────────────────────────────────────────────────────

def monsoon(dest, seconds=9.0, fps=30, phase: str = "summer"):
    """The monsoon mechanism: differential heating drives the wind, and it REVERSES.

    The single most-taught idea in Indian geography, and the one Veo cannot draw because it is a
    causal chain, not a scene: land heats faster than sea → low pressure over land → wind blows
    sea→land carrying moisture → rain. In winter the whole thing runs backwards. Shows both, so
    the reversal is the point rather than a caption.
    """
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    ax.set_xlim(0, 10); ax.set_ylim(0, 5.6)
    both = str(phase).strip().lower() in ("both", "reversal", "")
    N = int(seconds * fps)

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 10); ax.set_ylim(0, 5.6)
        t = i / max(1, N - 1)
        # summer for the first half, winter for the second, so the reversal is visible
        summer = (t < 0.5) if both else (str(phase).lower() != "winter")
        p = _ease((t / 0.5) if t < 0.5 else ((t - 0.5) / 0.5)) if both else _ease(t)

        ax.text(5, 5.25, "The Monsoon", color=INK, fontsize=30, fontweight="bold", ha="center")
        ax.text(5, 4.85, "Summer — wind blows SEA → LAND, and brings the rain" if summer
                else "Winter — the wind REVERSES: LAND → SEA, and it is dry",
                color=LIME if summer else TEAL, fontsize=19, ha="center")

        # Strict horizontal bands so nothing collides: ground 0.5-2.0, rain 2.2-3.1,
        # wind 3.4-4.3, caption 4.5. The pressure labels live INSIDE the ground blocks —
        # floating them above put them straight in the rain.
        ax.add_patch(plt.Rectangle((0, 0.5), 4.2, 1.5, color="#123a5c"))
        ax.text(2.1, 1.55, "SEA", color=TEAL, fontsize=19, fontweight="bold", ha="center")
        ax.add_patch(plt.Rectangle((4.2, 0.5), 5.8, 1.5, color="#4a3520"))
        ax.text(7.1, 1.55, "LAND", color=SAND, fontsize=19, fontweight="bold", ha="center")

        # who is hotter — land in summer, sea in winter
        hot_x, cold_x = (7.1, 2.1) if summer else (2.1, 7.1)
        ax.text(hot_x, 1.02, "HOT  ·  LOW pressure", color=RED, fontsize=15,
                fontweight="bold", ha="center")
        ax.text(cold_x, 1.02, "COOL  ·  HIGH pressure", color=TEAL, fontsize=15,
                fontweight="bold", ha="center")

        # wind: always HIGH → LOW. That is the whole mechanism.
        x0, x1 = (cold_x, hot_x)
        for k in range(3):
            y = 3.5 + k * 0.36
            xs = x0 + (x1 - x0) * min(1.0, p * 1.15 + k * 0.05)
            ax.annotate("", xy=(xs, y), xytext=(x0, y),
                        arrowprops=dict(arrowstyle="-|>", lw=3,
                                        color=LIME if summer else TEAL, alpha=0.9))
        ax.text((x0 + x1) / 2, 4.5, "moisture-laden wind" if summer else "dry wind",
                color=LIME if summer else TEAL, fontsize=15, ha="center")

        # rain only in summer, once the wind has arrived over land — in its own band, under
        # the wind and above the ground, and only over LAND.
        if summer and p > 0.55:
            import numpy as np
            rng = np.random.default_rng(7)                      # fixed seed → deterministic
            for rx in rng.uniform(4.6, 9.6, 30):
                ry = rng.uniform(2.35, 3.05)
                ax.plot([rx, rx - 0.05], [ry, ry - 0.2], color=TEAL, lw=2, alpha=0.75)
            ax.text(4.45, 2.7, "RAIN", color=TEAL, fontsize=16, fontweight="bold",
                    ha="right", va="center")
        ax.text(5, 0.15, "Land heats and cools faster than the sea — that difference IS the monsoon",
                color=MUT, fontsize=15, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def earth_layers(dest, seconds=8.0, fps=30):
    """The Earth's interior, to real depths (km) — crust, mantle, outer core, inner core."""
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    N = int(seconds * fps)
    # (label, outer radius km, colour, note) — real figures
    LAYERS = [
        ("Inner core",  1220, "#fff3b0", "solid iron–nickel · ~5400 °C"),
        ("Outer core",  3480, "#ffb703", "liquid iron — makes the magnetic field"),
        ("Mantle",      6340, "#e07a5f", "hot rock, flows very slowly"),
        ("Crust",       6371, "#7bd88f", "5–70 km thin — we live here"),
    ]
    R = 6371.0

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(-10, 10); ax.set_ylim(-5.6, 5.6); ax.set_aspect("equal")
        p = _ease(i / max(1, N - 1))
        ax.text(0, 5.0, "Inside the Earth", color=INK, fontsize=30, fontweight="bold", ha="center")

        cx, scale = -3.6, 4.3 / R
        for name, r_km, col, note in reversed(LAYERS):      # outermost first
            ax.add_patch(plt.Circle((cx, -0.3), r_km * scale * p, color=col, zorder=1))
        # depth labels appear as the cutaway grows
        y = 3.2
        for name, r_km, col, note in LAYERS[::-1]:
            depth = int(R - r_km)
            if p > 0.35:
                ax.plot([cx, 1.4], [-0.3 + (r_km * scale * 0.62), y], color=col, lw=1.4, alpha=0.5)
                ax.text(1.6, y, name, color=col, fontsize=20, fontweight="bold", va="center")
                ax.text(1.6, y - 0.42, f"from {depth:,} km deep · {note}",
                        color=MUT, fontsize=14, va="center")
            y -= 1.5
        ax.text(cx, -5.0, "radius 6,371 km", color=MUT, fontsize=14, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def atmosphere(dest, seconds=8.0, fps=30):
    """Layers of the atmosphere to real altitudes, with what happens in each."""
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    N = int(seconds * fps)
    # (name, top km, colour, note)
    LAYERS = [
        ("Troposphere",  12,  "#7bd88f", "weather and clouds · we breathe here"),
        ("Stratosphere", 50,  "#4ec3f7", "the ozone layer · jets cruise here"),
        ("Mesosphere",   85,  "#b892ff", "meteors burn up here"),
        ("Thermosphere", 600, "#ff8a78", "aurora · the ISS orbits here"),
        ("Exosphere",    10000, "#8a97b2", "fades into space"),
    ]
    import math

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 10); ax.set_ylim(0, 5.6)
        p = _ease(i / max(1, N - 1))
        ax.text(5, 5.25, "Layers of the Atmosphere", color=INK, fontsize=30,
                fontweight="bold", ha="center")
        # log scale: 12 km and 10,000 km cannot share a linear axis
        y0, y1 = 0.55, 4.6
        def ypos(km):
            return y0 + (y1 - y0) * (math.log10(max(1.0, km)) / math.log10(10000.0))
        prev = y0
        for name, top, col, note in LAYERS:
            yt = ypos(top)
            h = (yt - prev) * p
            ax.add_patch(plt.Rectangle((1.2, prev), 3.4, max(0.02, h), color=col, alpha=0.35))
            if p > 0.3:
                ax.text(1.35, prev + h / 2, name, color=col, fontsize=17,
                        fontweight="bold", va="center")
                ax.text(4.85, prev + h / 2, f"up to {top:,} km".replace("10,000", "~10,000"),
                        color=INK, fontsize=14, va="center")
                ax.text(4.85, prev + h / 2 - 0.24, note, color=MUT, fontsize=12.5, va="center")
            prev = yt
        ax.text(5, 0.18, "altitude on a log scale — the troposphere is thin, and it holds the weather",
                color=MUT, fontsize=14, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def water_cycle(dest, seconds=8.0, fps=30):
    """Evaporation → condensation → precipitation → collection, as a loop that runs."""
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    N = int(seconds * fps)

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 10); ax.set_ylim(0, 5.6)
        t = i / max(1, N - 1); p = _ease(t)
        ax.text(5, 5.25, "The Water Cycle", color=INK, fontsize=30, fontweight="bold", ha="center")
        ax.add_patch(plt.Rectangle((0, 0.5), 4.0, 1.1, color="#123a5c"))
        ax.text(2.0, 0.9, "OCEAN", color=TEAL, fontsize=16, fontweight="bold", ha="center")
        ax.add_patch(plt.Polygon([[6.2, 0.5], [7.8, 3.1], [9.4, 0.5]], color="#3b4b63"))
        ax.text(7.8, 0.8, "LAND", color=SAND, fontsize=15, fontweight="bold", ha="center")

        steps = [("Evaporation", 0.00, GREEN), ("Condensation", 0.25, VIOLET),
                 ("Precipitation", 0.50, TEAL), ("Collection", 0.75, LIME)]
        for name, s, col in steps:
            on = p > s
            if name == "Evaporation" and on:
                for k in range(4):
                    x = 1.2 + k * 0.5
                    ax.annotate("", xy=(x, 2.5), xytext=(x, 1.6),
                                arrowprops=dict(arrowstyle="-|>", lw=2.5, color=GREEN, alpha=0.85))
                ax.text(2.0, 2.65, "Evaporation", color=GREEN, fontsize=14, ha="center")
            if name == "Condensation" and on:
                for cxx in (4.1, 4.7, 5.3):
                    ax.add_patch(plt.Circle((cxx, 3.7), 0.45, color="#c9d6e8", alpha=0.85))
                ax.text(4.7, 4.35, "Condensation → cloud", color=VIOLET, fontsize=14, ha="center")
            if name == "Precipitation" and on:
                import numpy as np
                rng = np.random.default_rng(3)
                for rx in rng.uniform(4.0, 5.6, 16):
                    ry = rng.uniform(2.5, 3.25)
                    ax.plot([rx, rx - 0.04], [ry, ry - 0.2], color=TEAL, lw=2, alpha=0.8)
                ax.text(6.3, 3.0, "Precipitation", color=TEAL, fontsize=14, ha="left")
            if name == "Collection" and on:
                ax.annotate("", xy=(3.9, 1.0), xytext=(6.4, 1.5),
                            arrowprops=dict(arrowstyle="-|>", lw=2.5, color=LIME, alpha=0.9))
                ax.text(5.2, 1.62, "Collection — runs back to the sea",
                        color=LIME, fontsize=13.5, ha="center")
        ax.text(5, 0.15, "driven by the Sun — the same water, going round for ever",
                color=MUT, fontsize=14, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def plates(dest, seconds=9.0, fps=30):
    """The three plate boundaries — convergent, divergent, transform — and what each builds."""
    plt, fig, ax = _fig()
    from matplotlib.animation import FuncAnimation
    N = int(seconds * fps)
    PANELS = [
        ("Convergent", "plates collide", "Himalayas · trenches · volcanoes", RED, (-1, 1)),
        ("Divergent",  "plates pull apart", "mid-ocean ridges · new crust", GREEN, (1, -1)),
        ("Transform",  "plates slide past", "earthquakes · San Andreas", LIME, (0, 0)),
    ]

    def frame(i):
        ax.clear(); ax.set_facecolor(_DARK); ax.axis("off")
        ax.set_xlim(0, 12); ax.set_ylim(0, 5.6)
        p = _ease(i / max(1, N - 1))
        ax.text(6, 5.25, "Plate Boundaries", color=INK, fontsize=30, fontweight="bold", ha="center")
        for k, (name, what, gives, col, (d1, d2)) in enumerate(PANELS):
            x0 = 0.5 + k * 3.9
            ax.text(x0 + 1.6, 4.5, name, color=col, fontsize=21, fontweight="bold", ha="center")
            ax.text(x0 + 1.6, 4.12, what, color=INK, fontsize=14, ha="center")
            shift = 0.55 * p
            if name == "Transform":            # slide past: vertical offset, not horizontal
                ax.add_patch(plt.Rectangle((x0 + 0.1, 2.3 + shift), 1.5, 0.75, color="#3b4b63"))
                ax.add_patch(plt.Rectangle((x0 + 1.7, 2.3 - shift), 1.5, 0.75, color="#55647d"))
            else:
                ax.add_patch(plt.Rectangle((x0 + 0.1 + d1 * shift, 2.3), 1.5, 0.75, color="#3b4b63"))
                ax.add_patch(plt.Rectangle((x0 + 1.7 + d2 * shift, 2.3), 1.5, 0.75, color="#55647d"))
                ax.annotate("", xy=(x0 + 1.5 + d1 * shift, 3.35), xytext=(x0 + 1.5 + d1 * shift - d1 * 0.6, 3.35),
                            arrowprops=dict(arrowstyle="-|>", lw=2.5, color=col))
                ax.annotate("", xy=(x0 + 1.8 + d2 * shift, 3.35), xytext=(x0 + 1.8 + d2 * shift - d2 * 0.6, 3.35),
                            arrowprops=dict(arrowstyle="-|>", lw=2.5, color=col))
            if name == "Convergent" and p > 0.5:      # collision builds mountains
                ax.add_patch(plt.Polygon([[x0 + 1.35, 3.05], [x0 + 1.65, 3.05 + 0.5 * p],
                                          [x0 + 1.95, 3.05]], color=SAND))
            ax.text(x0 + 1.6, 1.85, gives, color=MUT, fontsize=13, ha="center")
        ax.text(6, 0.5, "the plates move a few cm a year — that is what builds mountains and shakes the ground",
                color=MUT, fontsize=14, ha="center")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)
