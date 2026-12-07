/* Dextora film kit — premium science pieces for showtime canvas films (load after film.js, before scenes.js).
 * Every piece is a pure function of its arguments (and p = 0..1 progress), drawn big, lit and consistent, so a
 * lesson composes K.* pieces instead of drawing primitives. Design units: 1920 x 1080. */
'use strict';
var K = (function () {
  var F = Film;
  var C = {
    bg0: '#070d18', bg1: '#0f1b2e', ink: '#f2ece0', muted: '#a9b4c2', faint: 'rgba(242,236,224,0.14)',
    amber: '#ffae52', teal: '#4fd1c5', blue: '#4f9dff', pink: '#ff6b8a', green: '#5ee08a', violet: '#a78bfa',
    glass: 'rgba(190,220,255,0.10)', glassEdge: 'rgba(210,232,255,0.55)', water: '#2a6fdb',
  };
  var ATOM = {            // colour, radius scale, symbol ink
    H: ['#eef3fa', 0.78, '#0b1420'], O: ['#ff6f6f', 1.0, '#1a0204'], C: ['#4a5568', 1.0, '#f2ece0'],
    N: ['#4f7cff', 1.0, '#050b24'], Cl: ['#3ddc84', 1.05, '#06281a'], Na: ['#a78bfa', 1.15, '#160a2e'],
    S: ['#ffd84a', 1.05, '#2a2000'], Fe: ['#e07a3f', 1.1, '#1c0a02'], Mg: ['#9be15d', 1.05, '#13240a'],
    Ca: ['#c8d0d8', 1.15, '#0b1420'], Cu: ['#d9824b', 1.1, '#1c0a02'], e: ['#ffe680', 0.35, '#2a2000'],
  };
  function g() { return F.g || F.ctx; }
  // Any colour a lesson passes for text on the dark ground is lifted until it reads (>= ~4.5:1 on #0e1a2c).
  function rgb(c) {
    var s = String(c || ''), m = /^#?([0-9a-f]{6})$/i.exec(s);
    if (m) { var n = parseInt(m[1], 16); return [n >> 16, (n >> 8) & 255, n & 255]; }
    m = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i.exec(s);
    return m ? [+m[1], +m[2], +m[3]] : null;
  }
  function lum(col) {
    var v3 = rgb(col); if (!v3) return 1;
    var ch = v3.map(function (v) {
      v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }
  function readable(col) {
    if (!rgb(col)) return col;
    var c = col, k = 0;
    while (lum(c) < 0.28 && k < 8) { c = F.mixColor(col, '#ffffff', 0.12 * ++k); }
    return c;
  }
  function ease(p) { return F.E ? F.E.outCubic(F.clamp(p)) : p; }

  // ── the world ──────────────────────────────────────────────────────────────────────────────────────────────
  // A lit night-lab ground for the whole frame: deep gradient, two soft lights, a faint grid, a floor, drifting dust.
  function backdrop(T, o) {
    o = o || {};
    var c = g();
    var gr = c.createLinearGradient(0, 0, 0, F.H);
    gr.addColorStop(0, o.top || C.bg1); gr.addColorStop(1, o.bottom || C.bg0);
    c.save(); c.fillStyle = gr; c.fillRect(-200, -200, F.W + 400, F.H + 400); c.restore();
    F.glow(o.lightX || 1420, o.lightY || 260, 760, o.light || C.blue, 0.16);
    F.glow(o.light2X || 380, o.light2Y || 820, 640, o.light2 || C.amber, 0.08);
    if (o.grid !== false) F.grid({ step: 80, alpha: 0.05 });
    if (o.floor) {
      var fy = o.floor;
      c.save();
      var fg = c.createLinearGradient(0, fy, 0, F.H);
      fg.addColorStop(0, 'rgba(255,255,255,0.06)'); fg.addColorStop(1, 'rgba(0,0,0,0.25)');
      c.fillStyle = fg; c.fillRect(-200, fy, F.W + 400, F.H - fy + 200);
      c.restore();
      F.line(-200, fy, F.W + 200, fy, { color: 'rgba(242,236,224,0.18)', width: 2 });
    }
    F.field(T, { count: 46, seed: 7, color: C.ink, alpha: 0.10, speed: [3, -6], size: 2.2, twinkle: true });
  }

  // ── text pieces ────────────────────────────────────────────────────────────────────────────────────────────
  // Kicker + title, top left, the same place in every chapter.
  // Plain text never shows raw notation: x^2 → x², H2O-style subscripts stay for K.formula.
  var SUPS = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '-': '⁻' };
  function pretty(t) {
    return String(t || '').replace(/\^(-?\d+)/g, function (m, d) { return d.split('').map(function (c) { return SUPS[c] || c; }).join(''); })
                          .replace(/->/g, '→')
                          .replace(/\b([A-Za-z])_([A-Za-z]{2,})\b/g, '$1($2)');   // "v_water" → "v(water)", never a raw underscore
  }
  function title(kicker, text, p) {
    text = pretty(text); kicker = pretty(kicker);
    var a = F.clamp(p === undefined ? 1 : p);
    var c = g(), w = F.measure(text, { size: 82, weight: 800 }) + 160;    // a soft plate: world content can pass under
    c.save(); c.globalAlpha = a;
    var tg = c.createLinearGradient(0, 40, 0, 250);
    tg.addColorStop(0, 'rgba(7,13,24,0.78)'); tg.addColorStop(1, 'rgba(7,13,24,0)');
    c.fillStyle = tg; F.rr(60, 40, w, 210, 30); c.fill(); c.restore();
    if (kicker) F.text(String(kicker).toUpperCase(), 130, 118, { size: 30, weight: 700, tracking: 0.16, color: C.teal, alpha: a });
    F.reveal(text, 128, 196, a, { size: 82, weight: 800, tracking: -0.02, by: 'word' });
  }
  // A big statement centred somewhere (a result, a rule).
  function statement(text, x, y, p, o) {
    o = o || {}; text = pretty(text);
    F.reveal(text, x, y, F.clamp(p), { size: o.size || 76, weight: 800, align: 'center', color: o.color || C.ink, by: 'word' });
  }
  // A chemical or physical formula with true subscripts / superscripts: "2H2 + O2 -> 2H2O", "x^2", "v = d/t".
  // Digits after a letter or ")" become subscripts; ^n superscripts; "->" becomes a drawn arrow.
  function formula(src, x, y, o) {
    o = o || {};
    var size = o.size || 72, color = readable(o.color || C.ink), alpha = o.alpha === undefined ? 1 : o.alpha;
    var align = o.align || 'center', weight = o.weight || 700;
    var tokens = [], s = String(src), i = 0;
    while (i < s.length) {
      if (s.substr(i, 2) === '->') { tokens.push({ arrow: true }); i += 2; continue; }
      var ch = s[i];
      if (ch === '^') { var m = s.substr(i + 1).match(/^\d+|^[a-z]/); tokens.push({ t: m[0], sup: true }); i += 1 + m[0].length; continue; }
      if (/\d/.test(ch) && i > 0 && /[A-Za-z)\]]/.test(s[i - 1])) { tokens.push({ t: ch, sub: true }); i++; continue; }
      var last = tokens[tokens.length - 1];
      if (last && !last.arrow && !last.sub && !last.sup) last.t += ch; else tokens.push({ t: ch });
      i++;
    }
    var measureAll = function () {
      return tokens.map(function (k) {
        if (k.arrow) return size * 1.3;
        return F.measure(k.t, { size: (k.sub || k.sup) ? size * 0.6 : size, weight: weight });
      });
    };
    var widths = measureAll(), total = widths.reduce(function (a, b) { return a + b; }, 0);
    if (o.maxWidth && total > o.maxWidth) {               // shrink to fit its box
      size = size * o.maxWidth / total; widths = measureAll(); total = widths.reduce(function (a, b) { return a + b; }, 0);
    }
    var cx = align === 'center' ? x - total / 2 : align === 'right' ? x - total : x;
    tokens.forEach(function (k, j) {
      if (k.arrow) {
        F.arrow(cx + size * 0.18, y - size * 0.32, cx + size * 1.12, y - size * 0.32, { color: color, width: size * 0.07, head: size * 0.22, alpha: alpha });
      } else {
        var sz = (k.sub || k.sup) ? size * 0.6 : size, dy = k.sub ? size * 0.22 : k.sup ? -size * 0.42 : 0;
        F.text(k.t, cx, y + dy, { size: sz, weight: weight, color: k.color || color, alpha: alpha });
      }
      cx += widths[j];
    });
    return total;
  }
  // A rounded label pill that points at something: K.tag('Normal', x, y, p, {color}).
  function tag(text, x, y, p, o) {
    o = o || {};
    var a = F.clamp(p);
    if (a <= 0) return;
    F.pill(pretty(text), x, y, { size: o.size || 34, fill: o.fill || 'rgba(12,22,38,0.88)', color: readable(o.color || C.ink),
      stroke: o.stroke || o.color || 'rgba(242,236,224,0.25)', icon: o.dot, alpha: a });
  }
  // A count tile: big number with a label ("H", 4) — the number counts when value changes over time.
  function tile(label, value, x, y, p, o) {
    o = o || {};
    var a = F.clamp(p);
    if (a <= 0) return;
    var w = o.w || 210, h = o.h || 190, col = readable(o.color || C.amber);
    F.box(x - w / 2, y - h / 2, w, h, 26, { fill: 'rgba(14,26,44,0.94)', stroke: col, lineWidth: 3, alpha: a,
      shadow: { blur: 30, color: 'rgba(0,0,0,0.45)' } });
    F.text(label, x, y - h * 0.5 + 52, { size: 34, weight: 700, align: 'center', color: C.ink, alpha: a });
    F.text(String(value), x, y + h * 0.5 - 30, { size: 76, weight: 800, align: 'center', color: col, alpha: a });
  }
  // A numbered summary card: items = ['…', '…']; p reveals them in turn.
  function summary(head, items, x, y, w, p) {
    var n = items.length, rowH = 96, h = 150 + n * rowH;
    var a = F.clamp(p * 3);
    F.box(x, y, w, h, 34, { fill: 'rgba(12,22,38,0.9)', stroke: 'rgba(242,236,224,0.16)', lineWidth: 2, alpha: a,
      shadow: { blur: 60, color: 'rgba(0,0,0,0.5)' } });
    F.text(pretty(head), x + 56, y + 96, { size: 56, weight: 800, color: C.ink, alpha: a });
    items.forEach(function (it, i) {
      var q = F.clamp((p - 0.15 - i * (0.8 / n)) * n * 1.6);
      if (q <= 0) return;
      var yy = y + 150 + i * rowH + 50;
      F.circle(x + 84, yy - 14, 26, { fill: [C.amber, C.teal, C.pink, C.blue][i % 4], alpha: q });
      F.text(String(i + 1), x + 84, yy - 2, { size: 32, weight: 800, align: 'center', color: C.bg0, alpha: q });
      F.text(pretty(it), x + 134, yy, { size: 42, weight: 600, color: C.ink, alpha: q });   // "104^2" → 104²
    });
  }

  // ── layout by construction ─────────────────────────────────────────────────────────────────────────────────
  // The stage: the safe area between the title band (top) and the captions (bottom). Scene content is drawn in STAGE
  // coordinates, x 0..1600, y 0..600, and clipped there, so it can never cover a title or a caption.
  var STAGE = { x: 160, y: 255, w: 1600, h: 600 };
  function stage(fn, o) {
    o = o || {};
    var c = g();
    c.save();
    if (o.clip !== false) { c.beginPath(); c.rect(STAGE.x - 40, STAGE.y - 10, STAGE.w + 80, STAGE.h + 20); c.clip(); }
    c.translate(STAGE.x, STAGE.y);
    try { fn(); } finally { c.restore(); }
  }

  // ── optics ─────────────────────────────────────────────────────────────────────────────────────────────────
  // A glass beaker (side view) with liquid: rect of the outer glass; level 0..1 of liquid height.
  function beaker(x, y, w, h, o) {
    o = o || {};
    var c = g(), level = o.level === undefined ? 0.62 : o.level, liquid = o.liquid || C.water;
    var ly = y + h * (1 - level);
    // shadow on the table
    F.glow(x + w / 2, y + h + 6, w * 0.7, '#000000', 0.35);
    // liquid with depth gradient and meniscus
    c.save();
    F.rr(x + 10, y, w - 20, h - 10, [0, 0, 26, 26]); c.clip();
    var lg = c.createLinearGradient(0, ly, 0, y + h);
    lg.addColorStop(0, F.rgba(liquid, 0.55)); lg.addColorStop(1, F.rgba(liquid, 0.85));
    c.fillStyle = lg; c.fillRect(x, ly, w, h);
    c.fillStyle = 'rgba(255,255,255,0.22)'; c.fillRect(x, ly - 2, w, 5);
    c.restore();
    // glass body
    F.box(x, y, w, h, [6, 6, 34, 34], { fill: C.glass, stroke: C.glassEdge, lineWidth: 4 });
    // highlights
    F.line(x + 22, y + 24, x + 22, y + h - 40, { color: 'rgba(255,255,255,0.35)', width: 6, cap: 'round' });
    F.line(x + w - 26, y + 40, x + w - 26, y + h * 0.5, { color: 'rgba(255,255,255,0.12)', width: 4, cap: 'round' });
    // rim and ticks
    F.line(x - 6, y, x + w + 6, y, { color: C.glassEdge, width: 6, cap: 'round' });
    for (var i = 1; i <= 4; i++) F.line(x + w - 70, y + h * i / 5, x + w - 34, y + h * i / 5, { color: 'rgba(210,232,255,0.35)', width: 3 });
    return { x: x, y: y, w: w, h: h, surface: ly };
  }
  // A slab of a medium (top or bottom half of an optics diagram): name and a soft fill.
  function medium(rect, name, color, p, o) {
    o = o || {};
    var a = F.clamp(p);
    if (a <= 0) return;
    var c = g();
    c.save();
    c.globalAlpha = a;
    var mg = c.createLinearGradient(0, rect.y, 0, rect.y + rect.h);
    mg.addColorStop(0, F.rgba(color, o.top || 0.30)); mg.addColorStop(1, F.rgba(color, o.bottom || 0.55));
    c.fillStyle = mg; c.fillRect(rect.x, rect.y, rect.w, rect.h);
    c.restore();
    if (name) tag(name, o.labelX || Math.max(rect.x, 0) + 190, o.labelY || Math.max(rect.y, 0) + 80, a, { color: o.ink || C.ink });
  }
  // A glowing light ray along points (drawn on by p) with an arrowhead at its pen.
  function ray(points, p, o) {
    o = o || {};
    var col = o.color || C.amber;
    if (F.clamp(p) <= 0) return null;
    F.path(points, F.clamp(p), { color: col, width: o.width || 10, glow: o.glow === undefined ? 22 : o.glow, smooth: false });
    var pen = F.path(points, F.clamp(p), { color: '#fff7e6', width: (o.width || 10) * 0.35, smooth: false });
    // arrowhead at the middle of each finished segment
    for (var i = 1; i < points.length; i++) {
      var segDone = F.clamp(p * (points.length - 1) - (i - 1));
      if (segDone < 0.6) continue;
      var a = points[i - 1], b = points[i], mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
      var dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1;
      F.arrow(mx - dx / L * 30, my - dy / L * 30, mx + dx / L * 24, my + dy / L * 24, { color: col, width: 8, head: 30 });
    }
    return pen;
  }
  // The normal: a dashed line through (x, y) of half-length L, at angle (deg, 90 = vertical), with its tag.
  function normal(x, y, L, p, o) {
    o = o || {};
    var a = F.clamp(p);
    if (a <= 0) return;
    F.line(x, y - L * a, x, y + L * a, { color: 'rgba(242,236,224,0.7)', width: 4, dash: [16, 14] });
    if (o.label !== false) tag(o.label || 'Normal', x + (o.labelDx === undefined ? 100 : o.labelDx),
                               o.labelY || (y - L * a + 26), a, { size: 30 });
  }
  // An angle arc at vertex (x, y) between directions a1 and a2 (degrees, 0 = right, 90 = down) with a label.
  function angle(x, y, a1, a2, r, p, label, color, labelDeg, labelOff) {
    var q = F.clamp(p);
    if (q <= 0) return;
    var col = color || C.teal, s = a1 * Math.PI / 180, e = s + (a2 - a1) * Math.PI / 180 * q;
    var c = g();
    c.save(); c.strokeStyle = col; c.lineWidth = 6; c.lineCap = 'round';
    c.beginPath(); c.arc(x, y, r, Math.min(s, e), Math.max(s, e)); c.stroke(); c.restore();
    if (label && q > 0.6) {
      var mid = (labelDeg === undefined ? (a1 + a2) / 2 : labelDeg) * Math.PI / 180;
      var off = r + (labelOff || 96);
      F.text(label, x + Math.cos(mid) * off, y + Math.sin(mid) * off + 14,
        { size: 40, weight: 800, align: 'center', color: col, alpha: F.clamp((q - 0.6) * 2.5) });
    }
  }
  // Point on a ray from (x, y) at angle deg and distance d.
  function along(x, y, deg, d) { var r = deg * Math.PI / 180; return [x + Math.cos(r) * d, y + Math.sin(r) * d]; }

  // Snell's law, computed — never drawn by eye. Angles from the normal, in degrees; null = total internal reflection.
  function snell(iDeg, n1, n2) {
    var sr = n1 / n2 * Math.sin(iDeg * Math.PI / 180);
    return Math.abs(sr) > 1 ? null : Math.asin(sr) * 180 / Math.PI;
  }
  // A full refraction at a horizontal surface through (x, y): the incident ray arrives from upper-left (down = true:
  // light goes from the top medium n1 into the bottom medium n2) or from lower-left (down = false: bottom n1 -> top n2),
  // making angle iDeg with the normal; the refracted angle comes from Snell's law. Draws normal, both rays, both angle
  // arcs with their computed values. p: 0..1 build-up. Returns {r, pIn, pOut}.
  function refraction(x, y, iDeg, n1, n2, p, o) {
    o = o || {};
    var down = o.down !== false, len1 = o.len1 || 430, len2 = o.len2 || 430, q = F.clamp(p);
    var r = snell(iDeg, n1, n2);
    var dirIn = down ? 90 + iDeg : -90 - iDeg;                 // incident ray direction (pointing TO the surface)
    // incident ray comes from the side opposite to where it is heading
    var pIn = down ? along(x, y, -90 - iDeg, len1) : along(x, y, 90 + iDeg, len1);
    var pOut = r === null ? null : (down ? along(x, y, 90 - r, len2) : along(x, y, -90 + r, len2));
    // the Normal tag sits on the side of the normal the refracted ray does NOT go to (it ran into the ray)
    normal(x, y, Math.max(len1, len2) * 0.75, F.clamp(q * 3), { label: o.normalLabel === undefined ? 'Normal' : o.normalLabel,
                                                               labelDx: down ? 100 : -100 });
    // where the light WOULD go without bending: a faint dashed continuation of the incident ray, so a small bend
    // (water → glass, 45° → 39°) is unmistakable — it was misread as bending the wrong way
    var pStraight = along(x, y, Math.atan2(y - pIn[1], x - pIn[0]) * 180 / Math.PI, len2 * 1.05);
    if (pOut && o.straight !== false && q > 0.5)
      F.line(x, y, pStraight[0], pStraight[1], { color: 'rgba(242,236,224,0.62)', width: 3, dash: [10, 10], alpha: F.clamp((q - 0.5) * 3) });
    ray(pOut ? [pIn, [x, y], pOut] : [pIn, [x, y]], F.clamp((q - 0.15) * 1.6), { color: o.color || C.amber });
    var arcsP = F.clamp((q - 0.75) * 4);
    if (o.angles !== false && arcsP > 0) {
      // at the arcs only the letters i and r (they fit inside any wedge); a value placed out on the bisector was cut
      // off at the top of the stage or sat on a ray. The values go in two tags beside the diagram (o.values).
      if (down) {
        angle(x, y, -90 - iDeg, -90, 110, arcsP, 'i', C.amber, -90 - iDeg / 2, 34);
        if (r !== null) angle(x, y, 90 - r, 90, 130, arcsP, 'r', C.teal, 90 - r / 2, 34);
      } else {
        angle(x, y, 90, 90 + iDeg, 110, arcsP, 'i', C.amber, 90 + iDeg / 2, 34);
        if (r !== null) angle(x, y, -90, -90 + r, 130, arcsP, 'r', C.teal, -90 + r / 2, 34);
      }
      if (o.values) {                               // {x, yTop, yBottom}: the incident value in the incident's medium
        var iy = down ? o.values.yTop : o.values.yBottom, ry = down ? o.values.yBottom : o.values.yTop;
        tag('i = ' + Math.round(iDeg) + '°', o.values.x, iy, arcsP, { size: 40, color: C.amber });
        if (r !== null) tag('r = ' + Math.round(r) + '°', o.values.x, ry, arcsP, { size: 40, color: C.teal });
      }
    }
    return { r: r, pIn: pIn, pOut: pOut };
  }
  // A pencil standing in a beaker of water, seen from the side: the real pencil is a straight line from top (x0, y0)
  // to its tip (x1, y1); the part under the surface APPEARS raised (apparent depth = real depth x n_air / n_water,
  // 1 / 1.33), so it looks bent at the surface towards the surface. o.real: also show the real position faintly (0..1).
  function pencilInWater(x0, y0, x1, y1, surfaceY, p, o) {
    o = o || {};
    var q = F.clamp(p === undefined ? 1 : p), k = 1 / (o.n || 1.33);
    if (q <= 0) return;
    var t = (surfaceY - y0) / (y1 - y0), sx = x0 + (x1 - x0) * t;            // where the pencil meets the surface
    var appTip = [x1, surfaceY + (y1 - surfaceY) * k];                     // the tip looks shallower
    var w = o.width || 22, col = o.color || C.amber;
    if (o.real) F.line(sx, surfaceY, x1, y1, { color: 'rgba(242,236,224,0.5)', width: 4, dash: [12, 10], alpha: o.real * q });
    F.line(x0, y0, sx, surfaceY, { color: col, width: w, cap: 'round', alpha: q });
    F.line(sx, surfaceY, appTip[0], appTip[1], { color: col, width: w, cap: 'round', alpha: q });
    F.circle(appTip[0], appTip[1], w * 0.45, { fill: '#3a2a1a', alpha: q });   // the graphite tip
    return { bend: [sx, surfaceY], tip: appTip, realTip: [x1, y1] };
  }

  // ── chemistry ──────────────────────────────────────────────────────────────────────────────────────────────
  // A glossy atom: element symbol, base radius r, progress p (pops in), o.label to override the symbol.
  function atom(el, x, y, r, p, o) {
    o = o || {};
    var q = F.clamp(p === undefined ? 1 : p);
    if (q <= 0) return;
    var spec = ATOM[el] || ['#9aa4ad', 1, '#0b1420'], R = r * spec[1] * (F.E ? F.E.snappy(q) : q);
    if (!(R > 1)) return;                 // the springy ease undershoots below 0 at the start: nothing to draw yet
    var c = g();
    c.save();
    c.globalAlpha = Math.min(1, q * 1.5) * (o.alpha === undefined ? 1 : o.alpha);
    c.shadowColor = 'rgba(0,0,0,0.45)'; c.shadowBlur = R * 0.6; c.shadowOffsetY = R * 0.18;
    var rg = c.createRadialGradient(x - R * 0.3, y - R * 0.35, R * 0.05, x, y, R * 1.02);
    rg.addColorStop(0, F.mixColor(spec[0], '#ffffff', 0.35)); rg.addColorStop(0.3, spec[0]);
    rg.addColorStop(0.7, spec[0]); rg.addColorStop(1, F.mixColor(spec[0], '#000000', 0.42));   // flat centre: the symbol reads
    c.fillStyle = rg; c.beginPath(); c.arc(x, y, R, 0, Math.PI * 2); c.fill();
    c.shadowColor = 'transparent';
    c.fillStyle = 'rgba(255,255,255,0.55)';                      // specular dot, top-left rim, clear of the symbol
    c.beginPath(); c.ellipse(x - R * 0.52, y - R * 0.55, R * 0.16, R * 0.10, -0.7, 0, Math.PI * 2); c.fill();
    c.restore();
    var la = F.clamp((q - 0.75) * 4);                                 // the symbol arrives once the atom has grown
    if (R >= 19 && la > 0 && o.label !== false)         // >= 25 px letters (showtime's phone minimum), in a >= 38 px atom
      F.text(o.label || el, x, y + R * 0.32, { size: Math.max(25, R * 0.88), weight: 800, align: 'center', color: spec[2], alpha: la });
    if (o.glow) F.glow(x, y, R * 2.4, o.glow, 0.3);
  }
  // Molecule geometry (unit offsets): K.molecule('H2O', x, y, r, p, {rot}).
  var MOL = {
    H2: [['H', -0.62, 0], ['H', 0.62, 0]], O2: [['O', -0.78, 0], ['O', 0.78, 0]], N2: [['N', -0.78, 0], ['N', 0.78, 0]],
    Cl2: [['Cl', -0.82, 0], ['Cl', 0.82, 0]], H2O: [['O', 0, 0], ['H', -0.92, 0.62], ['H', 0.92, 0.62]],
    CO2: [['C', 0, 0], ['O', -1.5, 0], ['O', 1.5, 0]], CH4: [['C', 0, 0], ['H', -0.95, -0.7], ['H', 0.95, -0.7], ['H', -0.95, 0.75], ['H', 0.95, 0.75]],
    NH3: [['N', 0, 0], ['H', -0.95, 0.6], ['H', 0.95, 0.6], ['H', 0, -1.05]], HCl: [['H', -0.7, 0], ['Cl', 0.62, 0]],
    NaCl: [['Na', -0.7, 0], ['Cl', 0.7, 0]], O: [['O', 0, 0]], H: [['H', 0, 0]], C: [['C', 0, 0]],
  };
  function molecule(name, x, y, r, p, o) {
    o = o || {};
    var parts = MOL[name] || [[name, 0, 0]], rot = (o.rot || 0) * Math.PI / 180, q = F.clamp(p === undefined ? 1 : p);
    if (q <= 0) return;
    var pts = parts.map(function (a) {
      var dx = a[1] * r * 1.55, dy = a[2] * r * 1.55;
      return [a[0], x + dx * Math.cos(rot) - dy * Math.sin(rot), y + dx * Math.sin(rot) + dy * Math.cos(rot)];
    });
    for (var i = 1; i < pts.length; i++) {
      var hub = name === 'H2' || name === 'O2' || name === 'N2' || name === 'Cl2' || name === 'HCl' || name === 'NaCl' ? pts[i - 1] : pts[0];
      F.line(hub[1], hub[2], pts[i][1], pts[i][2], { color: 'rgba(242,236,224,0.55)', width: r * 0.22, cap: 'round', alpha: q });
    }
    pts.forEach(function (a, i) { atom(a[0], a[1], a[2], r, F.clamp(q * 1.4 - i * 0.12), { glow: o.glow, label: o.bare ? false : undefined }); });
    if (o.name) tag(o.name, x, y + r * 2.6, q, { size: 32 });
  }
  // Several molecules laid out neatly in rows centred on (cx, cy): K.group(['H2','H2','O2'], cx, cy, r, p, {cols}).
  // Each appears in turn as p goes 0..1 (or pass o.ps = [p1, p2, …] to time each one to its own word).
  // A molecule's half-extent along x (k = 1) or y (k = 2), in units of the atom radius r.
  function molExt(nm, k) {
    return (MOL[nm] || [[nm, 0, 0]]).reduce(function (m, at) {
      return Math.max(m, Math.abs(at[k]) * 1.55 + (ATOM[at[0]] || [0, 1])[1]); }, 0);
  }
  // A group's spacing and overall size in units of r: {dx, dy, w, h}.
  function groupUnits(names, cols, o) {
    o = o || {};
    var n = names.length || 1, rows = Math.ceil(n / cols);
    var wmax = Math.max.apply(null, names.map(function (nm) { return molExt(nm, 1); }).concat([1]));
    var hmax = Math.max.apply(null, names.map(function (nm) { return molExt(nm, 2); }).concat([1]));
    var dx = Math.max(o.gapX || 4.4, 2 * wmax + 1.3), dy = Math.max(o.gapY || 3.4, 2 * hmax + 1.3);
    return { dx: dx, dy: dy, w: (Math.min(n, cols) - 1) * dx + 2 * wmax, h: (rows - 1) * dy + 2 * hmax };
  }
  // The largest atom radius (<= rMax) at which the group fits a w x h box: content never spills out of its space.
  function fitR(names, cols, w, h, rMax, o) {
    var u = groupUnits(names, cols, o);
    return Math.max(8, Math.min(rMax, w / u.w, h / u.h));
  }
  function group(names, cx, cy, r, p, o) {
    o = o || {};
    var n = names.length, cols = o.cols || Math.min(n, 3), rows = Math.ceil(n / cols);
    // spacing from each molecule's REAL extent plus a clear gap: a fixed 4.4r equalled the width of H2O, so two
    // waters touched and read as one H-O-H-H-O-H chain
    var u = groupUnits(names, cols, o), dx = r * u.dx, dy = r * u.dy;
    names.forEach(function (nm, i) {
      var row = Math.floor(i / cols), col = i % cols, inRow = Math.min(cols, n - row * cols);
      var x = cx + (col - (inRow - 1) / 2) * dx, y = cy + (row - (rows - 1) / 2) * dy;
      var q = o.ps ? o.ps[i] : F.clamp(p * n - i);
      molecule(nm, x, y, r, q, { glow: o.glow, bare: o.bare });
    });
  }
  // A balance scale centred at (x, y): tilt -1..1 (left heavy .. right heavy); draws pans; leftFn/rightFn(px, py).
  var MASS = { H: 1, C: 12, N: 14, O: 16, Na: 23, Mg: 24, S: 32, Cl: 35.5, Ca: 40, Fe: 56, Cu: 63.5 };
  function massOf(list) {
    return (list || []).reduce(function (m, nm) {
      return m + (MOL[nm] || [[nm]]).reduce(function (a, at) { return a + (MASS[at[0]] || 10); }, 0);
    }, 0);
  }
  // Atoms in a list of molecules: countAtoms(['H2','H2','O2']) → {H: 4, O: 2} (counts are never typed by hand).
  function countAtoms(list) {
    var out = {};
    // keys in one fixed order (H first, then C, N, O, …): the count tiles keep the same colours in every scene
    ['H', 'C', 'N', 'O', 'Na', 'Mg', 'S', 'Cl', 'Ca', 'Fe', 'Cu'].forEach(function (el) {
      if ((list || []).some(function (nm) { return (MOL[nm] || [[nm]]).some(function (at) { return at[0] === el; }); })) out[el] = 0;
    });
    (list || []).forEach(function (nm) {
      (MOL[nm] || [[nm]]).forEach(function (at) { out[at[0]] = (out[at[0]] || 0) + 1; });
    });
    return out;
  }
  // K.balance(x, y, w, tilt, p, left, right): left / right are either functions (px, py) or molecule lists such as
  // ['H2', 'H2', 'O2'] — a list is laid out neatly on its pan, and tilt (pass null) comes from the real masses, so
  // equal sides sit level. o.ps / o.psR: per-molecule progress for the left / right lists.
  function balance(x, y, w, tilt, p, leftFn, rightFn, o) {
    o = o || {};
    var q = F.clamp(p === undefined ? 1 : p);
    if (q <= 0) return;
    if (Array.isArray(leftFn) || Array.isArray(rightFn)) {
      var L = Array.isArray(leftFn) ? leftFn : [], R = Array.isArray(rightFn) ? rightFn : [];
      if (tilt === null || tilt === undefined) {
        var mL = massOf(L), mR = massOf(R);
        tilt = mL + mR > 0 ? F.clamp((mR - mL) / Math.max(mL, mR), -1, 1) : 0;
      }
      var pan = function (list, ps) {
        if (!list.length) return null;
        return function (px, py) {
          // the molecules sit ON the pan, clear of the beam and its strings: one row when that is as big as two
          // (they rest on the pan), else two rows — sized to fit (three stacked up into the beam before)
          var o2 = { gapX: 5.0, gapY: 3.4 }, one = Math.min(list.length, 3), two = Math.min(list.length, 2);
          var cols = fitR(list, one, 420, 140, 40, o2) >= fitR(list, two, 420, 140, 40, o2) * 0.92 ? one : two;
          var r = fitR(list, cols, 420, 140, 40, o2), u = groupUnits(list, cols, o2);
          group(list, px, py - 8 - u.h * r / 2, r, 1, { cols: cols, ps: ps, gapX: 5.0, gapY: 3.4, bare: o.bare });
        };
      };
      leftFn = Array.isArray(leftFn) ? pan(L, o.ps) : leftFn;
      rightFn = Array.isArray(rightFn) ? pan(R, o.psR) : rightFn;
    }
    // pans hang 200 px under the beam and are 440 wide (room for two rows of molecules with readable atoms); the
    // tilt is gentle so the low pan stays clear of what is drawn below. o.scale shrinks the whole balance about
    // (x, y) for a small picture.
    var c0 = g(), sc = o.scale || 1;
    c0.save(); c0.translate(x, y); c0.scale(sc, sc); c0.translate(-x, -y);
    var ang = (tilt || 0) * 0.12, hx = Math.cos(ang) * w / 2, hy = Math.sin(ang) * w / 2;
    F.box(x - 20, y, 40, 300, 10, { fill: '#56637a', alpha: q });
    F.box(x - 150, y + 290, 300, 34, 16, { fill: '#56637a', alpha: q });
    F.line(x - hx, y - hy, x + hx, y + hy, { color: '#c9d2de', width: 14, cap: 'round', alpha: q });
    F.circle(x, y, 18, { fill: C.amber, alpha: q });
    [[x - hx, y - hy, leftFn], [x + hx, y + hy, rightFn]].forEach(function (s) {
      var px = s[0], py = s[1] + 200;
      F.line(s[0], s[1], px - 218, py, { color: 'rgba(201,210,222,0.55)', width: 3, alpha: q });   // to the pan's ends:
      F.line(s[0], s[1], px + 218, py, { color: 'rgba(201,210,222,0.55)', width: 3, alpha: q });   // around the load
      F.box(px - 220, py, 440, 24, 12, { fill: '#c9d2de', alpha: q });
      if (s[2]) s[2](px, py - 16);        // content sits ON the pan: draw it above (y decreasing)
    });
    c0.restore();
  }

  return { pretty: pretty, C: C, ATOM: ATOM, MOL: MOL, MASS: MASS, massOf: massOf, countAtoms: countAtoms, STAGE: STAGE, stage: stage, backdrop: backdrop, title: title, statement: statement, formula: formula, tag: tag,
           tile: tile, summary: summary, beaker: beaker, medium: medium, ray: ray, normal: normal, angle: angle,
           along: along, snell: snell, refraction: refraction, pencilInWater: pencilInWater, atom: atom, molecule: molecule, group: group, groupUnits: groupUnits, fitR: fitR, balance: balance };
})();
