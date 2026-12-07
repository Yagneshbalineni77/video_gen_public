// Dadi ki Kahani kit — characters. Every builder returns a Char whose local origin is at its feet (0,0), facing right,
// about 400 units tall at scale 1. Presets below are what the story writer may cast (K.CAST describes them).
"use strict";

// ---------------- mammals: one storybook rig, many species ----------------
const MAMMALS = {
  monkey:   { fur: "#8a5a3b", belly: "#e3b98a", face: "#e8c193", ears: "side", tail: "curl", muzzle: "none", nose: "#5b3a26" },
  lion:     { fur: "#d9a441", belly: "#f1d08a", face: "#f3d79a", ears: "round", tail: "tuft", muzzle: "light", mane: "#a8642a", nose: "#6b3a22" },
  tiger:    { fur: "#e8842f", belly: "#fbeedb", face: "#fbeedb", ears: "round", tail: "long", muzzle: "light", stripes: "#3a2418", nose: "#5a2c22", whisk: 1 },
  rabbit:   { fur: "#ecebe6", belly: "#ffffff", face: "#ffffff", ears: "long", tail: "puff", muzzle: "light", nose: "#e58aa0", teeth: 1, size: .85 },
  fox:      { fur: "#d9692b", belly: "#fbeedb", face: "#fbeedb", ears: "pointy", tail: "bushy", muzzle: "long", nose: "#2a1a14", whisk: 1 },
  jackal:   { fur: "#b58a54", belly: "#e9d3ad", face: "#e9d3ad", ears: "pointy", tail: "bushy", muzzle: "long", nose: "#2a1a14" },
  wolf:     { fur: "#7d8590", belly: "#d8dce2", face: "#d8dce2", ears: "pointy", tail: "bushy", muzzle: "long", nose: "#1e1e22" },
  dog:      { fur: "#b07a4a", belly: "#ecd2b0", face: "#ecd2b0", ears: "floppy", tail: "wag", muzzle: "light", nose: "#2a1a14" },
  cat:      { fur: "#e09a4a", belly: "#fbeedb", face: "#fbeedb", ears: "pointy", tail: "long", muzzle: "light", nose: "#e58aa0", whisk: 1, size: .8 },
  mouse:    { fur: "#9b9da3", belly: "#e8e6e6", face: "#e8e6e6", ears: "biground", tail: "thin", muzzle: "light", nose: "#e58aa0", whisk: 1, size: .6 },
  elephant: { fur: "#9aa3ad", belly: "#b7bec7", face: "#a9b1ba", ears: "elephant", tail: "thin", muzzle: "trunk", nose: "#7d8692", size: 1.35 },
  deer:     { fur: "#c08a55", belly: "#f3e3c9", face: "#e8c9a0", ears: "oval", tail: "puff", muzzle: "light", nose: "#2a1a14", spots: "#f3e3c9", antlers: 1 },
  cow:      { fur: "#f4f1ea", belly: "#ffffff", face: "#f4f1ea", ears: "side", tail: "tuft", muzzle: "pink", patches: "#3a332f", horns: 1, nose: "#d98b8b", size: 1.15 },
  goat:     { fur: "#efe6d6", belly: "#ffffff", face: "#f4ecdf", ears: "side", tail: "puff", muzzle: "light", horns: 2, beard: 1, nose: "#8a6a5a" },
  bear:     { fur: "#7a5236", belly: "#b98a62", face: "#c79b72", ears: "round", tail: "none", muzzle: "light", nose: "#2a1a14", size: 1.2 },
  donkey:   { fur: "#8f8f96", belly: "#d6d6da", face: "#cfcfd4", ears: "long", tail: "tuft", muzzle: "pink", nose: "#5a4a4a", size: 1.05 },
  squirrel: { fur: "#b5652f", belly: "#f1d6b0", face: "#f1d6b0", ears: "pointy", tail: "squirrel", muzzle: "light", nose: "#3a2418", teeth: 1, size: .6 },
  pig:      { fur: "#f2a7b3", belly: "#f8c8cf", face: "#f6b9c2", ears: "pointy", tail: "curl", muzzle: "snout", nose: "#d97a8a", size: .9 },
  horse:    { fur: "#9a5b34", belly: "#c48a5f", face: "#b5764b", ears: "pointy", tail: "tuft", muzzle: "long", mane: "#3a2418", nose: "#3a2418", size: 1.2 },
  camel:    { fur: "#d3a466", belly: "#e6c48f", face: "#ddb57c", ears: "side", tail: "tuft", muzzle: "long", nose: "#6b4a2a", hump: 1, size: 1.2 },
};

function buildMammal(id, sp) {
  const c = new Char(id, sp), P = c.parts, s = sp.size || 1;
  const fur = sp.fur, dark = shade(fur, -.22), furG = vgrad(shade(fur, .06), shade(fur, -.12));
  const root = el("g", { transform: `scale(${s})` }, c.rig);
  // tail (behind)
  P.tail = el("path", { d: "", fill: sp.tail === "bushy" || sp.tail === "squirrel" ? furG : "none", stroke: sp.tail === "bushy" || sp.tail === "squirrel" ? "none" : dark,
    "stroke-width": sp.tail === "thin" ? 7 : 14, "stroke-linecap": "round" }, root);
  c.tailPath = (t, st) => {
    const w = Math.sin(t * (st.walk ? 6 : 1.6) + c.seed) * (sp.tail === "wag" ? 26 : 14) + (st.mood === "happy" ? Math.sin(t * 9) * 10 : 0);
    switch (sp.tail) {
      case "curl": return `M-30 -70 C -100 ${-60 + w} -130 ${-140 + w * .6} -95 ${-170 + w * .4} C -70 -190 -50 -168 -66 -150`;
      case "tuft": return `M-35 -80 C -80 ${-60 + w} -95 ${-20 + w} -100 ${10 + w * .5}`;
      case "long": case "wag": return `M-35 -80 C -90 ${-90 + w} -120 ${-150 + w} -110 ${-190 + w}`;
      case "thin": return `M-30 -60 C -90 ${-40 + w} -150 ${-60 + w} -170 ${-110 + w}`;
      case "bushy": return `M-30 -80 C -110 ${-70 + w} -150 ${-130 + w} -120 ${-180 + w} C -95 ${-150 + w} -70 -110 -30 -100 Z`;
      case "squirrel": return `M-30 -60 C -130 ${-60 + w} -150 ${-230 + w} -70 ${-300 + w} C -20 ${-330 + w} 10 ${-280 + w} -40 ${-250 + w} C -90 ${-210 + w} -80 -120 -30 -90 Z`;
      case "puff": return `M-46 -70 a 1 1 0 0 0 1 0`;
      default: return "";
    }
  };
  if (sp.tail === "puff") el("circle", { cx: -48, cy: -70, r: 18, fill: "#ffffff" }, root);
  if (sp.tail === "tuft") c.extra = (t, st) => {};
  // legs
  P.legs = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 26, "data-py": -55 }, root);
    el("path", { d: `M${sx * 26} -60 L ${sx * 28} -14`, stroke: dark, "stroke-width": 26, "stroke-linecap": "round" }, g);
    el("ellipse", { cx: sx * 30, cy: -6, rx: 22, ry: 11, fill: shade(fur, -.3) }, g); return g; });
  // body
  if (sp.hump) el("ellipse", { cx: -10, cy: -170, rx: 40, ry: 34, fill: furG }, root);
  el("ellipse", { cx: 0, cy: -110, rx: 64, ry: 74, fill: furG }, root);
  el("ellipse", { cx: 0, cy: -100, rx: 40, ry: 50, fill: sp.belly }, root);
  if (sp.stripes) for (let i = 0; i < 4; i++) el("path", { d: `M${-62 + i * 4} ${-150 + i * 22} q 18 6 26 0 M${62 - i * 4} ${-150 + i * 22} q -18 6 -26 0`, stroke: sp.stripes, "stroke-width": 7, fill: "none", "stroke-linecap": "round" }, root);
  if (sp.spots) for (let i = 0; i < 6; i++) el("circle", { cx: -40 + rnd(i) * 80, cy: -160 + rnd(i + 9) * 90, r: 5 + rnd(i + 3) * 4, fill: sp.spots, opacity: .9 }, root);
  if (sp.patches) { el("path", { d: "M-60 -150 q 30 -20 40 10 q -10 30 -42 20 Z", fill: sp.patches }, root); el("path", { d: "M30 -90 q 30 -10 34 20 q -20 20 -40 0 Z", fill: sp.patches }, root); }
  // arms (0 = far/left, 1 = near/right — the right arm gestures and throws)
  P.arms = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 52, "data-py": -150 }, root);
    el("path", { d: `M${sx * 52} -150 Q ${sx * 80} -120 ${sx * 70} -88`, stroke: dark, "stroke-width": 20, "stroke-linecap": "round", fill: "none" }, g);
    el("circle", { cx: sx * 70, cy: -84, r: 13, fill: sp.belly }, g); return g; });
  c.hand = [70 * s, -84 * s];
  // head
  const hy = -228;
  P.head = el("g", { transform: `translate(0 ${hy})`, "data-x": 0, "data-y": hy }, root);
  const H = P.head;
  if (sp.mane) for (let i = 0; i < 16; i++) { const a = i / 16 * Math.PI * 2;
    el("ellipse", { cx: Math.cos(a) * 70, cy: Math.sin(a) * 66 + 4, rx: 30, ry: 22, transform: `rotate(${a * 57.3} ${Math.cos(a) * 70} ${Math.sin(a) * 66 + 4})`, fill: i % 2 ? sp.mane : shade(sp.mane, -.12) }, H); }
  P.ears = [];
  const ear = (sx) => { const g = el("g", { "data-px": sx * 40, "data-py": -40 }, H);
    switch (sp.ears) {
      case "side": el("ellipse", { cx: sx * 64, cy: -10, rx: 24, ry: 20, fill: dark }, g); el("ellipse", { cx: sx * 64, cy: -10, rx: 13, ry: 11, fill: "#e6a7a0" }, g); break;
      case "round": el("circle", { cx: sx * 46, cy: -52, r: 22, fill: dark }, g); el("circle", { cx: sx * 46, cy: -52, r: 11, fill: "#e6a7a0" }, g); break;
      case "biground": el("circle", { cx: sx * 56, cy: -50, r: 36, fill: dark }, g); el("circle", { cx: sx * 56, cy: -50, r: 24, fill: "#f2b8bf" }, g); break;
      case "pointy": el("path", { d: `M${sx * 20} -52 L${sx * 52} -110 L${sx * 62} -30 Z`, fill: dark }, g); el("path", { d: `M${sx * 30} -52 L${sx * 50} -92 L${sx * 54} -42 Z`, fill: "#f2c4b8" }, g); break;
      case "long": el("ellipse", { cx: sx * 26, cy: -120, rx: 18, ry: 66, fill: dark, transform: `rotate(${sx * 10} ${sx * 26} -60)` }, g);
        el("ellipse", { cx: sx * 26, cy: -118, rx: 9, ry: 50, fill: "#f2b8bf", transform: `rotate(${sx * 10} ${sx * 26} -60)` }, g); break;
      case "floppy": el("path", { d: `M${sx * 40} -50 C ${sx * 90} -50 ${sx * 96} 20 ${sx * 70} 40 C ${sx * 56} 50 ${sx * 50} 0 ${sx * 40} -20 Z`, fill: shade(fur, -.35) }, g); break;
      case "oval": el("ellipse", { cx: sx * 62, cy: -40, rx: 30, ry: 14, fill: dark, transform: `rotate(${sx * -25} ${sx * 62} -40)` }, g); el("ellipse", { cx: sx * 62, cy: -40, rx: 18, ry: 7, fill: "#f2c4b8", transform: `rotate(${sx * -25} ${sx * 62} -40)` }, g); break;
      case "elephant": el("path", { d: `M${sx * 40} -40 C ${sx * 120} -90 ${sx * 150} 10 ${sx * 120} 60 C ${sx * 100} 90 ${sx * 60} 60 ${sx * 50} 20 Z`, fill: shade(fur, -.08) }, g);
        el("path", { d: `M${sx * 52} -24 C ${sx * 110} -60 ${sx * 130} 10 ${sx * 108} 44 C ${sx * 92} 64 ${sx * 66} 44 ${sx * 60} 16 Z`, fill: "#d9a7aa", opacity: .7 }, g); break;
    }
    P.ears.push(g); };
  if (sp.ears) { ear(-1); ear(1); }
  el("circle", { cx: 0, cy: 0, r: 66, fill: furG }, H);
  if (sp.horns === 1) for (const sx of [-1, 1]) el("path", { d: `M${sx * 30} -56 q ${sx * 30} -30 ${sx * 44} -16 q ${sx * -14} 6 ${sx * -30} 26 Z`, fill: "#e9dcc0" }, H);
  if (sp.horns === 2) for (const sx of [-1, 1]) el("path", { d: `M${sx * 18} -58 C ${sx * 30} -110 ${sx * 70} -110 ${sx * 72} -70 C ${sx * 60} -92 ${sx * 40} -90 ${sx * 32} -54 Z`, fill: "#b9a88a" }, H);
  if (sp.antlers) for (const sx of [-1, 1]) el("path", { d: `M${sx * 24} -58 L ${sx * 40} -120 M${sx * 34} -98 L ${sx * 62} -112 M${sx * 38} -112 L ${sx * 30} -140`, stroke: "#8a6a44", "stroke-width": 8, "stroke-linecap": "round", fill: "none" }, H);
  if (sp.stripes) for (const sx of [-1, 1]) el("path", { d: `M${sx * 30} -60 q ${sx * 10} 14 0 26 M${sx * 54} -36 q ${sx * -12} 8 -2 20`, stroke: sp.stripes, "stroke-width": 6, fill: "none", "stroke-linecap": "round" }, H);
  // face
  if (sp.muzzle === "none") el("path", { d: "M-44 -8 C -48 -48 -6 -46 0 -24 C 6 -46 48 -48 44 -8 C 48 30 20 54 0 54 C -20 54 -48 30 -44 -8 Z", fill: sp.face }, H);
  else el("ellipse", { cx: 0, cy: 22, rx: sp.muzzle === "long" ? 34 : 40, ry: sp.muzzle === "long" ? 40 : 30, fill: sp.face }, H);
  if (sp.muzzle === "pink") el("ellipse", { cx: 0, cy: 32, rx: 38, ry: 26, fill: "#f2b8b8" }, H);
  if (sp.muzzle === "snout") { el("ellipse", { cx: 0, cy: 26, rx: 26, ry: 18, fill: shade(fur, -.1) }, H);
    el("ellipse", { cx: -9, cy: 26, rx: 5, ry: 7, fill: shade(fur, -.4) }, H); el("ellipse", { cx: 9, cy: 26, rx: 5, ry: 7, fill: shade(fur, -.4) }, H); }
  eyes(H, P, { dx: 22, y: -8, rx: 15, ry: 18, pr: 9, lid: dark, brow: shade(fur, -.45) });
  if (sp.muzzle === "trunk") {
    P.trunk = el("path", { d: "", stroke: furG, "stroke-width": 26, "stroke-linecap": "round", fill: "none" }, H);
    for (const sx of [-1, 1]) el("path", { d: `M${sx * 18} 34 q ${sx * 14} 20 ${sx * 4} 36`, stroke: "#f4efe4", "stroke-width": 9, "stroke-linecap": "round", fill: "none" }, H);
    mouth(H, P, 0, 46, 14);
    const prev = c.extra; c.extra = (t, st) => { const w = Math.sin(t * 1.4) * 14 + (st.talk || 0) * 18;
      P.trunk.setAttribute("d", `M0 14 C 0 60 ${f2(10 + w)} 90 ${f2(30 + w)} ${f2(110 - (st.talk || 0) * 20)}`); if (prev) prev(t, st); };
  } else {
    const ny = sp.muzzle === "long" ? 24 : 16;
    if (sp.muzzle !== "snout") el("ellipse", { cx: 0, cy: ny, rx: sp.muzzle === "long" ? 9 : 7, ry: 6, fill: sp.nose }, H);
    mouth(H, P, 0, sp.muzzle === "long" ? 44 : 36, 16);
    if (sp.teeth) el("rect", { x: -7, y: 36, width: 14, height: 10, rx: 2, fill: "#fff", stroke: "#ddd" }, H);
  }
  if (sp.whisk) for (const sx of [-1, 1]) el("path", { d: `M${sx * 18} 22 l ${sx * 40} -6 M${sx * 18} 28 l ${sx * 42} 4`, stroke: shade(fur, -.5), "stroke-width": 2, opacity: .7 }, H);
  if (sp.beard) el("path", { d: "M-10 48 L0 80 L10 48 Z", fill: "#e6dccb" }, H);
  el("ellipse", { cx: -40, cy: 24, rx: 12, ry: 7, fill: "#e98a7a", opacity: .35 }, H);
  el("ellipse", { cx: 40, cy: 24, rx: 12, ry: 7, fill: "#e98a7a", opacity: .35 }, H);
  c.headY = (hy - 90) * s;
  return c;
}

// ---------------- birds ----------------
const BIRDS = {
  crow:    { body: "#2b2d35", wing: "#1c1d24", belly: "#3a3d48", beak: "#3a3328", eyeRing: "#c8ccd6" },
  sparrow: { body: "#9b6b44", wing: "#6e4a2c", belly: "#efe1c6", beak: "#3a3328" },
  parrot:  { body: "#3fae4a", wing: "#2c8a3a", belly: "#8fd36b", beak: "#d9442f", size: .9 },
  peacock: { body: "#1f5fb3", wing: "#1b8a8f", belly: "#2b74c9", beak: "#e8d6a0", fan: 1, crest: 1, size: 1.1 },
  owl:     { body: "#8a6a4a", wing: "#6b4f35", belly: "#d9c3a0", beak: "#e0a83a", owl: 1 },
  eagle:   { body: "#6b4a2c", wing: "#4e3520", belly: "#6b4a2c", beak: "#f2c230", headC: "#f7f3ea", size: 1.15 },
  hen:     { body: "#f4efe6", wing: "#e2dacb", belly: "#ffffff", beak: "#f2a93a", comb: 1 },
  swan:    { body: "#ffffff", wing: "#eef0f2", belly: "#ffffff", beak: "#f08a2a", size: 1.1 },
};
function buildBird(id, sp) {
  const c = new Char(id, sp), P = c.parts, s = sp.size || 1;
  const root = el("g", { transform: `scale(${s})` }, c.rig);
  if (sp.fan) for (let i = 0; i < 15; i++) { const a = -Math.PI * .95 + i / 14 * Math.PI * .9;
    const x = Math.cos(a) * 190, y = -120 + Math.sin(a) * 190;
    el("path", { d: `M0 -110 L${f2(x)} ${f2(y)}`, stroke: "#2f7a4a", "stroke-width": 10 }, root);
    el("ellipse", { cx: f2(x), cy: f2(y), rx: 22, ry: 28, fill: "#2fae7a" }, root);
    el("circle", { cx: f2(x), cy: f2(y), r: 11, fill: "#1f4fa8" }, root); el("circle", { cx: f2(x), cy: f2(y), r: 5, fill: "#e8c23a" }, root); }
  P.legs = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 16, "data-py": -50 }, root);
    el("path", { d: `M${sx * 16} -50 L ${sx * 18} -4 M${sx * 18} -4 l -12 4 M${sx * 18} -4 l 12 4`, stroke: "#c9973a", "stroke-width": 6, "stroke-linecap": "round", fill: "none" }, g); return g; });
  el("path", { d: "M-40 -90 L -96 -70 L -60 -110 Z", fill: sp.wing }, root);
  el("ellipse", { cx: 0, cy: -110, rx: 56, ry: 66, fill: vgrad(shade(sp.body, .06), shade(sp.body, -.12)) }, root);
  el("ellipse", { cx: 8, cy: -100, rx: 34, ry: 46, fill: sp.belly }, root);
  P.wings = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 40, "data-py": -140 }, root);
    el("path", { d: `M${sx * 40} -140 C ${sx * 90} -130 ${sx * 96} -80 ${sx * 70} -60 C ${sx * 60} -80 ${sx * 50} -100 ${sx * 36} -110 Z`, fill: sp.wing }, g); return g; });
  c.hand = [70 * s, -90 * s];
  const hy = -200;
  P.head = el("g", { transform: `translate(0 ${hy})`, "data-x": 0, "data-y": hy }, root);
  const H = P.head;
  if (sp.swan) {}
  el("circle", { cx: 0, cy: 0, r: sp.owl ? 58 : 48, fill: sp.headC || sp.body }, H);
  if (sp.owl) { for (const sx of [-1, 1]) el("path", { d: `M${sx * 30} -48 L ${sx * 48} -78 L ${sx * 52} -40 Z`, fill: sp.wing }, H);
    for (const sx of [-1, 1]) el("circle", { cx: sx * 22, cy: -4, r: 24, fill: "#f3e6c8" }, H); }
  if (sp.crest) for (let i = -1; i <= 1; i++) { el("path", { d: `M0 -46 L ${i * 14} -80`, stroke: "#1f5fb3", "stroke-width": 3 }, H); el("circle", { cx: i * 14, cy: -82, r: 6, fill: "#2fae7a" }, H); }
  if (sp.comb) el("path", { d: "M-16 -44 q 8 -24 16 -6 q 8 -22 16 -2 q 10 -18 14 4 Z", fill: "#e23a3a" }, H);
  if (sp.eyeRing) {}
  eyes(H, P, { dx: sp.owl ? 22 : 18, y: -6, rx: sp.owl ? 16 : 11, ry: sp.owl ? 16 : 13, pr: sp.owl ? 9 : 7, lid: shade(sp.body, -.2), brow: sp.owl ? shade(sp.wing, -.3) : null });
  // beak: opens with talk (upper fixed, lower rotates)
  el("path", { d: "M-14 12 L 14 12 L 0 34 Z", fill: shade(sp.beak, -.15) }, H);
  P.beakLow = el("path", { d: "M-12 14 L 12 14 L 0 30 Z", fill: sp.beak }, H);
  el("path", { d: "M-16 6 Q 0 -4 16 6 L 0 26 Z", fill: sp.beak }, H);
  const prev = c.extra; c.extra = (t, st) => { P.beakLow.setAttribute("transform", `translate(0 ${f2((st.talk || 0) * 12)})`); if (prev) prev(t, st); };
  c.headY = (hy - 80) * s;
  return c;
}

// ---------------- crocodile (side view, lives in water; ported from the CPU demo) ----------------
function buildCroc(id, sp) {
  const c = new Char(id, sp), P = c.parts;
  const g = el("g", { transform: "scale(.9)" }, c.rig);
  const crocG = vgrad("#7fa344", "#557a2c");
  el("path", { d: "M150 20 C 250 0 360 10 470 40 C 380 52 260 56 150 50 Z", fill: "#5f8530" }, g);
  P.lower = el("g", {}, g); el("path", { d: "M-190 34 C -120 46 40 48 130 34 L 130 60 C 40 74 -120 72 -190 54 Z", fill: "#9fb867" }, P.lower);
  P.upper = el("g", {}, g);
  el("path", { d: "M-205 24 C -222 -4 -196 -30 -160 -28 C -120 -26 -90 -34 -40 -40 C 30 -50 90 -70 130 -66 C 186 -60 206 -20 176 22 C 60 32 -100 38 -205 24 Z", fill: crocG }, P.upper);
  el("path", { d: "M-190 28 l12 14 l12 -13 l12 14 l12 -13 l12 14 l12 -13 l12 14 l12 -13 l12 14 l12 -13 l12 14 l12 -12", fill: "#fffdf2", stroke: "#e8e2cc", "stroke-width": 1.5 }, P.upper);
  el("circle", { cx: -180, cy: -14, r: 7, fill: "#46651f" }, P.upper);
  const eg = el("g", { transform: "translate(110 -64)" }, P.upper);
  for (const [x, y] of [[-24, 0], [24, -4]]) el("ellipse", { cx: x, cy: y, rx: 28, ry: 24, fill: crocG }, eg);
  P.whites = [el("ellipse", { cx: -24, cy: 2, rx: 17, ry: 16, fill: "#fffbe8", "data-ry": 16 }, eg), el("ellipse", { cx: 24, cy: -2, rx: 17, ry: 16, fill: "#fffbe8", "data-ry": 16 }, eg)];
  P.pupils = [el("circle", { cx: -28, cy: 4, r: 8, fill: "#2c3a0e", "data-cx": -28, "data-cy": 4, "data-r": 8 }, eg), el("circle", { cx: 20, cy: 0, r: 8, fill: "#2c3a0e", "data-cx": 20, "data-cy": 0, "data-r": 8 }, eg)];
  P.lids = [el("rect", { x: -44, y: -16, width: 40, height: 0, fill: "#6f9a3a", "data-h": 32 }, eg), el("rect", { x: 4, y: -20, width: 40, height: 0, fill: "#6f9a3a", "data-h": 32 }, eg)];
  P.ridges = []; for (let i = 0; i < 6; i++) P.ridges.push(el("path", { d: "M0 0 l14 -22 l14 22 Z", fill: "#5f8530" }, g));
  P.water = el("path", { d: "", fill: "none", stroke: "#e9fbff", "stroke-width": 4, "stroke-linecap": "round", opacity: .75 }, c.g);
  c.hand = [-180, -10]; c.headY = -150;
  c.extra = (t, st) => {
    const jaw = Math.max((st.talk || 0) * 26, st.jaw || 0, st.mood === "happy" && !st.talk ? 4 : 0);
    P.upper.setAttribute("transform", `rotate(${f2(jaw)} 150 20)`);
    P.lower.setAttribute("transform", `rotate(${f2(-jaw * .2)} 150 40)`);
    P.ridges.forEach((r, i) => r.setAttribute("transform", `translate(${180 + i * 44} ${f2(10 + Math.sin(t * 2 + i) * 3)})`));
    let wd = ""; for (let x = -240; x <= 480; x += 20) wd += `${x === -240 ? "M" : " L"}${x} ${f2(40 + Math.sin(x * .03 + t * 2.4) * 5)}`;
    P.water.setAttribute("d", st.inWater === false ? "" : wd);
  };
  return c;
}

// ---------------- tortoise / frog ----------------
function buildTortoise(id, sp) {
  const c = new Char(id, sp), P = c.parts, g = el("g", {}, c.rig);
  P.legs = [-50, 50].map(x => { const lg = el("g", { "data-px": x, "data-py": -40 }, g);
    el("path", { d: `M${x} -40 L ${x} -6`, stroke: "#7a9a52", "stroke-width": 26, "stroke-linecap": "round" }, lg); return lg; });
  el("path", { d: "M-110 -40 C -100 -150 100 -150 110 -40 Z", fill: vgrad("#8a6a3a", "#5e4626") }, g);
  for (let i = 0; i < 5; i++) el("path", { d: `M${-80 + i * 40} -50 l 18 -40 l 22 0 l 10 40 Z`, fill: "#a07c46", opacity: .8 }, g);
  el("path", { d: "M-118 -40 L 118 -40", stroke: "#4e3a20", "stroke-width": 10, "stroke-linecap": "round" }, g);
  P.head = el("g", { transform: "translate(130 -70)", "data-x": 130, "data-y": -70 }, g);
  el("path", { d: "M-40 30 C -40 0 -10 -10 0 -10", stroke: "#7a9a52", "stroke-width": 30, fill: "none" }, P.head);
  el("ellipse", { cx: 8, cy: -14, rx: 38, ry: 32, fill: "#8bb05e" }, P.head);
  eyes(P.head, P, { dx: 14, y: -22, rx: 9, ry: 11, pr: 6, lid: "#6b8a45" });
  mouth(P.head, P, 14, 0, 12);
  c.hand = [150, -60]; c.headY = -170;
  return c;
}
function buildFrog(id, sp) {
  const c = new Char(id, sp), P = c.parts, g = el("g", { transform: "scale(.7)" }, c.rig);
  P.legs = [-1, 1].map(sx => { const lg = el("g", { "data-px": sx * 50, "data-py": -40 }, g);
    el("path", { d: `M${sx * 40} -50 q ${sx * 50} 10 ${sx * 40} 50 l ${sx * 20} 0`, stroke: "#3e8a3a", "stroke-width": 20, "stroke-linecap": "round", fill: "none" }, lg); return lg; });
  el("ellipse", { cx: 0, cy: -80, rx: 80, ry: 64, fill: vgrad("#6cc04a", "#3e8a3a") }, g);
  el("ellipse", { cx: 0, cy: -60, rx: 50, ry: 36, fill: "#cfe8a0" }, g);
  P.head = el("g", { transform: "translate(0 -130)", "data-x": 0, "data-y": -130 }, g);
  for (const sx of [-1, 1]) el("circle", { cx: sx * 36, cy: -20, r: 26, fill: "#5cb43e" }, P.head);
  eyes(P.head, P, { dx: 36, y: -22, rx: 16, ry: 16, pr: 9, lid: "#3e8a3a" });
  mouth(P.head, P, 0, 20, 40, "#2c5a22");
  c.hand = [60, -80]; c.headY = -200 * .7;
  return c;
}

// ---------------- people (standing storybook figures) ----------------
const PEOPLE = {
  boy:      { skin: "#c98a5e", hair: "short", hairC: "#1b1410", top: "#3a7bd5", bottom: "#2a3a5a", kid: 1 },
  girl:     { skin: "#cf9268", hair: "braid", hairC: "#1b1410", top: "#e2557a", bottom: "#f3c13a", kid: 1, dupatta: "#f7d36b" },
  king:     { skin: "#c98a5e", hair: "short", hairC: "#2a1a10", top: "#7a2a8a", bottom: "#e8d6a8", crown: 1, mustache: 1, cape: "#b3262e" },
  queen:    { skin: "#d39a70", hair: "bun", hairC: "#1b1410", top: "#b3262e", bottom: "#e8b33a", crown: 1, dupatta: "#e8b33a" },
  farmer:   { skin: "#a8704a", hair: "short", hairC: "#2a1a10", top: "#f1ead8", bottom: "#f1ead8", turban: "#e0782a", mustache: 1 },
  farmer_wife: { skin: "#b27a50", hair: "bun", hairC: "#1b1410", top: "#2f8a5a", bottom: "#e8763a", dupatta: "#e8763a" },
  merchant: { skin: "#c98a5e", hair: "short", hairC: "#2a1a10", top: "#e8b33a", bottom: "#ffffff", turban: "#b3262e", mustache: 1, belly: 1 },
  sage:     { skin: "#c08a60", hair: "bald", hairC: "#eeeeee", top: "#f08a2a", bottom: "#f08a2a", beard: "#f4f4f4", stick: 1 },
  oldman:   { skin: "#b98660", hair: "bald", hairC: "#dcdcdc", top: "#e8e2d4", bottom: "#e8e2d4", beard: "#e8e8e8", stick: 1, glasses: 1 },
  soldier:  { skin: "#b07a52", hair: "short", hairC: "#1b1410", top: "#8a3a2a", bottom: "#e8d6a8", turban: "#e8b33a", mustache: 1 },
  thief:    { skin: "#a8704a", hair: "short", hairC: "#1b1410", top: "#2a2a30", bottom: "#3a3a44", mask: 1 },
  woman:    { skin: "#cf9268", hair: "long", hairC: "#1b1410", top: "#3aa0a0", bottom: "#f0f0e8", dupatta: "#e8b33a" },
  man:      { skin: "#b27a50", hair: "short", hairC: "#1b1410", top: "#d9d4c4", bottom: "#4a5a7a", mustache: 1 },
};
function buildPerson(id, sp) {
  const c = new Char(id, sp), P = c.parts, s = sp.kid ? .78 : 1;
  const root = el("g", { transform: `scale(${s})` }, c.rig);
  const skin = vgrad(shade(sp.skin, .05), shade(sp.skin, -.08));
  if (sp.cape) el("path", { d: "M-70 -300 C -110 -200 -110 -80 -90 -30 L 90 -30 C 110 -80 110 -200 70 -300 Z", fill: sp.cape }, root);
  P.legs = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 22, "data-py": -130 }, root);
    el("path", { d: `M${sx * 22} -130 L ${sx * 24} -16`, stroke: sp.bottom, "stroke-width": 34, "stroke-linecap": "round" }, g);
    el("ellipse", { cx: sx * 30, cy: -8, rx: 24, ry: 10, fill: "#4a2e1c" }, g); return g; });
  const bw = sp.belly ? 78 : 62;
  el("path", { d: `M${-bw} -140 C ${-bw - 6} -230 -50 -300 0 -304 C 50 -300 ${bw + 6} -230 ${bw} -140 Z`, fill: vgrad(shade(sp.top, .08), shade(sp.top, -.1)) }, root);
  el("path", { d: `M-52 -150 L 52 -150`, stroke: shade(sp.top, -.25), "stroke-width": 6, opacity: .5 }, root);
  if (sp.dupatta) el("path", { d: "M-50 -296 C 0 -240 30 -200 60 -120 L 76 -130 C 50 -210 20 -260 -30 -300 Z", fill: sp.dupatta, opacity: .92 }, root);
  P.arms = [-1, 1].map(sx => { const g = el("g", { "data-px": sx * 54, "data-py": -282 }, root);
    el("path", { d: `M${sx * 54} -282 Q ${sx * 80} -230 ${sx * 72} -170`, stroke: shade(sp.top, -.05), "stroke-width": 26, "stroke-linecap": "round", fill: "none" }, g);
    el("circle", { cx: sx * 72, cy: -160, r: 14, fill: skin }, g);
    if (sx > 0 && sp.stick) el("path", { d: "M72 -170 L 92 -10", stroke: "#7a5232", "stroke-width": 9, "stroke-linecap": "round" }, g);
    return g; });
  c.hand = [72 * s, -160 * s];
  el("rect", { x: -14, y: -320, width: 28, height: 26, fill: skin }, root);
  const hy = -372;
  P.head = el("g", { transform: `translate(0 ${hy})`, "data-x": 0, "data-y": hy }, root);
  const H = P.head;
  if (sp.hair === "long") el("path", { d: "M-62 -10 C -70 60 -60 110 -40 130 L 40 130 C 60 110 70 60 62 -10 Z", fill: sp.hairC }, H);
  if (sp.hair === "braid") { el("path", { d: "M50 10 C 70 60 66 120 60 170", stroke: sp.hairC, "stroke-width": 18, "stroke-linecap": "round", fill: "none" }, H);
    el("circle", { cx: 60, cy: 172, r: 8, fill: "#e2557a" }, H); }
  if (sp.hair === "bun") el("circle", { cx: 0, cy: -66, r: 26, fill: sp.hairC }, H);
  for (const sx of [-1, 1]) el("ellipse", { cx: sx * 60, cy: 6, rx: 11, ry: 16, fill: shade(sp.skin, -.1) }, H);
  el("ellipse", { cx: 0, cy: 0, rx: 60, ry: 66, fill: skin }, H);
  if (sp.hair === "short" || sp.hair === "long" || sp.hair === "braid" || sp.hair === "bun")
    el("path", { d: "M-62 -6 C -66 -66 -20 -84 4 -82 C 50 -80 70 -50 62 -8 C 50 -36 26 -48 0 -46 C -26 -46 -48 -34 -62 -6 Z", fill: sp.hairC }, H);
  if (sp.hair === "bald") el("path", { d: "M-60 0 C -60 -20 -54 -30 -50 -34 M60 0 C 60 -20 54 -30 50 -34", stroke: sp.hairC, "stroke-width": 10, fill: "none" }, H);
  if (sp.turban) { el("path", { d: "M-66 -18 C -70 -80 -20 -96 0 -96 C 30 -96 72 -82 66 -18 C 40 -34 -40 -34 -66 -18 Z", fill: sp.turban });
    el("path", { d: "M-66 -18 C -70 -80 -20 -96 0 -96 C 30 -96 72 -82 66 -18 C 40 -34 -40 -34 -66 -18 Z", fill: sp.turban }, H);
    el("path", { d: "M-60 -40 C -20 -70 30 -70 62 -42 M-56 -60 C -20 -86 30 -84 56 -62", stroke: shade(sp.turban, -.2), "stroke-width": 5, fill: "none" }, H); }
  if (sp.crown) { el("path", { d: "M-46 -56 L -46 -104 L -24 -80 L 0 -116 L 24 -80 L 46 -104 L 46 -56 Z", fill: "#f2c230", stroke: "#c9952a", "stroke-width": 3 }, H);
    el("circle", { cx: 0, cy: -84, r: 7, fill: "#d9342f" }, H); }
  eyes(H, P, { dx: 22, y: -4, rx: 12, ry: 13, pr: 7, lid: shade(sp.skin, -.12), brow: sp.hair === "bald" ? "#cfcfcf" : sp.hairC });
  if (sp.glasses) el("g", {}, H).innerHTML = '<circle cx="-22" cy="-4" r="18" fill="none" stroke="#3a3a3a" stroke-width="3.5"/><circle cx="22" cy="-4" r="18" fill="none" stroke="#3a3a3a" stroke-width="3.5"/><path d="M-4 -6 q4 -4 8 0" stroke="#3a3a3a" stroke-width="3" fill="none"/>';
  el("path", { d: "M-2 8 q-6 16 0 22 q6 2 10 -2", stroke: shade(sp.skin, -.3), "stroke-width": 3.5, fill: "none", "stroke-linecap": "round" }, H);
  if (sp.beard) el("path", { d: "M-50 20 C -50 90 -20 120 0 122 C 20 120 50 90 50 20 C 30 44 -30 44 -50 20 Z", fill: sp.beard }, H);
  mouth(H, P, 0, 44, 16, "#7a2e26");
  if (sp.mustache) el("path", { d: "M-26 36 q 13 -12 26 -2 q 13 -10 26 2 q -13 8 -26 2 q -13 6 -26 -2 Z", fill: sp.hairC === "#eeeeee" ? "#ddd" : "#2a1a10" }, H);
  if (sp.mask) el("rect", { x: -60, y: -20, width: 120, height: 26, rx: 10, fill: "#1b1b20" }, H);
  for (const sx of [-1, 1]) el("ellipse", { cx: sx * 36, cy: 22, rx: 12, ry: 7, fill: "#e98a7a", opacity: .35 }, H);
  c.headY = (hy - 110) * s;
  return c;
}

// registry: id -> {make, kind, about} (K.CAST is what the story writer sees)
K.CAST = {};
for (const k in MAMMALS) K.CAST[k] = { kind: "animal", make: id => buildMammal(id, MAMMALS[k]) };
for (const k in BIRDS) K.CAST[k] = { kind: "bird", make: id => buildBird(id, BIRDS[k]) };
K.CAST.crocodile = { kind: "water", make: id => buildCroc(id, {}) };
K.CAST.tortoise = { kind: "animal", make: id => buildTortoise(id, {}) };
K.CAST.frog = { kind: "animal", make: id => buildFrog(id, {}) };
for (const k in PEOPLE) K.CAST[k] = { kind: "person", make: id => buildPerson(id, PEOPLE[k]) };
