/* Dextora scene recipes — a lesson is DATA (window.LESSON), drawn by recipes that are correct by construction:
 * layout on the clipped stage, sizes, camera, and the science itself (Snell's law, apparent depth, atom counts and
 * balance tilt from the molecule lists) are computed here, never written by the model. Load after kit.js and
 * voice/cues.js. Every time comes from a cue: a spoken word of the scene's line ("square", "square#2"), a number of
 * seconds from the scene start, or a fraction "40%" of the scene. */
'use strict';
var RECIPES = (function () {
  var F = Film, C = K.C;

  // ── cues ─────────────────────────────────────────────────────────────────────────────────────────────────────
  function norm(w) { return String(w).toLowerCase().replace(/[^a-z0-9ऀ-ॿ]/g, ''); }
  function cueTime(scene, c, fallbackFrac) {
    var L = VO.lines[scene.id], t0 = scene._t0, t1 = scene._t1;
    if (c === undefined || c === null || c === '') return t0 + (t1 - t0) * (fallbackFrac || 0);
    if (typeof c === 'number') return t0 + c;
    var s = String(c).trim();
    if (/^\d+(\.\d+)?%$/.test(s)) return t0 + (t1 - t0) * parseFloat(s) / 100;
    if (/^\d+(\.\d+)?s?$/.test(s)) return t0 + parseFloat(s);
    var m = s.split('#'), want = norm(m[0]), nth = m[1] ? parseInt(m[1], 10) : 1, seen = 0;
    var words = (VO.words && VO.words[scene.id]) || [];
    for (var i = 0; i < words.length; i++) {
      if (norm(words[i][0]) === want && ++seen === nth) return words[i][1] - 0.15;
    }
    for (i = 0; i < words.length; i++) if (norm(words[i][0]).indexOf(want) === 0) return words[i][1] - 0.15;
    return t0 + (t1 - t0) * (fallbackFrac || 0);       // unknown word: a sensible default, never an error
  }
  function seg(T, a, d, ease) { return F.seg(T, a, a + (d || 0.6), ease || 'outCubic'); }

  // ── shared pieces of a scene ────────────────────────────────────────────────────────────────────────────────
  // A slow camera push across the scene keeps every hold alive (qa reads a still >= 2.5 s as frozen).
  function withPush(scene, T, fn, focus) {
    var p = F.seg(T, scene._t0, scene._t1, 'inOutSine');
    var f = focus || [800, 300], z = 1 + 0.06 * p;
    var c = F.g;
    c.save();
    c.translate(f[0], f[1]); c.scale(z, z); c.translate(-f[0], -f[1]);
    try { fn(); } finally { c.restore(); }
  }
  function frame(scene, T, fn, focus) {
    K.title(scene.kicker || '', scene.title || '', seg(T, scene._t0 + 0.05, 0.6));
    K.stage(function () { withPush(scene, T, fn, focus); });
  }

  // Small visuals a generic recipe can show beside its text (box = [x, y, w, h] in stage coordinates).
  function visual(v, box, T, scene) {
    if (!v || !v.kind) return;
    var cx = box[0] + box[2] / 2, cy = box[1] + box[3] / 2, p = seg(T, cueTime(scene, v.at, 0.05), 0.8);
    if (v.kind === 'pencil') {
      // the pencil leans ~50° (where the apparent-depth kink is largest) and its real position shows dashed: a
      // steep pencil alone looked straight — the bend the narration talks about could not be seen
      var bw = Math.min(box[2] * 0.6, 340), bh = Math.min(box[3] * 0.85, 440), bx = cx - bw / 2 - 20, by = cy - bh / 2 + 30;
      var bk = K.beaker(bx, by, bw, bh, { level: 0.58 });
      K.pencilInWater(bx + bw * 1.05, by - bh * 0.08, bx + bw * 0.12, by + bh * 0.86, bk.surface, p, { real: v.real === false ? 0 : 0.8 });
    } else if (v.kind === 'refraction') {
      var y = cy;
      // a medium may come as a name ("Water") or as {name, n} (the refraction recipe's form): never print an object
      var mName = function (m, d) { return (m && typeof m === 'object') ? (m.name || d) : (m || d); };
      var mN = function (m, d) { return (m && typeof m === 'object' && m.n) ? m.n : d; };
      K.medium({ x: box[0], y: box[1], w: box[2], h: y - box[1] }, mName(v.top, 'Air'), C.blue, p, { top: 0.04, bottom: 0.1, labelX: box[0] + 110, labelY: box[1] + 50 });
      K.medium({ x: box[0], y: y, w: box[2], h: box[1] + box[3] - y }, mName(v.bottom, 'Water'), C.water, p, { labelX: box[0] + 120, labelY: box[1] + box[3] - 40 });
      if (v.incidentOnly) {                       // a question: show the light arriving, never the answer
        K.normal(cx, y, box[3] * 0.42, p, { label: false });
        K.ray([K.along(cx, y, -90 - (v.i || 40), box[3] * 0.48), [cx, y]], p, { color: C.amber });
        F.text('?', cx + 70, y + 80, { size: 72, weight: 800, align: 'center', color: C.amber, alpha: p });
      } else {
        K.refraction(cx, y, v.i || 40, v.n1 || mN(v.top, 1.0), v.n2 || mN(v.bottom, 1.33), p, { down: v.down !== false, len1: box[3] * 0.48, len2: box[3] * 0.46, normalLabel: false });
      }
    } else if (v.kind === 'molecules') {
      // sized to fit its box (width AND height): a 2-row group spilled off the stage top and onto the quiz question
      var list = v.list || ['H2O'], cols = Math.min(list.length, 3), r = K.fitR(list, cols, box[2] - 40, box[3] - 30, 54);
      K.group(list, cx, cy, r, p, { cols: cols });
    } else if (v.kind === 'balance') {
      // the full balance (1380 x ~560 with its pans) scaled to the box — a squeezed arm put the pans on the stand
      var bs = Math.min(1, (box[2] - 20) / 1380, (box[3] - 20) / 560);
      K.balance(cx, box[1] + 30 * bs + (box[3] - 560 * bs) / 2, 940, null, p, v.left || [], v.right || [], { scale: bs, bare: bs < 0.75 });
    } else if (v.kind === 'formula') {
      K.formula(v.text || '', cx, cy + 30, { size: v.size || 96, alpha: p });
    } else if (v.kind === 'beaker') {
      K.beaker(cx - 150, cy - 210, 300, 420, { level: v.level || 0.6 });
    }
  }

  // ── generic recipes ─────────────────────────────────────────────────────────────────────────────────────────
  var R = {};
  // hook: the puzzle — a big question on the left, a hero visual on the right.
  R.hook = function (s, T) {
    frame(s, T, function () {
      F.reveal(K.pretty(s.question), 40, 250, seg(T, cueTime(s, s.at, 0.04), 1.0), { size: 78, weight: 800, by: 'word', width: 780, lineHeight: 1.12 });
      if (s.sub) F.text(s.sub, 42, 470, { size: 40, weight: 600, color: C.teal, alpha: seg(T, cueTime(s, s.subAt, 0.35), 0.6) });
      visual(s.visual, [860, 0, 740, 600], T, s);
    }, [1000, 300]);
  };
  // statement: one key idea, big, with an optional visual.
  R.statement = function (s, T) {
    var hasV = s.visual && s.visual.kind;
    frame(s, T, function () {
      var x = hasV ? 40 : 800, align = hasV ? 'left' : 'center';
      F.reveal(K.pretty(s.text), x, 230, seg(T, cueTime(s, s.at, 0.04), 0.9), { size: 76, weight: 800, by: 'word', align: align, width: hasV ? 800 : 1400, lineHeight: 1.12 });
      if (s.sub) F.text(s.sub, x, 470, { size: 42, weight: 600, color: C.teal, align: align, alpha: seg(T, cueTime(s, s.subAt, 0.4), 0.6) });
      if (hasV) visual(s.visual, [880, 0, 720, 600], T, s);
    });
  };
  // compare: two columns (label, value, note), each revealed on its cue, optional verdict below.
  R.compare = function (s, T) {
    frame(s, T, function () {
      [s.left || {}, s.right || {}].forEach(function (c, i) {
        var x = i ? 1200 : 400, a = seg(T, cueTime(s, c.at, i ? 0.4 : 0.1), 0.6), col = i ? C.teal : C.amber;
        if (a <= 0) return;
        F.box(x - 330, 20, 660, 400, 34, { fill: 'rgba(14,26,44,0.88)', stroke: col, lineWidth: 3, alpha: a });
        F.text(c.label || '', x, 110, { size: 46, weight: 700, align: 'center', color: C.ink, alpha: a });
        K.formula(c.value || '', x, 260, { size: 92, color: col, alpha: a, maxWidth: 600 });
        if (c.note) F.text(c.note, x, 360, { size: 36, weight: 600, align: 'center', color: C.muted, alpha: a });
      });
      if (s.verdict) K.statement(s.verdict, 800, 530, seg(T, cueTime(s, s.verdictAt, 0.75), 0.6), { size: 56, color: C.amber });
    });
  };
  // steps: a worked example — lines of working appear on their cues (formulas through K.formula), a visual beside.
  R.steps = function (s, T) {
    var hasV = s.visual && s.visual.kind, lines = s.lines || [];
    frame(s, T, function () {
      var x = hasV ? 60 : 800, n = Math.max(1, lines.length), step = Math.min(118, 560 / n);
      lines.forEach(function (ln, i) {
        var a = seg(T, cueTime(s, ln.at, 0.1 + 0.8 * i / n), 0.5), y = 70 + step * (i + 0.7);
        var last = i === lines.length - 1 && s.highlightLast !== false;
        K.formula(ln.text || '', x, y, { size: Math.min(80, step * 0.68), align: hasV ? 'left' : 'center',
                                        color: last ? C.amber : C.ink, alpha: a, maxWidth: hasV ? 800 : 1480 });
      });
      if (hasV) visual(s.visual, [900, 0, 700, 600], T, s);
    });
  };
  // quiz: the question card is drawn by showtime (F.questionBeat, from showtime.json "questions"); a small visual on top.
  R.quiz = function (s, T) {
    if (!(s.visual && (s.visual.kind === 'refraction' || s.visual.kind === 'pencil' || s.visual.kind === 'beaker'))) {
      // no picture above the card: a wide soft light sweeps slowly across the WHOLE frame, behind everything, so
      // the pause keeps moving (a faint glyph alone changed too few pixels: showtime flagged dead air; a glow
      // clipped to the stage showed a lit rectangle)
      var u0 = (T - s._t0) / Math.max(1, s._t1 - s._t0), f0 = F.clamp((T - s._t0) * 2);
      var lx = -150 + 2220 * u0, gc = F.g, rg = gc.createRadialGradient(lx, 560, 20, lx, 560, 980);
      rg.addColorStop(0, 'rgba(255,190,90,' + (0.15 * f0).toFixed(3) + ')'); rg.addColorStop(1, 'rgba(255,190,90,0)');
      gc.save(); gc.fillStyle = rg; gc.fillRect(0, 0, 1920, 1080); gc.restore();
    }
    K.title(s.kicker || 'Your turn', s.title || 'Pause and think', seg(T, s._t0 + 0.05, 0.6));
    // the picture above a question must never answer it: a refraction shows only the arriving ray; molecules, a
    // balance or a formula (they showed 2H2 + O2 beside 2H2O) are left out — only setting pictures stay
    var kind = s.visual && s.visual.kind;
    var qv = kind === 'refraction' ? Object.assign({}, s.visual, { incidentOnly: true })
           : (kind === 'pencil' || kind === 'beaker') ? s.visual : null;
    var sts = s.statements || [];
    K.stage(function () { withPush(s, T, function () {
      if (sts.length) {                        // a statement-based question: the statements, numbered, above the card
        var ps = seg(T, s._t0 + 0.3, 0.6), yy = 10;
        sts.forEach(function (t, i) {
          var q = seg(T, s._t0 + 0.4 + i * 0.5, 0.6);
          if (q <= 0) return;
          F.box(180, yy, 1240, 74, 18, { fill: 'rgba(14,26,44,0.92)', stroke: 'rgba(255,174,82,0.6)', lineWidth: 2, alpha: q });
          F.text('Statement ' + (i + 1), 214, yy + 48, { size: 30, weight: 800, color: C.amber, alpha: q });
          var tt = K.pretty(t), fs = Math.max(26, Math.min(34, 34 * 960 / Math.max(1, F.measure(tt, { size: 34, weight: 650 }))));
          F.text(tt, 430, yy + 48, { size: fs, weight: 650, color: C.ink, alpha: q });   // shrinks to fit its box
          yy += 90;
        });
      } else if (qv) visual(qv, [450, 0, 700, 250], T, s);
      else {
        var u = (T - s._t0) / Math.max(1, s._t1 - s._t0), fade = F.clamp((T - s._t0) * 2);
        F.text('?', 800 + 40 * Math.sin(u * 5), 330 + 16 * Math.cos(u * 4), { size: 460, weight: 800, align: 'center', color: C.amber, alpha: 0.08 * fade });
      }
    }); });   // inside the stage, above the card
    // captions are off on the ask line: with a picture the card sits low, under it; without one it is centred
    F.questionBeat(T, 'q1', { label: s.label || 'Pause karke sochiye', y: (qv || sts.length) ? 770 : 560, size: 64, choiceSize: 40 });
  };
  // summary: numbered takeaways on a card, a visual beside.
  R.summary = function (s, T) {
    frame(s, T, function () {
      var items = s.items || [], n = items.length || 1, t0 = cueTime(s, s.at, 0.05);
      var p = F.seg(T, t0, t0 + Math.max(2.5, (s._t1 - t0) * 0.7));
      K.summary(s.head || 'Yaad rakhiye', items, 20, 20, s.visual && s.visual.kind ? 900 : 1560, p);
      if (s.visual && s.visual.kind) visual(s.visual, [960, 0, 640, 600], T, s);
    });
  };

  // ── physics recipes ─────────────────────────────────────────────────────────────────────────────────────────
  // refraction: two media, the normal, the rays and the computed angles, each step on its cue; optional speeds.
  R.refraction = function (s, T) {
    frame(s, T, function () {
      var y = 270, top = s.top || { name: 'Air', n: 1.0 }, bot = s.bottom || { name: 'Water', n: 1.33 };
      var down = s.down !== false, n1 = down ? top.n : bot.n, n2 = down ? bot.n : top.n;
      var pm = seg(T, Math.min(cueTime(s, s.mediaAt, 0.02), s._t0 + 0.15), 0.7);   // the setting: there from the start
      K.medium({ x: -60, y: -40, w: 1720, h: y + 40 }, top.name + (s.showN ? '  n = ' + top.n : ''), C.blue, pm,
               { top: 0.04, bottom: 0.12, labelX: 120, labelY: 30 });
      K.medium({ x: -60, y: y, w: 1720, h: 360 }, bot.name + (s.showN ? '  n = ' + bot.n : ''), C.water, pm,
               { labelX: 130, labelY: 560 });
      var tr = cueTime(s, s.rayAt, 0.2), ta = cueTime(s, s.anglesAt, 0.55);
      var p = F.clamp(F.seg(T, tr, tr + 1.6, 'inOutSine') * 0.75 + F.seg(T, ta, ta + 0.8) * 0.25);
      K.refraction(640, y, s.i || 45, n1, n2, p, { down: down, len1: 280, len2: 230, values: { x: 250, yTop: 160, yBottom: 420 } });
      if (s.speeds) {
        var a = seg(T, cueTime(s, s.speedsAt, 0.6), 0.6);
        K.tag(top.name + ': ' + (s.speeds.top || 'fast'), 1260, 130, a, { size: 34, color: C.blue });
        K.tag(bot.name + ': ' + (s.speeds.bottom || 'slower'), 1260, 450, a, { size: 34, color: C.teal });
      }
      if (s.rule) K.tag(s.rule, 1260, 300, seg(T, cueTime(s, s.ruleAt, 0.8), 0.6), { size: 38, color: C.amber });
    }, [640, 300]);
  };
  // pencil: the bent-pencil illusion, computed (apparent depth), with the real position on its cue.
  R.pencil = function (s, T) {
    frame(s, T, function () {
      var bx = 500, by = 40, bw = 420, bh = 540;
      var bk = K.beaker(bx, by, bw, bh, { level: 0.58 });
      var pp = seg(T, cueTime(s, s.pencilAt, 0.03), 0.7), pr = seg(T, cueTime(s, s.realAt, 0.6), 0.7);
      var pc = K.pencilInWater(bx + bw * 1.05, by - 40, bx + bw * 0.12, by + bh * 0.86, bk.surface, pp, { real: pr * 0.85 });
      if (pr > 0 && pc) {
        K.tag(s.realLabel || 'Real position', bx - 120, pc.realTip[1] - 10, pr, { size: 32 });
        K.tag(s.seenLabel || 'Looks raised', bx + bw + 160, pc.tip[1] + 40, pr, { size: 32, color: C.amber });
      }
      if (s.note) K.tag(s.note, 1260, 330, seg(T, cueTime(s, s.noteAt, 0.4), 0.6), { size: 34, color: C.teal });
    }, [710, 300]);
  };

  // ── chemistry recipes ───────────────────────────────────────────────────────────────────────────────────────
  function stateAt(s, T) {               // the latest state whose cue has passed (molecule lists), and its progress
    var st = s.states || [], cur = st[0] || { left: [], right: [] }, t = cueTime(s, cur.at, 0);
    for (var i = 1; i < st.length; i++) { var ti = cueTime(s, st[i].at, i / st.length); if (T >= ti) { cur = st[i]; t = ti; } }
    return { st: cur, p: F.seg(T, t, t + 0.6, 'outCubic') };
  }
  function counts(list, x, y, p, els) {
    var c = K.countAtoms(list), keys = els || Object.keys(c);
    keys.forEach(function (el, i) {
      K.tile(el, c[el] || 0, x + (i - (keys.length - 1) / 2) * 210, y, p, { color: [C.blue, C.pink, C.green, C.violet][i % 4], w: 180, h: 150 });
    });
  }
  // balance: molecule lists on a balance that tilts by real mass (level when balanced), atom counts underneath.
  R.balance = function (s, T) {
    frame(s, T, function () {
      var cur = stateAt(s, T), st = cur.st, show = seg(T, cueTime(s, s.at, 0.02), 0.7);
      var els = Object.keys(K.countAtoms((st.left || []).concat(st.right || [])));
      K.balance(800, 60, 940, null, show, st.left || [], st.right || []);
      if (s.counts !== false) {
        var pc = seg(T, cueTime(s, s.countsAt, 0.3), 0.6);
        var ty = s.equation ? 425 : 455;            // under the lowest pan (it hangs to ~350 when tilted)
        counts(st.left || [], 330, ty, pc, els); counts(st.right || [], 1270, ty, pc, els);
      }
      // baseline 550, not 590: the subscripts hang below it and the stage clip (plus the camera push) cut them —
      // "O2" read as "O,"
      if (s.equation) K.formula(s.equation, 800, 562, { size: 54, alpha: seg(T, cueTime(s, s.equationAt, 0.7), 0.6), maxWidth: 700 });
    }, [800, 280]);
  };
  // count: reactants | products columns with their molecules and atom counts, states on cues.
  R.count = function (s, T) {
    frame(s, T, function () {
      var cur = stateAt(s, T), st = cur.st, show = seg(T, cueTime(s, s.at, 0.02), 0.7);
      var els = Object.keys(K.countAtoms((st.left || []).concat(st.right || [])));
      F.line(800, 10, 800, 560, { color: 'rgba(242,236,224,0.25)', width: 3, dash: [14, 12], alpha: show });
      F.text(s.leftLabel || 'Reactants', 400, 40, { size: 40, weight: 700, align: 'center', color: C.muted, alpha: show });
      F.text(s.rightLabel || 'Products', 1200, 40, { size: 40, weight: 700, align: 'center', color: C.muted, alpha: show });
      var nl = (st.left || []).length, nr = (st.right || []).length;
      // each side's molecules fit the band between the column label and the count tiles (y 75..335)
      var cl = Math.min(nl, 3) || 1, cr = Math.min(nr, 3) || 1;
      K.group(st.left || [], 400, 205, K.fitR(st.left || [], cl, 680, 255, 56), 1, { cols: cl, ps: (st.left || []).map(function () { return show; }) });
      K.group(st.right || [], 1200, 205, K.fitR(st.right || [], cr, 680, 255, 56), 1, { cols: cr, ps: (st.right || []).map(function () { return cur.p * show; }) });
      if (s.counts !== false) {
        var pc = seg(T, cueTime(s, s.countsAt, 0.3), 0.6);
        counts(st.left || [], 400, 460, pc, els); counts(st.right || [], 1200, 460, pc, els);
      }
    });
  };
  // regroup: the reaction itself — every atom of the reactants flies to its place in the products.
  R.regroup = function (s, T) {
    frame(s, T, function () {
      var from = s.from || ['H2', 'H2', 'O2'], to = s.to || ['H2O', 'H2O'], r = 46;
      var place = function (list, cx) {                 // atom positions (element, x, y) of a laid-out list
        var out = [], cols = Math.min(list.length, 2), dx = r * 5.2, dy = r * 4;
        list.forEach(function (nm, i) {
          var row = Math.floor(i / cols), col = i % cols, inRow = Math.min(cols, list.length - row * cols);
          var x = cx + (col - (inRow - 1) / 2) * dx, y = 230 + (row - (Math.ceil(list.length / cols) - 1) / 2) * dy;
          (K.MOL[nm] || [[nm, 0, 0]]).forEach(function (a) { out.push([a[0], x + a[1] * r * 1.55, y + a[2] * r * 1.55]); });
        });
        return out;
      };
      var tq = cueTime(s, s.at, 0.25) + 0.6;
      var A = place(from, 330), B = place(to, 1270), q = F.seg(T, tq, tq + 3.0, 'inOutCubic');
      var lab = seg(T, s._t0 + 0.2, 0.6);
      F.text(s.fromLabel || 'Reactants', 330, 30, { size: 40, weight: 700, align: 'center', color: C.muted, alpha: lab });
      F.text(s.toLabel || 'Products', 1270, 30, { size: 40, weight: 700, align: 'center', color: C.muted, alpha: lab });
      var used = B.map(function () { return false; });
      F.arrow(700, 230, 900, 230, { color: C.amber, width: 8, head: 26, p: seg(T, cueTime(s, s.arrowAt, 0.1), 0.6) });
      A.forEach(function (a) {                          // each atom goes to the nearest free place of its element
        var j = -1, best = 1e9;
        B.forEach(function (b, k) { if (!used[k] && b[0] === a[0]) { var d = Math.abs(b[1] - a[1]) + Math.abs(b[2] - a[2]); if (d < best) { best = d; j = k; } } });
        if (j >= 0) used[j] = true;
        var b = j >= 0 ? B[j] : a, x = F.lerp(a[1], b[1], q), y = F.lerp(a[2], b[2], q) - Math.sin(q * Math.PI) * 120;
        K.atom(a[0], x, y, r, 1);
      });
      var lbl = seg(T, tq + 3.0, 0.6);
      K.formula(s.equation || '', 800, 560, { size: 72, alpha: Math.max(lbl, seg(T, cueTime(s, s.equationAt, 0.85), 0.6)) });
    }, [800, 260]);
  };
  // equation: one big equation whose stages appear on cues ('? H2 + ? O2 -> ? H2O' then '2H2 + O2 -> 2H2O').
  R.equation = function (s, T) {
    frame(s, T, function () {
      var st = s.stages || [{ text: s.text || '' }], cur = st[0], tc = cueTime(s, cur.at, 0.03);
      for (var i = 1; i < st.length; i++) { var ti = cueTime(s, st[i].at, i / st.length); if (T >= ti) { cur = st[i]; tc = ti; } }
      var a = seg(T, tc, 0.45);
      K.formula(cur.text || '', 800, 300, { size: 120, alpha: a, color: cur.done ? C.green : C.ink });
      if (cur.note) F.text(cur.note, 800, 440, { size: 44, weight: 600, align: 'center', color: C.teal, alpha: a });
    });
  };

  // ── maths recipes ──────────────────────────────────────────────────────────────────────────────────────────
  function stageNow(s, T, list, frac) {     // index of the latest stage whose cue has passed
    var k = -1;
    (list || []).forEach(function (st, i) { if (T >= cueTime(s, st.at, (frac || 0) + i * 0.18)) k = i; });
    return k;
  }
  // area_model: a square of side a + b split into a², ab, ab, b² — stages: 'square', 'split', 'parts', 'numbers'
  // (numbers needs numeric: {a, b}); the identity builds on the right at formulaAt, the numeric check at numbersAt.
  R.area_model = function (s, T) {
    frame(s, T, function () {
      var A = s.a || 'a', B = s.b || 'b', num = s.numeric, fa = num ? num.a / (num.a + num.b) : (s.split || 0.68);
      fa = Math.min(0.8, Math.max(0.55, fa));                       // drawn proportion stays readable
      var side = s.formula === false && !num, S = side ? 520 : 500, x0 = side ? 800 - S / 2 : 150, y0 = 60;
      var xa = x0 + S * fa, ya = y0 + S * fa;
      var names = (s.stages || []).map(function (st) { return st.show; });
      var cur = stageNow(s, T, s.stages || [{ show: 'square' }]), show = function (w) {
        var i = names.indexOf(w); return i >= 0 && i <= cur ? seg(T, cueTime(s, s.stages[i].at, 0), 0.7) : 0; };
      var pSq = Math.max(show('square'), show('split'), show('parts'), show('numbers'));
      var pSplit = Math.max(show('split'), show('parts'), show('numbers')), pParts = Math.max(show('parts'), show('numbers'));
      var pNum = show('numbers');
      var cells = [[x0, y0, xa - x0, ya - y0, C.blue, A + '^2', num ? String(num.a * num.a) : ''],
                   [xa, y0, x0 + S - xa, ya - y0, C.pink, A + B, num ? String(num.a * num.b) : ''],
                   [x0, ya, xa - x0, y0 + S - ya, C.pink, A + B, num ? String(num.a * num.b) : ''],
                   [xa, ya, x0 + S - xa, y0 + S - ya, C.green, B + '^2', num ? String(num.b * num.b) : '']];
      cells.forEach(function (c) {
        if (pParts > 0) F.box(c[0], c[1], c[2], c[3], 4, { fill: F.rgba(c[4], 0.32), alpha: pParts });
        var cx = c[0] + c[2] / 2, cy = c[1] + c[3] / 2 + 26, small = Math.min(c[2], c[3]);
        var sz = Math.min(72, small * 0.5);
        // the symbol leaves BEFORE its number arrives (a crossfade put "a^2" and "10000" on top of each other)
        var outA = Math.max(0, 1 - 2 * pNum), inN = Math.max(0, 2 * pNum - 1);
        // the label is a light tint of its cell's colour: the pure colour on its own tinted fill was 3.5:1 (needs 4.5:1)
        if (pParts > 0 && outA > 0) K.formula(c[5], cx, cy, { size: sz, color: F.mixColor(c[4], '#ffffff', 0.6), alpha: pParts * outA, maxWidth: c[2] - 16 });
        if (inN > 0) K.formula(c[6], cx, cy, { size: sz * 0.9, color: K.C.ink, alpha: inN, maxWidth: c[2] - 16 });
      });
      F.box(x0, y0, S, S, 6, { stroke: C.ink, lineWidth: 5, alpha: pSq });
      if (pSplit > 0) {
        F.line(xa, y0, xa, y0 + S, { color: C.ink, width: 4, alpha: pSplit });
        F.line(x0, ya, x0 + S, ya, { color: C.ink, width: 4, alpha: pSplit });
      }
      // side labels: a + b on the square, then a | b on the split
      var lab = function (txt, x, y, a, col) { if (a > 0) K.formula(txt, x, y, { size: 52, color: col || C.ink, alpha: a }); };
      // side labels: symbols, then (one after the other, never overlapping) their numbers
      var sideOut = num ? Math.max(0, 1 - 2 * pNum) : 1, sideIn = num ? Math.max(0, 2 * pNum - 1) : 0;
      var side2 = function (sym, n, x, y, a, col) { lab(sym, x, y, a * sideOut, col); if (sideIn > 0) lab(n, x, y, a * sideIn, col); };
      // "a + b" over the whole side leaves BEFORE "a" and "b" arrive over its parts (they overlapped as "33+2 2")
      var whole = pSq * Math.max(0, 1 - 2 * pSplit), parts = Math.max(0, 2 * pSplit - 1);
      side2(A + ' + ' + B, num ? String(num.a + num.b) : '', x0 + S / 2, y0 - 14, whole, C.amber);
      side2(A, num ? String(num.a) : '', (x0 + xa) / 2, y0 - 14, parts, C.blue);
      side2(B, num ? String(num.b) : '', (xa + x0 + S) / 2, y0 - 14, parts, C.green);
      side2(A, num ? String(num.a) : '', x0 - 56, (y0 + ya) / 2 + 18, parts, C.blue);
      side2(B, num ? String(num.b) : '', x0 - 56, (ya + y0 + S) / 2 + 18, parts, C.green);
      // the identity, then the numeric check, on the right
      var pf = seg(T, cueTime(s, s.formulaAt, 0.75), 0.7);
      if (s.formula !== false) K.formula(s.formula || '(' + A + ' + ' + B + ')^2 = ' + A + '^2 + 2' + A + B + ' + ' + B + '^2',
                                         1170, 230, { size: 70, color: C.amber, alpha: pf, maxWidth: 820 });
      if (num) {
        var pn = seg(T, cueTime(s, s.numbersAt, 0.85), 0.7), tot = (num.a + num.b) * (num.a + num.b);
        K.formula((num.a + num.b) + '^2 = ' + (num.a * num.a) + ' + ' + (2 * num.a * num.b) + ' + ' + (num.b * num.b), 1170, 360,
                  { size: 58, alpha: pn, maxWidth: 820 });
        K.formula('= ' + tot, 1170, 470, { size: 84, color: C.green, alpha: seg(T, cueTime(s, s.numbersAt, 0.85) + 1.2, 0.6) });
      }
    }, [600, 300]);
  };
  // triangle: a right triangle with sides a, b (numbers) and c computed; optional squares on the sides (Pythagoras).
  R.triangle = function (s, T) {
    frame(s, T, function () {
      var a = s.a || 3, b = s.b || 4, c = Math.sqrt(a * a + b * b), k = Math.min(300 / a, 420 / b, 70);
      var P = [520, 420], Q = [520 + b * k, 420], Rr = [520, 420 - a * k];        // right angle at P
      var pt = seg(T, cueTime(s, s.at, 0.03), 0.9);
      F.path([P, Q, Rr, P], pt, { color: C.ink, width: 6 });
      F.box(P[0], P[1] - 34, 34, 34, 0, { stroke: C.ink, lineWidth: 3, alpha: pt });
      var ps = seg(T, cueTime(s, s.squaresAt, 0.4), 0.8);
      if (s.squares && ps > 0) {
        F.box(P[0], P[1], b * k, b * k, 4, { fill: F.rgba(C.blue, 0.28), stroke: C.blue, lineWidth: 3, alpha: ps });
        F.box(P[0] - a * k, P[1] - a * k, a * k, a * k, 4, { fill: F.rgba(C.green, 0.28), stroke: C.green, lineWidth: 3, alpha: ps });
      }
      var pl = seg(T, cueTime(s, s.labelsAt, 0.2), 0.6);
      K.tag((s.bLabel || 'b') + ' = ' + b, (P[0] + Q[0]) / 2, P[1] + (s.squares ? b * k / 2 : 50), pl, { color: C.blue });
      K.tag((s.aLabel || 'a') + ' = ' + a, P[0] - (s.squares ? a * k / 2 : 70), (P[1] + Rr[1]) / 2, pl, { color: C.green });
      var pc = seg(T, cueTime(s, s.cAt, 0.6), 0.6);
      K.tag('c = ' + (Number.isInteger(c) ? c : c.toFixed(2)), (Q[0] + Rr[0]) / 2 + 70, (Q[1] + Rr[1]) / 2 - 30, pc, { color: C.amber });
      if (s.formula !== false) K.formula(s.formula || 'a^2 + b^2 = c^2', 1260, 200, { size: 76, color: C.amber, alpha: seg(T, cueTime(s, s.formulaAt, 0.5), 0.6) });
      if (s.check !== false) K.formula(a + '^2 + ' + b + '^2 = ' + (a * a + b * b), 1260, 330, { size: 60, alpha: seg(T, cueTime(s, s.cAt, 0.6), 0.6), maxWidth: 600 });
    }, [700, 260]);
  };
  // number_line: a number line from..to with marked points and jumps (arcs) on their cues.
  R.number_line = function (s, T) {
    frame(s, T, function () {
      var lo = s.from === undefined ? 0 : s.from, hi = s.to === undefined ? 10 : s.to, X = function (v) { return 120 + (v - lo) / (hi - lo) * 1360; };
      var p = seg(T, cueTime(s, s.at, 0.03), 0.8), y = 360;
      F.arrow(80, y, 1540, y, { color: C.ink, width: 5, head: 24, p: p });
      var step = s.step || Math.max(1, Math.round((hi - lo) / 10));
      for (var v = lo; v <= hi + 1e-9; v += step) {
        F.line(X(v), y - 14, X(v), y + 14, { color: C.muted, width: 3, alpha: p });
        F.text(String(+v.toFixed(3)), X(v), y + 62, { size: 36, align: 'center', color: C.muted, alpha: p });
      }
      (s.jumps || []).forEach(function (j, i) {
        var pj = F.seg(T, cueTime(s, j.at, 0.2 + i * 0.12), cueTime(s, j.at, 0.2 + i * 0.12) + 0.9, 'inOutCubic');
        if (pj <= 0) return;
        var x1 = X(j.from), x2 = X(j.to), h = Math.min(170, Math.abs(x2 - x1) * 0.45), pts = [];
        for (var k = 0; k <= 30; k++) { var u = k / 30; pts.push([x1 + (x2 - x1) * u, y - Math.sin(u * Math.PI) * h]); }
        F.path(pts, pj, { color: C.amber, width: 6, head: 10 });
        if (j.label) K.tag(j.label, (x1 + x2) / 2, y - h - 46, pj, { color: C.amber, size: 32 });
      });
      (s.marks || []).forEach(function (m, i) {
        var pm = seg(T, cueTime(s, m.at, 0.3 + i * 0.1), 0.5);
        F.circle(X(m.v), y, 16 * pm, { fill: C.teal });
        if (m.label) K.tag(m.label, X(m.v), y + 130, pm, { color: C.teal, size: 32 });
      });
    });
  };
  // graph: y = f(x) on axes (expression in x: digits, + - * / ^ ( ), sin cos tan sqrt abs, pi), points on cues.
  function compile(expr) {
    var e = String(expr || 'x').replace(/\s+/g, '');
    if (!/^([0-9x.+\-*\/^(),]|sin|cos|tan|sqrt|abs|pi)+$/.test(e)) return function () { return NaN; };
    e = e.replace(/\^/g, '**').replace(/(sin|cos|tan|sqrt|abs)/g, 'Math.$1').replace(/pi/g, 'Math.PI');
    try { return new Function('x', 'return ' + e + ';'); } catch (err) { return function () { return NaN; }; }
  }
  R.graph = function (s, T) {
    frame(s, T, function () {
      var f = compile(s.fn), x0 = s.xmin === undefined ? -5 : s.xmin, x1 = s.xmax === undefined ? 5 : s.xmax;
      var y0 = s.ymin === undefined ? -5 : s.ymin, y1 = s.ymax === undefined ? 5 : s.ymax;
      var box = [120, 20, 1000, 560], X = function (v) { return box[0] + (v - x0) / (x1 - x0) * box[2]; },
          Y = function (v) { return box[1] + box[3] - (v - y0) / (y1 - y0) * box[3]; };
      var pa = seg(T, cueTime(s, s.at, 0.02), 0.6);
      F.arrow(box[0], Y(0), box[0] + box[2] + 20, Y(0), { color: C.muted, width: 3, head: 18, p: pa });
      F.arrow(X(0), box[1] + box[3], X(0), box[1] - 10, { color: C.muted, width: 3, head: 18, p: pa });
      var pts = [];
      for (var i = 0; i <= 200; i++) { var xv = x0 + (x1 - x0) * i / 200, yv = f(xv); if (isFinite(yv) && yv >= y0 - 1 && yv <= y1 + 1) pts.push([X(xv), Y(Math.max(y0, Math.min(y1, yv)))]); }
      var tp = cueTime(s, s.plotAt, 0.15);
      F.path(pts, F.seg(T, tp, tp + 1.8, 'inOutSine'), { color: C.amber, width: 7, glow: 14 });
      if (s.label) K.formula(s.label, 1370, 140, { size: 66, color: C.amber, alpha: seg(T, cueTime(s, s.labelAt, 0.3), 0.6), maxWidth: 420 });
      (s.points || []).forEach(function (pt, i) {
        var pp = seg(T, cueTime(s, pt.at, 0.4 + i * 0.12), 0.5), yv = f(pt.x);
        if (!isFinite(yv)) return;
        F.circle(X(pt.x), Y(yv), 14 * pp, { fill: C.teal });
        K.tag('(' + pt.x + ', ' + (+yv.toFixed(2)) + ')', X(pt.x) + 110, Y(yv) - 40, pp, { size: 30, color: C.teal });
      });
    }, [620, 300]);
  };

  // ── the film ───────────────────────────────────────────────────────────────────────────────────────────────
  function draw(T, g, Fm) {
    K.backdrop(T, { floor: 880 });
    var scenes = (window.LESSON && LESSON.scenes) || [], ids = Object.keys(VO.lines);
    var seq = scenes.map(function (s, i) {
      var L = VO.lines[s.id] || {}, nextId = ids[ids.indexOf(s.id) + 1];
      s._t0 = i === 0 ? 0 : (L.start || 0);
      s._t1 = nextId ? VO.lines[nextId].start : VO.duration;
      var fn = R[s.recipe] || R.statement;
      return { t0: s._t0, t1: s._t1, draw: function () { fn(s, T); },
               in: i === 0 ? undefined : { type: s.transition === 'cut' ? 'cut' : 'fade', dur: 0.5 } };
    });
    F.sequence(T, seq);
  }
  return { draw: draw, R: R, cueTime: cueTime, seg: seg, frame: frame, withPush: withPush };   // shared with upsc_recipes.js
})();
function drawFilm(T, g, F) { RECIPES.draw(T, g, F); }
