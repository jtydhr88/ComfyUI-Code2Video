(() => {
  'use strict';
  const { easingFn, clamp01, resolve } = c2v.util;
  const seg = g => new Intl.Segmenter(undefined, { granularity: g });
  const GRAPHEME = seg('grapheme'), WORD = seg('word');
  const WS = /^\s+$/;
  const SCRAMBLE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';

  const PRESETS = {
    none: { hidden: {}, easing: 'easeOutCubic' },
    rise: { hidden: { opacity: 0, dy: 0.6 }, easing: 'easeOutCubic' },
    drop: { hidden: { opacity: 0, dy: -0.6 }, easing: 'easeOutCubic' },
    fade: { hidden: { opacity: 0 }, easing: 'easeOutQuad' },
    scale: { hidden: { opacity: 0, scale: 0 }, easing: 'easeOutBack' },
    blur: { hidden: { opacity: 0, blur: 0.25 }, easing: 'easeOutQuad' },
    rotate: { hidden: { opacity: 0, rotation: -90, dy: 0.3 }, easing: 'easeOutBack' },
    flip: { hidden: { opacity: 0, rotation_x: 90 }, easing: 'easeOutCubic' },
    wave: { hidden: {}, easing: 'linear' },
    typewriter: { hidden: {}, easing: 'linear' },
    scramble: { hidden: {}, easing: 'linear' },
  };
  const IDENT = { opacity: 1, scale: 1, dx: 0, dy: 0, rotation: 0, rotation_x: 0, rotation_y: 0, blur: 0, z: 0, fill_opacity: 1 };
  const DIST = new Set(['dx', 'dy', 'blur', 'rotation', 'rotation_x', 'rotation_y', 'z']);
  const MUL = new Set(['opacity', 'scale', 'fill_opacity']);
  const ALIAS = { x: 'dx', y: 'dy' };

  const textOf = (p, ctx) => String(p.text ?? '').replace(/\r\n?/g, '\n').replace(/\{frame\}/g, ctx.frame).replace(/\{time\}/g, ctx.time.toFixed(2));

  const measureLines = (el, text, gs, mk) => {
    const m = document.createElement('div');
    m.className = 'c2v-layer';
    m.style.cssText = el.style.cssText;
    Object.assign(m.style, { position: 'absolute', left: '0px', top: '0px', transform: 'none', filter: 'none', clipPath: 'none', visibility: 'hidden', display: '' });
    const at = [];
    if (mk) {
      let pos = 0;
      for (const r of mk.runs) {
        const s = document.createElement('span');
        s.textContent = r.t;
        c2v.textUtil.markCss(s.style, r.a, mk.p, mk.H, false);
        m.appendChild(s);
        at.push([pos, s.firstChild]);
        pos += r.t.length;
      }
    } else {
      m.textContent = text;
      at.push([0, m.firstChild]);
    }
    const where = (i, end) => { let k = at.length - 1; while (k > 0 && (end ? at[k][0] >= i : at[k][0] > i)) k--; return [at[k][1], i - at[k][0]]; };
    document.body.appendChild(m);
    const node = m.firstChild, range = document.createRange();
    const lines = [];
    let line = 0, top = null, h = 0;
    for (const g of gs) {
      if (g.s === '\n') { lines.push(line); line++; top = null; continue; }
      if (!WS.test(g.s) && node) {
        range.setStart(...where(g.i, false));
        range.setEnd(...where(g.i + g.s.length, true));
        const r = range.getClientRects()[0];
        if (r) {
          if (top != null && r.top > top + Math.max(h, r.height) * 0.5) line++;
          top = r.top; h = r.height;
        }
      }
      lines.push(line);
    }
    m.remove();
    return lines;
  };

  const span = (cls, inline) => {
    const s = document.createElement('span');
    s.className = cls;
    if (inline) s.style.display = 'inline-block';
    return s;
  };

  const build = (el, text, splits, wrap, mk) => {
    const marks = [];
    if (mk) for (const r of mk.runs) for (let k = 0; k < r.t.length; k++) marks.push(r.a);
    const css = (s, a, deco) => { if (Object.keys(a).length) c2v.textUtil.markCss(s.style, a, mk.p, mk.H, deco); return s; };
    const gs = [];
    for (const x of GRAPHEME.segment(text)) gs.push({ s: x.segment, i: x.index });
    let w = -1, wi = 0;
    const wordOf = new Int32Array(gs.length);
    let gi = 0;
    for (const x of WORD.segment(text)) {
      const sp = WS.test(x.segment);
      if (!sp && (x.isWordLike || w < 0 || wi === 0)) w++;
      wi = sp ? 0 : wi + 1;
      while (gi < gs.length && gs[gi].i < x.index + x.segment.length) wordOf[gi++] = sp ? -1 : w;
    }
    const lineOf = measureLines(el, text, gs, mk);
    const chars = splits.has('char'), words = chars || splits.has('word');
    const root = document.createElement('div');
    root.className = 'c2v-ta';
    const out = { root, lines: [], words: [], chars: [], all: [] };
    let lineEl = null, wordEl = null, curLine = -1, curWord = -2, pendingWs = [], hardBreak = false;
    const flushWs = keep => {
      if (keep && lineEl) {
        for (const [s, a] of pendingWs) {
          const n = a ? css(document.createElement('span'), a, false) : document.createTextNode(s);
          if (a) n.textContent = s;
          lineEl.appendChild(n);
        }
      }
      pendingWs = [];
    };
    const newLine = () => {
      lineEl = document.createElement('div');
      lineEl.className = 'c2v-ta-line';
      lineEl.style.whiteSpace = 'pre';
      root.appendChild(lineEl);
    };
    gs.forEach((g, k) => {
      if (g.s === '\n') {
        if (lineOf[k] !== curLine) { flushWs(true); curLine = lineOf[k]; newLine(); lineEl.textContent = '\u200b'; }
        hardBreak = true;
        out.all.push(null);
        return;
      }
      if (lineOf[k] !== curLine) {
        flushWs(!wrap || hardBreak);
        hardBreak = false;
        curLine = lineOf[k];
        newLine();
        out.lines.push({ el: lineEl, gs: [] });
        curWord = -2;
      }
      if (WS.test(g.s)) { pendingWs.push([g.s, mk && Object.keys(marks[g.i]).length ? marks[g.i] : null]); curWord = -2; out.all.push(null); return; }
      flushWs(true);
      if (wordOf[k] !== curWord) {
        curWord = wordOf[k];
        wordEl = span('c2v-ta-word', words);
        lineEl.appendChild(wordEl);
        out.words.push({ el: wordEl, gs: [] });
      }
      const c = span('c2v-ta-char', chars);
      const t = mk && Object.keys(marks[g.i]).length ? c.appendChild(css(document.createElement('span'), marks[g.i], true)) : c;
      t.textContent = g.s;
      wordEl.appendChild(c);
      const ge = { el: c, t, s: g.s, idx: k };
      out.chars.push({ el: c, gs: [ge] });
      out.words[out.words.length - 1].gs.push(ge);
      out.lines[out.lines.length - 1].gs.push(ge);
      out.all.push(ge);
    });
    flushWs(!wrap);
    out.count = gs.length;
    return out;
  };

  const ranks = (n, order, seed) => {
    const c = (n - 1) / 2;
    if (order === 'reverse') return Array.from({ length: n }, (_, i) => n - 1 - i);
    if (order === 'center') return Array.from({ length: n }, (_, i) => Math.abs(i - c));
    if (order === 'edges') return Array.from({ length: n }, (_, i) => c - Math.abs(i - c));
    if (order === 'random') {
      const perm = Array.from({ length: n }, (_, i) => i);
      for (let i = n - 1; i > 0; i--) {
        const j = Math.floor(c2v.util.hash01(seed, i) * (i + 1));
        [perm[i], perm[j]] = [perm[j], perm[i]];
      }
      const r = new Array(n);
      perm.forEach((u, k) => { r[u] = k; });
      return r;
    }
    return Array.from({ length: n }, (_, i) => i);
  };

  const timing = (a, i, rank, maxRank, ctx) => {
    const d = a.duration, total = maxRank * a.stagger + d;
    const s = a.mode === 'out' ? ctx.duration - a.delay - total + rank * a.stagger : a.delay + rank * a.stagger;
    const u = a.t - s;
    const ez = easingFn(a.easing && a.easing !== 'auto' ? a.easing : PRESETS[a.preset].easing);
    let p, shown;
    if (a.mode === 'loop') {
      const q = u < 0 || d <= 0 ? 0 : (u % (2 * d)) / d;
      p = q <= 1 ? q : 2 - q;
      shown = ez(p);
    } else {
      p = d > 0 ? clamp01(u / d) : (u >= 0 ? 1 : 0);
      shown = a.mode === 'out' ? 1 - ez(p) : ez(p);
    }
    return { u, p, shown };
  };

  const pick = (v, a, ch, i) => (Array.isArray(v) ? +v[0] + (+v[1] - +v[0]) * c2v.util.hash01((a.seed | 0) * 131 + c2v.util.hash(ch), i) : +v);
  const channels = (a, tm, scope, i) => {
    const out = {};
    const pr = PRESETS[a.preset];
    for (const ch in pr.hidden) {
      const hid = DIST.has(ch) ? pr.hidden[ch] * a.amount : ch === 'scale' ? 1 - a.amount * (1 - pr.hidden[ch]) : pr.hidden[ch];
      out[ch] = hid + (IDENT[ch] - hid) * tm.shown;
    }
    if (a.preset === 'wave') {
      const A = 0.35 * a.amount, d = Math.max(a.duration, 1e-6);
      out.dy = a.mode === 'loop' ? (tm.u < 0 ? 0 : -A * Math.sin(Math.PI * tm.u / d)) : -A * Math.sin(Math.PI * tm.p);
    }
    for (const name in a.properties || {}) {
      const v = a.properties[name], ch = ALIAS[name] || name;
      let x;
      if (Array.isArray(v)) { const h = pick(v[0], a, ch, i), s = pick(v[1], a, ch, i); x = h + (s - h) * tm.shown; }
      else x = +resolve(v, tm.u, scope);
      out[ch] = ch in out ? (MUL.has(ch) ? out[ch] * x : out[ch] + x) : x;
    }
    return out;
  };

  const combine = (acc, ch) => {
    for (const k in ch) acc[k] = MUL.has(k) ? acc[k] * ch[k] : acc[k] + ch[k];
  };

  const style = (el, m, hidden, persp, fill, base) => {
    const s = el.style;
    let tf = base ? base + ' ' : '';
    if (m.dx || m.dy) tf += `translate(${m.dx}em, ${m.dy}em) `;
    if (m.rotation_x || m.rotation_y || m.z) {
      if (persp > 0) tf += `perspective(${persp}em) `;
      if (m.z) tf += `translateZ(${m.z}em) `;
      tf += `rotateX(${m.rotation_x}deg) rotateY(${m.rotation_y}deg) `;
    }
    if (m.rotation) tf += `rotate(${m.rotation}deg) `;
    if (m.scale !== 1) tf += `scale(${m.scale})`;
    s.transform = tf.trim();
    s.opacity = m.opacity === 1 ? '' : String(Math.max(0, Math.min(1, m.opacity)));
    s.filter = m.blur > 0 ? `blur(${m.blur}em)` : '';
    s.visibility = hidden ? 'hidden' : '';
    const c = fill && m.fill_opacity !== 1 ? c2v.util.cssColor([fill[0], fill[1], fill[2], fill[3] * Math.max(0, Math.min(1, m.fill_opacity))]) : '';
    if (s.color !== c) s.color = c;
  };

  const onPath = (el, ta, st, ctx) => {
    const spans = [...el.querySelectorAll('.c2v-glyph')];
    const text = spans.map(s => s.dataset.g).join('');
    const key = JSON.stringify([text, spans.length]);
    let s = el._taPath;
    if (!s || s.key !== key || s.spans[0] !== spans[0]) {
      const gs = spans.map((sp, i) => ({ el: sp, s: sp.dataset.g, idx: i, base: '' }));
      const chars = gs.filter(g => !WS.test(g.s)).map(g => ({ el: g.el, gs: [g] }));
      const words = [];
      let pos = 0, gi = 0;
      for (const x of WORD.segment(text)) {
        const end = x.index + x.segment.length, w = WS.test(x.segment) ? null : { gs: [] };
        while (gi < gs.length && pos < end) { if (w && !WS.test(gs[gi].s)) w.gs.push(gs[gi]); pos += gs[gi].s.length; gi++; }
        if (w && w.gs.length) words.push(w);
      }
      s = el._taPath = { key, spans, gs, chars, words, lines: [{ gs: gs.filter(g => !WS.test(g.s)) }] };
    }
    for (const g of s.gs) { g.base = g.el.style.transform; g.off = g.el.style.visibility === 'hidden'; }
    const acc = new Map(), hide = new Set(), scr = new Map();
    const get = g => { let m = acc.get(g); if (!m) { m = { ...IDENT }; acc.set(g, m); } return m; };
    for (const a of ta.list) {
      const units = a.split === 'line' ? s.lines : a.split === 'word' ? s.words : s.chars;
      const rk = ranks(units.length, a.order, a.seed);
      const maxRank = Math.max(0, ...rk);
      units.forEach((unit, i) => {
        const tm = timing(a, i, rk[i], maxRank, ctx);
        const ch = channels(a, tm, ctx.scope, i);
        for (const g of unit.gs) combine(get(g), ch);
        if (a.preset === 'typewriter') {
          const vis = a.mode === 'in' ? tm.u >= 0 : a.mode === 'out' ? tm.u < 0 : tm.p >= 0.5;
          if (!vis) for (const g of unit.gs) hide.add(g);
        } else if (a.preset === 'scramble') {
          const before = a.mode === 'out' ? tm.p >= 1 : tm.u < 0;
          const done = a.mode === 'out' ? tm.u < 0 : a.mode === 'loop' ? tm.p >= 0.5 : tm.p >= 1;
          const set = [...(a.characters || SCRAMBLE)];
          for (const g of unit.gs) {
            if (before) hide.add(g);
            else if (!done) scr.set(g, set[Math.floor(c2v.util.hash01(a.seed + g.idx * 7919, ctx.frame) * set.length)]);
          }
        }
      });
    }
    const shown = ta.reveal >= 1 ? s.gs.length : Math.floor(s.gs.length * Math.max(ta.reveal, 0) + 1e-9);
    const shared = ta.list.find(a => a.space === 'layer');
    const persp = shared ? 0 : Math.max(...ta.list.map(a => a.perspective ?? 4));
    el.style.perspective = shared ? `${shared.perspective || 4}em` : '';
    const lp = st.params, fill = c2v.textUtil.isFill(lp.color) ? null : c2v.util.parseColor(lp.color);
    for (const g of s.gs) {
      style(g.el, acc.get(g) || IDENT, g.off || hide.has(g) || g.idx >= shown, persp, fill, g.base);
      const want = scr.get(g) || g.s;
      if (g.el.textContent !== want) g.el.textContent = want;
    }
  };

  c2v.registerChain('textAnimator', {
    moves: true,
    raw: ['properties'],
    apply() {},
    late(st, p, ctx, r) {
      if (!st._ta) { st._ta = { list: [], reveal: st.mod.reveal }; st.mod.reveal = 1; }
      st._ta.list.push({ ...p, t: ctx.t, r });
    },
    post(st, p, ctx, r) {
      const ta = st._ta;
      if (ta.list[0].r !== r) return;
      const TU = c2v.textUtil;
      const el = ctx.node.content || ctx.node.el, raw = textOf(st.params, ctx);
      if (st.params.path) { onPath(el, ta, st, ctx); return; }
      const mk = st.params.markup ? { runs: TU.markup(raw), p: st.params, H: ctx.H } : null;
      const text = mk ? mk.runs.map(r => r.t).join('') : raw;
      const scramble = ta.list.some(a => a.preset === 'scramble');
      const splits = new Set(ta.list.map(a => a.split));
      if (scramble) splits.add('char');
      const key = JSON.stringify([raw, mk && [ctx.H, TU.solidOf(st.params.color)], [...splits].sort(), el.style.cssText.replace(/(^|;)\s*(left|top|transform|transform-origin|opacity|filter|clip-path|mix-blend-mode|display|will-change|perspective|background-image|background-clip|-webkit-background-clip):[^;]*/g, '')]);
      let s = el._ta;
      if (!s || s.key !== key || el.firstChild !== s.root || el.childNodes.length !== 1) {
        el.textContent = text;
        s = build(el, text, splits, st.params.max_width > 0, mk);
        s.key = key;
        el.replaceChildren(s.root);
        el._ta = s;
        if (scramble) for (const g of s.all) if (g) g.w = g.el.offsetWidth;
      }
      const acc = new Map(), hide = new Set(), scr = new Map();
      const get = e => { let m = acc.get(e); if (!m) { m = { ...IDENT }; acc.set(e, m); } return m; };
      for (const a of ta.list) {
        const units = a.split === 'line' ? s.lines : a.split === 'word' ? s.words : s.chars;
        const rk = ranks(units.length, a.order, a.seed);
        const maxRank = Math.max(0, ...rk);
        units.forEach((unit, i) => {
          const tm = timing(a, i, rk[i], maxRank, ctx);
          combine(get(unit.el), channels(a, tm, ctx.scope, i));
          if (a.preset === 'typewriter') {
            const vis = a.mode === 'in' ? tm.u >= 0 : a.mode === 'out' ? tm.u < 0 : tm.p >= 0.5;
            if (!vis) for (const g of unit.gs) hide.add(g.el);
          } else if (a.preset === 'scramble') {
            const before = a.mode === 'out' ? tm.p >= 1 : tm.u < 0;
            const done = a.mode === 'out' ? tm.u < 0 : a.mode === 'loop' ? tm.p >= 0.5 : tm.p >= 1;
            const set = a.characters || SCRAMBLE;
            for (const g of unit.gs) {
              if (before) hide.add(g.el);
              else if (!done) scr.set(g, [...set][Math.floor(c2v.util.hash01(a.seed + g.idx * 7919, ctx.frame) * [...set].length)]);
            }
          }
        });
      }
      const shown = ta.reveal >= 1 ? s.count : Math.floor(s.count * Math.max(ta.reveal, 0) + 1e-9);
      for (const g of s.all) if (g && g.idx >= shown) hide.add(g.el);
      const shared = ta.list.find(a => a.space === 'layer');
      const persp = shared ? 0 : Math.max(...ta.list.map(a => a.perspective ?? 4));
      el.style.perspective = shared ? `${shared.perspective || 4}em` : '';
      for (const x of [s, ...s.lines, ...s.words]) (x.el || x.root).style.transformStyle = shared ? 'preserve-3d' : '';
      const lp = st.params, grad = TU.isFill(lp.color);
      const fill = grad ? null : c2v.util.parseColor(lp.color);
      for (const u of [...s.lines, ...s.words, ...s.chars]) style(u.el, acc.get(u.el) || IDENT, hide.has(u.el), persp, fill);
      for (const g of s.all) {
        if (!g) continue;
        const want = scr.get(g) || g.s, w = scr.has(g) && g.w ? g.w + 'px' : '';
        if (g.t.textContent !== want) g.t.textContent = want;
        if (g.el.style.width !== w) { g.el.style.width = w; g.el.style.textAlign = w ? 'center' : ''; }
      }
      if (grad) {
        const bg = lp.background ? c2v.util.fillCss(lp.background) : '';
        el.style.backgroundImage = bg ? TU.asImage(bg) : '';
        el.style.backgroundClip = el.style.webkitBackgroundClip = bg ? 'padding-box' : '';
        const css = c2v.util.fillCss(lp.color), size = `${el.clientWidth}px ${el.clientHeight}px`;
        for (const c of s.chars) {
          let x = 0, y = 0;
          for (let e = c.el; e && e !== el; e = e.offsetParent) { x += e.offsetLeft; y += e.offsetTop; }
          Object.assign(c.el.style, { backgroundImage: css, backgroundSize: size, backgroundPosition: `${-x}px ${-y}px`, backgroundClip: 'text', webkitBackgroundClip: 'text' });
        }
      }
      if (s.caret) { s.caret.remove(); s.caret = null; }
      if (lp.caret && lp.caret !== 'none') {
        const vis = s.all.filter(g => g && !hide.has(g.el));
        const typing = vis.length > 0 && vis.length < s.all.filter(Boolean).length;
        if (TU.caretOn(lp, ctx.t, typing)) {
          s.caret = TU.caretEl(lp, ctx.H);
          const last = vis[vis.length - 1];
          if (last) last.el.after(s.caret);
          else if (s.lines[0]) s.lines[0].el.prepend(s.caret);
        }
      }
    },
  });
})();
