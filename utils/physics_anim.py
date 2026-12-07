"""
Rich, deterministic STEM concept animations (physics · chemistry · maths) — the "show it, don't spell it" layer.

Clean text cards explain; these SHOW the actual physics happening: the stress–strain
curve drawing itself with its elastic/plastic regions, a wire elongating under load, a
block shearing into a parallelogram, a cube compressed from all sides, a spring obeying
Hooke's law. All matplotlib FuncAnimation → MP4 (libx264, yuv420p), dark 3B1B-style with
brand accents, labelled, physically correct. Each returns the dest path or None.

These are wired as truth markers ({{stressstrain}} {{stretch}} {{shear}} {{bulk}} {{spring}})
so the Visual Director can route a physics beat to a real animated diagram instead of a slide.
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
CORAL_HEX = "#ff8a78"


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
def stress_strain_curve(dest, seconds=8.0, fps=30):
    """The defining diagram of the chapter: σ–ε curve drawing itself, with the
    proportional limit, elastic limit, yield, ultimate strength and fracture called
    out as the pen reaches them; elastic region shaded teal, plastic region warm."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()

    # control points (strain, stress) → a realistic engineering stress–strain curve
    cx = [0.00, 0.10, 0.135, 0.16, 0.22, 0.55, 0.72, 0.85]
    cy = [0.00, 3.00, 3.55, 3.42, 3.60, 6.00, 5.85, 4.30]
    xg = np.linspace(0, cx[-1], 400)
    yg = np.interp(xg, cx, cy)
    # 4 well-separated call-outs (point → staggered label with a leader line)
    marks = [(0.10, 3.00, "Proportional limit", TEAL, (0.055, 1.35), "right"),
             (0.16, 3.42, "Yield point", GREEN, (0.055, 5.05), "right"),
             (0.55, 6.00, "Ultimate strength", LIME, (0.55, 6.85), "center"),
             (0.85, 4.30, "Fracture", RED, (0.90, 3.05), "left")]

    ax.set_xlim(-0.06, 1.04); ax.set_ylim(-0.9, 7.7)
    ax.annotate("", xy=(0.98, 0), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.2))
    ax.annotate("", xy=(0, 7.1), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.2))
    ax.text(0.99, -0.55, "Strain  (ε)", color=INK, fontsize=20, ha="right", fontweight="bold")
    ax.text(0.03, 7.15, "Stress  (σ)", color=INK, fontsize=20, ha="left", fontweight="bold")
    pass  # title removed — overlay + caption provide context

    line, = ax.plot([], [], color=INK, lw=4, solid_capstyle="round")
    e_fill = [None]; p_fill = [None]
    dots, labels, leaders = [], [], []
    for mx, my, txt, col, (lx, ly), ha in marks:
        d, = ax.plot([], [], "o", ms=13, mec=INK, mew=1.5, color=col)
        d.set_alpha(0)
        t = ax.text(lx, ly, txt, fontsize=18, fontweight="bold", color=col, ha=ha, va="center", alpha=0)
        ln, = ax.plot([mx, lx], [my, ly], color=col, lw=1.3, alpha=0)
        dots.append(d); labels.append(t); leaders.append(ln)
    hold = int(fps * 1.2)
    N = int(seconds * fps)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        k = int(prog * len(xg))
        line.set_data(xg[:k], yg[:k])
        cur_x = xg[k - 1] if k else 0
        if e_fill[0] is None and cur_x >= 0.16:
            m = xg <= 0.16
            e_fill[0] = ax.fill_between(xg[m], 0, yg[m], color=TEAL, alpha=0.18)
            ax.text(0.085, 0.85, "elastic", color=TEAL, fontsize=15, ha="center", rotation=60, alpha=0.9)
        if p_fill[0] is None and cur_x >= 0.85:
            m = (xg >= 0.16)
            p_fill[0] = ax.fill_between(xg[m], 0, yg[m], color=RED, alpha=0.10)
            ax.text(0.52, 0.6, "plastic", color=RED, fontsize=15, ha="center", alpha=0.85)
        for (mx, my, txt, col, lxy, ha), dt, lb, ln in zip(marks, dots, labels, leaders):
            if cur_x >= mx - 1e-3:
                dt.set_alpha(1); lb.set_alpha(1); ln.set_alpha(0.55)
        return line,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def stretch_rod(dest, seconds=7.0, fps=30):
    """A fixed wire of length L stretches by ΔL under a hanging load F — showing
    tensile stress = F/A and longitudinal strain = ΔL/L."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 10); ax.set_ylim(0, 10)

    top = 9.2; L = 5.2; wx = 4.6; ww = 0.5; dLmax = 1.4
    # fixed ceiling (hatched)
    ax.add_patch(plt.Rectangle((wx - 1.6, top), 3.2, 0.5, facecolor=MUT, edgecolor=INK, hatch="////", lw=1.5))
    ax.text(0.5, 0.5, "", transform=ax.transData)
    pass  # title removed — overlay + caption provide context
    # reference original-length bracket (dashed, static)
    ax.plot([wx + 1.7, wx + 1.7], [top - L, top], ls="--", color=MUT, lw=1.6)
    ax.text(wx + 1.95, top - L / 2, "L", color=MUT, fontsize=22, va="center", fontweight="bold")

    wire = plt.Rectangle((wx - ww / 2, top - L), ww, L, facecolor=TEAL, edgecolor=INK, lw=1.5)
    ax.add_patch(wire)
    weight = plt.Rectangle((wx - 0.9, top - L - 1.2), 1.8, 1.2, facecolor="#25406a", edgecolor=INK, lw=1.8)
    ax.add_patch(weight)
    farrow = ax.annotate("", xy=(wx, top - L - 2.2), xytext=(wx, top - L - 1.25),
                         arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3.5))
    ftext = ax.text(wx + 0.4, top - L - 1.9, "F", color=LIME, fontsize=24, fontweight="bold")
    dbrack = ax.plot([], [], color=LIME, lw=2)[0]
    dtext = ax.text(0, 0, "", color=LIME, fontsize=20, fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        dL = dLmax * prog
        wire.set_height(L + dL); wire.set_y(top - L - dL)
        weight.set_y(top - L - dL - 1.2)
        farrow.xy = (wx, top - L - dL - 2.2)
        farrow.set_position((wx, top - L - dL - 1.25))
        ftext.set_position((wx + 0.4, top - L - dL - 1.9))
        if dL > 0.05:
            y0 = top - L; y1 = top - L - dL
            dbrack.set_data([wx - 1.5, wx - 1.5], [y1, y0])
            dtext.set_text("ΔL"); dtext.set_alpha(1); dtext.set_position((wx - 2.15, (y0 + y1) / 2))
        return wire,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def shear_block(dest, seconds=7.0, fps=30):
    """A block fixed at its base, a tangential force on the top face → it skews into a
    parallelogram; the shear angle θ is the shear strain."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 10); ax.set_ylim(0, 10)
    pass  # title removed — overlay + caption provide context
    bx, by, s = 3.2, 2.2, 3.4
    # fixed ground
    ax.add_patch(plt.Rectangle((bx - 1.2, by - 0.55), s + 2.4, 0.55, facecolor=MUT,
                               edgecolor=INK, hatch="////", lw=1.4))
    from matplotlib.patches import Polygon
    poly = Polygon([[bx, by], [bx + s, by], [bx + s, by + s], [bx, by + s]],
                   closed=True, facecolor="#25406a", edgecolor=TEAL, lw=2.4)
    ax.add_patch(poly)
    farrow = ax.annotate("", xy=(bx + s + 1.6, by + s), xytext=(bx + s - 0.2, by + s),
                         arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3.5))
    ax.text(bx + s + 1.7, by + s + 0.05, "F", color=LIME, fontsize=24, fontweight="bold", va="center")
    arc = ax.plot([], [], color=LIME, lw=2.2)[0]
    th = ax.text(0, 0, "", color=LIME, fontsize=22, fontweight="bold", alpha=0)
    dxmax = 1.5; N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        dx = dxmax * prog
        poly.set_xy([[bx, by], [bx + s, by], [bx + s + dx, by + s], [bx + dx, by + s]])
        farrow.xy = (bx + s + dx + 1.6, by + s); farrow.set_position((bx + s + dx - 0.2, by + s))
        if dx > 0.05:
            ang = np.arctan2(dx, s)
            t = np.linspace(np.pi / 2 - ang, np.pi / 2, 30)
            r = 1.1
            arc.set_data(bx + r * np.cos(t), by + r * np.sin(t))
            th.set_text("θ"); th.set_alpha(1); th.set_position((bx + 0.55, by + 1.35))
        return poly,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def compress_cube(dest, seconds=6.5, fps=30):
    """A body squeezed by equal pressure from every side → volume strain (bulk modulus)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Polygon
    plt, fig, ax = _fig()
    ax.set_xlim(0, 10); ax.set_ylim(0, 10)
    pass  # title removed — overlay + caption provide context
    cx, cy = 5.0, 4.7; d = 1.1  # depth offset for the iso look

    def cube_polys(h):
        front = [[cx - h, cy - h], [cx + h, cy - h], [cx + h, cy + h], [cx - h, cy + h]]
        top = [[cx - h, cy + h], [cx + h, cy + h], [cx + h + d, cy + h + d], [cx - h + d, cy + h + d]]
        side = [[cx + h, cy - h], [cx + h + d, cy - h + d], [cx + h + d, cy + h + d], [cx + h, cy + h]]
        return front, top, side

    f0, t0, s0 = cube_polys(1.7)
    front = Polygon(f0, closed=True, facecolor="#25406a", edgecolor=TEAL, lw=2.2)
    top = Polygon(t0, closed=True, facecolor="#1c3050", edgecolor=TEAL, lw=2.2)
    side = Polygon(s0, closed=True, facecolor="#152640", edgecolor=TEAL, lw=2.2)
    for p in (top, side, front):
        ax.add_patch(p)
    arrows = []
    for _ in range(6):
        arrows.append(ax.annotate("", xy=(cx, cy), xytext=(cx, cy),
                                  arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3)))
    ax.text(cx, 1.5, "P  equal on every face", color=LIME, fontsize=20, ha="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        h = 1.7 - 0.5 * prog
        f, t, s = cube_polys(h)
        front.set_xy(f); top.set_xy(t); side.set_xy(s)
        gap = 0.55 + 0.8 * (1 - prog)
        dirs = [(-1, 0), (1, 0), (0, -1), (0, 1), (0.7, 0.7), (-0.7, -0.7)]
        for a, (ux, uy) in zip(arrows, dirs):
            ex, ey = cx + ux * (h + 0.15), cy + uy * (h + 0.15)
            a.xy = (ex, ey); a.set_position((cx + ux * (h + gap), cy + uy * (h + gap)))
        return front,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def spring_hooke(dest, seconds=7.0, fps=30):
    """A spring extends in proportion to the load — Hooke's law F = k·x — with the
    straight F–x line tracing out beside it."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 10); ax.set_ylim(0, 10)
    ax.text(2.7, 9.5, "Hooke's Law", color=INK, fontsize=26, ha="center", fontweight="bold")
    ax.add_patch(plt.Rectangle((1.4, 8.5), 2.6, 0.4, facecolor=MUT, edgecolor=INK, hatch="////", lw=1.4))
    sx = 2.7; coils = 9; natural = 3.6; extra = 2.2
    spring, = ax.plot([], [], color=TEAL, lw=3)
    weight = plt.Rectangle((sx - 0.7, 0), 1.4, 1.0, facecolor="#25406a", edgecolor=INK, lw=1.6)
    ax.add_patch(weight)
    farrow = ax.annotate("", xy=(sx, 0), xytext=(sx, 0), arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3))
    # F–x graph on the right
    gx0, gy0, gw, gh = 5.6, 2.4, 3.6, 5.2
    ax.annotate("", xy=(gx0 + gw, gy0), xytext=(gx0, gy0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.annotate("", xy=(gx0, gy0 + gh), xytext=(gx0, gy0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.text(gx0 + gw, gy0 - 0.45, "extension x", color=INK, fontsize=17, ha="right", fontweight="bold")
    ax.text(gx0 + 0.1, gy0 + gh + 0.1, "force F", color=INK, fontsize=17, ha="left", fontweight="bold")
    ax.text(gx0 + gw * 0.62, gy0 + gh * 0.72, "F = k·x", color=LIME, fontsize=22, fontweight="bold")
    gline, = ax.plot([], [], color=LIME, lw=3.5, solid_capstyle="round")
    gdot, = ax.plot([], [], "o", ms=12, color=LIME, mec=INK)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def coil(top_y, bot_y):
        ys = np.linspace(top_y, bot_y, 220)
        xs = sx + 0.55 * np.sin(np.linspace(0, coils * 2 * np.pi, 220))
        xs[:6] = sx; xs[-6:] = sx
        return xs, ys

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        length = natural + extra * prog
        top_y = 8.5; bot_y = top_y - length
        xs, ys = coil(top_y, bot_y)
        spring.set_data(xs, ys)
        weight.set_y(bot_y - 1.0)
        farrow.xy = (sx, bot_y - 2.0); farrow.set_position((sx, bot_y - 1.05))
        xx = np.linspace(0, prog, 40)
        gline.set_data(gx0 + xx * gw, gy0 + xx * gh)
        gdot.set_data([gx0 + prog * gw], [gy0 + prog * gh])
        return spring,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def ray_optics(dest, seconds=8.0, fps=30, f=2.0, u=6.0, h=2.0):
    """A converging (convex) lens forming a real, inverted image — the three principal
    rays draw one at a time, then the image arrow appears where they cross. Positions come
    from the thin-lens equation (1/v − 1/u = 1/f), so the geometry is always correct."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-8.5, 6.5); ax.set_ylim(-4.2, 4.2)
    v = 1.0 / (1.0 / f - 1.0 / u)          # image distance (real, right side)
    hi = -h * v / u                         # image height (negative → inverted)
    # principal axis + lens
    ax.plot([-8.3, 6.3], [0, 0], color=MUT, lw=1.6)
    from matplotlib.patches import Ellipse
    ax.add_patch(Ellipse((0, 0), 0.55, 6.6, facecolor="#1c3050", edgecolor=TEAL, lw=2, alpha=0.9))
    ax.annotate("", xy=(0, 3.5), xytext=(0, 3.1), arrowprops=dict(arrowstyle="-|>", color=TEAL, lw=1.6))
    ax.annotate("", xy=(0, -3.5), xytext=(0, -3.1), arrowprops=dict(arrowstyle="-|>", color=TEAL, lw=1.6))
    for x, lab in [(f, "F"), (-f, "F"), (2 * f, "2F"), (-2 * f, "2F")]:
        ax.plot(x, 0, "o", ms=7, color=INK)
        ax.text(x, -0.42, lab, color=MUT, fontsize=15, ha="center", fontweight="bold")
    # object (upright arrow)
    ax.annotate("", xy=(-u, h), xytext=(-u, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=3.5))
    ax.text(-u, h + 0.25, "object", color=INK, fontsize=15, ha="center", fontweight="bold")
    tip = (-u, h)
    # the three principal rays, each as a polyline of segments revealed progressively
    rays = [
        ([tip, (0, h), (v, hi), (6.3, hi + (hi - h) / (v - 0) * (6.3 - v))], LIME),   # parallel → through F'
        ([tip, (0, 0), (6.3, 0 + (0 - h) / (0 - (-u)) * (6.3 - (-u)))], TEAL),          # through optical centre
        ([tip, (0, hi), (6.3, hi)], "#ff8a78"),                                          # through F → parallel
    ]
    lines = [ax.plot([], [], color=c, lw=2.4, solid_capstyle="round")[0] for _, c in rays]
    img = ax.annotate("", xy=(v, hi), xytext=(v, 0), arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3.5, alpha=0))
    img_t = ax.text(v, hi - 0.3, "image", color=LIME, fontsize=15, ha="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def polyline_upto(pts, frac):
        # total length param → return the drawn portion
        segs = np.array(pts, float)
        d = np.sqrt(((segs[1:] - segs[:-1]) ** 2).sum(1)); total = d.sum()
        want = frac * total; out = [segs[0]]; acc = 0
        for i in range(len(d)):
            if acc + d[i] <= want:
                out.append(segs[i + 1]); acc += d[i]
            else:
                t = (want - acc) / d[i] if d[i] else 1
                out.append(segs[i] + t * (segs[i + 1] - segs[i])); break
        a = np.array(out); return a[:, 0], a[:, 1]

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        # rays draw sequentially across the first 75% of progress
        for k, (pts, _) in enumerate(rays):
            local = np.clip((prog - k * 0.22) / 0.34, 0, 1)
            if local > 0:
                xs, ys = polyline_upto(pts, local); lines[k].set_data(xs, ys)
        if prog > 0.8:                      # image appears once rays have converged
            a = _ease((prog - 0.8) / 0.2)
            img.arrow_patch.set_alpha(a); img_t.set_alpha(a)
        return lines[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def bohr_shells(Z):
    """Electron distribution per shell (Bohr–Bury scheme) — correct for CBSE Bohr diagrams."""
    shells, remaining, n = [], int(Z), 1
    while remaining > 0:
        put = min(remaining, 2 * n * n); shells.append(put); remaining -= put; n += 1
    changed = True
    while changed:                          # enforce outermost ≤ 8, penultimate ≤ 18
        changed = False
        for i in range(len(shells)):
            cap = 8 if i == len(shells) - 1 else (18 if i == len(shells) - 2 else 2 * (i + 1) ** 2)
            if shells[i] > cap:
                ex = shells[i] - cap; shells[i] = cap
                if i + 1 < len(shells): shells[i + 1] += ex
                else: shells.append(ex)
                changed = True
    return shells


def bohr_atom(dest, seconds=7.0, fps=30, Z=11, symbol="Na", name="Sodium"):
    """A Bohr model: nucleus + concentric electron shells with the electrons orbiting,
    plus the shell configuration (e.g. 2, 8, 1). Distribution is physically correct."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    shells = bohr_shells(Z)
    rmax = 1.5 + 1.15 * len(shells)
    lim = rmax + 1.1
    ax.set_xlim(-lim * 1.6, lim * 1.6); ax.set_ylim(-lim, lim)
    ax.set_aspect("equal")
    # nucleus
    from matplotlib.patches import Circle
    ax.add_patch(Circle((0, 0), 0.62, facecolor=RED, edgecolor=INK, lw=1.5, zorder=5))
    ax.text(0, 0, symbol, color="white", fontsize=26, ha="center", va="center", fontweight="bold", zorder=6)
    labels = "KLMNOP"
    shell_circles, e_dots = [], []
    for n, cnt in enumerate(shells):
        r = 1.5 + 1.15 * n
        c = plt.Circle((0, 0), r, fill=False, edgecolor=TEAL, lw=1.4, alpha=0)
        ax.add_patch(c); shell_circles.append((c, r, cnt))
        ax.text(0, r, labels[n] if n < len(labels) else str(n + 1), color=MUT,
                fontsize=13, ha="center", va="bottom", alpha=0.0)  # placeholder (kept simple)
        dots = ax.plot([], [], "o", ms=13, color=LIME, mec=INK, mew=1.2, alpha=0)[0]
        e_dots.append(dots)
    ax.text(0, lim - 0.5, f"{name}  (Z = {Z})", color=INK, fontsize=24, ha="center", fontweight="bold")
    ax.text(0, -lim + 0.4, "  ".join(str(s) for s in shells), color=LIME, fontsize=26, ha="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.2)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        t = i / fps
        for n, ((c, r, cnt), dots) in enumerate(zip(shell_circles, e_dots)):
            appear = _ease(np.clip((prog - n * 0.14) / 0.3, 0, 1))
            c.set_alpha(0.6 * appear)
            if appear > 0.05:
                spd = 0.6 / (n + 1)          # inner shells orbit faster
                ang = np.linspace(0, 2 * np.pi, cnt, endpoint=False) + t * spd + n
                dots.set_data(r * np.cos(ang), r * np.sin(ang)); dots.set_alpha(appear)
        return e_dots[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def unit_circle(dest, seconds=8.0, fps=30):
    """The unit circle generating the sine wave: as the angle θ sweeps, the point's
    height (sin θ) traces out y = sin θ on the right, with cos θ / sin θ legs labelled.
    Shows WHERE trig comes from instead of just stating ratios."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    x0 = 1.7                                 # sine graph starts here
    ax.set_xlim(-1.6, x0 + 2 * np.pi + 0.4); ax.set_ylim(-1.7, 1.7)
    ax.set_aspect("equal")
    # circle + axes
    ax.add_patch(plt.Circle((0, 0), 1, fill=False, edgecolor=MUT, lw=1.6))
    ax.plot([-1.35, 1.35], [0, 0], color=MUT, lw=1); ax.plot([0, 0], [-1.35, 1.35], color=MUT, lw=1)
    # graph axes
    ax.plot([x0, x0 + 2 * np.pi], [0, 0], color=MUT, lw=1.2)
    ax.annotate("", xy=(x0 + 2 * np.pi + 0.3, 0), xytext=(x0 + 2 * np.pi, 0), arrowprops=dict(arrowstyle="-|>", color=MUT, lw=1.2))
    ax.text(x0 + 2 * np.pi + 0.35, -0.35, "θ", color=INK, fontsize=18, fontweight="bold")
    ax.text(x0 + np.pi, 1.45, "y = sin θ", color=LIME, fontsize=20, ha="center", fontweight="bold")
    radius, = ax.plot([], [], color=INK, lw=2.5)
    pt, = ax.plot([], [], "o", ms=12, color=INK)
    sin_leg, = ax.plot([], [], color=LIME, lw=3)
    cos_leg, = ax.plot([], [], color=TEAL, lw=3)
    wave, = ax.plot([], [], color=LIME, lw=3, solid_capstyle="round")
    conn, = ax.plot([], [], color=LIME, lw=1, ls="--", alpha=0.6)
    wpt, = ax.plot([], [], "o", ms=10, color=LIME)
    sin_lbl = ax.text(0, 0, "", color=LIME, fontsize=17, fontweight="bold")
    cos_lbl = ax.text(0, 0, "", color=TEAL, fontsize=17, fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.0)

    def frame(i):
        prog = _ease(min(1.0, i / max(1, N - hold)))
        th = prog * 2 * np.pi
        c, s = np.cos(th), np.sin(th)
        radius.set_data([0, c], [0, s]); pt.set_data([c], [s])
        sin_leg.set_data([c, c], [0, s]); cos_leg.set_data([0, c], [0, 0])
        sin_lbl.set_position((c + 0.08, s / 2)); sin_lbl.set_text("sin θ")
        cos_lbl.set_position((c / 2 - 0.1, -0.22)); cos_lbl.set_text("cos θ")
        ts = np.linspace(0, th, max(2, int(th * 40)))
        wave.set_data(x0 + ts, np.sin(ts))
        wpt.set_data([x0 + th], [s]); conn.set_data([c, x0 + th], [s, s])
        return wave,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def vector_add(dest, seconds=7.0, fps=30):
    """Parallelogram law of vector addition: A and B draw from a common origin, the
    parallelogram completes, and the resultant R is its diagonal. Geometrically exact."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-0.8, 9); ax.set_ylim(-0.8, 6.6); ax.set_aspect("equal")
    O = np.array([0.7, 0.7]); A = np.array([4.4, 1.0]); B = np.array([1.5, 3.7])
    Ap, Bp, C = O + A, O + B, O + A + B
    aA = ax.annotate("", xy=O, xytext=O, arrowprops=dict(arrowstyle="-|>", color=TEAL, lw=3.5))
    aB = ax.annotate("", xy=O, xytext=O, arrowprops=dict(arrowstyle="-|>", color=VIOLET, lw=3.5))
    aR = ax.annotate("", xy=O, xytext=O, arrowprops=dict(arrowstyle="-|>", color=LIME, lw=4.5))
    d1, = ax.plot([], [], ls="--", color=MUT, lw=1.5); d2, = ax.plot([], [], ls="--", color=MUT, lw=1.5)
    lA = ax.text(0, 0, "", color=TEAL, fontsize=22, fontweight="bold", alpha=0)
    lB = ax.text(0, 0, "", color=VIOLET, fontsize=22, fontweight="bold", alpha=0)
    lR = ax.text(0, 0, "", color=LIME, fontsize=24, fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def grow(ann, tail, head, f):
        h = tail + (head - tail) * _ease(np.clip(f, 0, 1))
        ann.set_position(tail); ann.xy = (h[0], h[1]); return h

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        grow(aA, O, Ap, p / 0.3)
        if p > 0.06: lA.set_alpha(1); lA.set_text("A"); lA.set_position(((O + Ap) / 2 + [0, -0.35]))
        grow(aB, O, Bp, (p - 0.28) / 0.28)
        if p > 0.34: lB.set_alpha(1); lB.set_text("B"); lB.set_position(((O + Bp) / 2 + [-0.35, 0.05]))
        if p > 0.56:
            f = _ease(np.clip((p - 0.56) / 0.2, 0, 1))
            d1.set_data([Ap[0], Ap[0] + (C - Ap)[0] * f], [Ap[1], Ap[1] + (C - Ap)[1] * f])
            d2.set_data([Bp[0], Bp[0] + (C - Bp)[0] * f], [Bp[1], Bp[1] + (C - Bp)[1] * f])
        if p > 0.76:
            grow(aR, O, C, (p - 0.76) / 0.24)
            # offset the label PERPENDICULAR to the resultant, not by a token amount along it —
            # "R = A + B" used to lie directly on top of the R line.
            d = (C - O); n = np.array([-d[1], d[0]]); n = n / (np.hypot(*n) + 1e-9)
            lR.set_alpha(1); lR.set_text("R = A + B"); lR.set_position((O + C) / 2 + n * 0.95)
        return aR,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def derivative_tangent(dest, seconds=8.0, fps=30):
    """The derivative IS the slope of the tangent: a point sweeps the curve, the tangent
    line rotates with it (green where slope>0, red where <0), slope value read out live."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-3.5, 3.5); ax.set_ylim(-3.4, 3.4)
    f = lambda x: 0.2 * x ** 3 - 1.2 * x
    df = lambda x: 0.6 * x ** 2 - 1.2
    xs = np.linspace(-3.2, 3.2, 400)
    ax.plot([-3.4, 3.4], [0, 0], color=MUT, lw=1); ax.plot([0, 0], [-3.3, 3.3], color=MUT, lw=1)
    ax.plot(xs, f(xs), color=TEAL, lw=3.2)
    tang, = ax.plot([], [], lw=3.2, solid_capstyle="round")
    pt, = ax.plot([], [], "o", ms=13, mec=INK, mew=1.2)
    txt = ax.text(0, 3.0, "", fontsize=23, fontweight="bold", ha="center")
    N = int(seconds * fps); hold = int(fps * 0.6)

    def frame(i):
        p = min(1.0, i / max(1, N - hold))
        x = -3.0 + 6.0 * p; y = f(x); m = df(x); dx = 1.35
        col = GREEN if m >= 0 else RED
        tang.set_data([x - dx, x + dx], [y - m * dx, y + m * dx]); tang.set_color(col)
        pt.set_data([x], [y]); pt.set_color(col)
        txt.set_text(f"slope = dy/dx = {m:+.2f}"); txt.set_color(col)
        return tang,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def titration_curve(dest, seconds=7.0, fps=30):
    """A strong acid–strong base titration curve drawing itself, pH vs volume, with the
    steep jump and the equivalence point (pH 7) called out."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-4, 52); ax.set_ylim(-1.4, 15)
    V = np.linspace(0, 50, 400); pH = 1 + 12 / (1 + np.exp(-(V - 25) / 1.2))
    ax.annotate("", xy=(51, 0), xytext=(-1, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.annotate("", xy=(0, 14.6), xytext=(0, -1), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.text(50, -1.0, "Volume of base added (mL)", color=INK, fontsize=16, ha="right", fontweight="bold")
    ax.text(1.2, 14.3, "pH", color=INK, fontsize=19, fontweight="bold")
    ax.plot([0, 50], [7, 7], color=MUT, lw=1, ls=":")
    ax.text(-1.5, 7, "7", color=MUT, fontsize=14, ha="right", va="center")
    line, = ax.plot([], [], color=LIME, lw=4, solid_capstyle="round")
    eqd, = ax.plot([], [], "o", ms=15, color=CORAL_HEX, mec=INK, mew=1.4)
    eqt = ax.text(26.5, 8.2, "", color=CORAL_HEX, fontsize=17, fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold))); k = int(p * len(V))
        line.set_data(V[:k], pH[:k])
        if k and V[k - 1] >= 25:
            eqd.set_data([25], [7]); eqt.set_alpha(1); eqt.set_text("equivalence point (pH 7)")
        return line,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def field_lines(dest, seconds=6.5, fps=30):
    """Electric field lines of a dipole (+ and − charge) — computed from the real field
    (Coulomb superposition), streamlined and revealed. Lines run from + to −."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-5, 5); ax.set_ylim(-2.9, 2.9); ax.set_aspect("equal")
    qs = [(1, np.array([-1.4, 0.0])), (-1, np.array([1.4, 0.0]))]
    gx, gy = np.meshgrid(np.linspace(-5, 5, 240), np.linspace(-2.9, 2.9, 150))
    Ex = np.zeros_like(gx); Ey = np.zeros_like(gy)
    for q, p in qs:
        dx, dy = gx - p[0], gy - p[1]
        r3 = (dx * dx + dy * dy) ** 1.5 + 1e-6
        Ex += q * dx / r3; Ey += q * dy / r3
    strm = ax.streamplot(gx, gy, Ex, Ey, color=TEAL, linewidth=1.4, density=1.5, arrowsize=1.2)
    strm.lines.set_alpha(0); 
    for art in ax.patches:  # streamplot arrowheads are FancyArrowPatches added to ax.patches
        art.set_alpha(0)
    arrow_patches = list(ax.patches)
    from matplotlib.patches import Circle
    cpos = Circle(qs[0][1], 0.36, facecolor=RED, edgecolor=INK, lw=1.5, zorder=6)
    cneg = Circle(qs[1][1], 0.36, facecolor=TEAL, edgecolor=INK, lw=1.5, zorder=6)
    ax.add_patch(cpos); ax.add_patch(cneg)
    ax.text(*qs[0][1], "+", color="white", fontsize=26, ha="center", va="center", zorder=7, fontweight="bold")
    ax.text(*qs[1][1], "–", color="white", fontsize=28, ha="center", va="center", zorder=7, fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        a = _ease(min(1.0, i / max(1, N - hold)))
        strm.lines.set_alpha(0.9 * a)
        for art in arrow_patches:
            art.set_alpha(0.9 * a)
        return strm.lines,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def conic_sections(dest, seconds=8.0, fps=30):
    """The four conic sections — circle, ellipse, parabola, hyperbola — each drawn with
    its standard equation, revealed one at a time in a 2×2 grid."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 10); ax.set_ylim(0, 6); ax.axis("off")
    cells = [(2.5, 4.4, "Circle", "x² + y² = r²", TEAL),
             (7.5, 4.4, "Ellipse", "x²/a² + y²/b² = 1", GREEN),
             (2.5, 1.5, "Parabola", "y² = 4ax", LIME),
             (7.5, 1.5, "Hyperbola", "x²/a² − y²/b² = 1", VIOLET)]
    curves = []
    for cx, cy, name, eq, col in cells:
        ln, = ax.plot([], [], color=col, lw=3)
        t1 = ax.text(cx, cy + 1.15, name, color=col, fontsize=19, ha="center", fontweight="bold", alpha=0)
        t2 = ax.text(cx, cy - 1.15, eq, color=INK, fontsize=15, ha="center", alpha=0)
        curves.append((ln, t1, t2, cx, cy, name))
    N = int(seconds * fps); hold = int(fps * 1.4)

    def shape(name, cx, cy, f):
        s = 0.85
        if name == "Circle":
            th = np.linspace(0, 2 * np.pi * f, 120); return cx + s * np.cos(th), cy + s * np.sin(th)
        if name == "Ellipse":
            th = np.linspace(0, 2 * np.pi * f, 120); return cx + 1.15 * np.cos(th), cy + 0.7 * np.sin(th)
        if name == "Parabola":
            y = np.linspace(-0.95, 0.95, 80) * (0.3 + 0.7 * f); return cx - 0.4 + 1.15 * y ** 2, cy + y
        th = np.linspace(-0.9, 0.9, 60) * (0.3 + 0.7 * f)     # hyperbola (both branches)
        x1 = cx - 0.55 - 0.6 * np.cosh(th); x2 = cx + 0.55 + 0.6 * np.cosh(th); yy = cy + 0.9 * np.sinh(th)
        return np.concatenate([x1, [np.nan], x2]), np.concatenate([yy, [np.nan], yy])

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (ln, t1, t2, cx, cy, name) in enumerate(curves):
            f = _ease(np.clip((p - k * 0.2) / 0.28, 0, 1))
            if f > 0.02:
                xs, ys = shape(name, cx, cy, f); ln.set_data(xs, ys)
                t1.set_alpha(min(1, f * 1.5)); t2.set_alpha(min(1, f * 1.5))
        return curves[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def orbital_shapes(dest, seconds=6.5, fps=30):
    """Atomic orbital shapes: the spherical s orbital and the three dumbbell p orbitals
    (px, py, pz) shown SEPARATELY, each with its two + / − phase lobes."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Ellipse, Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 14); ax.set_ylim(0, 6); ax.axis("off"); ax.set_aspect("equal")
    cy = 3.3
    # s orbital
    s_orb = Circle((2.4, cy), 1.25, facecolor=TEAL, edgecolor=INK, lw=1.5, alpha=0)
    ax.add_patch(s_orb)
    s_lab = ax.text(2.4, 1.15, "s  (spherical)", color=TEAL, fontsize=18, ha="center", fontweight="bold", alpha=0)
    # px, py, pz as separate clean dumbbells (two phase-coloured lobes each)
    lobes, p_labels = [], []
    for pcx, name, ang in [(6.1, "pₓ", 0), (9.0, "p_y", 45), (11.9, "p_z", 90)]:
        for sign, col in [(1, TEAL), (-1, CORAL_HEX)]:
            e = Ellipse((pcx, cy), 2.0, 0.9, angle=ang, facecolor=col, edgecolor=INK, lw=1.2, alpha=0)
            dx = sign * 0.78 * np.cos(np.radians(ang)); dy = sign * 0.78 * np.sin(np.radians(ang))
            e.set_center((pcx + dx, cy + dy)); ax.add_patch(e); lobes.append(e)
        ax.add_patch(Circle((pcx, cy), 0.10, facecolor=INK, zorder=8))
        p_labels.append(ax.text(pcx, 1.15, name.replace("_", ""), color=LIME, fontsize=17, ha="center", fontweight="bold", alpha=0))
    p_hdr = ax.text(9.0, 5.5, "p  (dumbbell)", color=LIME, fontsize=18, ha="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        sa = _ease(np.clip(p / 0.4, 0, 1)); s_orb.set_alpha(0.72 * sa); s_lab.set_alpha(sa)
        pa = _ease(np.clip((p - 0.4) / 0.5, 0, 1))
        for e in lobes: e.set_alpha(0.72 * pa)
        for t in p_labels: t.set_alpha(pa)
        p_hdr.set_alpha(pa)
        return s_orb,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def mirror_ray(dest, seconds=8.0, fps=30, f=2.0, u=6.0, h=2.0):
    """A concave mirror forming a real, inverted image — two principal rays reflect and
    cross where the image forms. Positions from the mirror equation 1/v + 1/u = 1/f."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-8.5, 2.5); ax.set_ylim(-3.6, 3.6)
    v = 1.0 / (1.0 / f - 1.0 / u)          # image distance (real, same side as object)
    hi = -h * v / u                         # inverted, diminished
    # concave mirror arc (circle centred at C=(-2f,0), radius 2f, through pole P=(0,0))
    R = 2 * f; t = np.linspace(-0.72, 0.72, 60)
    ax.plot(-R + R * np.cos(t), R * np.sin(t), color=TEAL, lw=3)
    ax.plot([-8.3, 0.3], [0, 0], color=MUT, lw=1.4)          # principal axis
    for x, lab in [(0, "P"), (-f, "F"), (-2 * f, "C")]:
        ax.plot(x, 0, "o", ms=7, color=INK); ax.text(x, -0.45, lab, color=MUT, fontsize=15, ha="center", fontweight="bold")
    ax.annotate("", xy=(-u, h), xytext=(-u, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=3.5))
    ax.text(-u, h + 0.25, "object", color=INK, fontsize=14, ha="center", fontweight="bold")
    tip = (-u, h); xe = -(v + 0.9)          # trim reflected rays just past the image
    rays = [([tip, (0, h), (xe, h + (0 - h) / (-f - 0) * xe)], LIME),   # parallel → via F
            ([tip, (0, hi), (xe, hi)], "#ff8a78")]                       # via F → parallel
    lines = [ax.plot([], [], color=c, lw=2.4, solid_capstyle="round")[0] for _, c in rays]
    img = ax.annotate("", xy=(-v, hi), xytext=(-v, 0), arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3.5, alpha=0))
    img_t = ax.text(-v, hi - 0.3, "image", color=LIME, fontsize=14, ha="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def upto(pts, frac):
        segs = np.array(pts, float); d = np.sqrt(((segs[1:] - segs[:-1]) ** 2).sum(1)); tot = d.sum()
        want = frac * tot; out = [segs[0]]; acc = 0
        for i in range(len(d)):
            if acc + d[i] <= want: out.append(segs[i + 1]); acc += d[i]
            else:
                tt = (want - acc) / d[i] if d[i] else 1; out.append(segs[i] + tt * (segs[i + 1] - segs[i])); break
        a = np.array(out); return a[:, 0], a[:, 1]

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (pts, _) in enumerate(rays):
            loc = np.clip((p - k * 0.3) / 0.45, 0, 1)
            if loc > 0: xs, ys = upto(pts, loc); lines[k].set_data(xs, ys)
        if p > 0.82:
            a = _ease((p - 0.82) / 0.18); img.arrow_patch.set_alpha(a); img_t.set_alpha(a)
        return lines[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def ph_scale(dest, seconds=6.0, fps=30):
    """The pH scale 0-14 in universal-indicator colours — red (acidic) to green (neutral, 7)
    to purple (basic) — with common substances marked, revealed left to right."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle
    plt, fig, ax = _fig()
    ax.set_xlim(-0.6, 15.6); ax.set_ylim(-3.2, 3.2); ax.axis("off")
    PH = ["#e53935","#ef5350","#ff7043","#ff9800","#ffb300","#ffd54f","#cddc39",
          "#4caf50","#26c6da","#29b6f6","#42a5f5","#5c6bc0","#7e57c2","#8e24aa","#6a1b9a"]  # 0..14
    bars = []
    for ph in range(15):
        r = Rectangle((ph, -0.6), 1.0, 1.2, facecolor=PH[ph], edgecolor="none", alpha=0)
        ax.add_patch(r); bars.append(r)
        ax.text(ph + 0.5, -1.15, str(ph), color=INK, fontsize=13, ha="center")
    ax.text(7.5, 2.6, "The pH Scale", color=INK, fontsize=24, ha="center", fontweight="bold")
    subs = [(2.0, "lemon"), (3.0, "vinegar"), (7.0, "pure water"), (9.0, "baking soda"), (12.5, "bleach")]
    labels = []
    for x, name in subs:
        ln, = ax.plot([x, x], [0.6, 1.4], color=INK, lw=1.5, alpha=0)
        t = ax.text(x, 1.75, name, color=INK, fontsize=13, ha="center", rotation=30, alpha=0)
        labels.append((x, ln, t))
    ax.text(2, -2.4, "ACIDIC", color="#ff8a78", fontsize=16, ha="center", fontweight="bold")
    ax.text(7.5, -2.4, "NEUTRAL", color=GREEN, fontsize=16, ha="center", fontweight="bold")
    ax.text(13, -2.4, "BASIC", color=VIOLET, fontsize=16, ha="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold))); fill = p * 15
        for k, r in enumerate(bars):
            r.set_alpha(1 if k + 1 <= fill else (max(0, fill - k) if k <= fill else 0))
        for x, ln, t in labels:
            a = _ease(np.clip((p - x / 17) / 0.15, 0, 1)); ln.set_alpha(a); t.set_alpha(a)
        return bars[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)

def trig_ratios(dest, seconds=7.0, fps=30):
    """A right triangle with the three trig ratios — sin, cos, tan built from the
    opposite, adjacent and hypotenuse, revealed one at a time (SOH-CAH-TOA)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(-1, 11); ax.set_ylim(-1.5, 6.5); ax.set_aspect("equal")
    A = np.array([0.5, 0.7]); B = np.array([6.5, 0.7]); C = np.array([6.5, 4.7])   # right angle at B
    ax.plot(*zip(A, B, C, A), color=INK, lw=3)
    ax.add_patch(plt.Rectangle((B[0] - 0.5, B[1]), 0.5, 0.5, fill=False, edgecolor=INK, lw=2))  # right-angle mark
    # angle θ at A
    th = np.arctan2((C - A)[1], (C - A)[0])
    ax.plot(A[0] + 0.9 * np.cos(np.linspace(0, th, 20)), A[1] + 0.9 * np.sin(np.linspace(0, th, 20)), color=LIME, lw=2)
    ax.text(A[0] + 1.15, A[1] + 0.35, "θ", color=LIME, fontsize=22, fontweight="bold")
    ax.text((A[0] + B[0]) / 2, B[1] - 0.5, "adjacent", color=TEAL, fontsize=16, ha="center", fontweight="bold")
    ax.text(B[0] + 0.25, (B[1] + C[1]) / 2, "opposite", color=CORAL_HEX, fontsize=16, va="center", fontweight="bold")
    ax.text((A[0] + C[0]) / 2 - 0.3, (A[1] + C[1]) / 2 + 0.35, "hypotenuse", color=VIOLET, fontsize=16, ha="center", rotation=th * 180 / np.pi, fontweight="bold")
    ratios = [("sin θ = opposite / hypotenuse", CORAL_HEX), ("cos θ = adjacent / hypotenuse", TEAL), ("tan θ = opposite / adjacent", LIME)]
    txts = [ax.text(0.2, 6.0 - k * 0.7, "", fontsize=19, fontweight="bold", alpha=0, color=c) for k, (_, c) in enumerate(ratios)]
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (t, _) in enumerate(ratios):
            if p > 0.25 + k * 0.22:
                txts[k].set_text(t); txts[k].set_alpha(1)
        return txts[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def prism_dispersion(dest, seconds=7.0, fps=30):
    """White light dispersing through a glass prism into the spectrum (VIBGYOR) — red
    bends least, violet most. The white ray draws in, then the rainbow fans out."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Polygon
    plt, fig, ax = _fig()
    ax.set_xlim(0, 16); ax.set_ylim(0, 9); ax.axis("off")
    ax.add_patch(Polygon([[6, 1.8], [10, 1.8], [8, 6.6]], closed=True,
                         facecolor="#22314e", edgecolor=TEAL, lw=2.2, alpha=0.75))
    entry = (1.4, 5.6); hitL = (6.9, 4.3); exitP = (9.15, 3.55)
    white, = ax.plot([], [], color=INK, lw=3.5, solid_capstyle="round")
    inside, = ax.plot([], [], color="#dfe6f0", lw=3, solid_capstyle="round")
    ax.text(entry[0], entry[1] + 0.4, "white light", color=INK, fontsize=16, fontweight="bold")
    cols = ["#ff3b30", "#ff9500", "#ffd60a", "#34c759", "#0a84ff", "#3634a3", "#8e44ad"]  # R→V
    names = ["red", "orange", "yellow", "green", "blue", "indigo", "violet"]
    rays = [ax.plot([], [], color=c, lw=3, solid_capstyle="round")[0] for c in cols]
    fan = []
    for k in range(7):
        ang = np.radians(-4 - k * 3.2)      # red least deflected (top), violet most (bottom)
        fan.append((exitP[0] + 6.2 * np.cos(ang), exitP[1] + 6.2 * np.sin(ang)))
    ax.text(14.9, fan[0][1] + 0.2, "red", color=cols[0], fontsize=13, va="center", fontweight="bold")
    ax.text(14.9, fan[-1][1] - 0.2, "violet", color=cols[-1], fontsize=13, va="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        a = np.clip(p / 0.45, 0, 1)          # white ray in + internal
        white.set_data([entry[0], entry[0] + (hitL[0] - entry[0]) * a], [entry[1], entry[1] + (hitL[1] - entry[1]) * a])
        b = np.clip((p - 0.35) / 0.2, 0, 1)
        inside.set_data([hitL[0], hitL[0] + (exitP[0] - hitL[0]) * b], [hitL[1], hitL[1] + (exitP[1] - hitL[1]) * b])
        c = np.clip((p - 0.5) / 0.45, 0, 1)  # spectrum fans out
        for k, (fx, fy) in enumerate(fan):
            rays[k].set_data([exitP[0], exitP[0] + (fx - exitP[0]) * c], [exitP[1], exitP[1] + (fy - exitP[1]) * c])
        return white,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def states_of_matter(dest, seconds=6.5, fps=30):
    """Solid, liquid, gas as the particle model — tightly-packed vibrating lattice, close
    but mobile, and far-apart fast-moving. Particles jiggle (seeded, so it's reproducible)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle, Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 15); ax.set_ylim(0, 8); ax.axis("off"); ax.set_aspect("equal")
    rng = np.random.default_rng(7)
    boxes = [(0.6, "Solid", TEAL), (5.4, "Liquid", GREEN), (10.2, "Gas", CORAL_HEX)]
    W = 4.0
    sets = []
    for bx, name, col in boxes:
        ax.add_patch(Rectangle((bx, 1.2), W, 4.4, fill=False, edgecolor=MUT, lw=1.6))
        ax.text(bx + W / 2, 0.5, name, color=col, fontsize=20, ha="center", fontweight="bold")
        pts = []
        if name == "Solid":
            for gx in range(5):
                for gy in range(5):
                    pts.append([bx + 0.7 + gx * 0.68, 1.7 + gy * 0.82])
            amp = 0.05
        elif name == "Liquid":
            base = rng.uniform([bx + 0.4, 1.5], [bx + W - 0.4, 5.3], size=(20, 2)).tolist()
            pts = base; amp = 0.14
        else:
            base = rng.uniform([bx + 0.4, 1.5], [bx + W - 0.4, 5.3], size=(8, 2)).tolist()
            pts = base; amp = 0.42
        circles = [Circle((x, y), 0.24, facecolor=col, edgecolor=INK, lw=0.8) for x, y in pts]
        for c in circles: ax.add_patch(c)
        ph = rng.uniform(0, 6.28, size=len(pts))
        sets.append((np.array(pts), circles, amp, ph))
    N = int(seconds * fps)

    def frame(i):
        t = i / fps
        for pts, circles, amp, ph in sets:
            for k, c in enumerate(circles):
                c.center = (pts[k, 0] + amp * np.cos(2.5 * t + ph[k]),
                            pts[k, 1] + amp * np.sin(2.9 * t + ph[k] * 1.3))
        return circles[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def similar_triangles(dest, seconds=7.0, fps=30):
    """Two similar triangles — same shape, equal angles, corresponding sides in the same
    ratio. The small one draws, then the scaled-up one, with the ratio k called out."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 15); ax.set_ylim(0, 8.5); ax.axis("off"); ax.set_aspect("equal")
    T1 = np.array([[1.0, 1.2], [4.0, 1.2], [2.2, 3.6]])          # small △ABC
    k = 1.8
    T2 = T1[0] + (T1 - T1[0]) * k + np.array([6.5, 0.0])         # T1 scaled ×k about A → TRULY similar
    tri1, = ax.plot([], [], color=TEAL, lw=3)
    tri2, = ax.plot([], [], color=LIME, lw=3)
    for T, nm, col, dy in [(T1, ["A", "B", "C"], TEAL, 1), (T2, ["P", "Q", "R"], LIME, 1)]:
        for (x, y), lab in zip(T, nm):
            ax.text(x, y - 0.45 if lab in ("A", "B", "P", "Q") else y + 0.2, lab, color=col, fontsize=17, ha="center", fontweight="bold")
    ax.text(2.3, 4.4, "△ABC", color=TEAL, fontsize=18, ha="center", fontweight="bold")
    ax.text(9.66, 6.6, "△PQR", color=LIME, fontsize=18, ha="center", fontweight="bold")
    ratio = ax.text(7.5, 7.6, "", color=INK, fontsize=22, ha="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        a = np.clip(p / 0.4, 0, 1)
        loop1 = np.vstack([T1, T1[0]]); n1 = max(2, int(a * 4))
        tri1.set_data(loop1[:n1, 0], loop1[:n1, 1]) if n1 < 4 else tri1.set_data(loop1[:, 0], loop1[:, 1])
        b = np.clip((p - 0.35) / 0.4, 0, 1)
        loop2 = np.vstack([T2, T2[0]])
        if b > 0.02: tri2.set_data(loop2[:, 0], loop2[:, 1]); tri2.set_alpha(min(1, b * 1.5))
        if p > 0.8:
            ratio.set_alpha(_ease((p - 0.8) / 0.2))
            ratio.set_text("PQ/AB = QR/BC = RP/CA  →  same ratio")
        return tri1,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def magnet_field(dest, seconds=6.5, fps=30):
    """Magnetic field lines of a bar magnet — emerging from N, looping round to S
    (computed from a magnetic-dipole field), revealed with a fade."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle
    plt, fig, ax = _fig()
    ax.set_xlim(-6, 6); ax.set_ylim(-3.6, 3.6); ax.set_aspect("equal")
    poles = [(1, np.array([-1.6, 0.0])), (-1, np.array([1.6, 0.0]))]     # N (+) left, S (−) right
    gx, gy = np.meshgrid(np.linspace(-6, 6, 260), np.linspace(-3.6, 3.6, 160))
    Bx = np.zeros_like(gx); By = np.zeros_like(gy)
    for q, p in poles:
        dx, dy = gx - p[0], gy - p[1]; r3 = (dx * dx + dy * dy) ** 1.5 + 1e-6
        Bx += q * dx / r3; By += q * dy / r3
    strm = ax.streamplot(gx, gy, Bx, By, color=TEAL, linewidth=1.4, density=1.6, arrowsize=1.1)
    strm.lines.set_alpha(0)
    arrows = list(ax.patches)
    for a in arrows: a.set_alpha(0)
    ax.add_patch(Rectangle((-1.6, -0.6), 1.6, 1.2, facecolor="#e53935", edgecolor=INK, lw=1.5, zorder=6))
    ax.add_patch(Rectangle((0, -0.6), 1.6, 1.2, facecolor="#2b7fff", edgecolor=INK, lw=1.5, zorder=6))
    ax.text(-0.8, 0, "N", color="white", fontsize=26, ha="center", va="center", zorder=7, fontweight="bold")
    ax.text(0.8, 0, "S", color="white", fontsize=26, ha="center", va="center", zorder=7, fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        a = _ease(min(1.0, i / max(1, N - hold)))
        strm.lines.set_alpha(0.9 * a)
        for art in arrows: art.set_alpha(0.9 * a)
        return strm.lines,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def reaction_types(dest, seconds=8.0, fps=30):
    """The four types of chemical reaction shown with coloured 'atoms' — combination,
    decomposition, displacement, double displacement — revealed one at a time."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 16); ax.set_ylim(0, 9); ax.axis("off")
    R, B, G, Y = "#ff5a5a", "#4ec3f7", "#7bd88f", "#ffd54f"

    def atom(x, y, c, r=0.32):
        return Circle((x, y), r, facecolor=c, edgecolor=INK, lw=1)

    rows = [
        ("Combination", [(R, 2.0), (B, 2.7)], "+", [(R, 6.6), (B, 7.0)]),          # A + B → AB
        ("Decomposition", [(R, 2.0), (B, 2.4)], "", [(R, 6.4), (B, 7.1)]),          # AB → A + B (handled below)
        ("Displacement", [(R, 2.0), (B, 3.0), (G, 3.4)], "", None),
        ("Double displacement", [(R, 2.0), (B, 2.4), (G, 3.4), (Y, 3.8)], "", None),
    ]
    ys = [7.4, 5.5, 3.6, 1.7]
    groups = []   # (row_index, list of (circle, target_alpha_order))
    labels = []
    for ri, (y, (name, react, _, _)) in enumerate(zip(ys, [("Combination",[(R,2.0),(B,2.7)],0,0),
            ("Decomposition",[(R,5.0),(B,5.4)],0,0),
            ("Displacement",[(R,2.0),(B,3.0),(G,3.4)],0,0),
            ("Double displacement",[(R,2.0),(B,2.4),(G,3.4),(Y,3.8)],0,0)])):
        lab = ax.text(0.3, y, name, color=INK, fontsize=16, va="center", fontweight="bold", alpha=0)
        labels.append(lab)
    # draw each reaction schematic (reactants → products) per row
    schem = [
        # combination: R + B  →  RB
        [atom(4.2, ys[0], R), atom(5.2, ys[0], B), atom(8.6, ys[0], R), atom(9.05, ys[0], B)],
        # decomposition: RB  →  R + B
        [atom(4.3, ys[1], R), atom(4.75, ys[1], B), atom(8.4, ys[1], R), atom(9.4, ys[1], B)],
        # displacement: R + B–C  →  R–C + B
        [atom(4.0, ys[2], R), atom(5.1, ys[2], B), atom(5.55, ys[2], G), atom(8.4, ys[2], R), atom(8.85, ys[2], G), atom(10.0, ys[2], B)],
        # double displacement: R–B + G–Y → R–Y + G–B
        [atom(3.9, ys[3], R), atom(4.35, ys[3], B), atom(5.3, ys[3], G), atom(5.75, ys[3], Y),
         atom(8.2, ys[3], R), atom(8.65, ys[3], Y), atom(9.6, ys[3], G), atom(10.05, ys[3], B)],
    ]
    arrows = []
    for ri, y in enumerate(ys):
        for c in schem[ri]:
            c.set_alpha(0); ax.add_patch(c)
        ar = ax.annotate("", xy=(7.6, y), xytext=(6.4, y), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.2))
        ar.set_alpha(0); arrows.append(ar)
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for ri in range(4):
            a = _ease(np.clip((p - ri * 0.22) / 0.28, 0, 1))
            labels[ri].set_alpha(a); arrows[ri].set_alpha(a)
            for c in schem[ri]: c.set_alpha(a)
        return labels[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def mensuration(dest, seconds=8.0, fps=30):
    """Common shapes with their area / volume formulas — rectangle, triangle, circle
    (2D) and cube, cylinder, sphere (3D), revealed one at a time."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle, Circle, Polygon, Ellipse
    plt, fig, ax = _fig()
    ax.set_xlim(0, 15); ax.set_ylim(0, 9); ax.axis("off"); ax.set_aspect("equal")
    cells = [(2.5, 6.3, "Rectangle", "A = l × b", TEAL),
             (7.5, 6.3, "Triangle", "A = ½ × b × h", GREEN),
             (12.5, 6.3, "Circle", "A = π r²", LIME),
             (2.5, 2.3, "Cube", "V = a³", TEAL),
             (7.5, 2.3, "Cylinder", "V = π r² h", GREEN),
             (12.5, 2.3, "Sphere", "V = 4/3 π r³", LIME)]
    items = []
    for cx, cy, name, formula, col in cells:
        patches = []
        if name == "Rectangle":
            patches = [Rectangle((cx - 1.1, cy - 0.6), 2.2, 1.2, fill=False, edgecolor=col, lw=2.5)]
        elif name == "Triangle":
            patches = [Polygon([[cx - 1.1, cy - 0.7], [cx + 1.1, cy - 0.7], [cx - 0.3, cy + 0.8]], fill=False, edgecolor=col, lw=2.5)]
        elif name == "Circle":
            patches = [Circle((cx, cy), 0.95, fill=False, edgecolor=col, lw=2.5)]
        elif name == "Cube":
            s, d = 1.0, 0.5
            patches = [Rectangle((cx - s / 2, cy - s / 2), s, s, fill=False, edgecolor=col, lw=2.5),
                       Polygon([[cx - s / 2, cy + s / 2], [cx - s / 2 + d, cy + s / 2 + d], [cx + s / 2 + d, cy + s / 2 + d], [cx + s / 2, cy + s / 2]], fill=False, edgecolor=col, lw=2),
                       Polygon([[cx + s / 2, cy - s / 2], [cx + s / 2 + d, cy - s / 2 + d], [cx + s / 2 + d, cy + s / 2 + d], [cx + s / 2, cy + s / 2]], fill=False, edgecolor=col, lw=2)]
        elif name == "Cylinder":
            patches = [Ellipse((cx, cy + 0.75), 1.8, 0.5, fill=False, edgecolor=col, lw=2.2),
                       Ellipse((cx, cy - 0.75), 1.8, 0.5, fill=False, edgecolor=col, lw=2.2),
                       plt.Line2D([cx - 0.9, cx - 0.9], [cy - 0.75, cy + 0.75], color=col, lw=2.2),
                       plt.Line2D([cx + 0.9, cx + 0.9], [cy - 0.75, cy + 0.75], color=col, lw=2.2)]
        else:  # Sphere
            patches = [Circle((cx, cy), 0.95, fill=False, edgecolor=col, lw=2.5),
                       Ellipse((cx, cy), 1.9, 0.6, fill=False, edgecolor=col, lw=1.4)]
        for pt in patches:
            pt.set_alpha(0)
            (ax.add_line if isinstance(pt, plt.Line2D) else ax.add_patch)(pt)
        t1 = ax.text(cx, cy + 1.5, name, color=col, fontsize=17, ha="center", fontweight="bold", alpha=0)
        t2 = ax.text(cx, cy - 1.6, formula, color=INK, fontsize=15, ha="center", alpha=0)
        items.append((patches, t1, t2))
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (patches, t1, t2) in enumerate(items):
            a = _ease(np.clip((p - k * 0.14) / 0.22, 0, 1))
            for pt in patches: pt.set_alpha(a)
            t1.set_alpha(a); t2.set_alpha(a)
        return items[0][1],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def free_fall(dest, seconds=6.0, fps=30):
    """Free fall: a light and a heavy ball dropped together fall at the SAME rate and land
    together — g is independent of mass. A level line keeps them tied as they accelerate."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 12); ax.set_ylim(0, 9.6); ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), 12, 0.55, facecolor=MUT, edgecolor="none"))
    # caption on its OWN line at the very top; balls + their labels start well below it. Previously
    # the caption (y=8.75) sat at the same height as the "light"/"heavy" labels (8.7 / 8.95) and
    # the three collided into one smear — a classic cheap tell.
    ax.text(6, 9.25, "g = 9.8 m/s²  —  same for every mass", color=INK, fontsize=18,
            ha="center", fontweight="bold")
    x1, x2, y0 = 4, 8, 7.3
    b1 = Circle((x1, y0), 0.3, facecolor=TEAL, edgecolor=INK, lw=1.5)
    b2 = Circle((x2, y0), 0.55, facecolor=CORAL_HEX, edgecolor=INK, lw=1.5)
    ax.add_patch(b1); ax.add_patch(b2)
    ax.text(x1, y0 + 0.65, "light", color=TEAL, fontsize=15, ha="center", fontweight="bold")
    ax.text(x2, y0 + 0.9, "heavy", color=CORAL_HEX, fontsize=15, ha="center", fontweight="bold")
    level, = ax.plot([], [], ls="--", color=MUT, lw=1.4, alpha=0.7)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        p = min(1.0, i / max(1, N - hold))
        y1 = max(0.55 + 0.3, y0 - (y0 - 0.85) * p * p)
        y2 = max(0.55 + 0.55, y0 - (y0 - 1.1) * p * p)
        b1.center = (x1, y1); b2.center = (x2, y2)
        level.set_data([x1 - 1, x2 + 1], [min(y1, y2 + 0.25)] * 2) if p > 0.02 else None
        return b1,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def energy_conservation(dest, seconds=7.0, fps=30):
    """A ball falling with two energy bars — potential shrinks, kinetic grows, their sum
    stays constant (conservation of mechanical energy)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle, Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 12); ax.set_ylim(0, 9); ax.axis("off")
    yTop, yBot = 8.0, 1.0
    ax.plot([2.3, 2.3], [yBot, yTop], color=MUT, lw=1.4)   # drop track
    ball = Circle((2.3, yTop), 0.35, facecolor=TEAL, edgecolor=INK, lw=1.5)
    ax.add_patch(ball)
    H = 6.0
    pe = Rectangle((6.3, yBot), 1.4, H, facecolor=VIOLET, edgecolor=INK, lw=1)
    ke = Rectangle((8.6, yBot), 1.4, 0.001, facecolor=LIME, edgecolor=INK, lw=1)
    ax.add_patch(pe); ax.add_patch(ke)
    ax.text(7.0, yBot - 0.5, "PE", color=VIOLET, fontsize=18, ha="center", fontweight="bold")
    ax.text(9.3, yBot - 0.5, "KE", color=LIME, fontsize=18, ha="center", fontweight="bold")
    ax.text(8.15, yTop + 0.6, "PE + KE = constant", color=INK, fontsize=18, ha="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.2)

    def frame(i):
        p = min(1.0, i / max(1, N - hold))
        y = yTop - (yTop - (yBot + 0.35)) * p * p
        ball.center = (2.3, y)
        frac = (yTop - y) / (yTop - (yBot + 0.35)) if yTop > yBot else 0
        pe.set_height(max(0.001, H * (1 - frac)))
        ke.set_height(max(0.001, H * frac)); ke.set_y(yBot)
        return ball,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def reactivity_series(dest, seconds=7.0, fps=30):
    """The reactivity series of metals — most reactive at the top down to least, revealed
    top to bottom with a reactivity gradient."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 12); ax.set_ylim(0, 9); ax.axis("off")
    metals = ["Potassium (K)", "Sodium (Na)", "Calcium (Ca)", "Magnesium (Mg)", "Aluminium (Al)",
              "Zinc (Zn)", "Iron (Fe)", "Lead (Pb)", "Copper (Cu)", "Silver (Ag)", "Gold (Au)"]
    ax.annotate("", xy=(1.4, 0.7), xytext=(1.4, 8.3), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.5))
    ax.text(0.9, 8.2, "most\nreactive", color=CORAL_HEX, fontsize=13, ha="right", va="top", fontweight="bold")
    ax.text(0.9, 0.9, "least\nreactive", color=TEAL, fontsize=13, ha="right", va="bottom", fontweight="bold")
    n = len(metals); texts = []
    for k, m in enumerate(metals):
        y = 8.0 - k * (7.2 / (n - 1))
        c = plt.get_cmap("RdYlGn")(k / (n - 1))   # red(top,reactive) → green(bottom,stable)
        t = ax.text(2.4, y, m, color=c, fontsize=18, va="center", fontweight="bold", alpha=0)
        texts.append(t)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, t in enumerate(texts):
            t.set_alpha(_ease(np.clip((p - k * (0.7 / n)) / 0.12, 0, 1)))
        return texts[0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def stats_chart(dest, seconds=6.5, fps=30):
    """A bar chart growing in, with the mean marked — the everyday face of statistics."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle
    plt, fig, ax = _fig()
    ax.set_xlim(-0.5, 8); ax.set_ylim(-1, 8); ax.axis("off")
    vals = [3.0, 5.5, 4.2, 6.8, 5.0, 3.6, 6.0]; labels = list("ABCDEFG")
    mean = sum(vals) / len(vals)
    ax.plot([0, 7.4], [0, 0], color=MUT, lw=1.6); ax.plot([0, 0], [0, 7.4], color=MUT, lw=1.6)
    bars = []
    for k, v in enumerate(vals):
        r = Rectangle((k + 0.35, 0), 0.7, 0.001, facecolor=TEAL, edgecolor=INK, lw=1)
        ax.add_patch(r); bars.append((r, v))
        ax.text(k + 0.7, -0.4, labels[k], color=MUT, fontsize=14, ha="center")
    meanline, = ax.plot([], [], ls="--", color=LIME, lw=2.2)
    meantxt = ax.text(7.5, mean, "", color=LIME, fontsize=15, va="center", fontweight="bold")
    ax.text(3.7, 7.6, "Statistics", color=INK, fontsize=22, ha="center", fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (r, v) in enumerate(bars):
            a = _ease(np.clip((p - k * 0.08) / 0.3, 0, 1)); r.set_height(max(0.001, v * a))
        if p > 0.75:
            m = _ease((p - 0.75) / 0.25)
            meanline.set_data([0, 7.4], [mean, mean]); meanline.set_alpha(m)
            meantxt.set_text(f"mean = {mean:.1f}"); meantxt.set_alpha(m)
        return bars[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def probability_tree(dest, seconds=7.0, fps=30):
    """A probability tree for two coin tosses — four equally-likely outcomes, each 1/4."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 14); ax.set_ylim(0, 9); ax.axis("off")
    root = (1.2, 4.5); l1 = [(5.0, 6.6), (5.0, 2.4)]           # H, T after toss 1
    l2 = [(9.5, 7.6), (9.5, 5.6), (9.5, 3.4), (9.5, 1.4)]      # HH,HT,TH,TT
    segs = [(root, l1[0], "H"), (root, l1[1], "T"),
            (l1[0], l2[0], "H"), (l1[0], l2[1], "T"),
            (l1[1], l2[2], "H"), (l1[1], l2[3], "T")]
    lines = []
    for (a, b, lab) in segs:
        ln, = ax.plot([], [], color=TEAL, lw=2.2); lines.append((ln, a, b, lab))
    outs = ["HH", "HT", "TH", "TT"]
    otxt = [ax.text(10.0, y, "", color=LIME, fontsize=18, va="center", fontweight="bold", alpha=0) for (_, y) in l2]
    ptxt = [ax.text(11.6, y, "", color=INK, fontsize=15, va="center", alpha=0) for (_, y) in l2]
    ax.text(1.2, 8.3, "Two coin tosses", color=INK, fontsize=20, fontweight="bold")
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (ln, a, b, lab) in enumerate(lines):
            stage = 0.0 if k < 2 else 0.3
            f = _ease(np.clip((p - stage - (k % 2) * 0.05) / 0.3, 0, 1))
            ln.set_data([a[0], a[0] + (b[0] - a[0]) * f], [a[1], a[1] + (b[1] - a[1]) * f])
            if f > 0.5:
                ax.text(a[0] + (b[0] - a[0]) * 0.5, a[1] + (b[1] - a[1]) * 0.5 + 0.25, lab,
                        color=INK, fontsize=13, ha="center", fontweight="bold") if not hasattr(ln, "_lab") else None
                ln._lab = True
        if p > 0.72:
            a = _ease((p - 0.72) / 0.28)
            for k in range(4):
                otxt[k].set_text(outs[k]); otxt[k].set_alpha(a)
                ptxt[k].set_text("P = 1/4"); ptxt[k].set_alpha(a)
        return lines[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def motion_graph(dest, seconds=9.0, fps=30):
    """The abstract v–t graph GROUNDED in the real thing it describes: a car on a road that
    speeds up, with its velocity–time graph drawing itself in sync right below. You watch the
    car accelerate and SEE the line climb with it; the slope is how hard it's speeding up, the
    shaded area is the ground it actually covered. The maths is tied to the phenomenon, not
    floating on its own."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import FancyBboxPatch, Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 16); ax.set_ylim(0, 10); ax.axis("off")

    u, a, tmax = 1.5, 1.3, 6.0
    vmax = u + a * tmax
    smax = u * tmax + 0.5 * a * tmax ** 2

    # ── the real scene: a road across the top, a car that visibly accelerates along it ──
    road_y = 8.1
    ax.plot([1.0, 15.0], [road_y - 0.5, road_y - 0.5], color=MUT, lw=3, alpha=0.55)
    for xd in np.arange(1.3, 15, 0.95):                       # dashed lane markings
        ax.plot([xd, xd + 0.45], [road_y - 0.18, road_y - 0.18], color=MUT, lw=2, alpha=0.3)
    x0, xspan = 1.3, 12.6
    body = FancyBboxPatch((x0, road_y), 1.45, 0.55, boxstyle="round,pad=0.02,rounding_size=0.12",
                          linewidth=0, facecolor=TEAL, zorder=5)
    roof = FancyBboxPatch((x0 + 0.36, road_y + 0.5), 0.72, 0.32, boxstyle="round,pad=0.02,rounding_size=0.08",
                          linewidth=0, facecolor="#9fe0fb", zorder=5)
    ax.add_patch(body); ax.add_patch(roof)
    w1 = Circle((x0 + 0.36, road_y - 0.03), 0.16, color=INK, zorder=6)
    w2 = Circle((x0 + 1.08, road_y - 0.03), 0.16, color=INK, zorder=6)
    ax.add_patch(w1); ax.add_patch(w2)
    speed_lines = [ax.plot([], [], color=LIME, lw=2.2, alpha=0, solid_capstyle="round")[0] for _ in range(3)]
    spd_lbl = ax.text(x0, road_y + 1.15, "", color=LIME, fontsize=17, fontweight="bold", ha="center", alpha=0)

    # ── the graph below, in the same picture ──
    gx0, gx1, gy0, gy1 = 1.7, 8.6, 0.9, 5.4
    ax.annotate("", xy=(gx1 + 0.3, gy0), xytext=(gx0, gy0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.annotate("", xy=(gx0, gy1 + 0.35), xytext=(gx0, gy0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.text(gx1 + 0.22, gy0 - 0.32, "time", color=INK, fontsize=15, ha="right", fontweight="bold")
    ax.text(gx0 + 0.12, gy1 + 0.4, "velocity", color=INK, fontsize=15, fontweight="bold")

    def gX(t): return gx0 + (t / tmax) * (gx1 - gx0)
    def gY(v): return gy0 + (v / vmax) * (gy1 - gy0)

    line, = ax.plot([], [], color=INK, lw=3.5, solid_capstyle="round", zorder=4)
    track = Circle((gx0, gy0), 0.13, color=LIME, zorder=6); ax.add_patch(track)
    drop, = ax.plot([], [], color=LIME, lw=1.4, ls=(0, (3, 3)), alpha=0.7)
    area = [None]
    albl = ax.text((gx0 + gx1) / 2 + 0.4, gy0 - 0.55, "", color=TEAL, fontsize=15, ha="center", fontweight="bold", alpha=0)
    slbl = ax.text(0, 0, "", color=LIME, fontsize=15, fontweight="bold", alpha=0)
    tri, = ax.plot([], [], color=LIME, lw=2, alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.7)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        t = p * tmax; v = u + a * t; s = u * t + 0.5 * a * t ** 2
        cx = x0 + (s / smax) * xspan
        body.set_x(cx); roof.set_x(cx + 0.36)
        w1.center = (cx + 0.36, road_y - 0.03); w2.center = (cx + 1.08, road_y - 0.03)
        L = 0.35 + 1.5 * (v / vmax)                          # speed lines lengthen as it speeds up
        for j, sl in enumerate(speed_lines):
            yy = road_y + 0.14 + j * 0.18
            sl.set_data([cx - 0.12, cx - 0.12 - L * (1 - 0.14 * j)], [yy, yy])
            sl.set_alpha(0.55 - 0.12 * j if v > u + 0.2 else 0.0)
        spd_lbl.set_text(f"speed = {v:.0f} m/s"); spd_lbl.set_position((cx + 0.72, road_y + 1.18))
        spd_lbl.set_alpha(min(1.0, p * 4))
        tt = np.linspace(0, t, 40)
        line.set_data(gX(tt), gY(u + a * tt))
        track.center = (gX(t), gY(v)); drop.set_data([gX(t), gX(t)], [gy0, gY(v)])
        if p > 0.5 and area[0] is None:
            xs = np.linspace(0, tmax, 50)
            area[0] = ax.fill_between(gX(xs), gy0, gY(u + a * xs), color=TEAL, alpha=0.2, zorder=2)
            albl.set_text("area under the line = distance the car covered"); albl.set_alpha(1)
        if p > 0.76:
            t1, t2 = 2.2, 3.6
            X1, X2, Y1, Y2 = gX(t1), gX(t2), gY(u + a * t1), gY(u + a * t2)
            tri.set_data([X1, X2, X2, X1], [Y1, Y1, Y2, Y1]); tri.set_alpha(1)
            slbl.set_text("slope = acceleration"); slbl.set_position((X2 + 0.15, (Y1 + Y2) / 2)); slbl.set_alpha(1)
        return line,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def precision_accuracy(dest, seconds=6.5, fps=30):
    """Accuracy vs precision on four dartboards — accurate & precise, precise-not-accurate,
    accurate-not-precise, and neither — revealed one at a time."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Circle
    plt, fig, ax = _fig()
    ax.set_xlim(0, 16); ax.set_ylim(0, 9); ax.axis("off"); ax.set_aspect("equal")
    rng = np.random.default_rng(3)
    cy = 5.0; cx = [2.4, 6.2, 10.0, 13.8]
    cfg = [("Accurate\n& Precise", (0.0, 0.0), 0.12),
           ("Precise, not\nAccurate", (0.75, 0.55), 0.12),
           ("Accurate, not\nPrecise", (0.0, 0.0), 0.55),
           ("Neither", (0.85, -0.6), 0.55)]
    groups = []
    for x, (name, off, spread) in zip(cx, cfg):
        pats = []
        for r in (1.15, 0.78, 0.42):
            c = Circle((x, cy), r, facecolor="none", edgecolor=MUT, lw=1.6); ax.add_patch(c); c.set_alpha(0); pats.append(c)
        bulls = Circle((x, cy), 0.09, facecolor="#ff5a5a", edgecolor="none"); ax.add_patch(bulls); bulls.set_alpha(0); pats.append(bulls)
        for px, py in rng.normal([x + off[0], cy + off[1]], spread, size=(6, 2)):
            d = Circle((px, py), 0.1, facecolor=LIME, edgecolor=INK, lw=0.6); ax.add_patch(d); d.set_alpha(0); pats.append(d)
        lab = ax.text(x, cy - 1.75, name, color=INK, fontsize=13, ha="center", va="top", fontweight="bold", alpha=0)
        groups.append((pats, lab))
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (pats, lab) in enumerate(groups):
            a = _ease(np.clip((p - k * 0.2) / 0.26, 0, 1))
            for pt in pats: pt.set_alpha(a)
            lab.set_alpha(a)
        return groups[0][1],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def distance_displacement(dest, seconds=6.5, fps=30):
    """Distance vs displacement — the actual curved path from A to B (distance) versus the
    straight-line arrow A→B (displacement)."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 12); ax.set_ylim(0, 8); ax.axis("off")
    A = np.array([1.5, 2.2]); B = np.array([10.5, 2.2])
    xs = np.linspace(A[0], B[0], 200)
    ys = A[1] + 3.0 * np.sin((xs - A[0]) / (B[0] - A[0]) * np.pi)      # single arch (the travelled path)
    path, = ax.plot([], [], color=TEAL, lw=3.5, solid_capstyle="round")
    disp = ax.annotate("", xy=A, xytext=A, arrowprops=dict(arrowstyle="-|>", color=LIME, lw=3.5))
    ax.plot(A[0], A[1], "o", ms=12, color=INK, zorder=5); ax.plot(B[0], B[1], "o", ms=12, color=INK, zorder=5)
    ax.text(A[0] - 0.1, A[1] - 0.55, "A", color=INK, fontsize=19, ha="center", fontweight="bold")
    ax.text(B[0] + 0.1, B[1] - 0.55, "B", color=INK, fontsize=19, ha="center", fontweight="bold")
    dlab = ax.text(6, 5.7, "", color=TEAL, fontsize=18, ha="center", fontweight="bold", alpha=0)
    slab = ax.text(6, 1.35, "", color=LIME, fontsize=18, ha="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); hold = int(fps * 1.3)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        k = int(np.clip(p / 0.5, 0, 1) * len(xs))
        if k > 1:
            path.set_data(xs[:k], ys[:k])
            dlab.set_text("distance = actual path"); dlab.set_alpha(min(1, p / 0.3))
        if p > 0.55:
            f = _ease((p - 0.55) / 0.35)
            disp.xy = (A[0] + (B[0] - A[0]) * f, A[1]); disp.set_position(A)
            slab.set_text("displacement = shortest A → B"); slab.set_alpha(f)
        return path,

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def dimensions_analysis(dest, seconds=8.0, fps=30):
    """Dimensional formulae — how derived quantities are built from mass [M], length [L] and
    time [T], revealed one at a time."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 14); ax.set_ylim(0, 9); ax.axis("off")
    ax.text(7, 8.3, "Dimensional Formulae", color=INK, fontsize=24, ha="center", fontweight="bold")
    rows = [("Velocity", "length / time", "[M⁰ L¹ T⁻¹]"),
            ("Acceleration", "velocity / time", "[M⁰ L¹ T⁻²]"),
            ("Force", "mass × acceleration", "[M¹ L¹ T⁻²]"),
            ("Energy", "force × distance", "[M¹ L² T⁻²]"),
            ("Pressure", "force / area", "[M¹ L⁻¹ T⁻²]")]
    texts = []
    for k, (q, expr, dim) in enumerate(rows):
        y = 6.9 - k * 1.25
        t1 = ax.text(1.0, y, q, color=TEAL, fontsize=19, va="center", fontweight="bold", alpha=0)
        t2 = ax.text(4.8, y, "= " + expr, color=MUT, fontsize=16, va="center", alpha=0)
        t3 = ax.text(10.2, y, dim, color=LIME, fontsize=19, va="center", fontweight="bold", alpha=0)
        texts.append((t1, t2, t3))
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (t1, t2, t3) in enumerate(texts):
            a = _ease(np.clip((p - k * 0.16) / 0.22, 0, 1))
            for t in (t1, t2, t3): t.set_alpha(a)
        return texts[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def si_units(dest, seconds=8.0, fps=30):
    """The seven SI base units — the foundation every other unit is built from, revealed
    one at a time."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    ax.set_xlim(0, 14); ax.set_ylim(0, 9.5); ax.axis("off")
    ax.text(7, 8.8, "The 7 SI Base Units", color=INK, fontsize=24, ha="center", fontweight="bold")
    rows = [("Length", "metre", "m"), ("Mass", "kilogram", "kg"), ("Time", "second", "s"),
            ("Electric current", "ampere", "A"), ("Temperature", "kelvin", "K"),
            ("Amount of substance", "mole", "mol"), ("Luminous intensity", "candela", "cd")]
    cols = [TEAL, GREEN, LIME, CORAL_HEX, VIOLET, "#4ec3f7", "#ffd54f"]
    texts = []
    for k, (q, unit, sym) in enumerate(rows):
        y = 7.6 - k * 1.02
        t1 = ax.text(1.2, y, q, color=INK, fontsize=18, va="center", fontweight="bold", alpha=0)
        t2 = ax.text(7.6, y, unit, color=cols[k], fontsize=18, va="center", fontweight="bold", alpha=0)
        t3 = ax.text(11.4, y, f"({sym})", color=MUT, fontsize=17, va="center", alpha=0)
        texts.append((t1, t2, t3))
    N = int(seconds * fps); hold = int(fps * 1.4)

    def frame(i):
        p = _ease(min(1.0, i / max(1, N - hold)))
        for k, (t1, t2, t3) in enumerate(texts):
            a = _ease(np.clip((p - k * 0.12) / 0.18, 0, 1))
            for t in (t1, t2, t3): t.set_alpha(a)
        return texts[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def solve_steps(dest, seconds=10.0, fps=30, title="", steps=None):
    """A worked numerical solution, drawn deterministically — NEVER Veo (Veo hallucinates
    numbers & equations). The Director solves the problem into structured (label, expr) rows;
    this renders them on a clean board, revealed one line at a time, with the final answer
    boxed. matplotlib's default font is DejaVu → math glyphs (× ² √ ½ → ⁻ ·) render true, no
    tofu. This is the honest, correct way to put a numerical on screen.

    steps: list of (label, expr) e.g. [("Given","u = 20 m/s,  a = 2 m/s²,  t = 3 s"),
           ("Formula","s = ut + ½at²"), ("Substitute","s = 20·3 + ½·2·3²"), ("Answer","s = 69 m")]"""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import FancyBboxPatch
    steps = [(str(l), str(e)) for l, e in (steps or []) if str(e).strip()][:5]
    if not steps:
        steps = [("Answer", "—")]
    plt, fig, ax = _fig()
    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)   # the board uses the whole frame
    ax.set_xlim(0, 16); ax.set_ylim(0, 9); ax.axis("off")

    # colour each row's label pill; the Answer row gets the lime highlight
    pill_cols = [TEAL, GREEN, VIOLET, CORAL_HEX, "#ffd54f"]

    # problem / title across the top (wrapped), with an accent rule under it
    ttl = (title or "").strip()
    if ttl:
        import textwrap
        wrapped = "\n".join(textwrap.wrap(ttl, 58)[:2])
        ax.text(8, 8.65, wrapped, color=INK, fontsize=42, ha="center", va="top",
                fontweight="bold", linespacing=1.15)
    ax.plot([1.4, 14.6], [7.55, 7.55], color=MUT, lw=1.4, alpha=0.5)

    # sized for a phone: big rows, packed into the space ABOVE the subtitle band (bottom ~24%)
    n = len(steps)
    top, gap = 6.85, min(1.5, 4.3 / max(1, n - 1))
    sc = min(1.0, gap / 1.2)                          # many steps → everything shrinks together
    # AUTO-SIZE the label pills so a long label never clips: uniform pill width = widest label,
    # expressions start just past it, and any over-long label shrinks its font to fit.
    def _is_ans(lbl): return lbl.strip().lower() in ("answer", "result", "ans", "∴")
    labels = ["Answer" if _is_ans(l) else l.strip().title() for l, _ in steps]
    def _w(s): return (len(s) * 0.150 + 0.9) * sc     # label width estimate in axis units
    px = 1.4
    pw = min(5.1, max(_w(s) for s in labels))         # uniform pill width (capped)
    pcx = px + pw / 2.0                               # label centre
    ex = px + pw + 0.45                               # expression left edge
    rows = []
    for k, (lbl, expr) in enumerate(steps):
        y = top - k * gap
        is_ans = _is_ans(lbl)
        col = LIME if is_ans else pill_cols[k % len(pill_cols)]
        f0 = 27 * sc
        lfs = f0 if _w(labels[k]) <= pw + 0.02 else max(12, int(f0 * (pw - 0.5) / (_w(labels[k]) - 0.5)))
        pill = FancyBboxPatch((px, y - 0.43 * sc), pw, 0.86 * sc, boxstyle="round,pad=0.02,rounding_size=0.18",
                              linewidth=0, facecolor=col, alpha=0.0, zorder=2)
        ax.add_patch(pill)
        ptxt = ax.text(pcx, y, labels[k], color=_DARK, fontsize=lfs, ha="center", va="center",
                       fontweight="bold", alpha=0.0, zorder=3)
        etxt = ax.text(ex, y, expr.strip(), color=(LIME if is_ans else INK),
                       fontsize=(48 if is_ans else 40) * sc, ha="left", va="center",
                       fontweight="bold", alpha=0.0, zorder=3)
        box = None
        if is_ans:
            box = FancyBboxPatch((ex - 0.35, y - 0.58 * sc), 15.0 - ex, 1.16 * sc,
                                 boxstyle="round,pad=0.02,rounding_size=0.15",
                                 linewidth=2.2, edgecolor=LIME, facecolor=LIME, alpha=0.0, zorder=1)
            ax.add_patch(box)
        rows.append((pill, ptxt, etxt, box, y, is_ans))

    N = int(seconds * fps); hold = int(fps * 1.6)

    def frame(i):
        p = min(1.0, i / max(1, N - hold))
        span = 0.86 / max(1, n)          # each row owns a slice of the timeline
        for k, (pill, ptxt, etxt, box, y, is_ans) in enumerate(rows):
            a = _ease(np.clip((p - 0.05 - k * span) / (span * 0.85), 0, 1))
            dy = (1 - a) * 0.22           # subtle slide-up on reveal
            pill.set_alpha(a); ptxt.set_alpha(a)
            etxt.set_alpha(a); etxt.set_position((ex, y - dy))
            ptxt.set_position((pcx, y - dy))
            if box is not None:
                box.set_alpha(a * 0.12)   # faint lime wash behind the answer
        return rows[0][0],

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


def em_wave_3d(dest, seconds=8.0, fps=30, cycles=2.5):
    """Electromagnetic wave in TRUE 3D: E oscillates in y (red), B in z (teal), both perpendicular
    to each other and to the x propagation direction.

    A flat single sine was the wrong picture — an EM wave is the whole point of "mutually
    perpendicular in 3D", so this draws real x/y/z axes, both field sets as stemmed vectors, and
    propagates the wave along x while the camera slowly orbits so the perpendicularity is obvious.
    """
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    fig = plt.figure(figsize=(19.2, 10.8), dpi=100)
    fig.patch.set_facecolor(_DARK)
    ax = fig.add_subplot(111, projection="3d")
    ax.set_facecolor(_DARK)

    L = 4 * np.pi * (cycles / 2.5)
    x = np.linspace(0, L, 320)
    xs = np.linspace(0, L, 26)                      # stem positions

    def frame(i):
        ax.clear()
        ax.set_facecolor(_DARK)
        t = i / max(1, int(seconds * fps) - 1)
        ph = 2 * np.pi * t * 1.2                    # travelling phase
        E = np.sin(x - ph)
        B = np.sin(x - ph)
        Es = np.sin(xs - ph)
        Bs = np.sin(xs - ph)

        # propagation axis + the two field planes
        ax.plot(x, np.zeros_like(x), np.zeros_like(x), color=MUT, lw=1.6, alpha=.9)
        ax.plot(x, E, np.zeros_like(x), color=RED, lw=3.4)        # E in x-y
        ax.plot(x, np.zeros_like(x), B, color=TEAL, lw=3.4)       # B in x-z
        for xv, ev, bv in zip(xs, Es, Bs):
            ax.plot([xv, xv], [0, ev], [0, 0], color=RED, lw=1.5, alpha=.75)
            ax.plot([xv, xv], [0, 0], [0, bv], color=TEAL, lw=1.5, alpha=.75)

        ax.set_xlim(0, L); ax.set_ylim(-1.6, 1.6); ax.set_zlim(-1.6, 1.6)
        ax.set_box_aspect((3.0, 1.0, 1.0))
        ax.set_position([-0.06, -0.10, 1.12, 1.06])   # fill the frame (it floated small)
        ax.view_init(elev=20 + 5 * np.sin(2 * np.pi * t), azim=-58 + 14 * t)   # slow orbit
        for a in (ax.xaxis, ax.yaxis, ax.zaxis):
            a.pane.set_facecolor(_DARK); a.pane.set_alpha(1.0)
            a._axinfo["grid"]["color"] = (1, 1, 1, 0.06)
        ax.tick_params(colors=(0, 0, 0, 0))
        ax.set_xlabel("propagation  →  x", color=MUT, labelpad=18, fontsize=15)
        ax.set_ylabel("E (electric)", color=RED, labelpad=12, fontsize=15)
        ax.set_zlabel("B (magnetic)", color=TEAL, labelpad=12, fontsize=15)
        ax.text2D(0.5, 0.955, "ELECTROMAGNETIC WAVE", transform=fig.transFigure,
                  ha="center", color=INK, fontsize=30, fontweight="bold")
        ax.text2D(0.5, 0.912, "E ⊥ B ⊥ direction of propagation", transform=fig.transFigure,
                  ha="center", color=MUT, fontsize=17)
        return []

    n = int(seconds * fps)
    ani = FuncAnimation(fig, frame, frames=n, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps=fps)


# ─────────────────────────────────────────────────────────────────────────────
def lenz_induction(dest, seconds=7.0, fps=30, mode="push"):
    """Lenz's law, drawn from the rule itself so the DIRECTION can never be wrong.

    Image/video models drew the induced-current arrows reversed (a reel's "push a North pole in"
    scene showed clockwise while its own overlay said anticlockwise — the exact thing the lesson
    warns students about). Here: left, a bar magnet moving toward (push) / away from (pull) a coil;
    right, that coil face SEEN FROM THE MAGNET with the current circulating — anticlockwise for push
    (the face becomes N and repels), clockwise for pull (it becomes S and attracts). Right-hand rule:
    current anticlockwise as you look at a face ⇒ that face is a North pole."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Ellipse, FancyArrowPatch, Rectangle, Circle
    push = (mode or "push").strip().lower() != "pull"
    plt, fig, ax = _fig()
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)   # default padding wasted a third
    ax.set_xlim(-8, 8); ax.set_ylim(-4.5, 4.5); ax.set_aspect("equal")
    COPPER = "#e0884c"
    face_col = RED if push else "#2b7fff"
    ax.text(0, 3.95, "Lenz's law — magnet pushed IN" if push else "Lenz's law — magnet pulled OUT",
            color=INK, fontsize=34, ha="center", va="center", fontweight="bold")
    # ── left panel: side view ─────────────────────────────────────────────────
    for k in range(7):                                       # the coil, end-on loops along +x
        ax.add_patch(Ellipse((-2.4 + k * 0.3, -0.2), 0.55, 2.6, fill=False, ec=COPPER, lw=3.2, zorder=3))
    x_near, x_far = -3.35, -5.7                              # magnet's N-face x at closest / farthest
    x0, x1 = (x_far, x_near) if push else (x_near, x_far)
    HL = 1.1                                                  # half-magnet length (whole bar stays in frame)
    mag_s = Rectangle((0, -0.45), HL, 0.9, facecolor="#2b7fff", edgecolor=INK, lw=1.5, zorder=5)
    mag_n = Rectangle((0, -0.45), HL, 0.9, facecolor="#e53935", edgecolor=INK, lw=1.5, zorder=5)
    ax.add_patch(mag_s); ax.add_patch(mag_n)
    tS = ax.text(0, -0.2, "S", color="white", fontsize=30, ha="center", va="center", zorder=6, fontweight="bold")
    tN = ax.text(0, -0.2, "N", color="white", fontsize=30, ha="center", va="center", zorder=6, fontweight="bold")
    vel = FancyArrowPatch((0, 0), (0, 0), arrowstyle="-|>", mutation_scale=28, color=LIME, lw=3, zorder=6)
    ax.add_patch(vel)
    mot = ax.text(0, 1.55, "motion", color=LIME, fontsize=28, ha="center", va="center")
    face_lbl = ax.text(-2.4, 1.65, "N" if push else "S", color=face_col, fontsize=40, ha="center",
                       va="center", fontweight="bold", alpha=0)
    force_lbl = ax.text(-3.9, -2.3, "coil face N  ⇒  repels the magnet" if push
                        else "coil face S  ⇒  attracts the magnet",
                        color=face_col, fontsize=28, ha="center", va="center", alpha=0)
    # ── right panel: the coil face seen from the magnet ───────────────────────
    cx, cy, R = 4.4, -0.15, 2.05
    ax.add_patch(Circle((cx, cy), R, fill=False, ec=COPPER, lw=7, zorder=3))
    ax.text(cx, 3.05, "coil face, seen from the magnet", color=MUT, fontsize=26, ha="center", va="center")
    centre = ax.text(cx, cy, "N" if push else "S", color=face_col, fontsize=72, ha="center", va="center",
                     fontweight="bold", alpha=0)
    rule = ax.text(cx, -2.85, "current ANTICLOCKWISE  ⇒  face is N" if push
                   else "current CLOCKWISE  ⇒  face is S",
                   color=INK, fontsize=30, ha="center", va="center", fontweight="bold", alpha=0)
    sgn = 1.0 if push else -1.0                               # +1 anticlockwise (θ increasing)
    K = 6
    heads = [FancyArrowPatch((0, 0), (0, 0), arrowstyle="-|>", mutation_scale=30, color=LIME, lw=4, zorder=6)
             for _ in range(K)]
    for h in heads:
        ax.add_patch(h)
    N = int(seconds * fps); move = int(N * 0.62)
    phase = [0.0]

    def frame(i):
        a = _ease(i / max(1, move))
        speed = 1.0 - a if i < move else 0.35               # induced current tracks the change of flux
        xn = x0 + (x1 - x0) * a                              # N face position (N faces the coil)
        mag_n.set_x(xn - HL); mag_s.set_x(xn - 2 * HL)
        tN.set_x(xn - HL / 2); tS.set_x(xn - 1.5 * HL)
        d = 1.0 if push else -1.0
        vel.set_positions((xn - HL - 0.8 * d, 1.05), (xn - HL + 0.8 * d, 1.05))
        mot.set_x(xn - HL)
        vel.set_alpha(1.0 if i < move else 0.65)            # stays readable: the direction IS the lesson
        on = min(1.0, i / max(1, int(move * 0.35)))
        for t in (face_lbl, force_lbl, centre, rule):
            t.set_alpha(on)
        phase[0] += sgn * (0.05 + 0.10 * speed)
        for k, h in enumerate(heads):
            th = phase[0] + k * 2 * np.pi / K
            p0 = (cx + R * np.cos(th), cy + R * np.sin(th))
            p1 = (cx + R * np.cos(th + sgn * 0.32), cy + R * np.sin(th + sgn * 0.32))
            h.set_positions(p0, p1); h.set_alpha(on)
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def linear_graph(dest, seconds=7.0, fps=30, xlabel="Frequency  ν", ylabel="Kₘₐₓ", x0_label="ν₀",
                 y0_label="−φ", slope_label="slope = h", show="line", extend=True, title=""):
    """A physics straight-line graph drawn the way a textbook draws it: labelled axes, the line
    starting at its x-intercept (y = m(x − x₀), valid only for x ≥ x₀), the unphysical part dashed as
    an extrapolation back to the y-intercept, and an optional highlight of the intercept or the slope.

    Replaces the generic {{graph}} for physics laws: on a photoelectric reel it drew "x"/"y" axes and a
    SOLID line through negative kinetic energy, and the intercept/slope scenes got abstract neon art."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    plt, fig, ax = _fig()
    fig.subplots_adjust(left=0.05, right=0.97, top=0.95, bottom=0.07)
    ax.axis("on")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(INK); ax.spines[sp].set_linewidth(2.5)
    ax.set_xticks([]); ax.set_yticks([])
    x0, m, xmax = 3.0, 1.0, 9.0
    ax.set_xlim(-0.9, xmax + 0.6); ax.set_ylim(-x0 * m - 0.9, (xmax - x0) * m + 1.0)
    ax.spines["bottom"].set_position(("data", 0)); ax.spines["left"].set_position(("data", 0))
    ax.annotate("", xy=(xmax + 0.55, 0), xytext=(xmax, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.5))
    ax.annotate("", xy=(0, (xmax - x0) * m + 0.95), xytext=(0, (xmax - x0) * m + 0.4),
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=2.5))
    ax.text(xmax + 0.5, -0.55, xlabel, color=INK, fontsize=40, ha="right", va="top", fontweight="bold")
    ax.text(0.25, (xmax - x0) * m + 0.85, ylabel, color=INK, fontsize=42, ha="left", va="center",
            fontweight="bold")
    if title:
        ax.text((xmax) / 2, (xmax - x0) * m + 0.85, title, color=MUT, fontsize=32, ha="center")
    line, = ax.plot([], [], color=TEAL, lw=5, solid_capstyle="round")
    dash, = ax.plot([], [], color=TEAL, lw=3, ls=(0, (6, 5)), alpha=0.75)
    dot = ax.scatter([x0], [0], s=0, color=LIME, zorder=6)
    lab_x0 = ax.text(x0, -0.55, x0_label, color=LIME, fontsize=46, ha="center", va="top", fontweight="bold", alpha=0)
    lab_y0 = ax.text(-0.15, -x0 * m, y0_label, color=CORAL_HEX, fontsize=40, fontweight="bold", ha="right", va="center", alpha=0)
    lab_th = ax.text(x0 - 0.3, 0.55, "threshold\nfrequency", color=LIME, fontsize=40, fontweight="bold", ha="right", va="bottom", linespacing=1.15,
                     alpha=0)
    xs1, xs2 = 5.0, 7.5                                    # slope triangle
    tri_h, = ax.plot([xs1, xs2], [(xs1 - x0) * m] * 2, color=LIME, lw=3, alpha=0)
    tri_v, = ax.plot([xs2, xs2], [(xs1 - x0) * m, (xs2 - x0) * m], color=LIME, lw=3, alpha=0)
    lab_sl = ax.text(xs2 + 0.25, (xs1 + xs2) / 2 - x0 * m, slope_label, color=LIME, fontsize=42,
                     va="center", fontweight="bold", alpha=0)
    N = int(seconds * fps); draw_n = int(N * 0.45)

    def frame(i):
        a = _ease(i / max(1, draw_n))
        xe = x0 + (xmax - x0) * a
        line.set_data([x0, xe], [0, (xe - x0) * m])
        b = _ease((i - draw_n * 0.6) / max(1, draw_n * 0.6))
        if extend:
            dash.set_data([x0, x0 - x0 * b], [0, -x0 * m * b])
            lab_y0.set_alpha(b)
        h = _ease((i - draw_n) / max(1, N * 0.2))
        if show in ("intercept", "line"):
            dot.set_sizes([1100 * h * (1 + 0.3 * np.sin(i / 4))] if show == "intercept" else [220 * b])
            lab_x0.set_alpha(h if show == "intercept" else b)
            if show == "intercept":
                lab_th.set_alpha(h)
        if show == "slope":
            for art in (tri_h, tri_v, lab_sl):
                art.set_alpha(h)
            dot.set_sizes([220 * b]); lab_x0.set_alpha(b)
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def _safe_fn(expr: str):
    """y = f(x) from a maths expression, evaluated with numpy only (no builtins)."""
    import numpy as np
    names = {k: getattr(np, k) for k in ("sin", "cos", "tan", "exp", "log", "sqrt", "abs", "pi")}
    code = compile(expr.replace("^", "**"), "<expr>", "eval")
    return lambda x: eval(code, {"__builtins__": {}}, {**names, "x": x}) * np.ones_like(x)


def area_under_curve(dest, seconds=7.0, fps=30, expr="x**2", a=0.0, b=2.0, show="shade",
                     label="", a_label="", b_label=""):
    """The definite integral SHOWN as an area: the curve, the region between x=a and x=b filling in,
    the limits marked. show = shade | riemann (rectangles thinning 4→64) | negative (area below the
    x-axis in a warning colour, with its sign) | modulus (every part counted positive).

    A maths reel on "area under a curve" used the generic {{graph}}, which draws the curve and never
    the area — the one thing the lesson is about."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    f = _safe_fn(expr)
    span = b - a
    xs = np.linspace(a - 0.18 * span, b + 0.18 * span, 600)
    ys = f(xs)
    lo, hi = min(0.0, float(ys.min())), max(0.0, float(ys.max()))
    pad = 0.18 * (hi - lo or 1.0)
    plt, fig, ax = _fig()
    fig.subplots_adjust(left=0.06, right=0.97, top=0.93, bottom=0.10)
    ax.axis("on")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(INK); ax.spines[sp].set_linewidth(2.2)
    ax.spines["bottom"].set_position(("data", 0))
    ax.spines["left"].set_position(("data", xs[0] if xs[0] > 0 or xs[-1] < 0 else 0))
    # headroom above the curve holds the title row and the curve's name — neither may touch the curve
    ax.set_xlim(xs[0], xs[-1]); ax.set_ylim(lo - pad, hi + 0.42 * (hi - lo or 1.0))
    ax.tick_params(colors=INK, labelsize=28, length=6, width=1.6)
    from matplotlib.ticker import FuncFormatter
    _tick = FuncFormatter(lambda v, _: "" if abs(v) < 1e-9 else f"{v:g}")   # one "0" at the origin, not two
    ax.xaxis.set_major_formatter(_tick); ax.yaxis.set_major_formatter(_tick)
    ax.plot(xs, ys, color=TEAL, lw=4.5, zorder=4)
    pretty = (expr.replace("**2", "²").replace("**3", "³").replace("^2", "²").replace("^3", "³")
              .replace("**", "^").replace("*", "").replace("-", " − ").replace("+", " + ").strip())
    ax.text(0.985, 0.85, f"y = {pretty}", transform=ax.transAxes,
            color=TEAL, fontsize=36, ha="right", va="top", fontweight="bold")
    for xv, lab in ((a, a_label or f"x = {a:g}"), (b, b_label or f"x = {b:g}")):
        ax.plot([xv, xv], [0, f(np.array([xv]))[0]], color=LIME, lw=2.5, ls=(0, (5, 4)), zorder=5)
        on_axis = abs(xv) < 1e-9 and xs[0] < 0 < xs[-1]       # a limit at x = 0 sits on the y-axis line
        ax.text(xv + (0.025 * span if on_axis else 0), lo - pad * 0.55 if lo < 0 else -0.15 * (hi - lo), lab,
                color=LIME, fontsize=38, ha="left" if on_axis else "center", va="top", fontweight="bold")
    title = ax.text(0.5, 0.97, label, transform=ax.transAxes, color=INK, fontsize=40, ha="center",
                    va="top", fontweight="bold", alpha=0, zorder=8,
                    bbox=dict(facecolor=_DARK, edgecolor="none", pad=8))   # the y-axis ran through it
    N = int(seconds * fps)
    state = {"art": []}

    def clear():
        for art in state["art"]:
            art.remove()
        state["art"] = []

    def frame(i):
        t = i / max(1, N - 1)
        clear()
        if show == "riemann":
            stage = min(4, int(t * 5))                           # 4, 8, 16, 32, 64 rectangles
            n = 4 * 2 ** stage
            w = span / n
            for k in range(n):
                xl = a + k * w
                h = float(f(np.array([xl + w / 2]))[0])
                state["art"].append(ax.bar(xl, h, width=w, align="edge", color=CORAL_HEX, alpha=0.55,
                                           edgecolor=INK if n <= 16 else "none", lw=1.2, zorder=3)[0])
            title.set_text(label or f"{n} rectangles → the exact area as n → ∞"); title.set_alpha(1)
            return []
        e = _ease(min(1.0, t / 0.6))
        xe = a + span * e
        xx = np.linspace(a, xe, 300); yy = f(xx)
        def regions():                                     # contiguous same-sign runs → (x, y, sign)
            sg = np.sign(yy); cut = np.flatnonzero(np.diff(sg)) + 1
            for seg in np.split(np.arange(len(xx)), cut):
                if len(seg) > 8:
                    k = seg[len(seg) // 2]                     # centre of the region, not its edge
                    yield float(xx[k]), float(yy[k]) / 2, sg[k]

        if show == "negative":
            state["art"].append(ax.fill_between(xx, 0, yy, where=yy >= 0, color=TEAL, alpha=0.45, zorder=2))
            state["art"].append(ax.fill_between(xx, 0, yy, where=yy < 0, color=RED, alpha=0.55, zorder=2))
            if e > 0.98:
                for xm, ym, sg in regions():
                    state["art"].append(ax.text(xm, ym, "−" if sg < 0 else "+", color="white",
                                                fontsize=70, ha="center", va="center", fontweight="bold", zorder=6))
        elif show == "modulus":
            state["art"].append(ax.fill_between(xx, 0, yy, color=GREEN, alpha=0.5, zorder=2))
            if e > 0.98:
                for xm, ym, _ in regions():
                    state["art"].append(ax.text(xm, ym, "+", color="white", fontsize=70, ha="center",
                                                va="center", fontweight="bold", zorder=6))
        else:
            state["art"].append(ax.fill_between(xx, 0, yy, color=CORAL_HEX, alpha=0.55, zorder=2))
        title.set_alpha(_ease((t - 0.55) / 0.25))
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)


# ─────────────────────────────────────────────────────────────────────────────
def refraction(dest, seconds=7.0, fps=30, mode="sweep", n1=1.33, n2=1.0, name1="water", name2="air"):
    """Refraction → critical angle → total internal reflection, COMPUTED with Snell's law
    (n₁ sin i = n₂ sin r), drawn in the clean textbook style. mode = refract | increase (i rises, r rises
    faster, stays below c) | critical (i rises to c) | tir | sweep (refraction → c → TIR).

    An image model drew a water→air ray bending TOWARD the normal on a lesson whose narration said
    "away" — ray geometry must come from the law, not from a picture of one."""
    import numpy as np
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Rectangle, Arc
    plt, fig, ax = _fig()
    fig.patch.set_facecolor("white"); ax.set_facecolor("white")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    ax.set_xlim(-8, 8); ax.set_ylim(-4.5, 4.5); ax.set_aspect("equal")
    INKD, RAY, NORM = "#1c2434", "#d6453a", "#56627a"
    ax.add_patch(Rectangle((-6.5, -4.0), 13, 4.0, facecolor="#cfe3f7", edgecolor="none", zorder=0))
    ax.add_patch(Rectangle((-6.5, 0), 13, 4.0, facecolor="#fbf6e3", edgecolor="none", zorder=0))
    ax.plot([-6.5, 6.5], [0, 0], color=INKD, lw=2.5, zorder=2)
    ax.plot([0, 0], [-3.8, 3.8], color=NORM, lw=2, ls=(0, (6, 5)), zorder=2)
    # medium names hug the interface on the right — the bottom quarter belongs to the subtitles
    ax.text(6.35, -0.3, f"{name1}  (denser, n = {n1:g})", color=INKD, fontsize=30, ha="right", va="top", fontweight="bold")
    ax.text(6.35, 0.3, f"{name2}  (rarer, n = {n2:g})", color=INKD, fontsize=30, ha="right", va="bottom", fontweight="bold")
    ax.text(0.15, 3.85, "normal", color=NORM, fontsize=28, va="center")
    c = float(np.degrees(np.arcsin(n2 / n1)))
    plan = {"refract": (c - 14, c - 14), "increase": (c - 32, c - 5), "critical": (c - 14, c),
            "tir": (c + 14, c + 14),
            "sweep": (c - 22, c + 14)}.get((mode or "sweep").lower(), (c - 14, c - 14))
    inc, = ax.plot([], [], color=RAY, lw=5, zorder=4)
    out, = ax.plot([], [], color=RAY, lw=5, zorder=4)
    refl, = ax.plot([], [], color=RAY, lw=3, alpha=0.35, zorder=3)
    arcs = {"i": Arc((0, 0), 2.6, 2.6, theta1=0, theta2=0, color=INKD, lw=2.5, zorder=5),
            "r": Arc((0, 0), 3.4, 3.4, theta1=0, theta2=0, color=INKD, lw=2.5, zorder=5)}
    for a in arcs.values():
        ax.add_patch(a)
    t_i = ax.text(0, 0, "", color=INKD, fontsize=34, fontweight="bold", ha="center", va="center", zorder=6)
    t_r = ax.text(0, 0, "", color=INKD, fontsize=34, fontweight="bold", ha="center", va="center", zorder=6)
    state = ax.text(-6.3, 4.0, "", color=RAY, fontsize=32, fontweight="bold", va="top", linespacing=1.3, zorder=6)
    L = 5.2
    N = int(seconds * fps)

    def frame(k):
        t = _ease(k / max(1, int(N * 0.75)))
        i_deg = plan[0] + (plan[1] - plan[0]) * t
        i = np.radians(i_deg)
        inc.set_data([-L * np.sin(i), 0], [-L * np.cos(i), 0])        # comes up from lower-left
        s = n1 * np.sin(i) / n2
        arcs["i"].theta1, arcs["i"].theta2 = 270 - i_deg, 270
        t_i.set_position((-1.75 * np.sin(i / 2), -1.75 * np.cos(i / 2))); t_i.set_text("i" if i_deg < c - 0.3 or i_deg > c + 0.3 else "c")
        if s < 0.999:                                                 # refraction: bends AWAY from the normal
            r = np.arcsin(s)
            out.set_data([0, L * np.sin(r)], [0, L * np.cos(r)])
            arcs["r"].theta1, arcs["r"].theta2 = 90 - np.degrees(r), 90
            t_r.set_position((2.2 * np.sin(r / 2), 2.2 * np.cos(r / 2))); t_r.set_text("r")
            refl.set_data([0, L * np.sin(i)], [0, -L * np.cos(i)]); refl.set_alpha(0.3)
            state.set_text("refraction:  r > i\nbends away from the normal")
        elif s <= 1.001:                                              # critical angle: grazes, r = 90°
            out.set_data([0, L], [0, 0.02])
            arcs["r"].theta1, arcs["r"].theta2 = 0, 90
            t_r.set_position((1.45, 1.45)); t_r.set_text("90°")
            refl.set_data([0, L * np.sin(i)], [0, -L * np.cos(i)]); refl.set_alpha(0.3)
            state.set_text(f"critical angle  c ≈ {c:.1f}°\nrefracted ray grazes:  r = 90°")
        else:                                                         # total internal reflection
            out.set_data([], [])
            arcs["r"].theta1, arcs["r"].theta2 = 270, 270 + i_deg
            t_r.set_position((2.2 * np.sin(i / 2), -2.2 * np.cos(i / 2))); t_r.set_text("r")
            refl.set_data([0, L * np.sin(i)], [0, -L * np.cos(i)]); refl.set_alpha(1.0)
            state.set_text("i > c:  total internal\nreflection  (r = i)")
        return []

    ani = FuncAnimation(fig, frame, frames=N, interval=1000 / fps, blit=False)
    return _save(ani, fig, dest, fps)
