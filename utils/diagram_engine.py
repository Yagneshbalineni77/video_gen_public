"""
Deterministic diagram engine — the physics & maths counterpart to the chemistry engine.

Same principle: never let an image model draw exact things (graphs, vectors, circuits,
equations) — it garbles them. Compute them with real libraries:
  • matplotlib + numpy  → function graphs, geometry, free-body / vector diagrams
  • sympy               → exact symbolic math → clean LaTeX
  • schemdraw           → correct circuit diagrams

Every renderer takes `whiteboard=True`, which draws it in matplotlib's xkcd() hand-drawn
"teacher at the board" style — so the whiteboard look is exact and deterministic too.

All return a PNG path (transparent where useful) ready to composite / Ken-Burns.
"""
from __future__ import annotations

import contextlib
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

_DARK = (0.03, 0.05, 0.09)


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _style(whiteboard):
    """xkcd hand-drawn context for whiteboard, else a no-op."""
    if whiteboard:
        plt = _mpl()
        return plt.xkcd(scale=1.0, length=100, randomness=2)
    return contextlib.nullcontext()


def _save(fig, dest, transparent):
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(dest), transparent=transparent,
                facecolor=(fig.get_facecolor() if not transparent else "none"))
    import matplotlib.pyplot as plt
    plt.close(fig)
    return dest


# ── 1. function graphs (maths / physics) ──────────────────────────────────────
def plot_functions(exprs, dest, x_range=(-6, 6), n=500, whiteboard=False, dark=False,
                   title="", xlabel="x", ylabel="y", W=1920, H=1080):
    """exprs: list of (sympy-expr-string, label). e.g. [('sin(x)','sin x'), ('x**2/4','parabola')]."""
    import numpy as np
    import sympy as sp
    plt = _mpl()
    x = sp.symbols("x")
    xs = np.linspace(x_range[0], x_range[1], n)
    accent = ["#4ec3f7", "#f2c14e", "#7bd88f", "#ff6b6b", "#b892ff"]
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        for i, (expr, lab) in enumerate(exprs):
            f = sp.lambdify(x, sp.sympify(expr), "numpy")
            ys = f(xs)
            ax.plot(xs, np.array(ys, dtype=float), lw=5, color=accent[i % len(accent)], label=lab,
                    solid_capstyle="round", antialiased=True)
        ax.axhline(0, color=fg, lw=1.2, alpha=0.5); ax.axvline(0, color=fg, lw=1.2, alpha=0.5)
        ax.set_xlabel(xlabel, color=fg, fontsize=20); ax.set_ylabel(ylabel, color=fg, fontsize=20)
        ax.tick_params(colors=fg, labelsize=14)
        for s in ax.spines.values():
            s.set_color(fg); s.set_alpha(0.4)
        if title:
            ax.set_title(title, color=fg, fontsize=28, pad=16)
        if any(l for _, l in exprs):
            ax.legend(fontsize=16, facecolor="none", edgecolor="none", labelcolor=fg)
        ax.grid(True, alpha=0.18, color=fg)
        return _save(fig, dest, transparent=False)


# ── 2. exact equation (LaTeX via sympy + matplotlib mathtext) ─────────────────
def render_equation(expr_or_latex, dest, whiteboard=False, dark=True, fontsize=60):
    """Perfect math typography (fractions, √, ∫, superscripts). Pass a sympy string
    ('Integral(x**2,x)') or raw LaTeX. Transparent PNG for overlay compositing."""
    import sympy as sp
    plt = _mpl()
    try:
        latex = sp.latex(sp.sympify(expr_or_latex))
    except Exception:
        latex = str(expr_or_latex)                 # already LaTeX
    color = "#f2f5fa" if dark else "#14233c"
    with _style(whiteboard):
        fig = plt.figure(figsize=(12, 3), dpi=100)
        if not (whiteboard or not dark):
            fig.patch.set_alpha(0)
        fig.text(0.5, 0.5, f"${latex}$", ha="center", va="center",
                 fontsize=fontsize, color=color)
        return _save(fig, dest, transparent=True)


# ── 3. free-body / vector diagram (physics) ───────────────────────────────────
def free_body_diagram(forces, dest, title="", whiteboard=False, dark=False, W=1600, H=1200):
    """forces: list of (label, angle_deg, magnitude 0-1). 0°=right, 90°=up. Draws a block
    with correctly-directed labelled force arrows — never a hallucinated diagram."""
    import numpy as np
    plt = _mpl()
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        ax.add_patch(plt.Rectangle((-0.35, -0.35), 0.7, 0.7, fill=True,
                     facecolor="#4ec3f7" if dark else "#cfe6fb", edgecolor=fg, lw=2.5))
        accent = ["#ff6b6b", "#7bd88f", "#f2c14e", "#4ec3f7", "#b892ff"]
        for i, (lab, ang, mag) in enumerate(forces):
            a = np.deg2rad(ang); L = 0.4 + 1.4 * mag
            dx, dy = L * np.cos(a), L * np.sin(a)
            sx, sy = 0.35 * np.cos(a), 0.35 * np.sin(a)
            ax.annotate("", xy=(sx + dx, sy + dy), xytext=(sx, sy),
                        arrowprops=dict(arrowstyle="-|>", lw=4, color=accent[i % len(accent)],
                                        mutation_scale=30))
            # label just BEYOND the arrowhead (fixed offset along the arrow) so it never
            # sits on the head; strip underscores so "F_applied" reads "F applied"
            ax.text(sx + dx + 0.30 * np.cos(a), sy + dy + 0.30 * np.sin(a), lab.replace("_", " "),
                    color=fg, fontsize=21, ha="center", va="center", weight="bold")
        lim = 2.5                                   # square limits so up/down arrows never clip
        ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
        ax.set_aspect("equal"); ax.axis("off")
        if title:
            ax.set_title(title, color=fg, fontsize=28, pad=10)
        return _save(fig, dest, transparent=False)


# ── 4. right-triangle geometry (maths — Pythagoras etc.) ─────────────────────
def right_triangle(dest, a=3, b=4, whiteboard=False, dark=False, labels=True, squares=False, W=1600, H=1200):
    import numpy as np
    plt = _mpl()
    c = (a * a + b * b) ** 0.5
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        P = [(0, 0), (b, 0), (0, a)]
        ax.add_patch(plt.Polygon(P, fill=False, edgecolor=fg, lw=3))
        ax.add_patch(plt.Rectangle((0, 0), 0.3, 0.3, fill=False, edgecolor=fg, lw=2))   # right-angle mark
        if squares:
            # square on b (below), on a (left), AND on c (the hypotenuse) — the full proof:
            # area(a) + area(b) = area(c).
            ax.add_patch(plt.Rectangle((0, -b), b, b, fill=True, facecolor="#4ec3f7", alpha=0.32, edgecolor=fg))
            ax.add_patch(plt.Rectangle((-a, 0), a, a, fill=True, facecolor="#f2c14e", alpha=0.32, edgecolor=fg))
            ax.add_patch(plt.Polygon([(b, 0), (0, a), (a, a + b), (a + b, b)], closed=True,
                                     fill=True, facecolor="#7bd88f", alpha=0.32, edgecolor=fg))
        if labels:
            ax.text(b / 2, -0.4, f"b = {b:g}", color=fg, fontsize=22, ha="center", weight="bold")
            ax.text(-0.5, a / 2, f"a = {a:g}", color=fg, fontsize=22, va="center", weight="bold")
            ax.text(b / 2 + 0.28, a / 2 + 0.28, f"c = {c:g}", color="#ff6b6b", fontsize=22, weight="bold")
        # limits: fit the c-square (reaches ~a+b) when squares are shown
        if squares:
            hi = a + b + 0.8
            ax.set_xlim(-a - 0.7, hi); ax.set_ylim(-b - 0.7, hi)
        else:
            ax.set_xlim(-max(a, b) - 0.5, b + 0.8); ax.set_ylim(-b - 0.5, a + 0.8)
        ax.set_aspect("equal"); ax.axis("off")
        return _save(fig, dest, transparent=False)


# ── 5. circuit diagram (physics — schemdraw) ─────────────────────────────────
def render_circuit(dest, kind="series_rc", whiteboard=False, W=1600, H=1000):
    """A correct circuit schematic. kind ∈ {series_rc, voltage_divider, rl}. Extend freely."""
    import schemdraw
    import schemdraw.elements as e
    if whiteboard:
        schemdraw.theme("default")
    d = schemdraw.Drawing()
    if kind == "voltage_divider":
        d += e.SourceV().up().label("V")
        d += e.Resistor().right().label("R1")
        d += e.Resistor().down().label("R2")
        d += e.Line().left()
    elif kind == "rl":
        d += e.SourceV().up().label("V")
        d += e.Resistor().right().label("R")
        d += e.Inductor().down().label("L")
        d += e.Line().left()
    else:  # series_rc
        d += e.SourceV().up().label("V")
        d += e.Resistor().right().label("R")
        d += e.Capacitor().down().label("C")
        d += e.Line().left()
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(dest), dpi=150)
    return dest


# ── 6. ANIMATED deterministic clips (MP4) — real motion, never a stale 10s hold ──
def _accent():
    return ["#4ec3f7", "#f2c14e", "#7bd88f", "#ff6b6b", "#b892ff"]


def _save_anim(ani, fig, dest, fps):
    from matplotlib.animation import FFMpegWriter
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    ani.save(str(dest), writer=FFMpegWriter(fps=fps, codec="libx264",
             extra_args=["-pix_fmt", "yuv420p"]), dpi=100)
    import matplotlib.pyplot as plt
    plt.close(fig)
    return dest if dest.exists() else None


def animate_graph_sweep(exprs, dest, x_range=(-6, 6), seconds=6.0, fps=30, dark=True,
                        whiteboard=False, title="", xlabel="x", ylabel="y", W=1920, H=1080):
    """A function graph that DRAWS ON left-to-right (3Blue1Brown style), then holds complete."""
    import numpy as np
    import sympy as sp
    from matplotlib.animation import FuncAnimation
    plt = _mpl()
    x = sp.symbols("x")
    N = 320
    xs = np.linspace(x_range[0], x_range[1], N)
    funcs = []
    ymin, ymax = 1e9, -1e9
    for expr, lab in exprs:
        f = sp.lambdify(x, sp.sympify(expr), "numpy")
        ys = np.array(f(xs), dtype=float)
        funcs.append((ys, lab)); ymin = min(ymin, np.nanmin(ys)); ymax = max(ymax, np.nanmax(ys))
    pad = (ymax - ymin) * 0.12 + 1e-6
    acc = _accent()
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        # Designed, not default-matplotlib. The old look — thin axes, a dense grey grid, small
        # ticks — read as raw script output, which for a paid product looks cheap. Bold zero-axes,
        # a faint sparse grid, larger tick labels and breathing room instead.
        ax.axhline(0, color=fg, lw=2.4, alpha=0.85, zorder=2)
        ax.axvline(0, color=fg, lw=2.4, alpha=0.85, zorder=2)
        ax.set_xlim(*x_range); ax.set_ylim(ymin - pad, ymax + pad)
        ax.set_xlabel(xlabel, color=fg, fontsize=24, labelpad=8)
        ax.set_ylabel(ylabel, color=fg, fontsize=24, labelpad=8, rotation=0)
        ax.tick_params(colors=fg, labelsize=17, length=6, width=1.4)
        for s in ax.spines.values():
            s.set_visible(False)                      # the zero-axes ARE the frame
        if title:
            ax.set_title(title, color=fg, fontsize=34, fontweight="bold", pad=20)
        ax.grid(True, alpha=0.10, color=fg, linewidth=0.8)
        try:
            from matplotlib.ticker import MaxNLocator
            ax.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
            ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
        except Exception:
            pass
        lines = [ax.plot([], [], lw=5, color=acc[i % len(acc)], label=lab,
                         solid_capstyle="round")[0] for i, (_, lab) in enumerate(funcs)]
        if any(l for _, l in funcs):
            ax.legend(fontsize=16, facecolor="none", edgecolor="none", labelcolor=fg, loc="best")
        draw_frames = int(seconds * fps * 0.62); hold = int(seconds * fps) - draw_frames

        def update(fr):
            k = min(N, int(N * (fr + 1) / max(1, draw_frames))) if fr < draw_frames else N
            for (ys, _), ln in zip(funcs, lines):
                ln.set_data(xs[:k], ys[:k])
            return lines
        ani = FuncAnimation(fig, update, frames=draw_frames + hold, blit=True, interval=1000 / fps)
        return _save_anim(ani, fig, dest, fps)


def animate_projectile(dest, v0=20.0, angle=45.0, g=9.8, seconds=6.0, fps=30, dark=True,
                       whiteboard=False, W=1920, H=1080):
    """A ball following its real parabolic trajectory, leaving a glowing trail."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt = _mpl()
    th = np.deg2rad(angle); T = 2 * v0 * np.sin(th) / g
    t = np.linspace(0, T, 300)
    X = v0 * np.cos(th) * t; Y = v0 * np.sin(th) * t - 0.5 * g * t ** 2
    acc = _accent()
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        ax.set_xlim(-1, X.max() * 1.08); ax.set_ylim(-1, Y.max() * 1.25)
        ax.set_xlabel("distance (m)", color=fg, fontsize=18); ax.set_ylabel("height (m)", color=fg, fontsize=18)
        ax.tick_params(colors=fg, labelsize=13)
        for s in ax.spines.values():
            s.set_color(fg); s.set_alpha(0.4)
        ax.grid(True, alpha=0.16, color=fg)
        ax.set_title(f"Projectile · v={v0:g} m/s, θ={angle:g}°", color=fg, fontsize=24, pad=12)
        trail, = ax.plot([], [], lw=3, color=acc[0], alpha=0.7)
        ball, = ax.plot([], [], "o", ms=20, color=acc[3])
        n = len(t); draw = int(seconds * fps * 0.72); hold = int(seconds * fps) - draw

        def update(fr):
            k = min(n, int(n * (fr + 1) / max(1, draw))) if fr < draw else n
            trail.set_data(X[:k], Y[:k]); ball.set_data([X[k - 1]], [Y[k - 1]])
            return trail, ball
        ani = FuncAnimation(fig, update, frames=draw + hold, blit=True, interval=1000 / fps)
        return _save_anim(ani, fig, dest, fps)


def animate_wave(dest, kind="sine", seconds=6.0, fps=30, dark=True, whiteboard=False, W=1920, H=1080):
    """A travelling wave oscillating (sine / transverse)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt = _mpl()
    xs = np.linspace(0, 4 * np.pi, 400)
    acc = _accent()
    with _style(whiteboard):
        fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
        fg = "#eef2f8" if dark else "#14233c"
        if dark:
            fig.patch.set_facecolor(_DARK); ax.set_facecolor(_DARK)
        ax.set_xlim(0, 4 * np.pi); ax.set_ylim(-1.6, 1.6); ax.axis("off")
        ax.set_title("Wave", color=fg, fontsize=24, pad=12)
        line, = ax.plot([], [], lw=5, color=acc[0], solid_capstyle="round")
        frames = int(seconds * fps)

        def update(fr):
            ph = 2 * np.pi * fr / fps
            line.set_data(xs, np.sin(xs - ph))
            return line,
        ani = FuncAnimation(fig, update, frames=frames, blit=True, interval=1000 / fps)
        return _save_anim(ani, fig, dest, fps)
