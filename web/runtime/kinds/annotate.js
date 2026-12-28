(() => {
  'use strict';
  const U = c2v.util;
  const NS = 'http://www.w3.org/2000/svg';
  const svgEl = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };
  const fx = n => +(+n).toFixed(2);
  const clamp01 = U.clamp01;
  const span = (P, a, b) => clamp01((P - a) / (b - a));
  const full = (el, ctx) => {
    el.style.width = ctx.W + 'px';
    el.style.height = ctx.H + 'px';
  };
  const canvasSvg = el => {
    const s = svgEl('svg');
    s.style.position = 'absolute';
    s.style.left = s.style.top = '0px';
    s.style.overflow = 'visible';
    el.appendChild(s);
    return s;
  };
  const sizeSvg = (s, W, H) => {
    if (s._w !== W || s._h !== H) {
      s._w = W; s._h = H;
      s.setAttribute('width', W); s.setAttribute('height', H); s.setAttribute('viewBox', `0 0 ${W} ${H}`);
    }
  };

  const ICONS = {
    arrow: { d: 'M0,0 L0,0.86 L0.21,0.66 L0.35,0.98 L0.48,0.93 L0.34,0.62 L0.61,0.62 Z', hot: [0, 0] },
    hand: { d: 'M0.25,0.09 Q0.25,0 0.325,0 Q0.4,0 0.4,0.09 L0.4,0.43 Q0.4,0.36 0.47,0.36 Q0.54,0.36 0.54,0.45 Q0.54,0.38 0.61,0.38 Q0.68,0.38 0.68,0.47 Q0.68,0.42 0.74,0.42 Q0.81,0.42 0.81,0.51 L0.81,0.72 Q0.81,0.88 0.69,0.98 L0.39,0.98 Q0.31,0.91 0.23,0.81 L0.07,0.61 Q0.02,0.54 0.08,0.5 Q0.15,0.46 0.21,0.54 L0.25,0.6 Z', hot: [0.325, 0] },
    ibeam: { d: 'M0.08,0.02 Q0.24,0.02 0.3,0.1 Q0.36,0.02 0.52,0.02 M0.3,0.1 L0.3,0.9 M0.08,0.98 Q0.24,0.98 0.3,0.9 Q0.36,0.98 0.52,0.98', hot: [0.3, 0.5], stroke: true },
  };
  const easeBackOut = s => x => 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2;
  const waypoints = path => (Array.isArray(path) ? path : []).map(w => (Array.isArray(w)
    ? (Array.isArray(w[1]) ? { t: w[0], x: w[1][0], y: w[1][1] } : { t: w[0], x: w[1], y: w[2] })
    : Array.isArray(w.at) ? Object.assign({}, w, { x: w.at[0], y: w.at[1] }) : w));
  const cursorAt = (p, t) => {
    const pts = waypoints(p.path);
    if (!pts.length) return [0.5, 0.5];
    if (t <= pts[0].t) return [pts[0].x, pts[0].y];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1];
      if (t < b.t) {
        let u = U.easingFn(a.easing || p.easing)((t - a.t) / Math.max(b.t - a.t, 1e-9));
        if (p.overshoot > 0) u = easeBackOut(1.70158 * p.overshoot)(u * u * (2 - u));
        return [a.x + (b.x - a.x) * u, a.y + (b.y - a.y) * u];
      }
    }
    const l = pts[pts.length - 1];
    return [l.x, l.y];
  };
  const clicksOf = (p) => (Array.isArray(p.clicks) ? p.clicks : []).map(c => {
    const o = typeof c === 'number' ? { t: c } : Object.assign({}, c);
    if (o.x == null || o.y == null) { const q = cursorAt(p, o.t); o.x = o.x ?? q[0]; o.y = o.y ?? q[1]; }
    return o;
  });

  c2v.registerLayer('cursor', {
    composite: true,
    create(el) {
      const s = el._svg = canvasSvg(el);
      el._trail = svgEl('g', {}, s);
      el._ripples = svgEl('g', {}, s);
      el._cast = svgEl('g', {}, s);
      el._ptr = svgEl('g', {}, el._cast);
      el._under = svgEl('path', { 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, el._ptr);
      el._shape = svgEl('path', { 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, el._ptr);
      el._dot = svgEl('circle', {}, el._ptr);
    },
    update(el, p, ctx) {
      const { W, H, t } = ctx;
      full(el, ctx);
      sizeSvg(el._svg, W, H);
      const [x, y] = cursorAt(p, t);
      const clicks = clicksOf(p);
      let press = 1;
      const rip = [];
      for (const c of clicks) {
        const dt = t - c.t;
        if (dt >= 0 && dt < p.press_duration) {
          const d = p.press_duration, k = dt < 0.4 * d ? dt / (0.4 * d) : 1 - (dt - 0.4 * d) / (0.6 * d);
          press = Math.min(press, 1 - (1 - p.press_scale) * U.easingFn('easeOutQuad')(clamp01(k)));
        }
        if (p.ripple && dt >= 0 && dt < p.ripple_duration) rip.push([c, dt / p.ripple_duration]);
      }
      const size = p.size * H * press;
      const touch = p.style === 'touch';
      const icon = ICONS[p.style] || ICONS.arrow;
      const sw = Math.max(1, 0.06 * size / Math.max(press, 1e-3)) / (p.size * H);
      if (touch) {
        el._under.setAttribute('d', '');
        el._shape.setAttribute('d', '');
        el._dot.setAttribute('cx', 0); el._dot.setAttribute('cy', 0); el._dot.setAttribute('r', 0.5);
        el._dot.setAttribute('fill', p.color);
        el._dot.setAttribute('stroke', p.outline || 'none');
        el._dot.setAttribute('stroke-width', sw);
        el._ptr.setAttribute('transform', `translate(${fx(x * W)},${fx(y * H)}) scale(${fx(size)})`);
      } else {
        el._dot.setAttribute('r', 0);
        if (icon.stroke) {
          el._under.setAttribute('d', icon.d);
          el._under.setAttribute('fill', 'none');
          el._under.setAttribute('stroke', p.outline || 'none');
          el._under.setAttribute('stroke-width', 0.16);
          el._shape.setAttribute('d', icon.d);
          el._shape.setAttribute('fill', 'none');
          el._shape.setAttribute('stroke', p.color);
          el._shape.setAttribute('stroke-width', 0.07);
        } else {
          el._under.setAttribute('d', '');
          el._shape.setAttribute('d', icon.d);
          el._shape.setAttribute('fill', p.color);
          el._shape.setAttribute('stroke', p.outline || 'none');
          el._shape.setAttribute('stroke-width', fx(sw * 1000) / 1000);
        }
        el._ptr.setAttribute('transform', `translate(${fx(x * W)},${fx(y * H)}) scale(${fx(size)}) translate(${-icon.hot[0]},${-icon.hot[1]})`);
      }
      el._cast.style.filter = p.shadow_color ? `drop-shadow(${fx(0.05 * size)}px ${fx(0.08 * size)}px ${fx(0.04 * size)}px ${p.shadow_color})` : '';
      let html = '';
      for (const [c, k] of rip) {
        const r = p.ripple_size * H * U.easingFn('easeOutCubic')(k), o = 1 - k;
        html += p.ripple_width > 0
          ? `<circle cx="${fx(c.x * W)}" cy="${fx(c.y * H)}" r="${fx(r)}" fill="none" stroke="${p.ripple_color}" stroke-width="${fx(p.ripple_width * H)}" opacity="${fx(o)}"/>`
          : `<circle cx="${fx(c.x * W)}" cy="${fx(c.y * H)}" r="${fx(r)}" fill="${p.ripple_color}" opacity="${fx(o * 0.6)}"/>`;
      }
      if (el._ripples._html !== html) { el._ripples._html = html; el._ripples.innerHTML = html; }
      let tr = '';
      if (p.trail > 0) {
        const n = 24, col = U.parseColor(p.trail_color) || [0, 0, 0, 0], lines = [];
        let prev = cursorAt(p, t - p.trail);
        for (let i = 1; i <= n; i++) {
          const q = cursorAt(p, t - p.trail * (1 - i / n));
          if (Math.hypot((q[0] - prev[0]) * W, (q[1] - prev[1]) * H) > 0.2) {
            lines.push([i / n, `<line x1="${fx(prev[0] * W)}" y1="${fx(prev[1] * H)}" x2="${fx(q[0] * W)}" y2="${fx(q[1] * H)}" stroke-width="${fx(p.trail_width * H * (0.3 + 0.7 * i / n))}"/>`]);
          }
          prev = q;
        }
        lines.forEach(([a], k) => {
          const below = k ? lines[k - 1][0] : 0;
          tr += `<g opacity="${(a - below) / (1 - below)}">${lines.slice(k).map(l => l[1]).join('')}</g>`;
        });
        if (tr) tr = `<g stroke="${U.cssColor([...col.slice(0, 3), 1])}" stroke-linecap="round" opacity="${col[3]}">${tr}</g>`;
      }
      if (el._trail._html !== tr) { el._trail._html = tr; el._trail.innerHTML = tr; }
    },
  });

  const textDiv = (parent) => {
    const d = document.createElement('div');
    Object.assign(d.style, { position: 'absolute', left: '0px', top: '0px', whiteSpace: 'pre', lineHeight: '1.15' });
    parent.appendChild(d);
    return d;
  };
  const setWords = (div, text) => {
    if (div._text === text) return;
    div._text = text;
    div.textContent = '';
    div._words = [];
    for (const part of String(text).split(/(\s+)/)) {
      if (!part) continue;
      if (/^\s+$/.test(part)) { div.appendChild(document.createTextNode(part)); continue; }
      const s = document.createElement('span');
      s.textContent = part;
      div.appendChild(s);
      div._words.push(s);
    }
  };
  const reveal = (div, mode, k, color) => {
    div.style.clipPath = '';
    div.style.opacity = 1;
    for (const w of div._words) { w.style.opacity = ''; w.style.color = ''; }
    if (mode === 'none') { div.style.opacity = k > 0 ? 1 : 0; return; }
    if (mode === 'fade') { div.style.opacity = k; return; }
    if (mode === 'wipe') { div.style.clipPath = `inset(-20% ${fx((1 - k) * 100)}% -20% -5%)`; return; }
    const n = div._words.length || 1, grey = U.parseColor('#8a8f98'), c = U.parseColor(color) || [255, 255, 255, 1];
    div._words.forEach((w, i) => {
      const q = clamp01(k * (n + 1) / 2 - i / 2);
      w.style.opacity = clamp01(q * 3);
      w.style.color = U.cssColor(grey.map((g, j) => g + (c[j] - g) * q));
    });
  };

  const CAL_STYLES = ['line', 'bubble', 'bracket', 'lens', 'box', 'spotlight', 'ring'];
  c2v.registerLayer('callout', {
    composite: true,
    create(el, p, ctx) {
      el._dim = canvasSvg(el);
      el._dimPath = svgEl('path', { 'fill-rule': 'evenodd' }, el._dim);
      const lens = el._lens = document.createElement('div');
      Object.assign(lens.style, { position: 'absolute', overflow: 'hidden', borderRadius: '50%', display: 'none' });
      const inner = el._lensInner = document.createElement('div');
      Object.assign(inner.style, { position: 'absolute', left: '0px', top: '0px', transformOrigin: '0 0' });
      lens.appendChild(inner);
      el.appendChild(lens);
      ctx.node.childEl = inner;
      el._svg = canvasSvg(el);
      el._g = svgEl('g', { fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, el._svg);
      el._box = document.createElement('div');
      el._box.style.position = 'absolute';
      el.appendChild(el._box);
      el._title = textDiv(el);
      el._sub = textDiv(el);
      if (!CAL_STYLES.includes(p.style)) throw new Error(`callout: unknown style ${p.style}`);
    },
    update(el, p, ctx) {
      const { W, H, t } = ctx;
      full(el, ctx);
      sizeSvg(el._svg, W, H);
      sizeSvg(el._dim, W, H);
      el._lensInner.style.width = W + 'px';
      el._lensInner.style.height = H + 'px';
      let P;
      if (typeof p.progress === 'number') P = clamp01(p.progress);
      else {
        const pin = p.enter_duration > 0 ? clamp01(t / p.enter_duration) : 1;
        const pout = p.exit_duration > 0 ? clamp01((ctx.duration - t) / p.exit_duration) : 1;
        P = Math.min(pin, pout);
      }
      const ez = U.easingFn(p.easing);
      const ph = (a, b) => ez(span(P, a, b));
      const T = [p.target[0] * W, p.target[1] * H], E = p.elbow_offset ? [T[0] + p.elbow[0] * W, T[1] + p.elbow[1] * H] : [p.elbow[0] * W, p.elbow[1] * H];
      const lw = p.line_width * H, col = p.line_color;
      const right = p.side === 'auto' ? E[0] >= T[0] : p.side === 'right';
      const ti = el._title, su = el._sub;
      setWords(ti, String(p.text || '').replace(/\r\n?/g, '\n'));
      setWords(su, String(p.subtext || '').replace(/\r\n?/g, '\n'));
      Object.assign(ti.style, { fontFamily: p.font, fontSize: p.size * H + 'px', fontWeight: p.weight, color: p.color });
      Object.assign(su.style, { fontFamily: p.font, fontSize: p.sub_size * H + 'px', fontWeight: 400, color: p.sub_color });
      const tw = ti.offsetWidth, th = ti.offsetHeight, sw = su.offsetWidth, sh = p.subtext ? su.offsetHeight : 0;
      const gap = Math.max(lw * 2, 0.008 * H), pad = p.padding * H;
      let html = '', dim = '';
      let box = null;
      const place = (div, x, y) => { div.style.transform = `translate(${fx(x)}px, ${fx(y)}px)`; };
      const textAt = (x, yTop, alignRight) => {
        place(ti, alignRight ? x - tw : x, yTop);
        place(su, alignRight ? x - sw : x, yTop + th + gap * 0.5);
      };
      const dot = () => {
        const k = ph(0, 0.2);
        if (p.dot_size > 0) html += `<circle cx="${fx(T[0])}" cy="${fx(T[1])}" r="${fx(p.dot_size * H * U.easingFn('easeOutBack')(span(P, 0, 0.2)))}" fill="${col}" stroke="none"/>`;
        if (p.ring && p.dot_size > 0 && k > 0) {
          const q = span(P, 0.05, 0.45);
          if (q < 1) html += `<circle cx="${fx(T[0])}" cy="${fx(T[1])}" r="${fx(p.dot_size * H * (1 + 2.5 * U.easingFn('easeOutCubic')(q)))}" stroke="${col}" stroke-width="${fx(lw)}" opacity="${fx(1 - q)}"/>`;
        }
      };
      const drawn = (pts, k, head = false) => {
        let len = 0;
        for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
        if (k <= 0 || len <= 0) return;
        if (p.dash <= 0 && !head) {
          const d = pts.map((q, i) => `${i ? 'L' : 'M'}${fx(q[0])},${fx(q[1])}`).join('');
          html += `<path d="${d}" stroke="${col}" stroke-width="${fx(lw)}" stroke-dasharray="${fx(len)} ${fx(len + 1)}" stroke-dashoffset="${fx(len * (1 - k))}"/>`;
          return;
        }
        let left = len * k;
        const out = [pts[0]];
        for (let i = 1; i < pts.length && left > 0; i++) {
          const a = pts[i - 1], b = pts[i], s = Math.hypot(b[0] - a[0], b[1] - a[1]);
          const f = Math.min(1, left / Math.max(s, 1e-9));
          out.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]);
          left -= s;
        }
        const d = out.map((q, i) => `${i ? 'L' : 'M'}${fx(q[0])},${fx(q[1])}`).join('');
        const dash = p.dash > 0 ? `stroke-dasharray="${fx(p.dash * H)} ${fx(p.dash * H * 0.7)}"` : '';
        html += `<path d="${d}" stroke="${col}" stroke-width="${fx(lw)}" ${dash}/>`;
        if (head) {
          const [a, b] = out.slice(-2), ang = Math.atan2(b[1] - a[1], b[0] - a[0]), hs = Math.max(lw * 4, 0.012 * H);
          html += `<path d="M${fx(b[0])},${fx(b[1])}L${fx(b[0] - hs * Math.cos(ang - 0.45))},${fx(b[1] - hs * Math.sin(ang - 0.45))}L${fx(b[0] - hs * Math.cos(ang + 0.45))},${fx(b[1] - hs * Math.sin(ang + 0.45))}Z" fill="${col}" stroke="none"/>`;
        }
      };
      const plated = p.style === 'bubble' || (p.style === 'box' && !!p.fill);
      const textK = plated ? ph(p.style === 'bubble' ? 0.24 : 0.47, 0.75) : ph(0.55, 0.9);
      const subK = plated ? ph(p.style === 'bubble' ? 0.32 : 0.55, 0.85) : ph(0.7, 1);
      const rw = p.region[0] * W, rh = p.region[1] * H;
      el._lens.style.display = 'none';
      if (p.style === 'ring') {
        const R = p.lens_size * H, per = 2 * Math.PI * R, k = ph(0, 0.35);
        if (k > 0) html += `<circle cx="${fx(T[0])}" cy="${fx(T[1])}" r="${fx(R)}" stroke="${col}" stroke-width="${fx(lw)}" stroke-dasharray="${fx(per)} ${fx(per + 1)}" stroke-dashoffset="${fx(per * (1 - k))}" transform="rotate(-90 ${fx(T[0])} ${fx(T[1])})"/>`;
        if (p.dot_size > 0) html += `<circle cx="${fx(T[0])}" cy="${fx(T[1])}" r="${fx(p.dot_size * H * ph(0.1, 0.3))}" fill="${col}" stroke="none"/>`;
        const d = Math.hypot(E[0] - T[0], E[1] - T[1]) || 1, ux = (E[0] - T[0]) / d, uy = (E[1] - T[1]) / d;
        const sl = p.shoulder > 0 ? p.shoulder * W : tw, S = [E[0] + (right ? sl : -sl), E[1]];
        drawn([[T[0] + ux * R, T[1] + uy * R], E], ph(0.3, 0.55));
        drawn([E, S], ph(0.5, 0.7));
        textAt(E[0], E[1] - th - gap, !right);
        place(su, right ? E[0] : E[0] - sw, E[1] + gap);
      } else if (p.style === 'line' || p.style === 'lens') {
        let start = T;
        if (p.style === 'lens') {
          const R = p.lens_size * H, k = U.easingFn('easeOutBack')(span(P, 0.35, 0.7));
          const L = el._lens.style;
          L.display = k > 0 ? '' : 'none';
          L.width = L.height = 2 * R + 'px';
          L.left = E[0] - R + 'px';
          L.top = E[1] - R + 'px';
          L.transform = `scale(${fx(k)})`;
          L.border = `${fx(lw)}px solid ${col}`;
          L.boxSizing = 'border-box';
          L.background = p.fill ? U.fillCss(p.fill) : '';
          el._lensInner.style.transform = `translate(${fx(R - T[0] * p.zoom - lw)}px, ${fx(R - T[1] * p.zoom - lw)}px) scale(${p.zoom})`;
          const r0 = R / p.zoom;
          const d = Math.hypot(E[0] - T[0], E[1] - T[1]) || 1, ux = (E[0] - T[0]) / d, uy = (E[1] - T[1]) / d;
          const cover = (R - lw / 2) * Math.max(k, 0), pen = `stroke="${col}" stroke-width="${fx(lw)}" opacity="${fx(ph(0, 0.2))}"`;
          if (p.ring && d + r0 > R) {
            if (d >= r0 + cover || cover <= r0 - d) html += `<circle cx="${fx(T[0])}" cy="${fx(T[1])}" r="${fx(r0)}" ${pen}/>`;
            else if (d + r0 > cover) {
              const a = Math.acos((d * d + r0 * r0 - cover * cover) / (2 * d * r0)), at = Math.atan2(uy, ux);
              const on = q => `${fx(T[0] + r0 * Math.cos(q))},${fx(T[1] + r0 * Math.sin(q))}`;
              html += `<path d="M${on(at + a)}A${fx(r0)},${fx(r0)} 0 ${a < Math.PI / 2 ? 1 : 0} 1 ${on(at - a)}" ${pen}/>`;
            }
          }
          start = [T[0] + ux * r0, T[1] + uy * r0];
          if (d > r0 + R) drawn([start, [E[0] - ux * R, E[1] - uy * R]], ph(0.15, 0.4));
          const tx = E[0] + (right ? 1 : -1) * (R + gap * 2);
          textAt(tx, E[1] - (th + sh + gap * 0.5) / 2, !right);
        } else {
          if (!p.arrow) dot();
          const sl = p.shoulder > 0 ? p.shoulder * W : tw;
          const S = [E[0] + (right ? sl : -sl), E[1]];
          if (p.arrow) {
            drawn([E, S], ph(0.05, 0.3));
            drawn([S, T], ph(0.3, 0.7), true);
          } else {
            drawn([T, E], ph(0.15, 0.5));
            drawn([E, S], ph(0.45, 0.7));
          }
          textAt(E[0], E[1] - th - gap, !right);
          place(su, right ? E[0] : E[0] - sw, E[1] + gap);
        }
      } else if (p.style === 'bubble') {
        dot();
        const k = U.easingFn('easeOutBack')(span(P, 0.2, 0.55));
        const bw = Math.max(tw, sw) + 2 * pad, bh = th + (sh ? sh + gap * 0.5 : 0) + 2 * pad;
        const bx = E[0] - bw / 2, by = E[1] - bh / 2, r = Math.min(p.radius * H, bw / 2, bh / 2);
        const d = Math.hypot(T[0] - E[0], T[1] - E[1]) || 1, ux = (T[0] - E[0]) / d, uy = (T[1] - E[1]) / d;
        const tb = Math.min(bw, bh) / 3, tip = [T[0] - ux * (p.dot_size * H * 1.6), T[1] - uy * (p.dot_size * H * 1.6)];
        const fill = p.fill ? U.fillCss(p.fill) : 'transparent';
        box = { x: bx, y: by, w: bw, h: bh, r, fill, k, origin: [tip[0] - bx, tip[1] - by] };
        const tail = `M${fx(E[0] - uy * tb / 2)},${fx(E[1] + ux * tb / 2)}L${fx(tip[0])},${fx(tip[1])}L${fx(E[0] + uy * tb / 2)},${fx(E[1] - ux * tb / 2)}Z`;
        if (k > 0) html += `<g transform="translate(${fx(tip[0])},${fx(tip[1])}) scale(${fx(k)}) translate(${fx(-tip[0])},${fx(-tip[1])})"><path d="${tail}" fill="${typeof p.fill === 'string' && p.fill ? p.fill : '#000'}" stroke="none"/></g>`;
        place(ti, E[0] - tw / 2, by + pad);
        place(su, E[0] - sw / 2, by + pad + th + gap * 0.5);
      } else if (p.style === 'bracket') {
        const bxp = T[0] + (right ? 1 : -1) * (rw / 2 + gap), s = right ? 1 : -1, arm = Math.max(0.012 * H, rw * 0.06);
        const top = T[1] - rh / 2, bot = T[1] + rh / 2;
        drawn([[bxp - s * arm, top], [bxp, top], [bxp, bot], [bxp - s * arm, bot]], ph(0, 0.45));
        drawn([[bxp, T[1]], [bxp + s * gap * 2, T[1]]], ph(0.4, 0.55));
        textAt(bxp + s * gap * 3, T[1] - (th + sh + gap * 0.5) / 2, !right);
      } else if (p.style === 'box' || p.style === 'spotlight') {
        const x0 = T[0] - rw / 2, y0 = T[1] - rh / 2, r = Math.min(p.radius * H, rw / 2, rh / 2);
        const shape = p.shape === 'ellipse'
          ? `M${fx(T[0] - rw / 2)},${fx(T[1])}a${fx(rw / 2)},${fx(rh / 2)} 0 1,0 ${fx(rw)},0a${fx(rw / 2)},${fx(rh / 2)} 0 1,0 ${fx(-rw)},0Z`
          : `M${fx(x0 + r)},${fx(y0)}H${fx(x0 + rw - r)}Q${fx(x0 + rw)},${fx(y0)} ${fx(x0 + rw)},${fx(y0 + r)}V${fx(y0 + rh - r)}Q${fx(x0 + rw)},${fx(y0 + rh)} ${fx(x0 + rw - r)},${fx(y0 + rh)}H${fx(x0 + r)}Q${fx(x0)},${fx(y0 + rh)} ${fx(x0)},${fx(y0 + rh - r)}V${fx(y0 + r)}Q${fx(x0)},${fx(y0)} ${fx(x0 + r)},${fx(y0)}Z`;
        if (p.style === 'spotlight') {
          const k = ph(0, 0.5);
          dim = `M0,0H${W}V${H}H0Z${shape}`;
          el._dimPath.setAttribute('fill', p.dim_color);
          el._dimPath.setAttribute('opacity', fx(p.dim * k * 1000) / 1000);
        } else {
          const per = p.shape === 'ellipse' ? Math.PI * (3 * (rw + rh) / 2 - Math.sqrt((3 * rw / 2 + rh / 2) * (rw / 2 + 3 * rh / 2)))
            : 2 * (rw + rh) - (8 - 2 * Math.PI) * r;
          const k = ph(0, 0.5);
          if (k > 0) html += `<path d="${shape}" stroke="${col}" stroke-width="${fx(lw)}" stroke-dasharray="${fx(per)} ${fx(per + 1)}" stroke-dashoffset="${fx(per * (1 - k))}"/>`;
        }
        const lx = x0, ly = y0 - gap - th - (sh ? sh + gap * 0.5 : 0) - pad;
        if (p.fill && p.style === 'box') {
          const k = ph(0.45, 0.7);
          box = { x: lx - pad * 0, y: ly - pad, w: (Math.max(tw, sw) + 2 * pad) * k, h: th + (sh ? sh + gap * 0.5 : 0) + 2 * pad, r: p.radius * H, fill: U.fillCss(p.fill), k: 1, origin: [0, 0] };
          textAt(lx + pad, ly, false);
        } else textAt(lx, ly + pad, false);
      }
      el._dimPath.setAttribute('d', dim);
      if (el._g._html !== html) { el._g._html = html; el._g.innerHTML = html; }
      const B = el._box.style;
      if (box && box.k > 0 && box.w > 0) {
        Object.assign(B, { display: '', left: fx(box.x) + 'px', top: fx(box.y) + 'px', width: fx(box.w) + 'px', height: fx(box.h) + 'px',
          borderRadius: fx(box.r) + 'px', background: box.fill, transformOrigin: `${fx(box.origin[0])}px ${fx(box.origin[1])}px`, transform: `scale(${fx(box.k)})` });
      } else B.display = 'none';
      reveal(ti, p.text_reveal, textK, p.color);
      reveal(su, p.text_reveal, subK, p.sub_color);
    },
  });
})();
