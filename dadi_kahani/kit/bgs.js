// Dadi ki Kahani kit — backgrounds. K.bgs[name](back, front, o) paints a 1080x1920 storybook set into two layers
// (back: behind the actors, front: in front of them) and returns
//   { ground, water, perches: [[x, y], ...], update(t, ctx) }
// o.time = "day" | "evening" | "night" changes the sky and lights the whole set (the tint sits in the front layer,
// so the actors are lit by the same light). Everything animates from t only.
"use strict";

const SKY = {
  day:     { top: "#6fb8ea", mid: "#a8d8f2", low: "#e4f4fa", tint: null, sun: "#fff6c9", glow: "#fff2b0" },
  evening: { top: "#3d3778", mid: "#d9725b", low: "#f6c98c", tint: ["#ff9a52", .2], sun: "#ffe0a0", glow: "#ffb070" },
  night:   { top: "#0a1033", mid: "#1b2a63", low: "#3a3f74", tint: ["#27306e", .42], sun: "#fff6d8", glow: "#fff7d6" },
};

function bgSky(g, time, o = {}) {
  const S = SKY[time] || SKY.day, up = [];
  const id = "sky" + time;
  if (!_grads[id]) { const gr = el("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 }, DEFS);
    el("stop", { offset: 0, "stop-color": S.top }, gr); el("stop", { offset: .6, "stop-color": S.mid }, gr); el("stop", { offset: 1, "stop-color": S.low }, gr); _grads[id] = 1; }
  el("rect", { x: -200, y: -200, width: 1480, height: 2400, fill: `url(#${id})` }, g);
  const sx = o.sunX ?? 820, sy = o.sunY ?? (time === "evening" ? 1000 : 560);
  el("circle", { cx: sx, cy: sy, r: 210, fill: rgrad(S.glow, S.glow, 0), opacity: time === "day" ? .55 : .7 }, g);
  el("circle", { cx: sx, cy: sy, r: time === "night" ? 52 : 74, fill: S.sun }, g);
  if (time === "night") {
    el("circle", { cx: sx + 20, cy: sy - 10, r: 48, fill: S.mid, opacity: .2 }, g);
    const st = el("g", {}, g), stars = [];
    for (let i = 0; i < 80; i++) stars.push(el("circle", { cx: f2(rnd(i) * 1080), cy: f2(rnd(i + 99) * 1000), r: f2(.8 + rnd(i + 7) * 2.2), fill: "#fff8e0" }, st));
    up.push(t => stars.forEach((c, i) => c.setAttribute("opacity", f2(.4 + .6 * Math.abs(Math.sin(t * (.6 + rnd(i) * 1.4) + i))))));
  } else {
    const cl_ = el("g", {}, g), clouds = [];
    for (let i = 0; i < 5; i++) { const c = el("g", {}, cl_), w = 120 + rnd(i + 40) * 140;
      for (let k = 0; k < 4; k++) el("ellipse", { cx: f2(k * w * .32 - w * .5), cy: f2(-Math.sin(k / 3 * Math.PI) * w * .16), rx: f2(w * .32), ry: f2(w * .2),
        fill: time === "evening" ? "#ffd9b8" : "#ffffff", opacity: .92 }, c);
      clouds.push([c, rnd(i) * 1300 - 100, 220 + rnd(i + 3) * 560, 6 + rnd(i + 9) * 10]); }
    up.push(t => clouds.forEach(([c, x, y, v]) => c.setAttribute("transform", `translate(${f2(((x + t * v) % 1400) - 160)} ${f2(y)})`)));
  }
  if (time !== "night" && o.birds !== false) { const bg = el("g", {}, g), bs = [];
    for (let i = 0; i < 5; i++) bs.push(el("path", { d: "", stroke: "#3a3a48", "stroke-width": 3, fill: "none", "stroke-linecap": "round" }, bg));
    up.push(t => bs.forEach((b, i) => { const x = ((t * 34 + i * 60 + 200) % 1500) - 200, y = 420 + i * 22 + Math.sin(t + i) * 10, w = 9 + Math.sin(t * 8 + i) * 4;
      b.setAttribute("d", `M${f2(x - 12)} ${f2(y - w * .4)} Q ${f2(x - 6)} ${f2(y - w)} ${f2(x)} ${f2(y)} Q ${f2(x + 6)} ${f2(y - w)} ${f2(x + 12)} ${f2(y - w * .4)}`); })); }
  return t => up.forEach(f => f(t));
}

// rolling hills: layers of [y, amplitude, colour]
function bgHills(g, layers, time, seed = 1) {
  const dk = time === "night" ? -.55 : time === "evening" ? -.25 : 0;
  layers.forEach(([y, a, col], i) => {
    let d = `M-200 ${y}`;
    for (let x = -200; x <= 1280; x += 40) d += ` L${x} ${f2(y - a * (Math.sin(x * .004 + seed + i * 1.7) * .6 + Math.sin(x * .011 + i) * .4))}`;
    el("path", { d: d + " L1280 2200 L-200 2200 Z", fill: shade(col, dk) }, g);
  });
}

// storybook tree: trunk + blob canopy that breathes; kind: round | jamun | mango | banyan | palm. Returns {update, branch:[x,y]}
function bgTree(g, x, y, s, kind, time, seed = 0, mir = x > 540) {
  const dk = time === "night" ? -.5 : time === "evening" ? -.2 : 0;
  const tr = el("g", { transform: `translate(${x} ${y}) scale(${mir ? -s : s} ${s})` }, g);
  const bark = shade("#7a5232", dk), leaf = shade(kind === "palm" ? "#3f9a4a" : "#3f8f3a", dk), leaf2 = shade("#5bb04a", dk), leaf3 = shade("#2f7330", dk);
  if (kind === "palm") {
    el("path", { d: "M-18 0 C -10 -200 20 -380 60 -560 L 80 -556 C 44 -380 18 -200 20 0 Z", fill: bark }, tr);
    const crown = el("g", { transform: "translate(70 -560)" }, tr), fr = [];
    for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2;
      fr.push(el("path", { d: `M0 0 Q ${f2(Math.cos(a) * 120)} ${f2(Math.sin(a) * 60 - 80)} ${f2(Math.cos(a) * 230)} ${f2(Math.sin(a) * 90 + 30)}`, stroke: i % 2 ? leaf : leaf2, "stroke-width": 34, fill: "none", "stroke-linecap": "round" }, crown)); }
    return { update: t => crown.setAttribute("transform", `translate(70 -560) rotate(${f2(Math.sin(t * .8 + seed) * 3)})`), branch: [x + (mir ? -70 : 70) * s, y - 560 * s] };
  }
  el("path", { d: "M-40 0 C -24 -150 -46 -260 -14 -420 L 26 -420 C 12 -260 34 -150 50 0 Z", fill: vgrad(shade(bark, .08), shade(bark, -.15)) }, tr);
  // a side branch to sit on
  el("path", { d: "M10 -330 C 80 -350 160 -350 250 -330 L 250 -312 C 160 -330 80 -326 14 -306 Z", fill: bark }, tr);
  if (kind === "banyan") for (let i = 0; i < 7; i++) el("path", { d: `M${-180 + i * 60} -420 C ${-176 + i * 60} -250 ${-186 + i * 60} -120 ${-180 + i * 60} 0`, stroke: shade(bark, .1), "stroke-width": 6, fill: "none", opacity: .8 }, tr);
  const can = el("g", {}, tr), blobs = [];
  const n = kind === "banyan" ? 34 : 26, R = kind === "banyan" ? 260 : 190;
  for (let i = 0; i < n; i++) { const a = rnd(i * 3 + seed) * Math.PI * 2, r = rnd(i * 5 + seed + 1) * R;
    blobs.push(el("ellipse", { cx: f2(Math.cos(a) * r * 1.25), cy: f2(-470 + Math.sin(a) * r * .55), rx: f2(60 + rnd(i + seed) * 50), ry: f2(46 + rnd(i + 9 + seed) * 30),
      fill: [leaf, leaf2, leaf3][i % 3] }, can)); }
  if (kind === "jamun" || kind === "mango") for (let i = 0; i < 16; i++) { const a = rnd(i * 7 + 2) * Math.PI * 2, r = rnd(i * 11 + 3) * R * .9;
    el("circle", { cx: f2(Math.cos(a) * r * 1.2), cy: f2(-450 + Math.sin(a) * r * .5), r: kind === "mango" ? 14 : 10,
      fill: shade(kind === "mango" ? "#f2b632" : "#5b2a7a", dk) }, can); }
  return { update: t => { can.setAttribute("transform", `rotate(${f2(Math.sin(t * .6 + seed) * 1.2)} 0 -300)`);
    blobs.forEach((b, i) => b.setAttribute("transform", `translate(${f2(Math.sin(t * .9 + i * .5) * 4)} ${f2(Math.cos(t * .7 + i) * 2)})`)); },
    branch: [x + (mir ? -170 : 170) * s, y - 336 * s] };
}

function bgGrass(g, y0, y1, time, n = 40, seed = 3) {
  const dk = time === "night" ? -.5 : time === "evening" ? -.2 : 0, tufts = [];
  for (let i = 0; i < n; i++) { const x = rnd(i + seed) * 1200 - 60, y = y0 + rnd(i * 2 + seed) * (y1 - y0), h = 30 + rnd(i + 50) * 50;
    const t_ = el("path", { d: `M${f2(x - 14)} ${f2(y)} Q ${f2(x - 8)} ${f2(y - h * .6)} ${f2(x - 18)} ${f2(y - h)} M${f2(x)} ${f2(y)} Q ${f2(x + 2)} ${f2(y - h * .7)} ${f2(x + 4)} ${f2(y - h * 1.1)} M${f2(x + 14)} ${f2(y)} Q ${f2(x + 10)} ${f2(y - h * .6)} ${f2(x + 22)} ${f2(y - h * .9)}`,
      stroke: shade(i % 2 ? "#4f9a3a" : "#3e7f2f", dk), "stroke-width": 5, fill: "none", "stroke-linecap": "round" }, g);
    tufts.push([t_, x, y]); }
  return t => tufts.forEach(([e, x, y], i) => e.setAttribute("transform", `rotate(${f2(Math.sin(t * 1.3 + i) * 3)} ${f2(x)} ${f2(y)})`));
}

function bgFlowers(g, y0, y1, time, n = 18, seed = 5) {
  const dk = time === "night" ? -.45 : 0, cols = ["#f2c230", "#e85a7a", "#ffffff", "#f08a2a", "#b06ad9"];
  for (let i = 0; i < n; i++) { const x = rnd(i + seed) * 1080, y = y0 + rnd(i * 3 + seed) * (y1 - y0), c = shade(cols[i % cols.length], dk);
    for (let k = 0; k < 5; k++) el("circle", { cx: f2(x + Math.cos(k / 5 * 6.28) * 7), cy: f2(y + Math.sin(k / 5 * 6.28) * 7), r: 6, fill: c }, g);
    el("circle", { cx: f2(x), cy: f2(y), r: 4, fill: shade("#f7e27a", dk) }, g); }
}

function bgWater(g, y0, time, o = {}) {
  const dk = time === "night" ? -.5 : time === "evening" ? -.2 : 0;
  el("rect", { x: -200, y: y0, width: 1480, height: 2200 - y0, fill: vgrad(shade(o.c1 || "#5fb7c9", dk), shade(o.c2 || "#2f7f9a", dk)) }, g);
  if (time !== "day") el("ellipse", { cx: o.sunX ?? 820, cy: y0 + 120, rx: 90, ry: 300, fill: shade(SKY[time].sun, -.1), opacity: .22 }, g);
  const rip = el("g", {}, g), lines = [];
  for (let i = 0; i < 26; i++) lines.push([el("path", { d: "", stroke: "#e9fbff", "stroke-width": 3, fill: "none", opacity: .45, "stroke-linecap": "round" }, rip),
    rnd(i + 70) * 1080, y0 + 40 + rnd(i + 71) * (o.depth || 700), 40 + rnd(i + 72) * 60]);
  const pads = [];
  if (o.pads) for (let i = 0; i < o.pads; i++) { const x = rnd(i + 90) * 1000 + 40, y = y0 + 80 + rnd(i + 91) * (o.depth || 600);
    const p = el("g", {}, g);
    el("path", { d: "M0 0 m-38 0 a38 15 0 1 0 76 0 a38 15 0 1 0 -76 0 M0 0 L 30 -6", fill: shade("#4f9a4a", dk), stroke: shade("#3a7a38", dk), "stroke-width": 2 }, p);
    if (i % 3 === 0) { for (let k = 0; k < 6; k++) el("ellipse", { cx: f2(Math.cos(k) * 9), cy: f2(-14 + Math.sin(k) * 4), rx: 7, ry: 13, fill: shade("#f29ab8", dk), transform: `rotate(${k * 30} 0 -14)` }, p);
      el("circle", { cx: 0, cy: -16, r: 5, fill: shade("#f7d35a", dk) }, p); }
    pads.push([p, x, y]); }
  return t => { lines.forEach(([e, x, y, w], i) => { const xx = (x + t * 14 + i * 3) % 1180 - 50;
      e.setAttribute("d", `M${f2(xx)} ${f2(y)} q ${f2(w / 4)} -6 ${f2(w / 2)} 0 t ${f2(w / 2)} 0`); e.setAttribute("opacity", f2(.25 + .3 * Math.abs(Math.sin(t + i)))); });
    pads.forEach(([p, x, y], i) => p.setAttribute("transform", `translate(${f2(x + Math.sin(t * .5 + i) * 5)} ${f2(y + Math.sin(t * .8 + i) * 2)})`)); };
}

function bgReeds(g, y, time, n = 14, seed = 2) {
  const dk = time === "night" ? -.5 : time === "evening" ? -.2 : 0, rs = [];
  for (let i = 0; i < n; i++) { const x = rnd(i + seed) * 1080, h = 120 + rnd(i + 30) * 160;
    const r = el("g", {}, g);
    el("path", { d: `M0 0 Q 4 ${-h * .5} 0 ${-h}`, stroke: shade("#4c8a3a", dk), "stroke-width": 6, fill: "none" }, r);
    if (i % 2) el("ellipse", { cx: 1, cy: -h + 10, rx: 7, ry: 22, fill: shade("#7a4e2a", dk) }, r);
    rs.push([r, x, y + rnd(i + 8) * 60]); }
  return t => rs.forEach(([r, x, y], i) => r.setAttribute("transform", `translate(${f2(x)} ${f2(y)}) rotate(${f2(Math.sin(t * 1.1 + i) * 3)})`));
}

function bgHut(g, x, y, s, time, wall = "#e8c99a") {
  const dk = time === "night" ? -.5 : time === "evening" ? -.18 : 0, h = el("g", { transform: `translate(${x} ${y}) scale(${s})` }, g);
  el("rect", { x: -150, y: -200, width: 300, height: 200, fill: shade(wall, dk) }, h);
  el("path", { d: "M-150 -40 L150 -40", stroke: shade("#b8865a", dk), "stroke-width": 10 }, h);
  el("path", { d: "M-190 -190 L 0 -330 L 190 -190 Z", fill: shade("#c9a04a", dk) }, h);
  for (let i = 0; i < 9; i++) el("path", { d: `M${-170 + i * 42} -195 L ${-120 + i * 32} -260`, stroke: shade("#a07a32", dk), "stroke-width": 4 }, h);
  el("rect", { x: -40, y: -130, width: 80, height: 130, rx: 40, fill: shade("#5a3a22", dk) }, h);
  const win = el("rect", { x: 70, y: -150, width: 50, height: 50, fill: time === "night" ? "#f4b354" : shade("#6b4a2a", dk) }, h);
  return t => { if (time === "night") win.setAttribute("fill", `rgb(244,${179 + Math.round(noise(t, x) * 6)},84)`); };
}

function bgTint(front, time) {
  const S = SKY[time] || SKY.day;
  if (S.tint) el("rect", { x: -200, y: -200, width: 1480, height: 2400, fill: S.tint[0], opacity: S.tint[1], style: "mix-blend-mode:multiply" }, front);
  if (time === "evening") el("rect", { x: -200, y: -200, width: 1480, height: 2400, fill: rgrad("#ffcf8a", "#ffcf8a", 0), opacity: .35, style: "mix-blend-mode:screen" }, front);
}

function fireflies(g, n, y0, y1) {
  const fl = []; for (let i = 0; i < n; i++) fl.push(el("circle", { r: 4, fill: "#ffe98a", opacity: 0 }, g));
  return t => fl.forEach((c, k) => { const sp = .25 + rnd(k) * .3;
    c.setAttribute("cx", f2(60 + rnd(k + 1) * 960 + Math.sin(t * sp + k) * 60)); c.setAttribute("cy", f2(y0 + rnd(k + 2) * (y1 - y0) + Math.cos(t * sp * 1.3 + k) * 40));
    c.setAttribute("opacity", f2(.2 + .8 * Math.max(0, Math.sin(t * (1.2 + rnd(k)) + k * 2)))); });
}

// ================= sets =================
K.bgs.river = (back, front, o) => {
  const tm = o.time, up = [bgSky(back, tm)];
  bgHills(back, [[1060, 50, "#8cc07a"], [1110, 30, "#6faa5e"]], tm);
  up.push(bgWater(back, 1150, tm, { pads: 7, depth: 700 }));
  // near bank with the tree on the left
  const dk = tm === "night" ? -.5 : tm === "evening" ? -.2 : 0;
  el("path", { d: "M-200 1380 C 0 1340 200 1350 330 1400 C 380 1480 300 1560 -200 1580 Z", fill: shade("#5aa04a", dk) }, back);
  const tree = bgTree(back, 120, 1440, 1.25, o.tree || "jamun", tm, 4); up.push(tree.update);
  up.push(bgReeds(front, 1760, tm, 12, 4));
  if (tm === "night") up.push(fireflies(front, 12, 900, 1500));
  bgTint(front, tm);
  return { ground: 1440, groundX: [40, 330], water: 1500, perches: [tree.branch], update: t => up.forEach(f => f(t)) };
};

K.bgs.forest = (back, front, o) => {
  const tm = o.time, up = [bgSky(back, tm, { birds: false })];
  bgHills(back, [[980, 60, "#4f8f5a"], [1080, 40, "#3e7a48"]], tm, 3);
  for (let i = 0; i < 5; i++) { const tr = bgTree(back, 60 + i * 240 + rnd(i) * 40, 1220, .9, "round", tm, i * 3 + 1); up.push(tr.update); }
  const dk = tm === "night" ? -.5 : tm === "evening" ? -.2 : 0;
  el("path", { d: "M-200 1200 C 300 1160 700 1180 1280 1200 L 1280 2200 L -200 2200 Z", fill: vgrad(shade("#6aae4e", dk), shade("#3f7f34", dk)) }, back);
  el("path", { d: "M380 2200 C 440 1800 500 1500 540 1210 C 600 1500 700 1800 820 2200 Z", fill: shade("#c9a46a", dk), opacity: .75 }, back);
  if (tm === "day") for (let i = 0; i < 4; i++) el("path", { d: `M${200 + i * 220} 0 L ${300 + i * 220} 0 L ${420 + i * 200} 1500 L ${260 + i * 200} 1500 Z`, fill: "#fff6c9", opacity: .1 }, back);
  const big = bgTree(back, 960, 1560, 1.4, "banyan", tm, 9); up.push(big.update);
  bgFlowers(back, 1250, 1700, tm, 16);
  up.push(bgGrass(front, 1650, 1900, tm, 30));
  if (tm === "night") up.push(fireflies(front, 16, 900, 1600));
  bgTint(front, tm);
  return { ground: 1500, water: null, perches: [big.branch], update: t => up.forEach(f => f(t)) };
};

K.bgs.village = (back, front, o) => {
  const tm = o.time, up = [bgSky(back, tm)];
  bgHills(back, [[1020, 40, "#9cc47a"], [1080, 26, "#86b46a"]], tm, 6);
  const dk = tm === "night" ? -.5 : tm === "evening" ? -.2 : 0;
  el("path", { d: "M-200 1120 L 1280 1120 L 1280 2200 L -200 2200 Z", fill: vgrad(shade("#d8b47a", dk), shade("#b08a52", dk)) }, back);
  up.push(bgHut(back, 220, 1240, 1, tm));
  up.push(bgHut(back, 700, 1200, .75, tm, "#e2b98a"));
  const nt = bgTree(back, 960, 1260, 1, "round", tm, 5); up.push(nt.update);
  // well
  const w = el("g", { transform: "translate(470 1270)" }, back);
  el("ellipse", { cx: 0, cy: 0, rx: 80, ry: 22, fill: shade("#6b5a4a", dk) }, w);
  el("path", { d: "M-80 0 L -80 -60 L 80 -60 L 80 0 Z", fill: shade("#a8988a", dk) }, w);
  el("ellipse", { cx: 0, cy: -60, rx: 80, ry: 22, fill: shade("#8a7a6a", dk) }, w);
  el("path", { d: "M-70 -60 L -70 -170 L 70 -170 L 70 -60", stroke: shade("#6b4a2a", dk), "stroke-width": 10, fill: "none" }, w);
  up.push(bgGrass(front, 1780, 1920, tm, 18));
  if (tm === "night") up.push(fireflies(front, 10, 900, 1400));
  bgTint(front, tm);
  return { ground: 1500, water: null, perches: [nt.branch], update: t => up.forEach(f => f(t)) };
};

K.bgs.field = (back, front, o) => {
  const tm = o.time, up = [bgSky(back, tm)];
  bgHills(back, [[1000, 60, "#a2c47e"], [1060, 30, "#8bb86a"]], tm, 2);
  const dk = tm === "night" ? -.5 : tm === "evening" ? -.2 : 0;
  el("path", { d: "M-200 1090 L 1280 1090 L 1280 2200 L -200 2200 Z", fill: shade("#c9b45a", dk) }, back);
  for (let r = 0; r < 9; r++) { const y = 1110 + r * r * 9 + r * 20;
    el("path", { d: `M-200 ${y} L 1280 ${y}`, stroke: shade(r % 2 ? "#e2c860" : "#8aa84a", dk), "stroke-width": 6 + r * 2, opacity: .8 }, back); }
  up.push(bgHut(back, 900, 1150, .5, tm));
  // scarecrow
  const sc = el("g", { transform: "translate(160 1330)" }, back);
  el("path", { d: "M0 0 L 0 -220 M-80 -160 L 80 -160", stroke: shade("#7a5232", dk), "stroke-width": 10 }, sc);
  el("path", { d: "M-60 -170 L 60 -170 L 40 -60 L -40 -60 Z", fill: shade("#d9534a", dk) }, sc);
  el("circle", { cx: 0, cy: -230, r: 34, fill: shade("#e8d6a8", dk) }, sc);
  el("path", { d: "M-50 -250 L 50 -250 L 0 -300 Z", fill: shade("#c9a04a", dk) }, sc);
  const wheat = el("g", {}, front), stalks = [];
  for (let i = 0; i < 36; i++) { const x = i * 32 - 20 + rnd(i) * 14, y = 1800 + rnd(i + 3) * 120;
    const s = el("g", {}, wheat);
    el("path", { d: "M0 0 L 0 -130", stroke: shade("#c9a03a", dk), "stroke-width": 5 }, s);
    el("ellipse", { cx: 0, cy: -140, rx: 8, ry: 26, fill: shade("#e8c050", dk) }, s);
    stalks.push([s, x, y]); }
  up.push(t => stalks.forEach(([s, x, y], i) => s.setAttribute("transform", `translate(${f2(x)} ${f2(y)}) rotate(${f2(Math.sin(t * 1.4 + x * .01) * 5)})`)));
  bgTint(front, tm);
  return { ground: 1520, water: null, perches: [], update: t => up.forEach(f => f(t)) };
};

K.bgs.pond = (back, front, o) => {
  const tm = o.time, up = [bgSky(back, tm)];
  bgHills(back, [[1040, 50, "#86ba72"]], tm, 8);
  const dk = tm === "night" ? -.5 : tm === "evening" ? -.2 : 0;
  el("path", { d: "M-200 1080 L 1280 1080 L 1280 2200 L -200 2200 Z", fill: shade("#6aae4e", dk) }, back);
  const tr = bgTree(back, 900, 1220, .9, "round", tm, 7); up.push(tr.update);
  const pond = el("g", {}, back);
  el("ellipse", { cx: 540, cy: 1330, rx: 620, ry: 180, fill: shade("#4f8f3a", dk) }, pond);
  el("clipPath", { id: "pondclip" + tm }, DEFS).appendChild(el("ellipse", { cx: 540, cy: 1335, rx: 600, ry: 165 }));
  const wg = el("g", { "clip-path": `url(#pondclip${tm})` }, pond);
  up.push(bgWater(wg, 1170, tm, { pads: 6, depth: 300 }));
  bgFlowers(back, 1560, 1800, tm, 14, 9);
  up.push(bgGrass(front, 1760, 1920, tm, 26));
  up.push(bgReeds(back, 1470, tm, 6, 11));
  if (tm === "night") up.push(fireflies(front, 14, 1000, 1500));
  bgTint(front, tm);
  return { ground: 1620, water: 1340, perches: [tr.branch], update: t => up.forEach(f => f(t)) };
};

K.bgs.palace = (back, front, o) => {
  const tm = o.time, up = [];
  const dk = tm === "night" ? -.35 : 0;
  el("rect", { x: -200, y: -200, width: 1480, height: 2400, fill: vgrad(shade("#f3dfb8", dk), shade("#e2c08a", dk)) }, back);
  for (let i = 0; i < 4; i++) { const x = 30 + i * 340;
    el("path", { d: `M${x} 1250 L ${x} 600 Q ${x + 120} 430 ${x + 240} 600 L ${x + 240} 1250 Z`, fill: shade(tm === "night" ? "#1b2a63" : "#9fd0ea", dk) }, back);
    el("path", { d: `M${x} 1250 L ${x} 600 Q ${x + 120} 430 ${x + 240} 600 L ${x + 240} 1250`, fill: "none", stroke: shade("#c9952a", dk), "stroke-width": 18 }, back); }
  for (let i = 0; i < 5; i++) { const x = i * 340 - 70;
    el("rect", { x, y: 420, width: 100, height: 860, fill: vgrad(shade("#fbf1dc", dk), shade("#e2c99a", dk)) }, back);
    el("rect", { x: x - 14, y: 400, width: 128, height: 40, fill: shade("#c9952a", dk) }, back); }
  el("path", { d: "M-200 380 L 1280 380 L 1280 420 L -200 420 Z", fill: shade("#b3262e", dk) }, back);
  el("path", { d: "M-200 1250 L 1280 1250 L 1280 2200 L -200 2200 Z", fill: shade("#c98a5a", dk) }, back);
  el("path", { d: "M300 2200 L 420 1250 L 660 1250 L 780 2200 Z", fill: shade("#b3262e", dk) }, back);
  el("path", { d: "M330 2200 L 440 1250 M750 2200 L 640 1250", stroke: shade("#f2c230", dk), "stroke-width": 8 }, back);
  // throne
  const th = el("g", { transform: "translate(540 1300)" }, back);
  el("path", { d: "M-110 0 L -110 -260 Q 0 -360 110 -260 L 110 0 Z", fill: shade("#f2c230", dk), stroke: shade("#b8862f", dk), "stroke-width": 8 }, th);
  el("rect", { x: -90, y: -90, width: 180, height: 60, rx: 10, fill: shade("#b3262e", dk) }, th);
  // hanging lamps
  const lamps = [];
  for (const x of [200, 880]) { const l = el("g", {}, back);
    el("path", { d: `M0 380 L 0 640`, stroke: shade("#8a6a2a", dk), "stroke-width": 4 }, l);
    el("path", { d: "M-30 640 L 30 640 L 18 690 L -18 690 Z", fill: shade("#c9952a", dk) }, l);
    el("circle", { cx: 0, cy: 700, r: 60, fill: rgrad("#ffd25a", "#ffd25a", 0), opacity: .6 }, l);
    lamps.push([l, x]); }
  up.push(t => lamps.forEach(([l, x], i) => l.setAttribute("transform", `translate(${x} 0) rotate(${f2(Math.sin(t * .8 + i) * 1.5)} 0 380)`)));
  if (tm === "night") el("rect", { x: -200, y: -200, width: 1480, height: 2400, fill: "#3a2a5a", opacity: .25, style: "mix-blend-mode:multiply" }, front);
  return { ground: 1560, water: null, perches: [], update: t => up.forEach(f => f(t)) };
};

// ---- the frame story: Dadi and Chintu on the charpai, a winter night (ported from the CPU demo scene) ----
const COURTYARD_DEFS = `
<linearGradient id="cyWall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5a3d3a"/><stop offset="1" stop-color="#3b2729"/></linearGradient>
<linearGradient id="cyGround" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4a3330"/><stop offset="1" stop-color="#2a1c1f"/></linearGradient>
<radialGradient id="cyLamp" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(205 1468) scale(760)">
  <stop offset="0" stop-color="#ffcf7a" stop-opacity=".85"/><stop offset=".35" stop-color="#ff9e3d" stop-opacity=".35"/><stop offset="1" stop-color="#ff7a1a" stop-opacity="0"/></radialGradient>
<radialGradient id="cyFlame" cx=".5" cy=".7" r=".6"><stop offset="0" stop-color="#fffbe0"/><stop offset=".45" stop-color="#ffd25a"/><stop offset="1" stop-color="#ff8a1f" stop-opacity="0"/></radialGradient>
<linearGradient id="cySkin" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d29a6f"/><stop offset="1" stop-color="#b97d55"/></linearGradient>
<linearGradient id="cySkinKid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d9a47a"/><stop offset="1" stop-color="#c08560"/></linearGradient>
<linearGradient id="cySaree" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6f1e6"/><stop offset="1" stop-color="#d9cfbd"/></linearGradient>
<linearGradient id="cyShawl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8f2a2f"/><stop offset="1" stop-color="#5e1a22"/></linearGradient>
<linearGradient id="cyHair" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#eceef2"/><stop offset="1" stop-color="#b9bcc6"/></linearGradient>
<pattern id="cyQuilt" width="90" height="90" patternUnits="userSpaceOnUse"><rect width="90" height="90" fill="#b8323a"/><rect width="45" height="45" fill="#d98a2b"/><rect x="45" y="45" width="45" height="45" fill="#2f6f73"/>
  <circle cx="22.5" cy="22.5" r="9" fill="#f3d9a4"/><circle cx="67.5" cy="67.5" r="9" fill="#f3d9a4"/><path d="M45 0v90M0 45h90" stroke="#5b1a1e" stroke-width="3" stroke-dasharray="6 5"/></pattern>
<pattern id="cyWeave" width="22" height="22" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="22" height="22" fill="#c9a46a"/><path d="M0 11h22M11 0v22" stroke="#8a6a3b" stroke-width="5"/></pattern>
<pattern id="cyStripes" width="34" height="34" patternUnits="userSpaceOnUse"><rect width="34" height="34" fill="#c4373a"/><rect y="17" width="34" height="17" fill="#f2e6cf"/></pattern>
<radialGradient id="cyCheek"><stop offset="0" stop-color="#e07a6a" stop-opacity=".45"/><stop offset="1" stop-color="#e07a6a" stop-opacity="0"/></radialGradient>
<linearGradient id="cyCool" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#3b4a8c" stop-opacity=".55"/></linearGradient>`;

const COURTYARD_SET = `
<path d="M0 980 L520 980 L520 1340 L0 1340 Z" fill="url(#cyWall)"/><path d="M0 960 L540 960 L520 990 L0 990 Z" fill="#2e1d20"/>
<rect x="300" y="1050" width="130" height="150" rx="6" fill="#2b1a1c"/><rect data-k="win" x="310" y="1060" width="110" height="130" fill="#f4b354"/>
<path d="M365 1060v130M310 1125h110" stroke="#2b1a1c" stroke-width="8"/>
<path d="M-200 1300 Q540 1260 1280 1300 L1280 2200 L-200 2200 Z" fill="url(#cyGround)"/>
<ellipse cx="545" cy="1700" rx="430" ry="34" fill="#120b0e" opacity=".55"/>
<path d="M150 1640 L190 1460 L210 1460 L175 1660 Z" fill="#6b4423"/><path d="M900 1650 L880 1470 L900 1470 L925 1660 Z" fill="#6b4423"/>
<path d="M190 1455 L895 1465 L930 1585 L160 1590 Z" fill="url(#cyWeave)"/>
<path d="M190 1455 L895 1465 L930 1585 L160 1590 Z" fill="none" stroke="#5a3a1c" stroke-width="14" stroke-linejoin="round"/>
<path d="M160 1590 L175 1700 L195 1700 L188 1592 Z M930 1585 L915 1705 L935 1705 L948 1585 Z" fill="#5a3a1c"/>
<path d="M480 1300 C 560 1250 700 1235 790 1262 L 795 1300 C 700 1280 590 1290 500 1340 Z" fill="url(#cyShawl)"/>
<g data-k="chintu" transform="translate(690 1250)">
  <g data-k="cBody"><path d="M-120 210 C-120 60 -40 20 10 20 C 70 20 130 70 140 210 Z" fill="url(#cyStripes)"/></g>
  <g data-k="cHead" transform="translate(0 -30)">
    <ellipse cx="0" cy="0" rx="82" ry="92" fill="url(#cySkinKid)"/>
    <ellipse cx="-78" cy="8" rx="16" ry="22" fill="#c08560"/><ellipse cx="78" cy="8" rx="16" ry="22" fill="#c08560"/>
    <path d="M-86 -20 C-96 -95 -30 -122 10 -118 C 70 -114 104 -70 88 -18 C 70 -48 40 -64 10 -58 C -10 -78 -50 -70 -86 -20 Z" fill="#17120f"/>
    <path d="M-30 -112 l-14 -26 l26 14 M8 -118 l4 -30 l14 26 M40 -110 l22 -20 l-4 28" fill="#17120f"/>
    <ellipse cx="-52" cy="36" rx="20" ry="13" fill="url(#cyCheek)"/><ellipse cx="52" cy="36" rx="20" ry="13" fill="url(#cyCheek)"/>
    <ellipse cx="-30" cy="0" rx="17" ry="21" fill="#fffaf2"/><ellipse cx="30" cy="0" rx="17" ry="21" fill="#fffaf2"/>
    <circle data-k="cPupL" cx="-34" cy="-6" r="11" fill="#2a1a10"/><circle data-k="cPupR" cx="26" cy="-6" r="11" fill="#2a1a10"/>
    <circle cx="-24" cy="-10" r="4" fill="#fff"/><circle cx="36" cy="-10" r="4" fill="#fff"/>
    <rect data-k="cLidL" x="-49" y="-23" width="38" height="0" fill="#c98f66"/><rect data-k="cLidR" x="11" y="-23" width="38" height="0" fill="#c98f66"/>
    <path d="M-42 -30 q12 -8 24 -2 M18 -32 q12 -6 24 2" stroke="#17120f" stroke-width="5" fill="none" stroke-linecap="round"/>
    <path d="M-4 18 q6 10 12 0" stroke="#9a5f3e" stroke-width="4" fill="none" stroke-linecap="round"/>
    <path data-k="cMouth" d="M-16 50 q16 14 32 0" stroke="#7a2e26" stroke-width="5" fill="none" stroke-linecap="round"/>
  </g>
</g>
<g data-k="dHandR"><ellipse cx="800" cy="1290" rx="27" ry="21" fill="url(#cySkin)"/><path d="M780 1282 q14 -10 30 -4 M784 1294 q16 -8 32 -2" stroke="#a96f48" stroke-width="3" fill="none" stroke-linecap="round"/></g>
<path d="M470 1380 C 560 1330 760 1330 900 1390 C 930 1470 920 1540 900 1580 L 450 1585 C 430 1520 440 1440 470 1380 Z" fill="url(#cyQuilt)"/>
<path d="M470 1380 C 560 1330 760 1330 900 1390" stroke="#5b1a1e" stroke-width="10" fill="none"/>
<g data-k="dadi" transform="translate(400 1180)">
  <g data-k="dBody">
    <path d="M-150 400 C-170 250 -130 90 -60 50 C -20 30 40 30 80 50 C 150 90 180 250 170 400 Z" fill="url(#cySaree)"/>
    <path d="M-150 400 C-160 330 -150 280 -140 250" stroke="#8f2a2f" stroke-width="14" fill="none"/>
    <path d="M-120 70 C-60 40 60 40 120 70 C 150 160 150 260 130 330 C 60 280 -20 260 -90 300 C -130 230 -140 140 -120 70 Z" fill="url(#cyShawl)"/>
    <path d="M-90 300 C -20 260 60 280 130 330" stroke="#c9a24a" stroke-width="6" fill="none" stroke-dasharray="3 9"/>
    <g data-k="dArmL" transform="translate(-95 120)">
      <path d="M0 0 C -20 70 -10 140 40 180 L 70 165 C 30 130 20 70 25 10 Z" fill="url(#cyShawl)"/>
      <g data-k="dHandL" transform="translate(60 178)">
        <rect x="-26" y="-6" width="16" height="22" rx="7" fill="#d6a93a"/>
        <path d="M-12 -14 C -14 -30 10 -34 20 -24 C 28 -16 26 4 16 12 C 6 18 -10 14 -12 2 Z" fill="url(#cySkin)"/>
        <rect x="6" y="-58" width="12" height="38" rx="6" fill="url(#cySkin)"/>
      </g>
    </g>
  </g>
  <g data-k="dHead" transform="translate(0 -40)">
    <ellipse cx="-80" cy="-10" rx="46" ry="40" fill="url(#cyHair)"/>
    <ellipse cx="0" cy="0" rx="92" ry="104" fill="url(#cySkin)"/>
    <path d="M-92 -14 C -96 -92 -40 -128 4 -126 C 60 -124 98 -88 94 -16 C 80 -58 50 -82 0 -84 C -46 -84 -78 -60 -92 -14 Z" fill="url(#cyHair)"/>
    <path d="M0 -122 L0 -84" stroke="#a9acb6" stroke-width="3"/>
    <ellipse cx="-90" cy="12" rx="14" ry="22" fill="#b97d55"/><ellipse cx="90" cy="12" rx="14" ry="22" fill="#b97d55"/>
    <circle cx="-90" cy="34" r="6" fill="#d6a93a"/><circle cx="90" cy="34" r="6" fill="#d6a93a"/>
    <circle cx="0" cy="-44" r="7" fill="#b3262e"/>
    <ellipse cx="-50" cy="44" rx="22" ry="14" fill="url(#cyCheek)"/><ellipse cx="50" cy="44" rx="22" ry="14" fill="url(#cyCheek)"/>
    <ellipse cx="-34" cy="0" rx="16" ry="12" fill="#fbf6ec"/><ellipse cx="34" cy="0" rx="16" ry="12" fill="#fbf6ec"/>
    <circle data-k="dPupL" cx="-31" cy="1" r="8" fill="#2a1a10"/><circle data-k="dPupR" cx="37" cy="1" r="8" fill="#2a1a10"/>
    <circle cx="-28" cy="-2" r="2.6" fill="#fff"/><circle cx="40" cy="-2" r="2.6" fill="#fff"/>
    <rect data-k="dLidL" x="-52" y="-14" width="36" height="0" fill="#c48a60"/><rect data-k="dLidR" x="16" y="-14" width="36" height="0" fill="#c48a60"/>
    <path d="M-56 -22 q20 -10 40 -2 M16 -24 q20 -8 40 2" stroke="#cfd1d8" stroke-width="6" fill="none" stroke-linecap="round"/>
    <path d="M-60 12 q-8 6 -14 2 M60 12 q8 6 14 2 M-30 70 q-10 4 -16 -4 M30 70 q10 4 16 -4 M-28 -58 q28 -8 56 0" stroke="#9c6844" stroke-width="2.6" fill="none" stroke-linecap="round" opacity=".7"/>
    <g fill="none" stroke="#c9a23a" stroke-width="4.5"><circle cx="-34" cy="0" r="27"/><circle cx="34" cy="0" r="27"/><path d="M-7 -2 q7 -6 14 0 M-61 -4 L-88 -10 M61 -4 L88 -10"/></g>
    <circle cx="-42" cy="-10" r="7" fill="#fff" opacity=".25"/><circle cx="26" cy="-10" r="7" fill="#fff" opacity=".25"/>
    <path d="M-2 10 q-8 24 -2 32 q8 4 14 -2" stroke="#9c6844" stroke-width="4" fill="none" stroke-linecap="round"/>
    <g transform="translate(0 74)">
      <path data-k="dMouthIn" d="" fill="#5a1c1c"/><path data-k="dTeeth" d="" fill="#f3ece0"/>
      <path data-k="dLips" d="" fill="none" stroke="#8c3a32" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
  </g>
</g>
<g data-k="lantern" transform="translate(205 1500)">
  <path d="M-60 120 L-50 20 L50 20 L60 120 Z" fill="#5a3a1c"/><rect x="-66" y="10" width="132" height="18" rx="4" fill="#6b4423"/>
  <g transform="translate(0 -60)">
    <path d="M-28 -60 q28 -40 56 0" stroke="#b8862f" stroke-width="5" fill="none"/><rect x="-34" y="-58" width="68" height="12" rx="4" fill="#b8862f"/>
    <ellipse cx="0" cy="-2" rx="34" ry="46" fill="#ffe6a8" opacity=".38"/><ellipse data-k="flame" cx="0" cy="0" rx="12" ry="24" fill="url(#cyFlame)"/>
    <path d="M-34 -48 L-34 44 M34 -48 L34 44" stroke="#b8862f" stroke-width="5"/><rect x="-40" y="40" width="80" height="20" rx="5" fill="#b8862f"/>
  </g>
</g>
<rect x="-200" y="-200" width="1480" height="2400" fill="url(#cyCool)" style="mix-blend-mode:multiply"/>
<rect data-k="glow" x="-200" y="-200" width="1480" height="2400" fill="url(#cyLamp)" style="mix-blend-mode:screen"/>`;

function dadiMouth(Q, open) {
  const w = 1 + open * .1, hw = 30 * w, up = 4, dn = 6 + 30 * open;
  if (open < .05) { Q.dLips.setAttribute("d", `M${-hw} 0 Q 0 ${9} ${hw} 0`); Q.dMouthIn.setAttribute("d", ""); Q.dTeeth.setAttribute("d", ""); return; }
  Q.dLips.setAttribute("d", `M${-hw} 0 Q 0 ${-up - 3} ${hw} 0 Q 0 ${f2(dn + 6)} ${-hw} 0 Z`);
  Q.dMouthIn.setAttribute("d", `M${-hw + 3} 0 Q 0 ${-up} ${hw - 3} 0 Q 0 ${f2(dn)} ${-hw + 3} 0 Z`);
  Q.dTeeth.setAttribute("d", `M${f2(-hw * .7)} -1 Q 0 ${-up + 1} ${f2(hw * .7)} -1 L ${f2(hw * .62)} ${f2(4 + 4 * open)} Q 0 ${f2(6 + 5 * open)} ${f2(-hw * .62)} ${f2(4 + 4 * open)} Z`);
}

K.bgs.courtyard = (back, front, o) => {
  const up = [bgSky(back, "night", { sunX: 250, sunY: 760, birds: false })];
  const nt = bgTree(back, 860, 1080, 1, "round", "night", 2); up.push(nt.update);
  if (!_grads.cy) { const tmp = document.createElementNS(NS, "svg"); tmp.innerHTML = COURTYARD_DEFS;
    [...tmp.children].forEach(c => DEFS.appendChild(c)); _grads.cy = 1; }
  const set = el("g", {}, back); set.innerHTML = COURTYARD_SET;
  const Q = {}; set.querySelectorAll("[data-k]").forEach(e => Q[e.dataset.k] = e);
  up.push(fireflies(front, 14, 900, 1400));
  const blinkAt = (t, s) => { const p = 3.4 + rnd(s) * 1.6, ph = (t + rnd(s + 5) * 3) % p; return ph < .15 ? Math.sin(ph / .15 * Math.PI) : 0; };
  return { ground: 1500, water: null, perches: [], update: (t, ctx) => {
    up.forEach(f => f(t));
    const fl = noise(t * 2.2, 1);
    Q.flame.setAttribute("ry", f2(24 + fl * 3)); Q.flame.setAttribute("rx", f2(12 - fl * 1.5)); Q.glow.setAttribute("opacity", f2(.9 + fl * .08));
    Q.win.setAttribute("fill", `rgb(244,${179 + Math.round(noise(t, 4) * 6)},84)`);
    const talk = ctx ? ctx.talk("dadi") : 0, gest = ctx ? ctx.level("dadi") : 0;
    Q.dBody.setAttribute("transform", `translate(0 ${f2(Math.sin(t * 1.6) * 2)})`);
    Q.dHead.setAttribute("transform", `translate(${f2(Math.sin(t * .8) * 2)} ${f2(-40 + Math.sin(t * 1.6) * 2)}) rotate(${f2(Math.sin(t * 1.1) * 2.2 + gest * Math.sin(t * 3.4) * 1.8)})`);
    Q.dArmL.setAttribute("transform", `translate(-95 120) rotate(${f2(-18 * gest + Math.sin(t * 2.6) * 3 * gest)})`);
    Q.dHandL.setAttribute("transform", `translate(60 178) rotate(${f2(-20 * gest)})`);
    const bl = blinkAt(t, 3); Q.dLidL.setAttribute("height", f2(26 * bl)); Q.dLidR.setAttribute("height", f2(26 * bl));
    const lk = ctx ? ctx.flag("dadi", "look") : 0;
    Q.dPupL.setAttribute("cx", f2(-31 + 5 * lk)); Q.dPupR.setAttribute("cx", f2(37 + 5 * lk));
    dadiMouth(Q, talk);
    // Chintu: listens, nods, gasps, falls asleep
    const sleep = ctx ? ctx.flag("chintu", "sleep") : 0, nodK = ctx ? ctx.flag("chintu", "nod") : 0, wow = ctx ? ctx.flag("chintu", "wow") : 0;
    const nod = nodK > 0 && nodK < 1 ? Math.sin(nodK * Math.PI * 2) * 7 * (1 - nodK) : 0;
    Q.cBody.setAttribute("transform", `translate(0 ${f2(Math.sin(t * 1.9 + 1) * 2)})`);
    Q.cHead.setAttribute("transform", `translate(${f2(-6 + Math.sin(t * .9) * 3)} ${f2(-30 + Math.sin(t * 1.9 + 1) * 2 + nod * .6 + sleep * 10)}) rotate(${f2(-9 + Math.sin(t * .7) * 2.5 * (1 - sleep) + nod - sleep * 10)})`);
    Q.dHandR.setAttribute("transform", `translate(0 ${f2(Math.max(0, Math.sin(t * 2.4)) * 3 * sleep)})`);
    const cb = Math.max(blinkAt(t, 11), sleep); Q.cLidL.setAttribute("height", f2(44 * cb)); Q.cLidR.setAttribute("height", f2(44 * cb));
    const sm = sleep > .5 ? 4 : wow > 0 && wow < 1 ? -1 : 14;
    Q.cMouth.setAttribute("d", wow > 0 && wow < 1 ? "M-10 50 a10 12 0 1 0 20 0 a10 12 0 1 0 -20 0" : `M-16 50 q16 ${sm} 32 0`);
  } };
};

K.BGS = {
  river: "a river with a big fruit tree on the near bank (left); water characters swim in the river; one branch perch",
  forest: "a deep green forest clearing with a big banyan tree (right); one branch perch",
  village: "an Indian village: mud huts, a well, a neem tree (right), dusty ground; one branch perch",
  field: "a farmer's wheat field with a scarecrow and a far hut",
  pond: "a lotus pond in a meadow with a tree (right); water characters swim in the pond; one branch perch",
  palace: "a king's royal hall: arches, pillars, red carpet, golden throne",
};
