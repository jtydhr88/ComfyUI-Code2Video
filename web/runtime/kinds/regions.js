(() => {
  'use strict';
  const U = c2v.util;
  const NS = 'http://www.w3.org/2000/svg';
  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

  const regionState = (p, t) => {
    const fill = {}, op = {};
    for (const s of p.shapes || []) {
      fill[s.id] = p.fill;
      op[s.id] = 1;
    }
    for (const s of p.steps || []) {
      if (!s || !isNum(s.at) || t < s.at) break;
      const du = s.duration === undefined ? 0.5 : s.duration;
      const k = isNum(du) && du > 0 ? U.easingFn(s.easing || 'easeInOutCubic')(U.clamp01((t - s.at) / du)) : 1;
      for (const [id, c] of Object.entries(s.fill || {})) if (id in fill) fill[id] = k >= 1 ? c : U.lerp(fill[id], c, k);
      for (const [id, v] of Object.entries(s.opacity || {})) if (id in op) op[id] = op[id] + (+v - op[id]) * k;
    }
    return [fill, op];
  };

  c2v.registerLayer('regions', {
    composite: true,
    create(el, p) {
      el._svg = document.createElementNS(NS, 'svg');
      Object.assign(el._svg.style, { position: 'absolute', left: '0px', top: '0px', overflow: 'hidden', display: 'block' });
      el._g = document.createElementNS(NS, 'g');
      el._svg.appendChild(el._g);
      el._paths = (p.shapes || []).map((s) => {
        const path = document.createElementNS(NS, 'path');
        path.setAttribute('d', s.d);
        path.setAttribute('vector-effect', 'non-scaling-stroke');
        path.setAttribute('stroke-linejoin', 'round');
        path.setAttribute('stroke-linecap', 'round');
        el._g.appendChild(path);
        const mark = document.createElementNS(NS, 'circle');
        mark.setAttribute('r', '0.01');
        mark.setAttribute('fill', 'none');
        mark.setAttribute('data-c2v-anchor', `region_${s.id}`);
        el._svg.appendChild(mark);
        return [s.id, path, mark];
      });
      el.appendChild(el._svg);
    },
    update(el, p, ctx) {
      const w = Math.max(1, p.width * ctx.W), h = Math.max(1, p.height * ctx.H);
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const [vx, vy, vw, vh] = p.view_box || [0, 0, 1, 1];
      const svg = el._svg;
      svg.setAttribute('width', w);
      svg.setAttribute('height', h);
      svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
      el._g.setAttribute('transform', `matrix(${w / vw} 0 0 ${h / vh} ${-vx * w / vw} ${-vy * h / vh})`);
      const [fill, op] = regionState(p, ctx.t);
      const sw = p.stroke_width * ctx.H;
      for (const [id, path, mark] of el._paths) {
        const a = U.clamp01(op[id]);
        path.setAttribute('fill', a > 0 ? fill[id] : 'none');
        path.setAttribute('fill-opacity', a);
        path.setAttribute('stroke', p.stroke_color && sw > 0 ? p.stroke_color : 'none');
        path.setAttribute('stroke-width', sw);
        if (!path._box) {
          const b = path.getBBox();
          path._box = [b.x, b.y, b.width, b.height];
        }
        const [bx, by, bw, bh] = path._box;
        mark.setAttribute('cx', (bx - vx + bw / 2) * w / vw);
        mark.setAttribute('cy', (by - vy + bh / 2) * h / vh);
      }
    },
  });
})();
