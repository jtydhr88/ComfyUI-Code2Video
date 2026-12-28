(() => {
  'use strict';
  const U = c2v.util;
  const NS = 'http://www.w3.org/2000/svg';
  const fx = n => +(+n).toFixed(2);
  const ASPECT = { phone: 9 / 19.5, tablet: 3 / 4, laptop: 16 / 10, browser: 16 / 10, monitor: 16 / 9, window: 4 / 3 };
  const THEME = {
    dark: { body: '#1c1d21', edge: '#3a3c44', accent: '#2d2f36', chrome: '#202124', bar: '#35363a', text: '#e8eaed', dim: '#9aa0a6' },
    light: { body: '#dcdee3', edge: '#b9bcc4', accent: '#c4c7ce', chrome: '#eceef1', bar: '#ffffff', text: '#202124', dim: '#5f6368' },
  };
  const DOTS = ['#ff5f57', '#febc2e', '#28c840'];

  const geometry = (kind, a, dw) => {
    const g = { kind };
    if (kind === 'phone' || kind === 'tablet') {
      const bez = (kind === 'phone' ? 0.04 : 0.05) * dw, sw = dw - 2 * bez, sh = sw / a;
      Object.assign(g, { w: dw, h: sh + 2 * bez, bez, R: (kind === 'phone' ? 0.15 : 0.07) * dw });
      g.screen = { x: bez, y: bez, w: sw, h: sh, r: Math.max(g.R - bez, 0) };
    } else if (kind === 'laptop') {
      const lw = dw / 1.16, bez = 0.028 * lw, chin = 0.05 * lw, sw = lw - 2 * bez, sh = sw / a;
      const lidH = sh + bez + chin, baseH = 0.04 * dw;
      Object.assign(g, { w: dw, h: lidH + baseH, lid: { x: (dw - lw) / 2, y: 0, w: lw, h: lidH, r: 0.025 * lw }, baseH, R: 0.02 * dw });
      g.screen = { x: (dw - lw) / 2 + bez, y: bez, w: sw, h: sh, r: 0.006 * lw };
    } else if (kind === 'monitor') {
      const bez = 0.018 * dw, chin = 0.045 * dw, sw = dw - 2 * bez, sh = sw / a, bodyH = sh + bez + chin;
      Object.assign(g, { w: dw, h: bodyH + 0.22 * dw * 0.6, bodyH, R: 0.012 * dw });
      g.screen = { x: bez, y: bez, w: sw, h: sh, r: 0.004 * dw };
    } else {
      const bar = (kind === 'browser' ? 0.085 : 0.05) * dw, sh = dw / a;
      Object.assign(g, { w: dw, h: sh + bar, bar, R: 0.014 * dw });
      g.screen = { x: 0, y: bar, w: dw, h: sh, r: g.R, bottomOnly: true };
    }
    return g;
  };

  const div = (parent, style) => {
    const d = document.createElement('div');
    Object.assign(d.style, { position: 'absolute' }, style || {});
    parent.appendChild(d);
    return d;
  };
  const rrect = (x, y, w, h, r) => `M${fx(x + r)},${fx(y)}H${fx(x + w - r)}A${fx(r)},${fx(r)} 0 0 1 ${fx(x + w)},${fx(y + r)}V${fx(y + h - r)}A${fx(r)},${fx(r)} 0 0 1 ${fx(x + w - r)},${fx(y + h)}H${fx(x + r)}A${fx(r)},${fx(r)} 0 0 1 ${fx(x)},${fx(y + h - r)}V${fx(y + r)}A${fx(r)},${fx(r)} 0 0 1 ${fx(x + r)},${fx(y)}Z`;

  c2v.registerLayer('device', {
    create(el, p, ctx) {
      const a = p.screen_aspect > 0 ? p.screen_aspect : ASPECT[p.device] || 1;
      let dw = p.width * ctx.W;
      if (!(dw > 0)) {
        if (p.device === 'phone' || p.device === 'tablet') {
          const probe = geometry(p.device, a, 1000);
          dw = 0.8 * ctx.H * 1000 / probe.h;
        } else dw = 0.6 * ctx.W;
      }
      const g = el._g = geometry(p.device, a, dw);
      el.style.width = g.w + 'px';
      el.style.height = g.h + 'px';
      el._back = document.createElementNS(NS, 'svg');
      Object.assign(el._back.style, { position: 'absolute', left: '0px', top: '0px', overflow: 'visible' });
      el._back.setAttribute('width', g.w);
      el._back.setAttribute('height', g.h);
      el.appendChild(el._back);
      const s = g.screen;
      el._screen = div(el, { left: s.x + 'px', top: s.y + 'px', width: s.w + 'px', height: s.h + 'px', overflow: 'hidden',
        borderRadius: s.bottomOnly ? `0 0 ${s.r}px ${s.r}px` : s.r + 'px' });
      const slot = div(el._screen, { left: '0px', top: '0px', width: s.w + 'px', height: s.h + 'px' });
      ctx.node.childEl = slot;
      ctx.node.childScope = ctx.makeScope(Math.round(s.w), Math.round(s.h), ctx.scope.values);
      el._glare = div(el, { left: s.x + 'px', top: s.y + 'px', width: s.w + 'px', height: s.h + 'px', pointerEvents: 'none',
        borderRadius: el._screen.style.borderRadius });
      el._front = document.createElementNS(NS, 'svg');
      Object.assign(el._front.style, { position: 'absolute', left: '0px', top: '0px', overflow: 'visible' });
      el._front.setAttribute('width', g.w);
      el._front.setAttribute('height', g.h);
      el.appendChild(el._front);
      el._chrome = div(el, { left: '0px', top: '0px', width: g.w + 'px', height: (g.bar || 0) + 'px', fontFamily: c2v.fonts.css('"Inter"') });
    },
    update(el, p, ctx) {
      const g = el._g, s = g.screen, th = THEME[p.theme] || THEME.dark;
      const body = p.color || th.body, accent = p.accent || th.accent;
      el._screen.style.background = p.screen_color;
      const shadow = p.shadow > 0 ? `filter="drop-shadow(0px ${fx(g.h * 0.03)}px ${fx(g.h * 0.045)}px rgba(0,0,0,${p.shadow}))"` : '';
      let back = '', front = '', chrome = '';
      if (g.kind === 'phone' || g.kind === 'tablet') {
        back = `<g ${shadow}><path d="${rrect(0, 0, g.w, g.h, g.R)}" fill="${body}" stroke="${th.edge}" stroke-width="${fx(g.w * 0.006)}"/></g>`;
        if (g.kind === 'phone') {
          const bw = g.w * 0.012;
          back += `<rect x="${fx(-bw)}" y="${fx(g.h * 0.2)}" width="${fx(bw)}" height="${fx(g.h * 0.05)}" rx="${fx(bw / 2)}" fill="${p.accent || th.edge}"/>`;
          back += `<rect x="${fx(-bw)}" y="${fx(g.h * 0.28)}" width="${fx(bw)}" height="${fx(g.h * 0.08)}" rx="${fx(bw / 2)}" fill="${p.accent || th.edge}"/>`;
          back += `<rect x="${fx(g.w)}" y="${fx(g.h * 0.25)}" width="${fx(bw)}" height="${fx(g.h * 0.1)}" rx="${fx(bw / 2)}" fill="${p.accent || th.edge}"/>`;
          const iw = s.w * 0.3, ih = s.w * 0.085;
          front = `<rect x="${fx((g.w - iw) / 2)}" y="${fx(s.y + s.w * 0.03)}" width="${fx(iw)}" height="${fx(ih)}" rx="${fx(ih / 2)}" fill="${p.accent || '#050506'}"/>`;
        } else {
          front = `<circle cx="${fx(g.w / 2)}" cy="${fx(g.bez / 2)}" r="${fx(g.bez * 0.18)}" fill="${accent}"/>`;
        }
      } else if (g.kind === 'laptop') {
        const L = g.lid;
        back = `<g ${shadow}><path d="${rrect(L.x, L.y, L.w, L.h + L.r, L.r)}" fill="${body}" stroke="${th.edge}" stroke-width="${fx(g.w * 0.003)}"/>`;
        const by = L.h, bh = g.baseH;
        back += `<path d="M0,${fx(by)}H${fx(g.w)}V${fx(by + bh * 0.55)}Q${fx(g.w)},${fx(by + bh)} ${fx(g.w - bh)},${fx(by + bh)}H${fx(bh)}Q0,${fx(by + bh)} 0,${fx(by + bh * 0.55)}Z" fill="${accent}" stroke="${th.edge}" stroke-width="${fx(g.w * 0.002)}"/>`;
        back += `<path d="M${fx(g.w * 0.43)},${fx(by)}H${fx(g.w * 0.57)}V${fx(by + bh * 0.25)}Q${fx(g.w * 0.57)},${fx(by + bh * 0.4)} ${fx(g.w * 0.55)},${fx(by + bh * 0.4)}H${fx(g.w * 0.45)}Q${fx(g.w * 0.43)},${fx(by + bh * 0.4)} ${fx(g.w * 0.43)},${fx(by + bh * 0.25)}Z" fill="${th.edge}"/></g>`;
        front = `<circle cx="${fx(g.w / 2)}" cy="${fx(s.y / 2)}" r="${fx(s.y * 0.18)}" fill="${p.accent || th.edge}"/>`;
      } else if (g.kind === 'monitor') {
        const neckW = g.w * 0.08, baseW = g.w * 0.3, standY = g.bodyH, baseY = g.h - g.w * 0.02;
        back = `<g ${shadow}><path d="M${fx((g.w - neckW) / 2)},${fx(standY - 2)}H${fx((g.w + neckW) / 2)}L${fx((g.w + neckW * 1.3) / 2)},${fx(baseY)}H${fx((g.w - neckW * 1.3) / 2)}Z" fill="${accent}"/>`;
        back += `<rect x="${fx((g.w - baseW) / 2)}" y="${fx(baseY)}" width="${fx(baseW)}" height="${fx(g.w * 0.02)}" rx="${fx(g.w * 0.008)}" fill="${accent}"/>`;
        back += `<path d="${rrect(0, 0, g.w, g.bodyH, g.R)}" fill="${body}" stroke="${th.edge}" stroke-width="${fx(g.w * 0.002)}"/></g>`;
      } else {
        back = `<g ${shadow}><path d="${rrect(0, 0, g.w, g.h, g.R)}" fill="${th.chrome}" stroke="${th.edge}" stroke-width="${fx(Math.max(1, g.w * 0.0012))}"/></g>`;
        const r = g.bar * (g.kind === 'browser' ? 0.11 : 0.16), cy = g.kind === 'browser' ? g.bar * 0.27 : g.bar / 2;
        DOTS.forEach((c, i) => { front += `<circle cx="${fx(g.bar * 0.32 + i * r * 3.2)}" cy="${fx(cy)}" r="${fx(r)}" fill="${p.accent || c}"/>`; });
        const fs = g.bar * (g.kind === 'browser' ? 0.2 : 0.34);
        if (g.kind === 'browser') {
          const tx = g.bar * 0.32 + r * 9, tw = Math.min(g.w * 0.28, g.w - tx - g.bar);
          front += `<path d="M${fx(tx)},${fx(g.bar * 0.52)}V${fx(g.bar * 0.12 + r)}Q${fx(tx)},${fx(g.bar * 0.12)} ${fx(tx + r)},${fx(g.bar * 0.12)}H${fx(tx + tw - r)}Q${fx(tx + tw)},${fx(g.bar * 0.12)} ${fx(tx + tw)},${fx(g.bar * 0.12 + r)}V${fx(g.bar * 0.52)}Z" fill="${th.bar}"/>`;
          front += `<rect x="0" y="${fx(g.bar * 0.52)}" width="${fx(g.w)}" height="${fx(g.bar * 0.48)}" fill="${th.bar}"/>`;
          const us = p.url_size > 0 ? p.url_size * ctx.H : 0, ah = Math.max(g.bar * 0.32, us * 1.35), ax = g.bar * 1.2, aw = g.w - ax - g.bar * 0.5, ay = g.bar * 0.76 - ah / 2;
          front += `<rect x="${fx(ax)}" y="${fx(ay)}" width="${fx(aw)}" height="${fx(ah)}" rx="${fx(ah / 2)}" fill="${th.chrome}"/>`;
          front += `<path d="M${fx(g.bar * 0.3)},${fx(ay + ah / 2)}l${fx(ah * 0.35)},${fx(-ah * 0.3)}M${fx(g.bar * 0.3)},${fx(ay + ah / 2)}l${fx(ah * 0.35)},${fx(ah * 0.3)}M${fx(g.bar * 0.7)},${fx(ay + ah / 2)}l${fx(-ah * 0.35)},${fx(-ah * 0.3)}M${fx(g.bar * 0.7)},${fx(ay + ah / 2)}l${fx(-ah * 0.35)},${fx(ah * 0.3)}" stroke="${th.dim}" stroke-width="${fx(ah * 0.09)}" stroke-linecap="round" fill="none"/>`;
          chrome = `<div style="position:absolute;left:${fx(tx + r * 2)}px;top:${fx(g.bar * 0.12)}px;height:${fx(g.bar * 0.4)}px;line-height:${fx(g.bar * 0.4)}px;width:${fx(tw - r * 4)}px;overflow:hidden;white-space:nowrap;font-size:${fx(fs)}px;color:${th.text}">${esc(p.title)}</div>`;
          chrome += `<div style="position:absolute;left:${fx(ax + ah * 0.6)}px;top:${fx(ay)}px;height:${fx(ah)}px;line-height:${fx(ah)}px;width:${fx(aw - ah)}px;overflow:hidden;white-space:nowrap;font-size:${fx(us || ah * 0.5)}px;color:${p.url_color || th.dim}">${esc(p.url)}</div>`;
        } else {
          chrome = `<div style="position:absolute;left:0;top:0;width:${fx(g.w)}px;height:${fx(g.bar)}px;line-height:${fx(g.bar)}px;text-align:center;font-size:${fx(fs)}px;font-weight:600;color:${th.text}">${esc(p.title)}</div>`;
        }
      }
      if (el._back._html !== back) { el._back._html = back; el._back.innerHTML = back; }
      if (el._front._html !== front) { el._front._html = front; el._front.innerHTML = front; }
      if (el._chrome._html !== chrome) { el._chrome._html = chrome; el._chrome.innerHTML = chrome; }
      el._glare.style.background = p.reflection > 0
        ? `linear-gradient(118deg, rgba(255,255,255,${fx(p.reflection * 0.55 * 1000) / 1000}) 0%, rgba(255,255,255,${fx(p.reflection * 0.12 * 1000) / 1000}) 38%, rgba(255,255,255,0) 38.5%)` : '';
    },
  });
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
})();
