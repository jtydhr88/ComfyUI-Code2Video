(() => {
  'use strict';
  const { easingFn, clamp01, fillCss } = c2v.util;
  const { formatNumber, measureCtx } = c2v.numbers;

  const digitPos = (V, k, w) => {
    const unit = 10 ** k, below = V - Math.floor(V / unit) * unit;
    const frac = k === 0 ? V - Math.floor(V) : Math.max(0, below - (unit - 1));
    return Math.floor(V / unit) % 10 + clamp01((frac - (1 - w)) / w);
  };
  const marks = p => {
    if (!p.locale) return { sep: p.separator || '', dec: p.decimal_mark ?? '.' };
    const parts = new Intl.NumberFormat(p.locale).formatToParts(1234567.5);
    return { sep: (parts.find(x => x.type === 'group') || {}).value || '', dec: (parts.find(x => x.type === 'decimal') || {}).value || '.' };
  };
  const span = (parent, cls, text) => {
    const s = document.createElement('span');
    s.className = cls;
    if (text != null) s.textContent = text;
    parent.appendChild(s);
    return s;
  };
  const digitCells = (el, p, n, d, sign, strip) => {
    const m = marks(p);
    const key = JSON.stringify([p.style, n, d, sign, p.prefix, p.suffix, m, strip]);
    if (el._key === key) return el._cells;
    el._key = key;
    el.textContent = '';
    const row = span(el, 'c2v-counter-row');
    row.style.display = 'inline-flex';
    row.style.alignItems = 'center';
    if (p.prefix) span(row, 'c2v-counter-fix', p.prefix);
    if (sign) span(row, 'c2v-counter-fix', '-');
    const cells = [];
    for (let k = n - 1; k >= 0; k--) {
      const c = span(row, 'c2v-digit');
      Object.assign(c.style, { display: 'inline-block', position: 'relative', overflow: p.style === 'roll' ? 'hidden' : 'visible', verticalAlign: 'top' });
      c._k = k;
      if (p.style === 'roll') {
        c._strip = span(c, 'c2v-strip');
        Object.assign(c._strip.style, { position: 'absolute', left: '0', top: '0', width: '100%', display: 'block' });
        for (let g = 0; g < (strip || '0123456789').length + 1; g++) {
          const gl = span(c._strip, 'c2v-glyph', String(g % 10));
          Object.assign(gl.style, { display: 'block', textAlign: 'center' });
        }
      } else {
        c.style.perspective = '6em';
        c._parts = ['top', 'bottom', 'leafTop', 'leafBottom'].map(name => {
          const h = span(c, 'c2v-flap-' + name);
          Object.assign(h.style, { position: 'absolute', left: '0', width: '100%', overflow: 'hidden', display: 'block', backfaceVisibility: 'hidden' });
          h._g = span(h, 'c2v-glyph');
          Object.assign(h._g.style, { position: 'absolute', left: '0', width: '100%', textAlign: 'center', display: 'block' });
          return h;
        });
      }
      cells.push(c);
      if (strip) continue;
      if (k === d && d > 0) span(row, 'c2v-counter-fix', m.dec);
      else if (k > d && (k - d) % 3 === 0 && m.sep) { const s = span(row, 'c2v-counter-sep', m.sep); c._sepAfter = s; }
    }
    if (p.suffix) span(row, 'c2v-counter-fix', p.suffix);
    el._cells = cells;
    return cells;
  };
  const boardPos = (p, t) => {
    const chars = p.characters || ' ', n = chars.length, text = [...p.text];
    const src = [...(p.from_text || '')];
    return text.map((b, i) => {
      const a = src[i] ?? chars[0];
      const i0 = chars.includes(a) ? chars.indexOf(a) : 0;
      const dist = chars.includes(b) ? (((chars.indexOf(b) - i0) % n) + n) % n : 0;
      const steps = Math.min(dist, Math.max(0, (t - p.delay - i * p.stagger) / p.step_time));
      const k = Math.floor(steps);
      return i0 + k + (k < dist ? clamp01((steps - k - (1 - p.roll_time)) / p.roll_time) : 0);
    });
  };
  const styledCounter = (el, p, v, ctx) => {
    const d = Math.max(0, Math.min(10, p.decimals | 0));
    const top = Math.max(Math.abs(p.from), Math.abs(p.to), typeof p.value === 'number' ? Math.abs(p.value) : 0);
    const intDigits = Math.max(1, String(Math.floor(Math.round(top * 10 ** d) / 10 ** d)).length, p.digits | 0);
    const board = p.text ? boardPos(p, ctx.t) : null, chars = board ? p.characters || ' ' : '0123456789';
    const n = board ? board.length : intDigits + d;
    const V = Math.round(Math.abs(v) * 10 ** d * 1e6) / 1e6;
    const cells = board ? digitCells(el, Object.assign({}, p, { prefix: '', suffix: '' }), n, 0, false, chars)
      : digitCells(el, p, n, d, p.from < 0 || p.to < 0);
    const fs = p.size * ctx.H, ch = fs * 1.15;
    measureCtx.font = `${p.weight} ${fs}px ${p.font}`;
    const cw = Math.max(...[...new Set([...chars, ...(board ? [...p.text] : [])])].map(c => measureCtx.measureText(c).width)) + (p.style === 'flap' ? fs * 0.16 : 0);
    const need = Math.max(p.digits | 0, 1) + d;
    const N = chars.length;
    for (const c of cells) {
      const k = c._k, pos = board ? board[n - 1 - k] : digitPos(V, k, p.roll_time);
      const lead = !board && k >= need && Math.floor(V / 10 ** k) === 0;
      c.style.width = cw + 'px';
      c.style.height = ch + 'px';
      c.style.marginRight = p.style === 'flap' ? fs * p.card_gap + 'px' : '';
      if (c._sepAfter) c._sepAfter.style.visibility = Math.floor(V / 10 ** k) === 0 && k >= need ? 'hidden' : '';
      if (p.style === 'roll') {
        c._strip.style.transform = `translateY(${-(pos % N) * ch}px)`;
        [...c._strip.children].forEach((g, i) => { g.style.height = ch + 'px'; g.style.lineHeight = ch + 'px'; g.textContent = lead && i % N === 0 ? '' : chars[i % N].trim(); });
        continue;
      }
      const cur = Math.floor(pos) % N, nxt = (cur + 1) % N, f = pos - Math.floor(pos);
      const glyph = g => (lead && g === 0 ? '' : chars[g].trim());
      c.style.visibility = lead && cur === 0 && f === 0 ? 'hidden' : '';
      const [top, bot, lt, lb] = c._parts;
      const r = p.card_radius * fs;
      for (const [h, isTop] of [[top, true], [bot, false], [lt, true], [lb, false]]) {
        Object.assign(h.style, { height: ch / 2 + 'px', top: isTop ? '0px' : ch / 2 + 'px', background: fillCss(p.card_color),
          backgroundSize: `${cw}px ${ch}px`, backgroundPosition: isTop ? '0px 0px' : `0px ${-ch / 2}px`,
          borderRadius: isTop ? `${r}px ${r}px 0 0` : `0 0 ${r}px ${r}px`, transformOrigin: isTop ? '50% 100%' : '50% 0%' });
        Object.assign(h._g.style, { height: ch + 'px', lineHeight: ch + 'px', top: isTop ? '0px' : -ch / 2 + 'px' });
      }
      top._g.textContent = glyph(f > 0 ? nxt : cur);
      bot._g.textContent = glyph(cur);
      lt._g.textContent = glyph(cur);
      lb._g.textContent = glyph(nxt);
      lt.style.display = f > 0 && f < 0.5 ? 'block' : 'none';
      lb.style.display = f >= 0.5 ? 'block' : 'none';
      lt.style.transform = `rotateX(${-180 * f}deg)`;
      lb.style.transform = `rotateX(${180 * (1 - f)}deg)`;
      bot.style.boxShadow = top.style.boxShadow = '';
      lt.style.zIndex = lb.style.zIndex = '2';
      top.style.borderBottom = `${Math.max(1, fs * 0.012)}px solid rgba(0,0,0,0.35)`;
      top.style.boxSizing = 'border-box';
      if (f >= 0.5) bot._g.textContent = glyph(cur);
    }
  };

  c2v.registerLayer('counter', {
    composite: true,
    update(el, p, ctx) {
      let v = p.value;
      if (typeof v !== 'number') {
        const dur = p.count_duration > 0 ? p.count_duration : Math.max(ctx.duration - p.delay, 1e-6);
        const k = easingFn(p.easing)(clamp01((ctx.t - p.delay) / dur));
        v = p.from + (p.to - p.from) * k;
      }
      if (p.style === 'roll' || p.style === 'flap') styledCounter(el, p, v, ctx);
      else {
        if (p.rounding === 'reached') {
          const k = Math.pow(10, p.decimals | 0);
          v = (p.to >= p.from ? Math.floor(v * k + 1e-9) : Math.ceil(v * k - 1e-9)) / k;
        }
        let text = formatNumber(v, p);
        if (p.digits > 0) {
          const pad = formatNumber(Math.abs(v), Object.assign({}, p, { prefix: '', suffix: '' }));
          const m = pad.match(/^\d+/);
          if (m && m[0].length < p.digits) {
            const k = text.indexOf(m[0], (p.prefix || '').length);
            text = text.slice(0, k) + m[0].padStart(p.digits, '0') + text.slice(k + m[0].length);
          }
        }
        if (el._key) { el._key = null; el.textContent = ''; }
        if (el.textContent !== text) el.textContent = text;
      }
      const s = el.style;
      s.fontFamily = p.font;
      s.fontSize = p.size * ctx.H + 'px';
      s.fontWeight = p.weight;
      s.color = p.color;
      s.whiteSpace = 'pre';
      s.lineHeight = 1.1;
      s.letterSpacing = p.letter_spacing + 'em';
      s.fontVariantNumeric = p.tabular ? 'tabular-nums' : 'normal';
      s.textShadow = p.shadow_color ? `0 0 ${p.shadow_blur * ctx.H}px ${p.shadow_color}` : '';
    },
  });
})();
