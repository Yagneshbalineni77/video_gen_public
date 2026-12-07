// Dextora Board geometry helpers (load after engine.js). Points are [x, y] arrays in stage px (y grows downward).
// The maths of a construction (a square built outward on a side, a label pushed off a side, a right-angle mark)
// is computed here, so a lesson only says WHAT to draw — hand-computed vertices were the main source of wrong figures.
'use strict';
const gAdd = (a, b) => [a[0] + b[0], a[1] + b[1]];
const gSub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const gMul = (a, k) => [a[0] * k, a[1] * k];
const gLen = a => Math.hypot(a[0], a[1]);
const gUnit = a => { const l = gLen(a) || 1; return [a[0] / l, a[1] / l]; };
const gMid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
const gDist = (a, b) => gLen(gSub(a, b));
const gCentroid = pts => [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
const gLerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
// Rotate point p about centre c by deg (clockwise on screen).
function gRot(p, c, deg) {
  const r = deg * Math.PI / 180, d = gSub(p, c);
  return [c[0] + d[0] * Math.cos(r) - d[1] * Math.sin(r), c[1] + d[0] * Math.sin(r) + d[1] * Math.cos(r)];
}
// Unit normal of segment AB pointing AWAY from point `away` (e.g. the triangle's third vertex or its centroid).
function gNormalAway(A, B, away) {
  const d = gUnit(gSub(B, A)); let n = [-d[1], d[0]];
  if ((away[0] - A[0]) * n[0] + (away[1] - A[1]) * n[1] > 0) n = [-n[0], -n[1]];
  return n;
}
// The 4 corners [A, B, B', A'] of the square built on AB, on the side away from `away`.
function gSquareOn(A, B, away) {
  const n = gMul(gNormalAway(A, B, away), gDist(A, B));
  return [A, B, gAdd(B, n), gAdd(A, n)];
}
const gPathD = (pts, closed = true) => 'M' + pts.map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join('L') + (closed ? 'Z' : '');
// A polygon (closed path). attrs: SVG attributes (fill, stroke, 'stroke-width'); o: engine state, e.g. {o: 0} or {d: 0}.
function gPoly(p, pts, attrs = {}, o = {}) {
  const e = path(p, gPathD(pts), { stroke: COL.chalk, 'stroke-width': 3, fill: 'none', ...attrs }, o);
  e._pts = pts; return e;
}
function gSeg(p, A, B, attrs = {}, o = {}) {
  return path(p, gPathD([A, B], false), { stroke: COL.chalk, 'stroke-width': 3, ...attrs }, o);
}
// Text label at the middle of side AB, pushed away from `away` until its whole box clears the line by `gap` px
// (a fixed offset let wide labels like "a = 3" sit on a vertical side).
function gLabelSide(p, str, A, B, away, { size = 42, fill = COL.chalk, gap = 18, math = false, o = 0 } = {}) {
  const n = gNormalAway(A, B, away), mid = gMid(A, B);
  const e = math ? M(p, [str], { x: 0, y: 0, size, fill, anchor: 'middle', o })
                 : T(p, str, { x: 0, y: 0, size, fill, anchor: 'middle', o });
  let w = size * .6 * String(str).length, h = size;
  try { const b = e.getBBox(); if (b.width) { w = b.width; h = b.height; } } catch {}
  const off = gap + Math.abs(n[0]) * w / 2 + Math.abs(n[1]) * h / 2;
  const at = gAdd(mid, gMul(n, off));
  put(e, { x: at[0], y: at[1] + size * .35 });
  return e;
}
// Text label centred inside a polygon (e.g. "a²" in the middle of its square).
function gLabelIn(p, str, pts, { size = 44, fill = COL.chalk, math = true, o = 0 } = {}) {
  const c = gCentroid(pts);
  return math ? M(p, [str], { x: c[0], y: c[1] + size * .35, size, fill, anchor: 'middle', o })
              : T(p, str, { x: c[0], y: c[1] + size * .35, size, fill, anchor: 'middle', o });
}
// Right-angle mark at vertex V between rays V→A and V→B.
function gRightAngle(p, V, A, B, { size = 26, stroke = COL.chalk, o = 0 } = {}) {
  const u = gMul(gUnit(gSub(A, V)), size), w = gMul(gUnit(gSub(B, V)), size);
  return path(p, gPathD([gAdd(V, u), gAdd(gAdd(V, u), w), gAdd(V, w)], false), { stroke, 'stroke-width': 2.5, fill: 'none' }, { o });
}
// Arc marking the angle at V from ray V→A to ray V→B (the smaller angle), radius r; optional label outside the arc.
function gAngle(p, V, A, B, { r = 50, stroke = COL.task, label = '', size = 32, o = 0 } = {}) {
  const a1 = Math.atan2(A[1] - V[1], A[0] - V[0]), a2 = Math.atan2(B[1] - V[1], B[0] - V[0]);
  let d = a2 - a1; while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI;
  const P1 = [V[0] + r * Math.cos(a1), V[1] + r * Math.sin(a1)], P2 = [V[0] + r * Math.cos(a1 + d), V[1] + r * Math.sin(a1 + d)];
  const g = G(p, { o });
  path(g, `M${P1[0].toFixed(1)} ${P1[1].toFixed(1)}A${r} ${r} 0 0 ${d > 0 ? 1 : 0} ${P2[0].toFixed(1)} ${P2[1].toFixed(1)}`,
       { stroke, 'stroke-width': 3, fill: 'none' });
  if (label) {
    const m = a1 + d / 2, L = [V[0] + (r + size * .9) * Math.cos(m), V[1] + (r + size * .9) * Math.sin(m)];
    M(g, [label], { x: L[0], y: L[1] + size * .35, size, fill: stroke, anchor: 'middle' });
  }
  return g;
}
// Move a drawn polygon so its vertices go from its own points to `to` (same count) — a rigid slide/turn for
// rearrangement proofs. Implemented as a live redraw on the beat clock.
function gMorph(e, to, t0, dur = 1, ease = io) {
  const from = e._pts;
  prog(q => { const pts = from.map((p, i) => gLerp(p, to[i], q)); e.setAttribute('d', gPathD(pts)); if (q === 1) e._pts = to; }, t0, dur, ease);
}
// Fit a figure of world size (w, h) into the box [x, y, w, h] on stage: returns f(point) → stage point.
function gFit(box, w, h, pad = 0) {
  const k = Math.min((box[2] - 2 * pad) / w, (box[3] - 2 * pad) / h);
  const ox = box[0] + (box[2] - w * k) / 2, oy = box[1] + (box[3] - h * k) / 2;
  return ([x, y]) => [ox + x * k, oy + y * k];
}
