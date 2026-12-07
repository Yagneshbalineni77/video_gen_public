"""
Deterministic molecule renderer — the fix for chemistry hallucinations.

Image models CANNOT draw correct molecular structures (they fabricate atoms/bonds).
So we never ask them to. Instead we COMPUTE the structure with RDKit (a real
cheminformatics engine) from a name or SMILES — guaranteed chemically correct, every
time — and composite it as a clean textbook-style graphic, exactly like `[[ ]]` pins
exact text. Zero hallucination, NCERT/JEE/NEET accurate.

Markers (in `visual_directions` or inline in a scene):
    {{mol: benzene | glucose :: Glucose | CH3CH2OH :: Ethanol }}
    {{rxn: CH4 + 2 O2 >> CO2 + 2 H2O }}      (each species drawn, joined by + and →)

Accepts a common NAME (see NAME2SMILES) or a raw SMILES string. For anything exotic,
pass SMILES directly — that always works.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

# Silence RDKit's stderr chatter — the resolver deliberately tries a NAME as SMILES first
# (fast path) before OPSIN/PubChem, and RDKit prints a scary "SMILES Parse Error" each time.
# Those are expected, not failures, so suppress them.
try:
    from rdkit import RDLogger
    RDLogger.DisableLog("rdApp.*")
except Exception:
    pass

# ── common school/college molecules → SMILES (extend freely) ──────────────────
NAME2SMILES = {
    "water": "O", "h2o": "O",
    "methane": "C", "ch4": "C",
    "ethane": "CC", "propane": "CCC", "butane": "CCCC",
    "ethene": "C=C", "ethylene": "C=C", "ethyne": "C#C", "acetylene": "C#C",
    "benzene": "c1ccccc1", "toluene": "Cc1ccccc1", "phenol": "Oc1ccccc1",
    "aniline": "Nc1ccccc1", "nitrobenzene": "O=[N+]([O-])c1ccccc1",
    "methanol": "CO", "ethanol": "CCO", "ch3ch2oh": "CCO", "propan-1-ol": "CCCO",
    "acetic acid": "CC(=O)O", "ethanoic acid": "CC(=O)O", "formic acid": "OC=O",
    "acetaldehyde": "CC=O", "ethanal": "CC=O", "formaldehyde": "C=O", "methanal": "C=O",
    "acetone": "CC(=O)C", "propanone": "CC(=O)C",
    "glucose": "OC[C@@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O",
    "fructose": "OCC1(O)OC(CO)C(O)C1O",
    "sucrose": "OC[C@H]1O[C@@](CO)(O[C@H]2O[C@H](CO)[C@@H](O)[C@H](O)[C@H]2O)[C@@H](O)[C@@H]1O",
    "glycine": "NCC(=O)O", "alanine": "CC(N)C(=O)O",
    "urea": "NC(=O)N", "co2": "O=C=O", "carbon dioxide": "O=C=O",
    "ammonia": "N", "nh3": "N", "methylamine": "CN",
    "chloromethane": "CCl", "bromomethane": "CBr", "ch3br": "CBr",
    "chloroethane": "CCCl", "dichloromethane": "ClCCl", "chloroform": "ClC(Cl)Cl",
    "acetylsalicylic acid": "CC(=O)Oc1ccccc1C(=O)O", "aspirin": "CC(=O)Oc1ccccc1C(=O)O",
    "caffeine": "Cn1cnc2c1c(=O)n(C)c(=O)n2C",
    "paracetamol": "CC(=O)Nc1ccc(O)cc1", "acetaminophen": "CC(=O)Nc1ccc(O)cc1",
    "glycerol": "OCC(O)CO", "glycerine": "OCC(O)CO",
    "oxalic acid": "OC(=O)C(=O)O", "citric acid": "OC(=O)CC(O)(CC(=O)O)C(=O)O",
    "cyclohexane": "C1CCCCC1", "naphthalene": "c1ccc2ccccc2c1",
    "acetamide": "CC(=O)N", "diethyl ether": "CCOCC", "ethoxyethane": "CCOCC",
    "propene": "CC=C", "isopropanol": "CC(O)C", "propan-2-ol": "CC(O)C",
    "sodium chloride": "[Na+].[Cl-]", "nacl": "[Na+].[Cl-]",
    "hydrogen": "[H][H]", "h2": "[H][H]", "oxygen": "O=O", "o2": "O=O",
    "nitrogen": "N#N", "n2": "N#N", "hydrogen chloride": "Cl", "hcl": "Cl",
    # common inorganic acids / bases / salts (RDKit can't parse bare formulae like "NaOH")
    "sodium hydroxide": "[Na+].[OH-]", "naoh": "[Na+].[OH-]",
    "potassium hydroxide": "[K+].[OH-]", "koh": "[K+].[OH-]",
    "ammonium hydroxide": "[NH4+].[OH-]",
    "sulfuric acid": "OS(=O)(=O)O", "h2so4": "OS(=O)(=O)O",
    "nitric acid": "O[N+](=O)[O-]", "hno3": "O[N+](=O)[O-]",
    "phosphoric acid": "OP(=O)(O)O", "h3po4": "OP(=O)(O)O",
    "carbonic acid": "OC(=O)O", "h2co3": "OC(=O)O",
    "calcium hydroxide": "[Ca+2].[OH-].[OH-]", "sodium bicarbonate": "[Na+].OC([O-])=O",
    "hydrogen bromide": "Br", "hbr": "Br", "hydrogen iodide": "I", "hi": "I",
    "potassium chloride": "[K+].[Cl-]", "kcl": "[K+].[Cl-]",
    "calcium carbonate": "[Ca+2].[O-]C([O-])=O", "caco3": "[Ca+2].[O-]C([O-])=O",
}


_RESOLVE_CACHE: dict = {}


def _opsin(name: str):
    """IUPAC name → SMILES, OFFLINE (py2opsin/OPSIN; needs a JRE). None if unavailable.
    Skips cleanly (no error) when Java isn't installed — PubChem then handles the name."""
    import shutil
    if not shutil.which("java"):
        return None
    try:
        from py2opsin import py2opsin
        s = py2opsin(name)
        return s.strip() if s else None
    except Exception:
        return None


def _pubchem(name: str):
    """IUPAC/common name → SMILES via PubChem (online, cached). None on failure."""
    try:
        import pubchempy as pcp
        c = pcp.get_compounds(name, "name")
        if not c:
            return None
        return getattr(c[0], "connectivity_smiles", None) or getattr(c[0], "canonical_smiles", None)
    except Exception:
        return None


def resolve(token: str):
    """(smiles, display_name) for a name or SMILES. Resolution chain:
    NAME2SMILES dict → raw SMILES → OPSIN (offline IUPAC) → PubChem (online) → cleaned SMILES.
    So any IUPAC name (e.g. '2-methylbutan-2-ol') resolves. Returns (None, token) if all fail."""
    from rdkit import Chem
    t = (token or "").strip()
    key = t.lower()
    if key in NAME2SMILES:
        return NAME2SMILES[key], t
    if Chem.MolFromSmiles(t) is not None:                 # already a valid SMILES
        return t, t
    if key in _RESOLVE_CACHE:                             # cached name lookup (or known-miss)
        return (_RESOLVE_CACHE[key], t) if _RESOLVE_CACHE[key] else (None, t)
    smi = _opsin(t) or _pubchem(t)                        # IUPAC / chemical name → SMILES
    if smi and Chem.MolFromSmiles(smi) is not None:
        _RESOLVE_CACHE[key] = smi
        return smi, t
    cleaned = t.replace(" ", "")
    if cleaned and Chem.MolFromSmiles(cleaned) is not None:
        return cleaned, t
    _RESOLVE_CACHE[key] = None
    return None, t


def render_structure(name_or_smiles: str, size=(520, 440), transparent=True) -> bytes | None:
    """Render one chemically-correct 2D skeletal structure → PNG bytes (RDKit).
    Default atom colours (C dark, O red, N blue, …) read perfectly on a light card."""
    from rdkit import Chem
    from rdkit.Chem import AllChem
    from rdkit.Chem.Draw import rdMolDraw2D

    smiles, _ = resolve(name_or_smiles)
    if not smiles:
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    for a in mol.GetAtoms():      # a lone metal resolved as "[Cu]" was drawn "Cu·" — a radical, which is wrong
        if a.GetNumRadicalElectrons() and a.GetSymbol() not in ("C", "N", "O"):
            a.SetNumRadicalElectrons(0)
    AllChem.Compute2DCoords(mol)
    d = rdMolDraw2D.MolDraw2DCairo(size[0], size[1])
    o = d.drawOptions()
    o.clearBackground = not transparent      # False → transparent PNG
    o.bondLineWidth = 4
    o.padding = 0.12
    o.minFontSize = 30            # atom labels were ~14 px at 1080p once the reaction row shrank the cells
    o.maxFontSize = 46
    d.DrawMolecule(mol)
    d.FinishDrawing()
    return d.GetDrawingText()


# ── markers ───────────────────────────────────────────────────────────────────
_MOL_RE = re.compile(r"\{\{\s*mol\s*:\s*(.+?)\s*\}\}", re.IGNORECASE | re.DOTALL)
_RXN_RE = re.compile(r"\{\{\s*rxn\s*:\s*(.+?)\s*\}\}", re.IGNORECASE | re.DOTALL)


def parse_mol_spec(text: str):
    """{{mol: A | B :: Label | ...}} → {'items':[(token,label),...]} or None."""
    if not text:
        return None
    m = _MOL_RE.search(text)
    if not m:
        return None
    items = []
    for seg in m.group(1).split("|"):
        seg = seg.strip()
        if not seg:
            continue
        if "::" in seg:
            tok, lab = seg.split("::", 1)
            items.append((tok.strip(), lab.strip()))
        else:
            items.append((seg, seg))
    return {"items": items[:4]} if items else None


def parse_rxn_spec(text: str):
    """{{rxn: A + B >> C + D}} → {'reactants':[...], 'products':[...]} or None."""
    if not text:
        return None
    m = _RXN_RE.search(text)
    if not m:
        return None
    body = m.group(1)
    sep = ">>" if ">>" in body else ("->" if "->" in body else "→")
    if sep not in body:
        return None
    lhs, rhs = body.split(sep, 1)
    def _species(side):
        out = []
        for part in re.split(r"\+", side):
            part = part.strip()
            # Split off the stoichiometric coefficient. The space used to be REQUIRED (\d+\s+),
            # but nobody writes "2 H2O" — chemistry is written "2H2O", and the visual director is
            # told to emit exactly that ("keep coefficients: 2H2 + O2 >> 2H2O"). So every balanced
            # equation asked the resolver for a molecule literally named "2H2", got nothing, and
            # fell back to Veo — which then drew invented chemistry. Combustion, photosynthesis,
            # any equation with coefficients.
            #
            # The lookahead is what makes this safe: only strip digits FOLLOWED BY A LETTER.
            # IUPAC names legitimately start with a digit ("2-methylbutan-2-ol"), and there the
            # digit is followed by "-", so the name survives intact.
            mm = re.match(r"^(\d+)\s*(?=[A-Za-z])(.*)$", part)
            coeff, tok = (mm.group(1), mm.group(2).strip()) if mm else ("", part)
            if tok:
                out.append((coeff, tok))
        return out
    return {"reactants": _species(lhs), "products": _species(rhs)}


def strip_specs(text: str) -> str:
    return _RXN_RE.sub("", _MOL_RE.sub("", text or "")).strip()


# ── composite a clean, accurate molecule card ─────────────────────────────────
def _font(size, bold=True):
    from utils.fonts import font
    return font(size, bold, unicode=True)


def render_molecule_card(items, dest: Path, header: str = "", W=1920, H=1080) -> Path:
    """Row of chemically-correct structures, each labelled — on a clean textbook card.
    items: list of (name_or_smiles, label)."""
    from PIL import Image, ImageDraw
    card = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(card)
    for y in range(H):                        # soft cool gradient (clean lab look)
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(238 - 10 * t), int(244 - 8 * t), int(250 - 6 * t), 255))
    if header:
        hf = _font(58); hb = d.textbbox((0, 0), header, font=hf)
        hw, hh = hb[2] - hb[0], hb[3] - hb[1]; px, py = 44, 26
        hx = (W - (hw + 2 * px)) // 2; hy = 60
        d.rounded_rectangle([hx, hy, hx + hw + 2 * px, hy + hh + 2 * py], radius=18, fill=(28, 74, 140, 255))
        d.text((hx + px - hb[0], hy + py - hb[1]), header, font=hf, fill=(255, 255, 255, 255))
    n = max(1, len(items)); margin = 90; gap = 50
    slot_w = (W - 2 * margin - (n - 1) * gap) // n; slot_h = int(H * 0.52); top = 250
    lf = _font(46)
    for i, (tok, label) in enumerate(items):
        png = render_structure(tok, size=(slot_w, slot_h), transparent=True)
        if not png:
            return None                       # a species failed → let the caller fall back
        sx = margin + i * (slot_w + gap)
        sp = Image.open(io.BytesIO(png)).convert("RGBA")
        card.alpha_composite(sp, (sx, top))
        lb = d.textbbox((0, 0), label, font=lf); lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lpx, lpy = 30, 16; lx = sx + (slot_w - (lw + 2 * lpx)) // 2; ly = top + slot_h + 30
        d.rounded_rectangle([lx, ly, lx + lw + 2 * lpx, ly + lh + 2 * lpy], radius=14, fill=(46, 160, 120, 255))
        d.text((lx + lpx - lb[0], ly + lpy - lb[1]), label, font=lf, fill=(255, 255, 255, 255))
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    card.convert("RGB").save(str(dest))
    return dest


# ── CPK colours + radii for 3D (real element colours) ─────────────────────────
_CPK = {
    "H": (0.92, 0.92, 0.95), "C": (0.25, 0.27, 0.32), "N": (0.20, 0.35, 1.0),
    "O": (1.0, 0.22, 0.22), "S": (1.0, 0.78, 0.20), "P": (1.0, 0.5, 0.0),
    "F": (0.55, 0.88, 0.35), "Cl": (0.20, 0.94, 0.25), "Br": (0.6, 0.24, 0.16),
    "I": (0.6, 0.15, 0.75), "Na": (0.67, 0.36, 0.95), "Fe": (0.88, 0.4, 0.2),
}
_RAD = {"H": 0.30, "C": 0.42, "N": 0.40, "O": 0.40, "S": 0.52, "P": 0.52, "Cl": 0.5,
        "F": 0.36, "Br": 0.56, "I": 0.62, "Na": 0.6}


def render_molecule_3d_video(name_or_smiles: str, dest: Path, seconds: float = 5.0,
                             fps: int = 25, size: int = 720, title: str = "") -> Path | None:
    """A premium rotating 3D ball-and-stick molecule on a dark glowing stage → mp4.
    Structure is REAL (RDKit 3D conformer) — accurate AND cinematic."""
    import subprocess, tempfile
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from rdkit import Chem
    from rdkit.Chem import AllChem

    smiles, disp = resolve(name_or_smiles)
    if not smiles:
        return None
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    if AllChem.EmbedMolecule(mol, randomSeed=1) != 0:
        return None
    try:
        AllChem.MMFFOptimizeMolecule(mol)
    except Exception:
        pass
    conf = mol.GetConformer()
    pos = np.array([list(conf.GetAtomPosition(i)) for i in range(mol.GetNumAtoms())], dtype=float)
    pos -= pos.mean(0)
    syms = [a.GetSymbol() for a in mol.GetAtoms()]
    bonds = [(b.GetBeginAtomIdx(), b.GetEndAtomIdx()) for b in mol.GetBonds()]
    lim = float(np.abs(pos).max()) * 1.15 + 0.1

    tmp = Path(tempfile.mkdtemp(prefix="mol3d_"))
    n = max(1, int(seconds * fps))
    bg = (0.03, 0.05, 0.09)
    lim = float(np.abs(pos).max()) + 0.5              # tight — fills the frame

    # Build the molecule ONCE, then only rotate the camera per frame. Rebuilding the whole 3D
    # figure — every bond, every atom's glow halo and sphere — on all 125 frames was the entire
    # cost (~56s/clip); nothing about the geometry changes between frames, only the view angle.
    # Same output, a fraction of the time.
    fig = plt.figure(figsize=(size / 100, size / 100), dpi=100)
    ax = fig.add_axes([-0.08, -0.08, 1.16, 1.16], projection="3d")   # zoom: fill figure
    fig.patch.set_facecolor(bg); ax.set_facecolor(bg)
    for i, j in bonds:                                   # sticks
        xs, ys, zs = zip(pos[i], pos[j])
        ax.plot(xs, ys, zs, color=(0.74, 0.80, 0.92), lw=7, alpha=0.9, solid_capstyle="round")
    order = np.argsort(pos[:, 1])                        # draw back-to-front
    for k in order:
        s = syms[k]; c = _CPK.get(s, (0.8, 0.8, 0.85)); r = _RAD.get(s, 0.4)
        ax.scatter(*pos[k], s=(r * 3200), c=[c], alpha=0.16, depthshade=False)      # glow halo
        ax.scatter(*pos[k], s=(r * 1300), c=[c], edgecolors=(1, 1, 1, 0.6), linewidths=1.0, depthshade=True)
    ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim); ax.set_zlim(-lim, lim)
    ax.set_box_aspect((1, 1, 1)); ax.set_axis_off()
    if title or disp:
        fig.text(0.5, 0.045, title or disp, ha="center", color=(0.92, 0.95, 1.0),
                 fontsize=26, weight="bold")
    for f in range(n):
        ax.view_init(elev=16, azim=360.0 * f / n)        # ONLY the camera moves
        fig.savefig(tmp / f"f_{f:04d}.png", facecolor=bg)
    plt.close(fig)

    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-framerate", str(fps), "-i", str(tmp / "f_%04d.png"),
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(dest)],
                   capture_output=True)
    for p in tmp.glob("*"):
        p.unlink(missing_ok=True)
    return dest if dest.exists() else None


def render_structure_premium(name_or_smiles: str, size=(560, 460), highlight_bonds=None) -> bytes | None:
    """Glowing light-on-dark structure (RDKit) → transparent PNG, for compositing on a
    dark chemistry stage. Optionally highlight the reacting bonds (list of bond indices)."""
    from rdkit import Chem
    from rdkit.Chem import AllChem
    from rdkit.Chem.Draw import rdMolDraw2D

    smiles, _ = resolve(name_or_smiles)
    if not smiles:
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    AllChem.Compute2DCoords(mol)
    d = rdMolDraw2D.MolDraw2DCairo(size[0], size[1])
    o = d.drawOptions()
    o.clearBackground = False
    o.bondLineWidth = 4
    o.setBackgroundColour((0, 0, 0, 0))
    # light palette so it glows on a dark stage (C near-white, heteroatoms vivid)
    o.updateAtomPalette({6: (0.92, 0.94, 1.0), 1: (0.85, 0.88, 0.95), 7: (0.45, 0.62, 1.0),
                         8: (1.0, 0.45, 0.45), 16: (1.0, 0.82, 0.35), 17: (0.4, 0.95, 0.45),
                         9: (0.55, 0.9, 0.5), 35: (0.9, 0.5, 0.4), 53: (0.8, 0.5, 0.95),
                         15: (1.0, 0.6, 0.3), -1: (0.92, 0.94, 1.0)})
    hb = list(highlight_bonds) if highlight_bonds else []
    if hb:
        rdMolDraw2D.PrepareAndDrawMolecule(d, mol, highlightBonds=hb,
                                           highlightBondColors={b: (1.0, 0.85, 0.2) for b in hb})
    else:
        d.DrawMolecule(mol)
    d.FinishDrawing()
    png = d.GetDrawingText()
    # soft outer glow via PIL
    try:
        import io
        from PIL import Image, ImageFilter
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        glow = im.filter(ImageFilter.GaussianBlur(6))
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        out = Image.alpha_composite(out, glow)
        out = Image.alpha_composite(out, im)
        buf = io.BytesIO(); out.save(buf, "PNG"); return buf.getvalue()
    except Exception:
        return png


_SUBS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUPS = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_FORMULA_RE = re.compile(r"^(?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*)+(?:\d*[+-])?$")


def _typeset_formula(tok: str) -> str:
    """'CuSO4' → 'CuSO₄', 'Cu2+' → 'Cu²⁺', 'Ca(OH)2' → 'Ca(OH)₂', 'SO4^2-' → 'SO₄²⁻'."""
    t = tok.strip()
    charge = ""
    if "^" in t or " " in t:                       # explicit: 'SO4^2-' / 'SO4 2-'
        t, charge = re.split(r"\^|\s+", t, maxsplit=1)
    else:
        m = re.search(r"(\d?)([+-])$", t)
        if m:
            base = t[:m.start()]
            # 'SO42-' → SO₄²⁻ (formula already ends in a digit); 'Cu2+' → Cu²⁺ (one element);
            # 'NH4+' → NH₄⁺ (the 4 belongs to H, not to the charge)
            if m.group(1) and (base[-1:].isdigit() or re.fullmatch(r"[A-Z][a-z]?", base)):
                t, charge = base, m.group(1) + m.group(2)
            else:
                t, charge = t[:-1], m.group(2)
    return re.sub(r"(?<=[A-Za-z)])(\d+)", lambda x: x.group(1).translate(_SUBS), t) + charge.translate(_SUPS)


def _is_organic(token: str) -> bool:
    """Organic = a carbon bonded to H or to another C. CO₂, carbonates, cyanides stay inorganic."""
    from rdkit import Chem
    smi, _ = resolve(token)
    mol = Chem.MolFromSmiles(smi) if smi else None
    if mol is None:
        return False
    for a in mol.GetAtoms():
        if a.GetSymbol() == "C" and (a.GetTotalNumHs() > 0
                                     or any(n.GetSymbol() == "C" for n in a.GetNeighbors())):
            return True
    return False


def render_equation_card(reactants, products, dest: Path, header: str = "", W=1920, H=1080) -> Path:
    """An inorganic reaction as a textbook writes it — 'Zn + CuSO₄ → ZnSO₄ + Cu' — in big type.
    Drawing skeletal structures for ionic species (the old path) gave a sulphate skeleton, 14 px atom
    labels and copper shown as a radical 'Cu·'; no textbook writes this reaction that way."""
    from PIL import Image, ImageDraw
    from rdkit import Chem
    from rdkit.Chem.rdMolDescriptors import CalcMolFormula

    def label(coeff, tok):
        t = tok.strip()
        if not _FORMULA_RE.match(t.replace("^", "")):
            smi, _ = resolve(t)                        # a name ("zinc sulphate") → its formula
            mol = Chem.MolFromSmiles(smi) if smi else None
            t = CalcMolFormula(mol) if mol is not None else t
        return (f"{coeff} " if coeff else "") + _typeset_formula(t)

    norm = lambda lst: [it if isinstance(it, (tuple, list)) else ("", it) for it in lst]
    left = "  +  ".join(label(c, t) for c, t in norm(reactants))
    right = "  +  ".join(label(c, t) for c, t in norm(products))
    eq = f"{left}   →   {right}"
    img = Image.new("RGB", (W, H), (247, 249, 252))
    d = ImageDraw.Draw(img)
    if header:
        hf = _font(54); hb = d.textbbox((0, 0), header, font=hf)
        d.text(((W - (hb[2] - hb[0])) // 2, 90), header, font=hf, fill=(28, 74, 140))
    size = 120
    ef = _font(size)
    while d.textlength(eq, font=ef) > W - 160 and size > 44:
        size -= 6
        ef = _font(size)
    eb = d.textbbox((0, 0), eq, font=ef)
    ex, ey = (W - (eb[2] - eb[0])) // 2 - eb[0], (H - (eb[3] - eb[1])) // 2 - eb[1]
    pad = 60
    d.rounded_rectangle([ex + eb[0] - pad, ey + eb[1] - pad, ex + eb[2] + pad, ey + eb[3] + pad],
                        radius=28, fill=(255, 255, 255), outline=(28, 74, 140), width=4)
    d.text((ex, ey), eq, font=ef, fill=(20, 30, 45))
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest))
    return dest


def render_reaction_card(reactants, products, dest: Path, header: str = "", W=1920, H=1080) -> Path:
    """Reactants + products as correct structures joined by '+' and a '→' arrow.
    Inorganic reactions are typeset as an equation instead (see render_equation_card)."""
    from PIL import Image, ImageDraw
    toks = [it[1] if isinstance(it, (tuple, list)) else it for it in list(reactants) + list(products)]
    try:
        if not any(_is_organic(t) for t in toks):
            return render_equation_card(reactants, products, dest, header=header, W=W, H=H)
    except Exception:
        pass
    card = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(card)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(238 - 10 * t), int(244 - 8 * t), int(250 - 6 * t), 255))
    if header:
        hf = _font(54); hb = d.textbbox((0, 0), header, font=hf)
        hw, hh = hb[2] - hb[0], hb[3] - hb[1]; px, py = 40, 24
        hx = (W - (hw + 2 * px)) // 2; hy = 48
        d.rounded_rectangle([hx, hy, hx + hw + 2 * px, hy + hh + 2 * py], radius=16, fill=(28, 74, 140, 255))
        d.text((hx + px - hb[0], hy + py - hb[1]), header, font=hf, fill=(255, 255, 255, 255))
    # normalise to (coeff, token); accept plain strings too for back-compat
    def _norm(lst):
        out = []
        for it in lst:
            out.append(it if isinstance(it, (tuple, list)) else ("", it))
        return out
    reactants, products = _norm(reactants), _norm(products)
    species = [("r", c, t) for c, t in reactants] + [("arrow", "", None)] + [("p", c, t) for c, t in products]
    gapw = 26; sf = _font(76); cf = _font(64)

    # MEASURE, then fit. This used to march x rightwards from a fixed margin with a fixed 340px
    # cell and never check the frame width — so photosynthesis (6CO2 + 6H2O >> C6H12O6 + 6O2),
    # four species plus coefficients, ran ~60px past the right edge and its final "6 O2" was cut
    # in half. Nothing failed; the card just rendered wrong. Shrink the cell until the row fits,
    # then centre it.
    n_plus = max(0, len(reactants) - 1) + max(0, len(products) - 1)
    n_mol = len(reactants) + len(products)
    margin = 50

    def _row_w(c, gw, pw, aw, cfont):
        return (aw + gw + n_plus * pw + (n_mol + n_plus) * gw + n_mol * c
                + sum(cfont.getbbox(cc)[2] + 14 for cc, _ in reactants + products if cc))

    cell, plus_w, arrow_w = 340, 72, 200
    # Shrink EVERYTHING together, not just the cells: a long equation (2KMnO4 + 16HCl >> 2KCl +
    # 2MnCl2 + 5Cl2 + 8H2O — six species) still overflowed when only the cell scaled, because the
    # arrow, the '+' signs and the coefficients are ~1000px of fixed width on their own.
    if _row_w(cell, gapw, plus_w, arrow_w, cf) > W - 2 * margin:
        for _ in range(24):                       # converge; each pass re-measures the coefficients
            s = (W - 2 * margin) / max(1.0, _row_w(cell, gapw, plus_w, arrow_w, cf))
            if s >= 0.999:
                break
            cell = max(120, int(cell * s))
            gapw = max(8, int(gapw * s))
            plus_w = max(28, int(plus_w * s))
            arrow_w = max(90, int(arrow_w * s))
            sf = _font(max(30, int(sf.size * s)))
            cf = _font(max(26, int(cf.size * s)))
    x = max(margin, (W - _row_w(cell, gapw, plus_w, arrow_w, cf)) // 2)
    cy = H // 2 + 20
    for idx, (kind, coeff, tok) in enumerate(species):
        if kind == "arrow":
            a0, a1 = x + int(arrow_w * 0.10), x + int(arrow_w * 0.75)
            d.line([(a0, cy), (a1, cy)], fill=(28, 74, 140, 255), width=max(4, int(8 * arrow_w / 200)))
            hd = max(8, int(16 * arrow_w / 200))
            d.polygon([(a1, cy - hd), (a1 + 2 * hd, cy), (a1, cy + hd)], fill=(28, 74, 140, 255))
            x += arrow_w + gapw; continue
        if coeff:                                      # stoichiometric coefficient prefix (e.g. 2 H₂O)
            d.text((x, cy - cf.size // 2), coeff, font=cf, fill=(40, 40, 40, 255)); x += cf.getbbox(coeff)[2] + 14
        png = render_structure(tok, size=(cell, cell), transparent=True)
        if not png:
            return None                                # a species failed → caller falls back
        card.alpha_composite(Image.open(io.BytesIO(png)).convert("RGBA"), (x, cy - cell // 2))
        x += cell
        nxt = species[idx + 1] if idx + 1 < len(species) else None
        if nxt and nxt[0] == kind:                     # '+' between same-side species
            d.text((x + 4, cy - sf.size // 2), "+", font=sf, fill=(40, 40, 40, 255)); x += plus_w
        x += gapw
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    card.convert("RGB").save(str(dest))
    return dest
