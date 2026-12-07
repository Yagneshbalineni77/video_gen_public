// Dadi ki Kahani kit — the story player. window.STORY (written by dadi_kahani/timeline.py) is fully timed:
//   { fps, dur, brand, title, moral, lines: [{start, end, who, text, kind, env: [mouth 0..1 at fps]}],
//     scenes: [{start, end, bg, time, enter: "glow"|"fade", cast: [{id, type, x, on, perch, face, mood, scale}],
//               beats: [{t, dur, who, do, ...}], cams: [{t, mode: wide|mid|close, focus: [ids]}]}] }
// window.frame(t) draws one frame; deterministic in t, so frames can be rendered in any order by any number of workers.
"use strict";
const XF = .5;                                     // scene crossfade
const OFF_L = -260, OFF_R = 1340;

const ACTS = {                                     // default durations (s)
  enter: 1.6, exit: 1.6, walk: 1.4, run: .8, swim: 1.8, fly: 1.4, leap: .9, jump: .7, hop: 1.2, turn: .25, mood: .2,
  look: .3, nod: .8, shake: 1.2, laugh: 1.6, cry: 2.2, sleep: 1.2, wake: .6, fall: .7, hide: .5, appear: .5,
  emote: 1.6, hold: .2, drop: .2, ride: .01, dismount: .01, grow: .8, shrink: .8, bow: 1.0, dance: 2.4, sit: .4, stand: .4,
  wow: .9, think: 1.8, dive: 1.3, peek: 1.6,
};

let STORYDATA = null, SC = [], OVL = {};

function talkOf(who, t) {
  for (const L of STORYDATA.lines) if (L.who === who && t >= L.start && t < L.end) {
    const i = Math.floor((t - L.start) * STORYDATA.fps); return L.env[i] || 0; }
  return 0;
}
function levelOf(who, t) {                         // 0..1 "is speaking" with soft edges, for gestures
  let v = 0;
  for (const L of STORYDATA.lines) if (L.who === who) v = Math.max(v, cl((t - L.start + .25) / .25) * cl((L.end + .35 - t) / .35));
  return v;
}
function speakerAt(t) { for (const L of STORYDATA.lines) if (t >= L.start - .05 && t < L.end + .2) return L.who; return null; }

function baseY(c, bg) {
  if (c.on === "water" && bg.water) return bg.water - 40;
  if (c.on === "perch" && bg.perches.length) return bg.perches[Math.min(c.perch || 0, bg.perches.length - 1)][1];
  if (c.on === "sky") return c.y ?? 700;
  return bg.ground + (c.dy || 0);
}
function baseX(c, bg) {
  if (c.on === "perch" && bg.perches.length && c.x == null) return bg.perches[Math.min(c.perch || 0, bg.perches.length - 1)][0];
  return c.x ?? 540;
}

// fold every beat of one character up to time t into its state
function charState(sc, id, t, depth = 0) {
  const A = sc.actors[id], c = A.base, bg = sc.bg;
  const st = { x: baseX(c, bg), y: baseY(c, bg), face: c.face || 1, mood: c.mood || "neutral", scale: c.scale || (c.on === "perch" ? .72 : 1),
               alpha: 1, talk: 0, walk: 0, walkPh: 0, look: 0, tilt: 0, jumpY: 0, emotes: [], prop: c.prop || null, sleep: 0 };
  const mine = sc.beats.filter(b => b.who === id);
  if (mine.length && ["enter", "appear", "fly_in"].includes(mine[0].do)) st.alpha = 0;
  for (const b of mine) {
    if (b.t > t) break;
    const d = b.dur || ACTS[b.do] || .8, k = cl((t - b.t) / d), e = ease(k), el_ = t - b.t;
    switch (b.do) {
      case "enter": { const from = b.from === "right" ? OFF_R : OFF_L; const to = b.to ?? st.x;
        st.alpha = 1; st.x = lerp(from, to, k); st.face = to > from ? 1 : -1; st.walk = k < 1 ? 1 : 0; st.walkPh = el_ * 1.8; break; }
      case "exit": { const to = b.to === "left" ? OFF_L : OFF_R, x0 = st.x;
        st.x = lerp(x0, to, k); st.face = to > x0 ? 1 : -1; st.walk = k < 1 ? 1 : 0; st.walkPh = el_ * 1.8; break; }
      case "walk": case "run": case "swim": { const x0 = st.x, to = b.to ?? x0;
        if (Math.abs(to - x0) > 2) st.face = to > x0 ? 1 : -1;
        st.x = lerp(x0, to, b.do === "swim" ? e : k);
        if (b.do !== "swim") { st.walk = k < 1 ? 1 : 0; st.walkPh = el_ * (b.do === "run" ? 3.4 : 1.8); }
        else st.tilt += Math.sin(el_ * 3) * 1.5 * (k < 1 ? 1 : 0);
        if (b.on) st.y = lerp(st.y, baseY({ on: b.on, perch: b.perch, y: b.y }, bg), e);
        break; }
      case "fly": case "fly_in": { const x0 = b.do === "fly_in" ? (b.from === "right" ? OFF_R : OFF_L) : st.x, y0 = b.do === "fly_in" ? 500 : st.y;
        const tx = b.to ?? st.x, ty = b.on ? baseY({ on: b.on, perch: b.perch, y: b.y }, bg) : (b.y ?? y0);
        st.alpha = 1; if (Math.abs(tx - x0) > 2) st.face = tx > x0 ? 1 : -1;
        st.x = lerp(x0, tx, e); st.y = lerp(y0, ty, e) - bump(k) * 120; st.fly = k < 1 ? 1 : 0; break; }
      case "leap": { const x0 = st.x, y0 = st.y, tx = b.to ?? x0, ty = b.on ? baseY({ on: b.on, perch: b.perch, y: b.y }, bg) : y0;
        if (Math.abs(tx - x0) > 2) st.face = tx > x0 ? 1 : -1;
        st.x = lerp(x0, tx, k); st.y = lerp(y0, ty, k) - bump(k) * (b.h || 260); st.squash = k < 1 ? -.4 : 0; st.ride = null; break; }
      case "jump": st.jumpY = -bump(k) * (b.h || 150); st.squash = k > .9 ? .6 : (k < .1 ? .4 : -.3); break;
      case "hop": st.jumpY = -Math.abs(Math.sin(k * Math.PI * 3)) * 50 * (k < 1 ? 1 : 0); break;
      case "turn": st.face = b.face ?? -st.face; break;
      case "mood": st.mood = b.mood; break;
      case "look": st.lookAt = b.at; break;
      case "nod": st.nod = k < 1 ? Math.sin(k * Math.PI * 2) : 0; break;
      case "bow": st.tilt = (st.tilt || 0) + bump(k) * 18; break;
      case "shake": st.tilt += k < 1 ? Math.sin(el_ * 38) * 3 : 0; st.mood = b.mood || "scared"; break;
      case "laugh": st.mood = "happy"; st.jumpY += k < 1 ? -Math.abs(Math.sin(el_ * 11)) * 12 : 0; st.talk = k < 1 ? .5 + .4 * Math.sin(el_ * 18) : 0; break;
      case "cry": st.mood = "sad"; if (k < 1) st.emotes.push(["tears", k]); break;
      case "sleep": st.sleep = e; st.mood = "sleepy"; st.emotes.push(["zzz", el_]); break;
      case "wake": st.sleep = 1 - e; if (k >= 1) { st.sleep = 0; st.mood = "neutral"; st.emotes = st.emotes.filter(m => m[0] !== "zzz"); } break;
      case "fall": st.tilt = lerp(st.tilt, (b.dir || 1) * 80, e); st.y += e * (b.drop || 30); break;
      case "sit": st.squash = .5 * e; break;
      case "stand": st.squash = .5 * (1 - e); st.tilt = lerp(st.tilt, 0, e); break;
      case "hide": st.alpha = 1 - e; break;
      case "appear": st.alpha = e; break;
      case "grow": st.scale *= lerp(1, b.by || 1.5, back(k)); break;
      case "shrink": st.scale *= lerp(1, b.by || .5, e); break;
      case "dance": st.mood = "happy"; if (k < 1) { st.jumpY += -Math.abs(Math.sin(el_ * 6)) * 26; st.tilt += Math.sin(el_ * 6) * 8; } break;
      case "emote": case "think": if (k < 1) st.emotes.push([b.do === "think" ? "think" : (b.emote || "idea"), k]); break;
      case "wow": st.mood = "surprised"; if (k < 1) st.emotes.push(["wow", k]); break;
      case "peek": st.tilt = lerp(st.tilt, 16, ease(cl(k * 3))) * (k < 1 || b.stay ? 1 : 1); st.lookY = 1; st.headTilt = 10;
        if (k >= 1 && !b.stay) { st.tilt = 0; st.lookY = 0; st.headTilt = 0; } break;
      case "dive": { const x0 = st.x, y0 = st.y, tx = b.to ?? x0, ty = (bg.water || y0) + 40;
        if (Math.abs(tx - x0) > 2) st.face = tx > x0 ? 1 : -1;
        st.x = lerp(x0, tx, k); st.y = lerp(y0, ty, k) - bump(cl(k * 1.15)) * 240; st.tilt = lerp(0, 60, k) * st.face;
        st.alpha = 1 - cl((k - .72) / .2);
        if (k > .7 && k < 1) st.splash = [tx, ty - 40, (k - .7) / .3];
        if (k >= 1) st.splashAfter = [tx, ty - 40, el_ - d];
        break; }
      case "hold": st.prop = b.prop; break;
      case "drop": st.prop = null; break;
      case "ride": st.ride = { who: b.on_who, dx: b.dx ?? 0, dy: b.dy ?? -60 }; break;
      case "dismount": st.ride = null; break;
    }
  }
  if (st.ride && depth < 3 && sc.actors[st.ride.who]) {
    const h = charState(sc, st.ride.who, t, depth + 1);
    st.x = h.x + st.ride.dx * h.face; st.y = h.y + st.ride.dy; st.face = h.face;
  }
  st.talk = Math.max(st.talk, talkOf(id, t));
  if (st.talk > .05 && st.mood === "sleepy") st.mood = "neutral";
  return st;
}

function emoteSvg(g, kind, k, x, y, t) {
  const a = f2(cl(k * 6) * cl((1 - k) * 6));
  const G = el("g", { transform: `translate(${f2(x)} ${f2(y - eout(k) * 30)})`, opacity: a }, g);
  const bubble = s => { el("ellipse", { cx: 0, cy: -30, rx: 58, ry: 48, fill: "#ffffff", stroke: "#3a2a1a", "stroke-width": 4 }, G);
    el("circle", { cx: -30, cy: 22, r: 10, fill: "#fff", stroke: "#3a2a1a", "stroke-width": 3 }, G); el("circle", { cx: -44, cy: 42, r: 6, fill: "#fff", stroke: "#3a2a1a", "stroke-width": 3 }, G);
    const tx = el("text", { x: 0, y: -12, "text-anchor": "middle", "font-size": 54, "font-family": "Baloo2", "font-weight": 800, fill: "#3a2a1a" }, G); tx.textContent = s; };
  switch (kind) {
    case "idea": el("circle", { cx: 0, cy: -20, r: 70, fill: "#fff6b0", opacity: .5 }, G); el("circle", { cx: 0, cy: -20, r: 26, fill: "#ffe14a", stroke: "#c99a1a", "stroke-width": 4 }, G);
      el("rect", { x: -11, y: 6, width: 22, height: 14, rx: 3, fill: "#9a9a9a" }, G);
      for (let i = 0; i < 8; i++) { const an = i / 8 * 6.283 + t; el("path", { d: `M${f2(Math.cos(an) * 38)} ${f2(-20 + Math.sin(an) * 38)} L ${f2(Math.cos(an) * 52)} ${f2(-20 + Math.sin(an) * 52)}`, stroke: "#f2b632", "stroke-width": 5, "stroke-linecap": "round" }, G); } break;
    case "heart": for (let i = 0; i < 3; i++) el("path", { d: "M0 8 C -26 -14 -14 -34 0 -20 C 14 -34 26 -14 0 8 Z", fill: "#e8435a", transform: `translate(${(i - 1) * 40} ${f2(-i * 16 - Math.sin(t * 4 + i) * 6)}) scale(${1 - i * .15})` }, G); break;
    case "angry": for (let i = 0; i < 3; i++) el("path", { d: `M${(i - 1) * 30} 0 q -10 -20 0 -40 q 10 -20 0 -40`, stroke: "#9aa0a6", "stroke-width": 8, fill: "none", "stroke-linecap": "round", opacity: .8 }, G);
      el("path", { d: "M50 -40 l 14 -14 m -14 0 l 14 14", stroke: "#d9342f", "stroke-width": 7, "stroke-linecap": "round" }, G); break;
    case "think": bubble("?"); break;
    case "question": bubble("?"); break;
    case "wow": case "surprise": bubble("!"); break;
    case "music": for (let i = 0; i < 2; i++) { const n = el("text", { x: i * 50 - 25, y: -20 - i * 20, "font-size": 60, fill: "#5a3a8a" }, G); n.textContent = "♪"; } break;
    case "sparkle": for (let i = 0; i < 6; i++) { const an = i / 6 * 6.283; el("path", { d: "M0 -14 L 4 -4 L 14 0 L 4 4 L 0 14 L -4 4 L -14 0 L -4 -4 Z", fill: "#ffe14a", transform: `translate(${f2(Math.cos(an + t) * 60)} ${f2(-20 + Math.sin(an + t) * 50)})` }, G); } break;
    case "tears": for (const sx of [-1, 1]) el("path", { d: "M0 0 q -8 14 0 20 q 8 -6 0 -20 Z", fill: "#7ac8f2", transform: `translate(${sx * 22} ${f2(40 + (t * 120 % 60))})` }, G); break;
    case "zzz": for (let i = 0; i < 3; i++) { const z = el("text", { x: 30 + i * 26, y: f2(-((t * 30 + i * 30) % 90)), "font-size": 30 + i * 10, "font-family": "Baloo2", "font-weight": 800, fill: "#e8eefc", stroke: "#3a4a7a", "stroke-width": 2 }, G); z.textContent = "z"; } break;
  }
}

const PROPS = {
  fruit: (g, c) => { el("circle", { cx: 0, cy: 0, r: 16, fill: c || "#5b2a7a" }, g); el("path", { d: "M0 -14 q 6 -10 14 -10", stroke: "#3f8f3a", "stroke-width": 4, fill: "none" }, g); },
  mango: g => { el("ellipse", { cx: 0, cy: 0, rx: 20, ry: 26, fill: "#f2b632" }, g); el("path", { d: "M0 -24 q 10 -10 20 -6", stroke: "#3f8f3a", "stroke-width": 5, fill: "none" }, g); },
  roti: g => { el("circle", { cx: 0, cy: 0, r: 30, fill: "#e8c38a", stroke: "#b8864a", "stroke-width": 3 }, g); for (let i = 0; i < 5; i++) el("circle", { cx: f2(rnd(i) * 30 - 15), cy: f2(rnd(i + 4) * 30 - 15), r: 4, fill: "#a8743a" }, g); },
  pot: g => { el("path", { d: "M-30 -30 L 30 -30 C 50 0 44 34 0 40 C -44 34 -50 0 -30 -30 Z", fill: "#b8643a" }, g); el("rect", { x: -26, y: -40, width: 52, height: 12, rx: 5, fill: "#8a4a2a" }, g); },
  stone: g => el("ellipse", { cx: 0, cy: 0, rx: 18, ry: 13, fill: "#8a8a92" }, g),
  coins: g => { el("path", { d: "M-30 20 C -36 -10 -20 -30 0 -30 C 20 -30 36 -10 30 20 Z", fill: "#a8743a" }, g); for (let i = 0; i < 3; i++) el("circle", { cx: -14 + i * 14, cy: -30, r: 9, fill: "#f2c230", stroke: "#c9952a", "stroke-width": 2 }, g); },
  crown: g => el("path", { d: "M-30 10 L -30 -20 L -15 -6 L 0 -28 L 15 -6 L 30 -20 L 30 10 Z", fill: "#f2c230", stroke: "#c9952a", "stroke-width": 3 }, g),
  fish: g => { el("ellipse", { cx: 0, cy: 0, rx: 32, ry: 14, fill: "#7aa8c8" }, g); el("path", { d: "M28 0 L 46 -14 L 46 14 Z", fill: "#5a88a8" }, g); el("circle", { cx: -18, cy: -3, r: 3, fill: "#222" }, g); },
  flower: g => { for (let k = 0; k < 6; k++) el("circle", { cx: f2(Math.cos(k) * 10), cy: f2(Math.sin(k) * 10), r: 9, fill: "#e85a7a" }, g); el("circle", { cx: 0, cy: 0, r: 7, fill: "#f7d35a" }, g); },
  stick: g => el("path", { d: "M0 40 L 0 -60", stroke: "#7a5232", "stroke-width": 9, "stroke-linecap": "round" }, g),
  cheese: g => el("path", { d: "M-24 14 L 24 14 L 24 -10 Z", fill: "#f7d35a", stroke: "#d9a92a", "stroke-width": 2 }, g),
  bag: g => { el("path", { d: "M-26 24 C -34 -6 -18 -26 0 -26 C 18 -26 34 -6 26 24 Z", fill: "#c9a46a" }, g); el("path", { d: "M-10 -26 L 0 -38 L 10 -26", stroke: "#8a6a3b", "stroke-width": 4, fill: "none" }, g); },
};

function buildStory() {
  STORYDATA = window.STORY;
  const svg = document.getElementById("stage");
  DEFS = svg.querySelector("defs");
  SC = STORYDATA.scenes.map((s, i) => {
    const g = el("g", {}, svg);              // visible while actors are measured
    const camG = el("g", {}, g);
    const back = el("g", {}, camG), actors = el("g", {}, camG), fx = el("g", {}, camG), front = el("g", {}, camG);
    const bg = K.bgs[s.bg](back, front, { time: s.time || "day", seed: i });
    const sc = { ...s, bg_name: s.bg, g, camG, bg, fx, actors: {} };
    sc.beats = (s.beats || []).slice().sort((a, b) => a.t - b.t);
    sc.cams = (s.cams || []).slice().sort((a, b) => a.t - b.t);
    // water dwellers first (behind), then by depth
    let lane = 0;
    const cast = (s.cast || []).map(c => (c.on || "ground") === "ground" && c.dy == null ? { ...c, dy: (lane++ % 2) * 46 } : c)
      .sort((a, b) => ((a.on === "water" ? -1000 : 0) + (a.dy || 0)) - ((b.on === "water" ? -1000 : 0) + (b.dy || 0)));
    for (const c of cast) {
      const maker = K.CAST[c.type]; if (!maker) continue;
      const ch = maker.make(c.id + "_" + i);
      actors.appendChild(ch.g);
      ch.update(0, { x: 0, y: 0, face: 1, scale: 1, mood: "neutral", talk: 0 });
      const bb = ch.rig.getBBox();
      sc.actors[c.id] = { ch, base: c, bb: { x: bb.x, width: bb.width } };
    }
    g.setAttribute("display", "none");
    return sc;
  });
  OVL = { title: document.getElementById("title"), cap: document.getElementById("cap"), moral: document.getElementById("moral"),
          end: document.getElementById("endcard"), glow: document.getElementById("glow"), capText: document.getElementById("capText") };
  document.getElementById("titleText").textContent = STORYDATA.title || "";
  document.getElementById("moralText").textContent = STORYDATA.moral || "";
}


function extent(sc, id, st) {                       // the actor's left/right in world x
  const bb = sc.actors[id].bb, s = st.scale, f = st.face;
  const a = st.x + f * bb.x * s, b = st.x + f * (bb.x + bb.width) * s;
  return [Math.min(a, b), Math.max(a, b)];
}
function frameNobodyHalf(z, cx, cy, ids, vis, states, sc) {
  const still = vis.filter(id => !states[id].walk && !states[id].fly);
  const ok = (zz, c) => {
    const hw = 540 / zz; c = cl(c, hw, 1080 - hw);
    const l = c - hw, r = c + hw;
    for (const id of still) { const [L, R] = extent(sc, id, states[id]);
      const inside = L >= l - 4 && R <= r + 4, outside = R <= l + 4 || L >= r - 4;
      if (ids.includes(id) ? !inside : !(inside || outside)) return null; }
    return c;
  };
  for (let zz = z; zz >= .999; zz = zz > 1.02 ? Math.max(1, zz * .88) : 0) {
    const cands = [cx];
    for (const id of still) { const [L, R] = extent(sc, id, states[id]), hw = 540 / zz;
      cands.push(L - hw - 6, R + hw + 6, R - hw + 8, L + hw - 8); }      // push out left/right, pull in
    cands.sort((p, q) => Math.abs(p - cx) - Math.abs(q - cx));
    for (const c of cands) { const r = ok(zz, c); if (r !== null) return [zz, r]; }
  }
  return [z, cx];
}

function camFor(sc, t, states) {
  let cam = { t: sc.start, mode: "wide", focus: [] }, next = sc.end;
  for (let i = 0; i < sc.cams.length; i++) if (sc.cams[i].t <= t) { cam = sc.cams[i]; next = i + 1 < sc.cams.length ? sc.cams[i + 1].t : sc.end; }
  const k = cl((t - cam.t) / Math.max(.5, next - cam.t));
  const vis = Object.keys(states).filter(id => states[id].alpha > .3 && states[id].x > -100 && states[id].x < 1180);
  const foc = (cam.focus || []).filter(id => states[id] && (states[id].alpha > .1 || (states[id].splashAfter && states[id].splashAfter[2] < 1.5)));
  const ids = foc.length ? foc : vis;
  let z = 1, cx = 540, cy = 960;
  if (sc.bg_name === "courtyard") { z = 1.3 + .12 * ease(k); cx = 560; cy = 1330; }
  else if (cam.mode === "mid" && ids.length) {
    const xs = ids.map(id => states[id].x), ys = ids.map(id => states[id].y);
    const span = Math.max(...xs) - Math.min(...xs);
    z = cl(1080 / (span + 560), 1.15, 1.6) * (1 + .05 * k);
    cx = (Math.max(...xs) + Math.min(...xs)) / 2; cy = (Math.max(...ys) + Math.min(...ys)) / 2 - 230;
  } else if (cam.mode === "close" && ids.length) {
    const s = states[ids[0]], A = sc.actors[ids[0]];
    z = 1.75 * (1 + .05 * k); cx = s.x; cy = s.y + A.ch.headY * s.scale * .75 + 40;
  } else {
    const xs = vis.map(id => states[id].x);
    const span = xs.length ? Math.max(...xs) - Math.min(...xs) : 0;
    z = cl(Math.min(1.12, 1080 / (span + 320)), 1, 1.12) * (1 + .03 * k); cy = sc.bg.ground - 470 + 30 * k;
    if (xs.length) cx = lerp(540, (Math.max(...xs) + Math.min(...xs)) / 2, .35);
  }
  [z, cx] = frameNobodyHalf(z, cx, cy, ids, vis, states, sc);
  cx += Math.sin(t * .31) * 5 / z; cy += Math.cos(t * .23) * 4 / z;      // a breathing hand-held drift
  const hw = 540 / z, hh = 960 / z;
  cx = cl(cx, hw, 1080 - hw); cy = cl(cy, hh, 1920 - hh);
  return `translate(540 960) scale(${f2(z)}) translate(${f2(-cx)} ${f2(-cy)})`;
}

function drawScene(sc, t) {
  const states = {};
  for (const id in sc.actors) states[id] = charState(sc, id, t);
  // stationary ground actors never stand inside each other: relax overlapping pairs apart
  const ids0 = Object.keys(states).filter(id => states[id].alpha > .3 && !states[id].ride && !states[id].walk);
  for (let it = 0; it < 3; it++) for (let i = 0; i < ids0.length; i++) for (let j = i + 1; j < ids0.length; j++) {
    const A = states[ids0[i]], B = states[ids0[j]];
    if (Math.abs(A.y - B.y) > 80) continue;
    const [al, ar] = extent(sc, ids0[i], A), [bl, br] = extent(sc, ids0[j], B);
    const ov = Math.min(ar, br) - Math.max(al, bl), need = Math.min(ar - al, br - bl) * .25;
    if (ov > need) { const push = (ov - need) / 2, s1 = A.x <= B.x ? -1 : 1; A.x += s1 * push; B.x -= s1 * push; }
  }
  const spk = speakerAt(t);
  sc.fx.innerHTML = "";
  for (const id in states) {
    const sp = states[id].splash || (states[id].splashAfter && states[id].splashAfter[2] < 1.2 ? [states[id].splashAfter[0], states[id].splashAfter[1], 1 + states[id].splashAfter[2]] : null);
    if (!sp) continue;
    const [x, y, k] = sp, G = el("g", { transform: `translate(${f2(x)} ${f2(y)})`, opacity: f2(cl(2.2 - k)) }, sc.fx);
    for (let i = 0; i < 9; i++) { const an = -Math.PI * (.15 + .7 * i / 8), r = 30 + k * 110;
      el("ellipse", { cx: f2(Math.cos(an) * r), cy: f2(Math.sin(an) * r * 1.3 + k * k * 60), rx: 9, ry: 14, fill: "#dff6ff", stroke: "#7ac8f2", "stroke-width": 3 }, G); }
    for (let i = 0; i < 2; i++) el("ellipse", { cx: 0, cy: 10, rx: f2(40 + (k + i * .4) * 120), ry: f2(10 + (k + i * .4) * 26), fill: "none", stroke: "#e9fbff", "stroke-width": 5, opacity: f2(cl(1.4 - k - i * .3)) }, G);
  }
  for (const id in sc.actors) {
    const st = states[id], A = sc.actors[id];
    // eyes: an explicit look, else the speaker, else the nearest other actor
    let tgt = st.lookAt && states[st.lookAt] ? st.lookAt : (spk && spk !== id && states[spk] ? spk : null);
    if (!tgt) { let best = 1e9; for (const o in states) if (o !== id && Math.abs(states[o].x - st.x) < best) { best = Math.abs(states[o].x - st.x); tgt = o; } }
    if (tgt) st.look = Math.sign(states[tgt].x - st.x) * st.face;
    A.ch.update(t, st);
    const hx = st.x + A.ch.hand[0] * st.scale * st.face, hy = st.y + st.jumpY + A.ch.hand[1] * st.scale;
    if (st.prop && PROPS[st.prop]) { const pg = el("g", { transform: `translate(${f2(hx)} ${f2(hy)}) scale(${f2(st.scale)})`, opacity: f2(st.alpha) }, sc.fx); PROPS[st.prop](pg); }
    const headX = st.x, headY = st.y + st.jumpY + A.ch.headY * st.scale;
    for (const [kind, k] of st.emotes) emoteSvg(sc.fx, kind, kind === "zzz" ? .5 : k, headX + 40 * st.face, headY - 20, t);
  }
  const ctx = { talk: who => talkOf(who, t), level: who => levelOf(who, t),
    flag: (who, d) => { let v = 0; for (const b of sc.beats) if (b.who === who && b.do === d && b.t <= t) v = cl((t - b.t) / (b.dur || ACTS[d] || .8)); return d === "sleep" ? ease(v) : v; } };
  sc.bg.update(t, ctx);
  sc.camG.setAttribute("transform", camFor(sc, t, states));
}

window.frame = function (t) {
  if (!STORYDATA) buildStory();
  for (let i = 0; i < SC.length; i++) {
    const sc = SC[i], fadeIn = i === 0 ? 1 : cl((t - sc.start + XF) / XF), on = t >= sc.start - XF && t < sc.end + (i === SC.length - 1 ? 99 : 0);
    sc.g.setAttribute("display", on ? "inline" : "none");
    if (!on) continue;
    sc.g.setAttribute("opacity", f2(fadeIn));
    drawScene(sc, t);
  }
  // warm lantern glow when we travel into or out of the story
  let glow = 0;
  for (let i = 1; i < SC.length; i++) if (SC[i].enter === "glow") glow = Math.max(glow, bump(cl((t - SC[i].start + XF * 1.4) / (XF * 2.4))));
  OVL.glow.style.opacity = f2(glow * .85);
  // title over the opening, captions for every line, the moral card, the end card
  const D = STORYDATA.dur, titleK = cl((t - .3) / .5) * cl((STORYDATA.title_end - t) / .5);
  OVL.title.style.opacity = f2(titleK);
  OVL.title.style.transform = `translateY(${f2((1 - eout(cl((t - .3) / .7))) * 30)}px)`;
  let cap = null;
  for (const L of STORYDATA.lines) if (t >= L.start - .1 && t < L.end + .25 && L.kind !== "moral") cap = L;
  const capOn = cap && titleK < .05 && t < D - 2.6;
  OVL.cap.style.opacity = capOn ? f2(cl((t - cap.start + .1) / .2) * cl((cap.end + .25 - t) / .2)) : "0";
  if (capOn && OVL.capText.dataset.id !== String(cap.start)) { OVL.capText.textContent = cap.text; OVL.capText.dataset.id = String(cap.start); }
  const M = STORYDATA.lines.find(L => L.kind === "moral");
  const nextL = M ? STORYDATA.lines[STORYDATA.lines.indexOf(M) + 1] : null, mEnd = nextL ? nextL.start - .1 : D - 2.4;
  OVL.moral.style.opacity = M ? f2(cl((t - M.start + .2) / .4) * cl((mEnd - t) / .4)) : "0";
  OVL.end.style.opacity = f2(cl((t - (D - 2.4)) / .4));
};
