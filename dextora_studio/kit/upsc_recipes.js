/* UPSC scene recipes — maps, timelines, flows, cycles, hierarchies, tables, charts, article and case cards, added
 * to RECIPES.R. Like the science recipes they are correct by construction: a place is a NAME looked up in the
 * gazetteer (window.GEO, built by tools/build_geo_js.py from the Survey of India outline and Natural Earth land),
 * a year is placed by its value, a bar by its number, and every label is placed where it collides with nothing.
 * The model chooses what to show and when; it never gives a coordinate or a pixel. Load after recipes.js. */
'use strict';
(function () {
  var F = Film, C = K.C, R = RECIPES.R, cueTime = RECIPES.cueTime, seg = RECIPES.seg, frame = RECIPES.frame;
  var G = window.GEO || { india: [], states: {}, rivers: {}, world: [], places: {}, aliases: {}, features: {},
                          worldPlaces: {}, views: {} };
  var PAL = { amber: C.amber, teal: C.teal, pink: C.pink, blue: C.blue, green: C.green, violet: C.violet };
  var CYC = ['amber', 'teal', 'pink', 'blue', 'green', 'violet'];
  function col(name, i) { return PAL[name] || PAL[CYC[(i || 0) % CYC.length]]; }
  function pretty(t) { return K.pretty ? K.pretty(String(t == null ? '' : t)) : String(t == null ? '' : t); }
  function at(s, c, f) { return cueTime(s, c, f); }

  // ── text ───────────────────────────────────────────────────────────────────────────────────────────────────
  function lines(text, w, size, weight) { return F.wrap(pretty(text), w, { size: size, weight: weight || 650 }); }
  // Draw wrapped text with its top at y; returns the block height. align: left | center.
  function block(text, x, y, w, size, o) {
    o = o || {};
    var ls = lines(text, w, size, o.weight), lh = size * 1.2;
    ls.forEach(function (ln, i) {
      F.text(ln, x, y + size * 0.95 + i * lh, { size: size, weight: o.weight || 650, align: o.align || 'left',
                                                color: o.color || C.ink, alpha: o.alpha === undefined ? 1 : o.alpha });
    });
    return ls.length * lh;
  }
  function blockH(text, w, size, weight) { return lines(text, w, size, weight).length * size * 1.2; }
  // A rounded panel with wrapped text centred in it.
  function panel(text, cx, cy, w, size, p, o) {
    o = o || {};
    if (p <= 0) return null;
    var pad = 22, h = blockH(text, w - 2 * pad, size, o.weight) + 2 * pad - size * 0.2;
    var accent = o.color || C.amber, a = F.clamp(p * 1.6);
    F.box(cx - w / 2, cy - h / 2, w, h, 20, { fill: 'rgba(14,26,44,0.94)', stroke: accent, lineWidth: 3, alpha: a,
                                              shadow: { blur: 30, color: 'rgba(0,0,0,0.45)' } });
    block(text, cx, cy - h / 2 + pad - size * 0.1, w - 2 * pad, size, { align: 'center', alpha: a, weight: o.weight });
    return { x: cx - w / 2, y: cy - h / 2, w: w, h: h };
  }
  // Numbered points, one per cue (the side panel of maps and cards).
  function points(s, list, x, y, w, size, T) {
    var yy = y;
    (list || []).forEach(function (pt, i) {
      var text = typeof pt === 'string' ? pt : pt.text, q = seg(T, at(s, pt.at, 0.15 + i * 0.15), 0.6);
      var h = Math.max(blockH(text, w - 62, size), size * 1.3);
      if (q > 0) {
        F.circle(x + 22, yy + size * 0.62, 22, { fill: col(null, i), alpha: q });
        F.text(String(i + 1), x + 22, yy + size * 0.62 + 10, { size: 28, weight: 800, align: 'center', color: C.bg0, alpha: q });
        block(text, x + 62, yy, w - 62, size, { alpha: q });
      }
      yy += h + 22;
    });
    return yy - y;
  }

  // ── places, states, projection ─────────────────────────────────────────────────────────────────────────────
  function key(n) { return String(n || '').toLowerCase().replace(/&/g, 'and').replace(/[^a-z]/g, ''); }
  var IDX = {};
  function addIdx(tab, kind) { Object.keys(tab || {}).forEach(function (k) { IDX[key(k)] = { name: k, ll: tab[k], kind: kind }; }); }
  addIdx(G.worldPlaces, 'world'); addIdx(G.features, 'feature'); addIdx(G.places, 'place');
  Object.keys(G.aliases || {}).forEach(function (a) { var t = IDX[key(G.aliases[a])]; if (t) IDX[key(a)] = { name: a, ll: t.ll, kind: t.kind }; });
  function place(n) {
    if (Array.isArray(n) && n.length === 2) return { name: '', ll: [+n[0], +n[1]], kind: 'point' };
    return IDX[key(n)] || null;
  }
  var STATE_ALIAS = { orissa: 'odisha', uttaranchal: 'uttarakhand', pondicherry: 'puducherry', jk: 'jammuandkashmir',
                      andamanandnicobarislands: 'andamanandnicobar', nctofdelhi: 'delhi' };
  var SIDX = {};
  Object.keys(G.states || {}).forEach(function (k) { SIDX[key(k)] = k; });
  function stateName(n) { var k = key(n); return SIDX[k] || SIDX[STATE_ALIAS[k]] || null; }
  function riverName(n) { var k = key(n); var m = Object.keys(G.rivers || {}).filter(function (r) { return key(r) === k || (k === 'ganges' && r === 'Ganga') || (k === 'cauvery' && r === 'Kaveri'); }); return m[0] || null; }

  function projector(bb, box) {   // bb [lonMin, lonMax, latMin, latMax] → fits box [x, y, w, h], centred
    var mid = (bb[2] + bb[3]) / 2, kx = Math.cos(mid * Math.PI / 180);
    var bw = (bb[1] - bb[0]) * kx, bh = bb[3] - bb[2], sc = Math.min(box[2] / bw, box[3] / bh);
    var ox = box[0] + (box[2] - bw * sc) / 2, oy = box[1] + (box[3] - bh * sc) / 2;
    var P = function (lon, lat) {
      if (bb[1] > 180 && lon < bb[0] - 20 && lon + 360 <= bb[1] + 20) lon += 360;   // views across 180° (the Pacific)
      return [ox + (lon - bb[0]) * kx * sc, oy + (bb[3] - lat) * sc];
    };
    P.raw = function (lon, lat) { return [ox + (lon - bb[0]) * kx * sc, oy + (bb[3] - lat) * sc]; };   // no wrapping
    P.rect = [ox, oy, bw * sc, bh * sc]; P.scale = sc;
    return P;
  }
  function rings(list, P, o, wrap) {
    var g = F.g;
    g.save();
    g.globalAlpha *= o.alpha === undefined ? 1 : o.alpha;
    g.beginPath();
    (wrap ? [0, 360] : [0]).forEach(function (sh) {
      list.forEach(function (r) {
        r.forEach(function (q, i) { var pt = P.raw(q[0] + sh, q[1]); if (i) g.lineTo(pt[0], pt[1]); else g.moveTo(pt[0], pt[1]); });
        if (o.closed !== false) g.closePath();
      });
    });
    if (o.fill) { g.fillStyle = o.fill; g.fill('evenodd'); }
    if (o.stroke) { g.strokeStyle = o.stroke; g.lineWidth = o.width || 2; g.lineJoin = 'round'; g.lineCap = 'round';
                    if (o.dash) g.setLineDash(o.dash); g.stroke(); }
    g.restore();
  }

  // Labels never overlap each other, the dots, or leave the box: try 8 spots around the point, then further out.
  function Placer(box) { this.box = box; this.taken = []; }
  Placer.prototype.hit = function (r) {
    var b = this.box;
    if (r[0] < b[0] || r[1] < b[1] || r[0] + r[2] > b[0] + b[2] || r[1] + r[3] > b[1] + b[3]) return true;
    return this.taken.some(function (t) { return r[0] < t[0] + t[2] && t[0] < r[0] + r[2] && r[1] < t[1] + t[3] && t[1] < r[1] + r[3]; });
  };
  Placer.prototype.reserve = function (x, y, w, h) { this.taken.push([x - w / 2, y - h / 2, w, h]); };
  Placer.prototype.find = function (x, y, w, h) {
    var rad = [0, 1, 1.8, 2.8], self = this;
    for (var k = 0; k < rad.length; k++) {
      var d = 18 + rad[k] * 40, cands = [[d + w / 2, 0], [-d - w / 2, 0], [0, -d - h / 2], [0, d + h / 2],
        [d + w / 2, -d * 0.7 - h / 2], [-d - w / 2, -d * 0.7 - h / 2], [d + w / 2, d * 0.7 + h / 2], [-d - w / 2, d * 0.7 + h / 2]];
      for (var i = 0; i < cands.length; i++) {
        var cx = x + cands[i][0], cy = y + cands[i][1], r = [cx - w / 2, cy - h / 2, w, h];
        if (!self.hit(r)) { self.taken.push(r); return [cx, cy, k > 0]; }
      }
    }
    var r0 = [x + 18, y - h / 2, w, h]; self.taken.push(r0);
    return [x + 18 + w / 2, y, false];
  };
  function tagSize(text, size) { return [F.measure(pretty(text), { size: size, weight: 700 }) + size * 1.3, size * 1.75]; }

  // ── maps ───────────────────────────────────────────────────────────────────────────────────────────────────
  var REGION = { all: [67.5, 98, 5.5, 37.6], north: [72, 89.5, 21.5, 34], south: [72, 85, 7.5, 20.5],
                 east: [81, 97.5, 18, 29], northeast: [88, 97.5, 21.5, 29.8], west: [67.5, 79, 15, 30.5],
                 central: [72.5, 86, 17.5, 27.5], northwest: [68, 80.5, 23, 37.6] };
  function credit(text) {
    K.stage(function () {
      F.text(text, 1595, 596, { size: 25, weight: 500, align: 'right', color: C.muted, alpha: 0.9 });
    });
  }
  function mapLayers(s, T, P, box, wrap) {
    var pl = new Placer([box[0] + 4, box[1] + 4, box[2] - 8, box[3] - 8]);
    // states: borders of all (faint) once any state is named, then the named ones filled on their cues
    var named = (s.states || []).map(function (st, i) { return { n: stateName(st.name || st), st: st, i: i }; })
                                .filter(function (x) { return x.n; });
    if (named.length || s.borders) {
      Object.keys(G.states).forEach(function (n) { rings(G.states[n], P, { stroke: 'rgba(242,236,224,0.28)', width: 1.5 }); });
    }
    named.forEach(function (x) {
      var q = seg(T, at(s, x.st.at, 0.15 + x.i * 0.1), 0.7);
      if (q > 0) rings(G.states[x.n], P, { fill: F.rgba(col(x.st.color, x.i), 0.62), stroke: col(x.st.color, x.i), width: 2.5, alpha: q });
    });
    (s.rivers || []).forEach(function (rv, i) {
      var n = riverName(rv.name || rv), q = seg(T, at(s, rv.at, 0.2 + i * 0.1), 1.0);
      if (!n || q <= 0) return;
      rings(G.rivers[n], P, { stroke: '#7cc4ff', width: 5, closed: false, alpha: q });
      var longest = G.rivers[n].reduce(function (a, b) { return b.length > a.length ? b : a; }, []);
      var mid = longest[Math.floor(longest.length / 2)];
      if (mid && q > 0.6) { var xy = P(mid[0], mid[1]), sz = tagSize(rv.label || n, 26), sp = pl.find(xy[0], xy[1], sz[0], sz[1]);
        K.tag(rv.label || n, sp[0], sp[1], F.clamp((q - 0.6) * 2.5), { size: 26, color: '#7cc4ff' }); }
    });
    // region / sea labels (italic, no dot) — reserved first so places avoid them
    (s.features || []).forEach(function (fe, i) {
      var pc = place(fe.name || fe), q = seg(T, at(s, fe.at, 0.2 + i * 0.1), 0.7);
      if (!pc) return;
      var xy = P(pc.ll[0], pc.ll[1]), sz = tagSize(fe.label || pc.name, 26);
      pl.reserve(xy[0], xy[1], sz[0], sz[1]);
      if (q > 0) F.text(pretty(fe.label || pc.name), xy[0], xy[1] + 9, { size: 26, weight: 600, align: 'center', color: '#bcd2ee', alpha: q });
    });
    // place dots first (so labels avoid every dot), then labels
    var ps = (s.places || []).map(function (pp, i) {
      var pc = place(pp.name || pp); if (!pc) return null;
      var xy = P(pc.ll[0], pc.ll[1]); pl.reserve(xy[0], xy[1], 26, 26);
      return { pp: pp, pc: pc, xy: xy, i: i };
    }).filter(Boolean);
    // arrows (routes, spread, winds) between named places or [lon, lat] points
    (s.arrows || []).forEach(function (ar, i) {
      var a = place(ar.from), b = place(ar.to), q = seg(T, at(s, ar.at, 0.3 + i * 0.1), 1.1);
      if (!a || !b || q <= 0) return;
      var p1 = P(a.ll[0], a.ll[1]), p2 = P(b.ll[0], b.ll[1]), dx = p2[0] - p1[0], dy = p2[1] - p1[1], L = Math.hypot(dx, dy) || 1;
      var sh = 14 / L;
      F.arrow(p1[0] + dx * sh, p1[1] + dy * sh, p2[0] - dx * sh, p2[1] - dy * sh,
              { color: col(ar.color || 'amber', i), width: 6, head: 22, curve: ar.curve === undefined ? 0.25 : ar.curve, p: q });
      if (ar.label && q > 0.85) {
        var sz = tagSize(ar.label, 28), mx = (p1[0] + p2[0]) / 2, my = (p1[1] + p2[1]) / 2, spot = pl.find(mx, my, sz[0], sz[1]);
        K.tag(ar.label, spot[0], spot[1], F.clamp((q - 0.85) * 6), { size: 28, color: col(ar.color || 'amber', i) });
      }
    });
    (s.zones || []).forEach(function (z, i) {
      var pc = place(z.center || z.place || z.name), q = seg(T, at(s, z.at, 0.2 + i * 0.1), 0.8);
      if (!pc || q <= 0) return;
      var xy = P(pc.ll[0], pc.ll[1]), r = Math.max(30, (z.radius || 10) * P.scale), c = col(z.color, i);
      var g = F.g, rg = g.createRadialGradient(xy[0], xy[1], r * 0.1, xy[0], xy[1], r);
      rg.addColorStop(0, F.rgba(c, 0.55 * q)); rg.addColorStop(1, F.rgba(c, 0));
      g.save(); g.fillStyle = rg; g.beginPath(); g.arc(xy[0], xy[1], r, 0, Math.PI * 2); g.fill(); g.restore();
      if (z.label) { var sz = tagSize(z.label, 28), spot = pl.find(xy[0], xy[1], sz[0], sz[1]); K.tag(z.label, spot[0], spot[1], q, { size: 28, color: c }); }
    });
    ps.forEach(function (o) {
      var q = seg(T, at(s, o.pp.at, 0.15 + o.i * 0.1), 0.6), c = col(o.pp.color || 'amber', o.i);
      if (q <= 0) return;
      F.circle(o.xy[0], o.xy[1], 11 * F.clamp(q * 1.5), { fill: c });
      F.circle(o.xy[0], o.xy[1], 4 * F.clamp(q * 1.5), { fill: C.bg0 });
      // the place NAME is the fact: a label that does not contain it becomes "Meerut: Revolt starts"
      var lab = o.pp.label ? String(o.pp.label) : '', nm = o.pc.name || '';
      var text = !lab ? nm : (!nm || lab.toLowerCase().indexOf(nm.toLowerCase()) >= 0 ? lab : nm + ': ' + lab);
      var sz = tagSize(text, 28);
      if (!o.spot) o.spot = pl.find(o.xy[0], o.xy[1], sz[0], sz[1]);
      if (o.spot[2]) F.line(o.xy[0], o.xy[1], o.spot[0], o.spot[1], { color: c, width: 2, alpha: q * 0.7 });
      K.tag(text, o.spot[0], o.spot[1], q, { size: 28, color: c });
    });
  }
  R.india_map = function (s, T) {
    var side = (s.points || []).length > 0, bb = REGION[s.region] || REGION.all;
    var box = side ? [10, 0, 660, 600] : [260, 0, 1080, 600];
    var P = projector(bb, box);
    frame(s, T, function () {
      var g = F.g; g.save(); g.beginPath(); g.rect(box[0], box[1], box[2], box[3]); g.clip();
      var q = seg(T, at(s, s.mapAt, 0.0), 0.8);
      rings(G.india, P, { fill: '#1d3a2f', stroke: '#7bd88f', width: 3, alpha: q });
      mapLayers(s, T, P, box, false);
      g.restore();
      if (side) points(s, s.points, 720, 40, 860, 36, T);
    }, side ? [340, 300] : [800, 300]);
    credit('Map: Survey of India via DataMeet (CC BY 4.0)');
  };
  R.world_map = function (s, T) {
    var side = (s.points || []).length > 0, bb = G.views[s.view] || G.views.world || [-170, 190, -58, 78];
    var box = side ? [0, 0, 1000, 600] : [0, 0, 1600, 600];
    var P = projector(bb, box), wrap = bb[1] > 180;
    frame(s, T, function () {
      var g = F.g; g.save(); g.beginPath(); g.rect(box[0], box[1], box[2], box[3]); g.clip();
      var q = seg(T, at(s, s.mapAt, 0.0), 0.8);
      F.box(P.rect[0], P.rect[1], P.rect[2], P.rect[3], 0, { fill: 'rgba(20,52,92,0.45)', alpha: q });   // the sea
      rings(G.world, P, { fill: '#25402f', stroke: 'rgba(190,230,200,0.55)', width: 1.5, alpha: q }, wrap);
      rings(G.india, P, { fill: '#2f5a43', stroke: '#7bd88f', width: 2, alpha: q }, wrap);           // official outline
      if (s.equator) {
        var e1 = P(bb[0], 0), e2 = P(bb[1], 0);
        F.line(e1[0], e1[1], e2[0], e2[1], { color: 'rgba(242,236,224,0.45)', width: 2, dash: [12, 10], alpha: q });
        F.text('Equator', e2[0] - 12, e1[1] - 12, { size: 26, weight: 600, align: 'right', color: C.muted, alpha: q });
      }
      mapLayers(s, T, P, box, wrap);
      g.restore();
      if (side) points(s, s.points, 1050, 40, 540, 34, T);
    }, side ? [500, 300] : [800, 300]);
    credit('Map: Natural Earth · India: Survey of India via DataMeet (CC BY 4.0)');
  };

  // ── timeline ───────────────────────────────────────────────────────────────────────────────────────────────
  function yearOf(y) {
    var m = String(y).match(/(\d{3,4})/); if (!m) return NaN;
    var v = parseInt(m[1], 10); return /BC|BCE/i.test(String(y)) ? -v : v;
  }
  R.timeline = function (s, T) {
    var ev = (s.events || []).slice(0, 8), n = ev.length;
    frame(s, T, function () {
      if (!n) return;
      var x0 = 130, x1 = 1470, y = (s.spans || []).length ? 340 : 300, ys = ev.map(function (e) { return yearOf(e.year); });
      var lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys), span = Math.max(1, hi - lo);
      var xs = ys.map(function (v) { return x0 + (v - lo) / span * (x1 - x0); });
      var minGap = 190;                                   // spread clustered years apart, order kept
      for (var it = 0; it < 60; it++) {
        for (var i = 1; i < n; i++) if (xs[i] - xs[i - 1] < minGap) { var d = (minGap - (xs[i] - xs[i - 1])) / 2; xs[i] += d; xs[i - 1] -= d; }
        for (i = 0; i < n; i++) xs[i] = Math.max(x0, Math.min(x1, xs[i]));
      }
      var pa = seg(T, at(s, s.at, 0.0), 1.0);
      F.line(x0 - 40, y, x0 - 40 + (x1 - x0 + 80) * pa, y, { color: 'rgba(242,236,224,0.5)', width: 5, cap: 'round' });
      (s.spans || []).forEach(function (sp, i) {             // eras: a band over the axis
        var q = seg(T, at(s, sp.at, 0.1 + i * 0.1), 0.8), a = yearOf(sp.from), b = yearOf(sp.to);
        if (q <= 0 || !isFinite(a) || !isFinite(b)) return;
        var xa = x0 + (a - lo) / span * (x1 - x0), xb = x0 + (b - lo) / span * (x1 - x0);
        xa = Math.max(x0 - 40, Math.min(x1 + 40, xa)); xb = Math.max(x0 - 40, Math.min(x1 + 40, xb));
        var by = 2 + i * 54;                                   // eras sit in a band above the events
        F.box(xa, by, Math.max(8, (xb - xa) * q), 44, 22, { fill: F.rgba(col(sp.color, i + 1), 0.35), stroke: col(sp.color, i + 1), lineWidth: 2 });
        F.line(xa, by + 44, xa, y, { color: F.rgba(col(sp.color, i + 1), 0.5), width: 2, dash: [6, 8], alpha: q });
        F.line(xb, by + 44, xb, y, { color: F.rgba(col(sp.color, i + 1), 0.5), width: 2, dash: [6, 8], alpha: q });
        if (sp.label) F.text(pretty(sp.label) + '  ' + sp.from + '–' + sp.to, (xa + xb) / 2, by + 32, { size: 28, weight: 750, align: 'center', color: C.ink, alpha: q });
      });
      ev.forEach(function (e, i) {
        var q = seg(T, at(s, e.at, 0.12 + i * (0.75 / n)), 0.6); if (q <= 0) return;
        var up = i % 2 === 0, hl = s.highlight === i, c = hl ? C.amber : col(e.color, i + 1), x = xs[i];
        F.circle(x, y, (hl ? 20 : 14) * F.clamp(q * 1.5), { fill: c });
        F.line(x, y + (up ? -22 : 22), x, y + (up ? -70 : 70), { color: c, width: 3, alpha: q });
        var w = Math.min(320, minGap + 110), ty = up ? y - 82 : y + 82;
        var lx = Math.max(w / 2 + 6, Math.min(1594 - w / 2, x));   // the label stays in the frame; its stem stays on the year
        F.text(String(e.year), lx, up ? ty - 4 : ty + 40, { size: 40, weight: 800, align: 'center', color: c, alpha: q });
        var lh = blockH(e.label, w, 30, 650);
        block(e.label, lx, up ? ty - 50 - lh : ty + 54, w, 30, { align: 'center', alpha: q });
      });
    }, [800, 300]);
  };

  // ── flow / cause→effect / cycle / hierarchy ────────────────────────────────────────────────────────────────
  function boxAt(text, cx, cy, w, size, q, c, o) {
    o = o || {};
    if (q <= 0) return null;
    var pad = 20, h = Math.max(o.minH || 0, blockH(text, w - 2 * pad, size) + 2 * pad - size * 0.2), a = F.clamp(q * 1.6);
    F.box(cx - w / 2, cy - h / 2, w, h, 18, { fill: o.fill || 'rgba(14,26,44,0.94)', stroke: c, lineWidth: 3, alpha: a });
    block(text, cx, cy - h / 2 + pad - size * 0.1, w - 2 * pad, size, { align: 'center', alpha: a, weight: o.weight || 650 });
    return h;
  }
  R.flow = function (s, T) {
    var st = (s.steps || []).slice(0, 6), n = st.length;
    frame(s, T, function () {
      if (!n) return;
      var rows = n > 4 ? 2 : 1, per = Math.ceil(n / rows), gap = 70, w = Math.min(420, (1520 - gap * (per - 1)) / per);
      var pos = st.map(function (e, i) {
        var r = Math.floor(i / per), c = i % per; if (r === 1) c = per - 1 - c;       // the second row runs back
        var tot = per * w + (per - 1) * gap, x = 800 - tot / 2 + w / 2 + c * (w + gap), y = rows === 1 ? 300 : (r ? 450 : 150);
        return [x, y];
      });
      st.forEach(function (e, i) {
        var q = seg(T, at(s, e.at, 0.1 + i * (0.8 / n)), 0.6);
        if (i > 0 && q > 0) {
          var a = pos[i - 1], b = pos[i], same = a[1] === b[1];
          if (same) { var dir = b[0] > a[0] ? 1 : -1; F.arrow(a[0] + dir * (w / 2 + 6), a[1], b[0] - dir * (w / 2 + 6), b[1], { color: C.muted, width: 5, head: 18, p: q }); }
          else F.arrow(a[0], a[1] + 70, b[0], b[1] - 70, { color: C.muted, width: 5, head: 18, p: q });
        }
        boxAt(e.text, pos[i][0], pos[i][1], w, rows === 1 ? 36 : 32, q, s.highlight === i ? C.amber : col(e.color, i + 1));
      });
    }, [800, 300]);
  };
  R.cause_effect = function (s, T) {
    var cs = (s.causes || []).slice(0, 5), n = cs.length, ef = s.effect || {};
    frame(s, T, function () {
      var w = 600, gapY = 600 / Math.max(1, n), ex = 1260;
      cs.forEach(function (c, i) {
        var q = seg(T, at(s, c.at, 0.08 + i * (0.6 / Math.max(1, n))), 0.6), y = gapY * (i + 0.5);
        boxAt(c.text, 330, y, w, n > 3 ? 30 : 34, q, col(c.color, i + 1), { minH: 0 });
        if (q > 0) F.arrow(640, y, ex - 300, 300 + (y - 300) * 0.25, { color: C.muted, width: 4, head: 18, p: q, curve: 0.08 });
      });
      var qe = seg(T, at(s, ef.at, 0.75), 0.7);
      boxAt(ef.text || '', ex, 300, 560, 40, qe, C.amber, { weight: 800 });
      if (ef.sub && qe > 0) F.text(pretty(ef.sub), ex, 430, { size: 30, weight: 600, align: 'center', color: C.muted, alpha: qe });
    }, [800, 300]);
  };
  R.cycle = function (s, T) {
    var st = (s.stages || []).slice(0, 6), n = st.length;
    frame(s, T, function () {
      if (!n) return;
      var cx = 800, cy = 300, rx = n > 4 ? 560 : 480, ry = 225, w = n > 4 ? 330 : 380;
      var pts = st.map(function (e, i) { var a = -Math.PI / 2 + i * 2 * Math.PI / n; return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)]; });
      if (s.center) { var qc = seg(T, at(s, s.centerAt, 0.05), 0.7); if (qc > 0) F.text(pretty(s.center), cx, cy + 14, { size: 44, weight: 800, align: 'center', color: C.amber, alpha: qc }); }
      st.forEach(function (e, i) {
        var q = seg(T, at(s, e.at, 0.1 + i * (0.75 / n)), 0.6), nx = pts[(i + 1) % n];
        boxAt(e.text, pts[i][0], pts[i][1], w, 30, q, col(e.color, i + 1));
        var qa = seg(T, at(s, (st[(i + 1) % n] || {}).at, 0.1 + ((i + 1) % n) * (0.75 / n)) - 0.1, 0.7);
        if (i === n - 1) qa = seg(T, at(s, s.closeAt, 0.9), 0.7);
        if (qa > 0) {
          var a = pts[i], b = nx, dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1, k = Math.min(0.42, (w * 0.62) / L);
          F.arrow(a[0] + dx * k, a[1] + dy * k, b[0] - dx * k, b[1] - dy * k, { color: C.muted, width: 5, head: 18, p: qa, curve: -0.35 });
        }
      });
    }, [800, 300]);
  };
  R.hierarchy = function (s, T) {
    var root = s.root || {}, ch = (s.children || []).slice(0, 5), n = ch.length;
    frame(s, T, function () {
      var qr = seg(T, at(s, root.at, 0.05), 0.6), slot = 1560 / Math.max(1, n), w = Math.min(380, slot - 30);
      boxAt(root.text || '', 800, 60, 520, 36, qr, C.amber, { weight: 800 });
      ch.forEach(function (c, i) {
        var q = seg(T, at(s, c.at, 0.2 + i * (0.6 / Math.max(1, n))), 0.6), x = 20 + slot * (i + 0.5);
        if (q > 0) { F.line(800, 110, 800, 160, { color: C.muted, width: 3, alpha: q }); F.line(800, 160, x, 160, { color: C.muted, width: 3, alpha: q }); F.line(x, 160, x, 200, { color: C.muted, width: 3, alpha: q }); }
        var h = boxAt(c.text, x, 250, w, 30, q, col(c.color, i + 1)) || 100;
        var kids = (c.children || []).slice(0, 3);
        kids.forEach(function (k, j) {
          var qk = seg(T, at(s, k.at, 0.45 + i * 0.08 + j * 0.05), 0.6), ky = 400 + j * 70;
          if (qk > 0) F.line(x, 250 + h / 2, x, ky - 22, { color: 'rgba(169,180,194,0.5)', width: 2, alpha: qk });
          if (qk > 0) { F.box(x - w / 2 + 16, ky - 26, w - 32, 52, 14, { fill: 'rgba(14,26,44,0.92)', stroke: F.rgba(col(c.color, i + 1), 0.7), lineWidth: 2, alpha: qk });
                        F.text(F.fit ? pretty(k.text) : pretty(k.text), x, ky + 10, { size: 27, weight: 600, align: 'center', color: C.ink, alpha: qk }); }
        });
      });
    }, [800, 300]);
  };

  // ── table / chart ──────────────────────────────────────────────────────────────────────────────────────────
  R.table = function (s, T) {
    var hd = (s.headers || []).slice(0, 4), rows = (s.rows || []).slice(0, 5), nc = Math.max(1, hd.length);
    frame(s, T, function () {
      var x0 = 60, W = 1480, cw = W / nc, size = nc > 3 ? 32 : 36, qh = seg(T, at(s, s.at, 0.02), 0.6);
      var tot = 86 + rows.reduce(function (h, r) { var cells = (r.cells || r || []).slice(0, nc);
        return h + Math.max.apply(null, cells.map(function (c) { return blockH(c, cw - 40, size); }).concat([size * 1.2])) + 36; }, 0);
      var y = Math.max(0, (600 - tot) / 2);
      F.box(x0, y, W, 74, 16, { fill: 'rgba(255,174,82,0.18)', alpha: qh });
      hd.forEach(function (h, i) { F.text(pretty(h), x0 + cw * (i + 0.5), y + 50, { size: 32, weight: 800, align: 'center', color: C.amber, alpha: qh }); });
      y += 86;
      rows.forEach(function (r, ri) {
        var cells = (r.cells || r || []).slice(0, nc), q = seg(T, at(s, r.at, 0.15 + ri * (0.7 / rows.length)), 0.6);
        var rh = Math.max.apply(null, cells.map(function (c) { return blockH(c, cw - 40, size); }).concat([size * 1.2])) + 28;   // + 8 gap below
        if (q > 0) {
          F.box(x0, y, W, rh, 12, { fill: ri % 2 ? 'rgba(242,236,224,0.05)' : 'rgba(242,236,224,0.09)', alpha: q });
          cells.forEach(function (c, ci) { block(c, x0 + cw * (ci + 0.5), y + 14, cw - 40, size, { align: 'center', alpha: q, weight: ci === 0 ? 750 : 600, color: ci === 0 ? C.amber : C.ink }); });
        }
        y += rh + 8;
      });
    }, [800, 300]);
  };
  function nice(v) {
    if (!(v > 0)) return 1;
    var e = Math.pow(10, Math.floor(Math.log10(v))), f = v / e, steps = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
    for (var i = 0; i < steps.length; i++) if (f <= steps[i] + 1e-9) return steps[i] * e;
    return 10 * e;
  }
  R.chart = function (s, T) {
    var it = (s.items || []).slice(0, 10), n = it.length;
    frame(s, T, function () {
      if (!n) return;
      var vals = it.map(function (d) { return +d.value || 0; }), mx = Math.max.apply(null, vals.concat([0])),
          mn = Math.min.apply(null, vals.concat([0]));
      var top = nice(mx * 1.12), bot = mn < 0 ? -nice(-mn * 1.12) : 0, box = [150, 30, 1300, 470];
      var Y = function (v) { return box[1] + box[3] - (v - bot) / (top - bot) * box[3]; }, slot = box[2] / n;
      var pa = seg(T, at(s, s.at, 0.02), 0.6);
      F.line(box[0], Y(0), box[0] + box[2], Y(0), { color: 'rgba(242,236,224,0.5)', width: 3, alpha: pa });
      (bot < 0 ? [bot, top / 2, top] : [top / 2, top]).forEach(function (v) { var yy = Y(v);
        F.line(box[0], yy, box[0] + box[2], yy, { color: 'rgba(242,236,224,0.12)', width: 2, alpha: pa });
        F.text(String(+v.toFixed(2)) + (s.unit ? ' ' + s.unit : ''), box[0] - 16, yy + 10, { size: 26, weight: 600, align: 'right', color: C.muted, alpha: pa }); });
      var prev = null;
      it.forEach(function (d, i) {
        var q = seg(T, at(s, d.at, 0.12 + i * (0.7 / n)), 0.8), v = +d.value || 0, x = box[0] + slot * (i + 0.5), c = s.highlight === i ? C.amber : col(d.color || s.color || 'teal', 1);
        if (q <= 0) return;
        if ((s.kind || 'bar') === 'line') {
          var pt = [x, Y(v * F.clamp(q))];
          if (prev) F.line(prev[0], prev[1], pt[0], pt[1], { color: c, width: 6, alpha: q });
          F.circle(pt[0], pt[1], 11, { fill: c, alpha: q }); prev = [x, Y(v)];
          F.text(String(d.value) + (s.unit ? ' ' + s.unit : ''), x, Y(v) - 24, { size: 28, weight: 800, align: 'center', color: c, alpha: q });
        } else {
          var bw = Math.min(150, slot * 0.62), h = (Y(0) - Y(v)) * F.clamp(q);
          F.box(x - bw / 2, Math.min(Y(0), Y(0) - h), bw, Math.abs(h), 10, { fill: c, alpha: 0.9 });
          F.text(String(d.value) + (s.unit ? ' ' + s.unit : ''), x, (v >= 0 ? Y(v) - 16 : Y(v) + 40), { size: 28, weight: 800, align: 'center', color: c, alpha: F.clamp((q - 0.6) * 3) });
        }
        block(d.label, x, box[1] + box[3] + 14, slot - 12, 26, { align: 'center', alpha: q, weight: 650 });
      });
    }, [800, 300]);
  };

  // ── article / case cards ───────────────────────────────────────────────────────────────────────────────────
  function docCard(x, y, w, h, q, accent) {
    F.box(x, y, w, h, 26, { fill: 'rgba(245,238,222,0.96)', stroke: accent, lineWidth: 4, alpha: q,
                            shadow: { blur: 40, color: 'rgba(0,0,0,0.5)' } });
  }
  R.article_card = function (s, T) {
    frame(s, T, function () {
      var q = seg(T, at(s, s.at, 0.03), 0.7), x = 40, y = 30, w = 560, h = 520;
      if (q > 0) {
        docCard(x, y, w, h, q, C.amber);
        if (s.part) F.text(pretty(s.part).toUpperCase(), x + w / 2, y + 70, { size: 28, weight: 700, align: 'center', color: '#6b5a3a', alpha: q });
        F.text(pretty(s.number || ''), x + w / 2, y + 190, { size: 66, weight: 800, align: 'center', color: '#1b2533', alpha: q });
        F.line(x + 80, y + 230, x + w - 80, y + 230, { color: '#b9a57d', width: 3, alpha: q });
        block(s.heading || '', x + w / 2, y + 260, w - 80, 36, { align: 'center', color: '#1b2533', alpha: q, weight: 750 });
      }
      points(s, s.points, 660, 40, 920, 36, T);
    }, [700, 300]);
  };
  R.case_card = function (s, T) {
    frame(s, T, function () {
      var q = seg(T, at(s, s.at, 0.03), 0.7), x = 40, y = 30, w = 560, h = 520;
      if (q > 0) {
        docCard(x, y, w, h, q, C.teal);
        F.text('CASE', x + w / 2, y + 66, { size: 28, weight: 800, align: 'center', color: '#3d6b66', alpha: q });
        var hh = block(s.name || '', x + w / 2, y + 96, w - 70, 38, { align: 'center', color: '#1b2533', alpha: q, weight: 800 });
        var cy = y + 120 + hh + 20;
        [s.year ? String(s.year) : '', s.bench || ''].filter(Boolean).forEach(function (t, i, arr) {
          var tw = F.measure(pretty(t), { size: 30, weight: 700 }) + 40, cx = x + w / 2 + (i - (arr.length - 1) / 2) * (tw + 20);
          F.box(cx - tw / 2, cy, tw, 54, 27, { fill: '#1b2533', alpha: q });
          F.text(pretty(t), cx, cy + 38, { size: 30, weight: 700, align: 'center', color: '#f5eede', alpha: q });
        });
      }
      var used = points(s, s.points, 660, 30, 920, 34, T);
      if (s.verdict) {
        var qv = seg(T, at(s, s.verdictAt, 0.8), 0.7);
        if (qv > 0) panel(s.verdict, 1120, Math.min(520, 60 + used + 70), 900, 36, qv, { color: C.amber, weight: 800 });
      }
    }, [700, 300]);
  };
})();
