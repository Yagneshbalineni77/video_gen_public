/* Dextora Chronicle recipes — the editorial documentary look measured from the reference (docs/chronicle_reference/
 * 01_components.md): a pale blue-grey canvas with framed real photos and serif cards, cut against dark full-bleed
 * shots. A film is DATA (window.FILM, one beat per narration line, ids = VO line ids); each beat names one
 * component and these recipes draw it, laid out by construction (text is measured and wrapped, photos keep their
 * aspect, nothing is placed by the model). Load after cues.js and geo.js (the Survey of India outline). */
'use strict';
var CHRONICLE = (function () {
  var F = Film, FILM = window.FILM || { beats: [] }, G = window.GEO || { india: [], states: {} };
  var NAVY = '#1A365D', SLATE = '#4A5568', BLUE = '#2B6CB0', GOLD = '#C49640', MIST = '#A0AEC0',
      WHITE = '#FFFFFF', INK_DARK = '#0D1218';
  var SERIF = '"PT Serif"', SANS = '"Montserrat"';
  var W = 1920, H = 1080;

  function seg(T, a, d, e) { return F.seg(T, a, a + (d || 0.5), e || 'outCubic'); }
  function caps(s) { return String(s == null ? '' : s).toUpperCase(); }
  function hasImg(k) { return k && F.img[k] && F.img[k].ready && F.img[k].w; }

  // ── backgrounds ────────────────────────────────────────────────────────────────────────────────────────────
  function paper() {
    var g = F.g, gr = g.createRadialGradient(W * 0.5, H * 0.44, 80, W * 0.5, H * 0.5, W * 0.68);
    gr.addColorStop(0, '#EEF2F6'); gr.addColorStop(0.65, '#DDE4EC'); gr.addColorStop(1, '#C9D3DF');
    g.save(); g.fillStyle = gr; g.fillRect(0, 0, W, H); g.restore();
  }
  function darkFill() { var g = F.g; g.save(); g.fillStyle = INK_DARK; g.fillRect(0, 0, W, H); g.restore(); }
  function shade() {                         // vignette + a bottom band that keeps chips and tags readable
    var g = F.g;
    g.save();
    var v = g.createRadialGradient(W / 2, H / 2, H * 0.35, W / 2, H / 2, W * 0.62);
    v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.55)');
    g.fillStyle = v; g.fillRect(0, 0, W, H);
    var b = g.createLinearGradient(0, H * 0.62, 0, H);
    b.addColorStop(0, 'rgba(0,0,0,0)'); b.addColorStop(1, 'rgba(0,0,0,0.45)');
    g.fillStyle = b; g.fillRect(0, H * 0.62, W, H * 0.38);
    g.restore();
  }
  // A slow push on the whole composition keeps every hold alive.
  // How far the camera pushes over a scene: more for a longer hold (a 12 s card with a 2.5 % push read as a frozen
  // frame), more again when verify found this scene frozen (visual.motion).
  function pushAmt(s, base) {
    var d = s._t1 - s._t0, v = s.visual || {};
    return Math.min(0.1, Math.max(base, 0.0065 * d)) * (v.motion ? 1.8 : 1);
  }
  function push(s, T, fn, amt) {
    var p = F.seg(T, s._t0, s._t1, 'inOutSine'), z = 1 + (amt || pushAmt(s, 0.03)) * p, g = F.g;
    g.save(); g.translate(W / 2, H / 2); g.scale(z, z); g.translate(-W / 2, -H / 2);
    try { fn(); } finally { g.restore(); }
  }

  // ── small pieces ───────────────────────────────────────────────────────────────────────────────────────────
  var holdingStill = false;                  // set while draw() pushes a static layout: the mark is drawn after, unmoved
  function bug(dark) {                       // the channel mark, top-right (reference: persistent corner logo)
    if (holdingStill) return;
    var name = caps(FILM.channel || 'DEXTORA CHRONICLE');
    F.text(name, W - 64, 74, { size: 19, weight: 700, family: SANS, tracking: 0.22, align: 'right',
                               color: dark ? WHITE : NAVY, alpha: dark ? 0.82 : 0.78 });
    var w = F.measure(name, { size: 19, weight: 700, family: SANS, tracking: 0.22 });
    F.line(W - 64 - w, 88, W - 64 - w + 46, 88, { color: GOLD, width: 3 });
  }
  function chip(text, x, y, p) {             // navy caption chip; (x, y) = bottom-left
    if (!text || p <= 0) return;
    var t = caps(text), o = { size: 26, weight: 700, family: SANS, tracking: 0.06 };
    var size = F.fit(t, 1100, o); o.size = size;
    var w = F.measure(t, o) + 44, h = size * 1.9, yy = y + (1 - p) * 14;
    F.box(x, yy - h, w, h, 4, { fill: NAVY, alpha: 0.96 * p, shadow: { blur: 18, y: 6, color: 'rgba(0,0,0,0.25)' } });
    F.text(t, x + 22, yy - h * 0.33, Object.assign({}, o, { color: WHITE, alpha: p }));
  }
  function aiTag(dark) {
    F.text('AI-GENERATED VISUAL', W - 64, H - 46, { size: 16, weight: 600, family: SANS, tracking: 0.14,
                                                     align: 'right', color: dark ? WHITE : SLATE, alpha: 0.75 });
  }
  function source(text, x, y, p, align) {
    if (!text) return;
    F.text(caps(text), x, y, { size: 19, weight: 600, family: SANS, tracking: 0.16, align: align || 'center',
                               color: SLATE, alpha: 0.85 * p });
  }
  function rule(cx, y, half, p, color) {
    if (p > 0) F.line(cx - half * p, y, cx + half * p, y, { color: color || GOLD, width: 3 });
  }
  function para(text, x, y, width, o, p, by) {     // wrapped serif/sans text revealed by line; returns height
    var lines = F.wrap(text, width, o), lh = o.size * (o.lh || 1.18);
    lines.forEach(function (ln, i) {
      var q = F.clamp((p - i * 0.12) / 0.6), e = F.E.outCubic(q);
      F.text(ln, x, y + i * lh + (1 - e) * 16, Object.assign({}, o, { alpha: e * (o.alpha === undefined ? 1 : o.alpha) }));
    });
    return lines.length * lh;
  }
  function initials(name) {
    return String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join('').toUpperCase();
  }

  // A framed photo: white border, soft shadow, 0.45 s entrance (fade + 95→100 % + rise), slow push inside.
  // Returns the outer rect.
  function framed(key, focus, cx, cy, maxW, maxH, p, kb) {
    var im = F.img[key], ar = im.w / im.h;
    ar = Math.min(Math.max(ar, 0.78), 1.9);
    var w = maxW, h = maxW / ar;
    if (h > maxH) { h = maxH; w = maxH * ar; }
    var e = F.E.outCubic(F.clamp(p)), sc = 0.95 + 0.05 * e, b = 14, g = F.g;
    var x = cx - w / 2, y = cy - h / 2 + (1 - e) * 18;
    g.save();
    g.globalAlpha *= e;
    g.translate(cx, cy); g.scale(sc, sc); g.translate(-cx, -cy);
    F.box(x - b, y - b, w + 2 * b, h + 2 * b, 2, { fill: WHITE, shadow: { blur: 42, y: 20, color: 'rgba(16,32,58,0.30)' } });
    F.drawImage(key, x, y, w, h, { fit: 'cover', align: focus || [0.5, 0.4], zoom: 1 + 0.07 * (kb || 0) });
    g.restore();
    return { x: x - b, y: y - b, w: w + 2 * b, h: h + 2 * b };
  }
  function disc(name, cx, cy, r, p) {       // stands in for a person with no licensed photo (never a fake face)
    var e = F.E.outBack ? F.E.outBack(F.clamp(p)) : F.E.outCubic(F.clamp(p));
    F.circle(cx, cy, r * e, { fill: NAVY, shadow: { blur: 30, y: 12, color: 'rgba(16,32,58,0.28)' } });
    F.text(initials(name), cx, cy + r * 0.24, { size: r * 0.72, weight: 700, family: SERIF, align: 'center',
                                                color: WHITE, alpha: F.clamp(p * 2 - 0.6) });
  }
  function fullbleed(s, T, key, focus, zoom) {
    var p = F.seg(T, s._t0, s._t1 + 0.3, 'linear'), f = focus || [0.5, 0.45];
    var im = F.img[key];
    if (im.w < 1300) {                         // a small photo: dark backdrop of itself, the photo framed on top
      F.drawImage(key, 0, 0, W, H, { fit: 'cover', align: f, zoom: 1.25 + 0.05 * p, alpha: 0.32 });
      shade();
      framed(key, f, W / 2, H / 2 - 10, 1300, 800, seg(T, s._t0, 0.45), p);
      return;
    }
    F.kenBurns(key, { x: 0, y: 0, w: W, h: H }, p, {
      from: { zoom: zoom ? zoom[0] : 1.04, pan: [0, 0] },
      to: { zoom: zoom ? zoom[1] : 1.14, pan: [(0.5 - f[0]) * 0.05, (0.5 - f[1]) * 0.04] },
      align: f, ease: 'linear' });
    shade();
  }

  // ── components ─────────────────────────────────────────────────────────────────────────────────────────────
  var R = {};

  R.chapter = function (s, T, v) {
    paper();
    push(s, T, function () {
      var m = /^\s*chapter\s+(\d+)/i.exec(String(v.kicker || '')), num = m ? m[1] : '';   // only real chapter cards
      if (num) F.text(num.length < 2 ? '0' + num : num, W / 2, 720, { size: 560, weight: 700, family: SERIF,
                                                                       align: 'center', color: NAVY, alpha: 0.05 });
      F.text(caps(v.kicker), W / 2, 430, { size: 24, weight: 700, family: SANS, tracking: 0.3, align: 'center',
                                           color: SLATE, alpha: seg(T, s._t0 + 0.05, 0.5) });
      rule(W / 2, 470, 60, seg(T, s._t0 + 0.2, 0.5));
      var o = { size: 104, weight: 700, family: SERIF, align: 'center', color: NAVY };
      o.size = Math.min(104, F.fit(v.title || '', 1500, o));
      para(v.title || '', W / 2, 590, 1500, o, seg(T, s._t0 + 0.3, 0.9));
    });
    bug(false);
  };

  R.year = function (s, T, v) {
    paper();
    var p = F.seg(T, s._t0, s._t1, 'linear');
    F.text(String(v.year), W / 2, 760, { size: 600, weight: 700, family: SERIF, align: 'center', color: NAVY,
                                         alpha: 0.055, });
    var e = seg(T, s._t0 + 0.1, 0.7), sc = 1.1 - 0.1 * F.E.outCubic(e), g = F.g;
    F.text(caps(v.label), W / 2, 380, { size: 26, weight: 700, family: SANS, tracking: 0.3, align: 'center',
                                        color: SLATE, alpha: seg(T, s._t0, 0.5) });
    g.save(); g.translate(W / 2, 560); g.scale(sc * (1 + 0.02 * p), sc * (1 + 0.02 * p)); g.translate(-W / 2, -560);
    F.text(String(v.year), W / 2, 620, { size: 200, weight: 700, family: SERIF, align: 'center', color: NAVY, alpha: e });
    g.restore();
    rule(W / 2, 680, 70, seg(T, s._t0 + 0.4, 0.5));
    if (v.title) {
      var o = { size: 56, weight: 400, family: SERIF, align: 'center', color: SLATE };
      para(v.title, W / 2, 770, 1400, o, seg(T, s._t0 + 0.55, 0.8));
    }
    bug(false);
  };

  R.photo = function (s, T, v) {
    paper();
    var kb = F.seg(T, s._t0, s._t1, 'linear');
    var r = framed(v.img, v.focus, W / 2, H / 2 - 6, 1260, 790, seg(T, s._t0, 0.45), kb);
    chip(v.chip, Math.max(80, r.x - 20), Math.min(H - 40, r.y + r.h + 18), seg(T, s._t0 + 0.55, 0.35));
    if (v.ai) aiTag(false);
    bug(false);
  };

  R.fullbleed = function (s, T, v) {
    darkFill();
    fullbleed(s, T, v.img, v.focus);
    chip(v.chip, 120, H - 110, seg(T, s._t0 + 0.5, 0.35));
    if (v.ai) aiTag(true);
    bug(true);
  };
  R.broll = R.fullbleed;

  R.person = function (s, T, v) {
    paper();
    var kb = F.seg(T, s._t0, s._t1, 'linear'), hasP = hasImg(v.img);
    var cx = hasP ? 640 : 620;
    if (hasP) framed(v.img, v.focus, cx, H / 2, 700, 780, seg(T, s._t0, 0.45), kb);
    else disc(v.name, cx, H / 2, 170, seg(T, s._t0, 0.6));
    var x = 1100, top = 440, pr = seg(T, s._t0 + 0.3, 0.45);
    F.box(x - 34, top - 8, 7, 190 * pr, 0, { fill: NAVY });
    var no = { size: 80, weight: 700, family: SERIF, color: NAVY };
    no.size = Math.min(80, F.fit(v.name || '', 720, no));
    var hgt = para(v.name || '', x, top + no.size * 0.82, 720, no, seg(T, s._t0 + 0.45, 0.6));
    var ro = { size: 26, weight: 600, family: SANS, tracking: 0.12, color: SLATE };
    para(caps(v.role), x, top + hgt + 58, 720, ro, seg(T, s._t0 + 0.7, 0.6));
    bug(false);
  };

  R.pair = function (s, T, v) {
    paper();
    var kb = F.seg(T, s._t0, s._t1, 'linear'), sides = [v.left || {}, v.right || {}], xs = [600, 1320];
    sides.forEach(function (it, i) {
      var p = seg(T, s._t0 + i * 0.12, 0.5), dx = (1 - F.E.outCubic(p)) * (i ? -30 : 30), r;
      if (hasImg(it.img)) r = framed(it.img, it.focus, xs[i] + dx, 450, 600, 600, p, kb);
      else { disc(it.name, xs[i] + dx, 450, 150, p); r = { y: 300, h: 300 }; }
      var ny = Math.max(r.y + r.h + 70, 820);
      var no = { size: 46, weight: 700, family: SERIF, align: 'center', color: NAVY };
      no.size = Math.min(46, F.fit(it.name || '', 640, no));
      F.text(it.name || '', xs[i], ny, Object.assign({}, no, { alpha: seg(T, s._t0 + 0.35 + i * 0.1, 0.5) }));
      F.text(caps(it.role), xs[i], ny + 44, { size: 21, weight: 600, family: SANS, tracking: 0.12, align: 'center',
                                              color: SLATE, maxWidth: 640, alpha: seg(T, s._t0 + 0.5 + i * 0.1, 0.5) });
    });
    var bp = seg(T, s._t0 + 0.35, 0.5, 'outBack');
    if (bp > 0) {
      F.circle(W / 2, 450, 46 * bp, { fill: NAVY, shadow: { blur: 16, y: 6, color: 'rgba(0,0,0,0.25)' } });
      F.text('&', W / 2, 468, { size: 52 * bp, weight: 700, family: SERIF, align: 'center', color: WHITE });
    }
    bug(false);
  };

  // Two figures side by side (official vs reported, before vs after): a divider with a badge between them.
  R.compare = function (s, T, v) {
    paper();
    if (v.title) F.text(v.title, W / 2, 230, { size: 60, weight: 700, family: SERIF, align: 'center', color: NAVY,
                                                maxWidth: 1500, alpha: seg(T, s._t0, 0.5) });
    [v.left || {}, v.right || {}].forEach(function (it, i) {
      var cx = i ? 1400 : 520, p = seg(T, s._t0 + 0.25 + i * 0.35, 0.6);
      var o = { size: 130, weight: 800, family: SANS, align: 'center', color: i ? BLUE : NAVY };
      o.size = Math.min(130, F.fit(String(it.value || ''), 640, o));     // clears the centre badge
      F.text(caps(it.label), cx, 430, { size: 26, weight: 700, family: SANS, tracking: 0.2, align: 'center',
                                         color: SLATE, maxWidth: 760, alpha: p });
      F.text(String(it.value || ''), cx, 600 + (1 - F.E.outCubic(p)) * 20, Object.assign({}, o, { alpha: p }));
      source(it.source, cx, 690, p);
    });
    var lp = seg(T, s._t0 + 0.2, 0.6, 'inOutSine');
    F.line(W / 2, 540 - 200 * lp, W / 2, 540 + 200 * lp, { color: '#B9C5D3', width: 2 });
    var bp = seg(T, s._t0 + 0.5, 0.45, 'outBack');
    if (bp > 0 && v.badge !== '') {
      F.circle(W / 2, 540, 44 * bp, { fill: NAVY });
      F.text(v.badge || 'vs', W / 2, 553, { size: 34 * bp, weight: 700, family: SERIF, align: 'center', color: WHITE });
    }
    bug(false);
  };

  R.quote = function (s, T, v) {
    paper();
    push(s, T, function () {
      var o = { size: 64, weight: 700, family: SERIF, align: 'center', color: NAVY, lh: 1.22 };
      var lines = F.wrap('“' + (v.text || '') + '”', 1440, o);
      if (lines.length > 4) { o.size = 52; lines = F.wrap('“' + v.text + '”', 1500, o); }
      var hgt = lines.length * o.size * 1.22, y0 = H / 2 - hgt / 2 + o.size * 0.55;
      F.text('“', W / 2, y0 - o.size * 0.95, { size: 210, weight: 700, family: SERIF, align: 'center', color: MIST,
                                                     alpha: 0.7 * seg(T, s._t0, 0.4) });
      para('“' + (v.text || '') + '”', W / 2, y0 + 30, o.size === 64 ? 1440 : 1500, o, seg(T, s._t0 + 0.2, 1.0));
      var ya = y0 + hgt + 50;
      rule(W / 2, ya, 50, seg(T, s._t0 + 0.8, 0.5));
      F.text(caps(v.speaker) + (v.role ? ' · ' + caps(v.role) : ''), W / 2, ya + 52,
             { size: 24, weight: 700, family: SANS, tracking: 0.14, align: 'center', color: SLATE, maxWidth: 1500,
               alpha: seg(T, s._t0 + 0.9, 0.5) });
    });
    bug(false);
  };

  function indian(v, dec) {                   // 1234567 → 12,34,567 (Indian grouping)
    var s = Math.abs(v).toFixed(dec || 0), parts = s.split('.'), x = parts[0];
    if (x.length > 3) { var last = x.slice(-3), rest = x.slice(0, -3); x = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + last; }
    return (v < 0 ? '-' : '') + x + (parts[1] ? '.' + parts[1] : '');
  }
  R.number = function (s, T, v) {
    paper();
    push(s, T, function () {
      F.text(caps(v.label), W / 2, 380, { size: 28, weight: 700, family: SANS, tracking: 0.24, align: 'center',
                                          color: SLATE, maxWidth: 1500, alpha: seg(T, s._t0, 0.5) });
      var p = seg(T, s._t0 + 0.25, 1.4, 'outCubic'), dec = v.decimals || 0;
      var str = (v.prefix || '') + indian(Number(v.value) || 0, dec) + (v.suffix || '');
      var o = { size: 200, weight: 800, family: SANS, color: NAVY };
      o.size = Math.min(200, F.fit(str, 1600, o));
      var shown = (v.prefix || '') + indian((Number(v.value) || 0) * p, dec) + (v.suffix || '');
      var w = F.measure(str, o);                // lay out on the final width so the number never shifts
      F.text(shown, W / 2 - w / 2, 610, Object.assign({}, o, { align: 'left', alpha: F.clamp(p * 4) }));
      rule(W / 2, 680, 60, seg(T, s._t0 + 1.2, 0.5));
      source(v.source, W / 2, 740, seg(T, s._t0 + 1.3, 0.5));
    });
    bug(false);
  };

  R.flow = function (s, T, v) {
    paper();
    var steps = (v.steps || []).slice(0, 4), n = Math.max(1, steps.length);
    var dur = s._t1 - s._t0, each = Math.min(1.1, Math.max(0.45, (dur - 1.6) / n));
    var to = { size: 64, weight: 700, family: SERIF, align: 'center', color: NAVY };
    F.text(v.title || '', W / 2, 250, Object.assign({}, to, { maxWidth: 1500, alpha: seg(T, s._t0, 0.5) }));
    var x0 = 300, x1 = W - 300, y = 540, r = 78;
    var xs = steps.map(function (_, i) { return n === 1 ? W / 2 : x0 + (x1 - x0) * i / (n - 1); });
    steps.forEach(function (label, i) {
      var t = s._t0 + 0.4 + i * each, p = seg(T, t, 0.45, 'outBack');
      if (i > 0) {
        var lp = seg(T, t - each * 0.7, each * 0.6, 'inOutSine');
        if (lp > 0) F.line(xs[i - 1] + r + 10, y, xs[i - 1] + r + 10 + (xs[i] - xs[i - 1] - 2 * r - 20) * lp, y,
                           { color: SLATE, width: 3, dash: [3, 11], cap: 'round' });
      }
      if (p <= 0) return;
      F.circle(xs[i], y, r * p, { fill: WHITE, stroke: NAVY, lineWidth: 5, shadow: { blur: 22, y: 8, color: 'rgba(16,32,58,0.18)' } });
      F.text(String(i + 1), xs[i], y + 22 * p, { size: 62 * p, weight: 700, family: SERIF, align: 'center', color: NAVY });
      var lo = { size: 32, weight: 700, family: SANS, align: 'center', color: NAVY };
      para(String(label), xs[i], y + r + 70, n > 3 ? 340 : 420, lo, seg(T, t + 0.15, 0.5));
    });
    bug(false);
  };

  R.chart = function (s, T, v) {
    paper();
    var items = (v.items || []).slice(0, 10), vals = items.map(function (it) { return Number(it.value) || 0; });
    var labels = items.map(function (it) { return String(it.label); });
    F.text(v.title || '', 250, 210, { size: 62, weight: 700, family: SERIF, color: NAVY, maxWidth: 1400,
                                      alpha: seg(T, s._t0, 0.5) });
    if (v.unit) F.text(caps(v.unit), 252, 262, { size: 22, weight: 700, family: SANS, tracking: 0.16, color: SLATE,
                                                 alpha: seg(T, s._t0 + 0.15, 0.5) });
    var rect = { x: 300, y: 330, w: 1320, h: 520 }, p = seg(T, s._t0 + 0.4, Math.min(1.6, 0.35 * items.length + 0.6), 'linear');
    var dec = vals.some(function (x) { return Math.abs(x - Math.round(x)) > 1e-6; }) ? 1 : 0;
    if (v.kind === 'line') {
      F.lineChart(vals, rect, p, { labels: labels, dots: true, colors: [BLUE], grid: 3, min: 0, width: 6,
                                   endLabel: function (x) { return indian(x, dec); }, labelSize: 26, valueSize: 32 });
    } else {
      F.bars(vals, rect, p, { labels: labels, highlight: v.highlight === undefined ? true : v.highlight, color: BLUE,
                              values: function (x) { return indian(x, dec); }, labelSize: 26, valueSize: 32,
                              radius: 4 });
    }
    source(v.source, W - 300, 960, seg(T, s._t0 + 1.0, 0.5), 'right');
    bug(false);
  };

  // Map: the Survey of India outline from geo.js; the camera flies from India to the region, then pins drop.
  function project(view) {
    var lat0 = (view[1] + view[3]) / 2, kx = Math.cos(lat0 * Math.PI / 180);
    var box = { x: 120, y: 150, w: 1680, h: 850 };
    var vw = (view[2] - view[0]) * kx, vh = view[3] - view[1], sc = Math.min(box.w / vw, box.h / vh);
    var ox = box.x + (box.w - vw * sc) / 2, oy = box.y + (box.h - vh * sc) / 2;
    return function (ll) { return [ox + (ll[0] - view[0]) * kx * sc, oy + (view[3] - ll[1]) * sc]; };
  }
  function ring(pts, P) {
    var g = F.g;
    g.beginPath();
    pts.forEach(function (ll, i) { var q = P(ll); if (i) g.lineTo(q[0], q[1]); else g.moveTo(q[0], q[1]); });
    g.closePath();
  }
  function lerpView(a, b, t) { return a.map(function (x, i) { return x + (b[i] - x) * t; }); }
  R.map = function (s, T, v) {
    paper();
    var places = (v.places || []).map(function (n) { return { name: n, ll: (FILM.places || {})[n] }; })
                                 .filter(function (p) { return p.ll; });
    var hl = v.highlight || 'Uttarakhand', target;
    if (places.length) {
      var lo = [180, 90, -180, -90];
      places.forEach(function (p) { lo = [Math.min(lo[0], p.ll[0]), Math.min(lo[1], p.ll[1]), Math.max(lo[2], p.ll[0]), Math.max(lo[3], p.ll[1])]; });
      // never closer than the whole state: the viewer must see Uttarakhand's shape around the pins
      var cx = (lo[0] + lo[2]) / 2, cy = (lo[1] + lo[3]) / 2;
      var hw = Math.max(2.4, (lo[2] - lo[0]) * 0.8), hh = Math.max(1.7, (lo[3] - lo[1]) * 0.8);
      target = [cx - hw, cy - hh, cx + hw, cy + hh];
    } else target = [77.4, 28.6, 81.2, 31.5];
    var india = [67.5, 6.0, 98.0, 37.5], zt = seg(T, s._t0 + 0.2, Math.min(2.4, (s._t1 - s._t0) * 0.45), 'inOutCubic');
    var P = project(lerpView(india, target, zt)), g = F.g;
    g.save();
    Object.keys(G.states || {}).forEach(function (name) {
      (G.states[name] || []).forEach(function (rg) {
        ring(rg, P);
        g.fillStyle = name === hl ? 'rgba(43,108,176,0.20)' : '#F4F7FA'; g.fill();
        g.strokeStyle = name === hl ? NAVY : '#B9C5D3'; g.lineWidth = name === hl ? 3 : 1.2; g.stroke();
      });
    });
    (G.india || []).forEach(function (rg) { ring(rg, P); g.strokeStyle = 'rgba(26,54,93,0.55)'; g.lineWidth = 2; g.stroke(); });
    g.restore();
    var pts = places.map(function (p) { return P(p.ll); });
    if (v.route && pts.length > 1) F.path(pts, seg(T, s._t0 + 2.4, 1.4, 'inOutSine'), { color: GOLD, width: 5, dash: [14, 10] });
    places.forEach(function (p, i) {
      var q = seg(T, s._t0 + 2.2 + i * 0.35, 0.45, 'outBack'), xy = pts[i];
      if (q <= 0) return;
      F.circle(xy[0], xy[1], 13 * q, { fill: GOLD, stroke: WHITE, lineWidth: 4 });
      F.text(p.name, xy[0] + 22, xy[1] + 10, { size: 30, weight: 700, family: SANS, color: NAVY, stroke: WHITE,
                                                strokeWidth: 7, alpha: F.clamp(q) });
    });
    F.text(v.title || '', 120, 120, { size: 58, weight: 700, family: SERIF, color: NAVY, maxWidth: 1300,
                                      stroke: '#EEF2F6', strokeWidth: 8, alpha: seg(T, s._t0, 0.5) });
    F.text(G.credit || 'Map: Survey of India via DataMeet (CC BY 4.0)', 120, H - 40,
           { size: 16, weight: 500, family: SANS, color: SLATE, alpha: 0.8 });
    bug(false);
  };

  R.endcard = function (s, T, v) {
    paper();
    F.text(FILM.channel || 'Dextora Chronicle', W / 2, 470, { size: 96, weight: 700, family: SERIF, align: 'center',
                                                             color: NAVY, alpha: seg(T, s._t0, 0.6) });
    rule(W / 2, 530, 70, seg(T, s._t0 + 0.3, 0.5));
    F.text('SOURCES AND PHOTO CREDITS IN THE DESCRIPTION', W / 2, 610, { size: 26, weight: 700, family: SANS,
            tracking: 0.18, align: 'center', color: SLATE, alpha: seg(T, s._t0 + 0.5, 0.5) });
    F.text('Some generic visuals are AI-generated; they are labelled on screen.', W / 2, 670,
           { size: 24, weight: 500, family: SANS, align: 'center', color: SLATE, alpha: seg(T, s._t0 + 0.7, 0.5) });
  };

  // ── the film ───────────────────────────────────────────────────────────────────────────────────────────────
  var STILL = { person: 1, pair: 1, compare: 1, flow: 1, chart: 1, year: 1, endcard: 1 };
  var ready = false;
  function prepare() {
    var ids = FILM.beats.map(function (b) { return b.id; });
    FILM.beats.forEach(function (b, i) {
      var L = VO.lines[b.id] || {}, next = ids[i + 1];
      b._t0 = i === 0 ? 0 : (L.start || 0);
      b._t1 = next ? VO.lines[next].start : VO.duration;
    });
    ready = true;
  }
  function draw(T, g, F_) {
    if (!ready) prepare();
    F.sequence(T, FILM.beats.map(function (b) {
      var v = b.visual || {}, fn = R[v.type] || R.chapter;
      // the Director's cut into this scene: cut (most), fade (a soft shift), dip (a chapter break)
      var into = b.cut === 'dip' ? { type: 'dip', dur: 0.6, color: '#E8EDF2' }
               : b.cut === 'fade' || v.type === 'chapter' ? { type: 'fade', dur: 0.4 } : 'cut';
      // Layouts with no motion of their own get a slow camera push (never a frozen frame — verify.py checks).
      var still = !!STILL[v.type];
      return { t0: b._t0, t1: b._t1, in: into, draw: function () {
        if (!still) { fn(b, T, v); return; }
        holdingStill = true;
        try { push(b, T, function () { fn(b, T, v); }, pushAmt(b, 0.05)); } finally { holdingStill = false; }
        if (v.type !== 'endcard') bug(false);
      } };
    }));
  }
  return { R: R, draw: draw };
})();
function drawFilm(T, g, F) { CHRONICLE.draw(T, g, F); }
