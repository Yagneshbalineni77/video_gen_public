// Dextora Board layout layer (load after engine.js, figures.js, geo.js). Layout by construction: a lesson picks
// a region and hands it content; the component sizes and places it, so text cannot overlap, leave the frame or
// end up too small. Hand-placed formula lines and hand-scaled sprites were most of the defects the gates found.
'use strict';
// Regions [x, y, w, h] inside the safe area (x 80..1520, y 150..760; captions live below 780, the brand top-right).
const R_FULL = [80, 170, 1440, 590];
const R_FIG = [80, 170, 840, 590];          // a figure on the left …
const R_SIDE = [960, 170, 560, 590];        // … its working / formulas on the right
const R_TOP = [80, 170, 1440, 300];         // a wide figure on top …
const R_BOTTOM = [80, 490, 1440, 270];      // … its working underneath
const dBox = (r, pad = 0) => [r[0] + pad, r[1] + pad, r[2] - 2 * pad, r[3] - 2 * pad];

// Beat title, top left, the same place in every beat.
function dTitle(p, str, t0 = .1) {
  const g = G(p, { o: 0 });
  T(g, str, { x: 80, y: 112, size: 46, weight: 600, fill: COL.chalk });
  show(g, t0, .4);
  return g;
}

// Intro card: title, a hook line at its mark, an optional small figure drawn by fig(p, box) under them.
function dTitleCard(p, title, hook, tHook, fig) {
  const g = G(p, { o: 0, y: 20 });
  const lines = String(title).split('\n');
  lines.forEach((s, i) => T(g, s, { x: 800, y: 300 + i * 90, size: 80, weight: 600, anchor: 'middle' }));
  tw(g, { o: 1, y: 0 }, .2, 1, out);
  if (hook) {
    const h = T(p, hook, { x: 800, y: 330 + lines.length * 90, size: 40, fill: COL.task, anchor: 'middle', o: 0 });
    show(h, tHook ?? 1.2);
  }
  if (fig) fig(p, [500, 360 + lines.length * 90, 600, 760 - (360 + lines.length * 90)]);
  return g;
}

// Measure an element's box (works while it is still transparent).
const dBB = e => { try { return e.getBBox(); } catch { return { x: 0, y: 0, width: 0, height: 0 }; } };

// A column of steps (working, formulas, notes) that fits its region: every line is shown at its time, all lines
// share one size, shrunk until the whole column fits. items: [{ math: [parts] | text: '...', t: time,
// fill?, size?, gap? }]. Math parts are M() parts: strings, F(n, d), E(x), R(x). align: 'start' | 'middle'.
function dSteps(p, region, items, { size = 60, align = 'start', minSize = 34, lead = 1.55 } = {}) {
  const g = G(p);
  const els = items.map(it => {
    const e = it.math ? M(g, [].concat(it.math), { x: 0, y: 0, size: it.size || size, fill: it.fill || COL.chalk, anchor: 'start', o: 0 })
                      : T(g, it.text, { x: 0, y: 0, size: (it.size || size) * .72, fill: it.fill || COL.dim, weight: it.weight || 500, anchor: 'start', o: 0 });
    return e;
  });
  const w = Math.max(1, ...els.map(e => dBB(e).width));
  const hs = items.map((it, i) => (it.math ? (it.size || size) : (it.size || size) * .72) * lead + (it.gap || 0));
  const H = hs.reduce((a, b) => a + b, 0);
  const k = Math.max(minSize / size, Math.min(1, region[2] / w, region[3] / H));
  let y = region[1] + (region[3] - H * k) / 2;
  els.forEach((e, i) => {
    const bw = dBB(e).width * k;
    const x = align === 'middle' ? region[0] + (region[2] - bw) / 2 : region[0];
    y += hs[i] * k;
    put(e, { x, y: y - hs[i] * k * .32, s: k });
    show(e, items[i].t ?? .3, .45);
  });
  g._k = k;
  return g;
}

// A figure in a region: fit(point) maps figure coordinates (any units, y down) into the region; k is the scale.
// Draw with geo.js helpers on the mapped points. Example: const f = dFit(R_FIG, 10, 8); gPoly(p, [f([0,0]), f([6,0]), f([6,8])]).
function dFit(region, w, h, pad = 70) {          // pad leaves room for side labels
  const k = Math.min((region[2] - 2 * pad) / w, (region[3] - 2 * pad) / h);
  const ox = region[0] + (region[2] - w * k) / 2, oy = region[1] + (region[3] - h * k) / 2;
  const f = ([x, y]) => [ox + x * k, oy + y * k];
  f.k = k; f.box = [ox, oy, w * k, h * k];
  return f;
}

// A label that stays readable over lines: text on a soft board-coloured pad.
function dLabel(p, str, x, y, t0, { size = 34, fill = COL.chalk, anchor = 'middle', math = false, weight = 600 } = {}) {
  const g = G(p, { o: 0 });
  const e = math ? M(g, [].concat(str), { x, y, size, fill, anchor }) : T(g, str, { x, y, size, fill, anchor, weight });
  const b = dBB(e);
  if (b.width) g.insertBefore(mk('rect', { x: b.x - 10, y: b.y - 4, width: b.width + 20, height: b.height + 8, rx: 10, fill: COL.board, opacity: .85 }, g), e);
  show(g, t0, .4);
  return g;
}

// A sprite scaled to a height in px, standing on a ground line (figures.js names: car, truck, you, friend, runner,
// tree, house, lamp, ...). Returns the sprite group; move it with tw(e, {x}, t0, dur).
function dSprite(p, name, { x = 800, ground = 640, h = 160, o = 1 } = {}) {
  const [, sh] = PH_SPR[name] || [10, 10];
  return phSprite(p, name, { x, y: ground, s: h / (sh * PX), o });
}

// "Pause and think": a tag and a ring that empties over the silent seconds at the end of the check beat.
function dCountdown(p, D, { x = 1400, y = 640, secs = 4 } = {}) {
  const g = G(p, { x, y, o: 0 });
  mk('circle', { r: 46, fill: 'none', stroke: COL.faint, 'stroke-width': 8 }, g);
  const arc = mk('circle', { r: 46, fill: 'none', stroke: COL.task, 'stroke-width': 8, 'stroke-linecap': 'round',
    transform: 'rotate(-90)', pathLength: 1, 'stroke-dasharray': '1 1', 'stroke-dashoffset': 0 }, g);
  T(g, 'Pause and think', { x: 0, y: 92, size: 30, fill: COL.task, anchor: 'middle', weight: 600 });
  show(g, Math.max(.2, D - secs - .6), .4);
  prog(q => arc.setAttribute('stroke-dashoffset', q), D - secs, secs, lin);
  return g;
}

// Numbered takeaways, each appearing at its time. items: [{ text, t, math? }].
function dTakeaways(p, items, region = R_FULL) {
  const n = items.length, step = Math.min(150, region[3] / n);
  items.forEach((it, i) => {
    const y = region[1] + step * (i + .5) + 12, g = G(p, { x: -16, o: 0 });
    mk('circle', { cx: region[0] + 34, cy: y - 14, r: 30, fill: COL.task }, g);
    T(g, String(i + 1), { x: region[0] + 34, y: y - 2, size: 34, fill: COL.board, weight: 700, anchor: 'middle' });
    if (it.math) M(g, [].concat(it.math), { x: region[0] + 90, y, size: 52, fill: COL.chalk, anchor: 'start' });
    else T(g, it.text, { x: region[0] + 90, y, size: 40, weight: 500 });
    tw(g, { o: 1, x: 0 }, it.t ?? .3 + i, .6);
  });
}
