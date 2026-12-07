"""
Deterministic periodic table renderer — a perfect, never-hallucinated periodic table.

The periodic table is FIXED, known data. Asking an image model to draw it produces
garbled symbols, wrong numbers and missing elements. So we draw it ourselves from the
real element dataset (all 118 elements: number, symbol, name, group, period, category)
with PIL — pixel-perfect and exam-accurate, every time.

    render_periodic_table(dest)                    # full table
    render_periodic_table(dest, highlight={"Na","Cl"})   # spotlight elements/groups

Marker (in visual_directions or a scene): {{ptable}} or {{ptable: Na, Cl, group 17}}
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# Z, symbol, name, group(1-18 or 0 for f-block), period(1-7), category
# f-block (lanthanides 57-71, actinides 89-103) render in the two rows below the table.
_E = [
    (1,"H","Hydrogen",1,1,"nonmetal"),(2,"He","Helium",18,1,"noble"),
    (3,"Li","Lithium",1,2,"alkali"),(4,"Be","Beryllium",2,2,"alkaline"),
    (5,"B","Boron",13,2,"metalloid"),(6,"C","Carbon",14,2,"nonmetal"),
    (7,"N","Nitrogen",15,2,"nonmetal"),(8,"O","Oxygen",16,2,"nonmetal"),
    (9,"F","Fluorine",17,2,"halogen"),(10,"Ne","Neon",18,2,"noble"),
    (11,"Na","Sodium",1,3,"alkali"),(12,"Mg","Magnesium",2,3,"alkaline"),
    (13,"Al","Aluminium",13,3,"postmetal"),(14,"Si","Silicon",14,3,"metalloid"),
    (15,"P","Phosphorus",15,3,"nonmetal"),(16,"S","Sulfur",16,3,"nonmetal"),
    (17,"Cl","Chlorine",17,3,"halogen"),(18,"Ar","Argon",18,3,"noble"),
    (19,"K","Potassium",1,4,"alkali"),(20,"Ca","Calcium",2,4,"alkaline"),
    (21,"Sc","Scandium",3,4,"transition"),(22,"Ti","Titanium",4,4,"transition"),
    (23,"V","Vanadium",5,4,"transition"),(24,"Cr","Chromium",6,4,"transition"),
    (25,"Mn","Manganese",7,4,"transition"),(26,"Fe","Iron",8,4,"transition"),
    (27,"Co","Cobalt",9,4,"transition"),(28,"Ni","Nickel",10,4,"transition"),
    (29,"Cu","Copper",11,4,"transition"),(30,"Zn","Zinc",12,4,"transition"),
    (31,"Ga","Gallium",13,4,"postmetal"),(32,"Ge","Germanium",14,4,"metalloid"),
    (33,"As","Arsenic",15,4,"metalloid"),(34,"Se","Selenium",16,4,"nonmetal"),
    (35,"Br","Bromine",17,4,"halogen"),(36,"Kr","Krypton",18,4,"noble"),
    (37,"Rb","Rubidium",1,5,"alkali"),(38,"Sr","Strontium",2,5,"alkaline"),
    (39,"Y","Yttrium",3,5,"transition"),(40,"Zr","Zirconium",4,5,"transition"),
    (41,"Nb","Niobium",5,5,"transition"),(42,"Mo","Molybdenum",6,5,"transition"),
    (43,"Tc","Technetium",7,5,"transition"),(44,"Ru","Ruthenium",8,5,"transition"),
    (45,"Rh","Rhodium",9,5,"transition"),(46,"Pd","Palladium",10,5,"transition"),
    (47,"Ag","Silver",11,5,"transition"),(48,"Cd","Cadmium",12,5,"transition"),
    (49,"In","Indium",13,5,"postmetal"),(50,"Sn","Tin",14,5,"postmetal"),
    (51,"Sb","Antimony",15,5,"metalloid"),(52,"Te","Tellurium",16,5,"metalloid"),
    (53,"I","Iodine",17,5,"halogen"),(54,"Xe","Xenon",18,5,"noble"),
    (55,"Cs","Caesium",1,6,"alkali"),(56,"Ba","Barium",2,6,"alkaline"),
    (57,"La","Lanthanum",0,6,"lanthanide"),(72,"Hf","Hafnium",4,6,"transition"),
    (73,"Ta","Tantalum",5,6,"transition"),(74,"W","Tungsten",6,6,"transition"),
    (75,"Re","Rhenium",7,6,"transition"),(76,"Os","Osmium",8,6,"transition"),
    (77,"Ir","Iridium",9,6,"transition"),(78,"Pt","Platinum",10,6,"transition"),
    (79,"Au","Gold",11,6,"transition"),(80,"Hg","Mercury",12,6,"transition"),
    (81,"Tl","Thallium",13,6,"postmetal"),(82,"Pb","Lead",14,6,"postmetal"),
    (83,"Bi","Bismuth",15,6,"postmetal"),(84,"Po","Polonium",16,6,"postmetal"),
    (85,"At","Astatine",17,6,"halogen"),(86,"Rn","Radon",18,6,"noble"),
    (87,"Fr","Francium",1,7,"alkali"),(88,"Ra","Radium",2,7,"alkaline"),
    (89,"Ac","Actinium",0,7,"actinide"),(104,"Rf","Rutherfordium",4,7,"transition"),
    (105,"Db","Dubnium",5,7,"transition"),(106,"Sg","Seaborgium",6,7,"transition"),
    (107,"Bh","Bohrium",7,7,"transition"),(108,"Hs","Hassium",8,7,"transition"),
    (109,"Mt","Meitnerium",9,7,"transition"),(110,"Ds","Darmstadtium",10,7,"transition"),
    (111,"Rg","Roentgenium",11,7,"transition"),(112,"Cn","Copernicium",12,7,"transition"),
    (113,"Nh","Nihonium",13,7,"postmetal"),(114,"Fl","Flerovium",14,7,"postmetal"),
    (115,"Mc","Moscovium",15,7,"postmetal"),(116,"Lv","Livermorium",16,7,"postmetal"),
    (117,"Ts","Tennessine",17,7,"halogen"),(118,"Og","Oganesson",18,7,"noble"),
    # f-block — lanthanides (row 8 display, cols 3..17) and actinides (row 9)
    (58,"Ce","Cerium",3,8,"lanthanide"),(59,"Pr","Praseodymium",4,8,"lanthanide"),
    (60,"Nd","Neodymium",5,8,"lanthanide"),(61,"Pm","Promethium",6,8,"lanthanide"),
    (62,"Sm","Samarium",7,8,"lanthanide"),(63,"Eu","Europium",8,8,"lanthanide"),
    (64,"Gd","Gadolinium",9,8,"lanthanide"),(65,"Tb","Terbium",10,8,"lanthanide"),
    (66,"Dy","Dysprosium",11,8,"lanthanide"),(67,"Ho","Holmium",12,8,"lanthanide"),
    (68,"Er","Erbium",13,8,"lanthanide"),(69,"Tm","Thulium",14,8,"lanthanide"),
    (70,"Yb","Ytterbium",15,8,"lanthanide"),(71,"Lu","Lutetium",16,8,"lanthanide"),
    (90,"Th","Thorium",3,9,"actinide"),(91,"Pa","Protactinium",4,9,"actinide"),
    (92,"U","Uranium",5,9,"actinide"),(93,"Np","Neptunium",6,9,"actinide"),
    (94,"Pu","Plutonium",7,9,"actinide"),(95,"Am","Americium",8,9,"actinide"),
    (96,"Cm","Curium",9,9,"actinide"),(97,"Bk","Berkelium",10,9,"actinide"),
    (98,"Cf","Californium",11,9,"actinide"),(99,"Es","Einsteinium",12,9,"actinide"),
    (100,"Fm","Fermium",13,9,"actinide"),(101,"Md","Mendelevium",14,9,"actinide"),
    (102,"No","Nobelium",15,9,"actinide"),(103,"Lr","Lawrencium",16,9,"actinide"),
]
# La/Ac sit in the f-block rows visually too (col 2 of those rows)
_FBLOCK_LEAD = {57: (2, 8), 89: (2, 9)}

_CAT_COLOR = {
    "alkali": (255, 148, 120), "alkaline": (255, 196, 120), "transition": (150, 200, 235),
    "postmetal": (170, 210, 190), "metalloid": (120, 200, 190), "nonmetal": (150, 220, 150),
    "halogen": (200, 230, 130), "noble": (200, 170, 235), "lanthanide": (245, 170, 210),
    "actinide": (235, 150, 190),
}
_CAT_LABEL = {
    "alkali": "Alkali metals", "alkaline": "Alkaline earth", "transition": "Transition metals",
    "postmetal": "Post-transition", "metalloid": "Metalloids", "nonmetal": "Reactive nonmetals",
    "halogen": "Halogens", "noble": "Noble gases", "lanthanide": "Lanthanides", "actinide": "Actinides",
}

# The groups a chemistry teacher names out loud. Used to caption a "group N" highlight.
_GROUP_NAME = {1: "Alkali metals", 2: "Alkaline earth metals", 17: "Halogens", 18: "Noble gases"}

_PT_RE = re.compile(r"\{\{\s*ptable\s*(?::\s*(.*?))?\s*\}\}", re.IGNORECASE | re.DOTALL)


def parse_ptable_spec(text: str):
    if not text:
        return None
    m = _PT_RE.search(text)
    if not m:
        return None
    raw = (m.group(1) or "").strip()
    hl = set()
    for tok in re.split(r"[,;|]", raw):      # the director writes {{ptable: group 17|s-block|Na}}
        tok = tok.strip()
        if tok:
            hl.add(tok)
    return {"highlight": hl}


def _font(size, bold=True):
    from utils.fonts import font
    return font(size, bold, unicode=False)


# plurals / full names → internal category key
_CAT_ALIAS = {
    "alkali metals": "alkali", "alkali metal": "alkali",
    "alkaline earth": "alkaline", "alkaline earth metals": "alkaline", "alkaline earth metal": "alkaline",
    "transition metals": "transition", "transition metal": "transition",
    "post-transition": "postmetal", "post transition": "postmetal", "post-transition metals": "postmetal",
    "metalloids": "metalloid", "reactive nonmetals": "nonmetal", "nonmetals": "nonmetal", "non-metals": "nonmetal",
    "halogens": "halogen", "noble gases": "noble", "noble gas": "noble",
    "lanthanides": "lanthanide", "lanthanoids": "lanthanide", "lanthanoid": "lanthanide",
    "actinides": "actinide", "actinoids": "actinide", "actinoid": "actinide",
}


def _highlight_set(highlight):
    """Expand tokens into a set of element symbols. Supports:
    element ('Na' / 'sodium'), 'group 17', 'period 3', s/p/d/f 'block', and category
    names incl. plurals ('halogens', 'noble gases', 'transition metals', …)."""
    if not highlight:
        return None
    syms = set()
    for tok in highlight:
        t = tok.strip().lower()
        if not t:
            continue
        gm = re.match(r"group\s*(\d+)$", t)
        pm = re.match(r"period\s*(\d+)$", t)
        bm = re.match(r"([spdf])[\s\-]*block$", t)          # s-block, p block, dblock, f-block
        FB = ("lanthanide", "actinide")                     # their group field is a DISPLAY column,
        # not a real group — so exclude them from group / s,p,d-block queries (they are group-3 f-block).
        if gm:
            g = int(gm.group(1)); syms |= {e[1] for e in _E if e[3] == g and e[5] not in FB}
            if g == 3:
                syms |= {"La", "Ac"}                        # f-block leads shown in group 3 of the main table
        elif pm:
            p = int(pm.group(1)); syms |= {e[1] for e in _E if e[4] == p}
        elif bm:
            b = bm.group(1)
            if b == "s":
                syms |= {e[1] for e in _E if e[3] in (1, 2) and e[5] not in FB} | {"He"}
            elif b == "p":
                syms |= {e[1] for e in _E if e[3] in (13, 14, 15, 16, 17, 18) and e[1] != "He" and e[5] not in FB}
            elif b == "d":
                syms |= {e[1] for e in _E if 3 <= e[3] <= 12 and e[5] not in FB}
            else:  # f
                syms |= {e[1] for e in _E if e[5] in FB}
        elif t in _CAT_ALIAS or t in _CAT_LABEL:
            cat = _CAT_ALIAS.get(t, t); syms |= {e[1] for e in _E if e[5] == cat}
        else:                                                # element symbol or full name
            syms |= {e[1] for e in _E if e[1].lower() == t or e[2].lower() == t}
    return syms or None                                      # empty match → full table (don't dim all)


def _highlight_label(highlight) -> str:
    """Caption for what is spotlighted — 's-block', 'Group 17 · Halogens', 'Period 3', 'Sodium'.

    Without this the viewer just sees some cells lit and some dimmed with no idea why, which is
    the difference between a diagram that teaches and one that decorates."""
    if not highlight:
        return ""
    parts: list[str] = []
    for tok in sorted(highlight, key=str.lower):
        t = (tok or "").strip()
        if not t:
            continue
        tl = t.lower()
        bm = re.match(r"([spdf])[\s\-]*block$", tl)
        gm = re.match(r"group\s*(\d+)$", tl)
        pm = re.match(r"period\s*(\d+)$", tl)
        if bm:
            parts.append(f"{bm.group(1)}-block")
        elif gm:
            g = int(gm.group(1))
            named = _GROUP_NAME.get(g)
            parts.append(f"Group {g} · {named}" if named else f"Group {g}")
        elif pm:
            parts.append(f"Period {pm.group(1)}")
        elif tl in _CAT_ALIAS or tl in _CAT_LABEL:
            parts.append(_CAT_LABEL.get(_CAT_ALIAS.get(tl, tl), t))
        else:
            parts.append(next((e[2] for e in _E if e[1].lower() == tl or e[2].lower() == tl), t))
    return "  ·  ".join(parts)


def _draw_focus_cards(d, syms, x0, y0, w, h, s) -> None:
    """Big cards for the spotlit elements, under the table.

    18 columns across a 1920 frame leaves ~84px per cell — no amount of tuning makes
    'Praseodymium' readable in that. So the table answers WHERE the elements sit, and these
    cards answer WHAT they are, at a size a viewer can actually read on a phone. Only drawn
    for a small highlight (a group, a period, an element or two); highlighting 30 elements
    would just shrink the cards back to nothing, so the table stands alone there.
    """
    by_sym = {e[1]: e for e in _E}
    items = sorted((by_sym[x] for x in syms if x in by_sym), key=lambda e: e[0])
    if not items:
        return
    gap = int(26 * s)
    cw = min((w - (len(items) - 1) * gap) // len(items), int(h * 0.92))
    total = len(items) * cw + (len(items) - 1) * gap
    x = x0 + (w - total) // 2
    for (z, sym, name, _g, _p, cat) in items:
        d.rounded_rectangle([x, y0, x + cw, y0 + h], radius=int(18 * s),
                            fill=_CAT_COLOR.get(cat, (200, 200, 200)),
                            outline=(196, 74, 46), width=max(3, int(5 * s)))
        d.text((x + int(cw * 0.07), y0 + int(cw * 0.05)), str(z),
               font=_font(int(cw * 0.13)), fill=(20, 30, 45))
        sf = _font(int(cw * 0.44))
        b = d.textbbox((0, 0), sym, font=sf)
        d.text((x + (cw - (b[2] - b[0])) // 2, y0 + int(h * 0.24) - b[1]), sym, font=sf, fill=(15, 25, 40))
        for shrink in (1.0, 0.85, 0.72, 0.6):     # shrink-to-fit: never truncate a name here
            nf = _font(max(9, int(cw * 0.135 * shrink)), bold=False)
            if d.textbbox((0, 0), name, font=nf)[2] <= cw - int(cw * 0.1):
                break
        nb = d.textbbox((0, 0), name, font=nf)
        d.text((x + (cw - (nb[2] - nb[0])) // 2, y0 + h - int(h * 0.21)), name, font=nf, fill=(25, 35, 50))
        x += cw + gap


# Above this many spotlit elements, cards would be too small to help — show the table alone.
_MAX_FOCUS_CARDS = 8


def render_periodic_table(dest: Path, highlight=None, W: int = 3840, H: int = 2160) -> Path:
    """Draw the full, accurate periodic table. `highlight` = set of symbols / 'group N' /
    'period N' / 's-block' / category names to spotlight (others dimmed).

    Carries the scaffolding a student actually reads off a periodic table: group numbers across
    the top, period numbers down the side, and a caption naming what is highlighted.

    Default 3840x2160 is deliberate: the frame is 1920x1080 and ffmpeg fits images with
    force_original_aspect_ratio=decrease, so a 16:10 canvas (the old 2560x1600) was scaled to
    0.675 and pillarboxed — shrinking every glyph by a third and throwing away 10% of the width.
    Matching the frame's 16:9 at exactly 2x means a clean 50% downscale that fills it edge to
    edge, and supersamples the text instead of blurring it. Everything below is sized relative
    to the canvas, so any resolution stays proportionate.
    """
    from PIL import Image, ImageDraw
    hl = _highlight_set(highlight)
    s = W / 2560.0                       # design scale — sizes below were tuned at 2560 wide

    img = Image.new("RGB", (W, H), (247, 249, 252))
    d = ImageDraw.Draw(img)
    title_f = _font(int(58 * s))
    d.text((int(60 * s), int(32 * s)), "The Periodic Table of the Elements", font=title_f, fill=(24, 44, 90))
    caption = _highlight_label(highlight)
    if caption:
        # on the TITLE line, right of the title: on its own line it collided with the group numbers
        tx = int(60 * s) + int(d.textlength("The Periodic Table of the Elements", font=title_f)) + int(44 * s)
        cf = _font(int(44 * s))
        d.text((tx, int(42 * s)), "|  " + caption, font=cf, fill=(196, 74, 46))

    cols, rows = 18, 9
    pad_x, pad_top = int(60 * s), int(168 * s)
    gap = max(2, int(8 * s))
    fblock_gap = int(40 * s)
    # A small highlight gets big readable cards below the table (see _draw_focus_cards); they
    # replace the legend, whose colour key is redundant once the caption names the group and the
    # cards show the elements themselves.
    focus = sorted(hl) if (hl and len(hl) <= _MAX_FOCUS_CARDS) else None
    card_h = int(H * 0.21) if focus else 0
    legend_h = int(150 * s) if not focus else int(30 * s)
    # Fit the grid to BOTH axes. The old code capped the cell at a hard 128px, which silently
    # wasted every pixel of a larger canvas — the table stayed small no matter the resolution.
    cell_w = (W - 2 * pad_x - (cols - 1) * gap) // cols
    cell_h = (H - pad_top - legend_h - card_h - fblock_gap - (rows - 1) * gap) // rows
    cell = max(24, min(cell_w, cell_h))
    grid_w = cols * cell + (cols - 1) * gap
    ox = (W - grid_w) // 2
    # vertical: periods 1-7, a gap, then f-block rows 8-9
    def row_y(period):
        base = pad_top + (period - 1) * (cell + gap)
        if period >= 8:
            base += fblock_gap  # gap before the f-block block
        return base

    # Group numbers across the top and period numbers down the side — every printed periodic table
    # has them, and without them a student can't say WHERE an element sits, only that it exists.
    axf = _font(int(28 * s))
    for g in range(1, cols + 1):
        gx = ox + (g - 1) * (cell + gap)
        tb = d.textbbox((0, 0), str(g), font=axf)
        d.text((gx + (cell - (tb[2] - tb[0])) // 2, pad_top - int(38 * s)), str(g), font=axf, fill=(110, 122, 140))
    for p in range(1, 8):
        py = row_y(p)
        tb = d.textbbox((0, 0), str(p), font=axf)
        d.text((ox - int(38 * s) - (tb[2] - tb[0]) // 2, py + cell // 2 - int(16 * s)), str(p), font=axf, fill=(110, 122, 140))
    # the two detached f-block rows belong to periods 6 and 7 — say so, or they read as orphans
    lanf = _font(int(22 * s), bold=False)
    for p, lead in ((8, "6"), (9, "7")):
        d.text((ox - int(50 * s), row_y(p) + cell // 2 - int(13 * s)), lead + "*", font=lanf, fill=(150, 120, 150))

    # Everything in a cell is sized FROM the cell. The old values were fixed pixels (symbol was
    # 0.34·cell but the name was a hard 16px and the number a hard 20px), so on a 1920-wide frame
    # the name landed at ~11px — present but unreadable. The symbol is the thing a viewer must
    # read at a glance, so it takes the space; the name is secondary but now legible.
    numf = _font(int(cell * 0.16))
    symf = _font(int(cell * 0.46))
    namef = _font(int(cell * 0.145), bold=False)
    for (z, sym, name, group, period, cat) in _E:
        if group == 0 and z in _FBLOCK_LEAD:      # La/Ac shown in main grid position (group 3)
            gcol, grow = 3, period
        elif group == 0:
            continue
        else:
            gcol, grow = group, period
        cx = ox + (gcol - 1) * (cell + gap)
        cy = row_y(grow)
        base = _CAT_COLOR.get(cat, (200, 200, 200))
        dim = hl is not None and sym not in hl
        fill = tuple(int(c * 0.35 + 235 * 0.65) for c in base) if dim else base
        # A spotlit cell keeps its category colour (that information still matters) but gains a
        # heavy dark ring, so a highlighted set reads as ONE block instead of a scatter of
        # differently-coloured cells — the s-block spans four categories and must still look like
        # a single answer to "which elements?".
        spotlit = hl is not None and not dim
        outline = (120, 130, 145) if dim else ((196, 74, 46) if spotlit else (60, 70, 85))
        d.rounded_rectangle([cx, cy, cx + cell, cy + cell], radius=8, fill=fill,
                            outline=outline, width=5 if spotlit else 2)
        # dimmed cells stay READABLE (they were a faint grey) — the spotlight comes from the faded
        # fill, ring and focus cards, not from making the rest of the table illegible
        tc = (88, 96, 112) if dim else (20, 30, 45)
        d.text((cx + int(cell * 0.07), cy + int(cell * 0.04)), str(z), font=numf, fill=tc)
        sb = d.textbbox((0, 0), sym, font=symf); sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        d.text((cx + (cell - sw) // 2, cy + int(cell * 0.30) - sb[1]), sym, font=symf, fill=tc)
        # shrink-to-fit rather than truncate: a name is only useful if it can be read whole
        nm, nf = name, namef
        for shrink in (1.0, 0.86, 0.74, 0.66):
            nf = _font(max(8, int(cell * 0.145 * shrink)), bold=False)
            if d.textbbox((0, 0), name, font=nf)[2] <= cell - int(cell * 0.08):
                break
        else:
            nm = name[:8] + "…"
        nb = d.textbbox((0, 0), nm, font=nf); nw = nb[2] - nb[0]
        d.text((cx + (cell - nw) // 2, cy + cell - int(cell * 0.21)), nm, font=nf, fill=tc)

    below_y = row_y(9) + cell + int(40 * s)
    if focus:
        _draw_focus_cards(d, focus, pad_x, below_y, W - 2 * pad_x, min(card_h, H - below_y - int(20 * s)), s)
    else:
        # legend — only when there are no cards; with cards it is redundant clutter
        lx, ly = ox, below_y
        lf = _font(int(24 * s), bold=False)
        for i, (cat, lab) in enumerate(_CAT_LABEL.items()):
            bx = lx + (i % 5) * int(470 * s); by = ly + (i // 5) * int(46 * s)
            d.rounded_rectangle([bx, by, bx + int(30 * s), by + int(30 * s)], radius=int(6 * s), fill=_CAT_COLOR[cat], outline=(80, 90, 100), width=1)
            d.text((bx + int(40 * s), by + int(3 * s)), lab, font=lf, fill=(40, 50, 65))

    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest))
    return dest
