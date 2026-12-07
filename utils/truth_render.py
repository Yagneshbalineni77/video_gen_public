"""
Truth-marker dispatcher — the bridge that makes the deterministic engines usable from a
prompt. A scene whose image/video prompt (or a dedicated field) contains one of these
markers is rendered by a real engine instead of Imagen/Veo, so it can never hallucinate:

  {{mol: benzene | CCO :: Ethanol}}          → labelled molecule structures (RDKit)
  {{rxn: HCl + NaOH >> NaCl + H2O}}          → reaction with correct structures + arrow
  {{mol3d: glucose}}                         → rotating 3D ball-and-stick molecule (video)
  {{ptable}}  or  {{ptable: group 17}}       → perfect 118-element periodic table
  {{graph: x**2-3*x-4 ; sin(x) ; x=-3..6 ; title=A curve}}   → exact function graph
  {{fbd: F@0@0.8 ; friction@180@0.4 ; mg@270@0.7 ; N@90@0.7}} → free-body diagram
  {{geo: a=3 ; b=4 ; squares}}               → right-triangle geometry (Pythagoras)
  {{circuit: voltage_divider}}               → circuit schematic (schemdraw)

Add `; whiteboard` to any diagram marker for the hand-drawn xkcd style.

`render(text, dest_stem)` renders the FIRST marker found → returns (path, is_video) or None.
`strip_markers(text)` removes every marker so nothing marker-shaped reaches Imagen/Veo.
Any parse/render error returns None → the caller safely falls back to the normal pipeline.
"""
from __future__ import annotations

import re
from pathlib import Path

from utils import diagram_engine as DE
from utils import molecule_render as MR
from utils import periodic_table as PT

_KINDS = ("mgtitle|mgdef|mgcompare|mgbullets|mgstat|kinetic|blackboard|sigfig|solve|"
          "stressstrain|stretch|shear|bulk|spring|optics|bohr|unitcircle|emwave|"
          "vector|derivative|titration|field|conic|orbital|"
          "mirror|phscale|trigratios|prism|states|similar|magnet|lenz|lingraph|area|refraction|reactiontypes|mensuration|"
          "gravity|energy|reactivity|stats|probability|"
          "motiongraph|precision|displacement|dimensions|siunits|"
          "monsoon|earthlayers|atmosphere|watercycle|plates|indiamap|indiarivers|"
          "supplydemand|demandshift|elasticity|timeline|"
          "mol3d|mol|rxn|ptable|graph|fbd|geo|circuit|projectile|wave")
_ANY = re.compile(r"\{\{\s*(" + _KINDS + r")\b\s*:?\s*(.*?)\}\}", re.IGNORECASE | re.DOTALL)
_MG_KINDS = ("mgtitle", "mgdef", "mgcompare", "mgbullets", "mgstat", "sigfig")

# Markers that carry no science: a title, a definition, a comparison, a list, one big number.
# They are pure typography rendered from the script's own words, so they are exactly as valid on
# an Ethics or Geography video as on a Chemistry one — and, like every deterministic renderer,
# they cannot hallucinate. Everything ELSE in _KINDS depicts a specific science object and belongs
# only to a science video. (sigfig is not here: significant figures are science.)
_SUBJECT_AGNOSTIC_KINDS = ("mgtitle", "mgdef", "mgcompare", "mgbullets", "mgstat", "kinetic", "blackboard")

# Geography's own deterministic visuals — the mechanisms it teaches (see utils/geo_anim).
# They are science-ADJACENT but they are GEOGRAPHY's, so the science gate must not strip them:
# subjects/geography.py declares them, and the gate reads that. The India maps are drawn from the
# real Survey of India boundary (utils/india_map) — never generated, because a model's map of
# India is ~85% right, which is the worst kind of wrong.
_GEO_KINDS = ("monsoon", "earthlayers", "atmosphere", "watercycle", "plates",
              "indiamap", "indiarivers")

# Economics' own visuals (utils/econ_anim). A demand curve is not a science object — it is an
# argument, two lines and where they cross — so the science gate must not strip it.
_ECON_KINDS = ("supplydemand", "demandshift", "elasticity")

# History's own visual (utils/history_anim). Dates come from the SCRIPT, so they are as correct
# as the script — never invented by a model, which is what a Veo "timeline" always does.
_HIST_KINDS = ("timeline",)
_SCIENCE_ANY = re.compile(
    r"\{\{\s*(" + "|".join(k for k in _KINDS.split("|")
                            if k not in _SUBJECT_AGNOSTIC_KINDS and k not in _GEO_KINDS
                            and k not in _ECON_KINDS and k not in _HIST_KINDS)
    + r")\b\s*:?\s*(.*?)\}\}", re.IGNORECASE | re.DOTALL)


def has_science_marker(text: str) -> bool:
    """True if the text carries a marker that depicts a SCIENCE object (not a text card)."""
    return bool(_SCIENCE_ANY.search(text or ""))


def strip_science_markers(text: str) -> str:
    """Remove science markers, KEEPING subject-agnostic text cards.

    A humanities video must never show a molecule — but stripping every marker also took away its
    definition and comparison cards, leaving it with nothing but Veo footage to carry the whole
    explanation. That is why non-science videos looked hallucinated: not because the gate let
    something through, but because it removed the only visuals that couldn't be.
    """
    return _SCIENCE_ANY.sub("", text or "").strip()
_PHYS_KINDS = ("stressstrain", "stretch", "shear", "bulk", "spring", "optics", "bohr", "unitcircle",
               "emwave",
               "vector", "derivative", "titration", "field", "conic", "orbital",
               "mirror", "phscale", "trigratios", "prism", "states", "similar",
               "magnet", "lenz", "lingraph", "area", "refraction", "reactiontypes", "mensuration",
               "gravity", "energy", "reactivity", "stats", "probability",
               "motiongraph", "precision", "displacement", "dimensions", "siunits")


def _resolve_element(token: str):
    """element symbol / name / Z → (Z, symbol, name). Defaults to sodium."""
    from utils import periodic_table as PT
    t = (token or "").strip().lower()
    for z, sym, name, *_ in PT._E:
        if t == sym.lower() or t == name.lower() or t == str(z):
            return z, sym, name
    return 11, "Na", "Sodium"


def has_marker(text: str) -> bool:
    return bool(text) and _ANY.search(text) is not None


def strip_markers(text: str) -> str:
    """Remove every truth marker (and the {{card:}} marker) so raw marker text never
    reaches an image/video model."""
    if not text:
        return text
    out = _ANY.sub("", text)
    out = re.sub(r"\{\{\s*card\s*:.*?\}\}", "", out, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"\s{2,}", " ", out).strip()


def _wb(body: str) -> bool:
    return bool(re.search(r";\s*whiteboard\b", body, re.IGNORECASE))


def _valid_expr(expr: str) -> bool:
    """True if `expr` evaluates to finite numbers as a function of x — so a stray token like a
    y-range never reaches the plotter and kills the whole render (→ silent Veo fallback)."""
    try:
        import numpy as np
        x = np.linspace(-2.0, 2.0, 9)
        ns = {"x": x, "pi": np.pi, "e": np.e}
        for fn in ("sin", "cos", "tan", "exp", "log", "sqrt", "abs"):
            ns[fn] = getattr(np, fn)
        v = np.asarray(eval(expr, {"__builtins__": {}}, ns), dtype=float) + x * 0  # broadcast consts
        return bool(np.all(np.isfinite(v)))
    except Exception:
        return False


def _parse_graph(body: str) -> dict:
    exprs, opts = [], {"x_range": (-6, 6), "title": "", "xlabel": "x", "ylabel": "y"}
    for part in body.split(";"):
        p = part.strip()
        if not p or p.lower() == "whiteboard":
            continue
        low = p.lower()
        # x-range: "x=0..5" or a bare "0..5"
        mx = re.match(r"(?:x\s*=\s*)?(-?\d+\.?\d*)\s*\.\.\s*(-?\d+\.?\d*)$", p)
        if mx and (low.startswith("x=") or low[0] in "-0123456789"):
            opts["x_range"] = (float(mx.group(1)), float(mx.group(2))); continue
        # y-range ("y=0..15") — the plotter autoscales, so just ignore it (do NOT treat as an expr)
        if re.match(r"y\s*=\s*-?\d+\.?\d*\s*\.\.\s*-?\d+\.?\d*$", low):
            continue
        # labels / title (accept x_label / y_label underscore variants too)
        if "=" in p:
            k0 = p.split("=", 1)[0].strip().lower().replace("_label", "label").replace("_", "")
            if k0 in ("title", "xlabel", "ylabel"):
                opts[k0] = p.split("=", 1)[1].strip(); continue
        # otherwise a function to plot — but only if it actually evaluates
        if "::" in p:
            expr, label = p.split("::", 1)
            label = _pretty_expr(label.strip())      # a human label, prettified for display
        else:
            expr, label = p, ""                      # NO label. The old code used the raw
            # expression as the label, so the legend printed Python syntax — "x**2-3*x-4" — to a
            # student. That single detail made the whole graph read as unstyled script output.
            # A titled graph needs no legend; if a curve genuinely needs naming, pass "expr :: name".
        expr = expr.strip()
        if _valid_expr(expr):
            exprs.append((expr, label))
    opts["exprs"] = exprs
    return opts


def _pretty_expr(s: str) -> str:
    """Turn a python/sympy expression into something a student reads: x**2 → x², * → ·, sqrt → √."""
    s = (s or "").strip()
    if not s:
        return s
    sup = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
    s = re.sub(r"\*\*\s*\(?(-?\d+)\)?", lambda m: m.group(1).translate(sup), s)
    s = s.replace("*", "·").replace("sqrt", "√").replace("pi", "π")
    return re.sub(r"\s{2,}", " ", s).strip()


def _parse_fbd(body: str) -> dict:
    forces, title = [], ""
    for part in body.split(";"):
        p = part.strip()
        if not p or p.lower() == "whiteboard":
            continue
        if p.lower().startswith("title="):
            title = p.split("=", 1)[1].strip(); continue
        bits = p.split("@")
        if len(bits) == 3:
            forces.append((bits[0].strip(), float(bits[1]), float(bits[2])))
    return {"forces": forces, "title": title}


def _kv(body: str) -> dict:
    """Parse 'v=20 angle=45' or 'v=20 ; angle=45' → {'v':20.0,'angle':45.0}."""
    out = {}
    for m in re.finditer(r"([A-Za-z_]+)\s*=\s*(-?\d+\.?\d*)", body):
        out[m.group(1).lower()] = float(m.group(2))
    return out


def _mg_render(kind: str, body: str, dest_stem: str, secs: float):
    """Render a motion-graphics marker → clean animated MP4 (deterministic, never blank).
      {{mgtitle: Big Title :: optional subtitle}}
      {{mgdef: Term :: the definition sentence}}
      {{mgcompare: Header :: STRESS | text A :: STRAIN | text B}}   (2-3 columns)
      {{mgbullets: Title :: point one | point two | point three}}
      {{mgstat: 7.3×10¹⁰ Pa :: Young's modulus of steel}}
    '::' separates fields; '|' separates a label from its text / list items."""
    from utils import motion_graphics as MG
    mp4 = str(dest_stem) + ".mp4"
    segs = [s.strip() for s in re.split(r"::", body) if s.strip()]
    if kind == "mgtitle":
        title = segs[0] if segs else "—"
        sub = segs[1] if len(segs) > 1 else ""
        return MG.render_title(title, mp4, seconds=secs, subtitle=sub)
    if kind == "mgdef":
        term = segs[0] if segs else "—"
        definition = segs[1] if len(segs) > 1 else (segs[0] if segs else "")
        return MG.render_definition(term, definition, mp4, seconds=secs)
    if kind == "mgstat":
        value = segs[0] if segs else "—"
        label = segs[1] if len(segs) > 1 else ""
        return MG.render_stat(value, label, mp4, seconds=secs)
    if kind == "sigfig":                       # SHOW significant figures, don't just print a number
        return MG.render_sigfigs(segs[0] if segs else "0", mp4, seconds=secs)
    if kind == "mgcompare":
        header, pairs = "", []
        for seg in segs:
            if "|" in seg:
                lab, txt = seg.split("|", 1)
                pairs.append((lab.strip(), txt.strip()))
            elif not pairs:
                header = seg
        if not pairs:
            return None
        return MG.render_compare(pairs, mp4, seconds=secs, header=header)
    if kind == "mgbullets":
        title = segs[0] if segs else "—"
        rest = " :: ".join(segs[1:]) if len(segs) > 1 else ""
        bullets = [b.strip() for b in re.split(r"[|]|::", rest) if b.strip()]
        if not bullets:
            return None
        return MG.render_bullets(title, bullets, mp4, seconds=secs)
    return None


def _parse_solve(body: str):
    """{{solve: <problem> :: Given|... :: Formula|... :: Substitute|... :: Answer|...}}
    → (title, [(label, expr), ...]). A segment with '|' is a step; a leading plain segment
    is the problem statement."""
    title, steps = "", []
    for seg in [s.strip() for s in re.split(r"::", body) if s.strip()]:
        if "|" in seg:
            lab, expr = seg.split("|", 1)
            steps.append((lab.strip(), expr.strip()))
        elif not steps and not title:
            title = seg
    return title, steps


def _parse_geo(body: str) -> dict:
    a, b, squares = 3, 4, False
    for part in body.split(";"):
        p = part.strip().lower()
        if p.startswith("a="):
            a = float(p[2:])
        elif p.startswith("b="):
            b = float(p[2:])
        elif p == "squares":
            squares = True
    return {"a": a, "b": b, "squares": squares}


def render(text: str, dest_stem: str, duration_ms: int | None = None):
    """Render the first truth marker in `text`. Returns (Path, is_video) or None.
    `duration_ms` sizes the animated (video) markers to the scene's narration."""
    if not text:
        return None
    m = _ANY.search(text)
    if not m:
        return None
    kind = m.group(1).lower()
    body = (m.group(2) or "").strip()
    secs = max(3.0, min(12.0, (duration_ms or 6000) / 1000.0))   # animated markers → scene length
    wb = _wb(body)
    # never let a stale file from a previous render mask a fallback
    for ext in (".png", ".mp4"):
        try:
            Path(f"{dest_stem}{ext}").unlink()
        except OSError:
            pass
    try:
        # ── motion-graphics markers — clean deterministic 2D motion (never blank) ──
        if kind in ("indiamap", "indiarivers"):
            # A STILL: the real Survey of India outline, Ken-Burnsed by phase 4 like any image.
            # body = "Title :: Region | Region"  — every field optional.
            from utils import india_map as IMAP
            head, _, regions = body.partition("::")
            hl = tuple(r.strip() for r in regions.split("|") if r.strip())
            title = head.strip() or ("Rivers of India" if kind == "indiarivers" else "India")
            png = Path(f"{dest_stem}.png")
            out = IMAP.india_still(png, title=title, highlight=hl,
                                   rivers=(kind == "indiarivers"))
            return (Path(out), False) if out else None      # None -> caller falls back, never fakes
        if kind in _HIST_KINDS:
            from utils import history_anim as HA
            secs = max(4.0, min(30.0, (duration_ms or 9000) / 1000.0))
            out = HA.timeline(Path(f"{dest_stem}.mp4"), body, seconds=secs)
            return (Path(out), True) if out else None   # no dates -> fall back, never fake one
        if kind in _ECON_KINDS:
            from utils import econ_anim as EA
            secs = max(4.0, min(30.0, (duration_ms or 9000) / 1000.0))
            mp4 = Path(f"{dest_stem}.mp4")
            fn = {"supplydemand": EA.supply_demand, "demandshift": EA.demand_shift,
                  "elasticity": EA.elasticity}[kind]
            out = fn(mp4, seconds=secs) if kind != "demandshift" else \
                EA.demand_shift(mp4, seconds=secs, direction=(body.strip() or "right"))
            return (Path(out), True) if out else None
        if kind in _GEO_KINDS:
            from utils import geo_anim as GA
            secs = max(4.0, min(30.0, (duration_ms or 9000) / 1000.0))
            mp4 = Path(f"{dest_stem}.mp4")
            fn = {"monsoon": GA.monsoon, "earthlayers": GA.earth_layers,
                  "atmosphere": GA.atmosphere, "watercycle": GA.water_cycle,
                  "plates": GA.plates}[kind]
            out = fn(mp4, seconds=secs)
            return (Path(out), True) if out else None
        if kind == "blackboard":
            from utils import whiteboard as WBD
            parts = [s.strip() for s in body.split("::") if s.strip()]
            ttl = parts[0] if parts else None
            body_lines = parts[1:] if len(parts) > 1 else ([] if ttl else parts)
            secs = max(4.0, min(14.0, (duration_ms or 6000) / 1000.0))
            out = WBD.blackboard_write(Path(f"{dest_stem}.mp4"), body_lines, title=ttl,
                                       seconds=secs, fps=24)
            return (Path(out), True) if out else None
        if kind == "kinetic":
            from utils import kinetic_type as KTY
            secs = max(3.0, min(12.0, (duration_ms or 5000) / 1000.0))
            out = KTY.render_kinetic(body, Path(f"{dest_stem}.mp4"), seconds=secs)
            return (Path(out), True) if out else None
        if kind in _MG_KINDS:
            mg_secs = max(4.0, min(30.0, (duration_ms or 8000) / 1000.0))  # fill the whole narration
            out = _mg_render(kind, body, dest_stem, mg_secs)
            return (Path(out), True) if out else None
        # ── worked numerical solution — deterministic board, NEVER Veo (no hallucinated numbers) ──
        if kind == "solve":
            from utils import physics_anim as PA
            ps = max(6.0, min(30.0, (duration_ms or 10000) / 1000.0))
            title, steps = _parse_solve(body)
            out = PA.solve_steps(Path(f"{dest_stem}.mp4"), seconds=ps, title=title, steps=steps)
            return (out, True) if out else None
        # ── rich physics animations — SHOW the actual physics (toolkit engine) ──
        if kind in _PHYS_KINDS:
            from utils import physics_anim as PA
            ps = max(5.0, min(30.0, (duration_ms or 8000) / 1000.0))
            mp4 = Path(f"{dest_stem}.mp4")
            if kind == "bohr":
                z, sym, nm = _resolve_element(re.split(r"[;|]", body)[0])
                out = PA.bohr_atom(mp4, seconds=ps, Z=z, symbol=sym, name=nm)
            elif kind == "refraction":
                kv = {k.strip().lower(): v.strip() for k, v in (p.split("=", 1) for p in body.split(";") if "=" in p)}
                out = PA.refraction(mp4, seconds=ps, mode=kv.get("mode", "sweep"),
                                    n1=float(kv.get("n1", 1.33)), n2=float(kv.get("n2", 1.0)),
                                    name1=kv.get("m1", "water"), name2=kv.get("m2", "air"))
            elif kind == "area":
                kv = {k.strip().lower(): v.strip() for k, v in
                      (p.split("=", 1) for p in body.split(";") if "=" in p)}   # ";" only: |…| is modulus
                out = PA.area_under_curve(mp4, seconds=ps, expr=kv.get("f", "x**2"),
                                          a=float(kv.get("a", 0)), b=float(kv.get("b", 2)),
                                          show=kv.get("show", "shade").lower(), label=kv.get("label", ""),
                                          a_label=kv.get("alabel", ""), b_label=kv.get("blabel", ""))
            elif kind == "lingraph":
                kv = {k.strip().lower(): v.strip() for k, v in
                      (p.split("=", 1) for p in re.split(r"[;|]", body) if "=" in p)}
                out = PA.linear_graph(mp4, seconds=ps, xlabel=kv.get("x", "Frequency  ν"),
                                      ylabel=kv.get("y", "Kₘₐₓ"), x0_label=kv.get("x0", "ν₀"),
                                      y0_label=kv.get("y0", "−φ"), slope_label=kv.get("slope", "slope = h"),
                                      show=kv.get("show", "line").lower(),
                                      extend=kv.get("extend", "yes").lower() not in ("no", "false", "0"),
                                      title=kv.get("title", ""))
            elif kind == "lenz":
                out = PA.lenz_induction(mp4, seconds=ps,
                                        mode="pull" if "pull" in body.lower() or "out" in body.lower() else "push")
            else:
                fn = {"stressstrain": PA.stress_strain_curve, "stretch": PA.stretch_rod,
                      "shear": PA.shear_block, "bulk": PA.compress_cube, "spring": PA.spring_hooke,
                      "optics": PA.ray_optics, "unitcircle": PA.unit_circle, "emwave": PA.em_wave_3d,
                      "vector": PA.vector_add, "derivative": PA.derivative_tangent,
                      "titration": PA.titration_curve, "field": PA.field_lines,
                      "conic": PA.conic_sections, "orbital": PA.orbital_shapes,
                      "mirror": PA.mirror_ray, "phscale": PA.ph_scale,
                      "trigratios": PA.trig_ratios, "prism": PA.prism_dispersion,
                      "states": PA.states_of_matter, "similar": PA.similar_triangles,
                      "magnet": PA.magnet_field, "reactiontypes": PA.reaction_types,
                      "mensuration": PA.mensuration, "gravity": PA.free_fall,
                      "energy": PA.energy_conservation, "reactivity": PA.reactivity_series,
                      "stats": PA.stats_chart, "probability": PA.probability_tree,
                      "motiongraph": PA.motion_graph, "precision": PA.precision_accuracy,
                      "displacement": PA.distance_displacement, "dimensions": PA.dimensions_analysis,
                      "siunits": PA.si_units}[kind]
                out = fn(mp4, seconds=ps)
            return (out, True) if out else None
        # ── animated (video) markers — real motion, sized to the scene ──────────
        if kind in ("mol3d", "graph", "projectile", "wave"):
            mp4 = Path(f"{dest_stem}.mp4"); out = None
            if kind == "mol3d":
                mol = re.split(r"[;|]", body)[0].strip() or "water"
                out = MR.render_molecule_3d_video(mol, mp4, seconds=secs, title=mol.title())
            elif kind == "graph":
                g = _parse_graph(body)
                if g["exprs"]:
                    out = DE.animate_graph_sweep(g["exprs"], mp4, x_range=g["x_range"], seconds=secs,
                                                 whiteboard=wb, dark=not wb, title=g["title"],
                                                 xlabel=g["xlabel"], ylabel=g["ylabel"])
            elif kind == "projectile":
                kv = _kv(body)
                out = DE.animate_projectile(mp4, v0=kv.get("v", 20.0), angle=kv.get("angle", 45.0),
                                            seconds=secs, whiteboard=wb, dark=not wb)
            elif kind == "wave":
                out = DE.animate_wave(mp4, seconds=secs, whiteboard=wb, dark=not wb)
            return (out, True) if out else None
        png = Path(f"{dest_stem}.png")
        if kind == "mol":
            spec = MR.parse_mol_spec("{{mol:" + body + "}}")
            if not spec:
                return None
            MR.render_molecule_card(spec["items"], png)
        elif kind == "rxn":
            spec = MR.parse_rxn_spec("{{rxn:" + body + "}}")
            if not spec:
                return None
            MR.render_reaction_card(spec["reactants"], spec["products"], png)
        elif kind == "ptable":
            hl = PT.parse_ptable_spec("{{ptable:" + body + "}}") if body else None
            PT.render_periodic_table(png, highlight=(hl or {}).get("highlight"), W=2560, H=1600)
        elif kind == "fbd":
            f = _parse_fbd(body)
            if not f["forces"]:
                return None
            DE.free_body_diagram(f["forces"], png, title=f["title"], whiteboard=wb, dark=not wb)
        elif kind == "geo":
            g = _parse_geo(body)
            DE.right_triangle(png, a=g["a"], b=g["b"], squares=g["squares"], whiteboard=wb, dark=not wb)
        elif kind == "circuit":
            kindname = (re.split(r"[;|]", body)[0].strip() or "series_rc").replace(" ", "_").lower()
            DE.render_circuit(png, kind=kindname, whiteboard=wb)
        else:
            return None
        return (png, False) if png.exists() else None
    except Exception:
        return None


# light background for the light-card markers (blends the pad); dark for diagrams
def pad_for(text: str) -> str:
    m = _ANY.search(text or "")
    kind = m.group(1).lower() if m else ""
    return "0xf7f9fc" if kind in ("mol", "rxn", "ptable", "circuit") else "0x0a0e1c"
