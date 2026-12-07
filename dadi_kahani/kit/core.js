// Dadi ki Kahani kit — core: helpers + the character base class every rig shares.
// Everything is deterministic in t (no timers), so frames can be rendered in any order at any fps.
"use strict";
const NS = "http://www.w3.org/2000/svg";
const K = { chars: {}, bgs: {}, props: {} };
const cl = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const lerp = (a, b, k) => a + (b - a) * k;
const ease = x => { x = cl(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const eout = x => { x = cl(x); return 1 - Math.pow(1 - x, 3); };
const back = x => { x = cl(x); const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
const bump = x => (x <= 0 || x >= 1) ? 0 : Math.sin(x * Math.PI);
function rnd(i) { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); }
function noise(t, k) { return Math.sin(t * 1.7 + k) * .5 + Math.sin(t * 3.1 + k * 2.3) * .3 + Math.sin(t * 7.3 + k * .7) * .2; }
function el(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
function f2(v) { return (+v).toFixed(2); }

// colour helpers
function hex2rgb(h) { h = h.replace("#", ""); if (h.length === 3) h = h.split("").map(c => c + c).join("");
  return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)); }
function rgb2hex(r) { return "#" + r.map(v => Math.round(cl(v, 0, 255)).toString(16).padStart(2, "0")).join(""); }
function shade(h, k) { const c = hex2rgb(h); return rgb2hex(k < 0 ? c.map(v => v * (1 + k)) : c.map(v => v + (255 - v) * k)); }

// gradients live in one <defs>; ids are cached by colour pair
let DEFS = null; const _grads = {};
function vgrad(c1, c2) {
  const id = "g" + (c1 + c2).replace(/#/g, "");
  if (!_grads[id]) {
    const g = el("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 }, DEFS);
    el("stop", { offset: 0, "stop-color": c1 }, g); el("stop", { offset: 1, "stop-color": c2 }, g);
    _grads[id] = 1;
  }
  return `url(#${id})`;
}
function rgrad(c1, c2, op2 = 0) {
  const id = "r" + (c1 + c2 + op2).replace(/[#.]/g, "");
  if (!_grads[id]) {
    const g = el("radialGradient", { id }, DEFS);
    el("stop", { offset: 0, "stop-color": c1 }, g); el("stop", { offset: 1, "stop-color": c2, "stop-opacity": op2 }, g);
    _grads[id] = 1;
  }
  return `url(#${id})`;
}

// ---- mouth: one shape family for every face. open 0..1, mood: happy|sad|angry|scared|surprised|sly|sleepy|neutral
function mouthPath(open, mood, w = 18) {
  const smile = { happy: 7, sly: 4, neutral: 2, sad: -6, angry: -4, scared: -3, surprised: 0, sleepy: 1 }[mood] ?? 2;
  if (open < .06) {
    if (mood === "surprised" || mood === "scared") return { lips: `M${-w * .35} 0 a${w * .35} ${w * .3} 0 1 0 ${w * .7} 0 a${w * .35} ${w * .3} 0 1 0 ${-w * .7} 0`, inner: "" };
    return { lips: `M${-w} ${-smile * .3} Q 0 ${smile} ${w} ${-smile * .3}`, inner: "" };
  }
  const dn = 4 + open * 22, up = Math.max(-2, smile * .4) * (1 - open * .5), hw = w * (1 - open * .15);
  const d = `M${-hw} ${-smile * .3} Q 0 ${-up} ${hw} ${-smile * .3} Q 0 ${dn + smile * .4} ${-hw} ${-smile * .3} Z`;
  return { lips: d, inner: d };
}
const BROWS = { happy: [0, -2], neutral: [0, 0], sad: [10, 2], angry: [-14, 4], scared: [12, -6], surprised: [0, -10],
                sly: [-6, 2], sleepy: [4, 3] };

// ---- the character base: builders fill this.parts; update() runs the shared acting
class Char {
  constructor(id, spec) {
    this.id = id; this.spec = spec || {};
    this.g = el("g", { "data-char": id });
    this.flip = el("g", {}, this.g);            // facing (mirror) lives here
    this.rig = el("g", {}, this.flip);          // body bob / squash / tilt
    this.parts = {};
    this.seed = (id.length * 7 + id.charCodeAt(0)) % 13;
    this.headY = -230;                           // where bubbles / tears / zzz go (local units)
    this.hand = [60, -110];                      // where held props sit
  }
  // shared per-frame acting; builders may extend with this.extra(t, st)
  update(t, st) {
    const P = this.parts, s = st.scale || 1;
    const walk = st.walk || 0, ph = st.walkPh || 0;
    const bob = Math.sin(t * 2.1 + this.seed) * 2.2 + (walk ? -Math.abs(Math.sin(ph * Math.PI)) * 10 * walk : 0);
    const jy = st.jumpY || 0;
    this.g.setAttribute("transform", `translate(${f2(st.x)} ${f2(st.y + jy)}) scale(${f2(s)})`);
    this.g.setAttribute("opacity", f2(st.alpha ?? 1));
    this.flip.setAttribute("transform", `scale(${st.face < 0 ? -1 : 1} 1)`);
    const sq = st.squash || 0;
    this.rig.setAttribute("transform", `translate(0 ${f2(bob)}) rotate(${f2(st.tilt || 0)}) scale(${f2(1 + sq * .08)} ${f2(1 - sq * .1)})`);
    // legs
    if (P.legs) P.legs.forEach((lg, i) => lg.setAttribute("transform",
      `rotate(${f2(walk ? Math.sin(ph * Math.PI * 2 + i * Math.PI) * 24 * walk : 0)} ${lg.dataset.px} ${lg.dataset.py})`));
    // arms: idle sway, walk swing, gestures (st.armL / st.armR in degrees override)
    if (P.arms) P.arms.forEach((a, i) => {
      let r = Math.sin(t * 1.3 + i + this.seed) * 3;
      if (walk) r += Math.sin(ph * Math.PI * 2 + (i ? 0 : Math.PI)) * 18 * walk;
      if (st.talk > .05 && i === 1) r += Math.sin(t * 3.3) * 10 * st.talk - 12 * st.talk;
      if (i === 0 && st.armL !== undefined) r = st.armL;
      if (i === 1 && st.armR !== undefined) r = st.armR;
      a.setAttribute("transform", `rotate(${f2(r)} ${a.dataset.px} ${a.dataset.py})`);
    });
    // head: tilt toward talk / mood / nod
    if (P.head) {
      const ht = Math.sin(t * 1.1 + this.seed) * 2 + (st.talk || 0) * Math.sin(t * 3.4) * 3 + (st.nod || 0) * 10 + (st.headTilt || 0);
      P.head.setAttribute("transform", `translate(${P.head.dataset.x} ${f2(+P.head.dataset.y + (st.nod || 0) * 4)}) rotate(${f2(ht)})`);
    }
    // eyes: blink, look, mood
    const blinkP = 3.3 + rnd(this.seed) * 1.7, bph = (t + rnd(this.seed + 5) * 3) % blinkP;
    let lid = bph < .15 ? Math.sin(bph / .15 * Math.PI) : 0;
    if (st.mood === "sleepy" || st.sleep) lid = Math.max(lid, st.sleep ? 1 : .55);
    if (st.mood === "happy" && st.talk < .05) lid = Math.max(lid, .12);
    if (st.mood === "sly" || st.mood === "angry") lid = Math.max(lid, .35);
    if (P.lids) P.lids.forEach(l => l.setAttribute("height", f2(+l.dataset.h * lid)));
    const look = cl(st.look || 0, -1, 1), wide = (st.mood === "surprised" || st.mood === "scared") ? 1.18 : 1;
    if (P.pupils) P.pupils.forEach(p => { p.setAttribute("cx", f2(+p.dataset.cx + look * (+p.dataset.r) * .55));
      p.setAttribute("cy", f2(+p.dataset.cy + (st.lookY || 0) * 3)); p.setAttribute("r", f2(+p.dataset.r * (wide > 1 ? .85 : 1))); });
    if (P.whites) P.whites.forEach(w => { w.setAttribute("ry", f2(+w.dataset.ry * wide)); });
    if (P.brows) { const [rot, dy] = BROWS[st.mood] || BROWS.neutral;
      P.brows.forEach((b, i) => b.setAttribute("transform", `translate(0 ${f2(dy - (st.talk || 0) * 2)}) rotate(${f2(i ? -rot : rot)} ${b.dataset.cx} ${b.dataset.cy})`)); }
    // mouth
    if (P.mouth) { const m = mouthPath(st.talk || 0, st.mood || "neutral", +(P.mouth.dataset.w || 18));
      P.mouth.setAttribute("d", m.lips); if (P.mouthIn) P.mouthIn.setAttribute("d", m.inner); }
    // tail
    if (P.tail && this.tailPath) P.tail.setAttribute("d", this.tailPath(t, st));
    if (P.ears) P.ears.forEach((e, i) => {
      const tw = ((t + this.seed) % 3.7) < .25 ? Math.sin(t * 40) * 6 : 0;
      e.setAttribute("transform", `rotate(${f2((i ? 1 : -1) * (Math.sin(t * .9 + i) * 2 + tw) + (st.mood === "sad" ? (i ? 12 : -12) : 0))} ${e.dataset.px} ${e.dataset.py})`);
    });
    if (P.wings) P.wings.forEach((w, i) => {
      const flap = st.fly ? Math.sin(t * 22) * 50 : Math.sin(t * 2 + i) * 4 + (st.talk || 0) * Math.sin(t * 9) * 8;
      w.setAttribute("transform", `rotate(${f2((i ? 1 : -1) * flap)} ${w.dataset.px} ${w.dataset.py})`);
    });
    if (this.extra) this.extra(t, st);
  }
}

// small reusable face pieces (local coordinates around the head centre)
function eyes(g, P, o) {
  // o: {dx, y, rx, ry, pr, lid, iris}
  P.pupils = []; P.lids = []; P.whites = []; P.brows = [];
  for (const sx of [-1, 1]) {
    const cx = sx * o.dx;
    P.whites.push(el("ellipse", { cx, cy: o.y, rx: o.rx, ry: o.ry, fill: "#fffaf2", "data-ry": o.ry }, g));
    const p = el("circle", { cx: cx + 1, cy: o.y + 1, r: o.pr, fill: o.iris || "#2a1a10", "data-cx": cx + 1, "data-cy": o.y + 1, "data-r": o.pr }, g);
    P.pupils.push(p);
    el("circle", { cx: cx + o.pr * .4, cy: o.y - o.pr * .4, r: o.pr * .35, fill: "#fff" }, g);
    P.lids.push(el("rect", { x: cx - o.rx - 2, y: o.y - o.ry - 2, width: o.rx * 2 + 4, height: 0, "data-h": o.ry * 2 + 4, fill: o.lid }, g));
    if (o.brow) P.brows.push(el("path", { d: `M${cx - o.rx} ${o.y - o.ry - 8} q${o.rx} ${-8} ${o.rx * 2} 0`, stroke: o.brow,
      "stroke-width": 5, fill: "none", "stroke-linecap": "round", "data-cx": cx, "data-cy": o.y - o.ry - 10 }, g));
  }
}
function mouth(g, P, x, y, w, lip = "#6b2a22", inner = "#5a1c1c") {
  const m = el("g", { transform: `translate(${x} ${y})` }, g);
  P.mouthIn = el("path", { d: "", fill: inner }, m);
  P.mouth = el("path", { d: "", fill: "none", stroke: lip, "stroke-width": 4.5, "stroke-linecap": "round", "stroke-linejoin": "round", "data-w": w }, m);
}
function limb(parent, x1, y1, x2, y2, color, width, px, py) {
  const g = el("g", { "data-px": px ?? x1, "data-py": py ?? y1 }, parent);
  el("path", { d: `M${x1} ${y1} L${x2} ${y2}`, stroke: color, "stroke-width": width, "stroke-linecap": "round", fill: "none" }, g);
  return g;
}
