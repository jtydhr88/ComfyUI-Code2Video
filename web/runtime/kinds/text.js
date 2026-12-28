(() => {
  'use strict';
  const { fillCss, parseColor } = c2v.util;
  const graphemes = typeof Intl !== 'undefined' && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;
  const split = s => (graphemes ? [...graphemes.segment(s)].map(g => g.segment) : [...s]);
  const textOf = (p, ctx) => String(p.text ?? '').replace(/\r\n?/g, '\n').replace(/\{frame\}/g, ctx.frame).replace(/\{time\}/g, ctx.time.toFixed(2));

  const ENT = { lt: '<', gt: '>', amp: '&', quot: '"', apos: "'" };
  const unescape = s => s.replace(/&(#\d+|#[xX][0-9A-Fa-f]+|lt|gt|amp|quot|apos);/g, (m, e) => (e[0] !== '#' ? ENT[e] :
    String.fromCodePoint(/^#[xX]/.test(e) ? parseInt(e.slice(2), 16) : +e.slice(1))));
  const TAGS = { b: { weight: 700 }, i: { italic: true }, u: { underline: true } };
  const markValue = (k, v) => (k === 'weight' ? ({ normal: 400, bold: 700 }[v] ?? +v) : k === 'size' ? +v :
    k === 'italic' || k === 'underline' ? v === 'true' : unescape(v));
  const markup = text => {
    const out = [], stack = [];
    let cur = {}, pos = 0;
    const emit = s => { if (!s) return; const last = out[out.length - 1]; if (last && last.a === cur) last.t += s; else out.push({ t: s, a: cur }); };
    for (const m of text.matchAll(/<(\/?)([A-Za-z]+)((?:\s+[A-Za-z]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*>/g)) {
      const name = m[2].toLowerCase();
      if (name !== 'span' && !TAGS[name]) continue;
      emit(unescape(text.slice(pos, m.index)));
      pos = m.index + m[0].length;
      if (m[1]) { if (stack.length) cur = stack.pop(); continue; }
      const a = { ...cur, ...(TAGS[name] || {}) };
      for (const x of m[3].matchAll(/([A-Za-z]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) a[x[1]] = markValue(x[1], x[2] ?? x[3]);
      if (a.underline && !cur.underline) a.underlineColor = a.color;
      stack.push(cur);
      cur = a;
    }
    emit(unescape(text.slice(pos)));
    return out;
  };
  const UNDERLINE = [0.06, 0.1];
  const markCss = (s, a, p, H, deco) => {
    if (a.color) s.color = a.color;
    if (a.font) s.fontFamily = c2v.fonts.css(a.font);
    if (a.size) s.fontSize = a.size * H + 'px';
    if (a.weight) s.fontWeight = a.weight;
    if (a.italic != null) s.fontStyle = a.italic ? 'italic' : 'normal';
    if (deco && a.background) s.backgroundColor = a.background;
    if (deco && a.underline) {
      const size = (a.size || p.size) * H;
      Object.assign(s, { textDecorationLine: 'underline', textDecorationColor: a.underlineColor || solidOf(p.color),
        textDecorationThickness: `${UNDERLINE[0] * size}px`, textUnderlineOffset: `${UNDERLINE[1] * size}px`, textDecorationSkipInk: 'none' });
    }
  };
  const runNodes = (runs, from, to, p, H) => {
    const out = [];
    let pos = 0;
    for (const r of runs) {
      const a = Math.max(from, pos), b = Math.min(to, pos + r.t.length);
      if (a < b) {
        const t = r.t.slice(a - pos, b - pos);
        if (Object.keys(r.a).length) { const s = document.createElement('span'); s.textContent = t; markCss(s.style, r.a, p, H, true); out.push(s); }
        else out.push(document.createTextNode(t));
      }
      pos += r.t.length;
    }
    return out;
  };
  const isFill = c => c && typeof c === 'object';
  const asImage = css => (/gradient\(/.test(css) ? css : `linear-gradient(${css}, ${css})`);
  const solidOf = c => (isFill(c) ? ((c.stops || [])[0] || [0, '#ffffff'])[1] : c);
  const variationCss = v => Object.entries(v || {}).map(([k, x]) => `"${k}" ${+x}`).join(', ') || 'normal';
  const featuresCss = f => {
    const items = String(f || '').split(',').map(s => s.trim()).filter(Boolean).map(s => {
      const [tag, val] = s.replace(/["']/g, '').split(/\s+/);
      return `"${tag}" ${val == null ? 1 : val === 'off' ? 0 : val === 'on' ? 1 : +val}`;
    });
    return items.join(', ') || 'normal';
  };

  const caretEl = (p, H) => {
    const c = document.createElement('span');
    c.className = 'c2v-caret';
    Object.assign(c.style, { display: 'inline-block', width: '0', height: '0', position: 'relative', verticalAlign: 'baseline' });
    const bar = document.createElement('span');
    const shape = { bar: ['0.07em', '1.1em', '-0.22em'], underscore: ['0.55em', '0.08em', '-0.15em'], block: ['0.55em', '1.1em', '-0.22em'] }[p.caret];
    Object.assign(bar.style, { position: 'absolute', left: '0', width: shape[0], height: shape[1], bottom: shape[2],
      background: p.caret_color || solidOf(p.color), opacity: p.caret === 'block' ? '0.75' : '' });
    c.appendChild(bar);
    return c;
  };
  const caretOn = (p, t, typing) => typing || !(p.caret_blink > 0) || Math.floor(t / (p.caret_blink / 2) + 1e-6) % 2 === 0;

  const style = (el, p, ctx, size) => {
    const { W, H } = ctx, s = el.style;
    s.fontFamily = p.font || c2v.fonts.css('"Inter"');
    s.fontSize = size + 'px';
    s.fontWeight = p.weight;
    s.fontStyle = p.italic ? 'italic' : 'normal';
    s.fontVariationSettings = variationCss(p.variation);
    s.fontFeatureSettings = featuresCss(p.font_features);
    s.textAlign = p.align;
    s.lineHeight = p.line_height;
    s.letterSpacing = p.letter_spacing + 'em';
    s.whiteSpace = p.max_width > 0 && !p.path ? 'pre-wrap' : 'pre';
    s.width = p.path ? W + 'px' : p.max_width > 0 ? p.max_width * W + 'px' : 'auto';
    s.height = p.path ? H + 'px' : '';
    s.webkitTextStroke = p.stroke_width > 0 ? `${p.stroke_width * H}px ${p.stroke_color}` : '';
    s.paintOrder = p.stroke_width > 0 ? 'stroke fill' : '';
    const shadow = p.shadow_color ? `${p.shadow_x * H}px ${p.shadow_y * H}px ${p.shadow_blur * H / (isFill(p.color) ? 2 : 1)}px ${p.shadow_color}` : '';
    const bg = p.background && !p.path ? fillCss(p.background) : '';
    s.padding = p.path ? '0px' : p.padding * H + 'px';
    if (isFill(p.color)) {
      s.background = '';
      s.color = 'transparent';
      s.backgroundImage = bg ? `${fillCss(p.color)}, ${asImage(bg)}` : fillCss(p.color);
      s.backgroundClip = s.webkitBackgroundClip = bg ? 'text, padding-box' : 'text';
      s.textShadow = '';
      if (shadow && ctx.state) ctx.state.filters.push(`drop-shadow(${shadow})`);
    } else {
      s.backgroundClip = s.webkitBackgroundClip = '';
      s.background = bg;
      s.color = p.color;
      s.textShadow = shadow;
    }
  };

  const glyphCache = new Map();
  const measureGlyphs = (el, text) => {
    const key = JSON.stringify([text, el.style.fontFamily, el.style.fontSize, el.style.fontWeight, el.style.fontStyle, el.style.fontVariationSettings, el.style.fontFeatureSettings, el.style.letterSpacing, el.style.lineHeight]);
    let m = glyphCache.get(key);
    if (m) return m;
    const line = document.createElement('div');
    line.style.cssText = el.style.cssText;
    Object.assign(line.style, { position: 'absolute', left: '0px', top: '0px', width: 'auto', height: 'auto', transform: 'none', visibility: 'hidden', whiteSpace: 'pre', padding: '0px' });
    line.textContent = text.replace(/\n/g, ' ') || '\u200b';
    const mark = document.createElement('span');
    Object.assign(mark.style, { display: 'inline-block', width: '0', height: '0', verticalAlign: 'baseline' });
    line.appendChild(mark);
    document.body.appendChild(line);
    const B = line.getBoundingClientRect(), tn = line.firstChild, r = document.createRange();
    const out = [];
    let i = 0;
    for (const g of split(text.replace(/\n/g, ' '))) {
      r.setStart(tn, i); r.setEnd(tn, i + g.length);
      const rc = r.getClientRects()[0];
      if (rc) out.push({ s: g, x: rc.left - B.left, w: rc.width });
      i += g.length;
    }
    m = { glyphs: out, base: mark.getBoundingClientRect().top - B.top, width: B.width };
    line.remove();
    if (glyphCache.size > 100) glyphCache.clear();
    glyphCache.set(key, m);
    return m;
  };
  const pathSubs = (d, W, H) => {
    const P = c2v.paths;
    return P.mapPts(P.parse(d), (x, y) => [x * W, y * H]);
  };
  const onPath = (el, p, ctx, text, reveal) => {
    const m = measureGlyphs(el, text);
    if (el._glyphKey !== JSON.stringify([text, m.width])) {
      el._glyphKey = JSON.stringify([text, m.width]);
      el.replaceChildren(...m.glyphs.map(g => {
        const s = document.createElement('span');
        s.className = 'c2v-glyph';
        s.textContent = s.dataset.g = g.s;
        Object.assign(s.style, { position: 'absolute', whiteSpace: 'pre', width: g.w + 'px', textAlign: 'center' });
        return s;
      }));
    }
    const subs = pathSubs(p.path, ctx.W, ctx.H), L = c2v.paths.length(subs);
    let s0 = p.path_offset * L;
    if (p.align === 'center') s0 -= m.width / 2;
    else if (p.align === 'right') s0 -= m.width;
    const shown = reveal >= 1 ? m.glyphs.length : Math.floor(m.glyphs.length * Math.max(reveal, 0) + 1e-9);
    const grad = isFill(p.color) ? fillCss(p.color) : '';
    const period = Math.max(L, m.width);
    [...el.children].forEach((span, i) => {
      const g = m.glyphs[i];
      let c = s0 + g.x + g.w / 2;
      if (p.path_loop && period > 0) c = ((c % period) + period) % period;
      const hide = i >= shown || /^\s+$/.test(g.s) || c < 0 || c > L;
      span.style.visibility = hide ? 'hidden' : '';
      const pt = c2v.paths.at(subs, Math.min(Math.max(c, 0), L));
      const left = pt.x - g.w / 2, top = pt.y - m.base;
      span.style.left = left + 'px';
      span.style.top = top + 'px';
      span.style.transformOrigin = `${g.w / 2}px ${m.base}px`;
      span.style.transform = `rotate(${pt.angle}deg)` + (p.path_shift ? ` translateY(${-p.path_shift}em)` : '');
      if (grad) Object.assign(span.style, { backgroundImage: grad, backgroundSize: `${ctx.W}px ${ctx.H}px`, backgroundPosition: `${-left}px ${-top}px`, backgroundClip: 'text', webkitBackgroundClip: 'text' });
    });
  };

  const charRects = el => {
    const spans = el.querySelectorAll('.c2v-ta-char, .c2v-glyph');
    if (spans.length) return [...spans].filter(s => getComputedStyle(s).visibility !== 'hidden').map(s => s.getBoundingClientRect());
    const out = [], r = document.createRange(), walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let tn = walk.nextNode(); tn; tn = walk.nextNode()) {
      if (getComputedStyle(tn.parentElement).visibility === 'hidden') continue;
      let i = 0;
      for (const g of split(tn.data)) {
        if (!/^\s+$/.test(g)) { r.setStart(tn, i); r.setEnd(tn, i + g.length); const rc = r.getClientRects()[0]; if (rc) out.push(rc); }
        i += g.length;
      }
    }
    return out;
  };
  const union = rs => {
    const l = Math.min(...rs.map(r => r.left)), t = Math.min(...rs.map(r => r.top));
    return new DOMRect(l, t, Math.max(...rs.map(r => r.right)) - l, Math.max(...rs.map(r => r.bottom)) - t);
  };

  c2v.registerLayer('text', {
    update(el, p, ctx) {
      const { W, H } = ctx;
      const raw = textOf(p, ctx), runs = p.markup ? markup(raw) : null;
      const text = runs ? runs.map(r => r.t).join('') : raw;
      const reveal = ctx.mod.reveal;
      let size = p.size * H;
      style(el, p, ctx, size);
      if (p.path) { onPath(el, p, ctx, text, reveal); return; }
      el._glyphKey = null;
      const animated = ctx.node.chain.some(e => e.kind === 'textAnimator');
      const caret = p.caret !== 'none' && !animated && caretOn(p, ctx.t, reveal > 0 && reveal < 1);
      const key = JSON.stringify([raw, reveal >= 1 ? 1 : reveal, caret, p.caret, p.caret_color, caret && solidOf(p.color), runs && [p.size, H, solidOf(p.color)]]);
      if (el._c2vKey !== key) {
        el._c2vKey = key;
        if (reveal >= 1 && !caret) {
          if (runs) el.replaceChildren(...runNodes(runs, 0, text.length, p, H));
          else el.textContent = text;
        } else {
          const g = split(text);
          const n = reveal >= 1 ? g.length : Math.floor(g.length * Math.max(reveal, 0) + 1e-9);
          const cut = g.slice(0, n).join('').length;
          const rest = document.createElement('span');
          rest.style.visibility = 'hidden';
          if (runs) rest.replaceChildren(...runNodes(runs, cut, text.length, p, H));
          else rest.textContent = text.slice(cut);
          el.replaceChildren(...(runs ? runNodes(runs, 0, cut, p, H) : [text.slice(0, cut)]), ...(caret ? [caretEl(p, H)] : []), rest);
        }
      }
      if (p.auto_fit !== 'none' && p.fit_width > 0 && !(p.max_width > 0)) {
        const pad = p.padding * H, natural = el.offsetWidth - 2 * pad;
        let k = natural > 0 ? (p.fit_width * W - 2 * pad) / natural : 1;
        if (p.auto_fit === 'shrink') k = Math.min(k, 1);
        if (k > 0 && Math.abs(k - 1) > 1e-6) { size *= k; el.style.fontSize = size + 'px'; }
      }
    },
    anchor(el, name) {
      const rs = charRects(el);
      if (!rs.length) return null;
      if (name === 'last') return rs[rs.length - 1];
      let m = name.match(/^char(\d+)$/);
      if (m) return rs[+m[1]] || null;
      if ((m = name.match(/^line(\d+)$/))) {
        const lines = [];
        for (const r of rs) {
          const ln = lines.find(l => Math.abs(l[0].top - r.top) < Math.max(l[0].height, r.height) * 0.5);
          if (ln) ln.push(r); else lines.push([r]);
        }
        return lines[+m[1]] ? union(lines[+m[1]]) : null;
      }
      return null;
    },
  });
  c2v.textUtil = { caretEl, caretOn, isFill, solidOf, asImage, markup, markCss };
})();
